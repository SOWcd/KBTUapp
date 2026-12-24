"""Interview availability, booking and the admissions team's schedule."""
from __future__ import annotations

import json
import time
from ..db import tx
from . import core
from .core import ApiError, Viewer, one, rows
from . import ako


def _teams(con, oid: int, s) -> str | None:
    """A slot's meeting link: its own, else its day's in Almaty."""
    if s["teams"]:
        return s["teams"]
    d = one(con, "SELECT teams FROM ako_days WHERE org_id = ? AND day = ?", oid, time.strftime("%Y-%m-%d", time.gmtime(s["starts_at"] + core.TZ)))
    return d["teams"] if d else None


def _booked(con, ids) -> dict[int, int]:
    """Seats held: everyone on a slot but idle drafts."""
    ids = list(ids)
    return {r[0]: r[1] for r in rows(con, f"""SELECT slot_id, COUNT(*) FROM ako_apps WHERE slot_id IN ({core._qs(ids)})
        AND NOT ({ako._IDLE}) GROUP BY slot_id""", *ids, core.now() - ako.DRAFT_HOLD)} if ids else {}


def _release(con, sid: int) -> int:
    """Idle drafts give a slot's seats up (in the caller's write); then every holder left counts. How many hold it."""
    con.execute(f"UPDATE ako_apps SET slot_id = NULL WHERE slot_id = ? AND {ako._IDLE}", (sid, core.now() - ako.DRAFT_HOLD))
    return one(con, "SELECT COUNT(*) FROM ako_apps WHERE slot_id = ?", sid)[0]


def _free(con, a) -> list[dict]:
    """The times one may book: from CUTOFF on, with a seat left (my own time stays in the list, full or not)."""
    # my own time first among those at one start: the page shows it picked, never a twin beside it
    ss = rows(con, """SELECT id, starts_at, minutes, cap FROM ako_slots WHERE org_id = ? AND starts_at > ?
        ORDER BY starts_at, id IS NOT ?, id LIMIT 400""", a["org_id"], core.now() + ako.CUTOFF, a["slot_id"])
    taken = _booked(con, [s["id"] for s in ss])
    out: dict[int, dict] = {}
    for s in ss:
        if (taken.get(s["id"], 0) < s["cap"] or s["id"] == a["slot_id"]) and s["starts_at"] not in out:  # two interviewers at one time: one choice
            out[s["starts_at"]] = {"id": s["id"], "at": s["starts_at"], "minutes": s["minutes"]}
    return list(out.values())


def _take(con, a, slot: object, team: bool = False) -> None:
    """Book (or move to) a slot in this transaction: a seat must be left, and from CUTOFF on unless the team books (it
    may inside the cutoff, never over a seat); the old one frees in the same write."""
    s = ako._found(one(con, "SELECT id, starts_at, cap FROM ako_slots WHERE id = ? AND org_id = ?", ako._id(slot), a["org_id"]) if ako._id(slot) else None, "ako_slot")
    if s["id"] == a["slot_id"]:
        if not team:
            return
    elif not team and s["starts_at"] <= core.now() + ako.CUTOFF:
        raise ApiError("closed", "ako_slot_late")
    elif _release(con, s["id"]) >= s["cap"]:
        raise ApiError("full", "ako_slot_taken")
    con.execute("UPDATE ako_apps SET slot_id = ?, rebook = NULL, updated_at = ? WHERE id = ?", (s["id"], core.now(), a["id"]))


def add_slots(con, v: Viewer, oid: int, body: dict) -> None:
    """A day's interview times in one go: {day, times: ["10:00", ...], minutes, cap?, who?, teams?}. The day's Teams
    link is kept for the day (each slot may have its own later). A time already there for that interviewer is skipped."""
    ako._team(con, v, oid, manage=True)
    day, times = body.get("day"), body.get("times")
    minutes, cap = body.get("minutes", 30), body.get("cap", 1)
    if not isinstance(day, str) or not ako._DAY.fullmatch(day) or not isinstance(times, list) or not 1 <= len(times) <= 48 \
            or not all(isinstance(t, str) and ako._HM.fullmatch(t) for t in times) \
            or not isinstance(minutes, int) or not 5 <= minutes <= 240 or not isinstance(cap, int) or not 1 <= cap <= 50:
        raise ApiError("bad_input")
    teams = _meet(body.get("teams"))
    who = ako._line(body.get("who"), 80)
    try:
        starts = sorted({core.at(day, t) for t in times})
    except ValueError:
        raise ApiError("bad_input") from None
    if starts[0] <= core.now():
        raise ApiError("bad_input", "past")
    with tx(con):
        ako._team(con, v, oid, manage=True)
        for t in starts:
            con.execute("""INSERT OR IGNORE INTO ako_slots (org_id, starts_at, minutes, cap, who, created_by, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)""", (oid, t, minutes, cap, who, v.id, core.now()))
        if teams:
            con.execute("""INSERT INTO ako_days (org_id, day, teams) VALUES (?, ?, ?)
                ON CONFLICT (org_id, day) DO UPDATE SET teams = excluded.teams""", (oid, day, teams))


def _meet(x: object) -> str | None:
    """A Teams meeting link, or nothing: only Microsoft's hosts (the applicant taps it)."""
    s = x.strip() if isinstance(x, str) else ""
    if not s:
        return None
    if not ako._MEET.fullmatch(s) or core.online_url(s) is None:
        raise ApiError("bad_input", "teams")
    return s


def set_day(con, v: Viewer, oid: int, body: dict) -> None:
    """A day's Teams link (none: cleared)."""
    ako._team(con, v, oid, manage=True)
    day = body.get("day")
    if not isinstance(day, str) or not ako._DAY.fullmatch(day):
        raise ApiError("bad_input")
    teams = _meet(body.get("teams"))
    with tx(con):
        ako._team(con, v, oid, manage=True)
        if teams:
            con.execute("""INSERT INTO ako_days (org_id, day, teams) VALUES (?, ?, ?)
                ON CONFLICT (org_id, day) DO UPDATE SET teams = excluded.teams""", (oid, day, teams))
        else:
            con.execute("DELETE FROM ako_days WHERE org_id = ? AND day = ?", (oid, day))


def update_slot(con, v: Viewer, oid: int, sid: int, body: dict) -> None:
    """A slot's own Teams link, interviewer, or seats (never under those booked)."""
    with tx(con):
        ako._team(con, v, oid, manage=True)
        ako._found(one(con, "SELECT 1 FROM ako_slots WHERE id = ? AND org_id = ?", sid, oid))
        if "teams" in body:
            con.execute("UPDATE ako_slots SET teams = ? WHERE id = ?", (_meet(body["teams"]), sid))
        if "who" in body:
            con.execute("UPDATE ako_slots SET who = ? WHERE id = ?", (ako._line(body["who"], 80), sid))
        if "cap" in body:
            cap = body["cap"]
            if not isinstance(cap, int) or isinstance(cap, bool) or not 1 <= cap <= 50 \
                    or cap < _release(con, sid):
                raise ApiError("bad_input", "cap")
            con.execute("UPDATE ako_slots SET cap = ? WHERE id = ?", (cap, sid))


def drop_slot(con, v: Viewer, oid: int, sid: int, force: bool = False, reason: object = None) -> int:
    """A time removed: gone for applicants at once. A booked one only with force (the app asked first); its
    applicants read the reason on their page and pick again. Returns how many were booked."""
    with tx(con):
        ako._team(con, v, oid, manage=True)
        ako._found(one(con, "SELECT 1 FROM ako_slots WHERE id = ? AND org_id = ?", sid, oid))
        n = _release(con, sid)
        if n and not force:
            raise ApiError("conflict", "ako_slot_booked", {"booked": n})
        con.execute("UPDATE ako_apps SET rebook = ?, updated_at = ? WHERE slot_id = ?", (ako._line(reason, 200) or "-", core.now(), sid))
        con.execute("DELETE FROM ako_slots WHERE id = ?", (sid,))
        core.log_action(con, v.id, "ako_slot_drop", f"org:{oid}", json.dumps({"booked": n}))
    return n
