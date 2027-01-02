"""The bot sends each message once and keeps going when one part fails: a busy database at a delivered message's
mark, one message's failure beside other chats' sends, a failing chore before the queue, a channel post whose answer
was lost."""
import asyncio
import dataclasses
import json
import sqlite3
import time

import httpx

from kbtu import chores, db, logic, outbox, outbox_chores
from helpers import env, ev_row, login, new_club, tma  # noqa: F401  (env: the fixture)


def _queue(c, cfg, *tgs: int):
    """seat_free for each Telegram id, all due now."""
    con = db.connect(cfg.db_path)
    for tg in tgs:
        login(c, tg, f"u{tg}")
    con.execute("UPDATE users SET can_dm = 1")
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (1, 'it', 'club', 'IT Club', 'IT', 'laptop_3d', 0)")
    ev_row(con, 20003, title="Hack", start=int(time.time()) + 86400)
    for tg in tgs:
        uid = con.execute("SELECT id FROM users WHERE tg_id = ?", (tg,)).fetchone()[0]
        con.execute("INSERT INTO registrations (event_id, user_id, status, ticket_code, created_at, updated_at) VALUES (20003, ?, 'going', ?, 0, 0)", (uid, f"T{tg}"))
        con.execute("INSERT INTO bot_outbox (user_id, kind, ref, send_after) VALUES (?, 'seat_free', 'event:20003', 0)", (uid,))
    return con


def _round(cfg, sent: list, slow: int | None = None):
    async def telegram(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if body.get("chat_id") == slow:
            await asyncio.sleep(0.3)  # still in flight when the other chat's message fails
        sent.append(body["chat_id"])
        return httpx.Response(200, json={"ok": True, "result": {"message_id": len(sent), "date": int(time.time())}})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(telegram)) as http:
            await outbox.send_due(cfg, http)
    asyncio.run(go())


def _leases_over(con):
    con.execute("UPDATE bot_outbox SET send_after = 0 WHERE sent_at IS NULL AND error IS NULL")


def test_busy_database_at_the_mark_sends_once(env, monkeypatch):
    """Telegram took the message, then the database was busy for the mark: waited out, not sent again after the lease."""
    c, cfg = env
    con = _queue(c, cfg, 10)
    real, calls = outbox._answered, []

    def busy_once(*a):
        calls.append(1)
        if len(calls) == 1:
            raise sqlite3.OperationalError("database is locked")
        return real(*a)
    monkeypatch.setattr(outbox, "_answered", busy_once)
    monkeypatch.setattr(outbox, "MARK_AGAIN", (0, 0))
    sent: list = []
    _round(cfg, sent)
    _leases_over(con)
    _round(cfg, sent)
    assert sent == [10] and len(calls) == 2
    assert con.execute("SELECT sent_at IS NOT NULL FROM bot_outbox").fetchone()[0] == 1


def test_full_disk_at_the_mark_sends_once(env, monkeypatch):
    """Telegram took the message and the disk had no room for its mark: it stays held, for the next process too."""
    c, cfg = env
    con = _queue(c, cfg, 10)
    real, calls = outbox._answered, []

    def full_once(*a):
        calls.append(1)
        if len(calls) == 1:
            raise sqlite3.OperationalError("database or disk is full")
        return real(*a)
    monkeypatch.setattr(outbox, "_answered", full_once)
    sent: list = []
    _round(cfg, sent)
    _leases_over(con)
    _round(cfg, sent)
    assert sent == [10] and len(calls) == 1
    assert con.execute("SELECT sent_at, error FROM bot_outbox").fetchone()[:] == (None, "attempted")


def test_full_disk_sends_nothing(env, monkeypatch):
    c, cfg = env
    _queue(c, cfg, 10)
    posted, sent = [], []

    async def post(*_):
        posted.append(1)
    monkeypatch.setattr(outbox_chores, "post_channel", post)
    with monkeypatch.context() as full:
        full.setattr(db, "room", lambda _: False)
        _round(cfg, sent)
    assert sent == posted == []
    _round(cfg, sent)
    assert sent == [10] and posted == [1]


def test_one_failing_message_leaves_other_chats_sends_alone(env, monkeypatch, caplog):
    """A bug in one chat's message used to cancel the batch: other chats' sends in flight lost their answers and went
    again after the lease. Now only that message stays held."""
    c, cfg = env
    con = _queue(c, cfg, 10, 11)
    real = outbox._answered

    def broken(con_, m, *a):
        if m["tg_id"] == 10:
            raise RuntimeError("bug")
        return real(con_, m, *a)
    monkeypatch.setattr(outbox, "_answered", broken)
    sent: list = []
    _round(cfg, sent, slow=11)
    assert sorted(sent) == [10, 11] and "postman: row" in caplog.text
    monkeypatch.setattr(outbox, "_answered", real)
    _leases_over(con)
    sent.clear()
    _round(cfg, sent)
    assert sent == []  # Telegram took both; the unmarked one is held
    assert [r[0] for r in con.execute("SELECT error FROM bot_outbox WHERE sent_at IS NULL")] == ["attempted"]


def test_failing_chore_does_not_hold_the_queue(env, monkeypatch, caplog):
    """The events channel down (or any chore failing) used to end the round before the queue: no notification went."""
    c, cfg = env
    con = _queue(c, cfg, 10)

    async def down(*_):
        raise httpx.ConnectError("down")
    monkeypatch.setattr(outbox_chores, "post_channel", down)
    sent: list = []
    _round(cfg, sent)
    assert sent == [10] and "postman chore channel" in caplog.text
    assert con.execute("SELECT sent_at IS NOT NULL FROM bot_outbox").fetchone()[0] == 1


def test_busy_database_at_a_periodic_turn_does_not_hold_the_queue(env, monkeypatch, caplog):
    """logic._once (the hourly/daily turns) raising "database is locked" used to end the round before the queue."""
    c, cfg = env
    con = _queue(c, cfg, 10)

    def locked(*_):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(logic, "_once", locked)
    sent: list = []
    _round(cfg, sent)
    assert sent == [10] and "postman chore yt_hour" in caplog.text


def test_channel_post_with_a_lost_answer_is_not_posted_again(env, con):
    """Telegram took the post but its answer timed out: the next rounds don't post it again (they did, every 2 s);
    a connection that never opened tries again."""
    c, cfg = env
    login(c, 20, "pres")
    oid = new_club(con, "Chess", True, con.execute("SELECT id FROM users WHERE tg_id = 20").fetchone()[0])
    ev = {"place": "Atrium", "startsAt": int(time.time()) + 7 * 86400, "emoji": "crown_3d", "color": "#3B6BFF", "seats": 50, "title": "Quiz"}
    eid = c.post(f"/api/orgs/{oid}/events", headers=tma(20), json=ev).json()["id"]
    c.post(f"/api/events/{eid}/publish", headers=tma(20))
    cfg2 = dataclasses.replace(cfg, events_channel="@KBTUevents")
    tries, failure = [], httpx.ConnectError("refused")

    def telegram(request: httpx.Request) -> httpx.Response:
        tries.append(1)
        if isinstance(failure, httpx.Response):
            return failure
        if failure:
            raise failure
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 9}})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(telegram)) as http:
            await chores.post_channel(cfg2, http, con)
    asyncio.run(go())
    assert len(logic.channel_due(con, cfg.bot_username)) == 1  # never reached Telegram: still due
    failure = asyncio.CancelledError()  # a deploy cuts the postman mid-send: it may be in the channel
    con.execute("UPDATE events SET title = 'Quiz night' WHERE id = ?", (eid,))
    try:
        asyncio.run(go())
    except asyncio.CancelledError:
        pass
    assert logic.channel_due(con, cfg.bot_username) == []
    con.execute("UPDATE events SET title = 'Quiz' WHERE id = ?", (eid,))  # changed: it goes again
    failure = httpx.ReadTimeout("slow")
    asyncio.run(go())
    assert logic.channel_due(con, cfg.bot_username) == []  # may be posted: not again
    n = len(tries)
    failure = None
    asyncio.run(go())
    assert len(tries) == n

    for title, failure in (
        ("Quiz at noon", httpx.Response(502, json={"description": "Bad Gateway"})),
        ("Quiz on Friday", httpx.Response(200, json={"ok": False, "error_code": 502})),
    ):
        con.execute("UPDATE events SET title = ? WHERE id = ?", (title, eid))
        n = len(tries)
        asyncio.run(go())
        asyncio.run(go())
        assert len(tries) == n + 1

    con.execute("UPDATE events SET title = 'Quiz tomorrow' WHERE id = ?", (eid,))
    for code in (403, "refused"):
        failure = httpx.Response(403, json={"ok": False, "error_code": code})
        asyncio.run(go())
        assert len(logic.channel_due(con, cfg.bot_username)) == 1
