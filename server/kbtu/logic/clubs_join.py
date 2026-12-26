"""Asking in: a student's request to join a club, and an application to start a new one (staff decide, an Undo inside
UNDO_WAIT leaves no trace)."""
from __future__ import annotations

import json
import re
import sqlite3

from . import core
from ..db import tx
from .clubs_setup import create_org
from .core import ApiError, PERSON_COLS, Viewer, _admin, _may, log_action, need_student, one, person_ref, role_in, rows, short_name
from .orgnames import _new_club_ok
from .clubs import _join_qs, org
from . import clubs, marks


REAPPLY = 30 * 86400  # after a decline (to join a club, to start one, for the ✓), a new ask only in 30 days


def _request_state(r: sqlite3.Row | None) -> str | None:
    """My last join request: 'pending', 'rejected' (declined less than 30 days ago, so no new one yet) or None."""
    return r["status"] if r and (r["status"] == "pending" or r["status"] == "rejected" and r["decided_at"] > core.now() - REAPPLY) else None


def apply(con, v: Viewer, oid: int, body: dict | None = None) -> dict:
    """Ask to join, answering the club's own questions if it has any; the club's Vice+ hear from the bot. Asking again
    while it's pending changes nothing."""
    from ..casting import check_answers  # imports logic: here, not at the top
    need_student(v)
    with tx(con):
        o = one(con, "SELECT * FROM orgs WHERE id = ? AND status = 'active'", oid)
        if not o:
            raise ApiError("not_found")
        if role_in(con, v, oid):
            raise ApiError("conflict", "member")
        if clubs.banned(con, oid, v.id):
            raise ApiError("forbidden", "banned")
        mine = _request_state(one(con, "SELECT status, decided_at FROM join_requests WHERE org_id = ? AND user_id = ? ORDER BY id DESC LIMIT 1",
                                  oid, v.id))
        if mine == "rejected":
            raise ApiError("rate_limited", "declined")
        if mine is None:
            if not o["recruiting"]:
                raise ApiError("closed")
            qs = _join_qs(o)
            try:
                given = {str(k): x for k, x in dict((body or {}).get("answers") or {}).items()}
            except (TypeError, ValueError):
                raise ApiError("bad_input")
            # ponytail: answers match the questions by position; the club editing them while one is typed may mismatch
            # one answer (the text kept with it says which question it answered)
            got = check_answers([{**q, "tag": None} for q in qs], given, [])
            answers = [{"q": q["text"], "a": got[str(q["id"])]} for q in qs if str(q["id"]) in got]
            core.rate_attempt(con, v.id, "club_join", 12)
            con.execute("INSERT INTO join_requests (org_id, user_id, created_at, answers) VALUES (?, ?, ?, ?)",
                        (oid, v.id, core.now(), json.dumps(answers, ensure_ascii=False) if answers else None))
            for m in rows(con, "SELECT user_id FROM org_members WHERE org_id = ? AND role IN ('vice','president')", oid):
                if "team" in core.rights_of(con, m["user_id"], oid):  # the inbox's own right: a Vice without it can't open it
                    clubs.notify(con, m["user_id"], "join_request", f"jr:{oid}:{v.id}:{core.now() // 86400}")  # withdraw and ask again: one ping a day
    return org(con, v, oid)


def withdraw(con, v: Viewer, oid: int) -> dict:
    with tx(con):
        need_student(v)
        con.execute("UPDATE join_requests SET status = 'withdrawn', decided_at = ? WHERE org_id = ? AND user_id = ? AND status = 'pending'", (core.now(), oid, v.id))
    return org(con, v, oid)


def join_requests(con, v: Viewer, oid: int) -> list[dict]:
    """Pending applications, oldest first, with contact details for the club's Roster holders."""
    _may(con, v, oid, "team")
    found = rows(con, f"""SELECT j.id AS rid, j.created_at AS at, j.answers, {PERSON_COLS}, s.course, s.school, u.tg_username
        FROM join_requests j JOIN users u ON u.id = j.user_id JOIN students s ON s.user_id = u.id
        WHERE j.org_id = ? AND j.status = 'pending' ORDER BY j.id""", oid)
    said = marks.notes(con, oid, [p["id"] for p in found], v.id)
    return [{"id": p["rid"], "person": person_ref(p), "fullName": f"{p['last_name']} {p['first_name']}".strip(), "course": p["course"],
             "school": p["school"], "username": p["tg_username"], "createdAt": p["at"], "answers": json.loads(p["answers"] or "[]"),
             "notes": said.get(p["id"], [])} for p in found]


def decide_join(con, v: Viewer, rid: int, accept: bool) -> None:
    r = one(con, "SELECT * FROM join_requests WHERE id = ?", rid)
    if not r:
        raise ApiError("not_found")
    with tx(con):
        _may(con, v, r["org_id"], "team")
        if not con.execute("UPDATE join_requests SET status = ?, decided_by = ?, decided_at = ? WHERE id = ? AND status = 'pending'",
                           ("accepted" if accept else "rejected", v.id, core.now(), rid)).rowcount:
            raise ApiError("conflict")  # withdrawn, or someone answered first
        if accept:
            con.execute("INSERT OR IGNORE INTO org_members (org_id, user_id, role, joined_at) VALUES (?, ?, 'member', ?)", (r["org_id"], r["user_id"], core.now()))
            clubs.joined(con, r["org_id"], r["user_id"])
        clubs.notify(con, r["user_id"], "join_decided", f"jr:{rid}:{'yes' if accept else 'no'}")


COVERS = 6                  # the cover palette (OrgLogo.svelte's COVERS)
LINK = re.compile(r"https://[A-Za-z0-9.-]+\.[a-z]{2,}(/[^\s]*)?")
# Telegram is not a social: its chats are linked in the club's Chats, and "Message the club" goes to the President
TG_LINK = re.compile(r"https://(?:www\.)?(?:t|telegram)\.(?:me|dog)(?:/|$)", re.I)


def social_links(raw: str) -> list[str]:
    """Stored social links, including the legacy Telegram links hidden by shown_links."""
    try:
        urls = json.loads(raw or "[]")
    except ValueError:
        return []
    return [url for url in urls if isinstance(url, str)] if isinstance(urls, list) else []


def shown_links(raw: str) -> list[str]:
    """The club's stored links as shown: t.me ones already saved stay stored, unseen (an edit drops them)."""
    return [x for x in json.loads(raw) if not TG_LINK.match(x)]


def _links_ok(ls: object) -> bool:
    """A club's social links: up to 6 https addresses (the app draws Instagram, Telegram, TikTok... from the host)."""
    return isinstance(ls, list) and len(ls) <= 6 and len(set(map(str, ls))) == len(ls) \
        and all(isinstance(x, str) and len(x) <= 200 and LINK.fullmatch(x) and not TG_LINK.match(x) for x in ls)  # the app keys them: no twins


def _club_app(con, a: sqlite3.Row, staff: bool) -> dict:
    out = {"id": a["id"], "name": a["name"], "short": a["short"], "description": a["description"], "emoji": a["emoji"], "cover": a["cover"],
           "links": json.loads(a["links"]), "why": a["why"], "status": a["status"], "reason": a["reason"], "orgId": a["org_id"], "createdAt": a["created_at"],
           "decidedAt": a["decided_at"], "reapplyAt": a["decided_at"] + REAPPLY if a["status"] == "rejected" else None}
    if staff:  # who asks: what the admin needs to judge and to write to them first
        p = one(con, f"SELECT {clubs.DMP_COLS} FROM users u LEFT JOIN students s ON s.user_id = u.id WHERE u.id = ?", a["user_id"])
        out["applicant"] = {"person": person_ref(p), "fullName": f"{p['last_name'] or ''} {p['first_name'] or ''}".strip() or short_name(p),
                            "username": p["tg_username"], "course": p["course"], "school": p["school"]} if p else None
    return out


def _may_ask(last: sqlite3.Row | None) -> None:
    """One pending ask at a time; after a no, again in REAPPLY (a club application, a request for the ✓)."""
    if last and last["status"] == "pending":
        raise ApiError("conflict", "pending")
    if last and last["status"] == "rejected" and last["decided_at"] + REAPPLY > core.now():
        raise ApiError("rate_limited")


def my_club_application(con, v: Viewer) -> dict | None:
    need_student(v)
    a = one(con, "SELECT * FROM club_applications WHERE user_id = ? ORDER BY created_at DESC, id DESC LIMIT 1", v.id)
    return _club_app(con, a, False) if a else None


def apply_club(con, v: Viewer, body: dict) -> dict:
    """A student asks to start a club: it opens after the creator's check, said up front. One pending application
    per person; after a decline, a new one in 30 days. The admins hear about it from the bot."""
    need_student(v)
    name, short = str(body.get("name") or "").strip(), str(body.get("short") or "").strip().upper()
    about, why = str(body.get("description") or "").strip(), str(body.get("why") or "").strip() or None
    links = body.get("links", [])
    emoji, cover = str(body.get("emoji") or ""), body.get("cover")
    if not (2 <= len(name) <= 60 and 1 <= len(short) <= 2 and 10 <= len(about) <= 600 and (why is None or len(why) <= 500)
            and re.fullmatch(r"[a-z0-9_]{1,40}", emoji) and isinstance(cover, int) and not isinstance(cover, bool) and 0 <= cover < COVERS
            and _links_ok(links)):
        raise ApiError("bad_input")
    with tx(con):  # a double tap must not make two pending applications
        _may_ask(one(con, "SELECT * FROM club_applications WHERE user_id = ? ORDER BY created_at DESC, id DESC LIMIT 1", v.id))
        _new_club_ok(con, name, short)
        aid = con.execute("""INSERT INTO club_applications (user_id, name, short, description, emoji, cover, links, why, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""", (v.id, name, short, about, emoji, cover, json.dumps(links), why, core.now())).lastrowid
        clubs.notify_staff(con, [r[0] for r in rows(con, "SELECT id FROM users WHERE role = 'admin' AND banned_at IS NULL")], "club_application", f"capp:{aid}")
    return _club_app(con, one(con, "SELECT * FROM club_applications WHERE id = ?", aid), False)


def club_applications(con, v: Viewer) -> list[dict]:
    """The check (the admin; clubs are his): pending first, then the last decisions."""
    _admin(v)
    return [_club_app(con, a, True) for a in rows(con, """SELECT * FROM club_applications ORDER BY status = 'pending' DESC,
        COALESCE(decided_at, created_at) DESC LIMIT 40""")]


def decide_club_application(con, v: Viewer, aid: int, approve: bool, reason: object) -> dict:
    """Yes: the club exists at once as a student initiative and the applicant is its President. No: with a reason the
    applicant reads in the app (the bot's message is our template only)."""
    _admin(v)
    why = str(reason or "").strip()
    if not approve and not 3 <= len(why) <= 300:
        raise ApiError("bad_input")
    with tx(con):  # all or nothing: never a club without its President, never two clubs from one application
        a = one(con, "SELECT * FROM club_applications WHERE id = ? AND status = 'pending'", aid)
        if not a:
            raise core.decided(con, f"capp:{aid}") if one(con, "SELECT 1 FROM club_applications WHERE id = ?", aid) else ApiError("not_found")
        oid = None
        if approve:
            _new_club_ok(con, a["name"], a["short"])  # the same check as when applying: a club named since may have taken it
            oid = create_org(con, v.id, a["name"], a["short"], a["emoji"], False)
            con.execute("UPDATE orgs SET cover = ?, description = ?, links = ? WHERE id = ?", (a["cover"], a["description"], a["links"], oid))
            clubs.oversight.set_role(con, v.id, a["user_id"], oid, "president", "club_application")
        con.execute("UPDATE club_applications SET status = ?, reason = ?, org_id = ?, decided_by = ?, decided_at = ? WHERE id = ?",
                    ("approved" if approve else "rejected", None if approve else why, oid, v.id, core.now(), aid))
        # a refusal's message waits the Undo's minute
        clubs.notify(con, a["user_id"], "club_application_decided", f"cad:{aid}:{'yes' if approve else 'no'}", after=None if approve else core.now() + UNDO_WAIT)
        log_action(con, v.id, "capp_yes" if approve else "capp_no", f"capp:{aid}", json.dumps({"title": a["name"]}))
    return _club_app(con, one(con, "SELECT * FROM club_applications WHERE id = ?", aid), True)


UNDO_WAIT = 60  # a staff decision's bot message waits this long: an Undo inside it leaves no trace


def undo_club_refusal(con, v: Viewer, aid: int) -> None:
    """A refusal taken back (Admin → Done): pending again, its message unsent if still waiting. Not once the student
    has applied anew."""
    _admin(v)
    with tx(con):
        a = one(con, "SELECT * FROM club_applications WHERE id = ? AND status = 'rejected'", aid)
        if not a:
            raise ApiError("not_found")
        if one(con, "SELECT 1 FROM club_applications WHERE user_id = ? AND id > ?", a["user_id"], aid):
            raise ApiError("conflict", "newer")
        con.execute("UPDATE club_applications SET status = 'pending', reason = NULL, decided_by = NULL, decided_at = NULL WHERE id = ?", (aid,))
        con.execute("DELETE FROM bot_outbox WHERE user_id = ? AND kind = 'club_application_decided' AND ref = ? AND sent_at IS NULL", (a["user_id"], f"cad:{aid}:no"))
        log_action(con, v.id, "capp_undo", f"capp:{aid}")
