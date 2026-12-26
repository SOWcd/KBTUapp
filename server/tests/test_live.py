"""Open phones hear a change within about a second (kbtu/live.py, GET /api/live, migration 340's triggers): what is told
and what never is (anything only its author sees, who, when), the answers of a log too far behind, and what a waiting
phone costs."""
from __future__ import annotations

import asyncio
import contextlib
import os
import signal
import socket
import subprocess
import sys
import time
import warnings
from base64 import b64encode
from pathlib import Path

import httpx

from kbtu import app as server, bot, db, live, logic, outbox, outbox_chores
from kbtu.logic import web_auth
from test_core import env, login, tma  # noqa: F401  (env: the fixture)
from test_fchan_replies import Tg, gate, note, world
from test_fchannel import setup, tick
from helpers import _club_event


def ask(c, who: int, since: int | None = None) -> dict:
    r = c.get("/api/live" + ("" if since is None else f"?since={since}"), headers=tma(who))
    assert r.status_code == 200, r.text
    return r.json()


def quick(monkeypatch) -> None:
    """Nothing new: answered at once instead of in HOLD seconds."""
    monkeypatch.setattr(live, "HOLD", 0.05)


def test_forum_changes_reach_another_phone(env, monkeypatch):
    """A post, a reaction, a comment, an edit and a deletion of one student, each as the other's next answer."""
    quick(monkeypatch)
    c, cfg, _, _ = setup(env, monkeypatch)
    login(c, 1, "ann"), login(c, 2, "bob")
    con, tg = db.connect(cfg.db_path), Tg()
    first = ask(c, 2)
    assert first["reset"] and set(first) == {"seq", "reset", "latest"}
    seq = first["seq"]

    def news() -> dict:
        nonlocal seq
        got = ask(c, 2, seq)
        assert got["seq"] > seq and "reset" not in got
        seq = got["seq"]
        assert ask(c, 2, seq) == {"seq": seq, "posts": [], "gone": [], "topics": {}}  # told once
        return got

    pid = c.post("/api/forum-posts", headers=tma(1), json={"body": "Lost a black umbrella in the library"}).json()["id"]
    tick(cfg, tg, con)
    got = news()
    assert got["posts"] == [c.get(f"/api/forum-posts/feed/post/{pid}", headers=tma(2)).json()]  # the card as the feed has it
    assert c.put(f"/api/forum-posts/{pid}/react", headers=tma(1), json={"emoji": "\U0001f525"}).status_code == 200
    (card,) = news()["posts"]
    assert card["picks"] == [{"emoji": "\U0001f525", "n": 1}] and card["pick"] is None  # the count, not whose
    mid = con.execute("SELECT tg_msg FROM fchan_posts WHERE id = ?", (pid,)).fetchone()[0]
    con.execute("INSERT INTO meta (key, value) VALUES (?, '55')", (f"fchcopy:{mid}",))
    gate(cfg, tg, con, note(60, 1))
    got = news()
    assert got["topics"] == {"fc": [pid]} and got["posts"][0]["comments"] == 1
    assert c.post(f"/api/forum-posts/{pid}/edit", headers=tma(1), json={"body": "Found the black umbrella, thanks"}).json()["state"] == "done"
    (card,) = news()["posts"]
    assert card["body"] == "Found the black umbrella, thanks" and card["edited"] is True
    assert c.delete(f"/api/forum-posts/{pid}", headers=tma(1)).status_code == 204
    got = news()
    assert got["gone"] == [pid] and got["posts"] == []
    con.close()


def test_nothing_about_an_anonymous_author_leaks(env, monkeypatch):
    """What only its author sees moves nothing, not even the number (a gap would tell someone is writing right now), and
    what is told of an anonymous post is the feed's own card: no account, no moment of the author's."""
    quick(monkeypatch)
    c, cfg, said, _ = setup(env, monkeypatch, verdict="threat")
    login(c, 1, "ann"), login(c, 2, "bob")
    con = db.connect(cfg.db_path)
    assert [r[1] for r in con.execute("PRAGMA table_info(live_log)")] == ["seq", "topic", "ref"]  # no who, no when
    seq = ask(c, 2)["seq"]
    quiet = {"seq": seq, "posts": [], "gone": [], "topics": {}}
    p = c.post("/api/forum-posts", headers=tma(1), json={"body": "Secret confession here", "anon": True}).json()
    assert con.execute("SELECT status FROM fchan_posts WHERE id = ?", (p["id"],)).fetchone()[0] == "hidden"  # by the AI, unsent
    assert ask(c, 2, seq) == quiet == ask(c, 1, seq)
    assert c.delete(f"/api/forum-posts/{p['id']}", headers=tma(1)).status_code == 204
    assert ask(c, 2, seq) == quiet
    said["word"] = "ok"
    p = c.post("/api/forum-posts", headers=tma(1), json={"body": "Another confession here", "anon": True}).json()
    assert p["status"] == "live" and ask(c, 2, seq) == quiet  # let out, not in the channel yet
    con.execute("UPDATE fchan_posts SET created_at = created_at - 500 WHERE id = ?", (p["id"],))
    tick(cfg, Tg(), con)
    r = c.get(f"/api/live?since={seq}", headers=tma(2))
    (card,) = r.json()["posts"]
    assert card == c.get(f"/api/forum-posts/feed/post/{p['id']}", headers=tma(2)).json()
    assert card["person"] is None and card["mine"] is False and card["faces"] == []
    written = con.execute("SELECT created_at FROM fchan_posts WHERE id = ?", (p["id"],)).fetchone()[0]
    assert str(written) not in r.text and "Testov" not in r.text and "Ann" not in r.text and "user" not in r.text
    # taken down by a moderator with a reaction on it, then swept 30 days after it was written (or deleted by its author):
    # the row's end would tell the hour of writing
    con.execute("INSERT INTO fchan_hearts (post_id, user_id) VALUES (?, 1)", (p["id"],))
    con.execute("UPDATE fchan_posts SET status = 'hidden' WHERE id = ?", (p["id"],))
    seq = ask(c, 2, r.json()["seq"])["seq"]
    con.execute("DELETE FROM fchan_posts WHERE id = ?", (p["id"],))
    assert not con.execute("SELECT 1 FROM fchan_hearts").fetchone() and ask(c, 2, seq)["seq"] == seq
    con.close()


def test_held_comment_is_told_only_once_out(env, monkeypatch):
    quick(monkeypatch)
    w = world(env, monkeypatch, word="person")
    seq = ask(w.c, 1)["seq"]
    r = w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": "Ask the teacher about it", "anon": True}).json()
    assert r["state"] == "soon" and ask(w.c, 1, seq)["seq"] == seq                       # the AI's note on it moves nothing
    assert logic.fchannel.waiting(w.con) == {("reply", r["id"])}  # what cuts the bot's rest short
    tick(w.cfg, w.tg, w.con)
    got = ask(w.c, 1, seq)
    assert got["topics"] == {"fc": [w.pid]} and got["posts"][0]["comments"] == 2
    mask = {"avatar": None, "name": "", "birthdayToday": False}
    assert mask in got["posts"][0]["faces"]
    assert w.c.delete(f"/api/forum-replies/{r['id']}", headers=tma(2)).status_code == 204
    got = ask(w.c, 1, got["seq"])
    assert got["topics"] == {"fc": [w.pid]} and mask not in got["posts"][0]["faces"]  # off the open cards at once


def test_far_behind_starts_over_and_the_log_stays_small(env, monkeypatch):
    quick(monkeypatch)
    c, cfg, _, _ = setup(env, monkeypatch)
    login(c, 1, "ann")
    con = db.connect(cfg.db_path)
    con.execute("INSERT INTO live_log (topic, ref) VALUES ('ev', 0)")
    seq = ask(c, 1)["seq"]
    con.executemany("INSERT INTO live_log (topic, ref) VALUES ('fp', ?)", [(i,) for i in range(live.CARDS + 1)])
    assert ask(c, 1, seq)["reset"]  # more cards than a first page is worth
    con.executemany("INSERT INTO live_log (topic, ref) VALUES ('ev', 0)", [()] * 5000)
    assert con.execute("SELECT COUNT(*) FROM live_log").fetchone()[0] <= 2256
    now = ask(c, 1, seq)
    assert now["reset"] and now["seq"] == live.head(con)
    assert ask(c, 1, now["seq"] + 10)["reset"]  # a number from another database (a restore)
    assert c.get(f"/api/live?since={seq}").status_code == 403
    con.close()


def test_events_news_and_their_comments(env, monkeypatch):
    quick(monkeypatch)
    c, cfg = env
    ann = login(c, 1, "ann")
    con = db.connect(cfg.db_path)
    _club_event(con, ann["id"], status="draft")
    seq = ask(c, 1)["seq"]

    def told(sql: str, *args) -> dict:
        nonlocal seq
        con.execute(sql, args)
        got = ask(c, 1, seq)
        seq = got["seq"]
        return got["topics"]
    assert told("UPDATE events SET title = 'Quiet draft' WHERE id = 1") == {}
    assert told("UPDATE events SET status = 'published' WHERE id = 1") == {"ev": [0]}
    assert told("UPDATE events SET channel_msg = 5 WHERE id = 1") == {}
    assert told("INSERT INTO posts (id, org_id, title, created_at) VALUES (7, 1, 'News', 0)") == {"po": [0]}
    assert told("UPDATE posts SET tg_views = 9, pinned = 0 WHERE id = 7") == {}
    assert told("INSERT INTO comments (post_id, user_id, body, created_at) VALUES (7, ?, 'Nice', 0)", ann["id"]) == {"cp": [7]}
    assert told("INSERT INTO comments (event_id, user_id, body, created_at) VALUES (1, ?, 'When?', 0)", ann["id"]) == {"ce": [1]}
    assert told("UPDATE comments SET deleted_at = 1 WHERE event_id = 1") == {"ce": [1]}
    con.close()


def test_the_server_never_kept_a_new_post_back(env, monkeypatch):
    """The feed's snapshots (fchan_feed_pages) freeze the pages after the first, never the first: a new post is on it at once."""
    c, cfg, _, _ = setup(env, monkeypatch)
    login(c, 1, "ann"), login(c, 2, "bob")
    con = db.connect(cfg.db_path)
    con.executemany("INSERT INTO fchan_posts (id, user_id, body, status, tg_msg, created_at, posted_at) VALUES (?, 1, 'Old words', 'live', ?, 1, 1)",
                    [(i, i) for i in range(1, 61)])
    page = c.get("/api/forum-posts/feed/page", headers=tma(2)).json()
    assert page["cursor"] and con.execute("SELECT COUNT(*) FROM fchan_feed_pages").fetchone()[0] == 1
    con.execute("INSERT INTO fchan_posts (id, user_id, body, status, tg_msg, created_at, posted_at) VALUES (99, 1, 'New words', 'live', 99, 2, 2)")
    assert c.get("/api/forum-posts/feed/page", headers=tma(2)).json()["posts"][0]["id"] == 99
    con.close()


def test_a_broadcast_does_not_hold_a_post_back(env, monkeypatch):
    """The forum's round runs between a long queue's batches too, and a post newly let out ends the bot's rest."""
    c, cfg, _, _ = setup(env, monkeypatch)
    login(c, 1, "ann")
    con, done = db.connect(cfg.db_path), []

    async def batch(cfg, http, con, due):
        done.append("batch")
        return True

    async def forum(cfg, http, con):
        done.append("forum")
    left = [outbox.BATCH, outbox.BATCH, 3]
    monkeypatch.setattr(outbox, "_due", lambda con: [None] * left.pop(0))
    monkeypatch.setattr(outbox, "_batch", batch)
    monkeypatch.setattr(outbox_chores, "forum", forum)
    asyncio.run(outbox.send_due(cfg, None))
    assert done == ["forum", "batch", "forum", "batch", "forum", "batch"]

    monkeypatch.setattr(bot, "POLL", 20)
    monkeypatch.setattr(bot, "LOOK", 0.02)

    async def rest() -> float:
        t = time.monotonic()
        resting = asyncio.create_task(bot._rest(cfg))
        await asyncio.sleep(0.1)
        assert not resting.done()
        con.execute("INSERT INTO fchan_posts (user_id, body, status, created_at) VALUES (1, 'Just let out', 'live', 1)")
        await asyncio.wait_for(resting, 10)
        return time.monotonic() - t
    assert asyncio.run(rest()) < 10
    con.close()


PHONES = 200


def test_two_hundred_open_phones(env, monkeypatch):
    """Two workers on one database, 200 phones waiting: idle they hold no connection and read nothing each; a reaction
    written through one worker reaches all of them within 2 s; a worker that stops lets its phones go at once."""
    c, cfg, _, _ = setup(env, monkeypatch)
    for who in range(1, PHONES + 1):
        c.get("/api/me", headers=tma(who))
    login(c, 1, "ann")
    con = db.connect(cfg.db_path)
    con.execute("INSERT INTO fchan_posts (id, user_id, body, status, tg_msg, created_at, posted_at) VALUES (5, 1, 'Hello', 'live', 5, 1, 1)")
    seq = live.head(con)
    held = [0, 0]
    real = db.Pool.conn

    @contextlib.contextmanager
    def counted(pool):  # a pool's connection, counted while out
        held[0] += 1
        held[1] += 1
        try:
            with real(pool) as con:
                yield con
        finally:
            held[0] -= 1
    monkeypatch.setattr(db.Pool, "conn", counted)

    async def go() -> None:
        workers = [server.create(cfg) for _ in range(2)]
        https = [httpx.AsyncClient(transport=httpx.ASGITransport(app=w), base_url="http://t", timeout=60) for w in workers]
        wrote = [0.0]

        async def phone(who: int, since: int) -> tuple[float, dict]:
            r = await https[who % 2].get(f"/api/live?since={since}", headers=tma(who))
            return time.monotonic() - wrote[0], r.json()

        async def settled() -> None:
            async with asyncio.timeout(60):
                while sum(len(w.state.live.waits) for w in workers) < PHONES or held[0] > 2:
                    await asyncio.sleep(0.02)
        phones = [asyncio.create_task(phone(who, seq)) for who in range(1, PHONES + 1)]
        await settled()
        out, cpu = held[1], time.process_time()
        await asyncio.sleep(2)
        idle = time.process_time() - cpu
        assert held == [2, out]  # one connection per worker for its look at the log, none for a phone; none taken meanwhile
        cpu, wrote[0] = time.process_time(), time.monotonic()
        r = await https[0].put("/api/forum-posts/5/react", headers=tma(1), json={"emoji": "\U0001f525"})
        assert r.status_code == 200, r.text
        got = await asyncio.gather(*phones)
        spent = time.process_time() - cpu
        assert all(g["posts"][0]["hearts"] == 1 for _, g in got)
        last = max(t for t, _ in got)
        # a warning: CI's summary shows it from any worker, a print would be lost
        warnings.warn(f"live cost: {PHONES} phones; idle CPU {idle / 2 * 1000 / PHONES:.3f} ms per phone-second; one change: "
                      f"{spent * 1000 / PHONES:.2f} ms CPU per phone, the last told after {last:.2f} s")
        assert last < 2 + spent  # two workers here share one Python process: its CPU time is the queue
        phones = [asyncio.create_task(phone(who, got[0][1]["seq"])) for who in range(1, PHONES + 1)]
        await settled()
        t = time.monotonic()
        for w in workers:
            w.state.live.close()
        await asyncio.gather(*phones)
        assert time.monotonic() - t < 10 < live.HOLD
        for h in https:
            await h.aclose()
    asyncio.run(go())
    con.close()


def test_a_persons_newest_wait_is_never_refused(env):
    """A phone going away and back leaves dead waits behind; the seventh lets the oldest go."""
    _, cfg = env

    async def go() -> None:
        w = live.Live(db.Pool(cfg.db_path))
        waits = [asyncio.create_task(w.wait(who, 10**9)) for who in (2, *[1] * (live.PER_PERSON + 1))]
        await asyncio.wait(waits, return_when=asyncio.FIRST_COMPLETED)
        assert [t.done() for t in waits] == [False, True] + [False] * live.PER_PERSON
        w.close()
        await asyncio.gather(*waits)
        assert not w.waits
    asyncio.run(go())


def test_a_browser_session_writes_nothing_while_it_waits(env, monkeypatch):
    quick(monkeypatch)
    c, cfg = env
    ann = login(c, 1, "ann")
    con = db.connect(cfg.db_path)
    t = logic.now()
    con.execute("INSERT INTO web_sessions (digest, user_id, created_at, last_used_at) VALUES (?, ?, ?, ?)", (web_auth._digest("ab" * 32), ann["id"], t - 60, t - 30))
    used = lambda: con.execute("SELECT last_used_at FROM web_sessions").fetchone()[0]  # noqa: E731
    head = {"X-KBTU": "1", "Cookie": f"{web_auth.COOKIE}={'ab' * 32}"}
    assert c.get("/api/live", headers=head).status_code == 200 and used() == t - 30
    con.execute("UPDATE web_sessions SET last_used_at = ?", (t - server.SEEN_EVERY - 1,))
    assert c.get("/api/live", headers=head).status_code == 200 and used() >= t  # an app left open stays signed in
    con.execute("UPDATE web_sessions SET last_used_at = ?", (t - 30,))
    r = c.get("/api/events", headers=head)
    assert r.status_code == 200 and used() == t - 30 and "set-cookie" not in r.headers  # nor does each read of a launch
    con.close()


def test_a_deploy_does_not_wait_for_open_phones(env):
    """The stop signal answers the waiting phones first: uvicorn holds the shutdown for open requests, and the bot's own
    wind-down comes after it."""
    _, cfg = env
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "kbtu.app:create", "--factory", "--port", str(port), "--log-level", "warning"],
                            cwd=Path(__file__).parents[1], env={**os.environ, "DB_PATH": cfg.db_path, "BOT_TOKEN": cfg.bot_token, "BACKGROUND": "0", "ADMIN_TG_IDS": "",
                                                                "TOKEN_KEY": b64encode(cfg.token_key).decode(), "WEB_DIST": cfg.web_dist})

    async def go() -> None:
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", timeout=60) as http:
            for _ in range(300):
                try:
                    if (await http.get("/healthz")).status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(0.2)
            seq = (await http.get("/api/live", headers=tma(1))).json()["seq"]
            waiting = asyncio.create_task(http.get(f"/api/live?since={seq}", headers=tma(1)))
            await asyncio.sleep(1)
            assert not waiting.done()
            t = time.monotonic()
            proc.send_signal(signal.SIGTERM)
            assert (await waiting).json()["seq"] == seq
            await asyncio.to_thread(proc.wait, 20)
            assert time.monotonic() - t < 15 < live.HOLD
    try:
        asyncio.run(go())
    finally:
        proc.kill()
