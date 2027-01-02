"""A recruitment round's interviews (casting.py is the round): the team adds time slots (one by one, groups, or an
open window), moves a slot's place, invites the shortlisted, who book a time in the app, calls them over while a window
is on, and marks who came. The bot sends the invitation, a nudge after 48 hours and the reminders."""
from __future__ import annotations

import json
import re
import unicodedata

from .casting import OPEN_CAP, _app, _cap, _get, _mins
from .db import tx
from .logic.core import at, day_start
from .logic import PERSON_COLS, ApiError, Viewer, _may, can, log_action, need_student, notify, now, one, person_ref, rows

def add_slots(con, v: Viewer, rid: int, body: dict) -> list[dict]:
    """A day's slots: from..to every `minutes`, each for `capacity` people (1: one by one, more: a group), at `place`.
    An open window ("just come between 2 and 6"): minutes = the whole from..to, one slot for up to 500."""
    r = _get(con, rid)
    _may(con, v, r["org_id"], "casting")
    if r["status"] == "done":
        raise ApiError("closed")
    try:
        start, end = at(str(body["date"]), str(body["from"])), at(str(body["date"]), str(body["to"]))
        minutes, cap, place = int(body["minutes"]), int(body.get("capacity") or 1), " ".join(str(body.get("place") or "").split())
    except (KeyError, TypeError, ValueError):
        raise ApiError("bad_input")
    # an open window: the whole from..to as one slot, longer than an interview or for more than a group
    wide = minutes if start + minutes * 60 == end and (minutes > 180 or cap > 50) else None
    if not ((wide or 5 <= minutes <= 180 and 1 <= cap <= 50) and len(place) <= 120 and now() < start < end <= start + 14 * 3600):
        raise ApiError("bad_input")
    with tx(con):
        _may(con, v, r["org_id"], "casting")
        t = start
        while t + minutes * 60 <= end:
            if not one(con, "SELECT 1 FROM round_slots WHERE round_id = ? AND starts_at = ? AND place = ?", rid, t, place):
                con.execute("INSERT INTO round_slots (round_id, starts_at, minutes, capacity, place) VALUES (?, ?, ?, ?, ?)", (rid, t, min(minutes, 180), 50 if wide else cap, place))
                if wide:
                    con.execute("INSERT INTO round_wide (slot_id, minutes) VALUES (last_insert_rowid(), ?)", (wide,))
            t += minutes * 60
    return slots(con, v, rid)


def _team_slot(con, v: Viewer, sid: int):
    """A slot with its round's club and status, for the club's casting team only."""
    s = one(con, """SELECT s.*, r.org_id, r.status AS rstatus, (SELECT minutes FROM round_wide w WHERE w.slot_id = s.id) AS wide
        FROM round_slots s JOIN rounds r ON r.id = s.round_id WHERE s.id = ?""", sid)
    if not s:
        raise ApiError("not_found")
    _may(con, v, s["org_id"], "casting")
    return s


def drop_slot(con, v: Viewer, sid: int) -> list[dict]:
    """A slot nobody booked goes (a booked one stays: the person would lose their time silently)."""
    with tx(con):  # its waiting place notices go with it: SQLite may hand the id to the next slot made
        s = _team_slot(con, v, sid)
        if one(con, "SELECT 1 FROM round_apps WHERE slot_id = ? AND stage != 'withdrawn'", sid):  # under the lock: a booking a moment ago stands
            raise ApiError("conflict")
        con.execute("DELETE FROM round_slots WHERE id = ?", (sid,))
        con.execute("DELETE FROM bot_outbox WHERE kind = 'round_place' AND sent_at IS NULL AND ref LIKE ?", (f"ivp:%:{sid}:%",))
        con.execute("DELETE FROM bot_outbox WHERE kind = 'round_call' AND sent_at IS NULL AND ref LIKE ?", (f"ivc:%:{sid}:%",))
    return slots(con, v, s["round_id"])


NO_LINK = re.compile(r"http|www\.|t\.me|@|://", re.I)  # a slot's new place goes into the bot's message: no link, no ping
# "example.com", "a.kz" by their ending; never a room like "aud. 305", "b.2", "1.5 floor", "Eng.Lab 305"
DOMAIN = re.compile(r"\b[a-z0-9-]+\.(?:com|kz|ru|org|net|me|io|app|link|gg|ly|cc|co|info|xyz|site|online|su|by|uz|dev|edu)\b", re.I)
# per Almaty day; a day of interviews is many slots, and moving it edits each one
PLACE_NOTICES = 3  # place changes of a slot its booked hear about, and of a round those with no time yet; more still save, quietly
PLACE_EDITS = 8    # place changes a slot may save at all


def _plain_place(raw) -> str:
    """A slot's place as the bot may quote it: one line, no invisible or direction characters, no link, no mention."""
    if not isinstance(raw, str) or any(unicodedata.category(c) in ("Cc", "Cf") for c in raw):
        raise ApiError("bad_input")
    place = unicodedata.normalize("NFKC", " ".join(raw.split()))  # kept as checked: fullwidth "305" is the same room
    if not 0 < len(place) <= 120 or NO_LINK.search(place) or DOMAIN.search(place):
        raise ApiError("bad_input")
    return place


_ENDS = "s.starts_at + COALESCE((SELECT minutes FROM round_wide w WHERE w.slot_id = s.id), s.minutes) * 60"


def _full(con, s) -> bool:
    taken = one(con, "SELECT COUNT(*) FROM round_apps WHERE slot_id = ? AND stage != 'withdrawn'", s["id"])[0]
    return taken >= (OPEN_CAP if one(con, "SELECT 1 FROM round_wide WHERE slot_id = ?", s["id"]) else s["capacity"])


def place_slot(con, a, sid: int):
    """The edited slot a place notice names, as it is now, if the notice still holds for this application: the slot
    hasn't ended, and it is theirs, or they are invited with no time and it has room. None: nothing to tell."""
    s = one(con, f"SELECT s.*, {_ENDS} AS ends FROM round_slots s WHERE s.id = ? AND s.round_id = ? AND {_ENDS} > ?", sid, a["round_id"], now())
    if not s or a["slot_id"] and a["slot_id"] != sid or not a["slot_id"] and (not a["invited_at"] or _full(con, s)):
        return None
    return s


def set_place(con, v: Viewer, sid: int, body: dict) -> dict:
    """The venue moved: a slot's place changes; the shortlisted it concerns (booked on it, or
    invited with no time while it has room) hear it once from the bot, a couple of minutes later from what is current
    then, so a few quick edits are one message per slot. notice: 'sent', 'limit' (the day's notices are used up: saved,
    nobody told) or 'none'. Checked and written under the write lock (tx is BEGIN IMMEDIATE): a removed organizer, a
    round finished or a slot ended meanwhile never slips through."""
    place = _plain_place(body.get("place"))
    with tx(con):
        s = _team_slot(con, v, sid)
        if s["rstatus"] == "done" or s["starts_at"] + _mins(s) * 60 <= now():
            raise ApiError("closed")
        rid = s["round_id"]
        if place == s["place"]:
            return {"slots": slots(con, v, rid), "notice": "none"}
        day = day_start(now())
        edits, used, round_used = one(con, """SELECT COALESCE(SUM(json_extract(data, '$.slot') = ?), 0),
            COALESCE(SUM(json_extract(data, '$.slot') = ? AND json_extract(data, '$.told') = 1), 0), COALESCE(SUM(json_extract(data, '$.told') = 1), 0)
            FROM audit_log WHERE target = ? AND action = 'round_place' AND at >= ?""", sid, sid, f"round:{rid}", day)
        if edits >= PLACE_EDITS:
            raise ApiError("rate_limited")
        con.execute("UPDATE round_slots SET place = ? WHERE id = ?", (place, sid))
        room = not _full(con, s)
        told = covered = limited = quiet = False
        for a in rows(con, """SELECT id, user_id, slot_id FROM round_apps WHERE round_id = ? AND stage = 'next' AND sent_at IS NULL
                AND (slot_id = ? OR slot_id IS NULL AND invited_at IS NOT NULL AND ?)""", rid, sid, room):
            mine = f"ivp:{a['id']}:{sid}:%"
            # one message waiting per applicant and slot: it renders the slot as it is when it goes, so it carries this edit too
            if one(con, "SELECT 1 FROM bot_outbox WHERE kind = 'round_place' AND ref LIKE ? AND sent_at IS NULL AND error IS NULL", mine):
                covered = True
            elif a["slot_id"] and used >= PLACE_NOTICES:
                limited = True  # someone booked goes to the old place unless the team tells them
            elif not a["slot_id"] and round_used >= PLACE_NOTICES:
                quiet = True  # they see the place when they pick a time
            else:
                n = one(con, "SELECT COUNT(*) FROM bot_outbox WHERE kind = 'round_place' AND ref LIKE ?", mine)[0]
                # the place before it: edited back to that before it goes, the row says nothing (outbox._render)
                notify(con, a["user_id"], "round_place", f"ivp:{a['id']}:{sid}:{n}", json.dumps({"was": s["place"]}, ensure_ascii=False), after=now() + 120)
                told = True
        log_action(con, v.id, "round_place", f"round:{rid}", json.dumps({"slot": sid, "old": s["place"], "new": place, "told": int(told)}, ensure_ascii=False))
        return {"slots": slots(con, v, rid), "notice": "limit" if limited else "sent" if told or covered else "limit" if quiet else "none"}


CALL_AHEAD = 2 * 3600  # "come over" from two hours before a window until it ends
# whom a "come over" reaches: shortlisted, invited, no result yet, not marked as came; booked on any window or none
_CALLED = "stage = 'next' AND sent_at IS NULL AND invited_at IS NOT NULL AND came IS NOT 1"


def _callable(s) -> bool:
    return s["starts_at"] - CALL_AHEAD <= now() < s["starts_at"] + _mins(s) * 60


def call_ref(a_id: int, s) -> str:
    """ivc:<application>:<slot>:<start>: the start too, so a new slot that gets a dropped one's id is a new window."""
    return f"ivc:{a_id}:{s['id']}:{s['starts_at']}"


def call_holds(a, s) -> bool:
    """The bot's check when it sends: still someone to call, the window not over."""
    return bool(s and a["stage"] == "next" and not a["sent_at"] and a["invited_at"] and a["came"] != 1 and _callable(s))


def call_slot(con, v: Viewer, sid: int) -> dict:
    """The team is at the window now (a club lead, Nov 19: "I'm here, come over"): every shortlisted without a result
    hears it from the bot once per window, a fixed template (the club, the window, its place). queued: how many now."""
    with tx(con):
        s = _team_slot(con, v, sid)
        if s["rstatus"] == "done" or not _callable(s):
            raise ApiError("closed")
        queued = 0
        for a in rows(con, f"SELECT id, user_id FROM round_apps WHERE round_id = ? AND {_CALLED}", s["round_id"]):
            queued += con.execute("INSERT OR IGNORE INTO bot_outbox (user_id, kind, ref, send_after) VALUES (?, 'round_call', ?, ?)",
                                (a["user_id"], call_ref(a["id"], s), now())).rowcount
        log_action(con, v.id, "round_call", f"round:{s['round_id']}", json.dumps({"slot": sid, "queued": queued}))
        return {"queued": queued, "slots": slots(con, v, s["round_id"])}


def slots(con, v: Viewer, rid: int) -> list[dict]:
    """The round's slots in time order: the team sees who booked each (and whether they came); an invited applicant the
    coming ones with room left, and their own."""
    r = _get(con, rid)
    team = can(con, v, r["org_id"], "casting")
    mine = None if team else one(con, "SELECT * FROM round_apps WHERE round_id = ? AND user_id = ? AND stage != 'withdrawn'", rid, v.id)
    if not team and not (mine and mine["invited_at"]):
        raise ApiError("forbidden")
    booked: dict[int, list] = {}
    for a in rows(con, f"""SELECT a.id AS app, a.slot_id, a.came, {PERSON_COLS} FROM round_apps a JOIN users u ON u.id = a.user_id
            JOIN students s ON s.user_id = u.id WHERE a.round_id = ? AND a.slot_id IS NOT NULL AND a.stage != 'withdrawn'""", rid):
        booked.setdefault(a["slot_id"], []).append(a)
    calls: dict[tuple, dict] = {}  # a window's "come over": whom it went to and how it went; read once for all rows
    reach: set = set()
    if team:
        for ref, aid, sent, error in rows(con, """SELECT b.ref, a.id, b.sent_at, b.error FROM bot_outbox b
                JOIN round_apps a ON a.user_id = b.user_id AND a.round_id = ? WHERE b.kind = 'round_call'""", rid):
            app, sid, t = (int(x) for x in ref.split(":")[1:4])
            if app == aid:  # this round's application, not the same person's in another round
                # told: what Telegram took; waiting: still in the queue; a failed one (no DMs, blocked) is neither
                calls.setdefault((sid, t), {})[app] = "told" if sent else None if error else "waiting"
        reach = {a[0] for a in rows(con, f"SELECT id FROM round_apps WHERE round_id = ? AND {_CALLED}", rid)}
    out = []
    for s in rows(con, "SELECT s.*, (SELECT minutes FROM round_wide w WHERE w.slot_id = s.id) AS wide FROM round_slots s WHERE s.round_id = ? ORDER BY s.starts_at", rid):
        people = booked.get(s["id"], [])
        x = {"id": s["id"], "startsAt": s["starts_at"], "minutes": _mins(s), "capacity": _cap(s), "place": s["place"],
             "left": _cap(s) - len(people)}
        if team:
            x["people"] = [{"appId": a["app"], "person": person_ref(a), "fullName": f"{a['last_name']} {a['first_name']}".strip(),
                            "showed": None if a["came"] is None else bool(a["came"])} for a in people]
            # a coming window shows the button dim with its opening time, so the team knows it's there
            if now() < s["starts_at"] + _mins(s) * 60 and r["status"] != "done":
                went = calls.get((s["id"], s["starts_at"]), {})
                x["call"] = {"told": sum(w == "told" for w in went.values()), "waiting": sum(w == "waiting" for w in went.values()),
                             "tried": len(went), "left": len(reach - went.keys())}
                if not _callable(s):
                    x["call"]["opensAt"] = s["starts_at"] - CALL_AHEAD
        elif s["id"] == mine["slot_id"]:
            x["mine"] = True
        elif x["left"] <= 0 or s["starts_at"] <= now():
            continue
        out.append(x)
    return out


def invite(con, v: Viewer, rid: int) -> dict:
    """The shortlisted (next) not invited yet hear from the bot: pick an interview time; a nudge in 48 hours if they haven't."""
    n = 0
    with tx(con):  # the right checked under the lock, as send()
        r = _get(con, rid)
        _may(con, v, r["org_id"], "casting")
        if r["status"] == "done":
            raise ApiError("closed")
        if not one(con, "SELECT 1 FROM round_slots WHERE round_id = ? AND starts_at > ?", rid, now()):
            raise ApiError("conflict", "no_slots")
        for a in rows(con, "SELECT id, user_id FROM round_apps WHERE round_id = ? AND stage = 'next' AND invited_at IS NULL", rid):
            con.execute("UPDATE round_apps SET invited_at = ? WHERE id = ?", (now(), a["id"]))
            notify(con, a["user_id"], "round_interview", f"iv:{a['id']}")
            notify(con, a["user_id"], "round_iv_nudge", f"ivn:{a['id']}", after=now() + 48 * 3600)
            n += 1
    return {"invited": n}


def nudge_now(con, rid: int, dry: bool = False) -> int:
    """By hand (admin round-nudge): the 48-hour "pick a time" nudge of a round goes now to the invited who haven't
    picked one, e.g. when the first time is sooner than the nudge. Once each: it is the same outbox row."""
    q = """FROM bot_outbox WHERE kind = 'round_iv_nudge' AND sent_at IS NULL AND error IS NULL AND send_after > ?
        AND CAST(substr(ref, 5) AS INTEGER) IN (SELECT id FROM round_apps WHERE round_id = ? AND stage = 'next' AND slot_id IS NULL)"""
    if dry:
        return one(con, "SELECT COUNT(*) " + q, now(), rid)[0]
    with tx(con):
        return con.execute("UPDATE bot_outbox SET send_after = ? WHERE id IN (SELECT id " + q + ")", (now(), now(), rid)).rowcount


def book(con, v: Viewer, rid: int, body: dict) -> list[dict]:
    """An invited applicant takes a time (or gives it up: null) while it has room and hasn't started. The bot reminds
    them the evening before (19:00) and an hour before."""
    need_student(v)
    sid = body.get("slotId")
    if sid is not None and (not isinstance(sid, int) or isinstance(sid, bool)):
        raise ApiError("bad_input")
    with tx(con):
        r = _get(con, rid)
        if r["status"] == "done":
            raise ApiError("closed")
        a = one(con, "SELECT * FROM round_apps WHERE round_id = ? AND user_id = ? AND stage != 'withdrawn'", rid, v.id)
        if not a or not a["invited_at"]:
            raise ApiError("forbidden")
        if a["came"] is not None or a["slot_id"] and one(con,
                "SELECT 1 FROM round_slots WHERE id = ? AND starts_at <= ?", a["slot_id"], now()):
            raise ApiError("closed")  # a started or marked interview keeps its booking and reminders
        if a["sent_at"]:  # told: their result stands, the time is for those still waiting
            raise ApiError("closed")
        con.execute("DELETE FROM bot_outbox WHERE kind = 'round_iv_remind' AND ref LIKE ? AND sent_at IS NULL", (f"ivr:{a['id']}:%",))
        if sid is None:
            con.execute("UPDATE round_apps SET slot_id = NULL WHERE id = ?", (a["id"],))
        else:
            s = one(con, "SELECT s.*, (SELECT minutes FROM round_wide w WHERE w.slot_id = s.id) AS wide FROM round_slots s WHERE s.id = ? AND s.round_id = ? AND s.starts_at > ?", sid, rid, now())
            taken = one(con, "SELECT COUNT(*) FROM round_apps WHERE slot_id = ? AND id != ? AND stage != 'withdrawn'", sid, a["id"])[0] if s else 0
            if not s or taken >= _cap(s):
                raise ApiError("full")
            con.execute("UPDATE round_apps SET slot_id = ? WHERE id = ?", (sid, a["id"]))
            eve = day_start(s["starts_at"]) - 5 * 3600  # 19:00 the day before, Almaty: five hours before its midnight
            for t, tag in ((eve, "eve"), (s["starts_at"] - 3600, "hour")):
                if t > now():
                    notify(con, v.id, "round_iv_remind", f"ivr:{a['id']}:{sid}:{tag}", after=t)
    return slots(con, v, rid)


def showed(con, v: Viewer, app_id: int, body: dict) -> dict:
    """The team marks whether they came to the interview (null: not yet known)."""
    with tx(con):
        a = _app(con, v, app_id)
        came = body.get("came")
        if came not in (True, False, None):
            raise ApiError("bad_input")
        con.execute("UPDATE round_apps SET came = ? WHERE id = ?", (None if came is None else int(came), a["id"]))
    return {"showed": came}
