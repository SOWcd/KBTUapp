"""A member's QR at an event's door (checkin._door): the review's attacks (.claude/reports/checkin-review.md) now fail."""
from __future__ import annotations

import time

from kbtu import checkin, db, logic, outbox
from helpers import ev_row, it_club, _scan
from test_club_checkin import _badge
from test_core import _club_runs, env, login, tma  # noqa: F401
from test_vol import zz, _member, _agree, P  # noqa: F401


def _ev(con, org, t0, price=None, vis="public", ends=3600):
    return con.execute("""INSERT INTO events (org_id, status, title, place, starts_at, ends_at, emoji, color, price, pay_to_name, pay_phone, visibility,
        created_by, created_at, updated_at) VALUES (?, 'published', 'Party', 'Hall', ?, ?, 'trophy_3d', '#3B6BFF', ?, ?, ?, ?, 1, 0, 0)""",
        (org, t0, t0 + ends, price, price and "Dana S.", price and "+77071234567", vis)).lastrowid


def _mem(c, con, org, tg, name):
    u = login(c, tg, name)
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (?, ?, 'member', 0)", (org, u["id"]))
    return u


def _qr(c, tg, eid):
    sid = c.post(f"/api/events/{eid}/screen", headers=tma(tg)).json()["session"]
    assert c.post(f"/api/screens/{sid}/start", headers=tma(tg)).status_code == 200
    return sid, c.post(f"/api/screens/{sid}/show", headers=tma(tg)).json()


def _reg(con, eid, uid, code):
    return con.execute("INSERT INTO registrations (event_id, user_id, status, ticket_code, created_at, updated_at) VALUES (?, ?, 'going', ?, 0, 0)",
                       (eid, uid, f"{eid}-{code}")).lastrowid


def test_moved_event_reminds_only_ticket_holders(env):
    """Moving a full event re-arms its ticket's reminder, never the waitlist's."""
    c, cfg = env
    con = db.connect(cfg.db_path)
    org = _club_runs(c, con, 9, "dana")
    start = int(time.time()) + 86400
    eid = _ev(con, org, start)
    con.execute("UPDATE events SET seats = 1 WHERE id = ?", (eid,))
    ann, bob = login(c, 1, "ann"), login(c, 2, "bob")
    assert c.post(f"/api/events/{eid}/registration", headers=tma(1), json={}).json()["my"]["status"] == "going"
    assert c.post(f"/api/events/{eid}/registration", headers=tma(2), json={}).json()["my"]["status"] == "waitlist"
    reminders = lambda: [tuple(r) for r in con.execute("""SELECT user_id, send_after FROM bot_outbox
        WHERE kind = 'remind_2h' AND ref LIKE ? AND sent_at IS NULL""", (f"event:{eid}:%",))]  # noqa: E731
    assert reminders() == [(ann["id"], start - 7200)]

    moved = start + 86400
    body = {"title": "Party", "place": "Hall", "startsAt": moved, "endsAt": moved + 3600,
            "emoji": "trophy_3d", "color": "#3B6BFF", "seats": 1}
    assert c.patch(f"/api/events/{eid}", headers=tma(9), json=body).status_code == 200
    assert reminders() == [(ann["id"], moved - 7200)]
    assert {r[0] for r in con.execute("""SELECT user_id FROM bot_outbox
        WHERE kind = 'event_changed' AND ref LIKE ? AND sent_at IS NULL""", (f"event:{eid}:%",))} == {ann["id"], bob["id"]}
    con.close()


def test_reminder_rechecks_seat_at_send_time(env, monkeypatch):
    c, cfg = env
    con = db.connect(cfg.db_path)
    org = _club_runs(c, con, 9, "dana")
    start = int(time.time()) + 86400
    eid = _ev(con, org, start)
    uid = login(c, 1, "ann")["id"]
    con.execute("UPDATE users SET can_dm = 1 WHERE id = ?", (uid,))
    assert c.post(f"/api/events/{eid}/registration", headers=tma(1), json={}).json()["my"]["status"] == "going"

    monkeypatch.setattr(outbox, "now", lambda: start - 7200)
    m = next(m for m in outbox._due(con) if m["kind"] == "remind_2h")
    assert outbox._render(con, m)[2] == f"tk_{eid}"
    # Leave the queued reminder in place when the seat changes.
    con.execute("UPDATE registrations SET status = 'cancelled' WHERE event_id = ? AND user_id = ?", (eid, uid))
    assert outbox._take(con, m, False) is None
    assert tuple(con.execute("SELECT sent_at, error FROM bot_outbox WHERE id = ?", (m["id"],)).fetchone()) == (None, "gone")
    con.close()


def test_member_cant_check_themselves_in(env):
    """The member showing the QR can't scan it for themselves (as the scanner); a guest still can, and the door sees who."""
    c, cfg = env
    con = db.connect(cfg.db_path)
    org = _club_runs(c, con, 9, "dana")
    eid = _ev(con, org, int(time.time()) - 60)
    mia = _mem(c, con, org, 7, "mia")
    _reg(con, eid, mia["id"], "AAAA")
    _, q = _qr(c, 7, eid)
    r = _scan(c, 7, q["param"])
    assert r.status_code == 403 and r.json()["message"] == "own"
    assert not con.execute("SELECT checked_in_at FROM registrations WHERE event_id = ? AND user_id = ?", (eid, mia["id"])).fetchone()[0]
    login(c, 30, "zed")
    assert _scan(c, 30, q["param"]).json()["done"]                                          # an honest guest: as before
    sid = q["session"]
    assert c.post(f"/api/screens/{sid}/show", headers=tma(7)).json()["last"]["name"]        # the phone shows who just came in
    assert _scan(c, 9, q["param"]).status_code == 200                                       # whoever runs the event: may, as at the scanner
    con.close()


def test_member_gets_no_code_outside_the_door(env):
    c, cfg = env
    con = db.connect(cfg.db_path)
    org = _club_runs(c, con, 9, "dana")
    eid = _ev(con, org, int(time.time()) - 60)
    _mem(c, con, org, 7, "mia")
    _qr(c, 9, eid)
    starts_at = int(time.time()) + 86400
    con.execute("UPDATE events SET starts_at = ?, ends_at = ? WHERE id = ?", (starts_at, starts_at + 3600, eid))
    r = c.post(f"/api/events/{eid}/screen", headers=tma(7))
    assert r.status_code == 409 and r.json()["message"] == "not_open" and r.json()["at"] == starts_at - logic.DOOR_AUTO
    assert c.post(f"/api/events/{eid}/screen", headers=tma(9)).json()["param"]              # its organizer: as before
    con.execute("UPDATE events SET starts_at = ?, ends_at = ? WHERE id = ?", (int(time.time()) - 9000, int(time.time()) - 60, eid))
    assert c.post(f"/api/events/{eid}/screen", headers=tma(7)).json()["message"] == "closed"
    con.close()


def test_member_starts_from_t30_only(env):
    """A President's early opening: the member shows a running QR, but Start (the tier line) waits for T-30."""
    c, cfg = env
    con = db.connect(cfg.db_path)
    org = _club_runs(c, con, 9, "dana")
    t = int(time.time())
    eid = _ev(con, org, t + 3 * 3600)
    con.execute("UPDATE events SET door_open_at = ? WHERE id = ?", (t - 60, eid))
    _mem(c, con, org, 7, "mia")
    sid = c.post(f"/api/events/{eid}/screen", headers=tma(7)).json()["session"]
    r = c.post(f"/api/screens/{sid}/start", headers=tma(7))
    assert r.status_code == 409 and r.json()["at"] == t + 3 * 3600 - logic.DOOR_AUTO
    assert con.execute("SELECT started_at FROM qr_sessions WHERE id = ?", (sid,)).fetchone()[0] is None
    assert c.post(f"/api/screens/{sid}/start", headers=tma(9)).status_code == 200            # the organizer may
    assert c.post(f"/api/screens/{sid}/show", headers=tma(7)).json()["param"]               # ... and then the member shows it
    con.close()


def test_members_only_and_cancelled_stay_the_organizers(env):
    c, cfg = env
    con = db.connect(cfg.db_path)
    org = _club_runs(c, con, 9, "dana")
    eid = _ev(con, org, int(time.time()) - 60, vis="members")
    _mem(c, con, org, 7, "mia")
    assert c.post(f"/api/events/{eid}/screen", headers=tma(7)).json()["message"] == "door_staff"
    sid, _ = _qr(c, 9, eid)
    assert c.post(f"/api/screens/{sid}/show", headers=tma(7)).status_code == 403
    e2 = _ev(con, org, int(time.time()) - 60)
    s2 = c.post(f"/api/events/{e2}/screen", headers=tma(9)).json()["session"]
    con.execute("UPDATE events SET status = 'cancelled' WHERE id = ?", (e2,))
    assert c.post(f"/api/screens/{s2}/start", headers=tma(7)).status_code == 409
    con.close()


def test_paid_ticket_used_twice(env):
    """A screenshot went in by the scanner: the holder's QR scan says "already" (with the time), not "you're in"."""
    c, cfg = env
    con = db.connect(cfg.db_path)
    org = _club_runs(c, con, 9, "dana")
    eid = _ev(con, org, int(time.time()) - 60, price=2000)
    _mem(c, con, org, 7, "mia")
    bob = login(c, 2, "bob")
    _reg(con, eid, bob["id"], "BBBB")
    with con:
        assert logic.checkin(con, logic.Viewer(c.get("/api/me", headers=tma(7)).json()["id"], "user", True), eid, "KBTUBBBB")["result"] == "ok"
    _, q = _qr(c, 7, eid)
    r = _scan(c, 2, q["param"]).json()
    assert not r["done"] and r["already"]
    con.close()


def test_flagged_receipt_goes_to_the_scanner(env):
    c, cfg = env
    con = db.connect(cfg.db_path)
    org = _club_runs(c, con, 9, "dana")
    eid = _ev(con, org, int(time.time()) - 60, price=2000)
    _mem(c, con, org, 7, "mia")
    bob = login(c, 2, "bob")
    rid = _reg(con, eid, bob["id"], "BBBB")
    fid = con.execute("INSERT INTO files (sha256, kind, mime, bytes, width, height, path, owner_id, created_at) VALUES ('x', 'receipt', 'image/webp', 1, 1, 1, 'p', ?, 0)", (bob["id"],)).lastrowid
    con.execute("INSERT INTO receipts (registration_id, file_id, via, flags, created_at) VALUES (?, ?, 'app', 'duplicate,amount_short', 0)", (rid, fid))
    _, q = _qr(c, 7, eid)
    r = _scan(c, 2, q["param"]).json()
    assert not r["done"] and r["flagged"]
    assert not con.execute("SELECT checked_in_at FROM registrations WHERE id = ?", (rid,)).fetchone()[0]
    con.close()


def test_flagged_receipt_warns_before_admission(env):
    """Codex's release blocker: the ticket scanner and the name list record nothing for a flagged receipt; the organizer
    lets them in after a look (admit), a scanner-only helper never can."""
    c, cfg = env
    con = db.connect(cfg.db_path)
    org = _club_runs(c, con, 9, "dana")
    eid = _ev(con, org, int(time.time()) - 60, price=2000)
    bob = login(c, 2, "bob")
    rid = _reg(con, eid, bob["id"], "BBBB")
    fid = con.execute("INSERT INTO files (sha256, kind, mime, bytes, width, height, path, owner_id, created_at) VALUES ('x', 'receipt', 'image/webp', 1, 1, 1, 'p', ?, 0)", (bob["id"],)).lastrowid
    con.execute("INSERT INTO receipts (registration_id, file_id, via, flags, created_at) VALUES (?, ?, 'app', 'duplicate', 0)", (rid, fid))
    came = lambda: con.execute("SELECT checked_in_at FROM registrations WHERE id = ?", (rid,)).fetchone()[0]  # noqa: E731
    r = c.post(f"/api/events/{eid}/checkin", headers=tma(9), json={"code": "BBBB"}).json()
    assert r["result"] == "flagged" and r["person"]["id"] == bob["id"] and not came()
    r = c.post(f"/api/events/{eid}/checkin", headers=tma(9), json={"userId": bob["id"]}).json()
    assert r["result"] == "flagged" and not came()
    helper = login(c, 4, "hel")
    con.execute("INSERT INTO event_crew (event_id, user_id, org_id, kind, added_by, created_at) VALUES (?, ?, ?, 'door', 1, 0)", (eid, helper["id"], org))
    r = c.post(f"/api/events/{eid}/checkin", headers=tma(4), json={"code": "BBBB", "admit": True}).json()
    assert r["result"] == "ask_org" and "flagged" not in r and not came()                  # a helper: "call an organizer", never why
    _mem(c, con, org, 7, "mia")
    r = c.post(f"/api/events/{eid}/checkin", headers=tma(7), json={"code": "BBBB", "admit": True}).json()
    assert r["result"] == "ask_org" and not came()                                         # a plain member can't admit either
    r = c.post(f"/api/events/{eid}/checkin", headers=tma(9), json={"userId": bob["id"], "admit": True}).json()
    assert r["result"] == "ok" and r["flagged"] and came()
    con.close()


def test_leaving_after_the_door_closed(env):
    """Leaving an event's session: within its door window (+ GRACE for the crowd leaving at the end)."""
    c, cfg = env
    con = db.connect(cfg.db_path)
    org = _club_runs(c, con, 9, "dana")
    eid = _ev(con, org, int(time.time()) - 60)
    login(c, 2, "bob")
    sid, q = _qr(c, 9, eid)
    assert _scan(c, 2, q["param"]).json()["done"]
    c.post(f"/api/screens/{sid}/out", headers=tma(9))
    con.execute("UPDATE events SET starts_at = ?, ends_at = ? WHERE id = ?", (int(time.time()) - 9000, int(time.time()) - 600, eid))
    p = c.post(f"/api/screens/{sid}/show", headers=tma(9)).json()["param"]
    assert _scan(c, 2, p).json()["left"]                                                    # 10 min after the end: fine
    con.execute("UPDATE events SET ends_at = ? WHERE id = ?", (int(time.time()) - 3 * 3600, eid))
    assert _scan(c, 2, p).status_code == 409
    con.close()


def test_volunteer_sessions_stay_the_organizers(zz):
    """ZhZh: a plain member gets no code (hours, misses); the volunteers still check in and out by the organizer's QR."""
    c, _, con, org = zz
    _member(c, con, org, 3, "vika")
    t = int(time.time())
    eid = _ev(con, org, t - 60, ends=4 * 3600)
    assert c.post(f"/api/events/{eid}/screen", headers=tma(3)).json()["message"] == "door_staff"
    sid, q = _qr(c, P, eid)
    assert c.post(f"/api/screens/{sid}/show", headers=tma(3)).status_code == 403
    assert _scan(c, 3, q["param"]).json()["done"]                                           # a volunteer scanning the organizer's QR: counted
    c.post(f"/api/screens/{sid}/out", headers=tma(P))
    assert _scan(c, 3, c.post(f"/api/screens/{sid}/show", headers=tma(P)).json()["param"]).json()["left"]
    _agree(c, 3)


def test_plain_member_checks_in_as_a_guest(env):
    """Re-check (Opus): a plain member at their club's public event is a guest: they scan the organizer's screen and count.
    Only who fetched the code at the door can't use it on themselves."""
    c, cfg = env
    con = db.connect(cfg.db_path)
    org = _club_runs(c, con, 9, "dana")
    eid = _ev(con, org, int(time.time()) - 60)
    _mem(c, con, org, 7, "mia")
    _mem(c, con, org, 8, "max")
    sid = c.post(f"/api/events/{eid}/screen", headers=tma(9)).json()["session"]
    p = c.post(f"/api/screens/{sid}/start", headers=tma(9)).json()["param"]
    assert c.post("/api/checkin", headers=tma(7), json={"p": p}).json()["done"]            # Mia came as a guest
    q = c.post(f"/api/screens/{sid}/show", headers=tma(8)).json()["param"]                  # Max shows it at the door
    r = c.post("/api/checkin", headers=tma(8), json={"p": q})
    assert r.status_code == 403                                                             # ... but not on himself
    con.close()


def test_refused_paid_arrivals_do_not_count(env):
    c, cfg = env
    con = db.connect(cfg.db_path)
    org = _club_runs(c, con, 9, "dana")
    eid = _ev(con, org, int(time.time()) - 60, price=2000)
    sid, q = _qr(c, 9, eid)
    login(c, 1, "ann")
    bob = login(c, 2, "bob")
    assert not _scan(c, 1, q["param"]).json()["done"]
    assert not _badge(c, 9, sid, "u_" + bob["qr"]).json()["done"]
    assert not _scan(c, 3, q["param"]).json()["done"]
    cat = login(c, 3, "cat")
    checkin.became_student(con, cat["id"])
    show = c.post(f"/api/screens/{sid}/show", headers=tma(9)).json()
    assert show["done"] == show["pending"] == 0 and show["last"] is None
    c.post(f"/api/screens/{sid}/out", headers=tma(9))
    assert _scan(c, 3, q["param"]).json()["message"] == "qr"  # the way-in code is bound to its phase
    out = c.post(f"/api/screens/{sid}/show", headers=tma(9)).json()["param"]
    assert _scan(c, 3, out).json()["message"] == "qr_not_in"
    con.close()


def test_badge_after_ticket_scanner_counts_only_once(env):
    c, cfg = env
    con = db.connect(cfg.db_path)
    org = _club_runs(c, con, 9, "dana")
    eid = _ev(con, org, int(time.time()) - 60, price=2000)
    bob = login(c, 2, "bob")
    _reg(con, eid, bob["id"], "BBBB")
    sid, _ = _qr(c, 9, eid)
    assert c.post(f"/api/events/{eid}/checkin", headers=tma(9), json={"code": "BBBB"}).json()["result"] == "ok"
    r = _badge(c, 9, sid, "u_" + bob["qr"])
    assert r.status_code == 409 and r.json()["message"] == "already"
    assert c.post(f"/api/screens/{sid}/show", headers=tma(9)).json()["done"] == 0
    con.close()


def test_no_self_checkin_by_scanner(env):
    """7: a Member at the door can't scan their own ticket in (as by name): that's for whoever runs the event."""
    c, cfg = env
    pres, mem = login(c, 70, "pres"), login(c, 71, "mem")
    con = db.connect(cfg.db_path)
    it_club(con, pres["id"], (mem["id"], "member"))
    start = int(time.time()) - 600
    ev_row(con, title="Talk", start=start, ends=start + 7200, by=pres["id"])
    con.execute("INSERT INTO registrations (event_id, user_id, status, ticket_code, created_at, updated_at) VALUES (1, ?, 'going', '1-MMM2', 0, 0)", (mem["id"],))
    assert c.post("/api/events/1/checkin", headers=tma(71, "Mem"), json={"code": "KBTUMMM2"}).status_code == 403
    assert con.execute("SELECT checked_in_at FROM registrations WHERE user_id = ?", (mem["id"],)).fetchone()[0] is None
    assert c.post("/api/events/1/checkin", headers=tma(70, "Pres"), json={"code": "KBTUMMM2"}).json()["result"] == "ok"


def test_no_self_checkin_by_typed_name(env):
    """Review 2: a door member who typed their own name as a walk-in isn't checked in by it on a Microsoft sign-in;
    whoever runs the event (events right) still is."""
    c, cfg = env
    pres, mem = login(c, 70, "pres"), login(c, 71, "mem")
    con = db.connect(cfg.db_path)
    it_club(con, pres["id"], (mem["id"], "member"))
    start = int(time.time()) - 600
    ev_row(con, title="Talk", start=start, ends=start + 7200, by=pres["id"])
    for by, name in ((mem, "Mem Testov"), (pres, "Pres Testov")):  # typed at the door before the routes went (Nov 14)
        con.execute("INSERT INTO door_guests (event_id, full_name, norm, added_by, created_at) VALUES (1, ?, ?, ?, ?)",
                    (name, logic._norm_name(name), by["id"], start + 60))
    ms = lambda uid: logic.ms_link(con, uid, {"oid": f"o{uid}", "email": f"u{uid}@kbtu.kz", "first": "", "last": "", "profile": {}})  # noqa: E731
    came = lambda uid: con.execute("SELECT checked_in_at FROM registrations WHERE user_id = ? AND event_id = 1", (uid,)).fetchone()  # noqa: E731
    ms(mem["id"])
    assert came(mem["id"]) is None
    ms(pres["id"])
    assert came(pres["id"])[0] is not None
