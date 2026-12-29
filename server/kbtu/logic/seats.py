"""Events for students: the lists, registration and seats, receipts, volunteers, event chats, the channel, calendars.

This module is the map; each part lives in its own file beside it, and every name stays importable from here:
- seats.py         what the other domains share: who sees an event (_visible, school_ok, the Afisha's filter), _event,
                   ticket codes, notify and notify_staff, the waitlist (promote, sweep_holds), a member's guest seats
                   (joined), the reminder, the signed keys (ICS_KEY, REF_KEY: app.create sets them here)
- afisha.py        the Afisha's lists, upcoming and past, and one event's page
- volunteering.py  an event's volunteers
- evchats.py       an event's own Telegram group; the bot guarding join requests
- evchannel.py     the events channel's posts
- evcal.py         calendars: one event's .ics, my feed and its secret
- teamseats.py     a host club's member asking to come as a guest
- signup.py        signing up (its answers), stepping out, a seat removed, +N seats, saved events
- receipts.py      a Kaspi receipt in, its checks and flags, the organizer's review, a seat given by hand
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import sqlite3

from .. import db
from ..db import tx

from .core_people import first_year_free, free_taken
from .core import ApiError, HOLD, RANK, Viewer, _roles, at_least, can, STAFF_KINDS, deleting, end_of, one, role_in, rows, taken


def for_me(con, v: Viewer, e: sqlite3.Row, role: str | None) -> bool:
    """A team-only event's "For whom" includes me (a member): the whole team; a tag's people; the board (Head+). The
    club's Vice+ and whoever runs its events see every one (they needn't come)."""
    if not e["meeting_tag"] and not e["for_board"]:
        return True
    if at_least(role, "vice") or can(con, v, e["org_id"], "events") or e["for_board"] and at_least(role, "head"):
        return True
    return bool(e["meeting_tag"] and one(con, "SELECT 1 FROM member_tags WHERE tag_id = ? AND user_id = ?", e["meeting_tag"], v.id))  # ponytail: a query per tagged card, rare


def signup_open(e: sqlite3.Row) -> bool:
    """Its time lets one sign up or step out: before the start, or until the end with late sign-up on."""
    return e["starts_at"] > core.now() or bool(e["late_signup"]) and core.now() < end_of(e)


# "To calendar" on the ticket. The phone's browser fetches the file with no session, so the link is signed;
# app.create sets the key from TOKEN_KEY, the same in every worker process (this random one is for scripts).
ICS_KEY = secrets.token_bytes(32)


# "My link" to an event (ev_<id>_<code>): a code of its own, derived from the member's id, never their friend link's
# code (r_<link code> adds a friend at once); app.create sets the key from TOKEN_KEY, like ICS_KEY
REF_KEY = secrets.token_bytes(32)


def ev_ref(uid: int) -> str:
    return base64.b32encode(hmac.new(REF_KEY, f"evref:{uid}".encode(), hashlib.sha256).digest())[:10].decode()


def ics_sig(eid: int) -> str:
    return hmac.new(ICS_KEY, f"ics:{eid}".encode(), hashlib.sha256).hexdigest()[:32]


# ---------------------------------------------------------------- events

def school_ok(con, v: Viewer, e: sqlite3.Row) -> bool:
    """A school's own event (events.school, its slug) shows to that school's verified students, whoever runs it (the
    host's team, an accepted co-host's) and the admin acting from Admin. Not advertised to others, not access
    control: a student can change their school once (Settings); one signed up before keeps the event and the ticket."""
    if not e["school"] or v.staff_org == e["org_id"]:  # staff_org: the admin from Admin alone (app.viewer)
        return True
    if not v.student:  # someone with no KBTU account: only by a ticket the organizers' guest list gave them
        return bool(e["guest_list"] and one(con, "SELECT 1 FROM registrations WHERE event_id = ? AND user_id = ? AND status != 'cancelled'", e["id"], v.id))
    if role_in(con, v, e["org_id"]) \
            or one(con, """SELECT 1 FROM registrations WHERE event_id = ? AND user_id = ? AND status != 'cancelled'
                UNION ALL SELECT 1 FROM event_crew WHERE event_id = ? AND user_id = ?""", e["id"], v.id, e["id"], v.id):  # signed up, or its door helper
        return True
    s = one(con, "SELECT school FROM students WHERE user_id = ?", v.id)  # ponytail: a query per school card, rare
    from .account import school_slug  # account imports this module
    from .cohosts import ACCEPTED
    return school_slug(s["school"] if s else None) == e["school"] \
        or bool(one(con, ACCEPTED + " AND x.org_id IN (SELECT org_id FROM org_members WHERE user_id = ?)", e["id"], v.id))  # a co-host's team


def _school_unset(con, v: Viewer) -> bool:
    """A verified student whose school isn't known (empty, or no KBTU school): the refusal says to set it in Settings."""
    from .account import school_slug  # account imports this module
    s = one(con, "SELECT school FROM students WHERE user_id = ?", v.id) if v.student else None
    return bool(s) and school_slug(s["school"]) is None


def sees_school(con, uid: int, e: sqlite3.Row) -> bool:
    """school_ok for someone who isn't the one asking: a friend invited, the bot's message to them (app.viewer's rule
    for a student: a verified row, not a hand-made one)."""
    return not e["school"] or school_ok(con, as_viewer(con, uid), e)


def as_viewer(con, uid: int) -> Viewer:
    u = one(con, "SELECT role, EXISTS (SELECT 1 FROM students WHERE user_id = users.id AND manual = 0) AS st FROM users WHERE id = ?", uid)
    return Viewer(uid, u["role"], bool(u["st"]))


def sees(con, uid: int, e: sqlite3.Row) -> bool:
    """_visible for someone who isn't the one asking: a queued message about the event goes only to whoever may open it now."""
    return _visible(con, as_viewer(con, uid), e)


def _visible(con, v: Viewer, e: sqlite3.Row, roles: dict[int, str] | None = None, hidden: set[int] | None = None,
             school: bool = True, school_events: set[int] | None = None) -> bool:
    """Drafts and hidden events only for the organizing team (and the admin); team-only events for members; a school's
    own event for its students (school_ok). `roles` (_roles()) and `hidden` (_hidden_orgs()): read once when checking
    a list."""
    if (e["org_id"] in hidden) if hidden is not None else one(con, "SELECT 1 FROM orgs WHERE id = ? AND status = 'hidden'", e["org_id"]):
        return False  # a club the admin hid: its events are gone for everyone
    roles = _roles(con, v) if roles is None else roles
    team = at_least(roles.get(e["org_id"]), "member")
    if school and e["school"] and not team:
        if not (school_ok(con, v, e) if school_events is None else e["id"] in school_events):
            return False
    if e["status"] == "draft" or e["hidden_at"]:
        # the admin's delete hides it (hidden_at) from its team and the admin too; read only for hidden rows, so rare
        return (team or v.role == "admin") and not (e["hidden_at"] and deleting(con, e["id"]))
    if e["visibility"] == "members":
        return team and for_me(con, v, e, roles[e["org_id"]])
    if e["visibility"] == "leaders":
        return team or at_least(max(roles.values(), key=RANK.__getitem__, default=None), e["leaders_from"] or "president")
    return True


def visible_events(con, v: Viewer, found: list[sqlite3.Row]) -> list[sqlite3.Row]:
    """Read school, sign-ups, crew and co-host membership once for this viewer's list."""
    roles, hidden = _roles(con, v), _hidden_orgs(con)
    gated = [e for e in found if e["school"] and e["org_id"] not in roles and e["org_id"] not in hidden]
    school_events = {e["id"] for e in gated if e["org_id"] == v.staff_org}
    remaining = [e for e in gated if e["id"] not in school_events]
    if remaining and v.student:
        from .account import school_slug
        s = one(con, "SELECT school FROM students WHERE user_id = ?", v.id)
        slug = school_slug(s["school"] if s else None)
        school_events.update(e["id"] for e in remaining if e["school"] == slug)
        if any(e["school"] != slug for e in remaining):
            school_events.update(r[0] for r in rows(con, """SELECT event_id FROM registrations
                WHERE user_id = ? AND status != 'cancelled'
                UNION ALL SELECT event_id FROM event_crew WHERE user_id = ?
                UNION ALL SELECT x.event_id FROM event_cohosts x JOIN orgs o ON o.id = x.org_id
                    JOIN org_members m ON m.org_id = x.org_id
                    WHERE m.user_id = ? AND x.status = 'accepted' AND o.status = 'active'""", v.id, v.id, v.id))
    elif any(e["guest_list"] for e in remaining):  # school_ok's rule for a guest
        mine = {r[0] for r in rows(con, "SELECT event_id FROM registrations WHERE user_id = ? AND status != 'cancelled'", v.id)}
        school_events.update(e["id"] for e in remaining if e["guest_list"] and e["id"] in mine)
    return [e for e in found if _visible(con, v, e, roles, hidden, school_events=school_events)]


def _hidden_orgs(con) -> set[int]:
    return {r[0] for r in rows(con, "SELECT id FROM orgs WHERE status = 'hidden'")}


def sweep_holds(con, eid: int | None = None, *, wait: bool = True) -> None:
    """Expired holds give their seats back, and the waitlist moves (a worker does this too). The lock-free look first;
    under the lock again, so the GETs that saw the same expiry at once don't each promote() it.
    wait=False (a GET): a busy write lock is not waited for; the worker's round or the next look sweeps."""
    expired_holds = "status = 'hold' AND hold_until < ?" + (" AND event_id = ?" if eid is not None else "")
    args = (eid,) if eid is not None else ()
    if not one(con, f"SELECT 1 FROM registrations WHERE {expired_holds}", core.now(), *args):
        return
    if not wait:
        db.maybe(con, sweep_holds, con, eid)
        return
    with tx(con):
        t = core.now()
        expired = rows(con, f"SELECT DISTINCT event_id FROM registrations WHERE {expired_holds}", t, *args)
        if not expired:
            return  # another request swept them meanwhile
        con.execute(f"UPDATE registrations SET status = 'cancelled', cancel_reason = 'hold_expired', updated_at = ? WHERE {expired_holds}", (t, t, *args))
        for r in expired:
            promote(con, one(con, "SELECT * FROM events WHERE id = ?", r[0]))


def afisha_ok(o: str) -> str:
    """SQL: the org `o` (its alias) puts its events on the general afisha by itself (no pre-moderation, so
    a student initiative's don't): an official club, a school, a council, KBTU's own office, or a student initiative at
    the path's top (orgs.top_at)."""
    return f"({o}.official = 1 OR {o}.kind != 'club' OR {o}.top_at IS NOT NULL)"


def on_afisha() -> str:
    """SQL: the event `e` (every caller's alias) is on the general afisha (no club asked) for the viewer (on_afisha_args): its
    host or an accepted, active co-host is afisha_ok, or it's mine whoever hosts it (my club's, signed up for, saved). The
    rest open on their club's page and by link. In the query, so a LIMIT counts only these."""
    e = "e"
    mine = "SELECT org_id FROM org_members WHERE user_id = ?"
    return f"""(EXISTS (SELECT 1 FROM orgs h WHERE h.id = {e}.org_id AND {afisha_ok('h')}) OR {e}.org_id IN ({mine})
        OR EXISTS (SELECT 1 FROM event_cohosts x JOIN orgs c ON c.id = x.org_id WHERE x.event_id = {e}.id AND x.status = 'accepted'
                   AND c.status = 'active' AND ({afisha_ok('c')} OR c.id IN ({mine})))
        OR {e}.id IN (SELECT event_id FROM registrations WHERE user_id = ? AND status != 'cancelled')
        OR {e}.id IN (SELECT event_id FROM saved_events WHERE user_id = ?))"""


def on_afisha_args(v: Viewer) -> list[int]:
    m = v.id if v.student else 0  # a guest's old rows don't count (_roles), but a ticket of theirs does: the phone keeps it for the door from this list
    return [m, m, v.id, m]


def _event(con, v: Viewer, eid: int) -> sqlite3.Row:
    e = one(con, "SELECT * FROM events WHERE id = ?", eid)
    if not e or not _visible(con, v, e):
        if e and e["school"] and _visible(con, v, e, school=False):
            raise ApiError("forbidden", "school", {"school": e["school"], **({"unset": True} if _school_unset(con, v) else {})})  # by its link: whose it is, nothing else
        raise ApiError("not_found")
    return e


def members_only(con, v: Viewer, eid: int) -> None:
    """A team-only event's page opened by its link by someone outside the club: whose it is, so they can join, and nothing
    of the event. Not for a draft, a cancelled or deleted one, a hidden or archived club: those stay not found."""
    e = one(con, "SELECT * FROM events WHERE id = ?", eid)
    if not e or e["visibility"] == "public" or e["status"] != "published" or e["hidden_at"] \
            or at_least(role_in(con, v, e["org_id"]), "member") or not _visible(con, v, {**dict(e), "visibility": "public"}):
        return
    o = one(con, "SELECT * FROM orgs WHERE id = ? AND status = 'active'", e["org_id"])
    if o:
        ref = core.org_ref(con, o)
        raise ApiError("forbidden", "members_only", {"club": {"id": ref["id"], "name": ref["name"], "logo": ref["logo"]}})


def _ticket_code(con, eid: int) -> str:
    """4 characters to read out and type at the door, no 0/O or 1/I/L, unique within the event (6 are
    long to type). ~20 bits is enough: only the event's door staff can check a code, and the scanner shows the holder's
    face. Stored as '<event id>-<code>', so the column's global UNIQUE is per-event uniqueness and the door finds a
    code by (event, code) alone; the API and the QR ('KBTU' + code, the smallest QR there is) carry the code."""
    while True:
        c = f"{eid}-" + "".join(secrets.choice("23456789ABCDEFGHJKMNPQRSTUVWXYZ") for _ in range(4))
        if not one(con, """SELECT 1 FROM registrations WHERE ticket_code = ?
                UNION ALL SELECT 1 FROM retired_tickets WHERE ticket_code = ?""", c, c):
            return c


def renew_cancelled_ticket(con, eid: int, r: sqlite3.Row) -> None:
    """A reissued seat starts with a fresh credential and no phone from the old seat. Whoever is in the hall stays in (a
    receipt rejected after they came in is the one way a seat ends then): they pay again from there."""
    if r["status"] == "cancelled":
        con.execute("INSERT INTO retired_tickets (ticket_code, event_id) SELECT ticket_code, event_id FROM registrations WHERE id = ?", (r["id"],))
        con.execute("UPDATE registrations SET ticket_code = ?, phone_shared = 0, walk_in = 0 WHERE id = ?", (_ticket_code(con, eid), r["id"]))
        con.execute("DELETE FROM reg_age WHERE registration_id = ?", (r["id"],))


def notify(con, uid: int, kind: str, ref: str, payload: str = "{}", after: int | None = None) -> None:
    """Queue a bot message. (user, kind, ref) is unique, so a repeat is a no-op."""
    con.execute("INSERT OR IGNORE INTO bot_outbox (user_id, kind, ref, payload, send_after) VALUES (?, ?, ?, ?, ?)",
                (uid, kind, ref, payload, after or core.now()))


def notify_many(con, kind: str, ref: str, select: str, *args, payload: str = "{}", after: int | None = None) -> None:
    """notify() for every user_id the SELECT returns, in one statement: a fan-out holds the write lock once, not per person."""
    con.execute(f"INSERT OR IGNORE INTO bot_outbox (user_id, kind, ref, payload, send_after) SELECT user_id, ?, ?, ?, ? FROM ({select})",
                (kind, ref, payload, after or core.now(), *args))


def as_was(con, eid: int, **more) -> str:
    """The payload of a notice that a seat, a receipt or a co-hosted event is lost: the event as it is now, so no later
    edit, take-down or delete rewords the notice or silences it."""
    e = dict(one(con, """SELECT e.title, e.i18n, e.starts_at, e.place, iif(e.online IS NULL, NULL, 1) AS online, o.name AS org_name
        FROM events e JOIN orgs o ON o.id = e.org_id WHERE e.id = ?""", eid))
    e["i18n"] = json.dumps({k: {"title": (t or {}).get("title")} for k, t in json.loads(e["i18n"] or "{}").items()}, ensure_ascii=False)
    return json.dumps({"event": e, **more}, ensure_ascii=False)


def notify_staff(con, uids, kind: str, ref: str) -> None:
    """A staff work item to those of `uids` who haven't muted it. None of them the bot can write to (muted all, or no
    DMs: the Postman skips those), the owner gets it too (his own mute aside): nothing waits unheard."""
    uids = list(uids)
    if not uids:
        return
    muted = {r[0] for r in rows(con, "SELECT user_id FROM staff_mutes WHERE kind = ?", STAFF_KINDS[kind])}
    to = [u for u in uids if u not in muted]
    if not to or not one(con, f"SELECT 1 FROM users WHERE id IN ({','.join('?' * len(to))}) AND can_dm = 1 AND banned_at IS NULL AND tg_id > 0", *to):
        to += [r[0] for r in rows(con, "SELECT id FROM users WHERE is_founder = 1 AND role = 'admin' AND tg_id > 0") if r[0] not in to]
    for uid in to:
        notify(con, uid, kind, ref)


def promote(con, e: sqlite3.Row) -> None:
    """Free seats go to the waitlist in order: going, or a 30-min hold for paid events; a 1st-year student
    takes one of a paid event's free seats while any are left. Past the unreviewed receipts' cap (as at sign-up) no
    paid hold is handed out: those stay on the waitlist in their place."""
    if e["guest_list"] or e["status"] != "published" or end_of(e) <= core.now():
        return  # a cancelled or finished event hands out no seats (a hold to pay for nothing)
    if one(con, "SELECT 1 FROM santa_events WHERE event_id = ? AND drawn_at IS NOT NULL", e["id"]):
        return  # Secret Santa is drawn: nobody new comes in, they would have no Santa (santa.py)
    places = -1 if e["seats"] is None else max(0, e["seats"] - taken(con, e["id"]))
    if not places:
        return
    capped = bool(e["price"]) and _unchecked(con, e["id"]) >= max(UNCHECKED_CAP, (e["seats"] or 0) // 4)
    # capped, a skipped paid hold leaves its seat to the next in line (a free first-year one), so no LIMIT then
    waiting = rows(con, """SELECT id, user_id FROM registrations WHERE event_id = ? AND status = 'waitlist'
        ORDER BY waitlisted_at, id LIMIT ?""", e["id"], -1 if capped else places)
    free_left = max(0, e["free_first"] - free_taken(con, e["id"])) if waiting and e["price"] and e["free_first"] else 0
    t = core.now()  # one moment: the hold's created_at is its seat_hold message's ref (outbox)
    for nxt in waiting:
        if not places:
            break
        free = free_left > 0 and first_year_free(con, nxt["user_id"])
        pay = bool(e["price"]) and not free
        if pay and capped:
            continue
        places -= 1
        free_left -= int(free)
        if pay:
            con.execute("UPDATE registrations SET status = 'hold', hold_until = ?, waitlisted_at = NULL, created_at = ?, updated_at = ? WHERE id = ?",
                        (min(t + HOLD, end_of(e)), t, t, nxt["id"]))
        else:
            con.execute("UPDATE registrations SET status = 'going', free = ?, waitlisted_at = NULL, updated_at = ? WHERE id = ?",
                        (int(bool(e["price"])), core.now(), nxt["id"]))
            _remind(con, nxt["user_id"], e)
        notify(con, nxt["user_id"], "seat_hold" if pay else "seat_free", f"event:{e['id']}:{t}")  # a hold: pay within 30 min; each promotion its own


# a host club's member's guest seat at its own upcoming public event: a free event's, or a waitlist place anywhere (a
# paid seat or hold stays to preserve payments, and a check-in stays as an attendance record).
# A President's or a Vice's seat stays, and so does a member's whom one of them let in (team_ask).
# ponytail: clubs whose own people sign up to its events like anyone (CyberSport's members play its
# cups); a per-club switch in Admin if more clubs want it
GUESTS_OK = frozenset({"cybersportkbtu"})


TEAM_SEATS = """SELECT e.* FROM registrations r JOIN events e ON e.id = r.event_id WHERE r.user_id = ? AND e.org_id = ?
    AND e.status = 'published' AND e.visibility = 'public' AND e.team_max IS NULL AND e.online IS NULL AND e.starts_at > ? AND e.guest_list = 0
    AND (SELECT slug FROM orgs WHERE id = e.org_id) NOT IN ({}) AND r.checked_in_at IS NULL
    AND (r.status = 'waitlist' OR r.status IN ('going', 'hold') AND e.price IS NULL)
    AND NOT EXISTS (SELECT 1 FROM team_asks a WHERE a.event_id = e.id AND a.user_id = r.user_id AND a.status = 'yes')
    AND NOT EXISTS (SELECT 1 FROM org_members m WHERE m.org_id = e.org_id AND m.user_id = r.user_id AND m.role IN ('president', 'vice'))""".format(", ".join(f"'{x}'" for x in sorted(GUESTS_OK)))


def joined(con, oid: int, uid: int) -> None:
    """Someone is now in club oid (any path that adds a member, inside its transaction): their guest seats at its own
    upcoming events go back ('removed', no message: they're the team) and the waitlist moves into them."""
    for e in rows(con, TEAM_SEATS, uid, oid, core.now()):
        _seat_out(con, one(con, "SELECT * FROM registrations WHERE event_id = ? AND user_id = ?", e["id"], uid), "removed", captain=False)
        promote(con, e)


def _remind(con, uid: int, e: sqlite3.Row) -> None:
    """The 2-hour reminder, unless the person turned it off; ref carries the start, so a moved event re-arms it."""
    if one(con, "SELECT n_remind FROM users WHERE id = ?", uid)[0] and e["starts_at"] - 7200 > core.now():
        notify(con, uid, "remind_2h", f"event:{e['id']}:{e['starts_at']}", after=e["starts_at"] - 7200)


# the other domains', imported last: they import this one too, and each needs the other's names only
# when a function runs
from . import core  # noqa: E402
# the parts split out of this module (the map above), re-exported: `from .seats import X` keeps working
from .afisha import events, OF_ORG, CANCELLED_SHOWN, PAST_DAYS, past_events, event  # noqa: E402,F401
from .volunteering import _volunteers_view, volunteer_apply, volunteer_leave, volunteers_list, volunteer_decide  # noqa: E402,F401
from .evchats import _chat_ok, chat_start, chat_set, chat_claim, chat_join, guard_join, GUARD_TTL, guard_token, guard_read  # noqa: E402,F401
from .evchannel import channel_due, _unpost, channel_gone, channel_discussion  # noqa: E402,F401
from .evcal import _ics_text, _fold, title_in, _vevent, _calendar, event_ics, cal_token, reset_cal_token, calendar_owner, cal_feed  # noqa: E402,F401
from .teamseats import team_guest, team_ask, team_unask, _team_decider, team_asks, team_decide  # noqa: E402,F401
from .signup import ANSWER_MAX, _answers, register, add_seats, unregister, _seat_out, remove_seats, set_saved  # noqa: E402,F401
from .receipts import (RECEIPT_TRIES, receipt_open, _receipt_slot, add_receipt, _receipt_flags, AUDIT, SPOT, PARTIAL, RESENT,  # noqa: E402,F401
    UNCHECKED_CAP, _unchecked, _audit, _same_minute, _receipt_clean, receipt_path, REJECT_WHY, review_receipt, seat_by_hand)
