"""A team-only event opened by its link by someone outside the club (seats._event): whose it is, so they can join, and
nothing of the event; its members see it; a cancelled or deleted one is gone for the outsider."""
from __future__ import annotations

import time

from kbtu import db
from helpers import env, login, tma, uid_of  # noqa: F401  (env is a fixture)

START = int(time.time()) + 5 * 3600


def _setup(c, cfg):
    """Club 2 (tg 15 its President, tg 16 a member); tg 10 a student outside it. One published members-only event."""
    for tg in (10, 15, 16):
        login(c, tg, f"p{tg}")
    con = db.connect(cfg.db_path)
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, official, created_at) VALUES (2, 'sinc', 'club', 'Startup Inc', 'SI', 'rocket_3d', 1, 0)")
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (2, ?, 'president', 0)", (uid_of(con, 15),))
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (2, ?, 'member', 0)", (uid_of(con, 16),))
    r = c.post("/api/orgs/2/events", headers=tma(15), json={"seats": None, "title": "Zxq Santa", "place": "Hall", "startsAt": START,
                                                           "endsAt": START + 7200, "emoji": "rocket_3d", "color": "#3B6BFF"})
    assert r.status_code == 200, r.text
    eid = r.json()["id"]
    assert c.post(f"/api/events/{eid}/publish", headers=tma(15)).status_code == 200
    con.execute("UPDATE events SET visibility = 'members' WHERE id = ?", (eid,))
    return con, eid


def test_outsider_gets_the_club_not_the_event(env):
    c, cfg = env
    con, eid = _setup(c, cfg)
    r = c.get(f"/api/events/{eid}", headers=tma(10))
    assert r.status_code == 403, r.text
    assert r.json() == {"error": "forbidden", "message": "members_only", "club": {"id": 2, "name": "Startup Inc", "logo": None}}
    assert "Zxq" not in r.text
    assert c.get(f"/api/events/{eid}", headers=tma(16)).json()["title"] == "Zxq Santa"  # a member sees it
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (2, ?, 'member', 0)", (uid_of(con, 10),))
    assert c.get(f"/api/events/{eid}", headers=tma(10)).json()["title"] == "Zxq Santa"  # joined: it opens


def test_leaders_only_too(env):
    c, cfg = env
    con, eid = _setup(c, cfg)
    con.execute("UPDATE events SET visibility = 'leaders' WHERE id = ?", (eid,))
    assert c.get(f"/api/events/{eid}", headers=tma(10)).json()["message"] == "members_only"


def test_cancelled_deleted_or_hidden_club_is_gone(env):
    c, cfg = env
    con, eid = _setup(c, cfg)
    con.execute("UPDATE events SET status = 'cancelled', cancelled_at = ? WHERE id = ?", (int(time.time()), eid))
    assert c.get(f"/api/events/{eid}", headers=tma(10)).json()["error"] == "not_found"
    con.execute("UPDATE events SET status = 'published', cancelled_at = NULL, hidden_at = ? WHERE id = ?", (int(time.time()), eid))
    assert c.get(f"/api/events/{eid}", headers=tma(10)).json()["error"] == "not_found"
    con.execute("UPDATE events SET hidden_at = NULL WHERE id = ?", (eid,))
    con.execute("UPDATE orgs SET status = 'archived' WHERE id = 2")
    assert c.get(f"/api/events/{eid}", headers=tma(10)).json()["error"] == "not_found"
    assert c.get("/api/events/999999", headers=tma(10)).json()["error"] == "not_found"
