"""Event edits and reissued seats keep the price, receipt checks and waitlist honest."""
from __future__ import annotations

import json

import pytest

from kbtu import admin_events, logic, outbox, receipt
from kbtu.logic import receipts
from helpers import env, INTAKE, _paid, _shot, _status, login, set_clock, tma, uid_of  # noqa: F401


def _edit(con, eid, **changes):
    e = con.execute("SELECT * FROM events WHERE id = ?", (eid,)).fetchone()
    return ({k: e[col] for k, col in admin_events.EDIT_BASE.items()}
            | {k: bool(e[col]) for k, col in admin_events.EDIT_FLAGS.items()} | changes)


def _reg(con, eid, tg=10):
    return con.execute("SELECT * FROM registrations WHERE event_id = ? AND user_id = ?", (eid, uid_of(con, tg))).fetchone()


@pytest.mark.parametrize("status", ["going", "waitlist"])
def test_free_signups_block_new_price(env, status):
    c, cfg = env
    con, eid = _paid(c, cfg)
    url = f"/api/events/{eid}"
    assert c.patch(url, headers=tma(20), json=_edit(con, eid, price=None)).status_code == 200
    if status == "waitlist":
        assert c.post(url + "/registration", headers=tma(11), json={}).json()["my"]["status"] == "going"
    assert c.post(url + "/registration", headers=tma(10), json={}).json()["my"]["status"] == status
    before = dict(_reg(con, eid))
    paid = _edit(con, eid, price=2000, payToName="Arman A.", payPhone="87071234567")
    refused = c.patch(url, headers=tma(20), json=paid)
    assert refused.status_code == 409 and refused.json()["message"] == "paid"
    assert con.execute("SELECT price FROM events WHERE id = ?", (eid,)).fetchone()[0] is None
    assert dict(_reg(con, eid)) == before
    assert c.delete(url + "/registration", headers=tma(10)).status_code == 200
    if status == "waitlist":
        assert c.delete(url + "/registration", headers=tma(11)).status_code == 200
    assert c.patch(url, headers=tma(20), json=paid).status_code == 200  # only cancelled seats remain
    assert c.post(url + "/registration", headers=tma(10), json={}).json()["my"]["status"] == "hold"


@pytest.mark.parametrize("change", [{"freeFirst": 5}, {"payToName": "Other A."}, {"payPhone": "87071234568"}, {"price": 2000}])
def test_partial_payment_edit_keeps_price_and_hold(env, change):
    c, cfg = env
    con, eid = _paid(c, cfg)
    url = f"/api/events/{eid}"
    assert c.patch(url, headers=tma(20), json=_edit(con, eid, freeFirst=2)).status_code == 200
    assert c.post(url + "/registration", headers=tma(10), json={}).json()["my"]["status"] == "hold"
    before = dict(_reg(con, eid))
    assert c.patch(url, headers=tma(20), json=_edit(con, eid, **change)).status_code == 200
    e = con.execute("SELECT * FROM events WHERE id = ?", (eid,)).fetchone()
    assert (e["price"], e["pay_to_name"], e["pay_phone"], e["free_first"]) == (
        2000, change.get("payToName", "Arman A."), "+77071234568" if "payPhone" in change else "+77071234567", change.get("freeFirst", 2))
    assert dict(_reg(con, eid)) == before


def test_cli_free_first_edit_keeps_paid_receipt_and_locks(env, capsys):
    c, cfg = env
    con, eid = _paid(c, cfg)
    con.execute("UPDATE users SET is_founder = 1, role = 'admin' WHERE tg_id = 20")
    url = f"/api/events/{eid}"
    c.post(url + "/registration", headers=tma(10), json={})
    assert c.post(url + "/receipt", headers=tma(10), content=_shot()).status_code == 200
    before = dict(con.execute("SELECT * FROM receipts").fetchone())
    admin_events._event_edit(con, cfg, str(eid), json.dumps({"freeFirst": 5}).encode())
    assert f"edited {eid}" in capsys.readouterr().out
    assert tuple(con.execute("SELECT price, free_first FROM events WHERE id = ?", (eid,)).fetchone()) == (2000, 5)
    assert dict(con.execute("SELECT * FROM receipts").fetchone()) == before
    for change in ({"payToName": "Other A."}, {"payPhone": "87071234568"}, {"price": None}, {"price": 3000}):
        refused = c.patch(url, headers=tma(20), json=_edit(con, eid, **change))
        assert refused.status_code == 409 and refused.json()["message"] == "paid"


@pytest.mark.parametrize("audience", ["members", "leaders", "board", "tag", "higher_leaders"])
@pytest.mark.parametrize("status", ["going", "waitlist"])
def test_audience_edit_preserves_active_signup(env, audience, status):
    c, cfg = env
    con, eid = _paid(c, cfg)
    url = f"/api/events/{eid}"
    con.execute("UPDATE orgs SET can_oversee = 1 WHERE id = 1")
    assert c.patch(url, headers=tma(20), json=_edit(con, eid, price=None)).status_code == 200
    if audience in ("board", "tag"):
        for tg in (10, 11):
            con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (1, ?, 'member', 0)", (uid_of(con, tg),))
        assert c.patch(url, headers=tma(20), json=_edit(con, eid, visibility="members")).status_code == 200
    if audience == "higher_leaders":
        con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (2, 'other', 'club', 'Other', 'OT', 'laptop_3d', 0)")
        for tg in (10, 11):
            con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (2, ?, 'head', 0)", (uid_of(con, tg),))
        assert c.patch(url, headers=tma(20), json=_edit(con, eid, visibility="leaders", leadersFrom="head")).status_code == 200
    if status == "waitlist":
        assert c.post(url + "/registration", headers=tma(11), json={}).json()["my"]["status"] == "going"
    assert c.post(url + "/registration", headers=tma(10), json={}).json()["my"]["status"] == status
    change = {"visibility": audience}
    if audience == "board":
        change = {"forBoard": True}
    elif audience == "tag":
        tag = con.execute("INSERT INTO org_tags (org_id, name, color, created_at) VALUES (1, 'Helpers', '#3B6BFF', 0)").lastrowid
        change = {"meetingTag": tag}
    elif audience == "higher_leaders":
        change = {"visibility": "leaders", "leadersFrom": "president"}
    before = dict(_reg(con, eid))
    refused = c.patch(url, headers=tma(20), json=_edit(con, eid, **change))
    assert refused.status_code == 409 and refused.json()["message"] == "paid_audience"
    assert dict(_reg(con, eid)) == before
    assert _status(c, eid, 10) == status
    assert c.delete(url + "/registration", headers=tma(10)).status_code == 200


def test_first_year_free_ticket_keeps_public_audience(env):
    c, cfg = env
    con, eid = _paid(c, cfg)
    sid = f"{INTAKE % 100:02}B000001"
    con.execute("UPDATE students SET student_id = ?, course = 1, ms_oid = 'verified-first-year', ms_profile = json_object('employeeId', ?) WHERE user_id = ?", (sid, sid, uid_of(con, 10)))
    url = f"/api/events/{eid}"
    assert c.patch(url, headers=tma(20), json=_edit(con, eid, freeFirst=1)).status_code == 200
    assert c.post(url + "/registration", headers=tma(10), json={}).json()["my"]["status"] == "going"
    assert _reg(con, eid)["free"] == 1
    assert c.patch(url, headers=tma(20), json=_edit(con, eid, visibility="members")).status_code == 409
    assert c.post(url + "/door-open", headers=tma(20)).status_code == 200
    ticket = c.get(url, headers=tma(10)).json()["my"]["ticketCode"]
    assert c.post(url + "/checkin", headers=tma(20), json={"code": ticket}).json()["result"] == "ok"


def test_safe_audience_edit_and_school_only_keep_seats(env):
    c, cfg = env
    con, eid = _paid(c, cfg)
    url = f"/api/events/{eid}"
    assert c.patch(url, headers=tma(20), json=_edit(con, eid, price=None)).status_code == 200
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (1, ?, 'member', 0)", (uid_of(con, 10),))
    c.post(url + "/registration", headers=tma(10), json={})
    assert c.patch(url, headers=tma(20), json=_edit(con, eid, visibility="members")).status_code == 200
    assert _status(c, eid, 10) == "going"
    assert c.patch(url, headers=tma(20), json=_edit(con, eid, visibility="public")).status_code == 200
    assert c.post(url + "/registration", headers=tma(11), json={}).json()["my"]["status"] == "waitlist"
    con.execute("UPDATE orgs SET kind = 'school', slug = 'site' WHERE id = 1")
    con.execute("UPDATE students SET school = 'Business School' WHERE user_id = ?", (uid_of(con, 11),))
    assert c.patch(url, headers=tma(20), json=_edit(con, eid, schoolOnly=True)).status_code == 200
    assert _status(c, eid, 11) == "waitlist"
    assert c.delete(url + "/registration", headers=tma(10)).status_code == 200
    assert _status(c, eid, 11) == "going"
    assert c.post(url + "/door-open", headers=tma(20)).status_code == 200
    ticket = c.get(url, headers=tma(11)).json()["my"]["ticketCode"]
    assert c.post(url + "/checkin", headers=tma(20), json={"code": ticket}).json()["result"] == "ok"


@pytest.mark.parametrize("audience", ["members", "leaders"])
@pytest.mark.parametrize("status", ["going", "hold", "waitlist"])
def test_club_removal_cannot_strand_a_reservation(env, audience, status):
    c, cfg = env
    con, eid = _paid(c, cfg)
    url = f"/api/events/{eid}"
    member = uid_of(con, 10)
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (1, ?, 'head', 0)", (member,))
    if audience == "leaders":
        con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, can_oversee, created_at) VALUES (2, 'other', 'office', 'Other', 'OT', 'laptop_3d', 1, 0)")
        con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (2, ?, 'president', 0)", (uid_of(con, 20),))
        con.execute("UPDATE events SET org_id = 2 WHERE id = ?", (eid,))
    assert c.patch(url, headers=tma(20), json=_edit(con, eid, visibility=audience, leadersFrom="head")).status_code == 200
    if status == "waitlist":
        assert c.post(url + "/registration", headers=tma(20), json={}).json()["my"]["status"] == "hold"
    assert c.post(url + "/registration", headers=tma(10), json={}).json()["my"]["status"] == ("waitlist" if status == "waitlist" else "hold")
    if status == "going":
        assert c.post(url + "/receipt", headers=tma(10), content=_shot()).status_code == 200
    before = dict(_reg(con, eid))
    evidence = [dict(r) for r in con.execute("SELECT * FROM receipts")]
    refused = c.delete(f"/api/orgs/1/members/{member}", headers=tma(20))
    assert refused.status_code == 409 and refused.json()["message"] == "paid_audience"
    assert con.execute("SELECT 1 FROM org_members WHERE org_id = 1 AND user_id = ?", (member,)).fetchone()
    assert dict(_reg(con, eid)) == before and _status(c, eid, 10) == status
    assert [dict(r) for r in con.execute("SELECT * FROM receipts")] == evidence
    assert c.delete(url + "/registration", headers=tma(10)).status_code == 200
    assert c.delete(f"/api/orgs/1/members/{member}", headers=tma(20)).status_code == 204
    assert [dict(r) for r in con.execute("SELECT * FROM receipts")] == evidence


@pytest.mark.parametrize("public", [False, True])
def test_removal_keeps_accessible_or_finished_seats(env, public):
    c, cfg = env
    con, eid = _paid(c, cfg)
    member = uid_of(con, 10)
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (1, ?, 'member', 0)", (member,))
    url = f"/api/events/{eid}"
    if not public:
        assert c.patch(url, headers=tma(20), json=_edit(con, eid, visibility="members")).status_code == 200
    c.post(url + "/registration", headers=tma(10), json={})
    assert c.post(url + "/receipt", headers=tma(10), content=_shot()).status_code == 200
    if not public:
        con.execute("UPDATE events SET starts_at = ?, ends_at = ? WHERE id = ?", (logic.core.now() - 7200, logic.core.now() - 1, eid))
    before = dict(_reg(con, eid))
    receipt_before = dict(con.execute("SELECT * FROM receipts").fetchone())
    assert c.delete(f"/api/orgs/1/members/{member}", headers=tma(20)).status_code == 204
    assert dict(_reg(con, eid)) == before
    assert dict(con.execute("SELECT * FROM receipts").fetchone()) == receipt_before
    if public:
        assert c.delete(url + "/registration", headers=tma(10)).status_code == 200


def test_platform_ban_preserves_seat_receipt_and_auth_restriction(env):
    c, cfg = env
    con, eid = _paid(c, cfg)
    con.execute("UPDATE users SET is_founder = 1, role = 'admin' WHERE tg_id = 20")
    url = f"/api/events/{eid}"
    c.post(url + "/registration", headers=tma(10), json={})
    assert c.post(url + "/receipt", headers=tma(10), content=_shot()).status_code == 200
    assert c.post(url + "/registration", headers=tma(11), json={}).json()["my"]["status"] == "waitlist"
    before = dict(_reg(con, eid))
    evidence = dict(con.execute("SELECT * FROM receipts").fetchone())
    ban = {"userId": uid_of(con, 10), "on": True, "reason": "Test ban"}
    assert c.post("/api/admin/ban", headers=tma(20), json=ban).status_code == 200
    assert c.get(url, headers=tma(10)).status_code == 403
    assert dict(_reg(con, eid)) == before
    assert dict(con.execute("SELECT * FROM receipts").fetchone()) == evidence
    assert _status(c, eid, 11) == "waitlist"  # an occupied seat is never promised to a second student
    assert c.post("/api/admin/ban", headers=tma(20), json=ban | {"on": False}).status_code == 200
    assert _status(c, eid, 10) == "going"


@pytest.mark.parametrize("path", ["signup", "hand", "waitlist"])
def test_same_second_seat_does_not_inherit_receipt(env, monkeypatch, path):
    c, cfg = env
    now = logic.core.now()
    set_clock(monkeypatch, lambda: now)
    monkeypatch.setattr(receipt, "read", lambda _: {"amount": 1000})
    con, eid = _paid(c, cfg)
    url = f"/api/events/{eid}"
    c.post(url + "/registration", headers=tma(10), json={})
    assert c.post(url + "/receipt", headers=tma(10), content=_shot()).status_code == 200
    old = dict(con.execute("SELECT * FROM receipts").fetchone())
    assert old["created_at"] == now and "amount_short" in old["flags"]
    assert c.delete(url + "/registration", headers=tma(10)).status_code == 200
    if path == "hand":
        assert receipts.seat_by_hand(con, uid_of(con, 10), eid) == "seated (was: cancelled)"
    else:
        if path == "waitlist":
            assert c.post(url + "/registration", headers=tma(11), json={}).json()["my"]["status"] == "hold"
        assert c.post(url + "/registration", headers=tma(10), json={}).json()["my"]["status"] == ("waitlist" if path == "waitlist" else "hold")
        if path == "waitlist":
            assert c.delete(url + "/registration", headers=tma(11)).status_code == 200
            notice = dict(con.execute("SELECT * FROM bot_outbox WHERE kind = 'seat_hold' AND user_id = ? ORDER BY id DESC", (uid_of(con, 10),)).fetchone()) | {"lang": "en"}
            assert notice["ref"] == f"event:{eid}:{now + 1}"
            assert outbox._render(con, notice) is not None
            assert outbox._render(con, notice | {"ref": f"event:{eid}:{now}"}) is None
    mine = c.get(url, headers=tma(10)).json()["my"]
    assert mine["receipt"] == "none" and mine["receiptFlags"] == []
    assert _reg(con, eid)["created_at"] == now + 1
    attendee = next(a for a in c.get(url + "/attendees", headers=tma(20)).json() if a["person"]["id"] == uid_of(con, 10))
    assert attendee["receipt"] is None
    assert [r["id"] for r in attendee["previousReceipts"]] == [old["id"]]
    assert dict(con.execute("SELECT * FROM receipts WHERE id = ?", (old["id"],)).fetchone()) == old
    assert c.post(f"/api/receipts/{old['id']}/review", headers=tma(20), json={"reject": True, "why": "short"}).status_code == 204
    assert _status(c, eid, 10) == ("going" if path == "hand" else "hold")
    if path != "hand":
        fresh = c.post(url + "/receipt", headers=tma(10), content=_shot()).json()["my"]
        assert fresh["receipt"] == "accepted" and {"duplicate", "amount_short"} <= set(fresh["receiptFlags"])
        new = con.execute("SELECT created_at, flags FROM receipts ORDER BY id DESC LIMIT 1").fetchone()
        assert new["created_at"] == now + 1 and "resent" in new["flags"].split(",")
    assert c.post(url + "/door-open", headers=tma(20)).status_code == 200
    ticket = c.get(url, headers=tma(10)).json()["my"]["ticketCode"]
    door = c.post(url + "/checkin", headers=tma(20), json={"code": ticket}).json()
    assert door["result"] == ("ok" if path == "hand" else "flagged")
    assert door["flagged"] is (path != "hand")


@pytest.mark.parametrize("by_name", [False, True])
def test_admission_releases_receipt_cap_waitlist(env, monkeypatch, by_name):
    c, cfg = env
    now = logic.core.now()
    set_clock(monkeypatch, lambda: now)
    con, eid = _paid(c, cfg, seats=21)
    url = f"/api/events/{eid}"
    pres = logic.Viewer(uid_of(con, 20), "user", True)
    # Use real sign-up/upload/review rules; only image decoding is outside this fixture.
    for tg in range(30, 51):
        login(c, tg, f"guest{tg}")
        v = logic.Viewer(uid_of(con, tg), "user", True)
        assert logic.register(con, v, eid)["my"]["status"] == "hold"
        saved = {"sha256": f"receipt-{tg}", "path": f"test/{tg}", "bytes": 100, "width": 10, "height": 10}
        assert receipts.add_receipt(con, v, eid, saved, {"amount": 1000})[0]["my"]["status"] == "going"
        if tg == 30:
            rid = con.execute("SELECT MAX(id) FROM receipts").fetchone()[0]
            receipts.review_receipt(con, pres, rid, False)
    assert c.post(url + "/registration", headers=tma(10), json={}).json()["my"]["status"] == "waitlist"
    assert c.delete(url + "/registration", headers=tma(30)).status_code == 200
    assert receipts._unchecked(con, eid) == 20 and _status(c, eid, 10) == "waitlist"
    assert logic.taken(con, eid) == 20
    assert c.post(url + "/door-open", headers=tma(20)).status_code == 200
    target = uid_of(con, 31)
    ticket = c.get(url, headers=tma(31)).json()["my"]["ticketCode"]
    endpoint = url + "/checkin"
    body = {"userId": target} if by_name else {"code": ticket}
    assert c.post(endpoint, headers=tma(20), json=body).json()["result"] == "flagged"
    assert receipts._unchecked(con, eid) == 20 and _status(c, eid, 10) == "waitlist"
    login(c, 21, "helper")
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (1, ?, 'member', 0)", (uid_of(con, 21),))
    assert c.post(endpoint, headers=tma(21), json=body | {"admit": True}).json()["result"] == "ask_org"
    assert receipts._unchecked(con, eid) == 20 and _status(c, eid, 10) == "waitlist"
    result = c.post(endpoint, headers=tma(20), json=body | {"admit": True}).json()
    assert result["result"] == "ok" and result["flagged"] is True
    assert receipts._unchecked(con, eid) == 19 and _status(c, eid, 10) == "hold"
    assert logic.taken(con, eid) == 21
    held = dict(_reg(con, eid))
    assert c.post(endpoint, headers=tma(20), json=body | {"admit": True}).json()["result"] == "already"
    assert dict(_reg(con, eid)) == held
    assert con.execute("SELECT COUNT(*) FROM bot_outbox WHERE kind = 'seat_hold' AND user_id = ?", (uid_of(con, 10),)).fetchone()[0] == 1
