"""The running check-in in the capsule (/api/me: checkin) and the old door check-ins' sessions (an event's own guest
QR, its team's): kept as history, never started or scanned again (checkin._legacy)."""
from __future__ import annotations

import time

from kbtu import checkin
from helpers import _club_runs, _signed, env, ev_row, login, tma  # noqa: F401  (env: the fixture)


def _me(c, tg):
    return c.get("/api/me", headers=tma(tg)).json()


def _meetup(c, con):
    """A club whose Head is tg 9, and its own session, started: (club, session)."""
    oid = _club_runs(c, con, 9, "dana", "chess")
    sid = c.post(f"/api/orgs/{oid}/screens", headers=tma(9), json={"title": "Meet", "who": "all"}).json()["session"]
    assert c.post(f"/api/screens/{sid}/start", headers=tma(9)).json()["started"]
    return oid, sid


def test_organizer_sees_it_and_it_goes_with_finish(env, con):
    c, cfg = env
    _, sid = _meetup(c, con)
    me = _me(c, 9)
    assert me["bigScreen"] == "pair" and me["checkin"]["session"] == sid
    assert me["checkin"]["param"] is None                                # the rotating code never rides in /me
    c.post(f"/api/screens/{sid}/finish", headers=tma(9))
    assert _me(c, 9)["checkin"] is None
    con.close()


def test_ordinary_students_and_the_admin_see_nothing(env, con):
    c, cfg = env
    _meetup(c, con)
    login(c, 3, "cat"), login(c, 4, "root")
    con.execute("UPDATE users SET role = 'admin' WHERE tg_id = 4")
    for tg in (3, 4):
        me = _me(c, tg)
        assert me["checkin"] is None and me["bigScreen"] is None
    con.close()


def test_old_event_sessions_take_no_start_and_no_scan(env, con):
    c, cfg = env
    oid, _ = _meetup(c, con)
    t = int(time.time())
    ev_row(con, 77, oid, start=t - 60, ends=t + 3600, visibility="public")
    old = con.execute("INSERT INTO qr_sessions (title, pin_hash, org_id, event_id, created_at) VALUES ('Old', 'x1', ?, 77, 0)", (oid,)).lastrowid
    team = con.execute("INSERT INTO qr_sessions (title, pin_hash, org_id, crew_event_id, created_at, started_at, lease_until) VALUES ('Team', 'x2', ?, 77, 0, ?, ?)",
                       (oid, t, t + 600)).lastrowid
    assert c.post(f"/api/screens/{old}/start", headers=tma(9)).status_code == 409
    login(c, 2, "bob")
    r = c.post("/api/checkin", headers=tma(2), json={"p": _signed(cfg, team, t // checkin.SLOT)})
    assert r.status_code == 409 and con.execute("SELECT COUNT(*) FROM qr_marks WHERE session_id = ?", (team,)).fetchone()[0] == 0
    assert _me(c, 9)["checkin"]["session"] != team                       # the capsule never points at one
    listed = {r["session"] for r in c.get("/api/screens", headers=tma(9)).json()}
    assert old not in listed and team not in listed                      # nor the organizer's list, open as they are
    con.execute("UPDATE qr_sessions SET ended_at = ? WHERE id = ?", (t, team))
    assert team not in {r["session"] for r in c.get("/api/screens", headers=tma(9)).json()}  # ... or ended a moment ago
    row = con.execute("SELECT * FROM qr_sessions WHERE id = ?", (team,)).fetchone()
    assert checkin._state(con, cfg.token_key, row)["param"] is None      # and no code that can't be scanned
    for gone in ("/api/events/77/screen", "/api/events/77/crew-screen", "/api/events/77/door-team"):
        assert c.post(gone, headers=tma(9), json={}).status_code in (404, 405)
    assert c.put("/api/events/77/audience", headers=tma(9), json={"audience": "team"}).status_code in (404, 405)
    con.close()
