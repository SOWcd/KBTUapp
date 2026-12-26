"""A club's members, split from teams: one person's role and departments, probation, and removing or banning them
(a Head asks, a Vice+ removes at once)."""
from __future__ import annotations

import json

from .core import ApiError, LEVEL_RIGHTS, RANK, Viewer, _rights_from, can, log_action, one, role_in, rows
from ..db import tx
from .teams import _below, _has, _manage, _ordered, _remove, depts_of, set_dept, team, team_setup
from . import teams


UNDO_WAIT = 10 * 60  # a mistaken role change: only its author may restore the exact previous role


def _set_role(con, v: Viewer, oid: int, uid: int, rid: object, level: object) -> None:
    """One person's role (update_member's rule): `rid` one of the club's roles, or None and `level` a level."""
    mine = role_in(con, v, oid) if uid == v.id and rid is not None else _manage(con, v, oid, uid)
    if not mine or uid == v.id and mine == "head" and can(con, v, oid, "team"):
        raise ApiError("forbidden")
    if rid is not None:
        r = one(con, "SELECT * FROM org_roles WHERE id = ? AND org_id = ?", rid, oid) if isinstance(rid, int) and not isinstance(rid, bool) else None
        if not r:
            raise ApiError("bad_input")
        from . import chess_tournament
        if mine != "president" and chess_tournament.privileged_role(con, oid, r):
            current = one(con, "SELECT role_id FROM org_members WHERE org_id = ? AND user_id = ?", oid, uid)
            if current and current["role_id"] != rid:
                raise ApiError("forbidden")
        role, given = r["level"], _rights_from(r["level"], r["rights"])
    else:
        role = str(level or "")
        if role not in RANK:
            raise ApiError("bad_input")
        given = LEVEL_RIGHTS[role]
        rid = _official(con, oid, role)  # a Vice or Head level is its official role
        if rid:
            given = _rights_from(role, one(con, "SELECT rights FROM org_roles WHERE id = ?", rid)[0])
    if (RANK[role] != RANK[mine] if uid == v.id else RANK[role] >= RANK[mine]) or not _has(con, v, oid, given):  # only rights I have myself (as in Telegram)
        raise ApiError("forbidden")
    was = one(con, """SELECT m.role, m.role_id, r.rights FROM org_members m LEFT JOIN org_roles r ON r.id = m.role_id
        WHERE m.org_id = ? AND m.user_id = ?""", oid, uid)
    if not was or (was["role"], was["role_id"]) == (role, rid):
        return  # a repeated save must not replace the change's Undo or extend its window
    previous = {"role": was["role"], "roleId": was["role_id"], "rights": _ordered(_rights_from(was["role"], was["rights"]))}
    teams.hold_rights(con, uid, oid, role)
    con.execute("UPDATE org_members SET role = ?, role_id = ? WHERE org_id = ? AND user_id = ?", (role, rid, oid, uid))
    log_action(con, v.id, "role_change", f"user:{uid}", json.dumps({"org": oid, "role": role, "roleId": rid, "by": "team", "previous": previous}))


def _undo_role(con, v: Viewer, oid: int, uid: int, body: dict) -> None:
    """Inside update_member's transaction: only the latest change, once, with no new rights or role picked by the caller."""
    if set(body) not in ({"undo"}, {"undo", "role", "roleId"}) or body["undo"] is not True:
        raise ApiError("bad_input")
    if "role" in body and (not isinstance(body["role"], str) or body["roleId"] is not None and type(body["roleId"]) is not int):
        raise ApiError("bad_input")
    last = one(con, """SELECT * FROM audit_log WHERE action = 'role_change' AND target = ?
        AND json_extract(data, '$.org') = ? ORDER BY id DESC LIMIT 1""", f"user:{uid}", oid)
    if not last or last["actor_id"] != v.id or not 0 <= core.now() - last["at"] < UNDO_WAIT:
        raise ApiError("forbidden")
    change = json.loads(last["data"])
    previous = change.get("previous")
    if change.get("undo") or change.get("by") != "team" or not previous \
            or "role" in body and (body["role"], body["roleId"]) != (previous["role"], previous["roleId"]):
        raise ApiError("forbidden")
    current = one(con, "SELECT role, role_id FROM org_members WHERE org_id = ? AND user_id = ?", oid, uid)
    if not current or (current["role"], current["role_id"]) != (change["role"], change["roleId"]):
        raise ApiError("forbidden")
    mine = role_in(con, v, oid) if uid == v.id else _manage(con, v, oid, uid)
    role, rid = previous["role"], previous["roleId"]
    if not mine or (RANK[role] != RANK[mine] if uid == v.id else RANK[role] >= RANK[mine]):
        raise ApiError("forbidden")
    if uid == v.id and mine == "head" and ("team" in previous["rights"] or can(con, v, oid, "team")):
        raise ApiError("forbidden")
    if rid is not None:
        r = one(con, "SELECT * FROM org_roles WHERE id = ? AND org_id = ?", rid, oid)
        if not r or r["level"] != role or not _rights_from(role, r["rights"]) <= set(previous["rights"]):
            raise ApiError("forbidden")  # the old role must not have gained rights meanwhile
        from . import chess_tournament
        if mine != "president" and chess_tournament.privileged_role(con, oid, r):
            raise ApiError("forbidden")
    teams.hold_rights(con, uid, oid, role)
    con.execute("UPDATE org_members SET role = ?, role_id = ? WHERE org_id = ? AND user_id = ?", (role, rid, oid, uid))
    log_action(con, v.id, "role_change", f"user:{uid}", json.dumps({"org": oid, "role": role, "roleId": rid, "by": "team", "undo": True}))


def assign_role(con, v: Viewer, oid: int, rid: int, body: dict) -> dict:
    """One of the club's own roles to many at once: `users` get it, its holders left out lose it
    (they keep the level, as roleId null does). The same rule per person as update_member; whoever I may not change is
    skipped and counted. The official ranks are not handed out this way. One transaction."""
    users = body.get("users")
    if not isinstance(users, list) or len(users) > 1000 or any(not isinstance(x, int) or isinstance(x, bool) for x in users):
        raise ApiError("bad_input")
    r = one(con, "SELECT * FROM org_roles WHERE id = ? AND org_id = ?", rid, oid)
    if not r:
        raise ApiError("not_found")
    mine = role_in(con, v, oid)
    if r["fixed"] or not can(con, v, oid, "team") or not mine or RANK[r["level"]] >= RANK[mine] \
            or not _has(con, v, oid, _rights_from(r["level"], r["rights"])):  # only a role with rights I have
        raise ApiError("forbidden")
    want, skipped = set(users), 0
    with tx(con):
        # never myself: a role below me would lower me, and nobody raises their own rights
        for m in rows(con, "SELECT user_id, role, role_id FROM org_members WHERE org_id = ? AND user_id != ?", oid, v.id):
            on = m["user_id"] in want
            if on == (m["role_id"] == rid):
                continue
            try:
                _set_role(con, v, oid, m["user_id"], rid if on else None, m["role"])
            except ApiError as e:
                if e.code != "forbidden" and e.message != "just_moved":
                    raise
                skipped += 1
    return {"team": team(con, v, oid), "setup": team_setup(con, v, oid), "skipped": skipped}


def update_member(con, v: Viewer, oid: int, uid: int, body: dict) -> list[dict]:
    """One person in Team, only what is sent: `role` (a level) or `roleId` (one of the club's roles; null: just the
    level) — Roster by the rank rule; the self-service choice at the same level grants no additional rights and
    is unavailable to Heads with Roster;
    `tags` — Head+ on themselves or anyone below them, Vice+ on anyone (labels, no power, the
    President and the Vice tag each other; departments in it are left as they are); `addDept` / `dropDept` — one
    department (a tag marked so; a person may be in several) given or taken, the others stay: Vice+ on anyone; a Head
    on those below them, only the departments the Head was given by hand, never their own; `probation` — Head+ put someone
    below them on it, Roster holders take it off below them (passed: the bot congratulates).
    `undo` restores the caller's last role change within ten minutes; if supplied, role and roleId must match it exactly."""
    if not body or not set(body) <= {"role", "roleId", "tags", "addDept", "dropDept", "probation", "undo"}:
        raise ApiError("bad_input")
    with tx(con):
        if "undo" in body:
            _undo_role(con, v, oid, uid, body)
        elif "role" in body or "roleId" in body:
            _set_role(con, v, oid, uid, body.get("roleId"), body.get("role"))
        if "tags" in body:
            tags = body["tags"]
            if uid != v.id and RANK[role_in(con, v, oid) or "member"] < RANK["vice"]:
                _below(con, v, oid, uid, "people")
            elif not can(con, v, oid, "people") or not one(con, "SELECT 1 FROM org_members WHERE org_id = ? AND user_id = ?", oid, uid):
                raise ApiError("forbidden")
            if not isinstance(tags, list) or len(tags) > 10 or any(not isinstance(x, int) or isinstance(x, bool) for x in tags):
                raise ApiError("bad_input")
            if len(set(tags)) != one(con, f"SELECT COUNT(*) FROM org_tags WHERE org_id = ? AND id IN ({','.join('?' * len(set(tags))) or 'NULL'})", oid, *set(tags))[0]:
                raise ApiError("bad_input")
            depts = {r[0] for r in rows(con, "SELECT id FROM org_tags WHERE org_id = ? AND department = 1", oid)}
            con.execute("DELETE FROM member_tags WHERE user_id = ? AND tag_id IN (SELECT id FROM org_tags WHERE org_id = ? AND department = 0)", (uid, oid))
            con.executemany("INSERT INTO member_tags (tag_id, user_id) VALUES (?, ?)", [(t, uid) for t in set(tags) - depts])
        for key in ("addDept", "dropDept"):
            if key not in body:
                continue
            d = body[key]
            if not isinstance(d, int) or isinstance(d, bool) or not one(con, "SELECT 1 FROM org_tags WHERE id = ? AND org_id = ? AND department = 1", d, oid):
                raise ApiError("bad_input")
            if not may_dept(con, v, oid, uid, d):
                raise ApiError("forbidden")
            set_dept(con, v.id, oid, uid, d, key == "addDept")
        if "probation" in body:
            on = body["probation"]
            if not isinstance(on, bool):
                raise ApiError("bad_input")
            _below(con, v, oid, uid, "people" if on else "team")
            was = one(con, "SELECT probation FROM org_members WHERE org_id = ? AND user_id = ?", oid, uid)["probation"]
            con.execute("UPDATE org_members SET probation = ? WHERE org_id = ? AND user_id = ?", (int(on), oid, uid))
            if was and not on:
                notify(con, uid, "probation_passed", f"pp:{oid}:{core.now() // 86400}")
    return team(con, v, oid)


def may_dept(con, v: Viewer, oid: int, uid: int, d: int) -> bool:
    """May I give or take department d on this member (update_member's rule; a casting's results too): a Vice+ with
    "people" on anyone; a Head on those strictly below them, never themselves, only a department given them by hand."""
    if not one(con, "SELECT 1 FROM org_members WHERE org_id = ? AND user_id = ?", oid, uid):
        return False
    if RANK[role_in(con, v, oid) or "member"] >= RANK["vice"]:
        return can(con, v, oid, "people")
    try:
        _below(con, v, oid, uid, "people")
    except ApiError:
        return False
    return uid != v.id and d in depts_of(con, oid, v.id, own=True)


def removal_leaders(con, oid: int, uid: int, by: int | None) -> list[int]:
    """Current leaders entitled to hear the request and decide it."""
    members = rows(con, """SELECT m.user_id, m.role, r.rights, target.role AS target_role FROM org_members m
        JOIN students s ON s.user_id = m.user_id AND s.manual = 0
        JOIN users u ON u.id = m.user_id AND u.banned_at IS NULL
        LEFT JOIN org_roles r ON r.id = m.role_id
        JOIN org_members target ON target.org_id = m.org_id AND target.user_id = ?
        WHERE m.org_id = ? AND m.role != 'member' AND m.user_id IS NOT ?""", uid, oid, by)
    return [m["user_id"] for m in members if RANK[m["role"]] > RANK[m["target_role"]] and "team" in _rights_from(m["role"], m["rights"])]


def _ask_removal(con, oid: int, uid: int, by: int | None, ban: bool, note: str) -> None:
    """A removal request (one open per person; a second ask joins it, a ban asked for sticks), and a bot message to
    each Roster holder who outranks the person."""
    con.execute("""INSERT INTO removal_requests (org_id, user_id, by_id, ban, note, created_at) VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT (org_id, user_id) WHERE status = 'pending' DO UPDATE SET ban = max(ban, excluded.ban)""", (oid, uid, by, int(ban), note, core.now()))
    rid = one(con, "SELECT id FROM removal_requests WHERE org_id = ? AND user_id = ? AND status = 'pending'", oid, uid)["id"]
    for leader in removal_leaders(con, oid, uid, by):
        notify(con, leader, "removal_ask", f"rm:{rid}")


def remove(con, v: Viewer, oid: int, uid: int, body: dict) -> dict:
    """Roster holders remove someone below them at once, with a ban if asked. With People alone, ask a
    Roster holder to decide. {done}: whether they are out already."""
    ban, note = body.get("ban", False), " ".join(str(body.get("note") or "").split())
    if not isinstance(ban, bool) or len(note) > 140:
        raise ApiError("bad_input")
    with tx(con):
        if can(con, v, oid, "team"):
            _manage(con, v, oid, uid)
            _remove(con, v.id, oid, uid, ban, "team")
            return {"done": True}
        _below(con, v, oid, uid, "people")
        _ask_removal(con, oid, uid, v.id, ban, note)
    return {"done": False}


def decide_removal(con, v: Viewer, rid: int, approve: object) -> None:
    """A Roster holder who outranks the person answers a removal request."""
    if not isinstance(approve, bool):
        raise ApiError("bad_input")
    q = one(con, "SELECT * FROM removal_requests WHERE id = ?", rid)
    if not q:
        raise ApiError("not_found")
    with tx(con):
        if one(con, "SELECT status FROM removal_requests WHERE id = ?", rid)["status"] != "pending":
            raise ApiError("conflict")  # someone answered first
        _below(con, v, q["org_id"], q["user_id"], "team")
        if approve:
            _remove(con, v.id, q["org_id"], q["user_id"], bool(q["ban"]), "request")
        else:
            con.execute("UPDATE removal_requests SET status = 'declined', decided_by = ?, decided_at = ? WHERE id = ?", (v.id, core.now(), rid))


def unban(con, v: Viewer, oid: int, uid: int) -> None:
    with tx(con):
        if not core.can_vice_team(con, v, oid):
            raise ApiError("forbidden")
        if not con.execute("DELETE FROM org_bans WHERE org_id = ? AND user_id = ?", (oid, uid)).rowcount:
            raise ApiError("not_found")


# the other domains', imported last (as in teams): they import this package too
from .clubs import _official  # noqa: E402
from . import core  # noqa: E402
from .seats import notify  # noqa: E402
