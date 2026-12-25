"""Uncovered transaction and authorization boundaries; synthetic people and receipts only. CI runs this file."""
import sqlite3
import time

import pytest

from kbtu import logic
from kbtu.logic import appeals, donations, doorlist, doorscan, evreports, receipts
from kbtu.logic.account import consents, deletion
from helpers import env, ev_row, it_club, login, _paid, _reg, racing, set_clock, _shot, tma, uid_of  # noqa: F401
from test_sponsor import support, upload  # noqa: F401


def _snapshot(con, *tables):
    return {table: [tuple(r) for r in con.execute(f"SELECT * FROM {table} ORDER BY 1")] for table in tables}


@pytest.fixture
def paid(env, monkeypatch):
    c, cfg = env
    now = int(time.time())
    set_clock(monkeypatch, lambda: now)
    con, eid = _paid(c, cfg)
    try:
        assert c.post(f"/api/events/{eid}/registration", headers=tma(10)).json()["my"]["status"] == "hold"
        assert c.post(f"/api/events/{eid}/receipt", headers=tma(10), content=_shot()).status_code == 200
        assert c.post(f"/api/events/{eid}/registration", headers=tma(11)).json()["my"]["status"] == "waitlist"
        yield c, con, eid
    finally:
        con.close()


def test_receipt_replacement_failure_restores_original(paid, monkeypatch):
    c, con, eid = paid
    old = con.execute("SELECT * FROM receipts").fetchone()
    tables = ("receipts", "files", "receipt_replaced", "registrations", "meta")
    before = _snapshot(con, *tables)
    saved = {"sha256": "replacement", "path": "test/replacement", "bytes": 1, "width": 1, "height": 1}
    viewer = logic.Viewer(uid_of(con, 10), "user", True)

    def fail_after_removal(conn, *args):
        assert not conn.execute("SELECT 1 FROM receipts WHERE id = ?", (old["id"],)).fetchone()
        assert conn.execute("SELECT COUNT(*) FROM receipt_replaced").fetchone()[0] == 1
        raise sqlite3.OperationalError("injected replacement failure")

    with monkeypatch.context() as patch:
        patch.setattr(receipts, "_receipt_flags", fail_after_removal)
        with pytest.raises(sqlite3.OperationalError, match="injected replacement failure"):
            receipts.add_receipt(con, viewer, eid, saved)
    assert _snapshot(con, *tables) == before
    assert not con.in_transaction
    assert c.get(f"/api/receipts/{old['id']}/image", headers=tma(10)).status_code == 200
    # The failed attempt did not spend a replacement or lose the original payment.
    receipts.add_receipt(con, viewer, eid, saved)
    assert con.execute("SELECT COUNT(*) FROM receipt_replaced").fetchone()[0] == 1
    assert con.execute("SELECT id FROM receipts").fetchone()[0] > old["id"]


def test_receipt_rejection_failure_restores_payment_and_queue(paid, monkeypatch):
    _, con, eid = paid
    rid = con.execute("SELECT id FROM receipts").fetchone()[0]
    host = logic.Viewer(uid_of(con, 20), "user", True)
    tables = ("receipts", "registrations", "receipt_auto_checks", "audit_log", "bot_outbox")
    before = _snapshot(con, *tables)
    promote = receipts.promote

    def fail_after_promotion(conn, event):
        promote(conn, event)
        assert conn.execute("SELECT status FROM receipts WHERE id = ?", (rid,)).fetchone()[0] == "rejected"
        assert conn.execute("SELECT status FROM registrations WHERE user_id = ?", (uid_of(conn, 11),)).fetchone()[0] == "hold"
        raise sqlite3.OperationalError("injected promotion failure")

    with monkeypatch.context() as patch:
        patch.setattr(receipts, "promote", fail_after_promotion)
        with pytest.raises(sqlite3.OperationalError, match="injected promotion failure"):
            receipts.review_receipt(con, host, rid, True, "unclear")
    assert _snapshot(con, *tables) == before
    receipts.review_receipt(con, host, rid, True, "unclear")
    states = dict(con.execute("SELECT user_id, status FROM registrations WHERE event_id = ?", (eid,)))
    assert states == {uid_of(con, 10): "cancelled", uid_of(con, 11): "hold"}
    assert con.execute("SELECT COUNT(*) FROM bot_outbox WHERE kind = 'receipt_rejected'").fetchone()[0] == 1


@pytest.mark.parametrize("action", ["confirm", "reject", "undo"])
def test_donation_decision_failure_rolls_back_ledger_and_medal(support, monkeypatch, action):
    _, _, con, ids, _ = support
    did = upload(support, monkeypatch, {})["receipts"][0]["id"]
    owner = logic.Viewer(ids[60], "admin", True)
    if action != "confirm":
        donations.review(con, owner, did, {"action": "confirm", "amount": 5000, "revision": 0})
    row = con.execute("SELECT * FROM donations WHERE id = ?", (did,)).fetchone()
    tables = ("donations", "achievement_grants", "achievement_levels", "bot_outbox")
    before = _snapshot(con, *tables)
    sync = donations.sync_medal

    def fail_after_medal(conn, uid, **kwargs):
        sync(conn, uid, **kwargs)
        assert conn.execute("SELECT revision FROM donations WHERE id = ?", (did,)).fetchone()[0] == row["revision"] + 1
        raise sqlite3.OperationalError("injected medal failure")

    body = {"action": action, "amount": 5000, "revision": row["revision"]}
    with monkeypatch.context() as patch:
        patch.setattr(donations, "sync_medal", fail_after_medal)
        with pytest.raises(sqlite3.OperationalError, match="injected medal failure"):
            donations.review(con, owner, did, body)
    assert _snapshot(con, *tables) == before
    # The same revision remains usable exactly once after rollback.
    donations.review(con, owner, did, body)
    assert donations.total(con, ids[7]) == (5000 if action == "confirm" else 0)
    committed = _snapshot(con, *tables)
    with pytest.raises(logic.ApiError) as error:
        donations.review(con, owner, did, body)
    assert error.value.code == "conflict"
    assert _snapshot(con, *tables) == committed


@pytest.fixture
def door(env, con, monkeypatch):
    c, _ = env
    now = int(time.time())
    set_clock(monkeypatch, lambda: now)
    ids = {tg: login(c, tg, name)["id"] for tg, name in ((20, "pres"), (10, "member"), (11, "helper"), (12, "guest"))}
    it_club(con, ids[20], (ids[10], "member"), official=1)
    eid = ev_row(con, start=now - 60, ends=now + 3600)
    con.execute("INSERT INTO event_crew (event_id, user_id, org_id, kind, added_by, created_at) VALUES (?, ?, 1, 'door', ?, ?)",
                (eid, ids[11], ids[20], now))
    _reg(con, eid, ids[12], "PASS")
    return con, eid, ids


@pytest.mark.parametrize("operator", [10, 11])
def test_checkin_rechecks_revoked_door_right_under_lock(door, monkeypatch, operator):
    con, eid, ids = door
    viewer = logic.Viewer(ids[operator], "user", True)
    table = "org_members" if operator == 10 else "event_crew"
    before = _snapshot(con, "registrations", "achievement_grants", "achievement_levels", "bot_outbox")
    racing(monkeypatch, doorscan, lambda conn: conn.execute(f"DELETE FROM {table} WHERE user_id = ?", (viewer.id,)))
    with pytest.raises(logic.ApiError) as error:
        doorscan.checkin(con, viewer, eid, "PASS")
    assert error.value.code == "forbidden"
    assert _snapshot(con, *before) == before
    assert not con.execute(f"SELECT 1 FROM {table} WHERE user_id = ?", (viewer.id,)).fetchone()
    # The event and ticket remain usable by somebody who still runs the door.
    assert doorscan.checkin(con, logic.Viewer(ids[20], "user", True), eid, "PASS")["result"] == "ok"


@pytest.mark.parametrize("operator", [10, 11])
def test_undo_checkin_rechecks_revoked_door_right_under_lock(door, monkeypatch, operator):
    con, eid, ids = door
    viewer = logic.Viewer(ids[operator], "user", True)
    assert doorlist.checkin_by_name(con, viewer, eid, ids[12])["result"] == "ok"
    table = "org_members" if operator == 10 else "event_crew"
    before = _snapshot(con, "registrations", "achievement_grants", "achievement_levels", "bot_outbox")
    racing(monkeypatch, doorlist, lambda conn: conn.execute(f"DELETE FROM {table} WHERE user_id = ?", (viewer.id,)))
    with pytest.raises(logic.ApiError) as error:
        doorlist.undo_checkin(con, viewer, eid, ids[12])
    assert error.value.code == "forbidden"
    assert _snapshot(con, *before) == before
    assert not con.execute(f"SELECT 1 FROM {table} WHERE user_id = ?", (viewer.id,)).fetchone()
    doorlist.undo_checkin(con, logic.Viewer(ids[20], "user", True), eid, ids[12])
    assert con.execute("SELECT checked_in_at FROM registrations WHERE event_id = ?", (eid,)).fetchone()[0] is None


@pytest.mark.parametrize("who", [20, 10])
def test_report_mark_cannot_outlive_consent_withdrawal(door, monkeypatch, who):
    con, eid, ids = door
    host = logic.Viewer(ids[20], "user", True)
    member = logic.Viewer(ids[10], "user", True)
    for viewer in (host, member):
        evreports.agree(con, viewer, {"consent": evreports.CONSENT})
    racing(monkeypatch, evreports, lambda conn: evreports.withdraw(conn, host if who == 20 else member))
    with pytest.raises(logic.ApiError) as error:
        evreports.mark(con, host, eid, member.id, {"status": "present", "comment": "Helped at the door"})
    assert error.value.code == ("forbidden" if who == 20 else "conflict")
    assert error.value.message == ("report_consent" if who == 20 else "no_consent")
    assert not evreports.consented(con, ids[who])
    assert not con.execute("SELECT 1 FROM club_reports").fetchone()
    assert not con.execute("SELECT 1 FROM club_report_marks").fetchone()
    # Explicitly accepting again permits the same operation.
    evreports.agree(con, host if who == 20 else member, {"consent": evreports.CONSENT})
    evreports.mark(con, host, eid, member.id, {"status": "present"})
    assert con.execute("SELECT status FROM club_report_marks WHERE user_id = ?", (member.id,)).fetchone()[0] == "present"


@pytest.mark.parametrize("manual, student_version, user_version, accepted", [
    (1, consents.CONSENT, None, False),
    (1, consents.CONSENT, consents.PREVIOUS, False),
    (0, consents.CONSENT, None, True),
    (0, consents.CONSENT + consents.CONSENT_VOL, None, False),
    (1, consents.PREVIOUS, consents.CONSENT, True),
])
def test_policy_acceptance_requires_verified_or_explicit_consent(env, con, manual, student_version, user_version, accepted):
    c, _ = env
    uid = login(c, 10, "ann")["id"]
    con.execute("UPDATE students SET manual = ?, consent_version = ? WHERE user_id = ?", (manual, student_version, uid))
    con.execute("UPDATE users SET policy_version = ? WHERE id = ?", (user_version, uid))
    assert consents.accepted(con, uid) is accepted
    assert c.get("/api/me", headers=tma(10)).json()["consentAccepted"] is accepted
    assert c.post("/api/me/consent", headers=tma(10), json={"version": consents.CONSENT}).status_code == 200
    assert consents.accepted(con, uid)
    assert con.execute("SELECT manual FROM students WHERE user_id = ?", (uid,)).fetchone()[0] == manual


def test_deletion_cancelled_after_batch_selection_keeps_account(env, con, monkeypatch):
    c, _ = env
    uid = login(c, 10, "ann")["id"]
    con.execute("UPDATE users SET delete_at = 0 WHERE id = ?", (uid,))
    con.execute("INSERT INTO meta (key, value) VALUES (?, '1')", (f"delphotos:{uid}",))
    before = _snapshot(con, "students", "files", "org_members")
    kept = []

    def cancel(conn):
        kept.append(consents.keep_me(conn, logic.Viewer(uid, "user", True)))

    racing(monkeypatch, deletion, cancel)
    assert deletion.delete_due(con) == ([], [])
    assert len(kept) == 1 and kept[0]["deleteAt"] is None
    assert _snapshot(con, *before) == before
    assert con.execute("SELECT delete_at FROM users WHERE id = ?", (uid,)).fetchone()[0] is None
    assert not con.execute("SELECT 1 FROM meta WHERE key = ?", (f"delphotos:{uid}",)).fetchone()
    assert not con.execute("SELECT 1 FROM audit_log WHERE action = 'delete_my_data'").fetchone()
    assert len(deletion._journal(con).read_text().splitlines()) == 1  # the change of heart, no erasure


@pytest.mark.parametrize("failed_tg", [10, 11])
def test_deletion_batch_failure_rolls_back_one_account_and_continues(env, con, monkeypatch, failed_tg):
    c, _ = env
    ids = {tg: login(c, tg, name)["id"] for tg, name in ((10, "ann"), (11, "bob"), (12, "heir"))}
    failed, healthy, heir = ids[failed_tg], ids[11 if failed_tg == 10 else 10], ids[12]
    it_club(con, failed, (heir, "vice"), official=1)
    con.execute("UPDATE users SET delete_at = 0 WHERE id IN (?, ?)", (failed, healthy))
    for uid in (failed, healthy):
        con.execute("INSERT INTO files (sha256, kind, mime, bytes, path, owner_id, created_at) VALUES (?, 'avatar', 'image/webp', 1, ?, ?, 0)",
                    (f"file{uid}", f"test/photo{uid}", uid))
    user = tuple(con.execute("SELECT * FROM users WHERE id = ?", (failed,)).fetchone())
    student = tuple(con.execute("SELECT * FROM students WHERE user_id = ?", (failed,)).fetchone())
    memberships = _snapshot(con, "org_members")
    journal = deletion._deletion_log
    attempted = []

    def fail_one(conn, uid, *args, **kwargs):
        attempted.append(uid)
        if uid == failed:
            assert not conn.execute("SELECT 1 FROM students WHERE user_id = ?", (uid,)).fetchone()
            assert conn.execute("SELECT role FROM org_members WHERE user_id = ?", (heir,)).fetchone()[0] == "president"
            raise OSError("injected journal failure")
        journal(conn, uid, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(deletion, "_deletion_log", fail_one)
        assert deletion.delete_due(con) == ([], [f"test/photo{healthy}"])
    assert set(attempted) == {failed, healthy}
    assert tuple(con.execute("SELECT * FROM users WHERE id = ?", (failed,)).fetchone()) == user
    assert tuple(con.execute("SELECT * FROM students WHERE user_id = ?", (failed,)).fetchone()) == student
    assert _snapshot(con, "org_members") == memberships
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'club_handover'").fetchone()
    assert not con.execute("SELECT 1 FROM students WHERE user_id = ?", (healthy,)).fetchone()
    assert con.execute("SELECT path FROM files WHERE owner_id = ?", (failed,)).fetchone()[0] == f"test/photo{failed}"
    assert not con.execute("SELECT 1 FROM meta WHERE key = ?", (f"del-file:media:test/photo{failed}",)).fetchone()
    assert len(deletion._journal(con).read_text().splitlines()) == 2  # the healthy one and its student ID
    assert deletion.delete_due(con) == ([], [f"test/photo{failed}"])
    assert not con.execute("SELECT 1 FROM students WHERE user_id = ?", (failed,)).fetchone()
    assert con.execute("SELECT role FROM org_members WHERE user_id = ?", (heir,)).fetchone()[0] == "president"
    assert con.execute("SELECT COUNT(*) FROM bot_outbox WHERE kind = 'club_handover' AND user_id = ?", (heir,)).fetchone()[0] == 1
    assert len(deletion._journal(con).read_text().splitlines()) == 4


@pytest.mark.parametrize("desk, operation", [
    ("sg", "act"), ("help", "act"), ("sg", "solved_add"), ("sg", "solved_delete"), ("sg", "solved_restore"),
])
def test_appeal_writes_recheck_revoked_desk_grant(env, con, monkeypatch, desk, operation):
    c, _ = env
    author = logic.Viewer(login(c, 10, "ann")["id"], "user", True)
    staff = logic.Viewer(login(c, 20, "staff")["id"], "user", True)
    appeals.grant(con, None, staff.id, True, desk)
    body = {"raised": "Students asked for clearer guidance", "changed": "General guidance is now available"}
    if operation == "act":
        appeal = appeals.send(con, author, {"text": "Synthetic request for assistance", "anon": True,
                                           "consent": appeals.CONSENT if desk == "sg" else appeals.ASK_CONSENT}, desk)
        args = (appeal["id"], {"status": "closed", "answer": "The request was resolved"}, desk)
    elif operation == "solved_add":
        args = (body,)
    else:
        sid = appeals.solved_add(con, staff, body)["id"]
        if operation == "solved_restore":
            appeals.solved_delete(con, staff, sid)
        args = (sid,)
    tables = ("appeals", "appeal_solved", "bot_outbox", "audit_log")
    before = _snapshot(con, *tables)
    grants = appeals.DESKS[desk][2]
    racing(monkeypatch, appeals, lambda conn: conn.execute(f"DELETE FROM {grants} WHERE user_id = ?", (staff.id,)))
    with pytest.raises(logic.ApiError) as error:
        getattr(appeals, operation)(con, staff, *args)
    assert error.value.code == "forbidden"
    assert _snapshot(con, *tables) == before
    assert not appeals.is_sg(con, staff.id, desk)
    appeals.grant(con, None, staff.id, True, desk)
    getattr(appeals, operation)(con, staff, *args)
    assert _snapshot(con, "appeals", "appeal_solved") != {k: before[k] for k in ("appeals", "appeal_solved")}
