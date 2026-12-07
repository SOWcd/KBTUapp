"""Department meetups: every scan is kept as evidence, capped per person; the volunteers ledger's checkout still runs. CI only."""
from __future__ import annotations

from kbtu import checkin, logic
from test_club_checkin import _join
from helpers import _club_runs, env, login, _scan, set_clock, tma  # noqa: F401


def _setup(c, con):
    oid = _club_runs(c, con, 9, "dana", "chess")
    president = con.execute("SELECT user_id FROM org_members WHERE org_id = ?", (oid,)).fetchone()[0]
    con.execute("UPDATE org_members SET role = 'president' WHERE org_id = ?", (oid,))
    head = _join(c, con, oid, 8, "head", "head")
    vice = _join(c, con, oid, 7, "vice", "vice")
    free = _join(c, con, oid, 1, "ann", "member")
    inside = _join(c, con, oid, 2, "bob", "member")
    elsewhere = _join(c, con, oid, 3, "cat", "member")
    outsider = login(c, 4, "outsider")["id"]
    tags = [con.execute("INSERT INTO org_tags (org_id, name, color, department, created_at) VALUES (?, ?, 'blue', 1, 0)",
                        (oid, name)).lastrowid for name in ("Media", "Design")]
    for uid, tag in ((head, tags[0]), (inside, tags[0]), (elsewhere, tags[1])):
        con.execute("INSERT INTO member_tags (tag_id, user_id) VALUES (?, ?)", (tag, uid))
    return oid, tags, {9: president, 8: head, 7: vice, 1: free, 2: inside, 3: elsewhere, 4: outsider}


def _start(c, oid, who):
    r = c.post(f"/api/orgs/{oid}/screens", headers=tma(9), json={"who": who})
    assert r.status_code == 200, r.text
    sid = r.json()["session"]
    r = c.post(f"/api/screens/{sid}/start", headers=tma(9))
    assert r.status_code == 200, r.text
    return sid, r.json()["param"]


def test_meetup_keeps_volunteer_door_runners_checkout(env, con, monkeypatch):
    c, cfg = env
    oid, tags, ids = _setup(c, con)
    monkeypatch.setattr(logic.vol, 'ORG', 'chess')
    sid, p = _start(c, oid, 'club')
    assert _scan(c, 2, p).status_code == 200
    assert not con.execute('SELECT 1 FROM qr_marks WHERE session_id = ? AND user_id = ?', (sid, ids[9])).fetchone()
    shift = con.execute('SELECT h.id FROM vol_shifts h JOIN vol_people v ON v.id = h.vol_id WHERE h.session_id = ? AND v.user_id = ?', (sid, ids[9])).fetchone()
    assert shift
    r = c.post(f'/api/screens/{sid}/out', headers=tma(9))
    assert r.status_code == 200
    p = r.json()['param']  # each phase has its own QR
    assert _scan(c, 9, p).status_code == 200
    assert con.execute('SELECT out_at FROM vol_shifts WHERE id = ?', (shift[0],)).fetchone()[0] is not None
    assert _scan(c, 4, p).status_code == 200  # departure-only evidence never invents a volunteer shift
    assert not con.execute('SELECT 1 FROM vol_people WHERE user_id = ?', (ids[4],)).fetchone()
    con.close()


def test_one_person_replaying_a_fresh_qr_is_capped(env, con):
    c, cfg = env
    oid, tags, ids = _setup(c, con)
    sid, p = _start(c, oid, tags[0])
    for _ in range(checkin.MEET_SCANS + 5):
        assert _scan(c, 4, p).status_code == 200  # the scan still answers; only the evidence stops growing
    assert _scan(c, 2, p).status_code == 200
    n = dict(con.execute('SELECT user_id, COUNT(*) FROM qr_meet_scans WHERE session_id = ? GROUP BY user_id', (sid,)).fetchall())
    assert n == {ids[4]: checkin.MEET_SCANS, ids[2]: 1}
    con.close()
