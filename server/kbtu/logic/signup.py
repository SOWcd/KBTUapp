"""Signing up and stepping out: the sign-up's answers, a seat taken, cancelled or removed, +N seats, saved events
(seats.py is the map)."""
from __future__ import annotations

import hmac
import json
import sqlite3

from ..db import tx

from .core import ApiError, HOLD, Viewer, _free_seat, card, full, log_action, need_student, one, rows, taken


ANSWER_MAX = 200  # one answer to an event's question at sign-up


def _answers(e: sqlite3.Row, given: object) -> str | None:
    """The answers to an event's questions, one per question in order, each {q: the question's words as the form showed
    them, a: the answer}: a question changed since the form loaded refuses the lot (the app reloads it), a required one
    not empty, a choice one of its options, text up to 200. Kept with each question's words."""
    qs = json.loads(e["questions"]) if e["questions"] else []
    if not qs:
        return None
    if not isinstance(given, list) or len(given) != len(qs):
        raise ApiError("conflict", "answers")  # one added or removed since the form loaded
    out = []
    for q, x in zip(qs, given):
        if not isinstance(x, dict) or x.get("q") != q["label"] or not isinstance(x.get("a", ""), (str, type(None))):
            raise ApiError("conflict", "answers")
        a = " ".join((x.get("a") or "").split())
        if q["required"] and not a or len(a) > ANSWER_MAX or q["kind"] == "choice" and a and a not in q["options"]:
            raise ApiError("bad_input", "answers")
        if a:
            out.append({"q": q["label"], "a": a})
    return json.dumps(out, ensure_ascii=False)


def register(con, v: Viewer, eid: int, ref: object = None, phone: object = None, answers: object = None, wish: object = None,
             agrees: bool = False) -> dict:
    """phone: typed in the sign-up when the event asks for it and none is kept yet; it's kept (Settings shows it).
    ref: the "My link" code (seats.ev_ref) of the club member whose link they came by (ev_<id>_<code>): the member gets
    the credit, the organizers see it in "Who brought".
    agrees: this tap carries the teams consent (evteams.signup); a team event's ticket or hold needs it or an earlier one."""
    need_student(v)
    sweep_holds(con)
    with tx(con):  # count and insert under one write lock: the last seat goes to one person
        e = _event(con, v, eid)
        if e["status"] == "draft":
            raise ApiError("not_found")
        if e["guest_list"]:
            raise ApiError("guest_list")
        if e["status"] == "cancelled" or not signup_open(e):
            raise ApiError("closed")
        if e["reg_until"] and e["reg_until"] <= core.now():
            raise ApiError("closed", "deadline")
        if e["external_url"] or e["guest_host"]:  # signed up for elsewhere
            raise ApiError("bad_input")
        r = one(con, "SELECT * FROM registrations WHERE event_id = ? AND user_id = ?", eid, v.id)
        if r and r["status"] in ("going", "hold", "waitlist"):
            return card(con, v, e)
        if e["visibility"] == "public" and team_guest(con, e, v.id) is False:
            raise ApiError("forbidden", "team")  # the host club's own people run it, never its guests; co-hosts' may
        if e["needs_phone"] and phone is not None:
            if not (phone := kz_phone(phone)):
                raise ApiError("bad_input", "phone")
            con.execute("UPDATE students SET phone = ? WHERE user_id = ?", (phone, v.id))
        elif e["needs_phone"] and not one(con, "SELECT phone FROM students WHERE user_id = ?", v.id)[0]:
            raise ApiError("bad_input", "phone")  # the app asks for it and sends it with the same tap
        given = _answers(e, answers)  # the app asks the event's questions first and sends them with the same tap
        santa.wish(con, eid, v.id, wish)  # Secret Santa: the wishlist with the same tap, kept apart from the answers
        # someone waiting means full: a seat left empty while paid holds wait out the receipts' cap (promote) is theirs
        # (a receipt rejected after they came in: the seat they are in is still counted, core.taken, and is theirs before anyone waiting)
        is_full = e["seats"] is not None and not (r and r["checked_in_at"]) and (taken(con, eid) >= e["seats"] or bool(one(
            con, "SELECT 1 FROM registrations WHERE event_id = ? AND status = 'waitlist'", eid)))
        free = not is_full and _free_seat(con, e, v.id)
        status = "waitlist" if is_full else "hold" if e["price"] and not free else "going"
        if status == "hold" and _unchecked(con, eid) >= max(UNCHECKED_CAP, (e["seats"] or 0) // 4):
            raise ApiError("rate_limited", "unchecked")  # before anyone pays: the organizer catches up on receipts first
        if e["team_max"] is not None and status != "waitlist" and not agrees and not evteams.consented(con, v.id):
            raise ApiError("forbidden", "team_consent")  # the app asks first and sends the line it showed
        core.rate_attempt(con, v.id, "event_registration", 16)  # rejoining spends a slot; cancellation always works
        hold = min(core.now() + HOLD, end_of(e)) if status == "hold" else None
        wait = core.now() if status == "waitlist" else None
        if r:
            renew_cancelled_ticket(con, eid, r)
            # signing up again starts a new seat: created_at is its start, so receipts from before it (a removal, a
            # self-cancel) don't count for it (organizing.flagged, the attendee list, the card)
            con.execute("""UPDATE registrations SET status = ?, cancel_reason = NULL, hold_until = ?, waitlisted_at = ?, free = ?, note = NULL, answers = ?, team_want = NULL, updated_at = ?,
                created_at = ?, phone_shared = ? WHERE id = ?""", (status, hold, wait, int(free), given, core.now(), core.now(), bool(e["needs_phone"]), r["id"]))
        else:
            # someone already in keeps whoever was first (this branch is new rows only); never myself
            # ponytail: one HMAC per member of the club; a stored code if a club ever has thousands
            inviter = next((m["user_id"] for m in rows(con, "SELECT user_id FROM org_members WHERE org_id = ? AND user_id != ?", e["org_id"], v.id)
                            if hmac.compare_digest(ev_ref(m["user_id"]), ref)), None) if isinstance(ref, str) and ref.isascii() else None
            if inviter is None:  # "Bring a friend": the first friend who asked gets the credit ("Life of the party")
                first = one(con, "SELECT from_id FROM friend_invites WHERE event_id = ? AND to_id = ? ORDER BY created_at LIMIT 1", eid, v.id)
                inviter = first["from_id"] if first else None
            con.execute("""INSERT INTO registrations (event_id, user_id, status, ticket_code, hold_until, waitlisted_at, invited_by, free, answers, created_at, updated_at, phone_shared)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", (eid, v.id, status, _ticket_code(con, eid), hold, wait, inviter, int(free), given, core.now(), core.now(), bool(e["needs_phone"])))
        if status == "going":
            _remind(con, v.id, e)
    return card(con, v, e)


def add_seats(con, v: Viewer, eid: int, n: object) -> dict:
    """"+N seats", the club's Head+: the waitlist moves into them at once, in order."""
    if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= 500:
        raise ApiError("bad_input")
    with tx(con):
        e = _staff_event(con, v, eid, "events")
        if e["status"] != "published" or e["seats"] is None or e["starts_at"] <= core.now():
            raise ApiError("closed")
        evteams.settings_ok(con, {"seats": e["seats"] + n}, e)  # a paid team event's cap x max holds here too
        con.execute("UPDATE events SET seats = seats + ?, updated_at = ? WHERE id = ?", (n, core.now(), eid))
        promote(con, one(con, "SELECT * FROM events WHERE id = ?", eid))
    return full(con, v, one(con, "SELECT * FROM events WHERE id = ?", eid))


def unregister(con, v: Viewer, eid: int, expected: str | None = None) -> dict:
    need_student(v)
    if expected not in (None, "going", "hold", "waitlist", "cancelled"):
        raise ApiError("bad_input")
    with tx(con):
        e = _event(con, v, eid)
        r = one(con, "SELECT * FROM registrations WHERE event_id = ? AND user_id = ?", eid, v.id)
        if not r:
            raise ApiError("not_found")
        if expected is not None and r["status"] not in (expected, "cancelled"):
            raise ApiError("conflict", "changed")
        if r["checked_in_at"]:  # in the room already (a late-sign-up event): the seat stays, as remove_seats keeps it
            raise ApiError("conflict", "checked_in")
        if not signup_open(e):
            raise ApiError("closed")
        if r["status"] != "cancelled" and _seat_out(con, r, "self"):  # a stale second cancel keeps why it ended
            promote(con, e)
    return card(con, v, e)


def _seat_out(con, r: sqlite3.Row, why: str, captain: bool = True) -> bool:
    """A seat ends (a self-cancel, the organizer's removal): out of its team (migration 161's trigger; the captain hears
    it unless the whole team goes), the 2-hour reminder unsent. Receipts stay as they are (refunds happen outside the
    app, the duplicate check keeps knowing the file). True when a seat was freed: the caller promotes the waitlist."""
    if captain:
        evteams.left(con, r["event_id"], r["user_id"])
    con.execute("""UPDATE registrations SET status = 'cancelled', cancel_reason = ?, hold_until = NULL, waitlisted_at = NULL, updated_at = ?
        WHERE id = ?""", (why, core.now(), r["id"]))
    # a running roll call's row of the seat (roll._seed), its hand mark with it (the table's trigger): a scan later is on no row
    con.execute("""UPDATE qr_marks SET list_key = NULL WHERE user_id = ? AND list_key IN (SELECT door_key FROM qr_expected WHERE email = ?)
        AND session_id IN (SELECT id FROM qr_sessions WHERE roll_event_id = ? AND ended_at IS NULL)""", (r["user_id"], f"#u{r['user_id']}", r["event_id"]))
    if r["checked_in_at"]:  # in by this seat, on a pasted name too (roll.came)
        from .. import roll  # imports logic: here, not at the top
        roll.seatless(con, r["event_id"], r["user_id"])
    con.execute("""DELETE FROM qr_expected WHERE email = ? AND session_id IN (SELECT id FROM qr_sessions WHERE roll_event_id = ? AND ended_at IS NULL)""",
                (f"#u{r['user_id']}", r["event_id"]))
    con.execute("DELETE FROM bot_outbox WHERE user_id = ? AND kind = 'remind_2h' AND ref LIKE ? AND sent_at IS NULL", (r["user_id"], f"event:{r['event_id']}:%"))
    return r["status"] in ("going", "hold")


def remove_seats(con, v: Viewer, eid: int, uid: int | None = None, team: int | None = None, people: object = None) -> None:
    """The organizer (the "events" right, not a co-host) takes one person, or a whole team, off the event before it
    starts: each seat ends as a self-cancel does (cancel_reason 'removed'), the waitlist moves in, each hears the bot's
    template, the audit log keeps who removed whom. A paid seat's receipts stay (the refund is the club's, by hand); a
    removed person may sign up again like anyone, and an old receipt sent again is flagged a duplicate. Someone already
    checked in is refused: they came, and the door's record stays. A team goes only as the roster the organizer
    confirmed (people: its user ids): a player who joined since, or a team id reused, is `changed` and nothing moves.
    The app's admin from Admin (STAFF_RIGHTS: never money) removes on a free event only."""
    with tx(con):
        e = _staff_event(con, v, eid, "events")
        if team is not None and not (isinstance(people, list) and people and all(type(x) is int for x in people)):
            raise ApiError("bad_input")
        if e["price"] and v.staff_org == e["org_id"] and not v.lent_full and not (v.student and "events" in core.rights_of(con, v.id, e["org_id"])):
            raise ApiError("forbidden", "staff")  # a paid seat is money: the club's own, or the creator's as its President
        if e["status"] != "published" or e["starts_at"] <= core.now():
            raise ApiError("closed")
        name = None
        if team is not None:
            uids = [x[0] for x in rows(con, "SELECT user_id FROM event_team_members WHERE team_id = ? AND event_id = ?", team, eid)]
            if uids and set(uids) != set(people):
                raise ApiError("conflict", "changed")
            name = (one(con, "SELECT name FROM event_teams WHERE id = ?", team) or [None])[0]
        else:
            uids = [uid]
        regs = [one(con, "SELECT * FROM registrations WHERE event_id = ? AND user_id = ? AND status IN ('going', 'hold', 'waitlist')", eid, u) for u in uids]
        if not regs or None in regs:
            raise ApiError("not_found")
        if any(r["checked_in_at"] for r in regs):
            raise ApiError("conflict", "checked_in")
        freed = False
        for r in regs:
            freed = _seat_out(con, r, "removed", captain=team is None) or freed
            notify(con, r["user_id"], "seat_removed", f"event:{eid}:{core.now()}", as_was(con, eid))
            log_action(con, v.id, "seat_remove", f"registration:{r['id']}",
                       json.dumps({"event": eid, "user": r["user_id"], "was": r["status"], "team": team, "teamName": name}, ensure_ascii=False))
        if freed:
            promote(con, e)


def set_saved(con, v: Viewer, eid: int, on: bool) -> None:
    with tx(con):
        need_student(v)
        _event(con, v, eid)
        if on:
            con.execute("INSERT OR IGNORE INTO saved_events (user_id, event_id, created_at) VALUES (?, ?, ?)", (v.id, eid, core.now()))
        else:
            con.execute("DELETE FROM saved_events WHERE user_id = ? AND event_id = ?", (v.id, eid))


# the other domains' and organizing's, imported last (as seats.py does): each needs their names only
# when a function runs
from . import core, evteams, santa  # noqa: E402
from .organizing import _staff_event, kz_phone  # noqa: E402
from .seats import as_was, end_of, signup_open, ev_ref, sweep_holds, _event, _ticket_code, renew_cancelled_ticket, notify, promote, _remind  # noqa: E402
from .teamseats import team_guest  # noqa: E402
from .receipts import UNCHECKED_CAP, _unchecked  # noqa: E402
