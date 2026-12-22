"""Access audit (Dec 22): a Vice whose role lost "events" no longer runs the door crew or the club's guest asks; a door
helper is a Microsoft-confirmed student; a moderator never lets their own held find-people request out."""
from __future__ import annotations

import dataclasses

from fastapi.testclient import TestClient

from kbtu import app as server, db, logic
from helpers import env, login, tma, uid_of  # noqa: F401  (env is a fixture)
from test_team_guests import _club, _event


def _vice_without_events(con, tg):
    """tg a Vice of IT Club whose role is tuned down to the team alone (teams.save_role on the fixed Vice)."""
    uid = uid_of(con, tg)
    logic.set_role(con, None, uid, 1, "vice", "test")
    rid = con.execute("SELECT role_id FROM org_members WHERE org_id = 1 AND user_id = ?", (uid,)).fetchone()[0] \
        or con.execute("INSERT INTO org_roles (org_id, name, color, level, created_at) VALUES (1, 'Deputy', '#000000', 'vice', 0)").lastrowid
    con.execute("UPDATE org_roles SET rights = 'team' WHERE id = ?", (rid,))
    con.execute("UPDATE org_members SET role_id = ? WHERE org_id = 1 AND user_id = ?", (rid, uid))


def test_a_vice_without_events_runs_neither_crew_nor_team_asks(env):
    c, cfg = env
    con = _club(c, cfg)
    _vice_without_events(con, 11)
    logic.set_role(con, None, uid_of(con, 10), 1, "member", "test")
    eid = _event(c)
    assert c.post(f"/api/events/{eid}/team-ask", headers=tma(10)).status_code == 200
    crew = {"userId": uid_of(con, 12), "kind": "scan"}
    assert c.put(f"/api/events/{eid}/crew", headers=tma(11), json=crew).status_code == 403
    assert c.put(f"/api/events/{eid}/team-asks/{uid_of(con, 10)}", headers=tma(11), json={"yes": True}).status_code == 403
    assert c.get(f"/api/events/{eid}/team-asks", headers=tma(11)).status_code == 403
    # the President still does both
    assert c.put(f"/api/events/{eid}/crew", headers=tma(20), json=crew).status_code == 200
    assert c.put(f"/api/events/{eid}/team-asks/{uid_of(con, 10)}", headers=tma(20), json={"yes": True}).status_code in (200, 204)


def test_a_door_helper_is_a_confirmed_student(env):
    c, cfg = env
    con = _club(c, cfg)
    eid = _event(c)
    con.execute("UPDATE students SET manual = 1 WHERE user_id = ?", (uid_of(con, 12),))  # typed in, Microsoft not yet
    r = c.put(f"/api/events/{eid}/crew", headers=tma(20), json={"userId": uid_of(con, 12), "kind": "scan"})
    assert r.status_code == 400 and not con.execute("SELECT 1 FROM event_crew").fetchone()


def test_a_moderator_never_releases_their_own_held_ask(env):
    _, cfg = env
    c = TestClient(server.create(dataclasses.replace(cfg, forum=True)))
    con = db.connect(cfg.db_path)
    mod = logic.Viewer(login(c, 95, "mod")["id"], "moderator", True)
    login(c, 96, "boss")
    con.execute("UPDATE users SET role = 'moderator' WHERE tg_id IN (95, 96)")
    held = logic.create_ask(con, mod, {"kind": "help", "title": "Mine"}, None)
    assert c.post(f"/api/forum/asks/{held['id']}/release", headers=tma(95)).status_code == 403
    assert con.execute("SELECT status FROM asks WHERE id = ?", (held["id"],)).fetchone()[0] == "held"
    assert c.post(f"/api/forum/asks/{held['id']}/release", headers=tma(96)).status_code == 200  # another moderator
