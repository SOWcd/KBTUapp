from __future__ import annotations

import dataclasses
import json
from contextlib import closing

from fastapi.testclient import TestClient

from kbtu import ai, app, db, llm, logic
from kbtu.logic import fchannel_translate as tr
from helpers import env, login, set_clock, tma  # noqa: F401 (env: the fixture)

POST = "Is the library open on Sunday?"
REPLY = "It was open until six last week."
TG = "The library closes early this weekend."


def _setup(env, monkeypatch):
    _, cfg = env
    cfg = dataclasses.replace(cfg, forum_channel=-100444, tgc_chat=-100777, enable_translate=True)
    client = TestClient(app.create(cfg))
    client.app.state.policy = "1"
    reader, author, commenter = (login(client, i, name) for i, name in enumerate(("reader", "author", "commenter"), 1))
    calls = []

    async def chat(_cfg, _http, prompt, *, check, only, race, log_response, **kwargs):
        fields = json.loads(prompt[1]["content"])
        calls.append((fields, only))
        assert race and not log_response
        assert not check('{"p":"\\u0000"}')
        answer = json.dumps({k: f"Translation: {v}" for k, v in fields.items()})
        assert check(answer)
        return answer, "fake"

    async def look(*args, **kwargs):
        return None

    monkeypatch.setattr(llm, "chat", chat)
    monkeypatch.setattr(ai, "screen_post", look)
    with closing(db.connect(cfg.db_path)) as con:
        now = logic.now()
        con.execute("""INSERT INTO fchan_posts (id, user_id, body, anon, status, tg_msg, created_at, sign, nick_a, nick_n)
            VALUES (10, ?, ?, 1, 'live', 100, ?, 'Private Signature', 3, 7)""", (author["id"], POST, now))
        con.execute("""INSERT INTO fchan_replies (id, post_id, body, status, tg_msg, created_at)
            VALUES (20, 10, ?, 'live', 200, ?)""", (REPLY, now))
        con.execute("""INSERT INTO fchan_comments (msg_id, post_id, user_id, at, body, name) VALUES
            (30, 10, ?, ?, ?, 'Private Telegram Name')""", (commenter["id"], now, TG))
    return client, cfg, calls, reader, author, commenter


def _tap(client, user=1, to="ru", comments=False):
    return client.post("/api/forum-posts/10/translate", headers=tma(user), json={"to": to, "comments": comments})


def test_translate_policy_and_prompt(env, monkeypatch):
    client, cfg, calls, _, author, commenter = _setup(env, monkeypatch)
    with closing(db.connect(cfg.db_path)) as con:
        con.execute("UPDATE students SET consent_version = 'older' WHERE user_id = ?", (commenter["id"],))
        result = _tap(client, comments=True)
        assert result.status_code == 200
        assert result.headers["Cache-Control"] == "private, no-store"
        assert set(result.json()) == {"p", "r20", "c30"}
        # The actual model payload is just the bodies and public thread pointers, even on a masked post.
        assert calls == [({"p": POST, "r20": REPLY, "c30": TG}, ai.EU_ONLY)]
        assert _tap(client, user=2, comments=True).json() == result.json()
        assert len(calls) == 1

        assert _tap(client, to="kk").status_code == 200
        assert calls[-1] == ({"p": POST}, ai.PUBLIC_PROVIDERS)
        con.execute("UPDATE students SET consent_version = 'older' WHERE user_id = ?", (author["id"],))
        assert _tap(client, to="en").status_code == 200
        assert calls[-1] == ({"p": POST}, ai.EU_ONLY)

    off = TestClient(app.create(dataclasses.replace(cfg, enable_translate=False)))
    off.app.state.policy = "1"
    assert "translate" in off.get("/api/me", headers=tma(1)).json()["off"]
    assert _tap(off).status_code == 404


def test_translate_reserves_both_caps_and_hits_are_free(env, monkeypatch):
    client, cfg, calls, reader, _, _ = _setup(env, monkeypatch)
    now = logic.now()
    set_clock(monkeypatch, lambda: now)
    with closing(db.connect(cfg.db_path)) as con:
        con.executemany("INSERT INTO tr_uses VALUES (?, ?)", [(reader["id"], now)] * 29 + [(reader["id"], now - tr.DAY)])
        assert _tap(client).status_code == 200
        assert _tap(client).status_code == 200
        limited = _tap(client, to="kk")
        assert limited.status_code == 429 and limited.json()["message"] == "translate"
        con.execute("UPDATE meta SET value = ? WHERE key = 'tr_calls'", (f"{now // tr.DAY}:399",))
        assert _tap(client, user=2, to="kk").status_code == 200
        assert _tap(client, user=3, to="en").status_code == 429
        assert _tap(client, user=3, to="kk").status_code == 200
        assert len(calls) == 2
        assert con.execute("SELECT value FROM meta WHERE key = 'tr_calls'").fetchone()[0] == f"{now // tr.DAY}:400"


def test_translate_bounds_the_comment_batch(env, monkeypatch):
    client, cfg, calls, _, _, commenter = _setup(env, monkeypatch)
    with closing(db.connect(cfg.db_path)) as con:
        now = logic.now()
        con.executemany("INSERT INTO fchan_comments (msg_id, post_id, user_id, at, body) VALUES (?, 10, ?, ?, ?)",
                        [(i, commenter["id"], now, f"Library comment {i}") for i in range(1000, 1025)])
        assert _tap(client, comments=True).status_code == 200
        assert set(calls[-1][0]) == {"p", *(f"c{i}" for i in range(1005, 1025))}
        con.execute("UPDATE fchan_comments SET body = ? WHERE msg_id >= 1000", ("Library words. " * 60,))
        assert _tap(client, to="kk", comments=True).status_code == 200
        fields = calls[-1][0]
        assert len(fields) > 1 and sum(map(len, fields.values())) <= tr.CHARS


def test_translate_cache_leaves_with_its_words(env, monkeypatch):
    client, cfg, calls, _, _, commenter = _setup(env, monkeypatch)
    with closing(db.connect(cfg.db_path)) as con:
        def cached():
            return {r[0] for r in con.execute("SELECT kind FROM fchan_tr WHERE post_id = 10")}

        assert _tap(client, comments=True).status_code == 200
        assert cached() == {"p", "r", "c"}
        assert client.post("/api/forum-posts/10/edit", headers=tma(2), json={"body": "Is the library open on Saturday?"}).status_code == 200
        assert cached() == {"r", "c"}
        assert _tap(client, comments=True).status_code == 200
        assert calls[-1][0] == {"p": "Is the library open on Saturday?"}

        logic.fchannel.comment_edited(con, 30, "The library is closed this weekend.")
        assert cached() == {"p", "r"}
        assert _tap(client, comments=True).status_code == 200
        con.execute("UPDATE fchan_comments SET at = ? WHERE msg_id = 30", (logic.now() - 31 * tr.DAY,))
        logic.fchannel.tg_words_forget(con)
        assert cached() == {"p", "r"}
        assert client.delete("/api/forum-replies/20", headers=tma(2)).status_code == 204
        assert cached() == {"p"}

        con.execute("UPDATE users SET role = 'moderator' WHERE id = ?", (commenter["id"],))
        assert client.post("/api/forum-posts/10/mod", headers=tma(3), json={"ok": False}).status_code == 204
        assert not cached()
        assert _tap(client, user=2, comments=True).status_code == 404
        con.execute("UPDATE fchan_posts SET status = 'live', why = NULL WHERE id = 10")
        assert _tap(client).status_code == 200
        assert client.delete("/api/forum-posts/10", headers=tma(2)).status_code == 204
        assert not cached() and _tap(client).status_code == 404


def test_translate_rechecks_visibility_after_model_call(env, monkeypatch):
    client, cfg, _, _, _, _ = _setup(env, monkeypatch)

    async def chat(_cfg, _http, _prompt, **kwargs):
        with closing(db.connect(cfg.db_path)) as con:
            con.execute("UPDATE fchan_posts SET status = 'hidden' WHERE id = 10")
        return json.dumps({"p": "Discard this translation"}), "fake"

    monkeypatch.setattr(llm, "chat", chat)
    assert _tap(client).status_code == 404
    with closing(db.connect(cfg.db_path)) as con:
        assert not con.execute("SELECT 1 FROM fchan_tr").fetchone()
