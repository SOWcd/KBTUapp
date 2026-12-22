"""The events audit (Dec 22), one test per fix: a hand-given seat on a paid team event, "+N seats" on one, an ended
seat's invite link, and the bot's "pay within 30 minutes" after the hold is gone."""
from __future__ import annotations

from kbtu import logic, outbox
from kbtu.logic import receipts
from helpers import _paid, env, set_clock, tma, uid_of  # noqa: F401  (env is a fixture)
from test_event_teams import _event, _go, _mine, _people
from test_paid_teams import CS2, _base, _pay, _team
from test_team_guests import _club


def test_hand_seat_on_paid_team_event_keeps_it_editable(env):
    """seat_by_hand gives a ticket with no receipt; the 'team_paid' refusal is for turning price or teams on, not for
    every later save of the event."""
    c, cfg = env
    con = _club(c, cfg)
    eid = _event(c, **CS2)
    (a,) = _people(c, 1)
    assert receipts.seat_by_hand(con, uid_of(con, a), eid).startswith("seated")
    r = c.patch(f"/api/events/{eid}", headers=tma(20), json={**_base(c, eid), **CS2, "title": "Renamed"})
    assert r.status_code == 200 and r.json()["title"] == "Renamed", r.json()


def test_add_seats_holds_cap_times_max(env):
    """"+N seats" can't take a paid team event past cap x max: nobody pays for a place no team can take."""
    c, cfg = env
    _club(c, cfg)
    eid = _event(c, **CS2)  # 80 seats = 16 teams x 5
    assert c.post(f"/api/events/{eid}/seats", headers=tma(20), json={"add": 10}).json()["message"] == "team_seats"
    capped = _event(c, **{**CS2, "seats": 70})
    assert c.post(f"/api/events/{capped}/seats", headers=tma(20), json={"add": 10}).json()["seats"] == 80


def test_hand_seat_drops_an_ended_seats_invite_link(env):
    """A hold by a team's link, stepped out of: seated by hand later, they aren't put into that team on the old link."""
    c, cfg = env
    con = _club(c, cfg)
    eid = _event(c, **CS2)
    cap, b = _people(c, 2)
    _pay(c, eid, cap)
    assert _team(c, eid, cap, "Vision").status_code == 200
    assert _go(c, eid, b, {"join": _mine(c, eid, cap)["token"]}).json()["my"]["status"] == "hold"
    assert c.delete(f"/api/events/{eid}/registration", headers=tma(b)).json()["my"]["status"] == "cancelled"
    receipts.seat_by_hand(con, uid_of(con, b), eid)
    row = con.execute("SELECT status, team_want FROM registrations WHERE event_id = ? AND user_id = ?", (eid, uid_of(con, b))).fetchone()
    assert tuple(row) == ("going", None)
    assert not con.execute("SELECT 1 FROM event_team_members WHERE event_id = ? AND user_id = ?", (eid, uid_of(con, b))).fetchone()
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'team_missed' AND user_id = ?", (uid_of(con, b),)).fetchone()


def test_seat_hold_message_only_while_the_hold_lasts(env, monkeypatch):
    clock = [logic.core.now()]
    set_clock(monkeypatch, lambda: clock[0])
    c, cfg = env
    con, eid = _paid(c, cfg, seats=1, start_in=86400)
    assert c.post(f"/api/events/{eid}/registration", headers=tma(10), json={}).json()["my"]["status"] == "hold"
    assert c.post(f"/api/events/{eid}/registration", headers=tma(11), json={}).json()["my"]["status"] == "waitlist"
    c.delete(f"/api/events/{eid}/registration", headers=tma(10))  # the seat moves to tg 11 as a 30-minute hold
    m = con.execute("SELECT b.*, 'en' AS lang FROM bot_outbox b WHERE kind = 'seat_hold' AND user_id = ?", (uid_of(con, 11),)).fetchone()
    assert outbox._render(con, m) is not None
    clock[0] += logic.core.HOLD + 1  # the message sat in the queue past the hold
    assert outbox._render(con, m) is None
    # a newer hold of the same person doesn't wake the old message (its own row says so)
    con.execute("UPDATE registrations SET status = 'hold', hold_until = ?, created_at = ? WHERE event_id = ? AND user_id = ?",
                (clock[0] + 600, clock[0], eid, uid_of(con, 11)))
    assert outbox._render(con, m) is None
