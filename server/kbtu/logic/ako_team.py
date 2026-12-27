"""Admissions access, the team's desk and package management."""
from __future__ import annotations

import json
from ..db import tx
from . import core
from .core import ApiError, Viewer, at_least, one, role_in, rows
from . import ako


Desks = tuple[set[int], set[int]]  # the orgs taking applications, and those I review for


def _access(con, v: Viewer, oid: int) -> str | None:
    """"manage" (the org's head and up), "review" (named in ako_reviewers: Academic Programs), or None. Never the
    creator's lent Studio (X-Staff-Org): the documents hold health data, and only the org's own people see them."""
    if v.lent_full and v.staff_org == oid or not one(con, "SELECT 1 FROM ako_programs WHERE org_id = ? LIMIT 1", oid):
        return None
    role = role_in(con, v, oid)
    if at_least(role, "head"):
        return "manage"
    # a reviewer reads only while a member: the row alone, left behind by someone who left the org, opens nothing
    return "review" if role and one(con, "SELECT 1 FROM ako_reviewers WHERE org_id = ? AND user_id = ?", oid, v.id) else None


def _team(con, v: Viewer, oid: int, manage: bool = False) -> None:
    a = _access(con, v, oid)
    if a is None or manage and a != "manage":
        raise ApiError("forbidden")


def desks(con, oids, uid: int) -> Desks:
    """/api/me's admissions for all my memberships in two reads, never one per membership."""
    oids = list(oids)
    taking = {r[0] for r in rows(con, f"SELECT DISTINCT org_id FROM ako_programs WHERE org_id IN ({core._qs(oids)})", *oids)} if oids else set()
    return taking, {r[0] for r in rows(con, "SELECT org_id FROM ako_reviewers WHERE user_id = ?", uid)} if taking else set()


def manages(oid: int, role: str, d: Desks) -> str | None:
    """/api/me's membership: "manage" or "review" when the org takes applications and I run or review them."""
    if oid not in d[0]:
        return None
    return "manage" if at_least(role, "head") else "review" if oid in d[1] else None


def _row(a, have: set[str], program: dict | None, slot) -> dict:
    need = (program["first"] + program["later"]) if program else []
    return {"id": a["id"], "name": a["name"], "phone": a["phone"], "program": program["key"] if program else None,
            "status": a["status"], "sentAt": a["sent_at"], "updatedAt": a["updated_at"], "mine": a["created_by"] is not None,
            "slot": {"id": slot["id"], "at": slot["starts_at"], "minutes": slot["minutes"], "who": slot["who"]} if slot else None,
            "rebook": a["rebook"], "missing": [d for d in need if d not in have], "docs": len(have)}


def desk(con, v: Viewer, oid: int) -> dict:
    """The admissions in Studio: programs, every applicant with what is missing, and the interview days ahead."""
    _team(con, v, oid)
    programs = {p["id"]: p for p in ako._programs(con, oid, all_=True)}
    apps = rows(con, "SELECT * FROM ako_apps WHERE org_id = ? ORDER BY COALESCE(sent_at, updated_at) DESC LIMIT 500", oid)
    ids = [a["id"] for a in apps]
    have: dict[int, set[str]] = {}
    for r in rows(con, f"SELECT DISTINCT app_id, doc FROM ako_files WHERE app_id IN ({core._qs(ids)})", *ids) if ids else []:
        have.setdefault(r[0], set()).add(r[1])
    slots = rows(con, "SELECT * FROM ako_slots WHERE org_id = ? AND starts_at > ? ORDER BY starts_at, id LIMIT 600", oid, core.now() - 86400)
    by_id = {s["id"]: s for s in slots}
    for s in rows(con, f"""SELECT * FROM ako_slots WHERE id IN (SELECT slot_id FROM ako_apps WHERE org_id = ? AND slot_id IS NOT NULL)""", oid):
        by_id.setdefault(s["id"], s)
    taken: dict[int, list[int]] = {}
    idle = core.now() - ako.DRAFT_HOLD
    for a in apps:
        if a["slot_id"] and not (a["status"] == "draft" and a["created_by"] is None and a["updated_at"] < idle):  # _IDLE
            taken.setdefault(a["slot_id"], []).append(a["id"])
    days = {r["day"]: r["teams"] for r in rows(con, "SELECT day, teams FROM ako_days WHERE org_id = ?", oid)}
    return {"manage": _access(con, v, oid) == "manage",
            "programs": list(programs.values()),
            "apps": [_row(a, have.get(a["id"], set()), programs.get(a["program_id"]), by_id.get(a["slot_id"])) for a in apps],
            "slots": [{"id": s["id"], "at": s["starts_at"], "minutes": s["minutes"], "cap": s["cap"], "who": s["who"], "teams": s["teams"],
                       "apps": taken.get(s["id"], [])} for s in slots],
            "days": days, "cutoff": ako.CUTOFF}


def _of(con, oid: int, aid: int):
    return ako._found(one(con, "SELECT * FROM ako_apps WHERE id = ? AND org_id = ?", aid, oid))


def package(con, v: Viewer, oid: int, aid: int) -> dict:
    """One applicant's whole package for the team: answers, files (by id, to open), the interview."""
    _team(con, v, oid)
    a = _of(con, oid, aid)
    program = ako._needs(con, a)
    files = rows(con, "SELECT id, doc, mime, bytes, created_at FROM ako_files WHERE app_id = ? ORDER BY doc, id", aid)
    slot = one(con, "SELECT * FROM ako_slots WHERE id = ?", a["slot_id"]) if a["slot_id"] else None
    by = one(con, f"{core.PERSON} WHERE u.id = ?", a["created_by"]) if a["created_by"] else None
    return {**_row(a, {f["doc"] for f in files}, program, slot), "email": a["email"], "lang": a["lang"], "note": a["note"],
            "consentAt": a["consent_at"], "createdAt": a["created_at"], "by": core.person_ref(by) if by else None,
            "teams": ako._teams(con, oid, slot) if slot else None,
            "files": [{"id": f["id"], "doc": f["doc"], "mime": f["mime"], "bytes": f["bytes"], "at": f["created_at"]} for f in files]}


def new_app(con, v: Viewer, oid: int, body: dict) -> dict:
    """After a consultation: a package prefilled with the program, name and phone, and its link to send in WhatsApp.
    The secret is shown once; a lost one is replaced (update_app newLink)."""
    _team(con, v, oid, manage=True)
    p = one(con, "SELECT id FROM ako_programs WHERE org_id = ? AND key = ?", oid, ako._key(body.get("program")))
    if not p:
        raise ApiError("bad_input", "program")
    name, ph = ako._line(body.get("name"), 120), ako._phone(body.get("phone"))
    token, digest = ako.new_token()
    with tx(con):
        _team(con, v, oid, manage=True)
        aid = con.execute("""INSERT INTO ako_apps (org_id, token, program_id, name, phone, lang, created_by, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""", (oid, digest, p["id"], name, ph, body.get("lang") if body.get("lang") in ako.LANGS else "ru",
                                                    v.id, core.now(), core.now())).lastrowid
        core.log_action(con, v.id, "ako_new", f"ako:{aid}")
    return {"id": aid, "token": token}


def update_app(con, v: Viewer, oid: int, aid: int, body: dict) -> dict:
    """The team's moves on a package: its status (passed to Academic Programs: review), a note, a new link (the old one
    stops), the interview moved or taken back with a reason the applicant reads on their page."""
    out: dict = {}
    with tx(con):
        _team(con, v, oid, manage=True)
        a = _of(con, oid, aid)
        if "status" in body:
            s = body["status"]
            if s not in ako.STATUSES or s == "draft" or a["status"] == "draft":
                raise ApiError("bad_input", "status")  # a draft becomes a package only when its applicant sends it
            con.execute("UPDATE ako_apps SET status = ?, updated_at = ? WHERE id = ?", (s, core.now(), aid))
        if "note" in body:
            con.execute("UPDATE ako_apps SET note = ? WHERE id = ?", (str(body["note"] or "")[:2000].replace("\r", ""), aid))
        if "program" in body:
            p = one(con, "SELECT id, interview FROM ako_programs WHERE org_id = ? AND key = ?", oid, ako._key(body["program"]))
            if not p:
                raise ApiError("bad_input", "program")
            con.execute("UPDATE ako_apps SET program_id = ?, slot_id = CASE WHEN ? THEN slot_id END, updated_at = ? WHERE id = ?",
                        (p["id"], p["interview"], core.now(), aid))
        if "slot" in body:
            if body["slot"] is None:
                reason = ako._line(body.get("reason"), 200)
                if a["slot_id"] and not reason:
                    raise ApiError("bad_input", "reason")
                con.execute("UPDATE ako_apps SET slot_id = NULL, rebook = ?, updated_at = ? WHERE id = ?",
                            (reason or None if a["slot_id"] else a["rebook"], core.now(), aid))
            else:
                ako._take(con, a, body["slot"], team=True)
        if body.get("newLink") is True:
            token, digest = ako.new_token()
            con.execute("UPDATE ako_apps SET token = ? WHERE id = ?", (digest, aid))
            con.execute("DELETE FROM ako_chats WHERE app_id = ?", (aid,))  # the reminders' chat too
            out["token"] = token
        core.log_action(con, v.id, "ako_update", f"ako:{aid}", json.dumps({k: body[k] for k in ("status", "slot", "program") if k in body}))
    return out


def drop_app(con, v: Viewer, oid: int, aid: int) -> None:
    """The package and its files gone for good (asked to, or done with): the link stops."""
    with tx(con):
        _team(con, v, oid, manage=True)
        _of(con, oid, aid)
        paths = [r[0] for r in rows(con, "SELECT path FROM ako_files WHERE app_id = ?", aid)]
        con.execute("DELETE FROM ako_apps WHERE id = ?", (aid,))
        core.log_action(con, v.id, "ako_drop", f"ako:{aid}")
    ako._unlink(ako.root_of(con), paths)
