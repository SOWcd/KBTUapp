"""The host club's own people sign up to its public events like anyone (owner, Dec 30: the old "never its guests" rule
is gone): joining the club keeps a seat, the roll call seats a member too, and the door still counts a member who came."""
from __future__ import annotations

import time

from kbtu import db, logic
from helpers import env, it_club, login, tma, uid_of  # noqa: F401  (env is a fixture)


PAID = {"price": 2000, "payToName": "Arman A.", "payPhone": "87071234567"}


def _club(c, cfg):
    """IT Club (tg 20 its president); tg 10, 11, 12 students."""
    for tg, name in ((20, "pres"), (10, "ali"), (11, "bob"), (12, "cat")):
        login(c, tg, name)
    con = db.connect(cfg.db_path)
    it_club(con, uid_of(con, 20), official=1)
    return con


def _event(c, start=None, **extra):
    start = start or int(time.time()) + 5 * 3600
    body = {"seats": None, "title": "Case", "place": "Hall", "startsAt": start, "endsAt": start + 7200, "emoji": "laptop_3d", "color": "#3B6BFF", **extra}
    ev = c.post("/api/orgs/1/events", headers=tma(20), json=body).json()
    assert c.post(f"/api/events/{ev['id']}/publish", headers=tma(20)).status_code == 200, ev
    return ev["id"]


def _go(c, eid, tg):
    return c.post(f"/api/events/{eid}/registration", headers=tma(tg), json={}).json()


def _reg(con, eid, tg):
    return con.execute("SELECT status, cancel_reason FROM registrations WHERE event_id = ? AND user_id = ?", (eid, uid_of(con, tg))).fetchone()


def test_member_signs_up_like_anyone(env):
    c, cfg = env
    con = _club(c, cfg)
    free, paid, team = _event(c), _event(c, **PAID), _event(c, visibility="members")
    logic.set_role(con, None, uid_of(con, 11), 1, "member", "test")
    assert _go(c, free, 11)["my"]["status"] == "going"  # the old rule answered forbidden/"team"
    assert _go(c, paid, 11)["my"]["status"] == "hold"
    assert _go(c, team, 11)["my"]["status"] == "going"
    assert _go(c, free, 20)["my"]["status"] == "going"
    # leaving and rejoining the club keeps the seat
    logic.set_role(con, None, uid_of(con, 11), 1, "none", "test")
    logic.set_role(con, None, uid_of(con, 11), 1, "member", "test")
    assert tuple(_reg(con, free, 11)) == ("going", None)


def test_joining_keeps_the_seat(env):
    c, cfg = env
    con = _club(c, cfg)
    eid = _event(c, seats=1)
    assert _go(c, eid, 10)["my"]["status"] == "going"
    assert _go(c, eid, 11)["my"]["status"] == "waitlist"
    # tg 10 is taken into the club: his join request accepted
    con.execute("INSERT INTO join_requests (org_id, user_id, status, created_at) VALUES (1, ?, 'pending', 0)", (uid_of(con, 10),))
    rid = con.execute("SELECT id FROM join_requests WHERE user_id = ?", (uid_of(con, 10),)).fetchone()[0]
    assert c.post(f"/api/join-requests/{rid}/accept", headers=tma(20)).status_code == 204
    assert con.execute("SELECT 1 FROM org_members WHERE org_id = 1 AND user_id = ?", (uid_of(con, 10),)).fetchone()
    assert _reg(con, eid, 10)["status"] == "going" and _reg(con, eid, 11)["status"] == "waitlist"
    assert con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'remind_2h' AND user_id = ?", (uid_of(con, 10),)).fetchone()
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'seat_free' AND user_id = ?", (uid_of(con, 11),)).fetchone()


def test_the_roll_call_seats_a_member(env):
    """A member with no seat scans the roll call's QR at a free public event: seated on the spot like any student
    (doorscan.spot_seat refused them before), once."""
    c, cfg = env
    con = _club(c, cfg)
    eid = _event(c)
    uid = uid_of(con, 11)
    logic.set_role(con, None, uid, 1, "member", "test")
    e = con.execute("SELECT * FROM events WHERE id = ?", (eid,)).fetchone()
    r = logic.doorscan.spot_seat(con, e, uid, logic.now())
    assert r and r["status"] == "going" and r["walk_in"] == 1
    assert logic.doorscan.spot_seat(con, e, uid, logic.now())["id"] == r["id"]
    assert con.execute("SELECT COUNT(*) FROM registrations WHERE event_id = ? AND user_id = ?", (eid, uid)).fetchone()[0] == 1


def test_paid_and_past_seats_stay(env):
    c, cfg = env
    con = _club(c, cfg)
    paid, past = _event(c, **PAID), _event(c)
    assert _go(c, paid, 10)["my"]["status"] == "hold"
    assert _go(c, past, 10)["my"]["status"] == "going"
    con.execute("UPDATE events SET starts_at = starts_at - 86400, ends_at = ends_at - 86400 WHERE id = ?", (past,))
    logic.set_role(con, None, uid_of(con, 10), 1, "member", "test")
    assert _reg(con, paid, 10)["status"] == "hold"  # money: theirs to pay or give back
    assert _reg(con, past, 10)["status"] == "going"


def test_member_at_the_door_still_counts(env):
    c, cfg = env
    con = _club(c, cfg)
    start = int(time.time()) + 600
    eid = _event(c, start=start)
    badge = f"u_{uid_of(con, 20)}_" + con.execute("SELECT qr_code FROM users WHERE tg_id = 20").fetchone()[0]
    assert c.post(f"/api/events/{eid}/checkin", headers=tma(20), json={"code": badge}).json()["result"] == "ok"  # the president's own badge
    r = con.execute("SELECT status, walk_in, checked_in_at FROM registrations WHERE event_id = ? AND user_id = ?", (eid, uid_of(con, 20))).fetchone()
    assert r["status"] == "going" and r["walk_in"] == 1 and r["checked_in_at"]
    team = c.get("/api/orgs/1/team", headers=tma(20))
    assert team.status_code == 200


def test_member_plays_in_the_clubs_online_event(env):
    """An online event has no door to work at: its club's members sign up like anyone, and joining the club keeps the place."""
    c, cfg = env
    con = _club(c, cfg)
    logic.set_role(con, None, uid_of(con, 11), 1, "member", "test")
    eid = _event(c, online=True, place="")
    assert _go(c, eid, 11)["my"]["status"] == "going"
    assert _go(c, eid, 12)["my"]["status"] == "going"
    logic.set_role(con, None, uid_of(con, 12), 1, "member", "test")
    assert _reg(con, eid, 12)["status"] == "going"
