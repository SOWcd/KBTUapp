"""A team event's own side for a student (logic/evteams.py has the rules): the team name, signing up with a team,
making, joining, leaving, the captain's edits; and paid(), a hold's invite link once its receipt is in."""
from __future__ import annotations

import re
import secrets
import sqlite3
import unicodedata

from ..db import tx
from .core import ApiError, Viewer, full, need_student, one
from .evteams import CONSENT, NAME_MAX, _consent, _open_now, _team_event, consented


def clean_name(raw: object) -> str:
    """2-40 characters of plain text, spaces squeezed, nothing invisible (the forum's filter: format marks, filler
    letters), the blank Braille cell read as a space, something that shows (not only marks), no @handles or links."""
    s = "".join(" " if ch == "\u2800" else ch for ch in str(raw or "") if fchannel._visible(ch) and unicodedata.category(ch)[0] != "C")
    s = " ".join(s.split())
    if not 2 <= len(s) <= NAME_MAX or all(unicodedata.category(ch)[0] in "MZ" for ch in s) or re.search(r"@|https?:|t\.me/|www\.", s, re.I):
        raise ApiError("bad_input", "team_name")
    return s


def name_key(s: str) -> str:
    """What makes two names the same within an event: NFKC, casefolded (Cyrillic and fullwidth too, not SQLite's NOCASE)."""
    return unicodedata.normalize("NFKC", s).casefold()


def _going(con, e: sqlite3.Row, uid: int) -> None:
    """Only a ticket counts: someone on the waitlist (or out) has no team until they're in, a paid seat on hold until
    its receipt is in."""
    r = one(con, "SELECT status FROM registrations WHERE event_id = ? AND user_id = ?", e["id"], uid)
    if not r or r[0] != "going":
        raise ApiError("closed", "pay_first" if r and r[0] == "hold" else "not_going")


def _free(con, e: sqlite3.Row, uid: int) -> None:
    if one(con, "SELECT 1 FROM event_team_members WHERE event_id = ? AND user_id = ?", e["id"], uid):
        raise ApiError("conflict", "in_team")


def _add(con, e: sqlite3.Row, tid: int, uid: int) -> None:
    """One more on the team, under the write lock: never past the max."""
    if one(con, "SELECT COUNT(*) FROM event_team_members WHERE team_id = ?", tid)[0] >= e["team_max"]:
        raise ApiError("full", "team_full")
    con.execute("INSERT INTO event_team_members (team_id, event_id, user_id) VALUES (?, ?, ?)", (tid, e["id"], uid))


def _new_team(con, e: sqlite3.Row, name: str) -> int:
    """Under the write lock: never past the event's cap on teams."""
    if e["team_cap"] is not None and one(con, "SELECT COUNT(*) FROM event_teams WHERE event_id = ?", e["id"])[0] >= e["team_cap"]:
        raise ApiError("full", "team_cap")
    try:
        return con.execute("INSERT INTO event_teams (event_id, name, name_key, token, created_at) VALUES (?, ?, ?, ?, ?)",
                           (e["id"], name, name_key(name), secrets.token_hex(12), core.now())).lastrowid
    except sqlite3.IntegrityError:
        raise ApiError("conflict", "name_taken")


def _create(con, v: Viewer, e: sqlite3.Row, name: str) -> None:
    _open_now(e)
    _going(con, e, v.id)
    _consent(con, v.id)
    _free(con, e, v.id)
    _add(con, e, _new_team(con, e, name), v.id)


def _join(con, v: Viewer, e: sqlite3.Row, token: object) -> None:
    t = one(con, "SELECT * FROM event_teams WHERE token = ? AND event_id = ?", str(token or ""), e["id"])
    if not t:
        raise ApiError("not_found", "team_link")  # gone, replaced by a new one, or another event's link
    _open_now(e)
    if one(con, "SELECT 1 FROM registrations WHERE event_id = ? AND user_id = ? AND status = 'hold'", e["id"], v.id):
        _consent(con, v.id)  # a paid seat on hold: the link kept until the receipt is in (paid()), if the team has room now
        if one(con, "SELECT COUNT(*) FROM event_team_members WHERE team_id = ?", t["id"])[0] >= e["team_max"]:
            raise ApiError("full", "team_full")
        con.execute("UPDATE registrations SET team_want = ? WHERE event_id = ? AND user_id = ?", (t["token"], e["id"], v.id))
        return
    _going(con, e, v.id)
    _consent(con, v.id)
    _free(con, e, v.id)
    _add(con, e, t["id"], v.id)


def paid(con, rid: int) -> None:
    """The receipt is in (seats.add_receipt, under its lock): into the team the invite link was for, if it still has
    room; else the paid seat stays with no team ('-') and the bot says so."""
    r = one(con, "SELECT * FROM registrations WHERE id = ?", rid)
    if not r or not r["team_want"] or r["team_want"] == "-":
        return
    e = one(con, "SELECT * FROM events WHERE id = ?", r["event_id"])
    t = one(con, "SELECT * FROM event_teams WHERE token = ? AND event_id = ?", r["team_want"], e["id"])
    try:
        if not t or e["team_max"] is None:
            raise ApiError("not_found", "team_link")
        _open_now(e)
        _consent(con, r["user_id"])
        _free(con, e, r["user_id"])
        _add(con, e, t["id"], r["user_id"])  # its trigger clears team_want
    except ApiError:
        con.execute("UPDATE registrations SET team_want = '-' WHERE id = ?", (rid,))
        notify(con, r["user_id"], "team_missed", f"tm:{e['id']}:{core.now()}")


def signup(con, v: Viewer, eid: int, team: object, ref=None, phone=None, answers=None, wish=None, consent=None) -> dict:
    """Signing up for a team event in one tap: {"create": name}, {"join": token}, or nothing ("I have no team"). Under one
    lock with the registration: a full event (the waitlist) or a full team leaves no sign-up behind. Already signed up:
    the team part alone.
    consent: the version (CONSENT) the app sends when its sign-up tap showed the alert on what signing up to a team
    event means (signing up is the consent). Written with a ticket or a hold this tap made, never
    inferred: a tap on an existing sign-up, or one that lands on the waitlist, writes nothing."""
    if team is not None and not (isinstance(team, dict) and (isinstance(team.get("create"), str) or isinstance(team.get("join"), str))):
        raise ApiError("bad_input", "team")
    if consent is not None and consent != CONSENT:
        raise ApiError("bad_input", "consent")  # a version this server doesn't know: the line it showed isn't ours
    name = clean_name(team["create"]) if team and "create" in team else None
    sweep_holds(con)  # an expired hold isn't a sign-up: this tap makes a new one
    with tx(con):
        had = one(con, "SELECT 1 FROM registrations WHERE event_id = ? AND user_id = ? AND status IN ('going', 'hold', 'waitlist')", eid, v.id)
        out = register(con, v, eid, ref, phone, answers, wish, agrees=bool(consent))
        # a ticket or a hold only: the waitlist isn't a sign-up yet (promoted later, they're "hasn't agreed" and asked)
        if consent and not had and one(con, """SELECT 1 FROM registrations r JOIN events e ON e.id = r.event_id AND e.team_max IS NOT NULL
                WHERE r.event_id = ? AND r.user_id = ? AND r.status IN ('going', 'hold')""", eid, v.id):
            con.execute("INSERT OR REPLACE INTO team_consents (user_id, version, at) VALUES (?, ?, ?)", (v.id, CONSENT, core.now()))
        if team:
            e = _team_event(con, v, eid)
            if name is not None:
                _create(con, v, e, name)
            else:
                _join(con, v, e, team["join"])
    return {**out, "teamsConsent": consented(con, v.id)}  # the server's word: the app's /me follows it


def create(con, v: Viewer, eid: int, name: object) -> dict:
    """Signed up with no team yet: make one, captain of it."""
    need_student(v)
    n = clean_name(name)
    with tx(con):
        e = _team_event(con, v, eid)
        _create(con, v, e, n)
    return full(con, v, e)


def join(con, v: Viewer, eid: int, token: object) -> dict:
    need_student(v)
    with tx(con):
        e = _team_event(con, v, eid)
        _join(con, v, e, token)
    return full(con, v, e)


def _mine(con, v: Viewer, eid: int, captain: bool = False) -> tuple[sqlite3.Row, sqlite3.Row]:
    """(event, my team) before the start; captain: only its captain."""
    need_student(v)
    e = _team_event(con, v, eid)
    _open_now(e)
    t = one(con, "SELECT t.* FROM event_team_members m JOIN event_teams t ON t.id = m.team_id WHERE m.event_id = ? AND m.user_id = ?", eid, v.id)
    if not t:
        raise ApiError("not_found", "team")
    if captain and one(con, "SELECT user_id FROM event_team_members WHERE team_id = ? ORDER BY id LIMIT 1", t["id"])[0] != v.id:
        raise ApiError("forbidden", "captain")
    return e, t


def leave(con, v: Viewer, eid: int) -> dict:
    """Out of my team, still signed up (no team yet). A captain's role passes to who came next."""
    with tx(con):
        e, _ = _mine(con, v, eid)
        con.execute("DELETE FROM event_team_members WHERE event_id = ? AND user_id = ?", (eid, v.id))
    return full(con, v, e)


def edit(con, v: Viewer, eid: int, body: dict) -> dict:
    """The captain's: rename ("name") and "find us teammates" ("open")."""
    if not isinstance(body, dict) or not ("name" in body or "open" in body) or "open" in body and not isinstance(body["open"], bool):
        raise ApiError("bad_input")
    name = clean_name(body["name"]) if "name" in body else None
    with tx(con):
        e, t = _mine(con, v, eid, captain=True)
        if name is not None and name != t["name"]:
            try:
                con.execute("UPDATE event_teams SET name = ?, name_key = ? WHERE id = ?", (name, name_key(name), t["id"]))
            except sqlite3.IntegrityError:
                raise ApiError("conflict", "name_taken")
        if "open" in body:
            con.execute("UPDATE event_teams SET open = ? WHERE id = ?", (int(body["open"]), t["id"]))
    return full(con, v, e)


def new_link(con, v: Viewer, eid: int) -> dict:
    """The captain's "New link": a fresh token; the old link stops working (sent too far, say)."""
    with tx(con):
        e, t = _mine(con, v, eid, captain=True)
        con.execute("UPDATE event_teams SET token = ? WHERE id = ?", (secrets.token_hex(12), t["id"]))
    return full(con, v, e)


def remove(con, v: Viewer, eid: int, uid: int) -> dict:
    """The captain takes someone off the team; they stay signed up with no team, and the bot tells them. Not after the
    sign-up deadline: a paid player kicked at the last minute would have no time to be placed."""
    with tx(con):
        e, t = _mine(con, v, eid, captain=True)
        if e["reg_until"] and e["reg_until"] <= core.now():
            raise ApiError("closed", "locked")
        if uid == v.id or not con.execute("DELETE FROM event_team_members WHERE team_id = ? AND user_id = ?", (t["id"], uid)).rowcount:
            raise ApiError("not_found")
        notify(con, uid, "team_removed", f"tr:{eid}:{core.now()}")
    return full(con, v, e)


# the other domains', imported last: they import evteams.py, which imports this one
from . import core, fchannel  # noqa: E402
from .seats import notify, sweep_holds  # noqa: E402
from .signup import register  # noqa: E402
