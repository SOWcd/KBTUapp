"""What an organizer's guest list has for someone (a phone, a school, a year of study): only a suggestion until that
person confirms it. The creator loads a list with `admin phone-suggest`; the app asks once (/api/me's `suggested`),
showing only what the profile lacks; yes saves those to the profile with its own consent, no saves nothing; either
answer deletes the person's suggestions, and the nightly sweep drops what nobody answered after KEEP.
A row is someone's only when the name on it is theirs too: a student ID typed wrong or a Telegram username that
changed hands must show a stranger nothing."""
from __future__ import annotations

import csv
import json
from typing import Iterable

from ..db import tx
from . import core
from .core import ApiError, Viewer, one, rows

CONSENT = "sug1"  # the privacy policy's Profile clause: an organizer's data is saved only on my yes
KEEP = 30 * 86400
COLS = ["student_id", "username", "first", "last", "phone", "school", "course"]

# whose a row may be: the student ID's owner; a Telegram username counts only on a row without an ID (and _mine)
_MINE = "(student_id = ? OR (student_id IS NULL AND username = ?))"


def _mine(r, s) -> bool:
    """The row's name is this account's (prefill_mine: two words shared, Cyrillic or Latin)."""
    from .account import prefill_mine
    return prefill_mine({"last_name": r["last_name"], "first_name": r["first_name"], "middle_name": None}, s["first_name"], s["last_name"])


def load(con, eid: int, lines: Iterable[str]) -> tuple[int, int, int]:
    """The event's list (COLS; a header is fine, school and course may be left out or blank) replaces its earlier one:
    the rows kept, how many of them have an account already (the ID or username with the same name), and the bad rows
    (no first and last name, neither an ID nor a username, or nothing valid to suggest: a Kazakhstan phone, a KBTU
    school by any of its names, a year 1 to 6)."""
    from ..roster import tg_of
    from .account import school_slug
    from .organizing import kz_phone
    schools = {r["slug"]: r["name"] for r in rows(con, "SELECT slug, name FROM orgs WHERE kind = 'school' AND status = 'active'")}
    got: dict[tuple, tuple] = {}
    bad = 0
    for i, line in enumerate(lines):
        try:
            row = [x.strip() for x in next(csv.reader([line.lstrip("\ufeff") if i == 0 else line], strict=True), [])]
        except csv.Error:
            bad += 1
            continue
        if not row or i == 0 and [x.lower() for x in row] == COLS[:len(row)]:
            continue
        sid, username, first, last, phone, school, course = (row + [""] * 7)[:7] if 5 <= len(row) <= 7 else [""] * 7
        sid = sid.upper() if core.STUDENT_ID.fullmatch(sid.upper()) else None
        username = tg_of(username) if sid is None else None
        what = (kz_phone(phone), schools.get(school_slug(school)), int(course) if course in tuple("123456") else None)
        if not (sid or username) or not (first and last) or not any(what):
            bad += 1
            continue
        got[sid, username] = (first[:80], last[:80], *what)
    with tx(con):
        if not one(con, "SELECT 1 FROM events WHERE id = ?", eid):
            raise ApiError("not_found")
        con.execute("DELETE FROM profile_suggestions WHERE event_id = ?", (eid,))
        con.executemany("""INSERT INTO profile_suggestions (student_id, username, first_name, last_name, phone, school, course, event_id, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        [(*who, *what, eid, core.now()) for who, what in got.items()])
        # a profile that lacks nothing gets no row
        con.execute("""DELETE FROM profile_suggestions WHERE event_id = ? AND student_id IN (SELECT student_id FROM students
            WHERE COALESCE(phone, '') != '' AND COALESCE(school, '') != '' AND course IS NOT NULL)""", (eid,))
        kept = rows(con, "SELECT * FROM profile_suggestions WHERE event_id = ?", eid)
        known = sum(any(_mine(r, s) for s in rows(con, """SELECT s.first_name, s.last_name FROM students s JOIN users u ON u.id = s.user_id
            WHERE s.student_id = ? OR lower(u.tg_username) = ?""", r["student_id"], r["username"])) for r in kept)
    return len(kept), known, bad


def _offer(s, r) -> dict:
    """What of the row my profile still lacks: only that is shown and saved, a value I keep is never overwritten.
    The year by Settings' own rule: never below the student ID's."""
    lo = core.course_of(s["student_id"])
    return {**({"phone": r["phone"]} if r["phone"] and not s["phone"] else {}),
            **({"school": r["school"]} if r["school"] and not s["school"] else {}),
            **({"course": r["course"]} if r["course"] and s["course"] is None and lo and lo <= r["course"] and not core.is_staff(s) else {})}


def _newest(con, s, username: str | None):
    """(the row, what it offers) for the newest list that names me and has something my profile lacks; None without one."""
    for r in rows(con, f"""SELECT *, (SELECT title FROM events WHERE id = event_id) AS title FROM profile_suggestions
            WHERE {_MINE} AND created_at > ? ORDER BY id DESC""", s["student_id"], (username or "").lower(), core.now() - KEEP):
        if _mine(r, s) and (offer := _offer(s, r)):
            return r, offer
    return None


def pending(con, s, username: str | None) -> dict | None:
    """What the app asks about once. The phone's middle digits are hidden: enough to know one's own number, and a
    username that changed hands shows a stranger nothing to call."""
    if not (got := _newest(con, s, username)):
        return None
    r, offer = got
    if p := offer.get("phone"):
        offer["phone"] = f"+7 ({p[2:5]}) \u2022\u2022\u2022 {p[8:10]} {p[10:]}"
    return {"id": r["id"], "event": r["title"], **offer}


def answer(con, v: Viewer, sid: object, yes: bool, consent: object = None) -> None:
    """Yes: what my profile lacks is saved from the suggestion asked about, and the consent is recorded: its version,
    the list's event, which fields, when (a row per yes, never rewritten). No: nothing is saved. Either way every
    suggestion for me goes."""
    core.need_student(v)
    if yes and consent != CONSENT:
        raise ApiError("bad_input", "consent")
    with tx(con):
        s = one(con, "SELECT * FROM students WHERE user_id = ? AND manual = 0", v.id)
        username = (one(con, "SELECT tg_username FROM users WHERE id = ?", v.id)[0] or "").lower()
        got = s and _newest(con, s, username)
        if not got or got[0]["id"] != sid:  # answered already, expired, or a newer list came: the app asks afresh
            raise ApiError("not_found")
        if yes:
            sets = got[1] | ({"course_year": core.academic_year()} if "course" in got[1] else {})
            con.execute(f"UPDATE students SET {', '.join(c + ' = ?' for c in sets)} WHERE user_id = ?", (*sets.values(), v.id))
            con.execute("INSERT INTO suggestion_consents (user_id, version, event_id, fields, at) VALUES (?, ?, ?, ?, ?)",
                        (v.id, CONSENT, got[0]["event_id"], json.dumps(sorted(got[1])), core.now()))
        con.execute(f"DELETE FROM profile_suggestions WHERE {_MINE}", (s["student_id"], username))
