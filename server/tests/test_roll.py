"""A roll call (roll.py): one tap starts it, the pasted list, a scan's matching and its three states, links and hand
marks, the CSV into the chat, and that the volunteers ledger still gets its shifts."""
from __future__ import annotations

import time

import httpx
import pytest

from kbtu import checkin, logic, roll
from helpers import _club_runs, _ev, env, login, tma  # noqa: F401  (env: the fixture)


def _start(c, tg, **body):
    return c.post("/api/roll", headers=tma(tg), json=body)


def _scan(c, tg, p, first="Test"):
    return c.post("/api/checkin", headers=tma(tg, first), json={"p": p})


def _p(first, last, sid=None, tg=None, uid=1, manual=0):
    return {"id": uid, "first_name": first, "last_name": last, "student_id": sid, "tg_username": tg, "manual": manual}


def _x(key, name, sid=None, tg=None, email="#x"):
    return {"door_key": key, "full_name": name, "student_id": sid, "tg": tg, "email": email}


def test_roll_checkout_requires_arrival(env, con):
    c, _ = env
    oid = _club_runs(c, con, 9, "dana", "chess")
    ann = login(c, 1, "ann")
    host = tma(9)
    eid = _ev(con, oid, logic.now())
    con.execute("UPDATE events SET external_url = ? WHERE id = ?", ("https://example.com/signup", eid))

    for target in ({"org": oid}, {"event": eid}):
        sid = _start(c, 9, **target).json()["session"]
        listing = c.post(f"/api/roll/{sid}/list", headers=host, json={"text": "Ann Testov"})
        assert listing.status_code == 200
        screen = f"/api/screens/{sid}"
        out = c.post(f"{screen}/out", headers=host).json()
        refused = _scan(c, 1, out["param"])
        assert (refused.status_code, refused.json().get("message")) == (400, "qr_not_in")
        showed = c.post(f"{screen}/show", headers=host).json()
        assert (showed["done"], showed["departed"]) == (0, 0)
        assert not con.execute("SELECT 1 FROM qr_marks WHERE session_id = ? AND user_id = ?", (sid, ann["id"])).fetchone()

        arrival = c.post(f"{screen}/in", headers=host).json()
        assert _scan(c, 1, arrival["param"]).json()["done"] is True
        out = c.post(f"{screen}/out", headers=host).json()
        assert _scan(c, 1, out["param"]).json()["left"] is True
        showed = c.post(f"{screen}/show", headers=host).json()
        assert (showed["done"], showed["departed"]) == (1, 1)
        assert c.post(f"/api/roll/{sid}/finish", headers=host).status_code == 200

    # ticked by hand at the start (no phone), then their own scan on the way out
    sid = _start(c, 9, org=oid).json()["session"]
    row = c.post(f"/api/roll/{sid}/list", headers=host, json={"text": "Ann Testov"}).json()["rows"][0]["key"]
    assert c.post(f"/api/roll/{sid}/hand", headers=host, json={"row": row, "on": True}).status_code == 200
    out = c.post(f"/api/screens/{sid}/out", headers=host).json()
    assert _scan(c, 1, out["param"]).json()["left"] is True
    assert c.post(f"/api/roll/{sid}/finish", headers=host).status_code == 200

    meetup = c.post(f"/api/orgs/{oid}/screens", headers=host, json={"who": "all"}).json()
    screen = f"/api/screens/{meetup['session']}"
    assert c.post(f"{screen}/start", headers=host).status_code == 200
    out = c.post(f"{screen}/out", headers=host).json()
    assert _scan(c, 1, out["param"]).json()["left"] is True
    showed = c.post(f"{screen}/show", headers=host).json()
    assert (showed["done"], showed["departed"]) == (0, 0)


def test_parse():
    got = roll.parse("Name;ID\n1. Testov Ann; 24B030001\n\"Bob Testov\",@Bob_tg\n3\tCat\thttps://t.me/cat_tg\n\n@only_tg\n24b030002\n=SUM(A1)")
    assert got == [{"name": "Testov Ann", "sid": "24B030001", "tg": None}, {"name": "Bob Testov", "sid": None, "tg": "bob_tg"},
                   {"name": "Cat", "sid": None, "tg": "cat_tg"}, {"name": "@only_tg", "sid": None, "tg": "only_tg"},
                   {"name": "24B030002", "sid": "24B030002", "tg": None}, {"name": "=SUM(A1)", "sid": None, "tg": None}]
    for bad in (None, 5, "x" * (roll.TEXT + 1)):
        try:
            roll.parse(bad)
            raise AssertionError
        except logic.ApiError as e:
            assert e.code == "bad_input"


def test_pick():
    xs = [_x("a", "Testov Ann", "24B1"), _x("h", "24B2", "24B2"), _x("b", "Testov"), _x("c", "Someone", tg="bob_tg"), _x("d", "Seat", email="#u7"),
          _x("e", "\u0418\u0432\u0430\u043d\u043e\u0432 \u0418\u0432\u0430\u043d"), _x("f", "Twin Tim"), _x("g", "Tim Twin")]
    assert roll.pick(xs, _p("Zed", "Other", uid=7)) == "d"                      # the event's own sign-up
    assert roll.pick(xs, _p("Ann", "Testov", "24B1")) == "a"                    # a student ID with its row's name
    assert roll.pick(xs, _p("No", "Match", "24B1")) is None                     # ... another name on the row: not on the list
    assert roll.pick(xs, _p("No", "Match", "24B2")) == "h"                      # a row that is an ID alone
    assert roll.pick(xs, _p("No", "Match", "24B2", manual=1)) is None           # ... never a typed, unconfirmed one
    assert roll.pick(xs, _p(None, None, tg="Bob_TG", manual=None)) == "c"       # a username: anyone's, a guest's too
    assert roll.pick(xs, _p("Ivan", "Ivanov")) == "e"                           # the name across alphabets
    assert roll.pick(xs, _p("Dana", "Testov")) == "b"                           # the only row with that surname alone
    assert roll.pick(xs, _p("Ann", "Testov", "24B9")) == "b"                    # row a holds another's ID: not hers
    assert roll.pick(xs, _p("Ann", "Testov")) == "a"                            # no ID of her own: the full name
    assert roll.pick(xs, _p("Tim", "Twin")) is None                             # two rows fit: the organizer's call
    assert roll.pick(xs, _p("Ann", "Testov", manual=None)) is None              # a Telegram name proves nothing
    assert roll.pick([], _p("Ann", "Testov")) is None
    old = _x("o", "Testov Ann", tg="old_tg")                                    # a pasted @username gone old: the name still finds her
    assert roll.pick([old], _p("Ann", "Testov", tg="new_tg")) == "o" and roll.pick([{**old, "email": "#g1"}], _p("Ann", "Testov", tg="new_tg")) is None


def test_a_guest_row_takes_the_full_name():
    """A guest list's row is a ticket: every word of its name is the account's, or a patronymic it lacks."""
    fits = lambda name, *who: roll.pick([_x("k", name, email="#g1")], _p(*who)) == "k"  # noqa: E731
    assert not fits("Sarsenov Ali Bek", "Ali", "Bek") and not fits("Ali Bek Sarsenov", "Ali", "Bek")
    assert not fits("Ali Bek Testov", "Ali Bek", "Sarsenov")                    # two first names, another surname
    assert not fits("Sarsenov Ali Bek", "Ali", "Sarsenov")
    assert fits("Bek Ali", "Ali", "Bek") and fits("Sarsenov Ali", "Ali Bek", "Sarsenov")
    for patronymic in ("Serikovich", "Serikuly", "\u0421\u0435\u0440\u0438\u043a\u04b1\u043b\u044b",
                       "Serik uly", "\u0421\u0435\u0440\u0456\u043a \u04b1\u043b\u044b", "\u0421\u0435\u0440\u0456\u043a \u049b\u044b\u0437\u044b", "Serik ugli", "\u0421\u0435\u0440\u0456\u043a\u0442\u0435\u0433\u0456"):
        assert fits(f"Sarsenov Ali {patronymic}", "Ali", "Sarsenov")
    assert fits("Serik uly Ali", "Ali", "Serik uly")                            # the surname itself in two words
    assert not fits("Sarsenov Bek Ali uly", "Ali", "Sarsenov")                  # Ali's son is not Ali
    assert fits("Sarsenova Aru Serikkyzy", "Aru", "Sarsenova") and fits("Sarsenova Aru Serikovna", "Aru", "Sarsenova")
    for son in ("o'g'li", "o\u2018g\u2018li", "o\u02bbg\u02bbli", "o\u2019g\u2019li"):    # the Uzbek one, whatever the apostrophe
        assert fits(f"Karimov Sardor Alisher {son}", "Sardor", "Karimov")
    assert roll.pick([_x("p", "Sarsenov Ali Bek")], _p("Ali", "Bek")) == "p"     # a pasted list is no ticket: as before


def test_a_surname_in_one_word_or_two_is_the_same():
    two, one = "\u0421\u0435\u0440\u0456\u043a \u04b1\u043b\u044b", "\u0421\u0435\u0440\u0456\u043a\u04b1\u043b\u044b"
    for sheet, last in ((two, one), (one, two), ("Serik uly", one), ("Serikkyzy", "Serik kyzy")):
        for email in ("#x", "#g1"):
            assert roll.pick([_x("k", f"{sheet} Ali", email=email)], _p("Ali", last)) == "k"
            assert roll.pick([_x("k", f"{sheet} Ali", "24B1", email=email)], _p("Ali", last, "24B1")) == "k"
        assert roll.pick([_x("k", sheet)], _p("Ali", last)) == "k"
    assert roll.pick([_x("k", "Bek uly Ali"), _x("s", "Serik uly Ali")], _p("Ali", "Serik uly")) == "s"    # "uly" is no name to share


def test_one_tap_scan_states_link_hand_finish(env, con):
    c, cfg = env
    oid = _club_runs(c, con, 9, "dana", "chess")
    login(c, 1, "ann"), login(c, 2, "bob"), login(c, 3, "cat")
    assert _start(c, 1, org=oid).status_code == 403                             # not hers to start
    assert _start(c, 9, org="x").status_code == 400
    b = _start(c, 9, org=oid, title="  Sunday  ").json()
    sid, p = b["session"], b["param"]
    assert b["title"] == "Sunday" and b["started"] and p.startswith(f"ci_{sid}_") and b["rows"] == b["other"] == []
    assert _start(c, 9, org=oid).json()["session"] == sid                       # the button again: the same one
    assert c.get("/api/me", headers=tma(9)).json()["checkin"]["roll"] is True   # the capsule opens the board
    assert c.get(f"/api/roll/{sid}", headers=tma(1)).status_code == 403

    assert _scan(c, 1, p).json()["done"]                                        # before any list: kept, on no row
    r = _scan(c, 50, p, "Guest").json()                                         # never signed in: counted all the same
    assert r["done"] and not r["again"] and _scan(c, 50, p, "Guest").json()["again"]
    b = c.get(f"/api/roll/{sid}", headers=tma(9)).json()
    assert {(o["name"], o["student"]) for o in b["other"]} == {("Testov Ann", True), ("Guest", False)}
    assert con.execute("SELECT COUNT(*) FROM qr_marks WHERE session_id = ? AND done_at IS NOT NULL", (sid,)).fetchone()[0] == 1  # the guest waits elsewhere

    lst = lambda text: c.post(f"/api/roll/{sid}/list", headers=tma(9), json={"text": text})  # noqa: E731
    assert lst("").status_code == 400 and lst(None).status_code == 400
    assert c.post(f"/api/roll/{sid}/list", headers=tma(1), json={"text": "X"}).status_code == 403
    con.execute("UPDATE students SET student_id = '24B030002' WHERE first_name = 'Bob'")
    b = lst("Ann Testov\n24B030002\nGuest Person\nNobody Came").json()
    rows = {r["name"]: r for r in b["rows"]}
    assert rows["Ann Testov"]["how"] == "scan" and [o["name"] for o in b["other"]] == ["Guest"]   # the earlier scan found its row
    assert len(lst("Ann Testov\nNew One").json()["rows"]) == 5                  # a row it has is not doubled
    assert _scan(c, 2, p).json()["done"]                                        # Bob: by his ID, a row with no name
    assert _scan(c, 3, p).json()["done"]                                        # Cat: on no row
    b = c.get(f"/api/roll/{sid}", headers=tma(9)).json()
    rows = {r["name"]: r for r in b["rows"]}
    assert rows["24B030002"]["how"] == "scan" and rows["Guest Person"]["how"] is None
    guest = next(o["user"] for o in b["other"] if o["name"] == "Guest")
    cat = next(o["user"] for o in b["other"] if o["name"] == "Testov Cat")

    link = lambda user, row, tg=9: c.post(f"/api/roll/{sid}/link", headers=tma(tg), json={"user": user, "row": row})  # noqa: E731
    assert link(guest, rows["Guest Person"]["key"], 1).status_code == 403
    assert link(guest, "nope").status_code == 404 and link(12345, rows["Guest Person"]["key"]).status_code == 404
    b = link(guest, rows["Guest Person"]["key"]).json()                         # one tap: the guest is that row
    assert next(r for r in b["rows"] if r["name"] == "Guest Person")["how"] == "scan" and [o["user"] for o in b["other"]] == [cat]
    assert link(cat, rows["Guest Person"]["key"]).status_code == 409            # a row holds one person
    assert {o["user"] for o in link(guest, None).json()["other"]} == {cat, guest}       # and off it again
    link(guest, rows["Guest Person"]["key"])

    hand = lambda row, on=True, tg=9: c.post(f"/api/roll/{sid}/hand", headers=tma(tg), json={"row": row, "on": on})  # noqa: E731
    assert hand(rows["Nobody Came"]["key"], tg=1).status_code == 403 and hand("nope").status_code == 404
    assert next(r for r in hand(rows["Nobody Came"]["key"]).json()["rows"] if r["name"] == "Nobody Came")["how"] == "hand"
    assert next(r for r in hand(rows["Nobody Came"]["key"], False).json()["rows"] if r["name"] == "Nobody Came")["how"] is None

    b = c.post(f"/api/roll/{sid}/finish", headers=tma(9)).json()
    assert b["ended"] and b["param"] is None
    assert _scan(c, 4, p).status_code == 409                                    # finished: no new scans
    assert _start(c, 9, org=oid).json()["session"] != sid                       # the button after Finish: a new one
    b = c.delete(f"/api/roll/{sid}/list", headers=tma(9)).json()                # a wrong paste cleared: everyone back on no row
    assert b["rows"] == [] and len(b["other"]) == 4
    con.close()


def test_profile_badge_counts_on_expected_row(env, con):
    c, cfg = env
    oid = _club_runs(c, con, 9, "dana", "chess")
    student = login(c, 1, "ann")
    sid = _start(c, 9, org=oid).json()["session"]
    assert c.post(f"/api/roll/{sid}/list", headers=tma(9), json={"text": "Ann Testov"}).status_code == 200
    assert c.post(f"/api/screens/{sid}/badge", headers=tma(9), json={"qr": f"u_{student['qr']}"}).status_code == 200
    board = c.get(f"/api/roll/{sid}", headers=tma(9)).json()
    assert [(r["user"], r["how"]) for r in board["rows"]] == [(student["id"], "scan")]
    assert board["other"] == []


def test_event_gives_title_and_list_whatever_its_status(env, con):
    c, cfg = env
    oid = _club_runs(c, con, 9, "dana", "chess")
    login(c, 1, "ann")
    eid = con.execute("""INSERT INTO events (org_id, title, description, place, starts_at, status, created_by, created_at, updated_at)
        VALUES (?, 'Draft night', '', '', ?, 'draft', (SELECT id FROM users WHERE tg_id = 9), 0, 0)""", (oid, logic.now() + 9 * 86400)).lastrowid
    ann = c.get("/api/me", headers=tma(1)).json()["id"]
    con.execute("INSERT INTO registrations (event_id, user_id, status, ticket_code, created_at, updated_at) VALUES (?, ?, 'going', 't1', 0, 0)", (eid, ann))
    assert _start(c, 9, event=99999).status_code == 404
    assert _start(c, 1, event=eid).status_code == 403
    b = _start(c, 9, event=eid).json()                                          # a draft nine days off: still one tap
    assert (b["title"], b["event"], [r["name"] for r in b["rows"]]) == ("Draft night", eid, ["Testov Ann"])
    assert _start(c, 9, org=oid).json()["session"] != b["session"]              # the club's own, beside the event's
    assert _scan(c, 1, b["param"]).json()["done"]
    assert c.get(f"/api/roll/{b['session']}", headers=tma(9)).json()["rows"][0]["how"] == "scan"   # her seat's row
    assert con.execute("SELECT checked_in_at FROM registrations WHERE event_id = ?", (eid,)).fetchone()[0] is None  # a draft: never its door (a published one: the next test)
    con.close()


def test_an_events_roll_call_checks_in_who_holds_a_seat(env, con):
    """The owner: attendance at an event's roll call counts (stats, medals) as at its door; a free event seats a
    student with no seat on the spot (Dec 11), a removed one never."""
    c, cfg = env
    oid = _club_runs(c, con, 9, "dana", "chess")
    ids = {tg: (login(c, tg, n), c.get("/api/me", headers=tma(tg)).json()["id"])[1] for tg, n in ((1, "ann"), (2, "bob"), (3, "cat"), (4, "eve"))}
    eid = con.execute("""INSERT INTO events (org_id, title, description, place, starts_at, status, created_by, created_at, updated_at)
        VALUES (?, 'Night', '', '', ?, 'published', ?, 0, 0)""", (oid, logic.now(), ids[1])).lastrowid
    for tg, st in ((1, "going"), (2, "cancelled"), (4, "going")):
        con.execute("INSERT INTO registrations (event_id, user_id, status, cancel_reason, ticket_code, created_at, updated_at) VALUES (?, ?, ?, ?, ?, 0, 0)",
                    (eid, ids[tg], st, "removed" if st == "cancelled" else None, f"t{tg}"))
    b = _start(c, 9, event=eid).json()
    for tg in (1, 3):
        assert _scan(c, tg, b["param"]).json()["done"]
    assert _scan(c, 2, b["param"]).json()["refused"]
    reg = lambda tg: con.execute("SELECT checked_in_at, checked_in_by, checkin_manual FROM registrations WHERE event_id = ? AND user_id = ?", (eid, ids[tg])).fetchone()  # noqa: E731
    at = reg(1)[0]
    assert at and reg(1)[1:] == (None, 0)                                       # her seat: checked in, by her own scan
    assert con.execute("SELECT 1 FROM bot_outbox WHERE user_id = ? AND ref = ?", (ids[1], f"rate:{eid}")).fetchone()  # as the door does
    assert reg(2)[0] is None                                                    # taken off by the organizers: stays so
    assert reg(3)[0] and tuple(con.execute("SELECT status, walk_in FROM registrations WHERE event_id = ? AND user_id = ?", (eid, ids[3])).fetchone()) == ("going", 1)  # Cat, no seat: seated on the spot and in
    assert [r["how"] for r in c.get(f"/api/roll/{b['session']}", headers=tma(9)).json()["rows"] if r["user"] == ids[3]] == ["scan"]  # on a row of her own
    # not signed in: the scan waits for the sign-in (never "counted"), which seats them
    assert not _scan(c, 7, b["param"], "Guest").json()["done"]
    ids[7] = (login(c, 7, "gus"), c.get("/api/me", headers=tma(7)).json()["id"])[1]
    assert reg(7) is None
    checkin.became_student(con, ids[7])
    assert reg(7)[0] and _scan(c, 7, b["param"]).json()["done"]
    ids[8] = (login(c, 8, "hal"), c.get("/api/me", headers=tma(8)).json()["id"])[1]
    # a paid, an 18+ or a team event: a ticket, the door's own look, the teams consent; never a seat by a scan
    for on, off in (("price = 1, pay_to_name = 'A', pay_phone = '+77000000000'", "price = NULL"), ("age_check = 1", "age_check = 0"), ("team_max = 1", "team_max = NULL")):
        con.execute(f"UPDATE events SET {on} WHERE id = ?", (eid,))
        assert _scan(c, 8, b["param"]).json()["refused"] and reg(8) is None
        con.execute(f"UPDATE events SET {off} WHERE id = ?", (eid,))
    con.execute("UPDATE events SET seats = 4 WHERE id = ?", (eid,))            # full: no seat past the last one
    assert _scan(c, 8, b["param"]).json()["refused"] and reg(8) is None
    con.execute("UPDATE events SET seats = NULL WHERE id = ?", (eid,))
    con.execute("DELETE FROM registrations WHERE event_id = ? AND user_id IN (?, ?)", (eid, ids[3], ids[7]))
    assert con.execute("SELECT COUNT(*) FROM registrations WHERE event_id = ?", (eid,)).fetchone()[0] == 3
    con.execute("UPDATE registrations SET checked_in_at = 1 WHERE event_id = ? AND user_id = ?", (eid, ids[1]))
    _scan(c, 1, b["param"])
    assert reg(1)[0] == 1                                                       # once: a repeat never moves it
    row = next(r["key"] for r in c.get(f"/api/roll/{b['session']}", headers=tma(9)).json()["rows"] if r["user"] is None)
    c.post(f"/api/roll/{b['session']}/hand", headers=tma(9), json={"row": row, "on": True})
    assert reg(4)[0] and reg(4)[1:] == (c.get("/api/me", headers=tma(9)).json()["id"], 1)  # her row by hand
    c.post(f"/api/roll/{b['session']}/hand", headers=tma(9), json={"row": row, "on": False})
    assert tuple(reg(4)) == (None, None, 0)                                            # ... taken back with the hand mark

    con.execute("UPDATE events SET starts_at = ? WHERE id = ?", (logic.now() + 9 * 86400, eid))
    con.execute("UPDATE registrations SET checked_in_at = NULL WHERE event_id = ?", (eid,))
    assert _scan(c, 1, b["param"]).json()["message"] == "not_open"             # a roll call days before: its door isn't open, and says so
    assert c.post(f"/api/roll/{b['session']}/hand", headers=tma(9), json={"row": row, "on": True}).json()["message"] == "not_open"
    assert reg(1)[0] is None and reg(4)[0] is None
    con.close()


def test_a_cancelled_event_ends_its_roll_call(env, con):
    c, _ = env
    oid = _club_runs(c, con, 9, "dana", "chess")
    login(c, 1, "ann"), login(c, 2, "bob")
    eid = con.execute("""INSERT INTO events (org_id, title, description, place, starts_at, status, created_at, updated_at)
        VALUES (?, 'Night', '', '', ?, 'published', 0, 0)""", (oid, logic.now())).lastrowid
    b = _start(c, 9, event=eid).json()
    assert _scan(c, 1, b["param"]).json()["done"] and _scan(c, 50, b["param"], "Guest").json()["done"] is False
    marks = lambda: con.execute("SELECT COUNT(*) FROM qr_marks WHERE session_id = ?", (b["session"],)).fetchone()[0]  # noqa: E731
    n = marks()
    assert c.post(f"/api/events/{eid}/cancel", headers=tma(9)).status_code == 200
    assert _scan(c, 2, b["param"]).json()["message"] == "qr"   # closed: nobody is told they are checked in
    assert marks() == n == 2                                    # what was collected stays
    con.close()


def test_csv_goes_to_the_chat(env, con, monkeypatch):
    c, cfg = env
    oid = _club_runs(c, con, 9, "dana", "chess")
    login(c, 1, "ann")
    b = _start(c, 9, org=oid, title="Sunday").json()
    c.post(f"/api/roll/{b['session']}/list", headers=tma(9), json={"text": "Ann Testov\n=Absent"})
    _scan(c, 1, b["param"]), _scan(c, 50, b["param"], "Guest")
    sent = []

    async def send(_, url, *, data, files):
        assert url.endswith("/sendDocument")
        sent.append((data, files["document"]))
        return httpx.Response(200, json={"ok": True})

    monkeypatch.setattr(httpx.AsyncClient, "post", send)
    assert c.post(f"/api/roll/{b['session']}/csv", headers=tma(1)).status_code == 403
    assert c.post(f"/api/roll/{b['session']}/csv", headers=tma(9)).status_code == 204
    data, (name, body, _) = sent[0]
    text = body.decode("utf-8-sig").splitlines()
    assert name == "roll.csv" and data["chat_id"] == "9" and data["caption"].startswith("\U0001f4cb") and "1" in data["caption"]
    # no chat with the bot (never started, an Apple sign-in): said so, not "the server is down"
    async def no_chat(_, url, *, data, files):
        return httpx.Response(400, json={"ok": False, "error_code": 400, "description": "Bad Request: chat not found"})

    monkeypatch.setattr(httpx.AsyncClient, "post", no_chat)
    r = c.post(f"/api/roll/{b['session']}/csv", headers=tma(9))
    assert (r.status_code, r.json()["message"]) == (403, "no_dm")
    assert text[1].split(";")[1] == "Ann Testov" and text[2].split(";")[1] == "'=Absent" and text[3].split(";")[1] == "Guest"
    con.close()


def test_volunteers_ledger_still_counts_shifts(env, con, monkeypatch):
    c, cfg = env
    oid = _club_runs(c, con, 9, "dana", "vol")
    monkeypatch.setattr(logic.vol, "ORG", "vol")
    uid = login(c, 1, "ann")["id"]
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (?, ?, 'member', 0)", (oid, uid))
    b = _start(c, 9, org=oid).json()
    assert con.execute("SELECT 1 FROM vol_meets WHERE session_id = ?", (b["session"],)).fetchone()   # the ledger's meet, as any session's
    assert _scan(c, 1, b["param"]).json()["done"]
    assert con.execute("SELECT COUNT(*) FROM vol_shifts WHERE session_id = ?", (b["session"],)).fetchone()[0] >= 1
    con.close()


def test_door_holder_sees_the_board_not_the_list(env, con, monkeypatch):
    c, cfg = env
    oid = _club_runs(c, con, 9, "dana", "chess")
    login(c, 1, "ann")
    sid = _start(c, 9, org=oid).json()["session"]
    monkeypatch.setattr(logic.vol, "holds", lambda con, v, s: True)             # the volunteers ledger handed her the door
    assert c.get(f"/api/roll/{sid}", headers=tma(1)).status_code == 200
    assert c.post(f"/api/roll/{sid}/list", headers=tma(1), json={"text": "X"}).status_code == 403
    assert c.delete(f"/api/roll/{sid}/list", headers=tma(1)).status_code == 403
    assert c.post(f"/api/roll/{sid}/csv", headers=tma(1)).status_code == 403
    assert c.post(f"/api/roll/{sid}/hand", headers=tma(1), json={"row": "x"}).status_code == 403
    con.close()


def test_lease_and_scan_window_only_a_roll_calls(env, con):
    c, cfg = env
    oid = _club_runs(c, con, 9, "dana", "chess")
    login(c, 1, "ann"), login(c, 2, "bob")
    b = _start(c, 9, org=oid).json()
    sid = b["session"]
    lease = lambda: con.execute("SELECT lease_until FROM qr_sessions WHERE id = ?", (sid,)).fetchone()[0] - logic.now()  # noqa: E731
    assert lease() > checkin.LEASE + 5
    s = con.execute("SELECT * FROM qr_sessions WHERE id = ?", (sid,)).fetchone()
    slot = int(time.time()) // checkin.SLOT - (checkin.SCAN_OK + 40) // checkin.SLOT    # older than a door's window, inside a roll call's
    old = f"ci_{sid}_{slot}_{checkin._sig(cfg.token_key, f'ci.{sid}.{slot}.{s["phase"]}')}"
    assert _scan(c, 1, old).json()["done"]
    con.execute("UPDATE qr_sessions SET roll = 0 WHERE id = ?", (sid,))         # any other session: the old values
    assert _scan(c, 2, old).status_code == 400
    checkin._lease(con, sid)
    assert lease() <= checkin.LEASE == logic.profiles.QR_LEASE and checkin.SCAN_OK == 90
    con.close()


def test_account_deletion_takes_my_pasted_rows(env, con):
    c, cfg = env
    oid = _club_runs(c, con, 9, "dana", "chess")
    uid = login(c, 1, "ann")["id"]
    con.execute("UPDATE users SET tg_username = 'Ann_tg' WHERE id = ?", (uid,))
    sid = _start(c, 9, org=oid).json()["session"]
    c.post(f"/api/roll/{sid}/list", headers=tma(9), json={"text": "Someone Else; @ann_tg\nOther Name; 24B030009\nKept Row"})
    con.execute("UPDATE qr_expected SET student_id = '24Bann' WHERE full_name = 'Other Name'")   # her ID under another name
    logic.account.delete_me(con, logic.Viewer(uid, "user", True))
    assert [r[0] for r in con.execute("SELECT full_name FROM qr_expected WHERE session_id = ?", (sid,))] == ["Kept Row"]
    con.close()


def test_seed_caps_the_list(env, con, monkeypatch):
    c, cfg = env
    oid = _club_runs(c, con, 9, "dana", "chess")
    ann = login(c, 1, "ann")["id"]
    eid = con.execute("""INSERT INTO events (org_id, title, description, place, starts_at, status, created_by, created_at, updated_at)
        VALUES (?, 'Big', '', '', ?, 'draft', (SELECT id FROM users WHERE tg_id = 9), 0, 0)""", (oid, logic.now() + 86400)).lastrowid
    con.execute("INSERT INTO registrations (event_id, user_id, status, ticket_code, created_at, updated_at) VALUES (?, ?, 'going', 't1', 0, 0)", (eid, ann))
    for i in range(3):
        con.execute("INSERT INTO event_guests (event_id, student_id, name) VALUES (?, ?, ?)", (eid, f"g{i}", f"Guest {i}"))
    monkeypatch.setattr(roll, "ROWS", 2)
    assert len(_start(c, 9, event=eid).json()["rows"]) == 2                     # the seat and one guest: ROWS in all
    con.close()


def test_scanned_keeps_claimed_account_rows_and_name_fallback(env, con):
    c, _ = env
    oid = _club_runs(c, con, 9, "dana", "chess")
    ann, bob = login(c, 1, "ann"), login(c, 2, "bob")
    b = _start(c, 9, org=oid).json()
    sid, p = b["session"], b["param"]
    con.execute("INSERT INTO qr_expected (session_id, email, full_name) VALUES (?, ?, 'Account seat')", (sid, f"#u{ann['id']}"))
    key = con.execute("SELECT door_key FROM qr_expected WHERE session_id = ?", (sid,)).fetchone()[0]
    _scan(c, 2, p)
    con.execute("UPDATE qr_marks SET list_key = ? WHERE session_id = ? AND user_id = ?", (key, sid, bob["id"]))
    # A manual link is never stolen, including by the account named on that row.
    _scan(c, 1, p)
    assert con.execute("SELECT list_key FROM qr_marks WHERE session_id = ? AND user_id = ?", (sid, ann["id"])).fetchone()[0] is None
    roll._add(con, sid, {"name": "Ann Testov", "sid": None, "tg": None})
    _scan(c, 1, p)
    assert con.execute("SELECT list_key FROM qr_marks WHERE session_id = ? AND user_id = ?", (sid, ann["id"])).fetchone()[0] not in (None, key)
    assert con.execute("SELECT list_key FROM qr_marks WHERE session_id = ? AND user_id = ?", (sid, bob["id"])).fetchone()[0] == key


@pytest.mark.parametrize("text, matched", [("Ann Testov", True), ("Someone Else", False)])
def test_pasting_after_a_scan_returns_a_working_qr(env, con, text, matched):
    c, _ = env
    oid = _club_runs(c, con, 9, "dana", "chess")
    login(c, 1, "ann"), login(c, 2, "bob")
    b = _start(c, 9, org=oid).json()
    sid = b["session"]
    assert _scan(c, 1, b["param"]).json()["done"]
    response = c.post(f"/api/roll/{sid}/list", headers=tma(9), json={"text": text})
    assert response.status_code == 200
    b = response.json()
    assert (b["rows"][0]["how"] == "scan") == matched
    assert b["param"] and b["param"].startswith(f"ci_{sid}_")
    assert _scan(c, 2, b["param"]).json()["done"]
