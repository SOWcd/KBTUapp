"""What Telegram turns away for now (429, 5xx, no connection), a busy database or a deploy never costs a person the
bot's answer, and never sends it twice (bot._answer, bot._again, bot._keep_late, outbox._deliver, tgc.edit_first)."""
from __future__ import annotations

import asyncio
import json
import sqlite3
import time

import httpx
import pytest

from kbtu import bot, bot_dm, logic, outbox, texts, tgc, bot_ears
from helpers import _paid, env, tma  # noqa: F401  (env: the fixture)
from test_bot_deploy import Telegram as Process, _ears, _hi, _memory  # noqa: F401  (_memory: autouse)
from test_postman import batch, notice, state  # noqa: F401  (notice: the fixture)
from test_tgcomments import Telegram as Accepts



def FLOOD():
    return httpx.Response(429, json={"ok": False, "error_code": 429, "parameters": {"retry_after": 3}})


def PAGE():
    return httpx.Response(502, text="<html>Bad Gateway</html>")


@pytest.fixture(autouse=True)
def _nothing_late(monkeypatch):
    monkeypatch.setattr(bot, "_late", [])
    monkeypatch.setattr(bot_ears, "_busy", [0])


class Turns:
    """Telegram that meets chat 10's first message with `first` (makes a response, or an error raised), then takes everything."""

    def __init__(self, first, *updates):
        self.first, self.updates, self.tried, self.took = first, list(updates), [], []

    def __call__(self, request):
        if request.url.path.endswith("/getUpdates"):
            return httpx.Response(200, json={"ok": True, "result": self.updates})
        chat = json.loads(request.content)["chat_id"]
        self.tried.append(chat)
        if chat == 10 and self.first is not None:
            first, self.first = self.first, None
            if isinstance(first, Exception):
                raise first
            return first()
        self.took.append(chat)
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})


def _hear(cfg, tg, *then):
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(tg)) as http:
            got = await bot_ears.hear(cfg, http, 0)
            for step in then:
                step()
            await tgc.settle()
            return got
    return asyncio.run(go())


@pytest.mark.parametrize("first", [FLOOD, PAGE, httpx.ConnectError("down")])
def test_an_answer_turned_away_goes_later_once(env, quick_retry, first):
    _, cfg = env
    tg = Turns(first, _hi(1, 10), _hi(2, 11))
    assert _hear(cfg, tg) == 3
    assert sorted(tg.tried) == [10, 10, 11] and sorted(tg.took) == [10, 11] and bot._late == []
    assert not tgc._last  # nothing kept per chat


def test_a_504_after_acceptance_brings_one_more_copy_at_most(env, quick_retry):
    """The gateway gives up on messages Telegram took: a new one goes once more, an edit until it is answered."""
    _, cfg = env
    took = []

    def gateway(request):
        if request.url.path.endswith("/getUpdates"):
            return httpx.Response(200, json={"ok": True, "result": [_hi(1, 10)]})
        took.append(request.url.path.rsplit("/", 1)[1])
        if len(took) == 6:
            return httpx.Response(200, json={"ok": True, "result": True})
        return httpx.Response(504, text="<html>Gateway Time-out</html>")
    _hear(cfg, gateway)
    assert took == ["sendMessage"] * 2 and bot._late == []

    async def edit():
        async with httpx.AsyncClient(transport=httpx.MockTransport(gateway)) as http:
            await bot._answer(cfg, http, {"chat_id": 10, "message_id": 5, "text": "x"})
            await tgc.settle()
    asyncio.run(edit())
    assert took[2:] == ["editMessageText"] * 4 and bot._late == []


def test_an_answer_that_may_have_arrived_is_not_sent_again(env, quick_retry):
    _, cfg = env
    tg = Turns(httpx.ReadTimeout("answer lost"), _hi(1, 10))
    _hear(cfg, tg)
    assert tg.tried == [10] and bot._late == []


def test_an_answer_still_waiting_at_a_deploy_goes_from_the_next_process_once(env):
    _, cfg = env
    bot._stop = asyncio.Event()
    tg = Turns(FLOOD, _hi(1, 10))
    _hear(cfg, tg, bot.stop)
    assert tg.took == [] and len(bot._late) == 1
    bot._keep_late(cfg)
    assert bot._late == []
    for sent in ([10], []):                       # the next process, and the one after it
        nxt = Process([])
        asyncio.run(_ears(cfg, nxt))
        assert nxt.said() == sent


def test_a_rollback_leaves_no_answers_behind(env, con, monkeypatch):
    """An answer kept at the stop, then a version that knows nothing of it: its first write takes the answer away."""
    _, cfg = env
    bot._stop = asyncio.Event()
    _hear(cfg, Turns(FLOOD, _hi(1, 10)), bot.stop)
    text = bot._late[0]["body"]["text"]
    bot._keep_late(cfg)

    def kept():
        return [k for k, v in con.execute("SELECT key, value FROM meta") if json.dumps(text)[1:-1] in v]
    assert kept() == ["bot_offset"]
    with monkeypatch.context() as old:
        old.setattr(bot, "_take_late", lambda *_: [])
        asyncio.run(_ears(cfg, Process([])))
    assert kept() == []
    new = Process([])
    asyncio.run(_ears(cfg, new))
    assert new.said() == []


@pytest.mark.parametrize("cancelled", [False, True])
def test_a_late_receipt_answer_needs_its_ticket(env, monkeypatch, cancelled):
    c, cfg = env
    con, eid = _paid(c, cfg)
    c.post(f"/api/events/{eid}/registration", headers=tma(10), json={})
    monkeypatch.setattr(bot_dm.receipt, "read", lambda im: {"amount": 2000})
    doc = {"update_id": 100, "message": {"message_id": 1, "chat": {"id": 10, "type": "private"}, "from": {"id": 10}, "date": int(time.time()),
                                         "document": {"file_id": "R", "mime_type": "image/png", "file_size": 900}}}
    tg = Process([doc])

    async def away(request):
        if request.url.path.endswith("/sendMessage"):
            bot.stop()
            return FLOOD()
        return await tg(request)
    asyncio.run(_ears(cfg, away))
    assert [i["event"] for i in bot._late] == [eid]
    bot._keep_late(cfg)
    con.execute("DELETE FROM meta WHERE key = 'bot_receipt'")  # as the next person's receipt does
    if cancelled:
        assert c.post(f"/api/events/{eid}/cancel", headers=tma(20)).status_code == 200
    nxt = Process([])
    asyncio.run(_ears(cfg, nxt))
    assert nxt.said() == ([] if cancelled else [10]) and bot._late == []
    con.close()


def test_a_tap_meeting_a_busy_database_runs_again_once(env, monkeypatch, quick_retry):
    _, cfg = env
    ran = []

    async def busy(*_):
        ran.append(1)
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(bot_dm, "_tapped", busy)
    tap = {"update_id": 5, "callback_query": {"id": "q", "from": {"id": 10}, "data": "ps:0"}}
    assert [_hear(cfg, Turns(None, tap)) for _ in range(2)] == [5, 6] and len(ran) == 2
    ran.clear()
    forward = {**tap, "update_id": 7, "callback_query": {**tap["callback_query"], "data": "fw:1"}}
    assert _hear(cfg, Turns(None, forward)) == 8 and len(ran) == 1  # its claim may be saved: once


def test_a_busy_database_after_the_work_never_says_it_failed(env, con):
    """The work is done; only the note that this person writes to the bot can't be saved: the answer still goes."""
    _, cfg = env
    con.execute("BEGIN IMMEDIATE")
    texts_sent = []

    def telegram(request):
        if request.url.path.endswith("/getUpdates"):
            return httpx.Response(200, json={"ok": True, "result": [_hi(1, 10)]})
        texts_sent.append(json.loads(request.content)["text"])
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})
    try:
        t = time.monotonic()
        assert _hear(cfg, telegram) == 2 and time.monotonic() - t < 12
    finally:
        con.execute("ROLLBACK")
    assert texts_sent == [texts.bot_message("en", "welcome")[0]]


@pytest.mark.parametrize("notice", ["tgc_confirmed", "tgc_back"], indirect=True)
@pytest.mark.parametrize("answer", [FLOOD, PAGE])
def test_a_verdicts_edit_turned_away_is_tried_again_never_sent_new(notice, quick_retry, answer):
    con, cfg = notice
    con.execute("UPDATE tgc_comments SET dm_id = 77, dm_chat_id = 10")
    calls = []

    def away(request):
        calls.append(request.url.path.rsplit("/", 1)[1])
        return answer()
    assert not batch(con, cfg, away)
    assert calls == ["editMessageText"] and state(con) == (0, None)
    con.execute("UPDATE bot_outbox SET send_after = 0")
    tg = Accepts()
    assert batch(con, cfg, tg)
    assert [m for m, _ in tg.calls] == ["editMessageText"] and state(con) == (1, None)


@pytest.mark.parametrize("notice", ["tgc_back"], indirect=True)
def test_a_verdict_already_shown_is_not_repeated(notice):
    con, cfg = notice
    con.execute("UPDATE tgc_comments SET dm_id = 77, dm_chat_id = 10")
    calls = []

    def same(request):
        calls.append(request.url.path.rsplit("/", 1)[1])
        return httpx.Response(400, json={"ok": False, "description": "Bad Request: message is not modified"})
    assert batch(con, cfg, same)
    assert calls == ["editMessageText"] and state(con) == (1, None)
    assert con.execute("SELECT dm_id FROM tgc_comments").fetchone()[0] == 77


@pytest.mark.parametrize("notice", ["contact_ask", "tgc_report_ok", "app_broadcast"], indirect=True)
def test_a_proxys_error_page_repeats_only_ordinary_notices(notice):
    con, cfg = notice
    kind = con.execute("SELECT kind FROM bot_outbox").fetchone()[0]
    assert not batch(con, cfg, lambda _: PAGE())
    assert state(con) == (0, None if kind == "app_broadcast" else "lost")


@pytest.mark.parametrize("notice", ["contact_ask"], indirect=True)
def test_a_stop_does_not_sit_out_a_flood_wait(notice):
    con, cfg = notice

    async def go():
        bot._stop = asyncio.Event()

        def flood(request):
            bot.stop()
            return httpx.Response(429, json={"ok": False, "parameters": {"retry_after": 60}})
        async with httpx.AsyncClient(transport=httpx.MockTransport(flood)) as http:
            await asyncio.wait_for(outbox._batch(cfg, http, con, outbox._due(con)), 5)
    asyncio.run(go())
    assert state(con) == (0, None)


@pytest.mark.parametrize("notice", ["tgc_back"], indirect=True)
def test_a_long_restored_comment_of_emoji_fits_telegram(notice):
    con, cfg = notice
    con.execute("UPDATE tgc_comments SET body = ?", ("\U0001f600" * 2048,))  # 4096 of Telegram's units
    tg = Accepts()
    assert batch(con, cfg, tg)
    text, = [b["text"] for b in tg.of("sendMessage")]
    assert len(text.encode("utf-16-le")) // 2 <= 4096 and text.endswith("\U0001f600")


@pytest.mark.parametrize("kind", ["penpal_paired", "penpal_msg", "penpal_reveal"])
@pytest.mark.parametrize("on", [True, False])
def test_a_switched_off_pen_pal_sends_nothing(env, con, monkeypatch, kind, on):
    import dataclasses
    _, cfg = env
    monkeypatch.setattr(logic.penpal, "pushable", lambda *_: True)
    con.execute("INSERT INTO users (id, tg_id, lang, can_dm, created_at, seen_at) VALUES (1, 10, 'en', 1, 0, 0)")
    con.execute("INSERT INTO bot_outbox (user_id, kind, ref, send_after) VALUES (1, ?, 'pp:1', 0)", (kind,))
    tg = Accepts()
    assert batch(con, dataclasses.replace(cfg, enable_penpal=on), tg)
    assert len(tg.of("sendMessage")) == on and state(con) == ((1, None) if on else (0, "gone"))
