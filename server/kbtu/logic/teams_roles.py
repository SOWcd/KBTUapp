"""A club's own roles and tags (Team 2.0), split from teams: a role is a name and colour on one of the levels, so
every rights check stays on the level; tags group people. The roles' shared helpers stay in teams (others import them early)."""
from __future__ import annotations

import re
import sqlite3

from .core import (ApiError, DOOR_LATE, LEVEL_RIGHTS, PERSON, PERSON_COLS, RANK, RIGHTS, Viewer, _may, _rights_from, can, one,
    person_ref, role_in, rows, short_name)
from .. import ai
from ..db import tx
from .teams import SLOT, _has, _ordered, _team_link, depts_of, depts_scope, normalize_role, role_tr
from . import teams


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
                        teams.hold_rights(con, uid, oid, level)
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
        off = teams._official(con, oid, r["level"])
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
        # its meetings would open to the whole club: those to come hold the tag, the past ones stay with the leaders
        if dept and one(con, "SELECT 1 FROM events WHERE meeting_tag = ? AND status != 'cancelled' AND COALESCE(ends_at, starts_at + ?) > ?", tid, DOOR_LATE, core.now()):
            raise ApiError("conflict", "meeting")
        if dept:
            con.execute("UPDATE events SET for_board = 1 WHERE meeting_tag = ?", (tid,))
        if not con.execute("DELETE FROM org_tags WHERE id = ? AND org_id = ?", (tid, oid)).rowcount:
            raise ApiError("not_found")
    return team_setup(con, v, oid)


# the other domains', imported last (as in teams): they import this package too
from .queues import AI_TRIES  # noqa: E402
from . import chatsync, core  # noqa: E402
