"""A host club's member asking to come to its event as a guest, and its President's or a Vice's answer (seats.py
is the map)."""
from __future__ import annotations

import sqlite3

from ..db import tx

from .core import ApiError, PERSON_COLS, Viewer, card, need_student, one, person_ref, rows


# A host club's member comes to its public event as a guest only by its President's or a Vice's yes:
# they ask once per event (team_asks), each President and Vice hears it from the bot and answers on the event's
# Studio screen. A President or a Vice needs nobody's yes (they'd be answering themselves). Their role, not a right:
# the app's admin has no path here. ponytail: a yes can't be taken back; a no can be asked again (one ping a day).
def team_guest(con, e: sqlite3.Row, uid: int) -> bool | None:
    """None: not of the host club; True: of it and may sign up (President, Vice, or let in); False: needs a yes."""
    m = one(con, "SELECT role FROM org_members WHERE org_id = ? AND user_id = ?", e["org_id"], uid)
    if not m:
        return None
    # a team event (a tournament) is the club's members' to play in too (CyberSport's own play its cups), and so is an
    # online one: no door for them to work at (Dec 29, a chess club's own people couldn't enter its tournament)
    if e["team_max"] is not None or e["online"] is not None or one(con, "SELECT slug FROM orgs WHERE id = ?", e["org_id"])["slug"] in GUESTS_OK:
        return True
    return m["role"] in ("president", "vice") or bool(one(
        con, "SELECT 1 FROM team_asks WHERE event_id = ? AND user_id = ? AND status = 'yes'", e["id"], uid))


def team_ask(con, v: Viewer, eid: int) -> dict:
    """A member asks to come as a guest; asking again while it waits changes nothing."""
    need_student(v)
    with tx(con):
        e = _event(con, v, eid)
        if e["guest_list"]:
            raise ApiError("guest_list")
        if e["status"] != "published" or e["visibility"] != "public" or not signup_open(e) or e["external_url"] or e["guest_host"]:
            raise ApiError("closed")
        if team_guest(con, e, v.id) is not False:
            raise ApiError("conflict")  # not of the club, or may sign up already
        if con.execute("""INSERT INTO team_asks (event_id, user_id, created_at) VALUES (?, ?, ?) ON CONFLICT (event_id, user_id)
                DO UPDATE SET status = 'pending', created_at = excluded.created_at, decided_by = NULL, decided_at = NULL
                WHERE status = 'no'""", (eid, v.id, core.now())).rowcount:
            core.rate_attempt(con, v.id, "team_guest", 12)
            for (uid,) in rows(con, "SELECT user_id FROM org_members WHERE org_id = ? AND role IN ('president', 'vice')", e["org_id"]):
                if "events" in core.rights_of(con, uid, e["org_id"]):  # only who may answer it (_team_decider)
                    notify(con, uid, "team_ask", f"ta:{eid}:{v.id}:{core.now() // 86400}")  # asked again after a no: one ping a day
    return card(con, v, e)


def team_unask(con, v: Viewer, eid: int) -> dict:
    """Withdraw my ask while it waits."""
    with tx(con):
        need_student(v)
        e = _event(con, v, eid)
        con.execute("DELETE FROM team_asks WHERE event_id = ? AND user_id = ? AND status = 'pending'", (eid, v.id))
    return card(con, v, e)


def may_decide(con, v: Viewer, eid: int) -> bool:
    e = one(con, "SELECT org_id FROM events WHERE id = ?", eid)
    return bool(e) and core.role_in(con, v, e["org_id"]) in ("president", "vice") and core.can(con, v, e["org_id"], "events")


def _team_decider(con, v: Viewer, eid: int) -> None:
    if not may_decide(con, v, eid):
        raise ApiError("forbidden")


def team_asks(con, v: Viewer, eid: int) -> list[dict]:
    """The asks waiting on the event, oldest first (of those still in the club): its President and Vices only."""
    _team_decider(con, v, eid)
    return [{"person": person_ref(p), "createdAt": p["at"]} for p in rows(con, f"""SELECT {PERSON_COLS}, a.created_at AS at FROM team_asks a
        JOIN users u ON u.id = a.user_id LEFT JOIN students s ON s.user_id = u.id
        JOIN events e ON e.id = a.event_id JOIN org_members m ON m.org_id = e.org_id AND m.user_id = a.user_id
        WHERE a.event_id = ? AND a.status = 'pending' ORDER BY a.created_at""", eid)]


def team_decide(con, v: Viewer, eid: int, uid: int, yes: object) -> None:
    if not isinstance(yes, bool):
        raise ApiError("bad_input")
    with tx(con):
        _team_decider(con, v, eid)
        if not con.execute("UPDATE team_asks SET status = ?, decided_by = ?, decided_at = ? WHERE event_id = ? AND user_id = ? AND status = 'pending'",
                           ("yes" if yes else "no", v.id, core.now(), eid, uid)).rowcount:
            raise ApiError("conflict")  # withdrawn, or another one answered first
        notify(con, uid, "team_ask_yes" if yes else "team_ask_no", f"tad:{eid}:{core.now() // 86400}")


# the other domains' and organizing's, imported last (as seats.py does): each needs their names only
# when a function runs
from . import core  # noqa: E402
from .seats import signup_open, _event, notify, GUESTS_OK  # noqa: E402
