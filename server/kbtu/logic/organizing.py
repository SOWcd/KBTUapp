"""Running an event: creating, editing, publishing, the door, attendees, ratings, the album.

This module is the map; each part lives in its own file beside it, and every name stays importable from here:
- organizing.py  Studio's reads: who may run an event (_staff_event), Studio's list, a meeting's and a leaders
                 meeting's answers; kz_phone and the walk-ins' names linked later (logic/account imports both from here
                 while this module is still loading, so they stay)
- evfields.py    the editor's fields, checked: sign-up questions, the campus place, online, covers, price, partner
- evlife.py      a draft made, edited, reviewed, published, its followers told; the room changed, sign-up closed
- evgone.py      an event cancelled or deleted: by its club, by the admin (a day's Undo), the round that finishes it
- evdoc.py       the event's document (its rules, a PDF) as pages' pictures
- evpeople.py    the attendee list, its CSV, an organizer reaching one attendee
- doorscan.py    the scanner, the big screen's counted scan, a walk-in's seat, the door opened early and its round
- doorlist.py    the door by name: its list, check-in by hand and Undo, the organizers' guest list, 18+ marks
- evextras.py    ratings, Bring a friend, the guests' album, the organizers' Updates
"""
from __future__ import annotations

import re
import sqlite3

from ..db import tx

from .core import (ApiError, PERSON_COLS, RANK, Viewer, _by_id, _may, _qs, at_least, can, card, cards, deleting, evdel, need_student, one, org_ref,
    person_ref, role_in, rows)


# ---------------------------------------------------------------- Studio (own org)

def _staff_event(con, v: Viewer, eid: int, right: str, cohost: bool = False, helper: tuple[str, ...] = ()) -> sqlite3.Row:
    """The event, if I have this right in its club: "events" to run it, "door" to check people in. cohost: the door and
    the attendee list, which the co-host's event team has too (cohosts.py); every other right stays the host's.
    helper: the kinds of the event's temporary door helper let in too (crew.py)."""
    e = one(con, "SELECT * FROM events WHERE id = ?", eid)
    if not e or e["hidden_at"] and deleting(con, eid):  # the admin's delete: gone from Studio at once (Admin has its Undo)
        raise ApiError("not_found")
    if not (cohost and co_runs(con, v, eid)) and not (helper and crew_kind(con, v, e) in helper):
        _may(con, v, e["org_id"], right)
    if right == "door" and e["guest_host"]:
        raise ApiError("closed")  # a partner's event has no door: people sign up on the host's site
    return e


def _draft_event(con, v: Viewer, eid: int) -> sqlite3.Row:
    """The event to edit: the "events" right's; or a member's own draft, theirs until the club approves it (published:
    the organizers' alone)."""
    e = one(con, "SELECT * FROM events WHERE id = ?", eid)
    if e and e["status"] == "draft" and e["created_by"] == v.id and not e["hidden_at"] and at_least(role_in(con, v, e["org_id"]), "member"):
        return e
    return _staff_event(con, v, eid, "events")


def org_events(con, v: Viewer, oid: int) -> list[dict]:
    """Studio's list; for the club's Head+ each event also says how many questions wait for them (`_asking`) and how
    many receipts to check, so they show on top of Studio."""
    role = role_in(con, v, oid)
    if not at_least(role, "member"):
        raise ApiError("forbidden")
    head = can(con, v, oid, "events")
    # requests without an event: left, hidden; the events we co-host, out already, for the whole team as our
    # own (cohosts.py; their counters below stay the host's, their door and list our event team's)
    # never a taken-down or deleted one, nor a hidden host's: the event's own page refuses those too
    found = rows(con, f"""SELECT * FROM events WHERE (org_id = ? OR status != 'draft' AND hidden_at IS NULL
        AND org_id NOT IN (SELECT id FROM orgs WHERE status = 'hidden') AND id IN (SELECT x.event_id FROM event_cohosts x
        JOIN orgs c ON c.id = x.org_id AND c.status = 'active' WHERE x.org_id = ? AND x.status = 'accepted')) AND memo_only = 0 AND NOT {evdel('events')} ORDER BY starts_at""", oid, oid)
    found = [e for e in found if e["visibility"] != "members" or e["org_id"] != oid or for_me(con, v, e, role)]  # a department's: its own
    # receipts that look wrong and nobody looked at yet (a registration's last receipt counts), on top of Studio too
    check = dict(rows(con, """SELECT r.event_id, COUNT(*) FROM registrations r JOIN events e ON e.id = r.event_id
        JOIN receipts c ON c.id = (SELECT MAX(id) FROM receipts WHERE registration_id = r.id)
        WHERE e.org_id = ? AND r.status = 'going' AND c.status = 'accepted' AND c.flags != '' AND c.reviewed_at IS NULL AND c.created_at >= r.created_at
        GROUP BY r.event_id""", oid)) if head else {}
    own = [e["id"] for e in found if e["org_id"] == oid]  # a co-hosted event's counts are its host's
    saved = dict(rows(con, f"SELECT event_id, COUNT(*) FROM saved_events WHERE event_id IN ({_qs(own)}) GROUP BY event_id", *own)) if head and own else {}
    asked = dict(rows(con, """SELECT x.event_id, COUNT(*) FROM volunteers x JOIN events e ON e.id = x.event_id
        WHERE e.org_id = ? AND x.status = 'asked' GROUP BY x.event_id""", oid)) if head else {}  # volunteers waiting for an answer
    # the club's own people asking to come as guests (seats.team_ask): its President's and Vices' to answer
    guests = dict(rows(con, """SELECT a.event_id, COUNT(*) FROM team_asks a JOIN events e ON e.id = a.event_id
        JOIN org_members m ON m.org_id = e.org_id AND m.user_id = a.user_id WHERE e.org_id = ? AND a.status = 'pending' GROUP BY a.event_id""", oid)) \
        if role in ("president", "vice") else {}
    # The same cutoffs as _asking, counted once for the whole list; co-hosted events keep their host's questions.
    questions = dict(rows(con, f"""WITH leads AS (SELECT user_id FROM org_members WHERE org_id = ? AND role IN ('president', 'vice', 'head')),
        live AS (SELECT id, event_id, user_id, as_org FROM comments WHERE event_id IN ({_qs(own)}) AND deleted_at IS NULL),
        answered AS (SELECT event_id, MAX(id) AS last_id FROM live WHERE as_org = 1 OR user_id IN leads GROUP BY event_id)
        SELECT c.event_id, COUNT(*) FROM live c LEFT JOIN answered a ON a.event_id = c.event_id
        LEFT JOIN comment_reads r ON r.event_id = c.event_id AND r.user_id = ?
        WHERE c.as_org = 0 AND c.user_id NOT IN leads AND c.id > COALESCE(a.last_id, 0) AND c.id > COALESCE(r.last_id, 0)
        GROUP BY c.event_id""", oid, *own, v.id)) if head and own else {}
    # drafts found in the club's channel (autoev.py): Studio's To do asks to check and publish them
    # and those found in its own group (groupev.py), the same To do
    drafts = [e["id"] for e in found if e["org_id"] == oid and e["status"] == "draft"] if head else []
    posts = {**autoev.from_posts(con, drafts), **groupev.from_groups(con, drafts)}
    # members' drafts and where each stands (submit_event): the author's own, and the President's and Vices' to answer
    asks = {r["event_id"]: r for r in rows(con, "SELECT r.* FROM event_reviews r JOIN events e ON e.id = r.event_id WHERE e.org_id = ? AND e.status = 'draft'", oid)}
    review = {e["id"]: {"mine": e["created_by"] == v.id, "askedAt": a["asked_at"] if a else None, "reason": a["reason"] if a else None}
              for e in found if e["org_id"] == oid and e["status"] == "draft" and ((a := asks.get(e["id"])) or e["created_by"] == v.id)}
    return [{**c, **({"review": review[e["id"]]} if e["id"] in review else {}), "questions": questions.get(e["id"], 0), "toCheck": check.get(e["id"], 0), "savedBy": saved.get(e["id"], 0),
             "volunteersAsked": asked.get(e["id"], 0), "teamAsks": guests.get(e["id"], 0), **({"fromPost": posts[e["id"]]} if e["id"] in posts else {})}
            for e, c in zip(found, cards(con, v, found))]


def _asking(con, eid: int, reader: int = 0) -> list:
    """Students' comments under an event that wait for the club: after its last answer (as the club, or by any of its
    Head+ as themselves; their own words are never questions) and, for a `reader`, after they last read the thread
    (else Studio's count stays after he has read and answered). By ids, so the same second never hides one.
    ponytail: an id freed by a deleted account's last comment can come back; a reader may then miss one question."""
    return rows(con, """WITH leads AS (SELECT m.user_id FROM org_members m JOIN events e ON e.org_id = m.org_id
            WHERE e.id = ? AND m.role IN ('president', 'vice', 'head')),
          live AS (SELECT * FROM comments WHERE event_id = ? AND deleted_at IS NULL)
        SELECT user_id FROM live WHERE as_org = 0 AND user_id NOT IN leads
          AND id > COALESCE((SELECT MAX(id) FROM live WHERE as_org = 1 OR user_id IN leads), 0)
          AND id > COALESCE((SELECT last_id FROM comment_reads WHERE event_id = ? AND user_id = ?), 0)""", eid, eid, eid, reader)


def shade(color: str) -> str:
    """Sheet tint from the event's colour (with a cover the editor sends the photo's own): the same hue, a quarter darker."""
    n = int(color[1:], 16)
    return "#" + "".join(f"{round(((n >> s) & 255) * 0.75):02x}" for s in (16, 8, 0))


LEAD_ROLES = {"president": ("president",), "vice": ("president", "vice"), "head": ("president", "vice", "head")}


def _invited_leaders(con, e: sqlite3.Row, exclude: int | None = None) -> list[sqlite3.Row]:
    """Who a leaders meeting invites: every club's people from its lowest invited role up (each person once)."""
    roles = LEAD_ROLES[e["leaders_from"] or "president"]
    return rows(con, f"""SELECT DISTINCT m.user_id FROM org_members m JOIN orgs o ON o.id = m.org_id JOIN students s ON s.user_id = m.user_id
        WHERE o.kind IN ('club', 'school', 'council') AND o.status = 'active' AND m.role IN ({','.join('?' * len(roles))}) AND m.user_id != ?""",
                *roles, exclude or 0)


def decline(con, v: Viewer, eid: int, note: object = None) -> dict:
    """"Can't make it" (at a leaders meeting or a club meeting, says why, which its Head+ read): the answer is
    kept, a seat or a ticket given back."""
    need_student(v)
    e = _event(con, v, eid)
    if e["status"] != "published" or e["starts_at"] <= core.now():
        raise ApiError("closed")
    why = " ".join(str(note or "").split())
    if len(why) > 140 or (e["meeting"] and len(why) < 2):
        raise ApiError("bad_input", "note")
    r = one(con, "SELECT * FROM registrations WHERE event_id = ? AND user_id = ?", eid, v.id)
    if r and r["status"] in ("going", "hold", "waitlist"):
        unregister(con, v, eid)
    elif not r:
        con.execute("""INSERT INTO registrations (event_id, user_id, status, cancel_reason, ticket_code, created_at, updated_at)
            VALUES (?, ?, 'cancelled', 'self', ?, ?, ?)""", (eid, v.id, _ticket_code(con, eid), core.now(), core.now()))
    con.execute("UPDATE registrations SET note = ? WHERE event_id = ? AND user_id = ?", (why or None, eid, v.id))
    return card(con, v, one(con, "SELECT * FROM events WHERE id = ?", eid))


def _team_door(e: sqlite3.Row) -> bool:
    """A club meeting, or a free team-only event: no tickets, so the door has the whole team (a meeting's
    tag) to mark, and someone who came without signing up is let in by name."""
    return not e["guest_list"] and (bool(e["meeting"]) or (e["visibility"] == "members" and not e["price"]))


def _expected(con, e: sqlite3.Row) -> list[int]:
    """Who a team-only event is for (a meeting expects them): the club's students, only those with its tag, or
    its board (Head+, by their roles now)."""
    tag = e["meeting_tag"]
    return [r[0] for r in rows(con, "SELECT m.user_id FROM org_members m JOIN students s ON s.user_id = m.user_id WHERE m.org_id = ?"
                                    + (" AND m.user_id IN (SELECT user_id FROM member_tags WHERE tag_id = ?)" if tag else "")
                                    + (" AND m.role IN ('head', 'vice', 'president')" if e["for_board"] else ""), e["org_id"], *([tag] if tag else []))]


def meeting_answers(con, v: Viewer, eid: int) -> list[dict]:
    """A club meeting's people for its Head+: each one's answer (yes, no with the reason, none) and whether they
    came, and whether they are on probation."""
    e = _staff_event(con, v, eid, "events")
    if not e["meeting"]:
        raise ApiError("bad_input")
    expected = _expected(con, e)
    found = rows(con, f"""SELECT {PERSON_COLS}, m.role, m.probation, r.status, r.note, r.checked_in_at
        FROM org_members m JOIN users u ON u.id = m.user_id JOIN students s ON s.user_id = u.id
        LEFT JOIN registrations r ON r.event_id = ? AND r.user_id = u.id
        WHERE m.org_id = ? AND u.id IN ({_qs(expected)})""", eid, e["org_id"], *expected) if expected else []
    mine, people = role_in(con, v, e["org_id"]), can(con, v, e["org_id"], "people")
    out = []
    for p in found:
        answer = "yes" if p["status"] in ("going", "hold") else "no" if p["status"] == "cancelled" else "none"
        came = p["checked_in_at"] is not None
        out.append({"person": person_ref(p), "fullName": f"{p['last_name']} {p['first_name']}".strip(), "role": p["role"],
                    "answer": answer, "note": p["note"], "came": came, **probation_field(v, mine, people, p)})
    return sorted(out, key=lambda x: (-RANK[x["role"]], x["fullName"]))


def leaders_answers(con, v: Viewer, eid: int) -> list[dict]:
    """DMP's view of a leaders meeting: per club, who said yes, who no, who hasn't answered."""
    e = _staff_event(con, v, eid, "events")
    if e["visibility"] != "leaders":
        raise ApiError("bad_input")
    roles = LEAD_ROLES[e["leaders_from"] or "president"]
    out = []
    orgs = rows(con, "SELECT * FROM orgs WHERE kind IN ('club', 'school', 'council') AND status = 'active' ORDER BY official DESC, name")
    by_org: dict[int, list] = {}  # every club's leaders in one read, not one per club
    for p in rows(con, f"""SELECT {PERSON_COLS}, m.org_id, m.role, r.status AS answer FROM org_members m JOIN users u ON u.id = m.user_id
            JOIN students s ON s.user_id = u.id LEFT JOIN registrations r ON r.event_id = ? AND r.user_id = u.id
            WHERE m.role IN ({','.join('?' * len(roles))}) ORDER BY m.org_id, m.user_id""", eid, *roles):
        by_org.setdefault(p["org_id"], []).append(p)
    logos = _by_id(con, "files", (o["logo_file_id"] for o in orgs if o["id"] in by_org))
    for o in orgs:
        people = by_org.get(o["id"])
        if not people:
            continue
        said = lambda p: "yes" if p["answer"] in ("going", "hold") else "no" if p["answer"] == "cancelled" else "none"  # noqa: E731
        out.append({"org": org_ref(con, o, logos), "people": sorted(({"person": person_ref(p), "fullName": f"{p['last_name']} {p['first_name']}".strip(),
                                                          "role": p["role"], "answer": said(p)} for p in people), key=lambda x: -RANK[x["role"]])})
    return out


def kz_phone(raw: object) -> str | None:
    """A Kazakhstan number as typed (8 701..., +7 701..., 701...) kept as +7XXXXXXXXXX; None if it isn't one."""
    t = str(raw or "")
    d = re.sub(r"[^0-9]", "", t)  # ASCII only: \d takes any script's digits
    # ten digits are the number without its +7, unless it came with a "+": "+7 701 234 56 7" is one digit short
    d = "7" + d[1:] if len(d) == 11 and d[0] == "8" else "7" + d if len(d) == 10 and not t.lstrip().startswith("+") else d
    return "+" + d if re.fullmatch(r"7[0-9]{10}", d) else None

# Match a stored walk-in to an account only after Microsoft verifies the student's name.


def _norm_name(s: str) -> str:
    """"Ivanov  Ivan" and "ivan ivanov" are one person; Cyrillic yo is e."""
    return " ".join(sorted(s.lower().replace("\u0451", "\u0435").split()))


GUEST_DAYS = 30 * 86400  # a walk-in's name waits this long for its student, then goes


# ponytail: remove link_door_guests, GUEST_DAYS and _norm_name once all pending walk-ins pass the 30-day limit.
def link_door_guests(con, uid: int) -> None:
    """A student confirmed by Microsoft (their names are KBTU's): a walk-in of the last 30 days with their full name was
    them, only if no other student has that name (two Aruzhan Serikovas and nobody can
    tell). Only where the door rules still hold: a public free event, not banned from the club; a
    registration they had stays theirs (cancelled or waitlisted: they said no, the name is left alone)."""
    s = one(con, "SELECT first_name, last_name FROM students WHERE user_id = ?", uid)
    if not s or not s["first_name"] or not s["last_name"]:
        return
    norm = _norm_name(f"{s['first_name']} {s['last_name']}")
    if not one(con, "SELECT 1 FROM door_guests WHERE norm = ? AND user_id IS NULL AND created_at > ?", norm, core.now() - GUEST_DAYS):
        return
    twins = sum(_norm_name(f"{r[0]} {r[1]}") == norm for r in rows(con, """SELECT first_name, last_name FROM students
        WHERE user_id != ? AND first_name IS NOT NULL AND last_name IS NOT NULL""", uid))  # ponytail: a scan per confirmation, a norm column if it grows
    if twins:
        return
    with tx(con):
        me = Viewer(uid, one(con, "SELECT role FROM users WHERE id = ?", uid)[0], True)
        for g in rows(con, """SELECT g.*, e.org_id FROM door_guests g JOIN events e ON e.id = g.event_id WHERE g.norm = ? AND g.user_id IS NULL
                AND g.created_at > ? AND e.status = 'published' AND e.price IS NULL AND e.visibility = 'public' AND e.guest_list = 0
                AND NOT EXISTS (SELECT 1 FROM org_bans b WHERE b.org_id = e.org_id AND b.user_id = ?)
                AND NOT EXISTS (SELECT 1 FROM door_guests y WHERE y.event_id = g.event_id AND y.user_id = ?)""", norm, core.now() - GUEST_DAYS, uid, uid):
            if g["added_by"] == uid and not can(con, me, g["org_id"], "events"):
                continue  # my own name typed at the door: no self check-in (as checkin_by_name), whoever runs the event may
            r = one(con, "SELECT id, status, checked_in_at FROM registrations WHERE event_id = ? AND user_id = ?", g["event_id"], uid)
            if r and (r["status"] != "going" or r["checked_in_at"]):
                continue
            con.execute("UPDATE door_guests SET user_id = ? WHERE id = ?", (uid, g["id"]))
            if not r:
                con.execute("""INSERT INTO registrations (event_id, user_id, status, ticket_code, walk_in, created_at, updated_at)
                    VALUES (?, ?, 'going', ?, 1, ?, ?)""", (g["event_id"], uid, _ticket_code(con, g["event_id"]), core.now(), core.now()))
            # as a check-in at the door: the rating ask and the levels it brings (written directly, they would be lost)
            _came(con, one(con, "SELECT * FROM events WHERE id = ?", g["event_id"]), uid, lambda g=g: con.execute(
                """UPDATE registrations SET checked_in_at = ?, checked_in_by = ?, checkin_manual = 1, updated_at = ? WHERE event_id = ? AND user_id = ?""",
                (g["created_at"], g["added_by"], core.now(), g["event_id"], uid)))


# the other domains', imported last: they import this one too, and each needs the other's names only
# when a function runs
from . import autoev, core, groupev  # noqa: E402
from .cohosts import co_runs  # noqa: E402
from .crew import kind as crew_kind  # noqa: E402
from .seats import _event, _ticket_code, for_me, unregister  # noqa: E402
from .profiles import _came  # noqa: E402
from .teams import probation_field  # noqa: E402
# the parts split out of this module (the map above), re-exported: `from .organizing import X` keeps working
from .evfields import (QUESTIONS_MAX, QUESTION_MAX, OPTION_MAX, clean_questions, _CAMPUS_SIDES, _CAMPUS_PLACE, campus_place,  # noqa: E402,F401
    clean_event, online_fields, _meeting_ok, _cover, _focus, FORMATS, _cover_by, _pay, GUEST_BANNED, HTTPS, _partner, _partner_ok, _school_only,
    _own_tr)
from .evlife import (DRAFTS_A_DAY, create_event, staff_create_event, FULL_ONLY, _log_full, SLIDES, _slides, update_event,  # noqa: E402,F401
    _changed, change_place, REVIEW_REASONS, submit_event, review_event, publish_event, _publish, TELL_EVERY, tell_followers, _tell_after,
    set_reg_until)
from .evgone import cancel_event, delete_event, _delete_event, EVENT_UNDO, admin_delete_event, undo_delete_event, events_gone  # noqa: E402,F401
from .evdoc import (DOC_BYTES, DOC_PAGES, DOC_SIDE, DOC_TITLE, DOC_SECONDS, DOC_MEMORY, doc_check, render_doc, _doc_paths,  # noqa: E402,F401
    put_doc, drop_doc)
from .evpeople import (_attendee_receipt, attendees, attendees_export, REVEALS_A_DAY, REVEAL_AFTER, ASK_DELAY, _REACH, _reach,  # noqa: E402,F401
    _asked, _count, attendee_contact, attendee_ask)
from .doorscan import (_walk_in, _walk_in_seat, _admission_shut, _audience_ok, screen_came, checkin, _door_answer, _checkin_age,  # noqa: E402,F401
    _held, flagged, _door_ok, open_door, door_round)
from .doorlist import (UNDO, _age_event, pending_count, tick_pending, _Preview, LISTS_A_DAY, guest_list, add_walk_in,  # noqa: E402,F401
    guest_list_export, mark_age, notify_minors, door, checkin_by_name, undo_checkin)
from .evextras import (RATE_FOR, RATE_SHOW, _rating_open, _rating_view, rate_event, dismiss_rating, _ask_rating, INVITES_A_DAY,  # noqa: E402,F401
    event_invites, invite_friend, ALBUM_EACH, ALBUM_TEAM, ALBUM_MAX, ALBUM_FOR, PHOTO_REPORT_AT, PHOTO_HIDE, PHOTO_SHOWN, _photo_by, _album_view,
    _album_room, can_add_album_photo, event_photo_file, attach_album_photo, add_album_photo, remove_album_photo, UPDATES_A_DAY, post_update,
    delete_update)
