"""The door: the scanner (a ticket or a badge QR), the big screen's counted scan, a walk-in's seat, a flagged receipt,
the door opened early and the round that tells the guests (organizing.py is the map)."""
from __future__ import annotations

import json
import re
import sqlite3

from ..db import tx

from .core import ApiError, DOOR_EARLY, DOOR_LATE, door_shut, PERSON, PROFILE_QR, Viewer, _door_ref, can, full, log_action, one, role_in, rows, taken


def _walk_in(con, e: sqlite3.Row, uid: int, code: str, t: int, walk: bool = True) -> sqlite3.Row | str:
    """A badge QR at the door: someone who forgot to register, or was just passing by, comes in.
    A ticket they hold is checked in as usual; a free event registers them on the spot (walk_in); a paid one
    needs a ticket."""
    if e["status"] != "published":
        return "closed"
    if not one(con, "SELECT 1 FROM users u JOIN students s ON s.user_id = u.id WHERE u.id = ? AND u.qr_code = ? AND s.manual = 0 AND u.banned_at IS NULL", uid, code):
        return "not_found"
    r = one(con, "SELECT * FROM registrations WHERE event_id = ? AND user_id = ?", e["id"], uid)
    if r and r["status"] == "going":
        return r
    if e["guest_list"]:
        raise ApiError("guest_list")
    if not _visible(con, Viewer(uid, "user", True), e):
        return "not_found"
    if not walk:
        return "cancelled" if r else "not_found"
    if e["price"]:
        return "paid"
    if e["visibility"] == "leaders" and not one(con, "SELECT 1 FROM orgs WHERE id = ? AND slug = 'dmp'", e["org_id"]):
        return "not_found"
    if r and r["cancel_reason"] == "removed" and r["status"] == "cancelled":
        return "cancelled"  # the organizers took them off: back only by signing up again
    return _walk_in_seat(con, e, uid, r, t) or "closed"


def _walk_in_seat(con, e: sqlite3.Row, uid: int, r: sqlite3.Row | None, t: int) -> sqlite3.Row | None:
    """A walk-in's seat, under the caller's write lock: honor existing seats and the queue first."""
    eid = e["id"]
    if r and r["status"] == "hold":
        return None
    if one(con, "SELECT 1 FROM registrations WHERE event_id = ? AND status = 'waitlist'", eid):
        promote(con, e)
        if r and r["status"] == "waitlist":
            r = one(con, "SELECT * FROM registrations WHERE id = ?", r["id"])
            if r["status"] == "going":
                return r
        if one(con, "SELECT 1 FROM registrations WHERE event_id = ? AND status = 'waitlist'", eid):
            return None
    if e["seats"] is not None and taken(con, eid) >= e["seats"]:
        return None
    if r:
        renew_cancelled_ticket(con, eid, r)
        con.execute("UPDATE registrations SET status = 'going', cancel_reason = NULL, hold_until = NULL, waitlisted_at = NULL, walk_in = 1, updated_at = ? WHERE id = ?",
                    (t, r["id"]))
    else:
        con.execute("INSERT INTO registrations (event_id, user_id, status, ticket_code, walk_in, created_at, updated_at) VALUES (?, ?, 'going', ?, 1, ?, ?)",
                    (eid, uid, _ticket_code(con, eid), t, t))
    return one(con, "SELECT * FROM registrations WHERE event_id = ? AND user_id = ?", eid, uid)


def _admission_shut(con, e: sqlite3.Row, t: int) -> str | None:
    if e["status"] != "published" or e["hidden_at"] is not None or e["guest_host"] or one(
            con, "SELECT 1 FROM orgs WHERE id = ? AND status = 'hidden'", e["org_id"]):
        return "closed"
    return door_shut(e, t)


def _audience_ok(con, e, uid: int) -> bool:
    # Public guest tickets may belong to someone without a university account.
    return e["visibility"] == "public" and (not e["school"] or e["guest_list"]) or _visible(con, Viewer(uid, "user", bool(one(
        con, "SELECT 1 FROM students WHERE user_id = ? AND manual = 0", uid))), e)


def screen_came(con, eid: int, uid: int, t: int, physical: bool = True) -> dict:
    """A counted scan of an event's big-screen QR (checkin.py): that person came, as the door scanner would say. A ticket
    they hold is checked in; a free public event registers them on the spot (walk_in); a paid one needs a ticket and a
    team-only one counts its members only, a leaders' meeting only those already on its list, except the DMP office's: whoever is invited comes in, and someone in the hall who isn't
    counts by the scan alone (no registration: it would hand them the event). Only within the door's window (as the scanner): a session started days off counts no one,
    nor does a hidden or a partner's event. Duplicate and flagged tickets are reported to the door."""
    e = one(con, "SELECT * FROM events WHERE id = ?", eid)
    if not e or e["age_check"] or _admission_shut(con, e, t):
        return {"done": False}
    r = one(con, "SELECT * FROM registrations WHERE event_id = ? AND user_id = ?", eid, uid)
    if not r or r["status"] != "going":
        if e["guest_list"]:
            return {"done": False}
        dmp = e["visibility"] == "leaders" and one(con, "SELECT 1 FROM orgs WHERE id = ? AND slug = 'dmp'", e["org_id"])
        if not _visible(con, Viewer(uid, "user", True), e):
            return {"done": bool(dmp)}  # DMP may count the scan alone, without granting a seat or revealing the event
        if r and r["status"] == "cancelled" and r["cancel_reason"] == "removed":
            return {"done": False}  # the organizers took them off: back only by signing up again
        if e["price"] or e["visibility"] == "leaders" and not dmp:
            return {"done": False}
        r = _walk_in_seat(con, e, uid, r, t)
    elif not _audience_ok(con, e, uid):
        return {"done": False}
    if not r:
        return {"done": False}
    if r["checked_in_at"] is not None:
        if physical and r["checkin_manual"]:
            con.execute("UPDATE registrations SET checkin_manual = 0 WHERE id = ?", (r["id"],))
        return {"done": False, "already": r["checked_in_at"]}
    if not e["guest_list"] and e["price"] and flagged(con, r["id"]):
        return {"done": False, "flagged": True}
    _came(con, e, uid, lambda: con.execute("UPDATE registrations SET checked_in_at = ?, updated_at = ? WHERE id = ?", (t, t, r["id"])))
    return {"done": True}


def checkin(con, v: Viewer, eid: int, raw: str, admit: bool = False) -> dict:
    """The door scanner: a ticket (KBTU<code>) or a badge QR. Says how late they are, for the organizer. A
    flagged receipt stops before anything is recorded (_held); `admit`: the organizer looked and lets them in."""
    with tx(con):
        e = _door_ok(con, v, _staff_event(con, v, eid, "door", cohost=True, helper=("scan", "door")))
        t = core.now()
        if shut := _admission_shut(con, e, t):
            return {"result": shut}
        badge = PROFILE_QR.search(str(raw))
        if badge:  # a scanner-only helper lets in who is going, never registers anyone
            r = _walk_in(con, e, int(badge[1]), badge[2], t, walk=can(con, v, e["org_id"], "door") or co_runs(con, v, eid) or crew_kind(con, v, e) != "scan")
            if isinstance(r, str):
                return {"result": r}
        else:
            misses = one(con, "SELECT misses, last_at FROM door_misses WHERE event_id = ? AND user_id = ?", eid, v.id)
            recent = misses and misses["last_at"] > t - 60
            if recent and misses["misses"] >= 5:
                raise ApiError("rate_limited")
            c = re.sub(r"[\s-]+", "", str(raw)).upper()  # typed as "k7 m2", or the QR's KBTU<code> (KBTU-<code> on older tickets)
            # a code means something only within its event (seats._ticket_code): another event's is simply not found
            r = one(con, "SELECT * FROM registrations WHERE ticket_code IN (?, ?)", f"{eid}-{c}", f"{eid}-{c.removeprefix('KBTU')}")
            if not r or r["status"] != "going":
                con.execute("INSERT OR REPLACE INTO door_misses (event_id, user_id, misses, last_at) VALUES (?, ?, ?, ?)",
                            (eid, v.id, misses["misses"] + 1 if recent else 1, t))
                return {"result": "cancelled" if r else "not_found"}
        if not _audience_ok(con, e, r["user_id"]):
            return {"result": "not_found"}
        if r["user_id"] == v.id and not runs(con, v, e):  # as checkin_by_name (a walk-in rolls back)
            raise ApiError("forbidden")
        if (held := _held(con, v, e, r, admit)) is not None:
            return held
        if not r["checked_in_at"]:
            if not badge and misses:  # repeating a known ticket cannot clear the counter
                con.execute("DELETE FROM door_misses WHERE event_id = ? AND user_id = ?", (eid, v.id))
            _came(con, e, r["user_id"], lambda: con.execute("UPDATE registrations SET checked_in_at = ?, checked_in_by = ?, updated_at = ? WHERE id = ?",
                                                           (t, v.id, t, r["id"])))
        if r["checkin_manual"]:
            con.execute("UPDATE registrations SET checkin_manual = 0 WHERE id = ?", (r["id"],))
        return _door_answer(con, v, e, r, t)


def _door_answer(con, v: Viewer, e: sqlite3.Row, r: sqlite3.Row, t: int) -> dict:
    """The scanner and by-name reply; r is the registration read before recording this check-in."""
    at = r["checked_in_at"] or t
    came = one(con, "SELECT COUNT(*) FROM registrations WHERE event_id = ? AND checked_in_at IS NOT NULL", e["id"])[0]
    return {"result": "already" if r["checked_in_at"] else "ok", "person": _door_ref(one(con, PERSON + " WHERE u.id = ?", r["user_id"])),
            "at": at, "came": came, "going": taken(con, e["id"]), "walkIn": bool(r["walk_in"]), "late": max(0, at - e["starts_at"]) // 60,
            "flagged": not e["guest_list"] and (can(con, v, e["org_id"], "events") or co_runs(con, v, e["id"])) and flagged(con, r["id"]),
            **_checkin_age(con, e, r["id"])}


def _checkin_age(con, e: sqlite3.Row, rid: int) -> dict:
    if not e["age_check"]:
        return {}
    mark = one(con, "SELECT adult FROM reg_age WHERE registration_id = ?", rid)
    return {"adult": bool(mark[0]) if mark else None}


def _held(con, v: Viewer, e: sqlite3.Row, r: sqlite3.Row, admit: bool) -> dict | None:
    """A paid seat whose receipt nobody reviewed, not in yet: the door hears it before anything is recorded. Its
    organizers (the events right, a co-host's team) may let them in after a look (`admit`);
    anyone else at the door (a member, a helper) is only told to call one, never that the receipt is flagged."""
    if r["checked_in_at"] or e["guest_list"] or not e["price"] or not flagged(con, r["id"]):
        return None
    org = can(con, v, e["org_id"], "events") or co_runs(con, v, e["id"])
    if admit and org:
        return None
    return {"result": "flagged" if org else "ask_org", "person": _door_ref(one(con, PERSON + " WHERE u.id = ?", r["user_id"])), "at": core.now(),
            "came": one(con, "SELECT COUNT(*) FROM registrations WHERE event_id = ? AND checked_in_at IS NOT NULL", e["id"])[0],
            "going": taken(con, e["id"]), "walkIn": False, "late": 0,
            **({"flagged": True} if org else {}), **_checkin_age(con, e, r["id"])}


def flagged(con, rid: int) -> bool:
    """The seat's receipt carries a flag nobody reviewed (a duplicate, a short amount, read in part, resent, or a clean
    one picked for a spot check): the door looks at it first. A receipt OCR alone can't tell from a forgery is never
    let through on the app's word when a person was meant to look."""
    # only this seat's receipts: one from before a removal or a cancel (the seat's created_at restarts on a new sign-up) is the old seat's
    return one(con, """SELECT 1 FROM receipts c JOIN registrations r ON r.id = c.registration_id WHERE c.registration_id = ? AND c.status = 'accepted'
        AND c.flags != '' AND c.reviewed_at IS NULL AND c.created_at >= r.created_at""", rid) is not None


def _door_ok(con, v: Viewer, e: sqlite3.Row) -> sqlite3.Row:
    """A department's (or the board's) team-only event: its door is for those it is for, and who runs the events."""
    if e["visibility"] == "members" and not for_me(con, v, e, role_in(con, v, e["org_id"])):
        raise ApiError("forbidden")
    return e


# ---------------------------------------------------------------- the door's opening

def open_door(con, v: Viewer, eid: int) -> dict:
    """The host club's President or a Vice opens the door early, from 4 h before the start (it opens by itself at T-30,
    core.door_at). Their role, not a right: the app's admin (X-Staff-Event lends "events") never opens it; the creator
    from Admin does, as its President (core.role_in). Every guest
    hears of it (door_round); once open it stays open."""
    with tx(con):
        e = one(con, "SELECT * FROM events WHERE id = ?", eid)
        if not e or role_in(con, v, e["org_id"]) not in ("president", "vice"):
            raise ApiError("forbidden")
        t = core.now()
        if e["status"] != "published" or e["hidden_at"] or e["guest_host"] or t > (e["ends_at"] or e["starts_at"] + DOOR_LATE):
            raise ApiError("closed")
        if t < e["starts_at"] - DOOR_EARLY:
            raise ApiError("closed", "early")
        if door_shut(e, t) == "not_open":
            con.execute("UPDATE events SET door_open_at = ?, updated_at = ? WHERE id = ?", (t, t, eid))
            log_action(con, v.id, "door_open", f"event:{eid}", json.dumps({"before": e["starts_at"] - t}))
    return full(con, v, one(con, "SELECT * FROM events WHERE id = ?", eid))


def door_round(con) -> None:
    """The postman's round (chores._chores): once the open door has let its first person in (a scan, by name, the big
    screen, a walk-in: the organizers are at the door), each guest going and not yet in hears it once,
    until the start (a moved event: event_changed tells). Only events starting within DOOR_EARLY are read."""
    t = core.now()
    for e in rows(con, """SELECT * FROM events e WHERE status = 'published' AND hidden_at IS NULL AND COALESCE(guest_host, '') = ''
            AND starts_at > ? AND starts_at <= ?
            AND COALESCE(door_audience, 'both') != 'team'  -- a team-only door: no guest is told
            AND EXISTS (SELECT 1 FROM registrations r WHERE r.event_id = e.id AND r.checked_in_at IS NOT NULL)""", t, t + DOOR_EARLY):
        if door_shut(e, t):
            continue
        ref = f"door:{e['id']}"
        guests = rows(con, """SELECT r.user_id FROM registrations r WHERE r.event_id = ? AND r.status = 'going' AND r.checked_in_at IS NULL
            AND NOT EXISTS (SELECT 1 FROM bot_outbox b WHERE b.user_id = r.user_id AND b.kind = 'door_open' AND b.ref = ?)""", e["id"], ref)
        if guests:
            with tx(con):  # one commit for a hall of guests
                for (uid,) in guests:
                    notify(con, uid, "door_open", ref)


# the other domains' and organizing's, imported last (as organizing.py does): each needs their names only
# when a function runs
from . import core  # noqa: E402
from .cohosts import co_runs, runs  # noqa: E402
from .crew import kind as crew_kind  # noqa: E402
from .seats import _ticket_code, _visible, for_me, notify, promote, renew_cancelled_ticket  # noqa: E402
from .profiles import _came  # noqa: E402
from .organizing import _staff_event  # noqa: E402
