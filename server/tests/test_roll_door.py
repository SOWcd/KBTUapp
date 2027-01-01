"""An event's roll call is its door: nobody without a seat hears "checked in", nobody is let in twice on one name by two
helpers, and a mark never counts nowhere (roll.came, guests.tick)."""
from __future__ import annotations

import pytest

from kbtu import checkin, logic, roll
from kbtu.logic import autoev, guests
from helpers import _club_runs, _ev, _reg, _scan, env, login, tma  # noqa: F401  (env: the fixture)


@pytest.fixture
def door(env, con):
    """Club chess (tg 9 its Head), a paid event whose door is open; Ann (tg 1) and Bob (tg 2) hold seats, Cat (tg 3) none."""
    c, _ = env
    oid = _club_runs(c, con, 9, "dana", "chess")
    ids = {tg: login(c, tg, n)["id"] for tg, n in ((1, "ann"), (2, "bob"), (3, "cat"))}
    eid = _ev(con, oid, logic.now(), price=2000)
    for tg in (1, 2):
        _reg(con, eid, ids[tg], f"T{tg}")
    yield c, con, eid, ids
    con.close()


def _start(c, eid):
    b = c.post("/api/roll", headers=tma(9), json={"event": eid}).json()
    return b["session"], b["param"]


def _board(c, sid):
    b = c.get(f"/api/roll/{sid}", headers=tma(9)).json()
    return {r["name"]: r["how"] for r in b["rows"]}, [o["name"] for o in b["other"]]


def _hand(c, sid, name, on=True):
    rows = c.get(f"/api/roll/{sid}", headers=tma(9)).json()["rows"]
    return c.post(f"/api/roll/{sid}/hand", headers=tma(9), json={"row": next(r["key"] for r in rows if r["name"] == name), "on": on})


def _in(con, eid, uid):
    r = con.execute("SELECT checked_in_at FROM registrations WHERE event_id = ? AND user_id = ?", (eid, uid)).fetchone()
    return bool(r and r[0])


def _flag(con, eid, uid):
    con.execute("INSERT INTO files (sha256, kind, mime, bytes, path, owner_id, created_at) VALUES (?, 'receipt', 'image/webp', 1, ?, ?, 0)", (f"s{uid}", f"r/{uid}", uid))
    return con.execute("""INSERT INTO receipts (registration_id, file_id, via, amount, flags, created_at)
        SELECT id, last_insert_rowid(), 'app', 2000, 'duplicate', 1 FROM registrations WHERE event_id = ? AND user_id = ?""", (eid, uid)).lastrowid


def test_no_seat_is_kept_on_the_board_and_never_green(door):
    c, con, eid, ids = door
    sid, p = _start(c, eid)
    r = _scan(c, 3, p).json()
    assert r["refused"] and not r["done"]
    assert _board(c, sid) == ({"Testov Ann": None, "Testov Bob": None}, ["Testov Cat"])
    shown = c.post(f"/api/screens/{sid}/show", headers=tma(9)).json()
    assert (shown["done"], shown["pending"], shown["last"]) == (0, 0, None)     # the big QR never says "last in: Cat"
    _reg(con, eid, ids[3], "T3")                                                # the seat given: the same scan again counts
    assert _scan(c, 3, p).json()["done"] and _in(con, eid, ids[3])
    assert _board(c, sid)[0]["Testov Cat"] == "scan"                            # on a row of her own
    assert c.post(f"/api/screens/{sid}/show", headers=tma(9)).json()["last"]["name"].startswith("Cat")


def test_a_flagged_receipt_waits_for_a_look(door):
    c, con, eid, ids = door
    rid = _flag(con, eid, ids[1])
    sid, p = _start(c, eid)
    r = _scan(c, 1, p).json()
    assert r["refused"] and "flag" not in str(r)                                # never told why
    assert _hand(c, sid, "Testov Ann").json()["message"] == "flagged"
    qr = "u_" + c.get("/api/me", headers=tma(1)).json()["qr"]
    assert c.post(f"/api/screens/{sid}/badge", headers=tma(9), json={"qr": qr}).json()["message"] == "flagged"
    row = next(r["key"] for r in c.get(f"/api/roll/{sid}", headers=tma(9)).json()["rows"] if r["name"] == "Testov Ann")
    assert c.post(f"/api/roll/{sid}/link", headers=tma(9), json={"user": ids[1], "row": row}).json()["message"] == "flagged"
    c.post(f"/api/roll/{sid}/list", headers=tma(9), json={"text": "Someone Else"})   # a paste looks at every scan again
    assert _board(c, sid)[0]["Testov Ann"] is None and not _in(con, eid, ids[1])
    con.execute("UPDATE receipts SET reviewed_at = 1 WHERE id = ?", (rid,))
    assert _scan(c, 1, p).json()["done"] and _in(con, eid, ids[1])


def test_a_refund_after_the_start_takes_the_row(door):
    c, con, eid, ids = door
    rid = _flag(con, eid, ids[1])
    sid, p = _start(c, eid)
    assert c.post(f"/api/receipts/{rid}/review", headers=tma(9), json={"reject": True, "why": "unclear"}).status_code == 204
    assert "Testov Ann" not in _board(c, sid)[0]
    assert _scan(c, 1, p).json()["refused"]
    assert _board(c, sid) == ({"Testov Bob": None}, ["Testov Ann"])


def test_a_refund_after_the_finish_takes_the_hand_mark(door):
    c, con, eid, ids = door
    rid = _flag(con, eid, ids[1])
    con.execute("UPDATE receipts SET reviewed_at = 1 WHERE id = ?", (rid,))
    sid, _ = _start(c, eid)
    assert _hand(c, sid, "Testov Ann").status_code == 200 and _hand(c, sid, "Testov Bob").status_code == 200
    assert c.post(f"/api/roll/{sid}/finish", headers=tma(9)).status_code == 200
    assert c.post(f"/api/receipts/{rid}/review", headers=tma(9), json={"reject": True, "why": "unclear"}).status_code == 204
    assert _board(c, sid)[0] == {"Testov Ann": None, "Testov Bob": "hand"}


def test_before_the_door_nothing_is_marked(door):
    c, con, eid, ids = door
    con.execute("UPDATE events SET starts_at = ?, ends_at = ? WHERE id = ?", (logic.now() + 7200, logic.now() + 9000, eid))
    sid, p = _start(c, eid)
    r = _scan(c, 1, p)
    assert (r.status_code, r.json()["message"]) == (409, "not_open")
    assert _hand(c, sid, "Testov Bob").json()["message"] == "not_open"
    assert _board(c, sid) == ({"Testov Ann": None, "Testov Bob": None}, [])
    con.execute("UPDATE events SET door_open_at = ? WHERE id = ?", (logic.now(), eid))
    assert _scan(c, 1, p).json()["done"] and _in(con, eid, ids[1])


def test_two_helpers_one_seat(door):
    c, con, eid, ids = door
    sid, p = _start(c, eid)
    assert c.post(f"/api/events/{eid}/checkin", headers=tma(9), json={"code": "T1"}).json()["result"] == "ok"   # the scanner's phone
    assert _board(c, sid)[0]["Testov Ann"] == "door"                            # the board's phone sees it
    assert _hand(c, sid, "Testov Ann").json()["message"] == "already"
    assert _hand(c, sid, "Testov Bob").status_code == 200
    assert _hand(c, sid, "Testov Bob").json()["message"] == "already"
    assert c.request("DELETE", f"/api/events/{eid}/checkin/{ids[2]}", headers=tma(9)).status_code == 204
    assert _board(c, sid)[0]["Testov Bob"] is None                              # taken back in one place: in both


def test_a_row_is_never_somebody_elses(door):
    c, con, eid, ids = door
    sid, p = _start(c, eid)
    _scan(c, 3, p)
    rows = {r["name"]: r["key"] for r in c.get(f"/api/roll/{sid}", headers=tma(9)).json()["rows"]}
    link = lambda uid, row: c.post(f"/api/roll/{sid}/link", headers=tma(9), json={"user": uid, "row": row})  # noqa: E731
    assert link(ids[3], rows["Testov Ann"]).json()["message"] == "taken"        # Cat isn't let in on Ann's ticket
    assert _scan(c, 1, p).json()["done"]
    assert link(ids[1], None).status_code == 200 and not _in(con, eid, ids[1])  # "someone else": the check-in goes too
    assert link(ids[1], rows["Testov Ann"]).status_code == 200 and _in(con, eid, ids[1])


@pytest.fixture
def listed(door):
    """The same event by a guest list: two namesakes by @username, a name alone."""
    c, con, eid, ids = door
    con.execute("UPDATE events SET guest_list = 1 WHERE id = ?", (eid,))
    con.executemany("INSERT INTO event_guests (event_id, student_id, name, username) VALUES (?, ?, ?, ?)",
                    [(eid, "x1", "Testov Cat", "cat_a"), (eid, "x2", "Testov Cat", "cat_b"), (eid, "x3", "Only Name", None)])
    return door


def _came(con, key):
    return con.execute("SELECT came_at FROM event_guests WHERE student_id = ?", (key,)).fetchone()[0]


def test_guest_rows_count_at_the_door(listed):
    c, con, eid, ids = listed
    sid, p = _start(c, eid)
    assert _hand(c, sid, "Only Name").status_code == 200 and _came(con, "x3")
    assert _hand(c, sid, "Only Name", False).status_code == 200 and not _came(con, "x3")
    key = con.execute("SELECT door_key FROM event_guests WHERE student_id = 'x3'").fetchone()[0]
    tick = lambda came=True: c.post(f"/api/events/{eid}/door-pending/tick", headers=tma(9), json={"key": key, "came": came})  # noqa: E731
    assert "already" not in tick().json()
    at = _came(con, "x3")
    assert tick().json()["already"] == at and _came(con, "x3") == at            # the second helper hears it
    assert _hand(c, sid, "Only Name").json()["message"] == "already" and _board(c, sid)[0]["Only Name"] == "door"
    con.execute("UPDATE event_guests SET came_at = came_at - 700 WHERE student_id = 'x3'")
    assert tick(False).status_code == 409 and _came(con, "x3")                  # not taken back an hour later


def test_after_the_end_nobody_new_is_marked(door):
    c, con, eid, ids = door
    sid, p = _start(c, eid)
    assert _scan(c, 1, p).json()["done"]
    con.execute("UPDATE events SET starts_at = starts_at - 9000, ends_at = ? WHERE id = ?", (logic.now() - 5, eid))
    for tg in (2, 3):
        assert (_scan(c, tg, p).json()["error"], _scan(c, tg, p).json()["message"]) == ("closed", "over")
    assert _hand(c, sid, "Testov Bob").json()["message"] == "over"
    assert _scan(c, 1, p).json()["again"]                                       # in before the end: told so again


def test_let_in_by_the_list_is_in_after_the_end(listed):
    c, con, eid, ids = listed
    sid, p = _start(c, eid)
    assert not _scan(c, 7, p).json()["done"]
    row = next(r["key"] for r in c.get(f"/api/roll/{sid}", headers=tma(9)).json()["rows"] if r["name"] == "Only Name")
    guest = c.get("/api/me", headers=tma(7)).json()["id"]
    assert c.post(f"/api/roll/{sid}/link", headers=tma(9), json={"user": guest, "row": row}).status_code == 200
    con.execute("UPDATE events SET starts_at = starts_at - 9000, ends_at = ? WHERE id = ?", (logic.now() - 5, eid))
    assert c.get(f"/api/roll/{sid}", headers=tma(9)).json()["shut"] == "over"
    con.execute("UPDATE qr_marks SET scanned_at = scanned_at - 3600")
    checkin.became_student(con, login(c, 7, "gus")["id"])
    assert _board(c, sid)[0]["Only Name"] == "scan" and _board(c, sid)[1] == []
    assert _scan(c, 7, p).json()["done"]


@pytest.mark.parametrize("seat", [True, False])
def test_the_ledgers_people_scan_for_their_shift(door, monkeypatch, seat):
    """The volunteers' club: in before the door opens and out after the end, with a seat at the event or none."""
    c, con, eid, ids = door
    monkeypatch.setattr(logic.vol, "ORG", "chess")
    who = 1 if seat else 3
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) SELECT org_id, ?, 'member', 0 FROM events WHERE id = ?", (ids[who], eid))
    con.execute("UPDATE events SET starts_at = starts_at + 7200, ends_at = ends_at + 7200 WHERE id = ?", (eid,))
    sid, p = _start(c, eid)
    assert _scan(c, who, p).json()["done"] and _in(con, eid, ids[who]) == seat
    assert con.execute("SELECT COUNT(*) FROM vol_shifts WHERE session_id = ?", (sid,)).fetchone()[0] >= 1
    assert _scan(c, 2, p).json()["message"] == "not_open"                       # a guest waits all the same
    con.execute("UPDATE events SET starts_at = starts_at - 16000, ends_at = ? WHERE id = ?", (logic.now() - 5, eid))
    out = c.post(f"/api/screens/{sid}/out", headers=tma(9)).json()["param"]
    for _ in range(2):
        assert _scan(c, who, out).json()["left"]


def test_a_ledger_seat_is_no_blank_cheque(door, monkeypatch):
    c, con, eid, ids = door
    monkeypatch.setattr(logic.vol, "ORG", "chess")
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) SELECT org_id, ?, 'member', 0 FROM events WHERE id = ?", (ids[1], eid))
    con.execute("UPDATE events SET starts_at = starts_at + 86400, ends_at = ends_at + 86400 WHERE id = ?", (eid,))
    sid, p = _start(c, eid)
    assert _scan(c, 1, p).json()["done"] and not _in(con, eid, ids[1])          # the day before: a shift, not the event
    con.execute("UPDATE events SET starts_at = starts_at - 86400, ends_at = ends_at - 86400 WHERE id = ?", (eid,))
    _flag(con, eid, ids[1])
    rows = {r["name"]: r["key"] for r in c.get(f"/api/roll/{sid}", headers=tma(9)).json()["rows"]}
    r = c.post(f"/api/roll/{sid}/link", headers=tma(9), json={"user": ids[1], "row": rows["Testov Ann"]})
    assert r.json()["message"] == "flagged" and not _in(con, eid, ids[1])


def test_an_undo_never_takes_the_guests_own_scan(door):
    c, con, eid, ids = door
    sid, p = _start(c, eid)
    assert c.post(f"/api/events/{eid}/checkin", headers=tma(9), json={"userId": ids[1]}).json()["result"] == "ok"
    assert _scan(c, 1, p).json()["done"]
    assert c.request("DELETE", f"/api/events/{eid}/checkin/{ids[1]}", headers=tma(9)).status_code == 409
    assert _hand(c, sid, "Testov Bob").status_code == 200 and _scan(c, 2, p).json()["done"]
    assert _hand(c, sid, "Testov Bob", False).status_code == 200
    assert _in(con, eid, ids[1]) and _in(con, eid, ids[2])


def test_a_ticked_namesake_leaves_the_other_row_alone(listed):
    c, con, eid, ids = listed
    con.execute("UPDATE event_guests SET username = NULL")
    con.execute("UPDATE event_guests SET name = 'Testov Cat Second' WHERE student_id = 'x2'")
    sid, p = _start(c, eid)
    assert _hand(c, sid, "Testov Cat").status_code == 200                       # one Cat let in by name, then someone of that name scans
    assert _scan(c, 3, p).json()["refused"] and not _came(con, "x2")


def test_a_list_uploaded_while_the_roll_call_runs(listed):
    c, con, eid, ids = listed
    con.execute("DELETE FROM event_guests")
    sid, p = _start(c, eid)
    load = lambda *names: guests.load(con, eid, [[n, "", "", "", ""] for n in names])  # noqa: E731
    load("Wrong File"), load("Testov Cat", "Late Name")
    assert {"Testov Cat", "Late Name"} <= set(_board(c, sid)[0]) and "Wrong File" not in _board(c, sid)[0]
    assert _hand(c, sid, "Late Name").status_code == 200
    con.execute("DELETE FROM qr_expected WHERE full_name = 'Testov Cat'")       # past the board's rows: the list itself is read
    assert _scan(c, 3, p).json()["done"] and _board(c, sid)[0]["Testov Cat"] == "scan"
    assert con.execute("SELECT COUNT(*) FROM event_guests WHERE came_at IS NOT NULL").fetchone()[0] == 2


def test_a_guest_listed_by_id_is_asked_to_sign_in(listed):
    c, con, eid, ids = listed
    con.execute("DELETE FROM event_guests WHERE username IS NULL")
    sid, p = _start(c, eid)
    assert _scan(c, 7, p).json()["refused"]
    con.execute("INSERT INTO event_guests (event_id, student_id, name) VALUES (?, '24B030001', 'Buyer Jane')", (eid,))
    r = _scan(c, 7, p).json()
    assert not r["done"] and "refused" not in r and r["guests"]                 # (and told whom to ask with no KBTU account)


def test_namesakes_on_the_guest_list(listed):
    c, con, eid, ids = listed
    sid, p = _start(c, eid)
    assert _scan(c, 3, p).json()["refused"]                                     # two rows fit Cat's name: the organizers say which
    con.execute("UPDATE users SET tg_username = 'cat_a' WHERE id = ?", (ids[3],))
    tg = con.execute("SELECT tg_id FROM users WHERE id = ?", (ids[3],)).fetchone()[0]
    guests.claim_username(con, ids[3], {"id": tg, "username": "cat_a"})         # her own row is her ticket now, on the running board too
    assert _scan(c, 3, p).json()["done"] and _in(con, eid, ids[3])
    rows = [(r["user"], r["how"]) for r in c.get(f"/api/roll/{sid}", headers=tma(9)).json()["rows"] if r["name"] == "Testov Cat"]
    assert sorted(rows, key=str) == sorted([(ids[3], "scan"), (None, None)], key=str) and not _came(con, "x2")   # the other Cat is still awaited


@pytest.mark.parametrize("arrival", ["scan", "hand"])
def test_claiming_two_guest_rows_keeps_one_roll_call_row(door, arrival):
    c, con, eid, ids = door
    uid, student_id = ids[3], "24B030003"
    con.execute("UPDATE events SET guest_list = 1 WHERE id = ?", (eid,))
    con.execute("UPDATE students SET student_id = ? WHERE user_id = ?", (student_id, uid))
    con.execute("INSERT INTO event_guests (event_id, student_id, name, username) VALUES (?, 'x1', 'Cat Testov', 'cat_a')", (eid,))
    con.execute("INSERT INTO event_guests (event_id, student_id, name, surname_hash) VALUES (?, ?, 'Testov Cat', ?)",
                (eid, student_id, guests._surname_hash(eid, student_id, "testov")))
    sid, p = _start(c, eid)
    if arrival == "scan":
        assert _scan(c, 3, p).json()["done"]
    else:
        assert _hand(c, sid, "Testov Cat").status_code == 200
    before, _ = _board(c, sid)
    assert before["Testov Cat"] == arrival and before["Cat Testov"] is None

    con.execute("UPDATE users SET tg_username = 'cat_a' WHERE id = ?", (uid,))
    guests.claim_username(con, uid, {"id": 3, "username": "cat_a"})
    guests.claim(con, uid)

    board = c.get(f"/api/roll/{sid}", headers=tma(9)).json()
    assert len(board["rows"]) == 3 and not board["other"]
    cat = next(r for r in board["rows"] if r["name"] == "Cat Testov")
    assert cat["how"] == arrival and cat["user"] == (uid if arrival == "scan" else None)
    assert _in(con, eid, uid)


def test_a_seat_holder_never_takes_a_namesakes_guest_row(listed):
    c, con, eid, ids = listed
    con.execute("UPDATE event_guests SET name = 'Testov Ann' WHERE student_id = 'x3'")
    sid, p = _start(c, eid)
    con.execute("DELETE FROM qr_expected WHERE email = ?", (f"#u{ids[1]}",))    # Ann's seat came after the start
    assert _scan(c, 1, p).json()["done"] and _in(con, eid, ids[1]) and not _came(con, "x3")


def test_signing_in_after_finish_still_seats(env, con):
    """A free event: scanned in time by someone new, Finish pressed while they were at Microsoft."""
    c, _ = env
    eid = _ev(con, _club_runs(c, con, 9, "dana", "chess"), logic.now())
    sid, p = _start(c, eid)
    assert _scan(c, 7, p).json() == {"title": "Party", "done": False, "left": False, "again": False}   # the sign-in first
    assert c.post(f"/api/roll/{sid}/finish", headers=tma(9)).status_code == 200
    uid = login(c, 7, "gus")["id"]
    checkin.became_student(con, uid)
    assert _in(con, eid, uid) and _scan(c, 7, p).json()["done"]
    con.close()


def test_signed_up_for_elsewhere_is_a_list(door):
    c, con, eid, ids = door
    con.execute("UPDATE events SET external_url = 'https://example.test', price = NULL WHERE id = ?", (eid,))
    sid, p = _start(c, eid)
    assert _scan(c, 3, p).json()["done"] and _board(c, sid)[1] == ["Testov Cat"]


def _badge(c, sid, tg):
    return c.post(f"/api/screens/{sid}/badge", headers=tma(9), json={"qr": "u_" + c.get("/api/me", headers=tma(tg)).json()["qr"]}).json()


def test_a_pasted_name_is_no_seat(door):
    c, con, eid, ids = door
    sid, p = _start(c, eid)
    paste = lambda text: c.post(f"/api/roll/{sid}/list", headers=tma(9), json={"text": text})  # noqa: E731
    assert paste("Testov Cat").status_code == 200
    assert _scan(c, 3, p).json()["refused"] and not _badge(c, sid, 3)["done"]
    paste("Someone Else")                                                       # a paste looks at the scans again, never at a refused one
    assert _board(c, sid)[0]["Testov Cat"] is None and _board(c, sid)[1] == ["Testov Cat"]
    row = next(r["key"] for r in c.get(f"/api/roll/{sid}", headers=tma(9)).json()["rows"] if r["name"] == "Testov Cat")
    assert c.post(f"/api/roll/{sid}/link", headers=tma(9), json={"user": ids[3], "row": row}).status_code == 200
    assert _scan(c, 3, p).json()["done"]                                        # the organizer's own tap lets her in


def test_a_badge_after_the_ticket_is_already(door):
    c, con, eid, ids = door
    sid, p = _start(c, eid)
    assert c.post(f"/api/events/{eid}/checkin", headers=tma(9), json={"code": "T1"}).json()["result"] == "ok"
    assert _badge(c, sid, 1)["message"] == "already"
    assert _badge(c, sid, 2)["done"] and _badge(c, sid, 2)["message"] == "already"
    assert _scan(c, 1, p).json()["done"]                                        # her own phone still hears she is in


def test_a_surname_alone_is_nobodys_guest_ticket(listed):
    c, con, eid, ids = listed
    con.execute("DELETE FROM event_guests WHERE student_id != 'x3'")
    con.execute("UPDATE event_guests SET name = 'Testov'")
    sid, p = _start(c, eid)
    assert _scan(c, 3, p).json()["refused"] and not _came(con, "x3")


def test_a_guests_own_scan_is_not_undone_in_the_list(listed):
    c, con, eid, ids = listed
    con.execute("DELETE FROM event_guests WHERE student_id = 'x2'")
    con.execute("UPDATE event_guests SET username = NULL")
    sid, p = _start(c, eid)
    assert _scan(c, 3, p).json()["done"] and _came(con, "x1")
    g = next(g for g in c.get(f"/api/events/{eid}/door-pending", headers=tma(9)).json()["list"] if g["name"] == "Testov Cat")
    assert g["theirs"]
    assert c.post(f"/api/events/{eid}/door-pending/tick", headers=tma(9), json={"key": g["key"], "came": False}).status_code == 409 and _came(con, "x1")


def test_a_stale_link_moves_nobody(listed):
    c, con, eid, ids = listed
    con.execute("UPDATE event_guests SET name = 'Other Name' WHERE student_id = 'x2'")
    sid, p = _start(c, eid)
    guest = (_scan(c, 7, p), c.get("/api/me", headers=tma(7)).json()["id"])[1]
    key = {r["name"]: r["key"] for r in c.get(f"/api/roll/{sid}", headers=tma(9)).json()["rows"]}
    link = lambda row, **was: c.post(f"/api/roll/{sid}/link", headers=tma(9), json={"user": guest, "row": row, **was})  # noqa: E731
    assert link(key["Only Name"]).status_code == 200
    assert link(key["Other Name"]).json()["message"] == "taken" and _came(con, "x3") and not _came(con, "x2")
    assert link(None, was=key["Other Name"]).json()["message"] == "taken" and _came(con, "x3")
    assert link(None, was=key["Only Name"]).status_code == 200 and not _came(con, "x3")


def test_one_guest_is_one_on_the_big_screen(door):
    c, con, eid, ids = door
    sid, p = _start(c, eid)
    assert _hand(c, sid, "Testov Ann").status_code == 200 and _scan(c, 1, p).json()["done"]
    assert c.post(f"/api/screens/{sid}/show", headers=tma(9)).json()["done"] == 1


def test_scanned_in_time_signed_in_after_the_end(listed):
    """A guest listed by student ID with no name loaded: at Microsoft as the event ended."""
    c, con, eid, ids = listed
    sid, p = _start(c, eid)
    t = logic.now()
    sid_no = con.execute("SELECT student_id FROM students WHERE user_id = ?", (ids[3],)).fetchone()[0]
    con.execute("UPDATE event_guests SET username = NULL, name = 'Nobody Else'")
    con.execute("INSERT INTO event_guests (event_id, student_id, surname_hash) VALUES (?, ?, ?)", (eid, sid_no, guests._surname_hash(eid, sid_no, "testov")))
    con.execute("INSERT INTO qr_marks (session_id, user_id, scanned_at) VALUES (?, ?, ?)", (sid, ids[3], t - 60))
    con.execute("UPDATE events SET starts_at = ?, ends_at = ? WHERE id = ?", (t - 9000, t - 5, eid))
    guests.claim(con, ids[1])                                                   # someone who never scanned: nothing after the end
    guests.claim(con, ids[3]), checkin.became_student(con, ids[3])
    assert _in(con, eid, ids[3]) and not _in(con, eid, ids[1])


def test_a_guest_listed_by_name_is_asked_to_sign_in(listed):
    c, con, eid, ids = listed
    con.execute("UPDATE event_guests SET name = 'Testov Gus' WHERE student_id = 'x3'")
    sid, p = _start(c, eid)
    r = _scan(c, 7, p).json()
    assert not r["done"] and "refused" not in r and r["guests"]
    checkin.became_student(con, login(c, 7, "gus")["id"])
    assert _came(con, "x3") and _scan(c, 7, p).json()["done"]


def test_a_guest_in_by_their_scan_stays_in(listed):
    """The pasted list cleared, or the roll call finished and started again: the same scan is still a yes, and only theirs."""
    c, con, eid, ids = listed
    con.execute("UPDATE event_guests SET name = 'Testov Ann', username = NULL WHERE student_id = 'x3'")
    con.execute("DELETE FROM registrations")
    sid, p = _start(c, eid)
    assert _scan(c, 1, p).json()["done"] and _came(con, "x3")
    c.post(f"/api/roll/{sid}/list", headers=tma(9), json={"text": "Wrong Paste"})
    c.delete(f"/api/roll/{sid}/list", headers=tma(9))
    assert "Wrong Paste" not in _board(c, sid)[0] and _board(c, sid)[0]["Testov Ann"] == "scan" and _scan(c, 1, p).json()["done"]
    assert c.post(f"/api/roll/{sid}/finish", headers=tma(9)).status_code == 200
    con.execute("UPDATE students SET first_name = 'Ann' WHERE user_id = ?", (ids[2],))
    sid, p = _start(c, eid)
    assert _scan(c, 2, p).json()["refused"] and _scan(c, 1, p).json()["done"]    # a namesake of hers is not her


def test_a_linked_guest_stays_in_until_unlinked(listed):
    """Someone with no KBTU account, put on a row by the organizer: theirs in the next roll call too, until taken off it."""
    c, con, eid, ids = listed
    guest = c.get("/api/me", headers=tma(7)).json()["id"]
    link = lambda sid, row: c.post(f"/api/roll/{sid}/link", headers=tma(9), json={"user": guest, "row": row})  # noqa: E731
    key = lambda sid: next(r["key"] for r in c.get(f"/api/roll/{sid}", headers=tma(9)).json()["rows"] if r["name"] == "Only Name")  # noqa: E731
    sid, p = _start(c, eid)
    _scan(c, 7, p)
    assert link(sid, key(sid)).status_code == 200
    c.post(f"/api/roll/{sid}/finish", headers=tma(9))
    sid, p = _start(c, eid)
    assert _scan(c, 7, p).json()["done"] and _board(c, sid)[0]["Only Name"] == "scan"
    assert link(sid, None).status_code == 200 and not _came(con, "x3")
    assert _hand(c, sid, "Only Name").status_code == 200                        # the real one, by name
    assert not _scan(c, 7, p).json()["done"] and _board(c, sid)[0]["Only Name"] == "hand"


def test_part_of_a_guests_name_is_the_organizers_call(listed):
    c, con, eid, ids = listed
    con.execute("DELETE FROM event_guests WHERE student_id != 'x3'")
    con.execute("UPDATE event_guests SET name = 'Sarsenov Testov Cat' WHERE student_id = 'x3'")
    con.execute("UPDATE students SET middle_name = 'Sarsenov' WHERE user_id = ?", (ids[3],))   # typed in Settings: proves nothing
    sid, p = _start(c, eid)
    assert _scan(c, 3, p).json()["refused"] and not _came(con, "x3")
    row = c.get(f"/api/roll/{sid}", headers=tma(9)).json()["rows"]
    key = next(r["key"] for r in row if r["name"] == "Sarsenov Testov Cat")
    assert c.post(f"/api/roll/{sid}/link", headers=tma(9), json={"user": ids[3], "row": key}).status_code == 200
    assert _scan(c, 3, p).json()["done"] and _came(con, "x3")


def test_a_rejected_receipt_takes_the_pasted_row_too(door):
    c, con, eid, ids = door
    sid, p = _start(c, eid)
    c.post(f"/api/roll/{sid}/list", headers=tma(9), json={"text": "Testov Cat"})
    _reg(con, eid, ids[3], "T3")                                                # paid after the start: her scan takes the pasted name
    rid = _flag(con, eid, ids[3])
    con.execute("UPDATE receipts SET reviewed_at = 1 WHERE id = ?", (rid,))
    assert _scan(c, 3, p).json()["done"] and _board(c, sid)[0]["Testov Cat"] == "scan"
    assert c.post(f"/api/receipts/{rid}/review", headers=tma(9), json={"reject": True, "why": "unclear"}).status_code == 204
    assert c.post(f"/api/screens/{sid}/show", headers=tma(9)).json()["done"] == 0   # nor is she counted
    con.execute("UPDATE registrations SET status = 'going' WHERE user_id = ?", (ids[3],))   # signed up again: a paste is no look at the new receipt
    c.post(f"/api/roll/{sid}/list", headers=tma(9), json={"text": "Someone Else"})
    assert _board(c, sid)[0]["Testov Cat"] is None
    con.execute("UPDATE registrations SET status = 'cancelled' WHERE user_id = ?", (ids[3],))
    assert _scan(c, 3, p).json()["refused"]
    assert _board(c, sid)[0]["Testov Cat"] is None and _board(c, sid)[1] == ["Testov Cat"]


def test_an_undone_badge_leaves_the_pasted_row(door):
    c, con, eid, ids = door
    sid, p = _start(c, eid)
    c.post(f"/api/roll/{sid}/list", headers=tma(9), json={"text": "Testov Cat"})
    _reg(con, eid, ids[3], "T3")
    assert _badge(c, sid, 3)["done"] and _board(c, sid)[0]["Testov Cat"] == "scan"
    assert c.request("DELETE", f"/api/events/{eid}/checkin/{ids[3]}", headers=tma(9)).status_code == 204
    assert _board(c, sid)[0]["Testov Cat"] is None
    con.execute("UPDATE registrations SET status = 'cancelled' WHERE user_id = ?", (ids[3],))
    assert _scan(c, 3, p).json()["refused"]


def test_a_drafts_scan_is_no_seat_once_published(door):
    c, con, eid, ids = door
    con.execute("UPDATE events SET status = 'draft', starts_at = starts_at + 7200, ends_at = ends_at + 7200 WHERE id = ?", (eid,))
    sid, p = _start(c, eid)
    c.post(f"/api/roll/{sid}/list", headers=tma(9), json={"text": "Testov Cat"})
    assert _scan(c, 3, p).json()["done"] and _board(c, sid)[0]["Testov Cat"] == "scan"   # a try of the list
    assert c.post(f"/api/events/{eid}/publish", headers=tma(9), json={}).status_code == 200
    con.execute("UPDATE events SET starts_at = starts_at - 7200, ends_at = ends_at - 7200 WHERE id = ?", (eid,))
    assert _scan(c, 3, p).json()["refused"] and _board(c, sid)[0]["Testov Cat"] is None


@pytest.mark.parametrize("way", ["undo", "publish", "publish_due"])
def test_a_finished_roll_call_forgets_a_seat_taken_back(door, way):
    """Finish, then the seat goes: the same link again (checkin.GRACE) is no green mark, and nobody is counted."""
    c, con, eid, ids = door
    if way != "undo":
        con.execute("UPDATE events SET status = 'draft', starts_at = starts_at + 7200, ends_at = ends_at + 7200, created_at = 0, updated_at = 0 WHERE id = ?", (eid,))
    sid, p = _start(c, eid)
    c.post(f"/api/roll/{sid}/list", headers=tma(9), json={"text": "Testov Cat"})
    if way == "undo":
        _reg(con, eid, ids[3], "T3")
        assert _badge(c, sid, 3)["done"]
    else:
        assert _scan(c, 3, p).json()["done"]
    assert c.post(f"/api/roll/{sid}/finish", headers=tma(9)).status_code == 200 and _board(c, sid)[0]["Testov Cat"] == "scan"
    if way == "undo":
        assert c.request("DELETE", f"/api/events/{eid}/checkin/{ids[3]}", headers=tma(9)).status_code == 204
        con.execute("UPDATE registrations SET status = 'cancelled' WHERE user_id = ?", (ids[3],))
    elif way == "publish":
        assert c.post(f"/api/events/{eid}/publish", headers=tma(9), json={}).status_code == 200
    else:
        oid = con.execute("SELECT org_id FROM events WHERE id = ?", (eid,)).fetchone()[0]
        con.execute("INSERT INTO posts (id, org_id, title, created_at) VALUES (900, ?, 'p', 0)", (oid,))
        con.execute("INSERT INTO auto_events (post_id, org_id, event_id, at) VALUES (900, ?, ?, 0)", (oid, eid))
        assert autoev.publish_due(con) == 1
    assert _board(c, sid)[0]["Testov Cat"] is None
    assert con.execute("SELECT COUNT(*) FROM qr_marks WHERE session_id = ? AND done_at IS NOT NULL", (sid,)).fetchone()[0] == 0
    assert not (_scan(c, 3, p).json().get("done"))


def test_a_stale_undo_leaves_another_helpers_mark(listed):
    c, con, eid, ids = listed
    sid, p = _start(c, eid)
    row = lambda name: next(r for r in c.get(f"/api/roll/{sid}", headers=tma(9)).json()["rows"] if r["name"] == name)  # noqa: E731
    undo = lambda name, at: c.post(f"/api/roll/{sid}/hand", headers=tma(9), json={"row": row(name)["key"], "on": False, "at": at})  # noqa: E731
    assert _hand(c, sid, "Testov Ann").status_code == 200
    at = row("Testov Ann")["at"]
    assert undo("Testov Ann", at - 5).json()["message"] == "already" and _in(con, eid, ids[1])
    assert undo("Testov Ann", at).status_code == 200 and not _in(con, eid, ids[1])
    # the lists by name (People): the same
    key = con.execute("SELECT door_key FROM event_guests WHERE student_id = 'x3'").fetchone()[0]
    tick = lambda **kw: c.post(f"/api/events/{eid}/door-pending/tick", headers=tma(9), json={"key": key, **kw})  # noqa: E731
    at = tick().json()["at"]
    assert tick(came=False, at=at - 5).status_code == 409 and _came(con, "x3") == at
    assert tick(came=False, at=at).status_code == 200 and not _came(con, "x3")
    at = c.post(f"/api/events/{eid}/checkin", headers=tma(9), json={"userId": ids[2]}).json()["at"]
    gone = lambda at: c.request("DELETE", f"/api/events/{eid}/checkin/{ids[2]}?at={at}", headers=tma(9)).status_code  # noqa: E731
    assert gone(at - 5) == 409 and _in(con, eid, ids[2])
    assert gone(at) == 204 and not _in(con, eid, ids[2])


def test_an_age_never_lets_anyone_in(listed):
    c, con, eid, ids = listed
    con.execute("UPDATE events SET age_check = 1 WHERE id = ?", (eid,))
    g = lambda: tuple(con.execute("SELECT came_at IS NOT NULL, adult FROM event_guests WHERE student_id = 'x3'").fetchone())  # noqa: E731
    key = con.execute("SELECT door_key FROM event_guests WHERE student_id = 'x3'").fetchone()[0]
    tick = lambda **kw: c.post(f"/api/events/{eid}/door-pending/tick", headers=tma(9), json={"key": key, **kw}).status_code  # noqa: E731
    assert tick() == 200 and tick(came=None, adult=False) == 200 and g() == (1, 0)
    assert tick(came=False) == 200 and tick(came=None, adult=True) == 409       # the age came after the Undo
    assert g() == (0, 0)


def test_a_guest_with_no_kbtu_account_is_counted_on_the_big_screen(door):
    c, con, eid, ids = door
    _reg(con, eid, c.get("/api/me", headers=tma(7)).json()["id"], "T7")
    sid, p = _start(c, eid)
    show = lambda: (lambda s: (s["done"], s["pending"]))(c.post(f"/api/screens/{sid}/show", headers=tma(9)).json())  # noqa: E731
    assert _scan(c, 7, p).json()["done"] and show() == (1, 0)
    assert _hand(c, sid, "Testov Ann").status_code == 200 and show() == (2, 0)


def test_registered_scans_do_not_read_the_remaining_list(door, monkeypatch):
    c, con, eid, ids = door
    sid, p = _start(c, eid)
    free, reads = roll._free, []

    def remaining(*args):
        reads.append(1)
        return free(*args)

    monkeypatch.setattr(roll, "_free", remaining)
    for tg in (1, 2, 1):
        assert _scan(c, tg, p).json()["done"]
        assert _in(con, eid, ids[tg])
    assert reads == []
    assert _board(c, sid) == ({"Testov Ann": "scan", "Testov Bob": "scan"}, [])
