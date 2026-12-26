"""A club's team: ranks, roles, departments, invite links."""
from __future__ import annotations

import json
import re
import secrets
import sqlite3
from functools import cache
from pathlib import Path

from .. import ai
from ..db import tx

from .core import (ApiError, LEVEL_RIGHTS, PERSON, PERSON_COLS, RANK, RIGHTS, Viewer, _admin, _may, _org, _rights_from, can,
    log_action, need_student, one, person_ref, role_in, rows, short_name)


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


# ---------------------------------------------------------------- Team 2.0
# A club's own roles are a name and colour on one of the levels, so every rights check stays on the level. Tags are
# groups of people. Probation: Head+ put someone below them on it, a label until the President or Vice take it off.
# A Head asks to remove someone; a Vice+ removes at once; either may ban from coming back.

HEX = re.compile(r"#[0-9a-fA-F]{6}")


def _named(body: dict) -> tuple[str, str]:
    name, color = " ".join(str(body.get("name") or "").split()), str(body.get("color") or "")
    if not (1 <= len(name) <= 24 and HEX.fullmatch(color)):
        raise ApiError("bad_input")
    return name, color


def _also(body: dict, key: str) -> str | None:
    """A role's title in one language, by the name's rule; empty: none."""
    x = " ".join(str(body.get(key) or "").split())
    if len(x) > 24:
        raise ApiError("bad_input")
    return x or None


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


def team_setup(con, v: Viewer, oid: int) -> dict:
    """The club's roles and tags, plus the invite link and removal requests for Roster holders.
    Vice+ with Roster also see bans and people still in the Telegram group."""
    mine = role_in(con, v, oid)
    if not mine:
        raise ApiError("forbidden")
    out: dict = {
        "roles": [{"id": r["id"], **core.titled(r, "name"), **_tr_out(r), "color": r["color"], "level": r["level"], "rights": _ordered(_rights_from(r["level"], r["rights"])),
                   "count": r["n"], "fixed": bool(r["fixed"])} for r in rows(con, """SELECT r.*,
            (SELECT COUNT(*) FROM org_members m WHERE m.role_id = r.id) AS n FROM org_roles r WHERE r.org_id = ?
            ORDER BY CASE r.level WHEN 'vice' THEN 0 WHEN 'head' THEN 1 ELSE 2 END, r.fixed DESC, r.id""", oid)],
        "tags": [{"id": g["id"], "name": g["name"], "color": g["color"], "count": g["n"], "department": bool(g["department"])} for g in rows(con, """SELECT g.*,
            (SELECT COUNT(*) FROM member_tags mt JOIN org_members m ON m.user_id = mt.user_id AND m.org_id = g.org_id WHERE mt.tag_id = g.id) AS n
            FROM org_tags g WHERE g.org_id = ? ORDER BY g.id""", oid)],
        "myDepts": depts_of(con, oid, v.id, own=True),  # the departments I manage as a Head
        "inDept": depts_scope(con, oid, v.id) is not None,  # in any department: a Head's meetings only for myDepts then (maybe none)
    }
    roster = can(con, v, oid, "team")
    vice = core.at_least(mine, "vice")
    if roster:
        link = _team_link(con, oid)
        out["teamLink"] = {"expiresAt": link["expires_at"]} if link else None
        asks = rows(con, f"""SELECT q.*, m.role, {PERSON_COLS} FROM removal_requests q JOIN org_members m ON m.org_id = q.org_id AND m.user_id = q.user_id
            JOIN users u ON u.id = q.user_id JOIN students s ON s.user_id = u.id
            WHERE q.org_id = ? AND q.status = 'pending' AND (? OR m.role = 'member') ORDER BY q.id""", oid, vice)
        by = {b["id"]: b for b in rows(con, PERSON + f" WHERE u.id IN ({','.join('?' * len(asks))})", *[a["by_id"] for a in asks])} if asks else {}
        out["removals"] = [{"id": a["id"], "person": {**person_ref(a), "id": a["user_id"]},  # q.* first: "id" is the request's "fullName": f"{a['last_name']} {a['first_name']}".strip(),
                            "by": person_ref(by[a["by_id"]]) if a["by_id"] in by else None, "ban": bool(a["ban"]), "note": a["note"],
                            "at": a["created_at"], "canDecide": RANK[mine] > RANK[a["role"]]} for a in asks]
    if roster and vice:
        inside = chatsync.in_group(con, oid)
        out["inGroup"] = [{"person": person_ref(p), "fullName": f"{p['last_name']} {p['first_name']}".strip()}
                          for p in rows(con, PERSON + f" WHERE u.id IN ({core._qs(inside)})", *inside)] if inside else []
        out["bans"] = [{"person": person_ref(b), "fullName": f"{b['last_name'] or ''} {b['first_name'] or ''}".strip() or short_name(b), "at": b["created_at"]}
                       for b in rows(con, f"""SELECT {PERSON_COLS}, x.created_at FROM org_bans x JOIN users u ON u.id = x.user_id
                           LEFT JOIN students s ON s.user_id = u.id WHERE x.org_id = ? ORDER BY x.created_at DESC""", oid)]
    return out


def _tr_out(r) -> dict:
    """The editor's one field shows the title as typed (src); "Translations" marks the corrected ones (hand)."""
    src, hand = role_tr(r)
    return {"src": src, "hand": sorted(hand), "translating": bool(r["ai_wait"]) and r["ai_tries"] < AI_TRIES}


def _ordered(rights) -> list[str]:
    return [r for r in RIGHTS if r in rights]


def save_role(con, v: Viewer, oid: int, body: dict, rid: int | None = None) -> dict:
    """Whoever runs the team ("team") makes the club's own roles: a name, a colour and toggles of rights, only
    rights they have themselves and below their own level (the rights' highest level is the role's); a changed level
    moves everyone holding the role (they are all below the editor). Existing Vice-level roles keep their rank
    while they keep Roster.
    The official Vice and Head (`fixed`) keep their name and level. The name is typed once in any language; the AI
    fills the other two (queues.ai_next), except what `tr` ({lang: title}, every correction the person keeps) sets by
    hand. No `tr`: the corrections stay. The same text keeps the AI's translations."""
    with tx(con):
        mine = role_in(con, v, oid)
        _may(con, v, oid, "team")
        name, color = _named(body)
        src = ai.lang_of(name)
        tr = body.get("tr")
        if tr is not None and not isinstance(tr, dict):
            raise ApiError("bad_input")
        given = {k: x for k in SLOT if k != src and (x := _also(tr, k))} if tr is not None else None
        rights = body.get("rights")
        if not isinstance(rights, list) or any(not isinstance(r, str) or r not in RIGHTS for r in rights):
            raise ApiError("bad_input")
        rights = _ordered(rights)
        level = max((RIGHTS[r] for r in rights), key=RANK.__getitem__, default="member")
        if RANK[level] >= RANK[mine] or not _has(con, v, oid, rights):
            raise ApiError("forbidden")
        r = None
        if rid is None:
            if one(con, "SELECT COUNT(*) FROM org_roles WHERE org_id = ?", oid)[0] >= 20:
                raise ApiError("conflict", "many")
        else:
            r = one(con, "SELECT * FROM org_roles WHERE id = ? AND org_id = ?", rid, oid)
            if not r:
                raise ApiError("not_found")
            if RANK[r["level"]] >= RANK[mine] or r["fixed"] and RANK[level] > RANK[r["level"]]:
                raise ApiError("forbidden")
            if not r["fixed"] and r["level"] == "vice" and "team" in rights:
                level = "vice"
            if not r["fixed"] and r["src"] is None:
                normalize_role(con, r)
                r = one(con, "SELECT * FROM org_roles WHERE id = ?", rid)
        from . import chess_tournament
        if mine != "president" and (chess_tournament.privileged_title(con, oid, name)
                                    or r and chess_tournament.privileged_role(con, oid, r)):
            raise ApiError("forbidden")
        if r and r["fixed"]:  # an official role keeps its name and level; its rights below the level may be tuned
            level, slots, hand, wait, fresh = r["level"], {k: r[c] for k, c in SLOT.items()}, r["hand"].split(","), r["ai_wait"], False
        else:
            osrc, ohand = role_tr(r) if r else ("", set())
            hand = given if given is not None else {k: r[SLOT[k]] for k in ohand if k != src}
            slots = {k: None for k in SLOT} | hand | {src: name}
            need = [k for k in SLOT if slots[k] is None]
            if r and osrc == src and r[SLOT[src]] == name:  # the same text: the AI's translations stay, a dropped correction is the AI's again
                slots |= {k: r[SLOT[k]] for k in need if k not in ohand}
                fresh = any(k in ohand for k in need)
                wait = r["ai_wait"] or fresh
            else:
                wait = fresh = bool(need)  # a new text: three new tries
        row = (slots["ru"] or name, slots["kk"], slots["en"], src if not (r and r["fixed"]) else r["src"], ",".join(sorted(hand)), int(bool(wait)))
        try:
            if rid is None:
                con.execute("""INSERT INTO org_roles (org_id, name, name_kk, name_en, src, hand, ai_wait, color, level, rights, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", (oid, *row, color, level, ",".join(rights), core.now()))
            else:
                con.execute("""UPDATE org_roles SET name = ?, name_kk = ?, name_en = ?, src = ?, hand = ?, ai_wait = ?,
                    ai_tries = CASE WHEN ? THEN 0 ELSE ai_tries END, color = ?, level = ?, rights = ? WHERE id = ?""",
                            (*row, fresh, color, level, ",".join(rights), rid))
                if level != r["level"]:
                    for (uid,) in rows(con, "SELECT user_id FROM org_members WHERE org_id = ? AND role_id = ?", oid, rid):
                        hold_rights(con, uid, oid, level)
                con.execute("UPDATE org_members SET role = ? WHERE org_id = ? AND role_id = ?", (level, oid, rid))
        except sqlite3.IntegrityError:
            raise ApiError("conflict", "taken") from None
    return team_setup(con, v, oid)


def delete_role(con, v: Viewer, oid: int, rid: int) -> dict:
    """A role goes; whoever held it keeps the level and the club's official role of it (its rights, as a level with no
    role name means everywhere else), never every right of the level."""
    with tx(con):
        mine = role_in(con, v, oid)
        r = one(con, "SELECT * FROM org_roles WHERE id = ? AND org_id = ?", rid, oid)
        _may(con, v, oid, "team")
        if not r:
            raise ApiError("not_found")
        from . import chess_tournament
        if mine != "president" and chess_tournament.privileged_role(con, oid, r):
            raise ApiError("forbidden")
        if RANK[r["level"]] >= RANK[mine] or r["fixed"]:
            raise ApiError("forbidden")
        # its holders fall back to the level's official role: never rights the editor hasn't (save_role's rule)
        off = _official(con, oid, r["level"])
        fall = _rights_from(r["level"], one(con, "SELECT rights FROM org_roles WHERE id = ?", off)[0]) if off else LEVEL_RIGHTS[r["level"]]
        if not _has(con, v, oid, fall) and one(con, "SELECT 1 FROM org_members WHERE role_id = ?", rid):
            raise ApiError("forbidden")
        con.execute("UPDATE org_members SET role_id = ? WHERE org_id = ? AND role_id = ?", (off, oid, rid))
        con.execute("DELETE FROM org_roles WHERE id = ?", (rid,))
    return team_setup(con, v, oid)


def save_tag(con, v: Viewer, oid: int, body: dict, tid: int | None = None) -> dict:
    """Head+ make the club's tags (SMM, Design, ...): a name and a colour; `department` marks it a department
    (one per person, Team groups by it). Unmarking leaves the people tagged."""
    _may(con, v, oid, "people")
    name, color = _named(body)
    dept = body.get("department")
    if dept is not None and not isinstance(dept, bool):
        raise ApiError("bad_input")
    was = one(con, "SELECT department FROM org_tags WHERE id = ? AND org_id = ?", tid, oid) if tid is not None else None
    if dept is not None and bool(dept) != bool(was and was[0]) and RANK[role_in(con, v, oid) or "member"] < RANK["vice"]:
        raise ApiError("forbidden")  # a Head unmarking a department would sidestep its rules: Vice+ only
    with tx(con):
        _may(con, v, oid, "people")
        if tid is None and one(con, "SELECT COUNT(*) FROM org_tags WHERE org_id = ?", oid)[0] >= 30:
            raise ApiError("conflict", "many")
        if tid is not None and not one(con, "SELECT 1 FROM org_tags WHERE id = ? AND org_id = ?", tid, oid):
            raise ApiError("not_found")
        try:
            if tid is None:
                con.execute("INSERT INTO org_tags (org_id, name, color, department, created_at) VALUES (?, ?, ?, ?, ?)", (oid, name, color, int(bool(dept)), core.now()))
            else:
                con.execute("UPDATE org_tags SET name = ?, color = ?, department = COALESCE(?, department) WHERE id = ?",
                            (name, color, None if dept is None else int(dept), tid))
        except sqlite3.IntegrityError:
            raise ApiError("conflict", "taken") from None
    return team_setup(con, v, oid)


def delete_tag(con, v: Viewer, oid: int, tid: int) -> dict:
    with tx(con):
        _may(con, v, oid, "people")
        dept = one(con, "SELECT department FROM org_tags WHERE id = ? AND org_id = ?", tid, oid)
        if dept and dept[0] and RANK[role_in(con, v, oid) or "member"] < RANK["vice"]:
            raise ApiError("forbidden")  # a department goes as it's unmarked: Vice+ only (save_tag)
        if not con.execute("DELETE FROM org_tags WHERE id = ? AND org_id = ?", (tid, oid)).rowcount:
            raise ApiError("not_found")
    return team_setup(con, v, oid)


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
    hold_rights(con, uid, oid, role)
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
    hold_rights(con, uid, oid, role)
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
            joined(con, o["id"], v.id)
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
from .account.signin import hold_rights  # noqa: E402
from .clubs import _official, org_shape  # noqa: E402
from .forum import asks  # noqa: E402
from .oversight import QUIET_FOR  # noqa: E402
from .queues import AI_TRIES  # noqa: E402
from . import santa  # noqa: E402
from .seats import joined, notify  # noqa: E402
from . import chatsync  # noqa: E402
