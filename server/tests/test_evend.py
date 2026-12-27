"""When an event really ended (logic/evend.py, EVENT_END, off by default): at ends_at 3 random checked-in guests are
asked; 2 yeses since the last "still on" set events.ended_at; "still on" asks 3 others 30 min later; silence changes
nothing; one ask per person a day."""
from __future__ import annotations

import asyncio
import time

import httpx

from kbtu import bot, bot_dm, logic, outbox, texts
from helpers import env, login, set_clock, uid_of  # noqa: F401  (env is a fixture)
from test_team_guests import _club, _event


GUESTS = (10, 11, 12, 13, 14, 15)  # checked in, the bot may write to them


def _setup(c, cfg):
    con = _club(c, cfg)
    for tg in (13, 14, 15, 16, 17):
        login(c, tg, f"g{tg}")
    con.execute("UPDATE users SET can_dm = 1")
    con.execute("UPDATE users SET can_dm = 0 WHERE tg_id = 17")  # checked in, but the bot can't write to them
    return con


def _ev(c, con, ends):
    eid = _event(c)
    con.execute("UPDATE events SET starts_at = ?, ends_at = ? WHERE id = ?", (ends - 7200, ends, eid))
    for tg in (*GUESTS, 16, 17):
        came = None if tg == 16 else ends - 3600  # 16 signed up but never came
        con.execute("""INSERT INTO registrations (event_id, user_id, status, ticket_code, created_at, updated_at, checked_in_at)
            VALUES (?, ?, 'going', ?, 0, 0, ?)""", (eid, uid_of(con, tg), f"T{eid}-{tg}", came))
    return eid


def _asked(con, eid):
    return {r[0] for r in con.execute("SELECT user_id FROM end_asks WHERE event_id = ?", (eid,))}


def _ended(con, eid):
    return con.execute("SELECT ended_at FROM events WHERE id = ?", (eid,)).fetchone()[0]


def _answer(con, eid, uid):
    return con.execute("SELECT answer FROM end_asks WHERE event_id = ? AND user_id = ?", (eid, uid)).fetchone()[0]


def test_ask_answer_and_end(env, monkeypatch):
    c, cfg = env
    assert not cfg.event_end                                   # off unless EVENT_END=1
    con = _setup(c, cfg)
    T = int(time.time())
    clock = [T - 60]
    set_clock(monkeypatch, lambda: clock[0])
    eid = _ev(c, con, T)
    ids = {uid_of(con, tg) for tg in GUESTS}

    logic.evend.ask_round(con)
    assert _asked(con, eid) == set()                           # before ends_at: nobody
    clock[0] = T + 10
    logic.evend.ask_round(con)
    logic.evend.ask_round(con)
    first = _asked(con, eid)
    assert len(first) == 3 and first <= ids                    # 3, all checked in and reachable; once
    assert {r[0] for r in con.execute("SELECT user_id FROM bot_outbox WHERE kind = 'end_ask' AND ref = ?", (f"ee:{eid}",))} == first

    m = con.execute("SELECT b.*, u.lang FROM bot_outbox b JOIN users u ON u.id = b.user_id WHERE b.kind = 'end_ask'").fetchone()
    text, button, keys = outbox._render(con, m)
    assert text.startswith("\U0001f3c1") and "Case" in text and button is None
    assert [b["callback_data"] for b in keys[0]] == [f"ee:{eid}:y", f"ee:{eid}:n"]

    a, b, _ = sorted(first)
    assert not logic.evend.answer(con, uid_of(con, 16), eid, True)  # never asked: nothing
    assert logic.evend.answer(con, a, eid, False)             # still on
    assert logic.evend.answer(con, a, eid, True) and _answer(con, eid, a) == "n"  # the first answer counts
    clock[0] = T + 600
    logic.evend.ask_round(con)
    assert _asked(con, eid) == first                           # 30 min after the "still on", not before
    assert logic.evend.answer(con, b, eid, True)               # one yes: not enough
    assert _ended(con, eid) is None
    clock[0] = T + 10 + 1800
    logic.evend.ask_round(con)
    logic.evend.ask_round(con)
    second = _asked(con, eid) - first
    assert len(second) == 3 and second <= ids                  # 3 others, once
    clock[0] += 5
    assert logic.evend.answer(con, sorted(second)[0], eid, True)
    assert _ended(con, eid) == clock[0]                        # the second yes since the "still on": ended now
    assert outbox._render(con, m) is None                      # ended: an ask not yet sent goes quiet
    assert logic.evend.answer(con, sorted(second)[1], eid, True) and _answer(con, eid, sorted(second)[1]) is None
    assert _ended(con, eid) == clock[0]
    clock[0] += 3600
    logic.evend.ask_round(con)
    assert len(_asked(con, eid)) == 6                          # ended: nobody else is asked


def test_still_on_resets_and_silence(env, monkeypatch):
    c, cfg = env
    con = _setup(c, cfg)
    T = int(time.time())
    clock = [T + 10]
    set_clock(monkeypatch, lambda: clock[0])
    eid = _ev(c, con, T)
    logic.evend.ask_round(con)
    a, b, d = sorted(_asked(con, eid))
    assert logic.evend.answer(con, a, eid, True)
    clock[0] += 1
    assert logic.evend.answer(con, b, eid, False)              # a yes, then "still on": the yes no longer counts
    clock[0] += 1
    assert logic.evend.answer(con, d, eid, True)
    assert _ended(con, eid) is None
    # silence: the next round's 3 never answer, nothing changes, and asking stops LATE after ends_at
    clock[0] = T + 11 + logic.evend.AGAIN                      # 30 min after the "still on"
    logic.evend.ask_round(con)
    assert len(_asked(con, eid)) == 6
    clock[0] = T + logic.evend.LATE + 60
    logic.evend.ask_round(con)
    assert len(_asked(con, eid)) == 6 and _ended(con, eid) is None
    # one ask a day: another event ending the same day asks nobody (all 6 were asked today), the next day it may
    e2 = _ev(c, con, T + 3600)
    clock[0] = T + 3600 + 10
    logic.evend.ask_round(con)
    assert _asked(con, e2) == set()
    e3 = _ev(c, con, T + 86400 + 60)
    clock[0] = T + 86400 + 70
    logic.evend.ask_round(con)
    assert len(_asked(con, e3)) == 3
    # an answer long after the end is ignored
    late = sorted(_asked(con, e3))[0]
    clock[0] = T + 86400 + 60 + logic.evend.ANSWER_BY + 1
    assert logic.evend.answer(con, late, e3, True) and _answer(con, e3, late) is None


def test_top_up_and_moved(env, monkeypatch):
    """Too few reachable guests at first: topped up as more become reachable. The event moved later: the old asks and
    answers no longer count, and at the new end the guests are asked anew."""
    c, cfg = env
    con = _setup(c, cfg)
    T = int(time.time())
    clock = [T + 10]
    set_clock(monkeypatch, lambda: clock[0])
    eid = _ev(c, con, T)
    con.execute("UPDATE users SET can_dm = 0 WHERE tg_id != 10")
    logic.evend.ask_round(con)
    assert _asked(con, eid) == {uid_of(con, 10)}
    con.execute("UPDATE users SET can_dm = 1 WHERE tg_id = 11")
    logic.evend.ask_round(con)
    assert _asked(con, eid) == {uid_of(con, 10), uid_of(con, 11)}   # topped up
    assert logic.evend.answer(con, uid_of(con, 10), eid, True)
    later = T + 3 * 86400
    con.execute("UPDATE events SET starts_at = ?, ends_at = ? WHERE id = ?", (later - 7200, later, eid))  # postponed
    clock[0] = T + 20
    assert logic.evend.answer(con, uid_of(con, 11), eid, True) and _answer(con, eid, uid_of(con, 11)) is None  # a stale ask
    assert _ended(con, eid) is None
    clock[0] = later + 10
    logic.evend.ask_round(con)
    assert _asked(con, eid) == {uid_of(con, 10), uid_of(con, 11)} and _answer(con, eid, uid_of(con, 10)) is None  # asked anew
    assert con.execute("SELECT COUNT(*) FROM bot_outbox WHERE kind = 'end_ask' AND sent_at IS NULL").fetchone()[0] == 2
    for tg in (10, 11):
        assert logic.evend.answer(con, uid_of(con, tg), eid, True)
    assert _ended(con, eid) == clock[0]


def test_left_early_never_asked(env, monkeypatch):
    """A guest who scanned out at the event's door (qr_marks.left_at) has gone home: they can't tell whether it ended."""
    c, cfg = env
    con = _setup(c, cfg)
    T = int(time.time())
    clock = [T + 10]
    set_clock(monkeypatch, lambda: clock[0])
    eid = _ev(c, con, T)
    sid = con.execute("INSERT INTO qr_sessions (title, pin_hash, event_id, started_at, created_at) VALUES ('Door', 'h-left', ?, ?, 0)",
                      (eid, T - 7200)).lastrowid
    gone = {uid_of(con, tg) for tg in (10, 11, 12)}
    for uid in gone:
        con.execute("INSERT INTO qr_marks (session_id, user_id, scanned_at, done_at, left_at) VALUES (?, ?, ?, ?, ?)",
                    (sid, uid, T - 3600, T - 3600, T - 1800))
    logic.evend.ask_round(con)
    asked = _asked(con, eid)
    assert len(asked) == 3 and not asked & gone                # the three still there, never the three who left


def test_tap(env, monkeypatch):
    c, cfg = env
    con = _setup(c, cfg)
    T = int(time.time())
    eid = _ev(c, con, T - 10)
    logic.evend.ask_round(con)
    who = sorted(_asked(con, eid))[0]
    tg = con.execute("SELECT tg_id FROM users WHERE id = ?", (who,)).fetchone()[0]
    calls = []

    async def fake_tg(cfg, http, method, body, files=None):
        calls.append((method, body))
        return httpx.Response(200, json={"ok": True})
    monkeypatch.setattr(bot_dm, "_tg", fake_tg)
    monkeypatch.setattr(bot, "_tg", fake_tg)

    class Http:
        async def post(self, *a, **k):
            return None
    tap = lambda who, data: asyncio.run(bot_dm._tapped(cfg, Http(), con, {"id": "q", "from": {"id": who}, "data": data,  # noqa: E731
                                                                    "message": {"message_id": 5, "chat": {"id": who}, "text": "ask"}}))
    tap(16, f"ee:{eid}:y")                                     # never asked: only the tap's ack
    assert [m for m, _ in calls] == ["answerCallbackQuery"]
    tap(tg, f"ee:{eid}:n")
    assert calls[-1][0] == "editMessageText" and calls[-1][1]["text"] == texts.bot_message("ru", "end_thanks")[0]
    assert calls[-1][1]["reply_markup"] == {"inline_keyboard": []}
    assert con.execute("SELECT answer FROM end_asks WHERE event_id = ? AND user_id = ?", (eid, who)).fetchone()[0] == "n"
