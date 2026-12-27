"""Team events (case championships, hackathons, cybersport): an event's people sign up in teams of team_min..team_max,
at most team_cap teams (NULL: no cap; a new team can't be made past it, an open one can still be joined).

A captain signs up and creates a team, sends its invite link (startapp=et_<token>) to friends, who join by it; a team
short of people asks the app for teammates ("open"); a student without one signs up alone and waits. The organizer's
"Form teams" fills the open teams, then makes new ones of those alone. Every member is an ordinary 'going' registration
(seats, the door, awards work per person); migration 161's triggers take anyone who leaves the event out of their team,
and an empty team goes. The roster is ordered by when each came (the member row's id); its first is the captain.
Teams lock when the event starts, so a later bracket gets a fixed list (a team: id, name, ordered roster, captain).

A paid event: each player pays their own ticket by the Kaspi receipt, as a solo ticket (seats.py); no team payment, no
captain paying for others. The payment-state rule:
- in a team (made or joined by the player): 'going' only, i.e. the receipt is in (looked at or not yet) or a 1st-year
  free seat (counted as paid on purpose: the club gave it). A 30-min hold or the waitlist never (pay_first): the app
  signs a captain up alone, and he makes the team once the receipt is in. A teammate's invite link on a hold is kept on
  the registration (team_want, checked then: consent, room); the receipt joins them (paid()), or, if the team filled up
  or broke up meanwhile, they keep the paid seat with no team ('-': the sheet says so, and the bot). The seat is held
  only by the hold's 30 minutes; the team's place is not held.
- Form teams places only paid ones the organizer checked: the latest receipt reviewed and accepted, or a free seat; an
  unchecked receipt (maybe a fake) waits, and the organizer's list marks each unchecked member (teams_list `unchecked`).
- out: any status but 'going' (migration 161's triggers): a rejected receipt, a self-cancel, a deleted account. A refund
  happens outside the app and is recorded as rejecting the receipt (works on an accepted one too), which takes them out.
- seats: a paid team event with a cap holds at most cap x max seats (settings_ok), so nobody pays for a place no team
  can take; a team still under min at the deadline loses its slot by the organizer's move (team null), and the captain
  can't remove anyone after the sign-up deadline (Form teams places the rest before the start).
- price: a team event can't turn paid while anyone is signed up (they'd stay in their teams unpaid).
- Form teams completes teams, it doesn't spread people: the fullest short team first (a team of 4 gets the fifth before
  a team of 1 gets anyone). Before the sign-up deadline it fills only teams marked open; once the deadline passed (or
  the organizer confirms "fill all"), every short team, open or not, so closed teams of 4 can't strand paid soloists.
  Still only checked receipts, as above.
- a paid player leaving a team (a self-cancel, a rejected receipt): its captain hears it from the bot (left()); no
  money rule changes with it.

The feature's own consent (CONSENT, as evreports'): one per person, for every event. Nobody is put into a team without
it: creating, joining, Form teams and the organizer's moves all ask for it; someone signed up before an event became a
team event waits with no team until they agree. Signing up is the consent: the app asks one who hasn't agreed
in an alert on the sign-up tap and sends the version with it (signup's consent); a ticket or a hold without it is
refused. Those with a seat but no consent (signed up before the event had teams, promoted from the waitlist, a taken
back yes) get the bot's template (the organizer's remind once a day), never a consent. Withdrawing it takes me out of my teams on events not started yet.

Who sees what: a team's name and roster, the people signed up for the event (their own team) and its organizers (all);
an invite link's holder sees the team it invites to. Other event viewers see the team settings and the names in a drawn
stage (tournament.py).
"""
from __future__ import annotations

import sqlite3

from ..db import tx
from . import tournament
from .core import PERSON_COLS, ApiError, Viewer, need_student, one, person_ref, rows

SIZE = (2, 10)    # the editor's bounds for a team's min and max
CAP = (2, 500)    # and for the number of teams
NAME_MAX = 40
CONSENT = "tm1"   # the privacy policy's teams clause, agreed to before the first team
OFF = "off"       # its row after a withdrawal: the no is remembered, so nobody asks again (a new yes overwrites it)


# ------------------------------------------------------------ the feature's own consent

def consented(con, uid: int) -> bool:
    return one(con, "SELECT 1 FROM team_consents WHERE user_id = ? AND version = ?", uid, CONSENT) is not None


def summary(con, v: Viewer) -> dict:
    """/api/me's part: agreed to teams yet."""
    return {"consent": consented(con, v.id)}


def agree(con, v: Viewer, body: dict) -> dict:
    """Mine given: the app sends the version it showed."""
    need_student(v)
    if not isinstance(body, dict) or body.get("consent") != CONSENT:
        raise ApiError("bad_input")
    with tx(con):
        con.execute("INSERT OR REPLACE INTO team_consents (user_id, version, at) VALUES (?, ?, ?)", (v.id, CONSENT, core.now()))
    return summary(con, v)


def withdraw(con, v: Viewer) -> dict:
    """Mine taken back: out of every team I am in, past events' too (captaincy passes on; the sign-ups stay), and nobody
    places me again until a new yes. A started event's roster loses me as it would with my account: the law gives no
    reason to keep showing me there after I said no."""
    with tx(con):
        con.execute("INSERT OR REPLACE INTO team_consents (user_id, version, at) VALUES (?, ?, ?)", (v.id, OFF, core.now()))
        con.execute("DELETE FROM event_team_members WHERE user_id = ?", (v.id,))
    return summary(con, v)


def _consent(con, uid: int) -> None:
    if not consented(con, uid):
        raise ApiError("forbidden", "team_consent")  # the app asks it then


# ------------------------------------------------------------ the editor's switch

def settings(body: dict) -> dict:
    """teamMin, teamMax and teamCap (null: no cap) from the editor: absent keeps them, both sizes null turns teams off."""
    if "teamMax" not in body and "teamMin" not in body:
        return {}
    lo, hi, cap = body.get("teamMin"), body.get("teamMax"), body.get("teamCap")
    if lo is None and hi is None:
        return {"team_min": None, "team_max": None, "team_cap": None}
    if type(lo) is not int or type(hi) is not int or not SIZE[0] <= lo <= hi <= SIZE[1] or \
            cap is not None and (type(cap) is not int or not CAP[0] <= cap <= CAP[1]):
        raise ApiError("bad_input", "teams")
    return {"team_min": lo, "team_max": hi, **({"team_cap": cap} if "teamCap" in body else {})}  # absent: the cap kept


def settings_ok(con, f: dict, e: sqlite3.Row | None = None) -> None:
    """Teams only on an event of ours (free or paid), without late sign-up (it would move the roster after the start),
    never a meeting. On an existing event: set before the start only; switching on keeps everyone signed up as "no team
    yet"; a smaller max can't cut a team already bigger, a smaller cap can't drop teams already made; switching off lets
    every team go (the editor confirms)."""
    get = lambda k: f[k] if k in f else e[k] if e else None  # noqa: E731
    if get("team_max") is not None and get("price") and get("team_cap") and (get("seats") is None or get("seats") > get("team_cap") * get("team_max")):
        raise ApiError("bad_input", "team_seats")  # nobody pays for a place no team can take
    # a paid team event never holds a ticket nobody paid for (signed up while it was free, the price set later, teams
    # on after): whichever of the two changes now, anyone 'going' without a free seat or a receipt not rejected refuses it.
    # Only then: on an event already paid with teams, such a seat is one given by hand (seat_by_hand) and every save would fail
    if get("team_max") is not None and get("price") and e and (not e["price"] or e["team_max"] is None) and one(con, """SELECT 1 FROM registrations r WHERE r.event_id = ?
            AND r.status = 'going' AND r.free = 0 AND NOT EXISTS (SELECT 1 FROM receipts c WHERE c.registration_id = r.id AND c.status != 'rejected')""", e["id"]):
        raise ApiError("conflict", "team_paid")
    if get("team_max") is not None and (get("late_signup") or get("meeting") or get("guest_host") or get("external_url")):
        raise ApiError("bad_input", "teams")
    if not e or (get("team_min"), get("team_max"), get("team_cap")) == (e["team_min"], e["team_max"], e["team_cap"]):
        return
    if e["status"] != "draft" and e["starts_at"] <= core.now():
        raise ApiError("closed", "locked")
    if get("team_max") is None:
        con.execute("DELETE FROM ev_groups WHERE event_id = ?", (e["id"],))
        tournament.remove_bracket(con, e["id"])
        con.execute("DELETE FROM event_teams WHERE event_id = ?", (e["id"],))
    elif one(con, "SELECT 1 FROM event_team_members WHERE event_id = ? GROUP BY team_id HAVING COUNT(*) > ?", e["id"], get("team_max")):
        raise ApiError("conflict", "team_size")
    elif get("team_cap") is not None and one(con, "SELECT COUNT(*) FROM event_teams WHERE event_id = ?", e["id"])[0] > get("team_cap"):
        raise ApiError("conflict", "team_cap")


# ------------------------------------------------------------ reading

def _team_event(con, v: Viewer, eid: int) -> sqlite3.Row:
    e = _event(con, v, eid)
    if e["team_max"] is None:
        raise ApiError("not_found")
    return e


def staff_event(con, v: Viewer, eid: int) -> sqlite3.Row:
    e = _staff_event(con, v, eid, "events")
    if e["team_max"] is None:
        raise ApiError("not_found")
    return e


def _open_now(e: sqlite3.Row) -> None:
    """Teams change only on a published event before it starts (then the list is fixed)."""
    if e["status"] != "published":
        raise ApiError("closed")
    if e["starts_at"] <= core.now():
        raise ApiError("closed", "locked")


def _rosters(con, eid: int, team: int | None = None) -> dict[int, list[sqlite3.Row]]:
    """Each team's people in order (the first is the captain), one query for the event (or one team)."""
    out: dict[int, list] = {}
    for p in rows(con, f"""SELECT {PERSON_COLS}, s.last_name AS ln, m.team_id FROM event_team_members m JOIN users u ON u.id = m.user_id
            LEFT JOIN students s ON s.user_id = u.id WHERE m.event_id = ? AND (? IS NULL OR m.team_id = ?) ORDER BY m.id""", eid, team, team):
        out.setdefault(p["team_id"], []).append(p)
    return out


def _shape(t: sqlite3.Row, people: list, captain: bool = False) -> dict:
    """A team as the app gets it; the invite token to its captain alone (never the organizers, never other members)."""
    return {"id": t["id"], "name": t["name"], "open": bool(t["open"]), "captain": people[0]["id"] if people else None,
            "members": [person_ref(p) for p in people], **({"token": t["token"]} if captain else {})}


def view(con, v: Viewer, e: sqlite3.Row, head: bool) -> dict | None:
    """The event sheet's part: the sizes for everyone; my own team (or that I wait for one) once I'm signed up."""
    if e["team_max"] is None:
        return None
    out = {"min": e["team_min"], "max": e["team_max"], "cap": e["team_cap"], "locked": e["starts_at"] <= core.now(), "team": None}
    r = one(con, "SELECT status, team_want FROM registrations WHERE event_id = ? AND user_id = ?", e["id"], v.id)
    if r and r["team_want"] == "-" and r["status"] == "going":
        out["missed"] = True  # paid by a link whose team had no room left by then
    elif r and r["team_want"] and r["status"] == "hold":
        w = one(con, "SELECT name FROM event_teams WHERE token = ? AND event_id = ?", r["team_want"], e["id"])
        out["want"] = w["name"] if w else None  # the team I'll be in once my receipt is in
    t = one(con, "SELECT t.* FROM event_team_members m JOIN event_teams t ON t.id = m.team_id WHERE m.event_id = ? AND m.user_id = ?", e["id"], v.id)
    if t:
        people = _rosters(con, e["id"], t["id"]).get(t["id"], [])
        out["team"] = _shape(t, people, people[0]["id"] == v.id)
    if head:
        out["count"] = one(con, "SELECT COUNT(*) FROM event_teams WHERE event_id = ?", e["id"])[0]
    return out


def invite(con, v: Viewer, token: str) -> dict:
    """What an invite link opens to: the event, the team's name, its captain and how many it has, whether there is
    room. Never the other members: a link travels further than the captain meant, and attendees don't see each other.
    A dead link (the team is gone, or the captain made a new one) is not_found."""
    need_student(v)
    t = one(con, "SELECT * FROM event_teams WHERE token = ?", str(token or ""))
    if not t:
        raise ApiError("not_found")
    e = _team_event(con, v, t["event_id"])
    people = _rosters(con, e["id"], t["id"]).get(t["id"], [])
    mine = one(con, "SELECT team_id FROM event_team_members WHERE event_id = ? AND user_id = ?", e["id"], v.id)
    team = {"name": t["name"], "captain": person_ref(people[0]) if people else None, "count": len(people)}
    return {"event": e["id"], "title": e["title"], "team": team, "max": e["team_max"], "min": e["team_min"],
            "room": len(people) < e["team_max"], "mine": bool(mine and mine[0] == t["id"]), "locked": e["starts_at"] <= core.now(),
            "paid": bool(e["price"])}  # "I'm going in this team", then the payment


def teams_list(con, v: Viewer, eid: int) -> dict:
    """The organizer's screen: every team with its people, then who has none yet (in the order they signed up). The
    "events" right (the admin from Admin too, core.STAFF_RIGHTS). Full names, as in the attendees list."""
    e = staff_event(con, v, eid)
    teams = rows(con, "SELECT * FROM event_teams WHERE event_id = ? ORDER BY id", eid)
    rosters = _rosters(con, eid)
    # paid players whose latest receipt nobody checked yet (maybe a fake): the organizer sees them; never the members
    unchecked = [r[0] for r in rows(con, f"""SELECT r.user_id FROM registrations r WHERE r.event_id = ? AND r.status = 'going' AND NOT ({_CHECKED})""", eid)] \
        if e["price"] else []
    solo = rows(con, f"""SELECT {PERSON_COLS}, c.version IS '{CONSENT}' AS consent, c.version IS '{OFF}' AS off FROM registrations r JOIN users u ON u.id = r.user_id
        LEFT JOIN students s ON s.user_id = u.id LEFT JOIN team_consents c ON c.user_id = u.id
        WHERE r.event_id = ? AND r.status = 'going' AND NOT EXISTS (SELECT 1 FROM event_team_members m WHERE m.event_id = r.event_id AND m.user_id = r.user_id)
        ORDER BY r.created_at, r.id""", eid)
    return {"min": e["team_min"], "max": e["team_max"], "cap": e["team_cap"], "locked": e["starts_at"] <= core.now(),
            "regShut": bool(e["reg_until"] and e["reg_until"] <= core.now()),  # Form teams fills every short team now
            "paid": bool(e["price"]),
            "teams": [_shape(t, rosters.get(t["id"], [])) for t in teams], "solo": [{**person_ref(p), "consent": bool(p["consent"]), "off": bool(p["off"])} for p in solo], "unchecked": unchecked}


# a checked paid registration: a free seat, or its latest receipt accepted and reviewed by the app or a person (r: registrations)
_CHECKED = """r.free = 1 OR EXISTS (SELECT 1 FROM receipts c WHERE c.id = (SELECT MAX(id) FROM receipts WHERE registration_id = r.id)
    AND c.status = 'accepted' AND c.reviewed_at IS NOT NULL)"""


# the other domains', imported last: they import this one too
from . import core  # noqa: E402
from .organizing import _staff_event  # noqa: E402
from .seats import _event  # noqa: E402
# the student's and the organizer's sides, moved out by size: their names stay importable from here
from .evteams_own import clean_name, create, edit, join, leave, name_key, new_link, paid, remove, signup  # noqa: E402,F401
from .evteams_staff import cancelled, form, left, move, remind, sizes  # noqa: E402,F401
