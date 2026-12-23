"""An event's people for its organizers: the attendee list, its CSV, reaching one attendee (organizing.py is the map)."""
from __future__ import annotations

import json
import sqlite3

from ..db import tx

from .core import ApiError, PERSON, PERSON_COLS, Viewer, _door_ref, _qs, can, log_action, need_student, one, person_ref, rows, short_name


def _attendee_receipt(p) -> dict:
    return {"id": p["rid"], "flags": [x for x in p["flags"].split(",") if x], "reviewed": p["reviewed_at"] is not None, "at": p["sent_at"],
            "auto": bool(p["auto"]) and p["reviewed_at"] is not None and p["reviewed_by"] is None,
            "amount": p["amount"], "no": p["receipt_no"], "sender": p["sender_name"], "recipient": p["recipient_name"], "paidAt": p["paid_at"]}


def attendees(con, v: Viewer, eid: int) -> list[dict]:
    """The host's event team; the co-host's sees short names only, no receipts or answers. Cancelled paid seats stay
    for refunds. Earlier seats' receipts remain accessible separately, without counting as the current seat's payment."""
    e = _staff_event(con, v, eid, "events", cohost=True)
    paid = can(con, v, e["org_id"], "events")
    order = {"going": 0, "hold": 1, "waitlist": 2, "cancelled": 3}
    found = rows(con, f"""SELECT {PERSON_COLS}, r.status, r.checked_in_at, r.walk_in, r.checkin_manual, r.created_at AS at, r.free, r.invited_by, r.checked_in_by, r.answers,
            c.id AS rid, c.flags, c.reviewed_at, c.reviewed_by, ac.receipt_id IS NOT NULL AS auto,
            c.created_at AS sent_at, c.amount, c.receipt_no, c.sender_name, c.recipient_name, c.paid_at
        FROM registrations r JOIN users u ON u.id = r.user_id LEFT JOIN students s ON s.user_id = u.id
        LEFT JOIN receipts c ON c.id = (SELECT MAX(id) FROM receipts WHERE registration_id = r.id AND status = 'accepted' AND created_at >= r.created_at)
        LEFT JOIN receipt_auto_checks ac ON ac.receipt_id = c.id
        WHERE r.event_id = ? AND (s.user_id IS NOT NULL OR ? AND u.tg_id > 0 AND r.status = 'going')
        AND (r.status != 'cancelled' OR EXISTS (SELECT 1 FROM receipts WHERE registration_id = r.id AND status = 'accepted'))""", eid, e["guest_list"])
    ids = list({p["invited_by"] for p in found if p["invited_by"]})  # who brought them: "My link" or "Bring a friend" (EventManage's "Who brought")
    # the club's members only: a friend's invite between two outsiders isn't the club's business
    by = {p["id"]: person_ref(p) for p in rows(con, f"{PERSON} JOIN org_members m ON m.user_id = u.id AND m.org_id = ? WHERE u.id IN ({_qs(ids)})",
                                               e["org_id"], *ids)} if ids else {}
    # "came" for whoever brought them only when someone else checked them in: a member can mark their own friends at the door
    out = [{"person": person_ref(p), "by": by.get(p["invited_by"]), "byCame": bool(p["checked_in_at"] and p["checked_in_by"] != p["invited_by"]), "fullName": " ".join(n for n in (p["last_name"], p["first_name"]) if n) or short_name(p), "status": p["status"],
            "checkedInAt": p["checked_in_at"], "walkIn": bool(p["walk_in"]), "manual": bool(p["checkin_manual"]), "at": p["at"], "free": bool(p["free"]),
            "receipt": _attendee_receipt(p)
            if p["rid"] and paid and not v.staff_org else None, "answers": json.loads(p["answers"]) if p["answers"] else None} for p in found]
    if paid and not v.staff_org:
        previous: dict[int, list[dict]] = {}
        for p in rows(con, """SELECT r.user_id, c.id AS rid, c.*, c.created_at AS sent_at, ac.receipt_id IS NOT NULL AS auto
                FROM receipts c JOIN registrations r ON r.id = c.registration_id
                LEFT JOIN receipt_auto_checks ac ON ac.receipt_id = c.id
                WHERE r.event_id = ? AND c.status = 'accepted' AND c.id != COALESCE((SELECT MAX(id) FROM receipts
                    WHERE registration_id = r.id AND status = 'accepted' AND created_at >= r.created_at), 0) ORDER BY c.id DESC""", eid):
            previous.setdefault(p["user_id"], []).append(_attendee_receipt(p))
        for a in out:
            a["previousReceipts"] = previous.get(a["person"]["id"], [])
    if not paid:  # the co-host: short names as at the door; no full names, answers or who brought them (the policy's organizer is the host)
        out = [{**a, "person": _door_ref(p), "fullName": short_name(p), "by": None, "byCame": False, "answers": None} for a, p in zip(out, found)]
    flagged = lambda a: bool(a["receipt"] and a["receipt"]["flags"] and not a["receipt"]["reviewed"])  # noqa: E731
    return sorted(out, key=lambda a: (not flagged(a), order[a["status"]], a["fullName"]))  # flagged receipts first


def attendees_export(con, v: Viewer, eid: int) -> tuple[sqlite3.Row, list[sqlite3.Row]]:
    """The event and its people for the CSV (Head+, the host's own team, not staff from Admin). No @username or email:
    those go one person at a time through `attendee_contact` (capped, block-aware); the student ID stays, staff match
    people by it. Every export of personal data goes to the audit log."""
    need_student(v)
    if v.staff_org:
        raise ApiError("forbidden")
    e = _staff_event(con, v, eid, "events")
    core.export_attempt(con, v)
    # the phone only where this event asked for it (else one club's ask reaches every club's list)
    found = rows(con, """SELECT COALESCE(s.last_name, u.tg_last_name) AS last_name, COALESCE(s.first_name, u.tg_first_name) AS first_name, s.middle_name, s.last_lat, s.first_lat, s.middle_lat, s.student_id, s.course, s.school,
            CASE WHEN e.needs_phone AND r.phone_shared THEN s.phone END AS phone,
            r.status, r.created_at, r.checked_in_at, r.walk_in, r.checkin_manual, r.answers
        FROM registrations r JOIN users u ON u.id = r.user_id LEFT JOIN students s ON s.user_id = u.id
        JOIN events e ON e.id = r.event_id
        WHERE r.event_id = ? AND r.status != 'cancelled' AND (s.user_id IS NOT NULL OR e.guest_list AND u.tg_id > 0 AND r.status = 'going')
        ORDER BY last_name, first_name""", eid)
    log_action(con, v.id, "attendees_export", f"event:{eid}", json.dumps({"rows": len(found)}))
    return e, found


REVEALS_A_DAY, REVEAL_AFTER = 40, 7 * 86400
ASK_DELAY = 90  # Delay delivery so bot workers have time to pick up the notification template during a deploy.
_REACH = ("attendee_contact", "attendee_ask")  # the audit log's lines for both, counted together against the cap


def _reach(con, v: Viewer, eid: int, uid: int) -> tuple[sqlite3.Row, bool, str, str]:
    """An organizer reaching one attendee (inside the caller's tx): the host club's own organizer (the receipts' right;
    not a co-host, not staff from Admin), the person holds a seat on this event (a ticket, or a hold waiting on its
    receipt), the event published (not a draft, not cancelled), up to a week after the end. (the attendee's users row,
    blocked either way, the audit target and data)."""
    if not v.student or v.staff_org:
        raise ApiError("forbidden")
    e = _staff_event(con, v, eid, "events")
    t = core.now()
    if e["status"] != "published" or e["hidden_at"] is not None or end_of(e) + REVEAL_AFTER < t:  # hidden by moderation: as the bot's check
        raise ApiError("closed")
    u = one(con, """SELECT u.id, u.tg_username FROM registrations r JOIN users u ON u.id = r.user_id WHERE r.event_id = ? AND r.user_id = ?
        AND (r.status = 'going' OR r.status = 'hold' AND r.hold_until >= ?)""", eid, uid, t)
    if uid == v.id or not u:
        raise ApiError("not_found")
    blocked = bool(one(con, "SELECT 1 FROM blocks WHERE (user_id = ? AND blocked_id = ?) OR (user_id = ? AND blocked_id = ?)", uid, v.id, v.id, uid))
    return u, blocked, f"user:{uid}", json.dumps({"event": eid})


def _asked(con, target: str, data: str) -> bool:
    """Any of the event's organizers already asked this person to write (one ask per person and event, whoever asks)."""
    return bool(one(con, "SELECT 1 FROM audit_log WHERE action = 'attendee_ask' AND target = ? AND data = ?", target, data))


def _count(con, v: Viewer, action: str, target: str, data: str) -> None:
    """One line of the audit log, within the 40 a day (both kinds together)."""
    if one(con, f"SELECT COUNT(*) FROM audit_log WHERE action IN {_REACH} AND actor_id = ? AND at > ?", v.id, core.now() - 86400)[0] >= REVEALS_A_DAY:
        raise ApiError("rate_limited")
    log_action(con, v.id, action, target, data)


def attendee_contact(con, v: Viewer, eid: int, uid: int) -> dict:
    """"Write in Telegram" on an attendee's row: one person's @username, asked for one at a time (never in the list).
    Each reveal is in the audit log, 40 a day per organizer (the same person and event again that day isn't counted
    twice). No username, or a block either way (never told apart): null, unlogged; asked: someone of the event's
    organizers already asked them to write."""
    with tx(con):  # the count and the new line in one write: two taps at once never pass the cap together
        u, blocked, target, data = _reach(con, v, eid, uid)
        if not u["tg_username"] or blocked:
            return {"username": None, "asked": _asked(con, target, data)}
        if not one(con, "SELECT 1 FROM audit_log WHERE action = 'attendee_contact' AND actor_id = ? AND target = ? AND data = ? AND at > ?",
                   v.id, target, data, core.now() - 86400):
            _count(con, v, "attendee_contact", target, data)
    return {"username": u["tg_username"]}


def attendee_ask(con, v: Viewer, eid: int, uid: int, nick: str | None) -> dict:
    """"Ask them to write to me", for someone the reveal gave no username: the bot sends them a template naming the
    event and the club, its button the organizer's own Telegram (he shows himself; nothing of theirs is shown). nick:
    his username as his signed session says now, kept with the message (the bot drops it if his changes). Once per
    person and event for the whole club, within the same 40 a day. A block either way goes exactly like a real ask on
    his side (the cap, the audit line, asked) and only the message stays unsent: a block never shows."""
    with tx(con):
        u, blocked, target, data = _reach(con, v, eid, uid)
        if not nick:
            raise ApiError("bad_input", "own_username")  # his button would have nowhere to go
        if u["tg_username"] and not blocked:
            raise ApiError("bad_input")  # they can be written to: no bot message in their chat for it
        if not _asked(con, target, data):
            _count(con, v, "attendee_ask", target, data)
            if not blocked:
                notify(con, uid, "org_ask", f"oa:{eid}:{v.id}", json.dumps({"nick": nick}), after=core.now() + ASK_DELAY)
    return {"asked": True}


# the other domains' and organizing's, imported last (as organizing.py does): each needs their names only
# when a function runs
from . import core  # noqa: E402
from .seats import end_of, notify  # noqa: E402
from .organizing import _staff_event  # noqa: E402
