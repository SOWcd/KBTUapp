"""A club's team: ranks, roles, departments, invite links. Roles and tags live in teams_roles.py, one member's role,
departments and removal in teams_people.py; both are re-exported at the end. Names other modules import while the
package loads (SLOT, roles_backfill, _ordered, depts_scope, set_dept, banned) stay here."""
from __future__ import annotations

import json
import secrets
import sqlite3
from functools import cache
from pathlib import Path

from .. import ai
from ..db import tx

from .core import (ApiError, PERSON_COLS, RANK, RIGHTS, Viewer, _admin, _may, _org, can, log_action, need_student,
    one, person_ref, role_in, rows)


# ---------------------------------------------------------------- the club's own team (the rank rule)

def probation_field(v: Viewer, mine: str | None, people: bool, p) -> dict:
    if p["id"] == v.id or people and mine and RANK[mine] > RANK[p["role"]]:
        return {"probation": bool(p["probation"])}
    return {}


def team(con, v: Viewer, oid: int) -> list[dict]:
    """The full roster for the club's own team: full names and @usernames, highest role first, with the club's own
    role name and the tags. Probation: for the club's Head+ and the person. Vice+ also see who
    hasn't been checked in at the club's events for 60 days, to keep the roster real."""
    mine = role_in(con, v, oid)
    if not mine:
        raise ApiError("forbidden")
    roster, people = can(con, v, oid, "team"), can(con, v, oid, "people")
    found = rows(con, f"""SELECT {PERSON_COLS}, u.tg_username, m.role, m.joined_at, m.role_id, m.probation, {core.TITLES}, t.color AS title_color,
        (SELECT MAX(r.checked_in_at) FROM registrations r JOIN events e ON e.id = r.event_id WHERE e.org_id = m.org_id AND r.user_id = u.id) AS seen,
        (SELECT group_concat(g.id) FROM member_tags mt JOIN org_tags g ON g.id = mt.tag_id WHERE g.org_id = m.org_id AND mt.user_id = u.id) AS tags,
        (SELECT group_concat(g.id) FROM member_tags mt JOIN org_tags g ON g.id = mt.tag_id WHERE g.org_id = m.org_id AND mt.user_id = u.id AND g.department) AS depts,
        (SELECT COUNT(*) FROM registrations r JOIN events e ON e.id = r.event_id
            WHERE e.org_id = m.org_id AND r.invited_by = u.id AND r.checked_in_at > ? AND r.checked_in_by IS NOT u.id) AS brought
        FROM org_members m JOIN users u ON u.id = m.user_id JOIN students s ON s.user_id = u.id LEFT JOIN org_roles t ON t.id = m.role_id
        WHERE m.org_id = ?""", core.now() - QUIET_FOR, oid)
    return sorted(({"person": person_ref(p), "fullName": f"{p['last_name']} {p['first_name']}".strip(), "username": p["tg_username"],
                    "role": p["role"], "roleId": p["role_id"], **core.titled(p), "titleColor": p["title_color"],
                    "tags": sorted(int(x) for x in (p["tags"] or "").split(",") if x),
                    "depts": sorted(int(x) for x in (p["depts"] or "").split(",") if x), "joinedAt": p["joined_at"],
                    "quiet": roster and core.at_least(mine, "vice") and (p["seen"] or p["joined_at"]) < core.now() - QUIET_FOR,
                    **({"brought": p["brought"]} if people else {}),  # "people": who came by their link in these 60 days
                    **probation_field(v, mine, people or roster, p)}
                   for p in found), key=lambda m: (-RANK[m["role"]], m["fullName"]))


def members_export(con, v: Viewer, oid: int) -> tuple[sqlite3.Row, list[sqlite3.Row]]:
    """The roster as a file for the club's Vice+: only what the team already sees (policy §4: full
    name, @username, role) plus course and school (every student sees those); no ID, email or phone. Requires Roster. Audited."""
    need_student(v)
    if not core.can_vice_team(con, v, oid):
        raise ApiError("forbidden")
    core.export_attempt(con, v)
    found = rows(con, f"""SELECT s.last_name, s.first_name, s.last_lat, s.first_lat, u.tg_username, s.course, s.school,
            m.role, m.joined_at, {core.TITLES},
            (SELECT group_concat(name, ', ') FROM (SELECT g.name FROM member_tags mt JOIN org_tags g ON g.id = mt.tag_id
                WHERE g.org_id = m.org_id AND mt.user_id = u.id AND g.department ORDER BY g.id)) AS dept
        FROM org_members m JOIN users u ON u.id = m.user_id JOIN students s ON s.user_id = u.id LEFT JOIN org_roles t ON t.id = m.role_id
        WHERE m.org_id = ? ORDER BY s.last_name, s.first_name""", oid)
    found.sort(key=lambda p: -RANK[p["role"]])  # stable: highest role first, by name within
    log_action(con, v.id, "members_export", f"org:{oid}", json.dumps({"rows": len(found)}))
    return _org(con, oid), found


def _below(con, v: Viewer, oid: int, uid: int, right: str) -> str:
    """My role, if I may act on them: the right, and strictly above them by the rank rule."""
    mine = role_in(con, v, oid)
    theirs = one(con, "SELECT role FROM org_members WHERE org_id = ? AND user_id = ?", oid, uid)
    if not theirs:
        raise ApiError("not_found")
    if not can(con, v, oid, right) or RANK[mine] <= RANK[theirs["role"]]:
        raise ApiError("forbidden")
    return mine


def depts_of(con, oid: int, uid: int, own: bool = False) -> list[int]:
    """Their departments in the club (tags marked department; a person may be in several). own: only those given by
    hand, the ones a Head manages; one the chat sync gave (member_tags.sync) never adds to a Head's powers."""
    return [r[0] for r in rows(con, f"""SELECT g.id FROM member_tags mt JOIN org_tags g ON g.id = mt.tag_id
        WHERE g.org_id = ? AND mt.user_id = ? AND g.department = 1 {"AND mt.sync = 0" if own else ""} ORDER BY g.id""", oid, uid)]


def _has(con, v: Viewer, oid: int, rights) -> bool:
    """Every one of these rights is mine here (a role is given and edited only within them, as in Telegram): my own, or
    the ones lent to the creator from Admin, as the role he views the club as. Reports are never lent (core.can), so
    a role that carries them doesn't stop him: handing a role out reads no report."""
    return all(k == "reports" and v.lent_full and oid == v.staff_org or can(con, v, oid, k) for k in rights)


def _manage(con, v: Viewer, oid: int, uid: int) -> str:
    """My role, if I have Roster and am strictly above them."""
    return _below(con, v, oid, uid, "team")


def _remove(con, actor: int | None, oid: int, uid: int, ban: bool, by: str, extra: dict | None = None) -> None:
    """Someone is out of the club: their tags and open removal requests there go too; banned, they can't come
    back by an application or the link until a Vice+ lifts it."""
    viewer = as_viewer(con, uid)
    roles = core._roles(con, viewer)
    after = {org: role for org, role in roles.items() if org != oid}
    for e in rows(con, """SELECT e.* FROM events e JOIN registrations r ON r.event_id = e.id
            WHERE r.user_id = ? AND r.status != 'cancelled' AND e.status = 'published' AND e.visibility != 'public'
            AND NOT EXISTS (SELECT 1 FROM santa_events WHERE event_id = e.id)""", uid):
        if core.end_of(e) > core.now() and _visible(con, viewer, e, roles) and not _visible(con, viewer, e, after):
            raise ApiError("conflict", "paid_audience")  # leave the seat and membership intact until explicitly resolved
    con.execute("DELETE FROM org_members WHERE org_id = ? AND user_id = ?", (oid, uid))
    santa.drop(con, uid, oid)  # out of the club's Secret Santa too: its page no longer opens for them
    con.execute("DELETE FROM ako_reviewers WHERE org_id = ? AND user_id = ?", (oid, uid))  # coming back never reopens applicants' documents
    con.execute("DELETE FROM member_tags WHERE user_id = ? AND tag_id IN (SELECT id FROM org_tags WHERE org_id = ?)", (uid, oid))
    con.execute("UPDATE removal_requests SET status = 'done', decided_by = ?, decided_at = ? WHERE org_id = ? AND user_id = ? AND status = 'pending'",
                (actor, core.now(), oid, uid))
    if ban:
        con.execute("INSERT OR REPLACE INTO org_bans (org_id, user_id, by_id, created_at) VALUES (?, ?, ?, ?)", (oid, uid, actor, core.now()))
        con.execute("UPDATE join_requests SET status = 'rejected', decided_by = ?, decided_at = ? WHERE org_id = ? AND user_id = ? AND status = 'pending'",
                    (actor, core.now(), oid, uid))
    log_action(con, actor, "role_change", f"user:{uid}", json.dumps({"org": oid, "role": "none", "by": by, **({"ban": True} if ban else {}), **(extra or {})}))
    if not extra:
        chatsync.check_later(con, uid)  # still in the club's group: Team says so (chatsync.in_group)


def remove_member(con, v: Viewer, oid: int, uid: int) -> None:
    """Roster holders remove someone below them; the President hands the club over before leaving."""
    with tx(con):
        if uid == v.id:
            r = role_in(con, v, oid)
            if not r:
                raise ApiError("not_found")
            if r == "president":
                raise ApiError("conflict", "president")
        else:
            _manage(con, v, oid, uid)
        _remove(con, v.id, oid, uid, False, "self" if uid == v.id else "team")


def transfer(con, v: Viewer, oid: int, uid: int) -> list[dict]:
    """Only the President hands the club over, to someone already in it; they become Vice."""
    with tx(con):  # checked under the lock: two taps at once, or the new President leaving meanwhile, never make two or none
        if role_in(con, v, oid) != "president":
            raise ApiError("forbidden")
        # to a member who can run it: verified, not banned from the app, not leaving it (else the club is left without a President)
        if uid == v.id or not one(con, """SELECT 1 FROM org_members m JOIN students s ON s.user_id = m.user_id AND s.manual = 0
                JOIN users u ON u.id = m.user_id AND u.banned_at IS NULL AND u.delete_at IS NULL WHERE m.org_id = ? AND m.user_id = ?""", oid, uid):
            raise ApiError("not_found")
        # the club's own role names stay below the President: both start plain
        # one official organization a President: here alone; the admin's own ways (a link, an approval) stay free
        if one(con, """SELECT 1 FROM orgs a JOIN org_members m ON m.user_id = ? AND m.role = 'president' JOIN orgs b ON b.id = m.org_id
                WHERE a.id = ? AND a.official = 1 AND b.official = 1 AND b.status = 'active' AND b.id != a.id""", uid, oid):
            raise ApiError("conflict", "president_elsewhere")
        hold_rights(con, uid, oid, "president")
        con.execute("UPDATE org_members SET role = 'vice', role_id = ? WHERE org_id = ? AND user_id = ?", (_official(con, oid, "vice"), oid, v.id))
        if con.execute("UPDATE org_members SET role = 'president', role_id = NULL, probation = 0 WHERE org_id = ? AND user_id = ?", (oid, uid)).rowcount != 1:
            raise ApiError("not_found")  # rolls the step down back: the club is never left without its President
        log_action(con, v.id, "presidency_transfer", f"org:{oid}", json.dumps({"to": uid}))
    return team(con, v, oid)


SLOT = {"ru": "name", "kk": "name_kk", "en": "name_en"}  # where each language's title lives; `name` is also the fallback


def role_tr(r) -> tuple[str, set[str]]:
    """A role's typed language and the languages a person corrected by hand. A row from before (src NULL): its name's
    language, and the Kazakh and English it has were typed by hand."""
    if r["src"]:
        return r["src"], set(filter(None, r["hand"].split(",")))
    src = ai.lang_of(r["name"])
    if src != "ru" and r[SLOT[src]] not in (None, "", r["name"]):  # that slot holds another title: the name stays the Russian one
        src = "ru"
    return src, {k for k in ("kk", "en") if k != src and r[SLOT[k]]}


def normalize_role(con, r) -> None:
    """A role from before into the typed-once shape (src, hand); what it lacks waits for the AI (queues.ai_next)."""
    src, hand = role_tr(r)
    need = [k for k in SLOT if k != src and k not in hand]  # ru, when typed in another language, holds that text till then
    con.execute(f"UPDATE org_roles SET src = ?, hand = ?, ai_wait = ?, {SLOT[src]} = ? WHERE id = ? AND src IS NULL",
                (src, ",".join(sorted(hand)), int(bool(need)), r[SLOT[src]] or r["name"], r["id"]))


def roles_backfill(con, n: int = 50) -> None:
    """Nightly (stats_day): a batch of roles from before gets normalized, so the translator fills their titles."""
    with tx(con):  # read and written under the write lock: a manager's save meanwhile waits, never lost
        for r in rows(con, "SELECT * FROM org_roles WHERE src IS NULL AND fixed = 0 ORDER BY id LIMIT ?", n):
            normalize_role(con, r)


def _ordered(rights) -> list[str]:
    return [r for r in RIGHTS if r in rights]


def depts_scope(con, oid: int, uid: int) -> list[int] | None:
    """A Head's meeting scope: the departments given them by hand, maybe none, while they are in any department
    or the chat sync took their last one (losing it never widens the scope). None, the whole club: in no department and
    never taken out of one by the sync (none ever, or a Vice+ took the last one by hand)."""
    if depts_of(con, oid, uid):
        return depts_of(con, oid, uid, own=True)
    last = one(con, """SELECT json_extract(data, '$.sync') AS s FROM audit_log WHERE target = ? AND action = 'member_dept'
        AND json_extract(data, '$.org') = ? ORDER BY id DESC LIMIT 1""", f"user:{uid}", oid)
    return [] if last and last["s"] is not None else None


def set_dept(con, actor: int | None, oid: int, uid: int, tag: int, on: bool, sync: int | None = None) -> bool:
    """One department given or taken, audited (the chat sync reads a hand-made "off" as: don't add them back until they
    rejoin the chat). By hand a given department counts as the club's own (sync = 0) even if the sync gave it first.
    sync: the chat that did it. True: something changed."""
    if on:
        n = con.execute("""INSERT INTO member_tags (tag_id, user_id, sync) VALUES (?, ?, ?)
            ON CONFLICT (tag_id, user_id) DO UPDATE SET sync = 0 WHERE excluded.sync = 0 AND sync = 1""", (tag, uid, int(sync is not None))).rowcount
    else:
        n = con.execute("DELETE FROM member_tags WHERE tag_id = ? AND user_id = ?", (tag, uid)).rowcount
    if n:
        log_action(con, actor, "member_dept", f"user:{uid}", json.dumps({"org": oid, "tag": tag, "on": on, **({"sync": sync} if sync is not None else {})}))
    return bool(n)


def banned(con, oid: int, uid: int) -> bool:
    return one(con, "SELECT 1 FROM org_bans WHERE org_id = ? AND user_id = ?", oid, uid) is not None


# ---------------------------------------------------------------- member invite links (Roster)

INVITE_TTL = 2 * 86400


def _can_invite_to(con, v: Viewer, oid: int, dept: int) -> bool:
    return RANK[role_in(con, v, oid) or "member"] >= RANK["vice"] or dept in depts_of(con, oid, v.id, own=True)


def _invite_issuer(con, uid: int | None):
    return one(con, """SELECT u.role, u.is_founder, s.manual FROM users u LEFT JOIN students s ON s.user_id = u.id
        WHERE u.id = ? AND u.banned_at IS NULL AND u.delete_at IS NULL""", uid)


def member_invite_issuer(con, oid: int, uid: int | None, dept: int | None = None) -> bool:
    """A member link works while its issuer can still invite to the club and any department on the link."""
    issuer = _invite_issuer(con, uid)
    if uid is None or not issuer:
        return False
    if issuer["role"] == "admin" and issuer["is_founder"]:
        return True
    maker = Viewer(uid, issuer["role"], issuer["manual"] == 0)
    return can(con, maker, oid, "team") and (dept is None or _can_invite_to(con, maker, oid, dept))


def invite(con, v: Viewer, oid: int, dept: object = None) -> dict:
    """A fresh member link for one person (sent in a DM, so it needn't live long; one that went
    somewhere it shouldn't lets in one person at most). 96 random bits. `dept`: the department the newcomer lands in;
    below Vice, only one's own."""
    with tx(con):
        _may(con, v, oid, "team")
        if dept is not None:
            if not isinstance(dept, int) or isinstance(dept, bool) or not one(con, "SELECT 1 FROM org_tags WHERE id = ? AND org_id = ? AND department = 1", dept, oid):
                raise ApiError("bad_input")
            if not _can_invite_to(con, v, oid, dept):
                raise ApiError("forbidden", "dept")
        core.rate_attempt(con, v.id, "club_invite", 60)
        token = secrets.token_hex(12)
        con.execute("INSERT INTO org_invites (token, org_id, role, created_by, created_at, expires_at, dept_id) VALUES (?, ?, 'member', ?, ?, ?, ?)",
                    (token, oid, v.id, core.now(), core.now() + INVITE_TTL, dept))
    return {"token": token}


TEAM_LINK_TTL = 7 * 86400


def _team_link(con, oid: int):
    r = one(con, "SELECT token, expires_at, created_by FROM org_invites WHERE org_id = ? AND multi = 1 AND revoked_at IS NULL AND expires_at > ?", oid, core.now())
    return r if r and member_invite_issuer(con, oid, r["created_by"]) else None


def team_link(con, v: Viewer, oid: int) -> dict:
    """The club's member link for the whole team (a president forwards one card to the senate chat; a one-time link lets
    the first in only): many join by it as plain Members, never a role with rights, for 7 days. One per club: the live one
    is shared again (so it can go to several chats); ended early with team_link_off, the next one is new. The same people
    as the one-time link make it; it lands nobody in a department."""
    with tx(con):
        _may(con, v, oid, "team")
        r = _team_link(con, oid)
        if r:
            return {"token": r["token"], "expiresAt": r["expires_at"]}
        core.rate_attempt(con, v.id, "club_invite", 60)
        token, until = secrets.token_hex(12), core.now() + TEAM_LINK_TTL
        con.execute("UPDATE org_invites SET revoked_at = ? WHERE org_id = ? AND multi = 1 AND revoked_at IS NULL", (core.now(), oid))
        con.execute("INSERT INTO org_invites (token, org_id, role, created_by, created_at, expires_at, multi) VALUES (?, ?, 'member', ?, ?, ?, 1)",
                    (token, oid, v.id, core.now(), until))
        log_action(con, v.id, "team_link", f"org:{oid}", json.dumps({"link": token[:8]}))  # each join by it: "team_link_join"
    return {"token": token, "expiresAt": until}


def team_link_off(con, v: Viewer, oid: int) -> None:
    """Ends the club's link for the whole team now (those in by it stay; a new one is one tap away)."""
    with tx(con):
        _may(con, v, oid, "team")
        if con.execute("UPDATE org_invites SET revoked_at = ? WHERE org_id = ? AND multi = 1 AND revoked_at IS NULL", (core.now(), oid)).rowcount:
            log_action(con, v.id, "team_link_off", f"org:{oid}")


TEAM_LINK_UNDO = 120  # the toast's Undo, with room for a slow network


def team_link_back(con, v: Viewer, oid: int) -> dict:
    """Undo of team_link_off: the same link (the token already in chats) opens again, if it was turned off moments ago,
    hasn't run out and no new one was made since."""
    with tx(con):
        _may(con, v, oid, "team")
        r = one(con, "SELECT token, expires_at, revoked_at, created_by FROM org_invites WHERE org_id = ? AND multi = 1 ORDER BY created_at DESC, rowid DESC LIMIT 1", oid)
        if not r or r["revoked_at"] is None or r["revoked_at"] < core.now() - TEAM_LINK_UNDO or r["expires_at"] <= core.now() \
                or not member_invite_issuer(con, oid, r["created_by"]):
            raise ApiError("not_found", "team_link")
        con.execute("UPDATE org_invites SET revoked_at = NULL WHERE token = ?", (r["token"],))
        log_action(con, v.id, "team_link_back", f"org:{oid}")
    return {"expiresAt": r["expires_at"]}


PRESIDENT_LINK_TTL = 7 * 86400


def president_link(con, v: Viewer, oid: int) -> dict:
    """The admin makes a new club's President with a link: one person, once, within 7 days — no need for them to
    have opened the app before. A new link ends the unused old one."""
    _admin(v)
    o = one(con, "SELECT * FROM orgs WHERE id = ? AND kind IN ('club', 'school', 'council') AND status = 'active'", oid)
    if not o:
        raise ApiError("not_found")
    token = secrets.token_hex(12)
    with tx(con):
        con.execute("UPDATE org_invites SET revoked_at = ? WHERE org_id = ? AND role = 'president' AND consumed = 0 AND revoked_at IS NULL", (core.now(), oid))
        con.execute("INSERT INTO org_invites (token, org_id, role, created_by, created_at, expires_at) VALUES (?, ?, 'president', ?, ?, ?)",
                    (token, oid, v.id, core.now(), core.now() + PRESIDENT_LINK_TTL))
        log_action(con, v.id, "president_link", f"org:{oid}")
    return {"token": token, "expiresAt": core.now() + PRESIDENT_LINK_TTL}


def accept_invite(con, v: Viewer, token: str) -> dict:
    """A student opens a club's one-time link. A member link: a Member at once, no application (a pending one is settled
    by it). A President link (the admin's): they lead the club, the old President steps down to Vice."""
    need_student(v)
    with tx(con):
        r = one(con, """SELECT * FROM org_invites WHERE token = ? AND revoked_at IS NULL
            AND consumed = 0 AND expires_at > ?""", token, core.now())
        o = _org(con, r["org_id"]) if r else None
        if not o or o["status"] != "active":
            raise ApiError("not_found")
        member = r["role"] == "member"
        if member:
            if not member_invite_issuer(con, o["id"], r["created_by"], r["dept_id"]):
                raise ApiError("not_found")
        else:
            issuer = _invite_issuer(con, r["created_by"])
            if r["multi"] or not issuer or issuer["role"] != "admin":
                raise ApiError("not_found")
        recipient = one(con, """SELECT 1 FROM users u JOIN students s ON s.user_id = u.id WHERE u.id = ?
            AND s.manual = 0 AND u.banned_at IS NULL AND u.delete_at IS NULL""", v.id)
        if not recipient:
            raise ApiError("forbidden")
        if banned(con, o["id"], v.id):
            raise ApiError("forbidden", "banned")
        if member and one(con, "SELECT 1 FROM org_members WHERE org_id = ? AND user_id = ?", o["id"], v.id):
            return org_shape(con, v, o)
        if r["multi"]:
            log_action(con, v.id, "team_link_join", f"org:{o['id']}", json.dumps({"link": token[:8], "by": r["created_by"]}))
        else:
            con.execute("UPDATE org_invites SET used_by = ?, consumed = 1 WHERE token = ?", (v.id, token))
        if member:
            con.execute("INSERT OR IGNORE INTO org_members (org_id, user_id, role, joined_at) VALUES (?, ?, 'member', ?)", (o["id"], v.id, core.now()))
            if r["dept_id"]:  # departments are a set: the link's adds to any they have
                con.execute("INSERT OR IGNORE INTO member_tags (tag_id, user_id) SELECT id, ? FROM org_tags WHERE id = ? AND department = 1", (v.id, r["dept_id"]))
        else:
            oversight.set_role(con, r["created_by"], v.id, o["id"], "president", "link")
        con.execute("UPDATE join_requests SET status = 'accepted', decided_at = ? WHERE org_id = ? AND user_id = ? AND status = 'pending'", (core.now(), o["id"], v.id))
    return org_shape(con, v, o)


MAP_DRAFT = Path(__file__).parent.with_name("map_graph.json")  # Uni-Q's map's graph, drawn on its plans
MAP_OURS = Path(__file__).parent.with_name("map_graph_kbtu.json")  # our map's, from its floors (web/tools/map/graph.mjs)


@cache
def map_graph(ours: bool = False) -> dict:
    return {**json.loads((MAP_OURS if ours else MAP_DRAFT).read_text()), "ver": 0}


_rooms: tuple[str, float, dict] | None = None
_ROOM = str.maketrans({"\u0430": "a", "\u0431": "b", "\u0432": "v", "\u0441": "c", "\u0435": "e", "\u043e": "o", "\u0440": "p", "\u0445": "x"})  # tools/rooms.py FOLD


def room_key(room: str) -> str:
    """A room as the map and its "free now" file write it: no spaces, small Latin letters."""
    return "".join(room.split()).lower().translate(_ROOM)


def map_rooms(path: str) -> dict:
    """The map's "free now": the timetable's busy hours by room (tools/rooms.py; ROOMS_FILE, never the repo), read again
    only when the file changes. No file, or a past term's: the feature is off (404) and the app shows nothing of it."""
    global _rooms
    from .assistant_campus import past_rooms
    try:
        m = Path(path).stat().st_mtime
    except OSError:
        raise ApiError("not_found", "no rooms") from None
    if not _rooms or _rooms[:2] != (path, m):
        _rooms = (path, m, json.loads(Path(path).read_text()))
    if past_rooms(_rooms[2].get("updated", "")):
        raise ApiError("not_found", "no rooms")
    return _rooms[2]


# the other domains', imported last: they import this one too, and each needs the other's names only
# when a function runs
from . import core, oversight  # noqa: E402
from .clubs import _official, org_shape  # noqa: E402
from .forum import asks  # noqa: E402
from .oversight import QUIET_FOR  # noqa: E402
from .queues import AI_TRIES  # noqa: E402
from . import santa  # noqa: E402
from .seats import _visible, as_viewer, notify  # noqa: E402
from . import chatsync  # noqa: E402

# the parts beside this module, re-exported last (they import the names above): callers keep using teams.<name>
from .teams_roles import (  # noqa: E402,F401
    HEX, _named, _also, team_setup, _tr_out, save_role, delete_role, save_tag, delete_tag,
)
from .teams_people import (  # noqa: E402,F401
    UNDO_WAIT, _set_role, _undo_role, assign_role, update_member, may_dept, removal_leaders, _ask_removal, remove,
    decide_removal, unban,
)
from .account.signin import hold_rights  # noqa: E402,F401
