"""The door by name: the door list, check-in by hand and its Undo, the organizers' guest list, walk-ins, 18+ marks
(organizing.py is the map)."""
from __future__ import annotations

import json
import sqlite3

from ..db import tx

from .core import ApiError, door_shut, PERSON, PERSON_COLS, Viewer, _door_ref, _qs, can, log_action, one, role_in, rows


UNDO = 600  # a check-in by name can be taken back this long (a wrong tap at the door)


def _age_event(con, v: Viewer, eid: int, helper: tuple[str, ...]) -> sqlite3.Row:
    e = _door_ok(con, v, _staff_event(con, v, eid, "door", cohost=True, helper=helper))
    if not e["age_check"] or e["hidden_at"]:
        raise ApiError("not_found")
    if e["status"] != "published" or door_shut(e, core.now()) == "closed":
        raise ApiError("closed")
    return e


def pending_count(con, v: Viewer, eid: int) -> dict:
    e = _door_ok(con, v, _staff_event(con, v, eid, "door", cohost=True, helper=("door",)))
    return {**guests.pending_count(con, eid), "list": guests.door_list(con, eid, can(con, v, e["org_id"], "events"))}


def tick_pending(con, v: Viewer, eid: int, key: object, adult: object = None, came: object = True, at: object = None) -> dict:
    """The door taps a name on the organizers' list (guests.tick), within the door's window. at: when the check-in
    being taken back was made (another helper's newer one stays)."""
    with tx(con):
        e = _door_ok(con, v, _staff_event(con, v, eid, "door", cohost=True, helper=("door",)))
        if not e["guest_list"] or _admission_shut(con, e, core.now()):
            raise ApiError("closed")
        if came is False:  # taken back only for a while, as a check-in by name (undo_checkin)
            g = one(con, "SELECT came_at FROM event_guests WHERE event_id = ? AND door_key = ? AND came_at IS NOT NULL", eid, str(key))
            if g and (g[0] <= core.now() - UNDO or at is not None and g[0] != at):
                raise ApiError("conflict")
            if str(key) in guests.scanned(con, eid):  # their own scan proves it, as a ticket's (undo_checkin); a wrong row is unlinked on the board
                raise ApiError("conflict")
            _off_rolls(con, eid, f"#g{key}")
        return guests.tick(con, eid, key, core.now(), adult if e["age_check"] else None, None if came is None else came is not False)


def _off_rolls(con, eid: int, row: str) -> None:
    """A check-in taken back leaves the event's roll calls too: `row` (roll._seed's '#u<id>' or '#g<key>') is on nobody."""
    keys = [k for (k,) in rows(con, """SELECT x.door_key FROM qr_expected x JOIN qr_sessions s ON s.id = x.session_id
        WHERE x.email = ? AND s.roll_event_id = ?""", row, eid)]
    for k in keys:
        con.execute("DELETE FROM qr_hand_marks WHERE who = ?", (f"x{k}",))
        con.execute("UPDATE qr_marks SET list_key = NULL, done_at = NULL WHERE list_key = ? AND session_id = (SELECT session_id FROM qr_expected WHERE door_key = ?)", (k, k))


class _Preview(Exception):
    """Carries a dry run's answer out of its transaction, which then rolls back."""


LISTS_A_DAY = 30  # saved guest lists per event per day (each one rewrites the door's list)


def guest_list(con, v: Viewer, eid: int, table: object, save: object, dropped: object = None) -> dict:
    """The organizers' own guest list from Studio (guests.load), for the host's organizers (the events right): a list
    turns the event into a guest-list one, preserves paid seats and check-ins, and hands out tickets,
    so never a door helper's or a co-host's team's, who only run the door.
    Without `save` the same work runs and is rolled back: the preview's numbers are exactly what saving does."""
    def check() -> None:
        e = _door_ok(con, v, _staff_event(con, v, eid, "events"))
        if e["status"] == "cancelled" or e["hidden_at"] or e["memo_only"] or end_of(e) <= core.now():
            raise ApiError("closed")

    if dropped is not None and (type(dropped) is not int or dropped < 0):
        raise ApiError("bad_input")
    if save is not True:
        check()
        core.rate_attempt(con, v.id, "guest_list_preview", 40)  # the preview transaction below rolls back
    try:
        with tx(con):
            check()
            if save is True and one(con, """SELECT COUNT(*) FROM audit_log WHERE action = 'guest_list' AND target = ?
                    AND at > ?""", f"event:{eid}", core.now() - 86400)[0] >= LISTS_A_DAY:
                raise ApiError("rate_limited", "guest_lists")
            out = guests.load(con, eid, table)
            if save is not True:
                raise _Preview(out)
            if dropped is not None and out["dropped"] > dropped:  # None: a tab opened before Dec 27 sends no count
                raise ApiError("conflict", "changed")  # roll back every ticket and outbox write; preview again
            log_action(con, v.id, "guest_list", f"event:{eid}", json.dumps({"rows": out["rows"], "removed": out["removed"]}))
            return out
    except _Preview as p:
        return p.args[0]


def add_walk_in(con, v: Viewer, eid: int, name: object, team: object = None, adult: object = None) -> dict:
    """The door's «+ Add a guest»: someone not on the list, let in now (their 18+ if the event checks age)."""
    if adult is not None and not isinstance(adult, bool):
        raise ApiError("bad_input")
    with tx(con):
        e = _door_ok(con, v, _staff_event(con, v, eid, "door", cohost=True, helper=("door",)))
        if not e["guest_list"]:
            raise ApiError("not_found")
        t = core.now()
        if e["status"] != "published" or e["hidden_at"] or door_shut(e, t):
            raise ApiError("closed")
        return guests.walk_in(con, eid, name, team, int(adult) if adult is not None and e["age_check"] else None, t)


def guest_list_export(con, v: Viewer, eid: int) -> tuple[sqlite3.Row, list[dict]]:
    """The list after the event, for the same people (the door's right): the organizers' rows and the app's tickets,
    named as the door list names them (a Member sees short names only). Into the audit log, as every export."""
    e = _door_ok(con, v, _staff_event(con, v, eid, "door", cohost=True, helper=("door",)))
    if not e["guest_list"]:
        raise ApiError("not_found")
    core.export_attempt(con, v)
    # the sheet's rows named as pending_count's door list names them: whole only with the "events" right
    out = [{**g, "app": False} for g in guests.export(con, eid, can(con, v, e["org_id"], "events"))]
    out += [{"name": d["person"]["realName"] or d["person"]["name"], "team": d.get("team"), "at": d["checkedInAt"], "walkIn": d["walkIn"], "app": True}
            for d in door(con, v, eid)]
    log_action(con, v.id, "guest_list_export", f"event:{eid}", json.dumps({"rows": len(out)}))
    return e, sorted(out, key=lambda x: (x["team"] or "", x["name"]))


def mark_age(con, v: Viewer, eid: int, uid: object, adult: object) -> dict:
    if type(uid) is not int or not 0 < uid < 2**63 or not isinstance(adult, bool):
        raise ApiError("bad_input")
    with tx(con):
        e = _age_event(con, v, eid, ("scan", "door"))
        if uid == v.id and not runs(con, v, e):
            raise ApiError("forbidden")
        r = one(con, """SELECT id FROM registrations WHERE event_id = ? AND user_id = ? AND status = 'going'
            AND checked_in_at IS NOT NULL""", eid, uid)
        if not r:
            raise ApiError("not_found")
        guests.set_age(con, r[0], adult, v.id)
    return {"adult": adult}


def notify_minors(con, v: Viewer, eid: int) -> dict:
    with tx(con):
        e = _age_event(con, v, eid, ("door",))
        if v.role != "admin" and role_in(con, v, e["org_id"]) not in ("president", "vice"):
            raise ApiError("forbidden")
        if door_shut(e, core.now()):
            raise ApiError("closed")
        t, key = core.now(), f"u18:{eid}"
        last = one(con, "SELECT value FROM meta WHERE key = ?", key)
        if last and t - int(last[0]) < 600:
            raise ApiError("rate_limited")
        con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, str(t)))
        recipients = rows(con, """SELECT r.user_id FROM registrations r JOIN reg_age a ON a.registration_id = r.id
            WHERE r.event_id = ? AND r.status = 'going' AND r.checked_in_at IS NOT NULL AND a.adult = 0""", eid)
        for (uid,) in recipients:
            notify(con, uid, "u18_leave", f"u18:{eid}:{t}")
    return {"count": len(recipients)}


def door(con, v: Viewer, eid: int) -> list[dict]:
    """The door list for check-in by name (Member+, like the scanner; a Member sees short names only): who is going,
    the ones still to come first."""
    e = _door_ok(con, v, _staff_event(con, v, eid, "door", cohost=True, helper=("door",)))
    found = rows(con, f"""SELECT {PERSON_COLS}, r.checked_in_at, r.walk_in, r.checkin_manual, r.door_team, a.adult FROM registrations r
        JOIN users u ON u.id = r.user_id LEFT JOIN students s ON s.user_id = u.id LEFT JOIN reg_age a ON a.registration_id = r.id
        WHERE r.event_id = ? AND r.status = 'going' AND (s.user_id IS NOT NULL OR ? AND u.tg_id > 0)""", eid, e["guest_list"])
    out = [{"person": _door_ref(p), "checkedInAt": p["checked_in_at"], "walkIn": bool(p["walk_in"]), "manual": bool(p["checkin_manual"]), "team": p["door_team"],
            **({"adult": None if p["adult"] is None else bool(p["adult"])} if e["age_check"] else {})} for p in found]
    if _team_door(e):  # everyone expected is on the list, answered or not
        registered = {p["id"] for p in found}
        rest = [u for u in _expected(con, e) if u not in registered]
        out += [{"person": _door_ref(p), "checkedInAt": None, "walkIn": False, "manual": False,
                 **({"adult": None} if e["age_check"] else {})}
                for p in (rows(con, PERSON + f" WHERE u.id IN ({_qs(rest)})", *rest) if rest else [])]
    return sorted(out, key=lambda a: (a["checkedInAt"] is not None, -(a["checkedInAt"] or 0), a["person"]["name"]))


def checkin_by_name(con, v: Viewer, eid: int, uid: int, admit: bool = False) -> dict:
    """No QR (a dead phone): a person going to the event is checked in by hand from the door list. The same answer
    as the scanner; marked "by hand" for the organizer and the CSV."""
    with tx(con):
        e = _door_ok(con, v, _staff_event(con, v, eid, "door", cohost=True, helper=("door",)))
        if uid == v.id and not runs(con, v, e):
            raise ApiError("forbidden")  # the door is every member's: marking myself as came is for whoever runs the event
        t = core.now()
        if shut := _admission_shut(con, e, t):
            return {"result": shut}
        r = one(con, "SELECT * FROM registrations WHERE event_id = ? AND user_id = ?", eid, uid)
        if e["guest_list"] and (not r or r["status"] != "going"):
            raise ApiError("guest_list")
        if r and r["status"] == "cancelled" and r["cancel_reason"] == "removed":
            return {"result": "cancelled"}
        if not _audience_ok(con, e, uid):
            return {"result": "not_found"}
        if _team_door(e) and (not r or r["status"] != "going") and (uid in _expected(con, e) or (e["meeting_tag"] or e["for_board"]) and one(
                con, "SELECT 1 FROM org_members WHERE org_id = ? AND user_id = ? AND role IN ('president', 'vice')", e["org_id"], uid)):
            r = _walk_in_seat(con, e, uid, r, t)
            if not r:
                return {"result": "closed"}
        if not r:
            return {"result": "not_found"}
        if r["status"] != "going":
            return {"result": "cancelled"}
        if (held := _held(con, v, e, r, admit)) is not None:
            return held
        if not r["checked_in_at"]:
            _came(con, e, uid, lambda: con.execute("UPDATE registrations SET checked_in_at = ?, checked_in_by = ?, checkin_manual = 1, updated_at = ? WHERE id = ?",
                                                  (t, v.id, t, r["id"])))
            if e["price"]:
                promote(con, e)  # the same paid-hold cap as the scanner
        return _door_answer(con, v, e, r, t)


def undo_checkin(con, v: Viewer, eid: int, uid: int, at: int | None = None) -> None:
    """Take back a check-in by name made in the last 10 minutes (a scanned ticket stays: it proves the person came). The levels
    it brought fall back (_uncame). at: when it was made (another helper's newer one stays)."""
    with tx(con):
        _door_ok(con, v, _staff_event(con, v, eid, "door", cohost=True, helper=("door",)))
        r = one(con, """SELECT id FROM registrations WHERE event_id = ? AND user_id = ? AND checkin_manual = 1 AND checked_in_at > ?
            AND checked_in_at = COALESCE(?, checked_in_at)""", eid, uid, core.now() - UNDO, at)
        if not r:
            raise ApiError("conflict")
        _off_rolls(con, eid, f"#u{uid}")
        from .. import roll  # imports logic: here, not at the top
        roll.seatless(con, eid, uid)  # a badge scan may have put them on a pasted name
        _uncame(con, eid, uid, lambda: con.execute("""UPDATE registrations SET checked_in_at = NULL, checked_in_by = NULL, checkin_manual = 0,
            updated_at = ? WHERE id = ?""", (core.now(), r["id"])))


# the other domains' and organizing's, imported last (as organizing.py does): each needs their names only
# when a function runs
from . import core, guests  # noqa: E402
from .cohosts import runs  # noqa: E402
from .seats import end_of, notify, promote  # noqa: E402
from .profiles import _came  # noqa: E402
from .medals import _uncame  # noqa: E402
from .organizing import _staff_event, _team_door, _expected  # noqa: E402
from .doorscan import _walk_in_seat, _admission_shut, _audience_ok, _door_answer, _held, _door_ok  # noqa: E402
