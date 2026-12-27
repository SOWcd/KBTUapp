"""Forum activity notices (logic/fchannel_hot.py): a hot post to students who missed it, reactions to its author;
their own switch, one a person a day, never a signed author as a reader, a template and a count only."""
from __future__ import annotations

import json

import pytest

from kbtu import db, logic, outbox, texts
from helpers import push_only
from test_core import env, login, set_clock  # noqa: F401  (env: the fixture)

F = logic.fchannel
T = 2_000_000_000 + 3 * 3600  # 11:33 in Almaty: outside the quiet hours


def world(env, monkeypatch, n=7):
    c, cfg = env
    ids = [login(c, i, f"s{i}")["id"] for i in range(1, n + 1)]
    con = db.connect(cfg.db_path)
    t = [T]
    set_clock(monkeypatch, lambda: t[0])
    con.execute("UPDATE users SET can_dm = 1, seen_at = ?", (T,))
    # ids[0] signed post 1: a signed author is no reader of their own post (test_forum_anonymity: an anonymous one is)
    con.execute("INSERT INTO fchan_posts (id, user_id, body, anon, status, tg_msg, created_at, posted_at) VALUES (1, ?, 'A secret post', 0, 'live', 40, ?, ?)",
                (ids[0], T, T))
    return con, ids, t


def comment(con, pid, uid, at, msg=[100]):  # noqa: B006  (a running message id)
    msg[0] += 1
    con.execute("INSERT INTO fchan_comments (msg_id, post_id, user_id, at) VALUES (?, ?, ?, ?)", (msg[0], pid, uid, at))


def queued(con, kind):
    return sorted(r[0] for r in con.execute("SELECT user_id FROM bot_outbox WHERE kind = ?", (kind,)))


def tick(con, t):
    t[0] += 300
    F.hot_round(con)


def test_hot_post_threshold_and_readers(env, monkeypatch):
    con, ids, t = world(env, monkeypatch)
    a, b, c_, d, e, f, g = ids
    comment(con, 1, a, T)                          # the author's own comments count for nothing
    comment(con, 1, b, T)
    comment(con, 1, c_, T)
    comment(con, 1, c_, T)                         # people, not comments
    comment(con, 1, d, T - 4000)                   # over an hour ago
    tick(con, t)
    assert queued(con, "fch_hot") == []            # 2 people in the hour: below HOT_PEOPLE
    con.execute("INSERT INTO fchan_hearts (post_id, user_id) VALUES (1, ?)", (e,))
    comment(con, 1, d, t[0])
    con.execute("UPDATE users SET seen_at = ? WHERE id = ?", (T - 4 * 86400, g))  # not active lately
    tick(con, t)
    assert queued(con, "fch_hot") == [f]           # not the author, commenters, reactors or the inactive
    tick(con, t)
    assert queued(con, "fch_hot") == [f]           # once a post
    row = dict(con.execute("SELECT * FROM bot_outbox WHERE kind = 'fch_hot'").fetchone())
    text, button, start = outbox._render(con, {**row, "lang": "ru", "tg_id": 6})
    assert (text, button) == texts.bot_message("ru", "fch_hot") and start == "fp_1"
    assert row["payload"] == "{}" and "secret" not in text and "s1" not in text
    con.execute("UPDATE fchan_posts SET status = 'hidden' WHERE id = 1")
    assert outbox._render(con, {**row, "lang": "ru", "tg_id": 6}) is None   # taken down: nothing


def test_push_only_readers_hear_too(env, monkeypatch):
    """No bot, a live app token: the hot post and the author's reactions reach the phone; no bot and no token: nobody's."""
    con, ids, t = world(env, monkeypatch)
    a, b, c_, d, e, f, g = ids
    push_only(con, e, T)
    push_only(con, a, T)
    con.execute("UPDATE users SET can_dm = 0 WHERE id = ?", (f,))
    for who in (b, c_, d):
        comment(con, 1, who, T)
    con.execute("UPDATE fchan_posts SET reactions = ? WHERE id = 1", (json.dumps({"\U0001f44d": 5}),))
    tick(con, t)
    assert queued(con, "fch_hot") == [e, g] and queued(con, "fch_reactions") == [a]


def test_switch_off_and_daily_cap(env, monkeypatch):
    con, ids, t = world(env, monkeypatch)
    a, b, c_, d, e, f, g = ids
    con.execute("UPDATE users SET n_forum_hot = 0 WHERE id = ?", (g,))
    con.execute("INSERT INTO fchan_posts (id, user_id, body, status, tg_msg, created_at, posted_at) VALUES (2, ?, 'Another one', 'live', 41, ?, ?)",
                (b, T, T))
    for who in (b, c_, d):
        comment(con, 1, who, T + 100)
    tick(con, t)
    assert queued(con, "fch_hot") == [e, f]        # g turned it off
    for who in (c_, d, e):
        comment(con, 2, who, t[0])
    tick(con, t)
    assert queued(con, "fch_hot") == [a, e, f]     # post 2 is hot too: its first for a; e commented, f had one today
    t[0] += 86400
    for who in (c_, d, g):
        comment(con, 2, who, t[0])
    tick(con, t)
    assert queued(con, "fch_hot") == [a, e, f, f]  # a day on: f gets post 2 too


@pytest.mark.parametrize("error, reached", [("gone", False), ("attempted", True)])
def test_only_a_notice_that_may_have_reached_them_spends_the_day(env, monkeypatch, error, reached):
    con, ids, t = world(env, monkeypatch)
    a, b, c_, d, e, f, g = ids
    con.execute("INSERT INTO bot_outbox (user_id, kind, ref, send_after, error) VALUES (?, 'fch_answer', 'fa:9', ?, ?)", (e, T, error))
    for who in (b, c_, d):
        comment(con, 1, who, T)
    tick(con, t)
    assert queued(con, "fch_hot") == ([f, g] if reached else [e, f, g])


def test_reactions_to_the_author(env, monkeypatch):
    con, ids, t = world(env, monkeypatch)
    a = ids[0]
    for u in ids[1:4]:
        con.execute("INSERT INTO fchan_hearts (post_id, user_id) VALUES (1, ?)", (u,))
    tick(con, t)
    assert queued(con, "fch_reactions") == []      # 3 < 5
    con.execute("UPDATE fchan_posts SET reactions = ? WHERE id = 1", (json.dumps({"\U0001f44d": 2}),))
    tick(con, t)
    row = dict(con.execute("SELECT * FROM bot_outbox WHERE kind = 'fch_reactions'").fetchone())
    assert row["user_id"] == a and json.loads(row["payload"]) == {"n": 5}
    text, _, start = outbox._render(con, {**row, "lang": "en", "tg_id": 1})
    assert text == texts.bot_message("en", "fch_reactions", n=5)[0] and start == "fp_1"
    con.execute("UPDATE bot_outbox SET sent_at = ?, send_after = ? WHERE id = ?", (t[0], t[0], row["id"]))
    con.execute("UPDATE fchan_posts SET reactions = ? WHERE id = 1", (json.dumps({"\U0001f44d": 7}),))
    tick(con, t)
    assert con.execute("SELECT sent_at FROM bot_outbox WHERE id = ?", (row["id"],)).fetchone()[0] is not None  # 10, but today's was had
    t[0] += 86400
    tick(con, t)
    assert json.loads(con.execute("SELECT payload FROM bot_outbox WHERE id = ?", (row["id"],)).fetchone()[0]) == {"n": 10}
    assert con.execute("SELECT sent_at FROM bot_outbox WHERE id = ?", (row["id"],)).fetchone()[0] is None  # told again: twice 5
    assert outbox._render(con, {**row, "user_id": ids[1], "lang": "en", "tg_id": 2}) is None            # only to its author
    con.execute("UPDATE fchan_posts SET reactions = ? WHERE id = 1", (json.dumps({"\U0001f44d": 1}),))
    assert outbox._render(con, {**row, "lang": "en", "tg_id": 1}) is None                               # taken back meanwhile: 4 < 5


def test_one_reactions_notice_a_round_and_the_milestone_from_what_was_shown(env, monkeypatch):
    con, ids, t = world(env, monkeypatch)
    a = ids[0]
    con.execute("INSERT INTO fchan_posts (id, user_id, body, status, tg_msg, created_at, posted_at) VALUES (2, ?, 'Another one', 'live', 41, ?, ?)",
                (a, T, T))
    con.execute("UPDATE fchan_posts SET reactions = ? WHERE id IN (1, 2)", (json.dumps({"\U0001f44d": 5}),))
    tick(con, t)
    assert queued(con, "fch_reactions") == [a]     # two posts past 5: one notice
    row = dict(con.execute("SELECT * FROM bot_outbox WHERE kind = 'fch_reactions'").fetchone())
    con.execute("UPDATE fchan_posts SET reactions = ? WHERE id IN (1, 2)", (json.dumps({"\U0001f44d": 9}),))
    text, _, _ = outbox._render(con, {**row, "lang": "en", "tg_id": 1})
    assert text == texts.bot_message("en", "fch_reactions", n=9)[0]             # delivered at 9
    con.execute("UPDATE bot_outbox SET sent_at = ?, send_after = ? WHERE id = ?", (t[0], t[0], row["id"]))
    con.execute("UPDATE fchan_posts SET reactions = ? WHERE id = ?", (json.dumps({"\U0001f44d": 10}), row["ref"][3:]))
    t[0] += 86400
    tick(con, t)
    assert con.execute("SELECT sent_at FROM bot_outbox WHERE id = ?", (row["id"],)).fetchone()[0] is not None  # 10 < twice 9


def test_hot_notice_rechecked_at_delivery(env, monkeypatch):
    con, ids, t = world(env, monkeypatch)
    a, b, c_, d, e, f, g = ids
    for who in (b, c_, d):
        comment(con, 1, who, t[0])
    tick(con, t)
    rows = {r["user_id"]: dict(r) for r in con.execute("SELECT * FROM bot_outbox WHERE kind = 'fch_hot'").fetchall()}
    assert set(rows) == {e, f, g}
    con.execute("INSERT INTO fchan_hearts (post_id, user_id) VALUES (1, ?)", (e,))
    assert outbox._render(con, {**rows[e], "lang": "ru", "tg_id": 5}) is None   # reacted meanwhile
    assert outbox._render(con, {**rows[f], "lang": "ru", "tg_id": 6}) is not None
    t[0] += 3600
    assert outbox._render(con, {**rows[f], "lang": "ru", "tg_id": 6}) is None   # the hour's talk is over


@pytest.mark.parametrize("anon", [0, 1])
def test_blocked_author_hot_notice_matches_feed_visibility(env, monkeypatch, anon):
    con, ids, t = world(env, monkeypatch)
    a, b, c_, d, e, f, _ = ids
    con.execute("UPDATE fchan_posts SET anon = ? WHERE id = 1", (anon,))
    for who in (b, c_, d):
        comment(con, 1, who, t[0])
    con.execute("INSERT INTO blocks (user_id, blocked_id, created_at) VALUES (?, ?, ?)", (e, a, t[0]))
    tick(con, t)
    assert (e in queued(con, "fch_hot")) == bool(anon)
    row = dict(con.execute("SELECT * FROM bot_outbox WHERE kind = 'fch_hot' AND user_id = ?", (f,)).fetchone())
    assert outbox._render(con, {**row, "lang": "ru", "tg_id": 6}) is not None
    con.execute("INSERT INTO blocks (user_id, blocked_id, created_at) VALUES (?, ?, ?)", (f, a, t[0]))
    assert (outbox._render(con, {**row, "lang": "ru", "tg_id": 6}) is not None) == bool(anon)


def test_nothing_queued_at_night(env, monkeypatch):
    con, ids, t = world(env, monkeypatch)
    t[0] = logic.core.day_start(T) + 23 * 3600
    for who in ids[1:4]:
        comment(con, 1, who, t[0])
    tick(con, t)
    assert queued(con, "fch_hot") == []            # 23:05: quiet hours
    t[0] = logic.core.day_start(T) + 86400 + 9 * 3600
    for who in ids[1:4]:
        comment(con, 1, who, t[0])
    tick(con, t)
    assert queued(con, "fch_hot") == ids[4:]       # 09:05: the morning's hot post goes out


def test_texts_open_with_an_emoji():
    for lang in ("ru", "kk", "en"):
        for kind in ("fch_hot", "fch_reactions"):
            text, button = texts.bot_message(lang, kind, n=5)
            assert not text[0].isalnum() and ord(text[0]) > 0x2000 and button and text.count("\n") <= 1, (lang, kind)
