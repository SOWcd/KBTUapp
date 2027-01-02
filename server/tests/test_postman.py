"""The postman sends side by side under Telegram's cap: a fake Telegram that answers slowly counts what overlaps."""
import asyncio
import json
import sqlite3
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from kbtu import db, outbox, outbox_chores, texts
from test_core import env, ev_row  # noqa: F401  (env: the fixture)
from test_tgcomments import Telegram as TgcTelegram  # the bot's answers as the comments' tests fake them


URL = "https://t.me/example_channel/42"
LATENCY = 0.15  # each fake answer takes this long: one at a time would be ~7 a second


@pytest.fixture
def queue(env, monkeypatch):
    """40 people with one broadcast each, and person 1 with three (queued in this order)."""
    _, cfg = env
    monkeypatch.setattr(outbox_chores, "_chores", lambda *_: None)
    con = db.connect(cfg.db_path)
    try:
        for tg in range(1, 41):
            con.execute("INSERT INTO users (tg_id, lang, can_dm, role, created_at, seen_at) VALUES (?, 'en', 1, 'user', 0, 0)", (tg,))
        uid = lambda tg: con.execute("SELECT id FROM users WHERE tg_id = ?", (tg,)).fetchone()[0]  # noqa: E731
        put = "INSERT INTO bot_outbox (user_id, kind, ref, payload, send_after) VALUES (?, 'app_broadcast', ?, ?, 0)"
        for ref in ("app_home", "acoustic", "research_launch"):
            con.execute(put, (uid(1), ref, json.dumps({"url": URL})))
        for tg in range(2, 41):
            con.execute(put, (uid(tg), "app_home", json.dumps({"url": URL})))
        yield con, cfg
    finally:
        con.close()


class Telegram:
    """sendMessage answered after LATENCY; what started when, and how many were in flight at most."""

    def __init__(self, answer=None):
        self.starts: list[tuple[float, int, str]] = []
        self.busy: dict[int, int] = {}
        self.flying = self.most = 0
        self.answer = answer or (lambda n, body: httpx.Response(200, json={"ok": True, "result": {"message_id": n}}))

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/sendMessage")
        body = json.loads(request.content)
        chat = body["chat_id"]
        self.starts.append((time.monotonic(), chat, body["text"]))
        n = len(self.starts)
        assert not self.busy.get(chat), "two messages to one chat at once"
        self.busy[chat] = 1
        self.flying += 1
        self.most = max(self.most, self.flying)
        try:
            await asyncio.sleep(LATENCY)
            return self.answer(n, body)
        finally:
            self.flying -= 1
            self.busy[chat] = 0


def _round(cfg, tg) -> None:
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(tg)) as http:
            await outbox.send_due(cfg, http)
    asyncio.run(go())


def _state(con) -> dict[str, int]:
    return dict(con.execute("""SELECT CASE WHEN sent_at IS NOT NULL THEN 'sent' WHEN error IS NOT NULL THEN 'error'
        WHEN send_after > 0 THEN 'taken' ELSE 'queued' END, COUNT(*) FROM bot_outbox GROUP BY 1""").fetchall())


def test_due_prioritizes_notices_during_a_broadcast_in_chat_order(con, monkeypatch):
    monkeypatch.setattr(outbox, "now", lambda: 20)
    last_chat = outbox.BATCH + 5
    con.executemany("INSERT INTO users (id, tg_id, created_at, seen_at) VALUES (?, ?, 0, 0)",
                    [(chat, chat) for chat in range(1, last_chat + 1)])
    con.execute("""INSERT INTO bot_outbox (user_id, kind, ref, send_after)
        SELECT id, 'app_broadcast', 'app_home', 0 FROM users ORDER BY id""")
    con.executemany("INSERT INTO bot_outbox (user_id, kind, ref, send_after) VALUES (?, ?, ?, ?)", [
        (last_chat, "broadcast", "post:1", 10),
        (last_chat, "seat_hold", "event:1", 10),
        (last_chat, "door_open", "event:1", 11),
        (last_chat, "remind_2h", "event:1", 12),
        (1, "remind_2h", "event:2", 21),
    ])

    due = [(m["tg_id"], m["kind"]) for m in outbox._due(con)]
    assert len(due) == outbox.BATCH
    assert due[:5] == [(last_chat, kind) for kind in ("app_broadcast", "broadcast", "seat_hold", "door_open", "remind_2h")]
    assert due[5:] == [(chat, "app_broadcast") for chat in range(1, outbox.BATCH - 4)]


def test_side_by_side_under_the_cap(queue):
    con, cfg = queue
    tg = Telegram()
    began = time.monotonic()
    _round(cfg, tg)
    took = time.monotonic() - began
    assert _state(con) == {"sent": 42}
    assert sorted(c for _, c, _ in tg.starts) == sorted([1, 1, 1, *range(2, 41)])  # each once
    assert 1 < tg.most <= outbox.SENDERS  # side by side, not one at a time
    starts = [t for t, _, _ in tg.starts]
    assert all(b - a >= 1 for a, b in zip(starts, starts[30:]))  # never Telegram's 30 in a second (25 planned: room for the database's turns)
    assert took < 42 * LATENCY / 2  # far faster than one at a time
    first = [text for _, c, text in tg.starts if c == 1]  # person 1's three: in the queue's order, never together (Telegram asserts)
    assert first == [texts.bot_message("en", ref)[0] for ref in ("app_home", "acoustic", "research_launch")]


def test_429_stops_everyone_and_nothing_goes_twice(queue, monkeypatch):
    con, cfg = queue
    now = 1_700_000_000
    monkeypatch.setattr(outbox, "now", lambda: now)
    monkeypatch.setattr(outbox, "time", SimpleNamespace(monotonic=lambda: 0))
    monkeypatch.setattr(outbox, "GAP", 0)  # pacing is covered by test_side_by_side_under_the_cap
    nap, waits = asyncio.sleep, []

    async def sleep(delay):
        if delay > 0:
            waits.append(delay)
        await nap(0)

    monkeypatch.setattr(asyncio, "sleep", sleep)
    pending = {(m["tg_id"], texts.bot_message("en", m["ref"])[0]): m["id"] for m in outbox._due(con)}
    attempts = []

    def telegram(request):
        assert request.url.path.endswith("/sendMessage")
        body = json.loads(request.content)
        attempts.append((body["chat_id"], body["text"]))
        if len(attempts) == 5:
            return httpx.Response(429, json={"ok": False, "error_code": 429, "parameters": {"retry_after": 1}})
        return httpx.Response(200, json={"ok": True, "result": {"message_id": len(attempts)}})

    _round(cfg, telegram)
    assert waits == [1] and len(attempts) == 5
    st = _state(con)
    assert st["sent"] == 4 and st["queued"] > 0 and "error" not in st
    refused = pending[attempts[-1]]
    lease = con.execute("SELECT send_after FROM bot_outbox WHERE id = ? AND sent_at IS NULL", (refused,)).fetchone()
    assert lease is not None and lease[0] == now + outbox.LEASE

    now += outbox.LEASE  # the refused row and any other rows claimed before the halt are due again
    _round(cfg, telegram)
    assert _state(con) == {"sent": 42}
    assert sorted(attempts[:4] + attempts[5:]) == sorted(pending)  # every row sent exactly once in all


def test_network_down_leaves_the_rest_queued(queue, monkeypatch):
    con, cfg = queue
    monkeypatch.setattr(outbox, "GAP", 0)  # pacing is covered by test_side_by_side_under_the_cap
    full, failed = asyncio.Event(), asyncio.Event()
    starts = []

    async def telegram(request):
        assert request.url.path.endswith("/sendMessage")
        starts.append(json.loads(request.content))
        n = len(starts)
        if n == outbox.SENDERS:
            full.set()
        if n == 3:
            # Every sender has reached Telegram before the failure; none is still claiming a row or waiting
            # at the send gate. Real sleeps raced that window and left extra unsent rows under their leases.
            await full.wait()
            failed.set()
            raise httpx.ConnectError("down")
        await failed.wait()  # the third request sets halt before any successful sender can take another row
        return httpx.Response(200, json={"ok": True, "result": {"message_id": n}})

    _round(cfg, telegram)
    st = _state(con)
    assert st["sent"] == len(starts) - 1 and st["taken"] == 1 and st["queued"] == 42 - len(starts)
    assert len(starts) == outbox.SENDERS < 42


@pytest.fixture
def notice(env, request):
    _, cfg = env
    con = db.connect(cfg.db_path)
    kind = request.param
    try:
        con.executemany("""INSERT INTO users (id, tg_id, lang, can_dm, created_at, seen_at)
            VALUES (?, ?, 'en', 1, 0, 0)""", [(1, 10), (2, 20)])
        con.execute("""INSERT INTO contacts (id, from_id, to_id, status, token, created_at)
            VALUES (1, 1, 2, ?, 'token', 0)""", ("accepted" if kind == "contact_ok" else "pending",))
        con.execute("""INSERT INTO tgc_comments (id, chat_id, msg_id, author_id, author_tg, body, status, review, created_at)
            VALUES (1, -100, 50, 1, 10, 'My own words', ?, ?, 0)""",
                    ("restored" if kind == "tgc_back" else "deleted", int(kind == "tgc_removed")))
        ref = {"contact_ask": "ct:1:token", "contact_ok": "co:1:to:token", "app_broadcast": "app_home"}.get(kind, "tr:1")
        con.execute("INSERT INTO bot_outbox (user_id, kind, ref, payload, send_after) VALUES (?, ?, ?, ?, 0)",
                    (2 if kind == "contact_ask" else 1, kind, ref, json.dumps({"url": "https://t.me/example_channel/42"})))
        yield con, cfg
    finally:
        con.close()


def batch(con, cfg, telegram, due=None):
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(telegram)) as http:
            return await outbox._batch(cfg, http, con, outbox._due(con) if due is None else due)
    return asyncio.run(go())


def state(con):
    return tuple(con.execute("SELECT sent_at IS NOT NULL, error FROM bot_outbox").fetchone())


def test_stale_notices_do_not_use_a_matching_event(env, con, monkeypatch):
    _, cfg = env
    monkeypatch.setattr(outbox, "GAP", 0)
    monkeypatch.setattr(outbox_chores, "run", AsyncMock())
    con.execute("INSERT INTO users (id, tg_id, lang, can_dm, created_at, seen_at) VALUES (1, 10, 'en', 1, 0, 0)")
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (1, 'it', 'club', 'IT Club', 'IT', 'laptop_3d', 0)")
    ev_row(con, title="Board games night")
    con.execute("INSERT INTO registrations (event_id, user_id, status, ticket_code, created_at, updated_at) VALUES (1, 1, 'going', 'T1', 0, 0)")
    con.executemany("INSERT INTO bot_outbox (user_id, kind, ref, send_after) VALUES (1, ?, ?, 0)",
                    [("round_no", "rn:1"), ("fch_declined", "fd:1"), ("usage_week", "uw:1"), ("seat_free", "event:1")])

    tg = TgcTelegram()
    _round(cfg, tg)
    sent, = tg.of("sendMessage")
    assert sent["chat_id"] == 10 and "Board games night" in sent["text"]
    assert sent["reply_markup"]["inline_keyboard"][0][0]["url"].endswith("?startapp=tk_1")
    states = {r["kind"]: (r["sent_at"] is not None, r["error"]) for r in con.execute("SELECT kind, sent_at, error FROM bot_outbox")}
    assert states == {"round_no": (False, "gone"), "fch_declined": (False, "gone"),
                      "usage_week": (False, "gone"), "seat_free": (True, None)}


@pytest.mark.parametrize("notice", ["contact_ask", "contact_ok", "tgc_back", "tgc_report_ok", "app_broadcast"], indirect=True)
@pytest.mark.parametrize("when", ["snapshot", "render"])
def test_relinked_recipient_waits_for_a_fresh_snapshot(notice, monkeypatch, when):
    con, cfg = notice
    due = outbox._due(con)
    m, = due
    rendered = outbox._render(con, m)
    assert rendered is not None
    if m["kind"] == "contact_ok":
        assert rendered[2][0][0]["url"] == "tg://user?id=20"  # another person's contact must never go to the old chat

    def move():
        con.execute("UPDATE users SET tg_id = 99 WHERE id = ?", (m["user_id"],))
        con.execute("INSERT INTO users (tg_id, created_at, seen_at) VALUES (?, 0, 0)", (m["tg_id"],))

    render = outbox._render
    if when == "snapshot":
        move()
    else:
        def moved(con, message, *rest):
            result = render(con, message)
            move()
            return result
        monkeypatch.setattr(outbox, "_render", moved)
    tg = TgcTelegram()
    assert batch(con, cfg, tg, due)
    assert not tg.calls and state(con) == (0, None)
    monkeypatch.setattr(outbox, "_render", render)
    con.execute("UPDATE bot_outbox SET send_after = 0")  # the lease ends; now read the new chat
    assert batch(con, cfg, tg)
    assert [b["chat_id"] for b in tg.of("sendMessage")] == [99]
    assert state(con) == (1, None)


@pytest.mark.parametrize("notice", ["contact_ok", "tgc_back"], indirect=True)
def test_relink_while_waiting_for_telegram_slot(notice, monkeypatch):
    con, cfg = notice
    con.execute("""INSERT INTO bot_outbox (user_id, kind, ref, payload, send_after)
        VALUES (2, 'app_broadcast', 'app_home', ?, 0)""", (json.dumps({"url": "https://t.me/example_channel/42"}),))
    due = list(reversed(outbox._due(con)))  # another chat uses the first send slot
    monkeypatch.setattr(outbox, "time", SimpleNamespace(monotonic=lambda: 0))
    sleep, waits = asyncio.sleep, []

    async def relink_in_wait(delay):
        if delay > 0:
            waits.append(delay)
            if len(waits) == 2:  # first the batch turn, then Telegram's send gate
                con.execute("UPDATE users SET tg_id = 99 WHERE id = 1")
                con.execute("INSERT INTO users (tg_id, created_at, seen_at) VALUES (10, 0, 0)")
        await sleep(0)

    monkeypatch.setattr(asyncio, "sleep", relink_in_wait)
    tg = TgcTelegram()
    assert batch(con, cfg, tg, due)
    assert waits == [outbox.GAP, outbox.GAP]
    assert [b["chat_id"] for b in tg.of("sendMessage")] == [20]
    assert tuple(con.execute("SELECT sent_at, error FROM bot_outbox WHERE user_id = 1").fetchone()) == (None, None)
    con.execute("UPDATE bot_outbox SET send_after = 0")
    assert batch(con, cfg, tg)
    assert [b["chat_id"] for b in tg.of("sendMessage")] == [20, 99]


@pytest.mark.parametrize("notice", ["contact_ask", "tgc_removed", "tgc_confirmed", "tgc_back", "tgc_report_ok", "app_broadcast"], indirect=True)
@pytest.mark.parametrize("failure", ["timeout", "disconnect", "invalid_json"])
def test_ambiguous_delivery_retries_only_ordinary_notices(notice, failure):
    con, cfg = notice
    attempts = []

    def no_answer(request):
        attempts.append(json.loads(request.content))  # Telegram may have accepted before its answer was lost
        if failure == "invalid_json":
            return httpx.Response(200, text="truncated")
        raise (httpx.ReadTimeout if failure == "timeout" else httpx.ReadError)("answer lost")

    assert not batch(con, cfg, no_answer)
    assert len(attempts) == 1
    ordinary = con.execute("SELECT kind FROM bot_outbox").fetchone()[0] == "app_broadcast"
    assert state(con) == (0, None if ordinary else "lost")
    con.execute("UPDATE bot_outbox SET send_after = 0")
    tg = TgcTelegram()
    assert batch(con, cfg, tg)
    assert len(tg.of("sendMessage")) == int(ordinary)
    assert state(con) == ((1, None) if ordinary else (0, "lost"))


@pytest.mark.parametrize("notice", ["contact_ask", "tgc_back"], indirect=True)
@pytest.mark.parametrize("failure", [httpx.ConnectError, httpx.ConnectTimeout])
def test_unsent_connection_failure_retries_sensitive_notices(notice, failure):
    con, cfg = notice

    def refused(request):
        raise failure("never reached Telegram")

    assert not batch(con, cfg, refused)
    assert state(con) == (0, None)
    con.execute("UPDATE bot_outbox SET send_after = 0")
    tg = TgcTelegram()
    assert batch(con, cfg, tg)
    assert len(tg.of("sendMessage")) == 1 and state(con) == (1, None)


@pytest.mark.parametrize("notice", ["contact_ask", "tgc_back", "tgc_report_ok", "app_broadcast"], indirect=True)
@pytest.mark.parametrize("code", [429, 500, 502])
def test_explicit_flood_wait_or_outage_still_retries_notices(notice, code):
    con, cfg = notice
    retried = code == 429 or con.execute("SELECT kind FROM bot_outbox").fetchone()[0] == "app_broadcast"  # a 5xx may follow a message taken
    assert not batch(con, cfg, lambda _: httpx.Response(code, json={
        "ok": False, "error_code": code, "description": "Internal Server Error", "parameters": {"retry_after": 0}}))
    assert state(con) == (0, None if retried else "lost")
    con.execute("UPDATE bot_outbox SET send_after = 0")
    tg = TgcTelegram()
    assert batch(con, cfg, tg)
    assert len(tg.of("sendMessage")) == retried and state(con) == ((1, None) if retried else (0, "lost"))


@pytest.mark.parametrize("notice", ["tgc_confirmed", "tgc_back"], indirect=True)
@pytest.mark.parametrize("saved_chat", [10, 99, None])
def test_verdict_edits_only_a_message_in_its_saved_chat(notice, saved_chat):
    con, cfg = notice
    con.execute("UPDATE tgc_comments SET dm_id = 77, dm_chat_id = ?", (saved_chat,))
    tg = TgcTelegram()
    assert batch(con, cfg, tg)
    method = "editMessageText" if saved_chat == 10 else "sendMessage"
    assert [m for m, _ in tg.calls] == [method]
    body = tg.calls[0][1]
    assert body["chat_id"] == 10 and body["parse_mode"] == "HTML"
    assert body.get("message_id") == (77 if saved_chat == 10 else None)
    assert tuple(con.execute("SELECT dm_id, dm_chat_id, shown FROM tgc_comments").fetchone()) == (
        77 if saved_chat == 10 else 901, 10, 1)


@pytest.mark.parametrize("notice", ["tgc_removed"], indirect=True)
def test_relink_during_response_keeps_the_original_dm_chat(notice):
    con, cfg = notice
    tg = TgcTelegram()

    def move_while_sending(request):
        con.execute("UPDATE users SET tg_id = 99 WHERE id = 1")
        return tg(request)

    assert batch(con, cfg, move_while_sending)
    assert tuple(con.execute("SELECT dm_id, dm_chat_id FROM tgc_comments").fetchone()) == (901, 10)
    con.execute("UPDATE tgc_comments SET review = 0")
    con.execute("INSERT INTO bot_outbox (user_id, kind, ref, send_after) VALUES (1, 'tgc_confirmed', 'tc:1', 0)")
    tg.calls.clear()
    assert batch(con, cfg, tg)
    assert [m for m, _ in tg.calls] == ["sendMessage"]
    assert tg.of("sendMessage")[0]["chat_id"] == 99
    assert con.execute("SELECT dm_chat_id FROM tgc_comments").fetchone()[0] == 99


@pytest.mark.parametrize("notice", ["tgc_confirmed", "tgc_back"], indirect=True)
def test_edit_timeout_is_edited_again_never_sent_new(notice):
    con, cfg = notice
    con.execute("UPDATE tgc_comments SET dm_id = 77, dm_chat_id = 10")
    calls = []

    def no_answer(request):
        calls.append(request.url.path.rsplit("/", 1)[1])
        raise httpx.ReadTimeout("edit accepted, answer lost")

    assert not batch(con, cfg, no_answer)
    assert calls == ["editMessageText"] and state(con) == (0, None)
    con.execute("UPDATE bot_outbox SET send_after = 0")
    assert batch(con, cfg, tg := TgcTelegram())
    assert [m for m, _ in tg.calls] == ["editMessageText"] and state(con) == (1, None)


@pytest.mark.parametrize("notice", ["tgc_confirmed", "tgc_back"], indirect=True)
def test_a_refused_edits_new_message_is_sent_once(notice):
    con, cfg = notice
    con.execute("UPDATE tgc_comments SET dm_id = 77, dm_chat_id = 10")

    def refused_then_silent(request):
        if request.url.path.endswith("editMessageText"):
            return httpx.Response(400, json={"ok": False, "description": "Bad Request: message to edit not found"})
        raise httpx.ReadTimeout("sent, answer lost")

    assert not batch(con, cfg, refused_then_silent)
    assert state(con) == (0, "lost")


def test_render_error_retires_only_its_row(queue, monkeypatch, caplog):
    con, cfg = queue
    monkeypatch.setattr(outbox, "GAP", 0.004)  # the pace isn't what this test checks
    bad = con.execute("SELECT id FROM bot_outbox WHERE user_id = (SELECT id FROM users WHERE tg_id = 2)").fetchone()[0]
    render = outbox._render

    def broken(con, m, *rest):
        if m["id"] == bad:
            raise ValueError("private payload must not enter logs")
        return render(con, m, *rest)

    monkeypatch.setattr(outbox, "_render", broken)
    tg = Telegram()
    _round(cfg, tg)
    assert _state(con) == {"error": 1, "sent": 41}
    assert con.execute("SELECT error FROM bot_outbox WHERE id = ?", (bad,)).fetchone()[0] == "render: ValueError"
    assert len(tg.starts) == 41 and all(chat != 2 for _, chat, _ in tg.starts)
    con.execute("UPDATE bot_outbox SET send_after = 0")
    _round(cfg, tg)
    assert len(tg.starts) == 41  # neither the bad row nor a cancelled in-flight send returns after its lease
    assert "private payload" not in caplog.text


def test_render_busy_database_keeps_the_row_for_its_lease(queue, monkeypatch):
    con, cfg = queue
    monkeypatch.setattr(outbox, "GAP", 0.004)  # the pace isn't what this test checks
    bad = con.execute("SELECT id FROM bot_outbox WHERE user_id = (SELECT id FROM users WHERE tg_id = 2)").fetchone()[0]
    render, busy = outbox._render, [True]

    def locked(con, m, *rest):
        if m["id"] == bad and busy[0]:
            raise sqlite3.OperationalError("database is locked")
        return render(con, m, *rest)

    monkeypatch.setattr(outbox, "_render", locked)
    tg = Telegram()
    _round(cfg, tg)
    assert tuple(con.execute("SELECT sent_at, error FROM bot_outbox WHERE id = ?", (bad,)).fetchone()) == (None, None)
    assert len(tg.starts) == 41
    busy[0] = False
    con.execute("UPDATE bot_outbox SET send_after = 0 WHERE id = ?", (bad,))  # its lease over
    _round(cfg, tg)
    assert tuple(con.execute("SELECT sent_at IS NOT NULL, error FROM bot_outbox WHERE id = ?", (bad,)).fetchone()) == (1, None)
    assert len(tg.starts) == 42
