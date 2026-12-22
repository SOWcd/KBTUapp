"""An event's volunteers: applying, stepping down, the organizer's list and answer (seats.py is the map)."""
from __future__ import annotations

import sqlite3

from ..db import tx

from .core import ApiError, PERSON_COLS, Viewer, full, need_student, one, person_ref, rows


# ------------------------------------------------------------ volunteers
# An event asks for N volunteers (maybe not year 1); a student applies with a short "why", the organizer (the "events"
# right) says yes or no, the bot tells them. A volunteer is the team's help: no ticket, no seat taken.

def _volunteers_view(con, v: Viewer, e: sqlite3.Row, head: bool) -> dict | None:
    if not e["volunteers"]:
        return None
    n = dict(rows(con, "SELECT status, COUNT(*) FROM volunteers WHERE event_id = ? GROUP BY status", e["id"]))
    mine = one(con, "SELECT status FROM volunteers WHERE event_id = ? AND user_id = ?", e["id"], v.id)
    return {"need": e["volunteers"], "senior": bool(e["volunteers_senior"]), "taken": n.get("yes", 0),
            "mine": mine["status"] if mine else None, **({"asked": n.get("asked", 0)} if head else {})}


def volunteer_apply(con, v: Viewer, eid: int, note: object) -> dict:
    need_student(v)
    text = " ".join(str(note or "").split())
    if len(text) > 300:
        raise ApiError("bad_input")
    with tx(con):
        e = _event(con, v, eid)
        if e["status"] != "published" or not e["volunteers"] or e["starts_at"] <= core.now():
            raise ApiError("closed")
        if e["volunteers_senior"] and (one(con, "SELECT course FROM students WHERE user_id = ?", v.id) or {"course": None})["course"] == 1:
            raise ApiError("forbidden", "first_year")
        if one(con, "SELECT COUNT(*) FROM volunteers WHERE event_id = ? AND status = 'yes'", eid)[0] >= e["volunteers"]:
            raise ApiError("closed", "full")
        if con.execute("INSERT OR IGNORE INTO volunteers (event_id, user_id, status, note, created_at) VALUES (?, ?, 'asked', ?, ?)",
                       (eid, v.id, text, core.now())).rowcount == 0:
            raise ApiError("conflict")
    return full(con, v, e)


def volunteer_leave(con, v: Viewer, eid: int) -> dict:
    """Taking my application back (or stepping down): the place opens again."""
    with tx(con):
        e = _event(con, v, eid)
        # a "no" holds: deleting it would let them apply again into the organizer's queue (Inkar's review, Nov 23)
        con.execute("DELETE FROM volunteers WHERE event_id = ? AND user_id = ? AND status != 'no'", (eid, v.id))
    return full(con, v, e)


def volunteers_list(con, v: Viewer, eid: int) -> list[dict]:
    """The organizer's list: waiting first, then yes, then no; full names and course, as with applications to a club."""
    _staff_event(con, v, eid, "events")
    found = rows(con, f"""SELECT x.status, x.note, x.created_at AS at, {PERSON_COLS}, s.course, s.school, u.tg_username
        FROM volunteers x JOIN users u ON u.id = x.user_id JOIN students s ON s.user_id = u.id
        WHERE x.event_id = ? ORDER BY CASE x.status WHEN 'asked' THEN 0 WHEN 'yes' THEN 1 ELSE 2 END, x.created_at""", eid)
    return [{"person": person_ref(p), "fullName": f"{p['last_name']} {p['first_name']}".strip(), "course": p["course"], "school": p["school"],
             "username": p["tg_username"], "note": p["note"], "status": p["status"], "at": p["at"]} for p in found]


def volunteer_decide(con, v: Viewer, eid: int, uid: int, yes: object) -> list[dict]:
    """Yes or no to one application; the bot tells them (a yes only while there is a place)."""
    if not isinstance(yes, bool):
        raise ApiError("bad_input")
    with tx(con):
        e = _staff_event(con, v, eid, "events")
        status = "yes" if yes else "no"
        old = one(con, "SELECT status FROM volunteers WHERE event_id = ? AND user_id = ?", eid, uid)
        if not old:
            raise ApiError("not_found")
        if old["status"] == status:
            return volunteers_list(con, v, eid)
        if yes and one(con, "SELECT COUNT(*) FROM volunteers WHERE event_id = ? AND status = 'yes' AND user_id != ?", eid, uid)[0] >= (e["volunteers"] or 0):
            raise ApiError("closed", "full")
        if one(con, """SELECT COUNT(*) FROM bot_outbox WHERE user_id = ? AND kind IN ('volunteer_yes', 'volunteer_no')
                AND ref LIKE ? AND send_after > ?""", uid, f"vo:{eid}:%", core.now() - 600)[0] >= 4:
            raise ApiError("rate_limited")
        con.execute("UPDATE volunteers SET status = ?, decided_at = ? WHERE event_id = ? AND user_id = ?",
                    (status, core.now(), eid, uid))
        notify(con, uid, "volunteer_" + status, f"vo:{eid}:{core.now()}")
    return volunteers_list(con, v, eid)


# the other domains' and organizing's, imported last (as seats.py does): each needs their names only
# when a function runs
from . import core  # noqa: E402
from .organizing import _staff_event  # noqa: E402
from .seats import _event, notify  # noqa: E402
