"""QR check-in: a club session's QR on the organizer's phone."""
from __future__ import annotations

import time

from fastapi.testclient import TestClient

from kbtu import app as server, checkin, db, logic
from helpers import _club_runs, _csv, env, login, _scan, _signed, tma  # noqa: F401  (env: the fixture)


def _show(c, sid, tg=9):
    """The organizer's phone showing the session's QR (EventQr.svelte polls this)."""
    return c.post(f"/api/screens/{sid}/show", headers=tma(tg)).json()


def test_qr_checkin(env, con, monkeypatch):
    """A session's QR (checkin.py), shown on the organizer's phone: a scan before the sign-up waits and counts once the
    student signs up (ID prefilled from the organizers' list), a forged or stale QR is refused, the CSV has both."""
    from kbtu import checkin
    c, cfg = env
    login(c, 1, "ann")
    org = _club_runs(c, con, 9, "dana")
    sid = checkin.new(con, "Meeting", [{"email": "S_New@kbtu.kz", "name": "New Person", "studentId": "24B030001"},
                                       {"email": "s_gone@kbtu.kz", "name": "Gone Person"}], org)
    assert _show(c, sid)["param"] is None                                                   # not started: no QR
    p = c.post(f"/api/screens/{sid}/start", headers=tma(9)).json()["param"]
    con.execute("UPDATE students SET verified_at = verified_at - 60")                     # Ann: a student well before Start
    con.execute("UPDATE qr_sessions SET started_at = started_at - 30")                    # and Start a while ago
    forged = p[:-1] + ("1" if p[-1] == "0" else "0")
    assert c.post("/api/checkin", headers=tma(1), json={"p": forged}).json()["message"] == "qr"   # forged
    _, s, slot, _ = p.split("_")
    old = f"ci_{s}_{int(slot) - 40}_{checkin._sig(cfg.token_key, f'ci.{s}.{int(slot) - 40}.in')}"
    assert c.post("/api/checkin", headers=tma(1), json={"p": old}).json()["message"] == "qr_old"  # 400 s ago
    assert c.post("/api/checkin", headers=tma(1), json={"p": p}).json()["done"]           # a student: at once
    assert not c.post("/api/checkin", headers=tma(2), json={"p": p}).json()["done"]       # not yet: waits
    assert c.post("/api/checkin", headers=tma(1), json={"p": p}).json()["done"]           # Ann again: still one mark
    assert not c.post("/api/checkin", headers=tma(2), json={"p": p}).json()["done"]
    st = _show(c, sid)
    assert (st["done"], st["pending"], st["expected"]) == (1, 1, 2)
    uid = c.get("/api/me", headers=tma(2)).json()["id"]
    logic.account.ms_remember(con, uid, {"oid": "oid-2", "email": "s_new@kbtu.kz", "first": "New", "last": "Person", "employeeId": "", "profile": {}})
    assert c.get("/api/me", headers=tma(2)).json()["msPending"]["prefill"] == {"studentId": "24B030001"}
    r = c.post("/api/kbtu/manual", headers=tma(2), json={"studentId": "24B030001", "consentVersion": logic.CONSENT})
    assert r.status_code == 200, r.text
    assert _show(c, sid)["done"] == 2
    c.post(f"/api/screens/{sid}/finish", headers=tma(9))
    assert c.post("/api/checkin", headers=tma(3), json={"p": p}).status_code == 409       # finished
    rows_ = _csv(c, 9, sid).splitlines()
    assert [r.split(",")[0] for r in rows_[1:]] == ["came", "came (not on the list)", "absent"]   # the list's people first (checkin.export)
    assert rows_[1].split(",")[13] == "B" and rows_[2].split(",")[13] == "A"                     # the tier column
    con.close()


def test_qr_checkin_edges(env, con, monkeypatch):
    """The review's holes: a non-ASCII QR is a 400 (not a 500), Finish doesn't
    lose who scanned (30 min to sign in, Microsoft's path too), Start doesn't reopen, the CSV has no formulas and
    matches the list by student ID when the mail differs."""
    from kbtu import checkin
    c, cfg = env
    login(c, 1, "ann")
    sid = checkin.new(con, "Initiation", [{"email": "ann.home@gmail.com", "name": "=Ann Testov", "studentId": "24Bann",
                                            "phone": "+7 (700) 000-00-00"}], _club_runs(c, con, 9, "dana"))
    p = c.post(f"/api/screens/{sid}/start", headers=tma(9)).json()["param"]
    assert c.post("/api/checkin", headers=tma(1), json={"p": p[:-1] + "\u0436"}).status_code == 400
    assert c.post("/api/checkin", headers=tma(1), json={"p": p}).json()["done"]
    for u in (2, 4):
        assert not c.post("/api/checkin", headers=tma(u), json={"p": p}).json()["done"]  # scanned, not signed in yet
    c.post(f"/api/screens/{sid}/finish", headers=tma(9))
    assert c.post(f"/api/screens/{sid}/start", headers=tma(9)).status_code == 409         # finished stays finished
    assert c.post("/api/checkin", headers=tma(3), json={"p": p}).status_code == 409       # new after Finish: no
    import csv
    rows_ = list(csv.reader(_csv(c, 9, sid).splitlines()))
    assert [r[0] for r in rows_[1:]] == ["came", "scanned, not signed in", "scanned, not signed in"]   # by ID: not absent
    assert (rows_[1][1], rows_[1][10]) == ("'=Ann Testov", "'+7 (700) 000-00-00")     # no formulas in Excel
    assert c.post("/api/checkin", headers=tma(2), json={"p": p}).status_code == 200       # had a mark: may come back
    uid2, uid4 = (c.get("/api/me", headers=tma(u)).json()["id"] for u in (2, 4))
    logic.account.ms_remember(con, uid2, {"oid": "oid-2", "email": "two@kbtu.kz", "first": "Two", "last": "Person", "employeeId": "", "profile": {}})
    assert c.post("/api/kbtu/manual", headers=tma(2), json={"studentId": "24B030002", "consentVersion": logic.CONSENT}).status_code == 200
    con.execute("""INSERT INTO students (user_id, student_id, first_name, last_name, course, consent_version, consent_at, verified_at,
        synced_at, manual) VALUES (?, '24B030004', 'Four', 'P', 1, ?, 0, 0, 0, 1)""", (uid4, logic.CONSENT))
    logic.ms_link(con, uid4, {"oid": "oid-4", "email": "four@kbtu.kz", "first": "Four", "last": "P"})  # the relink path
    st = _show(c, sid)
    assert (st["done"], st["pending"]) == (3, 0)
    con.execute("UPDATE qr_sessions SET ended_at = ended_at - ? WHERE id = ?", (checkin.GRACE + 1, sid))
    assert c.post("/api/checkin", headers=tma(2), json={"p": p}).status_code == 409       # past the grace: closed
    con.close()


def test_checkin_way_out(env, monkeypatch):
    """Oct 30: the initiation's volunteers mark leaving on the same screen (the organizer switches it to "out"): the CSV
    has when each left and the hours; the owner then gives everyone counted the "init26" badge, once each."""
    import csv
    from kbtu import checkin
    c, cfg = env
    con = db.connect(cfg.db_path)
    org = _club_runs(c, con, 9, "dana")
    ann, bob = login(c, 1, "ann"), login(c, 2, "bob")
    sid = checkin.new(con, "Initiation", [], org)
    p = c.post(f"/api/screens/{sid}/start", headers=tma(9)).json()["param"]
    for u in (1, 2):
        assert c.post("/api/checkin", headers=tma(u), json={"p": p}).json()["left"] is False
    con.execute("UPDATE qr_marks SET scanned_at = scanned_at - 7200, done_at = done_at - 7200")  # came two hours ago
    assert c.post(f"/api/screens/{sid}/out", headers=tma(1)).status_code == 403              # a student can't switch it
    assert c.post(f"/api/screens/{sid}/out", headers=tma(9)).json()["phase"] == "out"
    p = _show(c, sid)["param"]
    assert c.post("/api/checkin", headers=tma(1), json={"p": p}).json()["left"] is True
    assert _show(c, sid)["departed"] == 1
    # the adversarial review: a "leaving" scan alone isn't being there (no mark, no badge); an old link from Telegram's
    # history can't mark leaving from home
    cleo = login(c, 3, "cleo")
    r = c.post("/api/checkin", headers=tma(3), json={"p": p})
    assert (r.status_code, r.json()["message"]) == (400, "qr_not_in") and not con.execute("SELECT 1 FROM qr_marks WHERE user_id = ?", (cleo["id"],)).fetchone()
    was = int(time.time()) // checkin.SLOT - 20
    stale = f"ci_{sid}_{was}_{checkin._sig(cfg.token_key, f'ci.{sid}.{was}.out')}"
    assert c.post("/api/checkin", headers=tma(2), json={"p": stale}).json()["message"] == "qr_old"
    rows_ = list(csv.reader(_csv(c, 9, sid).splitlines()))
    ann_row = next(r for r in rows_[1:] if r[7] == "24Bann")
    assert ann_row[14] and float(ann_row[15]) >= 1.9 and not next(r for r in rows_[1:] if r[7] == "24Bbob")[14]
    # the badge: the owner only, everyone counted, once
    assert c.post(f"/api/screens/{sid}/grant", headers=tma(9), json={"code": "init26"}).status_code == 403
    login(c, 4, "boss")
    con.execute("UPDATE users SET role = 'admin', is_founder = 1 WHERE tg_id = 4")
    assert c.post(f"/api/screens/{sid}/grant", headers=tma(4), json={"code": "init26"}).json()["granted"] == 2
    assert c.post(f"/api/screens/{sid}/grant", headers=tma(4), json={"code": "init26"}).json()["granted"] == 0
    ach = {a["code"]: a["level"] for a in c.get(f"/api/users/{ann['id']}", headers=tma(1)).json()["awards"]["achievements"]}
    assert ach["init26"] == 1
    con.close()


def test_csv_survives_an_unlinked_student(env):
    """`admin unlink` deletes the students row; that person's counted mark stays (done_at set). The CSV's tier column
    then compares None <= int: the whole list for the session is a 500."""
    c, cfg = env
    con = db.connect(cfg.db_path)
    sid = checkin.new(con, "Meeting", [], _club_runs(c, con, 9, "dana"))
    ann = login(c, 1, "ann")
    p = c.post(f"/api/screens/{sid}/start", headers=tma(9)).json()["param"]
    assert c.post("/api/checkin", headers=tma(1), json={"p": p}).json()["done"]
    con.execute("DELETE FROM students WHERE user_id = ?", (ann["id"],))   # what admin.py `unlink` does
    x = TestClient(server.create(cfg), raise_server_exceptions=False)
    url = x.post(f"/api/screens/{sid}/csv", headers=tma(9)).json()["url"]
    assert x.get(url).status_code == 200
    con.close()


def test_demoted_admins_link_stops_granting(env, con):
    """An admin's one-time award link outlives the admin: after the owner takes the role away, the link still hands
    out the award in that person's name (granted_by is someone who can no longer grant)."""
    c, cfg = env
    boss, adm = login(c, 60, "boss"), login(c, 61, "adm")
    login(c, 62, "bob")
    con.execute("UPDATE users SET role = 'admin', is_founder = 1 WHERE id = ?", (boss["id"],))
    con.execute("UPDATE users SET role = 'admin' WHERE id = ?", (adm["id"],))
    token = logic.grant_link(con, logic.Viewer(adm["id"], "admin", True), "init26")
    assert c.post("/api/admin/staff", headers=tma(60), json={"userId": adm["id"], "role": "user"}).status_code == 200
    assert c.post(f"/api/grant-links/{token}", headers=tma(62)).json().get("error") == "closed"
    con.close()


def test_share_badge_link_bad_code_is_400(env, con):
    """The owner's "Link for everyone" with a non-string code: `code in BADGE_OF` on a list is a TypeError, a 500."""
    c, cfg = env
    boss = login(c, 60, "boss")
    con.execute("UPDATE users SET role = 'admin', is_founder = 1 WHERE id = ?", (boss["id"],))
    x = TestClient(server.create(cfg), raise_server_exceptions=False)
    assert x.post("/api/share", headers=tma(60), json={"kind": "gl", "code": ["init26"], "uses": None}).status_code == 400
    con.close()


def test_a_started_session_nothing_shows_stops(env, con):
    """Start alone leases it too: a code only ever read from the session list dies with the lease"""
    c, cfg = env
    oid = _club_runs(c, con, 9, "dana")
    sid = checkin.new(con, "Meeting", [], oid)
    p = c.post(f"/api/screens/{sid}/start", headers=tma(9)).json()["param"]
    con.execute("UPDATE qr_sessions SET lease_until = ? WHERE id = ?", (int(time.time()) - 1, sid))
    login(c, 1, "ann")
    assert _scan(c, 1, p).status_code == 400
    con.close()


def test_a_sessions_qr_refuses_forged_stale_and_unshown(env, con):
    c, cfg = env
    sid = checkin.new(con, "Meeting", [], _club_runs(c, con, 9, "dana"))
    c.post(f"/api/screens/{sid}/start", headers=tma(9))
    p = _show(c, sid)["param"]
    ann = login(c, 1, "ann")
    slot = int(time.time()) // checkin.SLOT
    assert _scan(c, 1, f"ci_{sid}_{slot}_{'0' * 16}").status_code == 400                   # forged
    assert _scan(c, 1, p[:-1] + ("0" if p[-1] != "0" else "1")).status_code == 400
    old = slot - (checkin.SCAN_OK + checkin.SLOT) // checkin.SLOT - 1
    assert _scan(c, 1, _signed(cfg, sid, old)).status_code == 400                          # stale
    assert _scan(c, 1, _signed(cfg, sid, slot + 99)).status_code == 400                    # not yet
    # the phone closed: the session still runs, its code stops with the lease, and a poll brings it back
    con.execute("UPDATE qr_sessions SET lease_until = ? WHERE id = ?", (int(time.time()) - 1, sid))
    assert _scan(c, 1, p).status_code == 400
    assert con.execute("SELECT ended_at FROM qr_sessions WHERE id = ?", (sid,)).fetchone()[0] is None
    assert not con.execute("SELECT 1 FROM qr_marks WHERE user_id = ?", (ann["id"],)).fetchone()
    assert _scan(c, 1, _show(c, sid)["param"]).json()["done"]
    con.close()


def test_only_its_organizers_run_a_session_and_its_csv_link_is_short_lived(env, con, monkeypatch):
    c, cfg = env
    sid = checkin.new(con, "Initiation", [], _club_runs(c, con, 9, "dana"))
    _club_runs(c, con, 8, "omar", "inc")
    login(c, 1, "ann")
    for tg in (1, 8):                                                                        # a student, another club's Head
        for act in ("start", "show", "finish", "csv"):
            assert c.post(f"/api/screens/{sid}/{act}", headers=tma(tg)).status_code == 403
    assert c.get("/api/screens", headers=tma(1)).json() == [] and c.get("/api/screens", headers=tma(8)).json() == []
    assert c.post(f"/api/screens/{sid}/start", headers=tma(9)).json()["param"]
    url = c.post(f"/api/screens/{sid}/csv", headers=tma(9)).json()["url"]
    assert c.get(url.replace("k=", "k=0")).status_code == 403 and c.get(url).status_code == 200
    e = int(url.split("e=")[1].split("&")[0])
    monkeypatch.setattr(checkin, "now", lambda: e + 1)
    assert c.get(url).status_code == 403                                                     # the link is short-lived
    con.close()
