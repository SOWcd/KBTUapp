"""A mistaken role change: its author can restore exactly the previous role for ten minutes."""
from __future__ import annotations

import json

import pytest

from kbtu import logic
from helpers import env, it_club, login, set_clock, tma  # noqa: F401


@pytest.fixture
def club(env, con):
    c, _ = env
    ids = {name: login(c, tg, name)["id"] for tg, name in ((20, "pres"), (21, "hr"), (22, "smm"), (23, "other"))}
    it_club(con, ids["pres"], (ids["hr"], "vice"), (ids["smm"], "head"), (ids["other"], "vice"))
    roles = {}
    for name, rights in (("HR", ["team", "people", "profile"]), ("SMM", ["posts"]), ("Editor", ["posts"]), ("Helper", [])):
        r = c.post("/api/orgs/1/roles", headers=tma(20), json={"name": name, "color": "#112233", "rights": rights})
        assert r.status_code == 200
        roles[name] = next(x["id"] for x in r.json()["roles"] if x["name"] == name)
    for name, role in (("hr", "HR"), ("smm", "SMM"), ("other", "HR")):
        assert patch(c, ids[name], {"roleId": roles[role]}, by=20).status_code == 200
    return c, con, ids, roles


def patch(c, uid, body, by=21, org=1):
    return c.patch(f"/api/orgs/{org}/members/{uid}", headers=tma(by), json=body)


def undo(c, uid, rid, by=21):
    return patch(c, uid, {"undo": True, "role": "head", "roleId": rid}, by)


def role_of(con, uid):
    return tuple(con.execute("SELECT role, role_id FROM org_members WHERE org_id = 1 AND user_id = ?", (uid,)).fetchone())


def last_change(con, uid):
    return con.execute("SELECT * FROM audit_log WHERE action = 'role_change' AND target = ? ORDER BY id DESC LIMIT 1", (f"user:{uid}",)).fetchone()


def test_role_undo_within_window_restores_role_id(club, monkeypatch):
    c, con, ids, roles = club
    uid, rid, start = ids["smm"], roles["SMM"], logic.now()
    set_clock(monkeypatch, lambda: start)
    assert patch(c, uid, {"role": "member", "roleId": None}).status_code == 200
    assert role_of(con, uid) == ("member", None)
    previous = json.loads(last_change(con, uid)["data"])["previous"]
    assert (previous["role"], previous["roleId"]) == ("head", rid)
    # HR has team/people, but not posts: an ordinary assignment must still fail.
    assert patch(c, uid, {"roleId": rid}).status_code == 403
    set_clock(monkeypatch, lambda: start + 599)
    r = undo(c, uid, rid)
    assert r.status_code == 200
    assert role_of(con, uid) == ("head", rid)
    assert next(m for m in r.json() if m["person"]["id"] == uid)["roleId"] == rid
    log = last_change(con, uid)
    assert log["actor_id"] == ids["hr"]
    assert json.loads(log["data"]) == {"org": 1, "role": "head", "roleId": rid, "by": "team", "undo": True}
    assert undo(c, uid, rid).status_code == 403  # consumed, including concurrent/repeated taps


@pytest.mark.parametrize("elapsed", [600, 601])
def test_role_undo_after_window_forbidden(club, monkeypatch, elapsed):
    c, con, ids, roles = club
    start = logic.now()
    set_clock(monkeypatch, lambda: start)
    assert patch(c, ids["smm"], {"role": "member"}).status_code == 200
    set_clock(monkeypatch, lambda: start + elapsed)
    assert undo(c, ids["smm"], roles["SMM"]).status_code == 403
    assert role_of(con, ids["smm"]) == ("member", None)


@pytest.mark.parametrize("other", [20, 22, 23])
def test_role_undo_only_original_actor(club, other):
    c, con, ids, roles = club
    assert patch(c, ids["smm"], {"role": "member"}).status_code == 200
    assert undo(c, ids["smm"], roles["SMM"], by=other).status_code == 403
    assert role_of(con, ids["smm"]) == ("member", None)
    assert undo(c, ids["smm"], roles["SMM"]).status_code == 200


def test_role_undo_only_exact_previous_role(club):
    c, con, ids, roles = club
    uid, rid = ids["smm"], roles["SMM"]
    assert patch(c, uid, {"role": "member"}).status_code == 200
    for role, role_id in (("head", roles["Editor"]), ("head", None), ("vice", rid), ("president", None), ("member", None)):
        assert patch(c, uid, {"undo": True, "role": role, "roleId": role_id}).status_code == 403
        assert role_of(con, uid) == ("member", None)
    assert undo(c, uid, rid).status_code == 200


def test_role_undo_strict_payload(club):
    c, con, ids, roles = club
    uid, rid = ids["smm"], roles["SMM"]
    assert patch(c, uid, {"role": "member"}).status_code == 200
    body = {"undo": True, "role": "head", "roleId": rid}
    for invalid in ({"undo": True, "role": "head"}, {**body, "tags": []}, {**body, "undo": 1}, {**body, "undo": False},
                    {**body, "roleId": True}, {**body, "roleId": str(rid)}, {**body, "role": []}):
        assert patch(c, uid, invalid).status_code == 400
    assert role_of(con, uid) == ("member", None)
    assert undo(c, uid, rid).status_code == 200


def test_role_undo_uses_recorded_role_when_roster_was_stale(club):
    c, con, ids, roles = club
    uid = ids["smm"]
    # The client still shows SMM; another leader made this person an Editor meanwhile.
    assert patch(c, uid, {"roleId": roles["Editor"]}, by=20).status_code == 200
    assert patch(c, uid, {"roleId": roles["Helper"]}).status_code == 200
    assert patch(c, uid, {"undo": True}).status_code == 200
    assert role_of(con, uid) == ("head", roles["Editor"])
    assert patch(c, uid, {"undo": True}).status_code == 403


def test_role_undo_later_change_and_other_club_forbidden(club):
    c, con, ids, roles = club
    uid, rid = ids["smm"], roles["SMM"]
    assert patch(c, uid, {"role": "member"}).status_code == 200
    assert patch(c, uid, {"undo": True, "role": "head", "roleId": rid}, org=2).status_code == 403
    assert patch(c, uid, {"roleId": roles["Helper"]}, by=23).status_code == 200
    assert patch(c, uid, {"role": "member"}, by=23).status_code == 200
    # Even the same resulting state cannot revive the older author's Undo.
    assert undo(c, uid, rid).status_code == 403
    assert role_of(con, uid) == ("member", None)


@pytest.mark.parametrize("change", ["delete", "rights", "level"])
def test_role_undo_changed_role_forbidden(club, change):
    c, con, ids, roles = club
    uid, rid = ids["smm"], roles["SMM"]
    assert patch(c, uid, {"role": "member"}).status_code == 200
    if change == "delete":
        assert c.delete(f"/api/orgs/1/roles/{rid}", headers=tma(20)).status_code == 200
    else:
        rights = ["posts", "events"] if change == "rights" else ["posts", "profile"]
        assert c.patch(f"/api/orgs/1/roles/{rid}", headers=tma(20), json={"name": "SMM", "color": "#112233", "rights": rights}).status_code == 200
    assert undo(c, uid, rid).status_code == 403
    assert role_of(con, uid) == ("member", None)


def test_role_undo_preserves_legacy_null_role_id(club):
    c, con, ids, roles = club
    uid = ids["smm"]
    con.execute("UPDATE org_members SET role_id = NULL WHERE org_id = 1 AND user_id = ?", (uid,))
    # An official Head role exists, but this member's old NULL must not turn into it.
    con.execute("INSERT INTO org_roles (org_id, name, color, level, rights, fixed, created_at) VALUES (1, 'Head', '#112233', 'head', '', 1, 0)")
    assert patch(c, uid, {"role": "member"}).status_code == 200
    assert undo(c, uid, None).status_code == 200
    assert role_of(con, uid) == ("head", None)


def test_role_undo_noop_does_not_refresh_window(club, monkeypatch):
    c, con, ids, roles = club
    uid, start = ids["smm"], logic.now()
    set_clock(monkeypatch, lambda: start)
    assert patch(c, uid, {"role": "member"}).status_code == 200
    log_id = last_change(con, uid)["id"]
    set_clock(monkeypatch, lambda: start + 590)
    assert patch(c, uid, {"role": "member"}).status_code == 200
    assert last_change(con, uid)["id"] == log_id
    set_clock(monkeypatch, lambda: start + 600)
    assert undo(c, uid, roles["SMM"]).status_code == 403


def test_role_undo_self_restores_lost_rights(club):
    c, con, ids, roles = club
    uid, rid = ids["smm"], roles["SMM"]
    # At my own level I may pick a role with fewer rights, then undo that choice.
    limited = con.execute("INSERT INTO org_roles (org_id, name, color, level, rights, created_at) VALUES (1, 'Limited', '#112233', 'head', '', 0)").lastrowid
    assert patch(c, uid, {"roleId": limited}, by=22).status_code == 200
    assert patch(c, uid, {"roleId": rid}, by=22).status_code == 403
    assert undo(c, uid, rid, by=22).status_code == 200
    assert role_of(con, uid) == ("head", rid)
