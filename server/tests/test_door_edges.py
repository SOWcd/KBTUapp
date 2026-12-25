"""The door's edges: a refunded ticket and the helper's miss limit, walk-ins where the app gives no seats, a guest's own
ticket in their lists, a rejected receipt of someone in the hall, namesakes on the organizers' sheet."""
from __future__ import annotations

import pytest

from kbtu import auth, logic
from kbtu.logic import guests
from helpers import BOT, _club_runs, _ev, _reg, _scan, env, login, tma, uid_of  # noqa: F401  (env: the fixture)


@pytest.fixture
def door(env, con):
    c, _ = env
    oid = _club_runs(c, con, 9, "dana", "chess")
    yield c, con, oid, _ev(con, oid, logic.now())
    con.close()


def _code(c, eid, code):
    return c.post(f"/api/events/{eid}/checkin", headers=tma(9), json={"code": code}).json()


def test_a_refunded_ticket_never_shuts_the_scanner(door):
    c, con, _, eid = door
    ann, bob = login(c, 1, "ann")["id"], login(c, 2, "bob")["id"]
    _reg(con, eid, ann, "GONE"), _reg(con, eid, bob, "GOOD")
    con.execute("UPDATE registrations SET status = 'cancelled' WHERE user_id = ?", (ann,))
    for _ in range(6):
        assert _code(c, eid, "GONE")["result"] == "cancelled"
    assert _code(c, eid, "GOOD")["result"] == "ok"


@pytest.mark.parametrize("change", ["external_url = 'https://example.test'", "team_max = 5", "santa"])
def test_no_walk_in_where_the_app_gives_no_plain_seat(door, change):
    c, con, _, eid = door
    ann = login(c, 1, "ann")
    if change == "santa":
        con.execute("INSERT INTO santa_events (event_id) VALUES (?)", (eid,))
    else:
        con.execute(f"UPDATE events SET {change} WHERE id = ?", (eid,))
    assert _code(c, eid, "u_" + ann["qr"])["result"] == "not_found"
    assert not con.execute("SELECT 1 FROM registrations").fetchone()
    _reg(con, eid, ann["id"], "SEAT")                                           # a seat of their own: the badge opens it as before
    assert _code(c, eid, "u_" + ann["qr"])["result"] == "ok"


def test_a_guests_own_ticket_is_in_their_lists(door):
    """What the phone keeps for the door without a network comes from these lists."""
    c, con, oid, eid = door
    con.execute("UPDATE events SET guest_list = 1, school = 'site' WHERE id = ?", (eid,))   # the club: an initiative, off the general afisha
    c.get("/api/me", headers=tma(7))
    listed = lambda tg: [e["my"]["ticketCode"] for e in c.get("/api/events", headers=tma(tg)).json() if e["id"] == eid and e["my"]]  # noqa: E731
    assert listed(7) == [] and c.get(f"/api/events/{eid}", headers=tma(7)).status_code == 403
    _reg(con, eid, uid_of(con, 7), "TKT7")
    assert listed(7) == ["TKT7"] and c.get(f"/api/events/{eid}", headers=tma(7)).status_code == 200


def test_a_first_year_event_i_go_to_stays_when_the_rest_are_hidden(door):
    c, con, _, eid = door
    ann = login(c, 1, "ann")["id"]
    con.execute("UPDATE orgs SET official = 1")
    con.execute("UPDATE events SET first_year = 1 WHERE id = ?", (eid,))
    con.execute("UPDATE users SET hide_first_year = 1 WHERE id = ?", (ann,))
    listed = lambda: [e["id"] for e in c.get("/api/events", headers=tma(1)).json()]  # noqa: E731
    assert listed() == []
    _reg(con, eid, ann, "MINE")
    assert listed() == [eid]


def test_a_rejected_receipt_of_someone_inside_frees_no_seat(door):
    c, con, oid, _ = door
    eid = _ev(con, oid, logic.now(), price=2000)
    ann, bob = login(c, 1, "ann")["id"], login(c, 2, "bob")["id"]
    con.execute("UPDATE events SET seats = 1 WHERE id = ?", (eid,))
    rid = _reg(con, eid, ann, "PAID")
    wait = _reg(con, eid, bob, "WAIT")
    con.execute("UPDATE registrations SET status = 'waitlist', waitlisted_at = 1 WHERE id = ?", (wait,))
    con.execute("INSERT INTO files (sha256, kind, mime, bytes, path, owner_id, created_at) VALUES ('s', 'receipt', 'image/webp', 1, 'r/1', ?, 0)", (ann,))
    receipt = con.execute("INSERT INTO receipts (registration_id, file_id, via, amount, created_at) VALUES (?, last_insert_rowid(), 'app', 2000, 1)", (rid,)).lastrowid
    assert _code(c, eid, "PAID")["result"] == "ok"
    assert c.post(f"/api/receipts/{receipt}/review", headers=tma(9), json={"reject": True, "why": "unclear"}).status_code == 204
    status = dict(con.execute("SELECT id, status FROM registrations"))
    assert status == {rid: "cancelled", wait: "waitlist"} and logic.core.taken(con, eid) == 1
    assert _code(c, eid, "PAID")["result"] == "cancelled"                       # the ticket itself is over
    con.execute("UPDATE events SET late_signup = 1 WHERE id = ?", (eid,))
    again = lambda: c.post(f"/api/events/{eid}/registration", headers=tma(1), json={}).json()["my"]["status"]  # noqa: E731
    assert again() == "hold"                                                    # she signs up again: the seat she is in is hers to pay for
    con.execute("UPDATE registrations SET hold_until = 1 WHERE id = ?", (rid,))
    logic.seats.sweep_holds(con)                                                # not paid: still in the hall, still no seat for Bob
    assert dict(con.execute("SELECT id, status FROM registrations")) == {rid: "cancelled", wait: "waitlist"} and logic.core.taken(con, eid) == 1


def test_paying_again_after_a_rejection_inside_takes_her_own_seat(door):
    c, con, oid, _ = door
    eid = _ev(con, oid, logic.now(), price=2000)
    ann = login(c, 1, "ann")["id"]
    con.execute("UPDATE events SET seats = 1, late_signup = 1 WHERE id = ?", (eid,))
    rid = _reg(con, eid, ann, "PAID")
    con.execute("UPDATE registrations SET status = 'cancelled', cancel_reason = 'receipt_rejected', checked_in_at = 1 WHERE id = ?", (rid,))
    assert c.post(f"/api/events/{eid}/registration", headers=tma(1), json={}).json()["my"]["status"] == "hold"


def test_namesakes_each_get_a_row(door):
    c, con, _, eid = door
    load = lambda *t: guests.load(con, eid, [[n, sid, "", user, ""] for n, sid, user in t])  # noqa: E731
    names = lambda: sorted((tuple(r) for r in con.execute("SELECT name, username FROM event_guests")), key=str)  # noqa: E731
    twins = [("Ann Testov", "", ""), ("Ann Testov", "", "@ann_a"), ("Ann Testov", "", "@ann_b")]
    want = sorted([("Ann Testov", None), ("Ann Testov", "ann_a"), ("Ann Testov", "ann_b")], key=str)
    assert load(*twins)["onList"] == 3 and names() == want
    keys = {r[0] for r in con.execute("SELECT door_key FROM event_guests")}
    assert load(*twins)["removed"] == 0 and names() == want                     # the same file again: the same rows
    assert keys == {r[0] for r in con.execute("SELECT door_key FROM event_guests")}
    assert load(*twins[:2])["removed"] == 1 and names() == [w for w in want if w[1] != "ann_b"]   # one twin off the file: only that one goes
    load(("Ann Testov", "", "@ann_a"), ("Ann Testov", "", "@ann_c"))            # the bare row gets its username
    assert [u for _, u in names()] == ["ann_a", "ann_c"]


def test_a_corrected_sheet_hands_nobody_anothers_row(door):
    c, con, _, eid = door
    load = lambda *t: guests.load(con, eid, [[n, sid, "", user, ""] for n, sid, user in t])  # noqa: E731
    all_ = lambda: sorted((tuple(r) for r in con.execute("SELECT username, student_id LIKE 'x%', surname_hash IS NOT NULL, came_at IS NOT NULL FROM event_guests")), key=str)  # noqa: E731
    load(("Ann Testov", "24B030001", ""))
    load(("Ann Testov", "", "@ann_new"))                                        # a namesake instead: not on the student ID, nor its surname proof
    assert all_() == [("ann_new", 1, 0, 0)]
    load(("Ann Testov", "", ""))
    con.execute("UPDATE event_guests SET came_at = 1")
    load(("Ann Testov", "", ""), ("Ann Testov", "", "@ann_new"))                # the one who came stays the bare one
    assert all_() == sorted([(None, 1, 0, 1), ("ann_new", 1, 0, 0)], key=str)
    con.execute("UPDATE event_guests SET came_at = 1")
    assert load(("Ann Testov", "", ""))["removed"] == 0 and len(all_()) == 2


def test_the_first_event_list_has_the_claimed_ticket(door):
    """A first launch asks for the account and the events at once: the list may be the first to arrive."""
    c, con, _, eid = door
    con.execute("UPDATE events SET guest_list = 1 WHERE id = ?", (eid,))
    con.execute("INSERT INTO event_guests (event_id, student_id, name, username) VALUES (?, 'x1', 'Gus Guest', 'tg7')", (eid,))
    gus = {"Authorization": "tma " + auth.sign_init_data({"id": 7, "first_name": "Gus", "username": "tg7"}, BOT)}
    assert [e["my"]["ticketCode"] for e in c.get("/api/events", headers=gus).json() if e["id"] == eid and e["my"]]


def test_marks_by_hand_keep_the_code_alive(door):
    c, con, _, eid = door
    _reg(con, eid, login(c, 1, "ann")["id"], "ANN1")
    b = c.post("/api/roll", headers=tma(9), json={"event": eid}).json()
    con.execute("UPDATE qr_sessions SET lease_until = 1")
    assert c.post(f"/api/roll/{b['session']}/hand", headers=tma(9), json={"row": b["rows"][0]["key"], "on": True}).status_code == 200
    assert con.execute("SELECT lease_until FROM qr_sessions").fetchone()[0] > logic.now()


def test_a_new_unchecked_receipt_after_a_rejection_is_not_green(door):
    c, con, oid, _ = door
    eid = _ev(con, oid, logic.now(), price=2000)
    ann = login(c, 1, "ann")["id"]
    rid = _reg(con, eid, ann, "PAID")
    p = c.post("/api/roll", headers=tma(9), json={"event": eid}).json()["param"]
    con.execute("UPDATE registrations SET checked_in_at = ? WHERE id = ?", (logic.now() - 60, rid))
    con.execute("INSERT INTO files (sha256, kind, mime, bytes, path, owner_id, created_at) VALUES ('s', 'receipt', 'image/webp', 1, 'r/1', ?, 0)", (ann,))
    receipt = con.execute("""INSERT INTO receipts (registration_id, file_id, via, amount, flags, created_at)
        VALUES (?, last_insert_rowid(), 'app', 2000, 'resent', ?)""", (rid, logic.now() - 90)).lastrowid
    scan = lambda: _scan(c, 1, p).json()  # noqa: E731
    assert scan()["done"]                                                       # let in after a look at it: in
    con.execute("UPDATE receipts SET created_at = ? WHERE id = ?", (logic.now() - 30, receipt))
    assert scan()["refused"]                                                    # sent since she came in: a person looks first
    con.execute("UPDATE qr_sessions SET lease_until = 1")                       # the same link opened again later: no yes either
    assert "done" not in scan()
    con.execute("UPDATE qr_sessions SET lease_until = ?", (logic.now() + 600,))
    con.execute("UPDATE receipts SET reviewed_at = 1 WHERE id = ?", (receipt,))
    assert scan()["done"]
