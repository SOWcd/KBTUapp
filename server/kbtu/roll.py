"""A roll call: the one way to mark who came. One tap in Studio or on an event's page starts a session and shows its
rotating QR on the organizer's own phone (checkin.py's session, codes, lease and scan: nothing new there). The event is
optional: with one, the title and the first list are its sign-ups; without, just a name. The list is pasted as text
(a name, optionally a student ID or @username per line). A scan that is a row of the list turns it green; anyone else
is kept as "not on the list" under their own name (their Telegram name until they sign in), and one tap puts them on a
row. One board: came / not yet / not on the list, a hand mark, a CSV into the organizer's chat, Finish."""
from __future__ import annotations

import json
import re
import secrets
import time

from . import checkin, logic, roster
from .logic import ApiError, Viewer, log_action, now, one, rows, tx
from .texts import ROLL_HEADER

ROWS = 1000        # a session's list
TEXT = 200_000     # one paste
NAME = 120


def parse(text: object) -> list[dict]:
    """A pasted list or CSV: a line per person, its cells split by ; , or a tab. A cell that is a student ID or an
    @username is that; the rest is the name. A header line, row numbers and empty lines go."""
    if not isinstance(text, str) or len(text) > TEXT:
        raise ApiError("bad_input", "too_big")
    out = []
    for line in text.splitlines():
        sid = tg = None
        words = []
        for cell in re.split(r"[;,\t]", line):
            cell = " ".join(cell.strip().strip("\"'").split())
            if not cell or cell.isdigit():
                continue
            if not sid and logic.STUDENT_ID.fullmatch(cell.upper()):
                sid = cell.upper()
            elif not tg and re.match(r"@|(?:https?://)?t(?:elegram)?\.me/", cell, re.I) and roster.tg_of(cell):
                tg = roster.tg_of(cell)
            else:
                words.append(cell)
        name = re.sub(r"^\d+[.)]\s*", "", " ".join(words))[:NAME]
        if words and words[0].casefold() in ROLL_HEADER and not sid and not tg:
            continue
        if name or sid or tg:
            out.append({"name": name or sid or "@" + tg, "sid": sid, "tg": tg})
    return out


def pick(xs: list, p) -> str | None:
    """The free row of the list that is this person, by what proves most: the event's own sign-up, a student ID, a
    Telegram username, then the name (two words shared, or the only row with that surname alone). A name counts only
    from a KBTU account (a Telegram name is anyone's to type); None: not on the list, the organizer may link it."""
    student = p["manual"] == 0
    sid = student and p["student_id"]
    tg = (p["tg_username"] or "").lower()
    # an ID is typed by anyone: a row with a real name takes it only from that name's own account
    by_id = lambda x: sid and x["student_id"] == sid and (x["full_name"] == sid or roster.same_person(x["full_name"], p["first_name"] or "", p["last_name"] or ""))
    for test in (lambda x: x["email"] == f"#u{p['id']}", by_id, lambda x: tg and x["tg"] == tg):
        if x := next((x for x in xs if test(x)), None):
            return x["door_key"]
    if not student or not p["last_name"]:
        return None
    free = [x for x in xs if not x["email"].startswith("#u") and (not sid or not x["student_id"])]  # another's ID: another person
    full = [x for x in free if roster.same_person(x["full_name"], p["first_name"] or "", p["last_name"])]
    last = roster._words(p["last_name"])
    lone = full or [x for x in free if len(w := roster._words(x["full_name"])) == 1 and w <= last]
    return lone[0]["door_key"] if len(lone) == 1 else None  # two rows fit: the organizer says which


def _free(con, sid: int) -> list:
    return rows(con, """SELECT door_key, email, full_name, student_id, tg FROM qr_expected x WHERE session_id = ?
        AND NOT EXISTS (SELECT 1 FROM qr_marks m WHERE m.session_id = x.session_id AND m.list_key = x.door_key)""", sid)


_PERSON = """SELECT u.id, u.tg_first_name, u.tg_last_name, u.tg_username, st.first_name, st.last_name, st.student_id, st.manual
    FROM users u LEFT JOIN students st ON st.user_id = u.id"""


def scanned(con, sid: int, uid: int) -> None:
    """checkin._mark, inside its transaction: this scan's row of the list, once (a link by hand is never moved)."""
    if one(con, "SELECT 1 FROM qr_marks WHERE session_id = ? AND user_id = ? AND list_key IS NULL", sid, uid):
        key = pick(_free(con, sid), one(con, _PERSON + " WHERE u.id = ?", uid))
        if key:
            con.execute("UPDATE qr_marks SET list_key = ? WHERE session_id = ? AND user_id = ?", (key, sid, uid))


def came(con, s, uid: int, t: int, by: int | None = None) -> None:
    """An event's roll call counts at its door: who holds a seat there is checked in once, as the door scanner does
    (medals, the rating ask), and only while its door is open; `by`: the organizer's hand. A free event seats a student
    with no seat on the spot (doorscan.spot_seat: the walk-in's rules), on a row of the list of their own; a paid seat
    with a flagged receipt waits for the door's own look (doorscan._held)."""
    e = s["roll_event_id"] and one(con, "SELECT * FROM events WHERE id = ?", s["roll_event_id"])
    if not e or logic.doorscan._admission_shut(con, e, t):
        return
    r = one(con, "SELECT id, checked_in_at FROM registrations WHERE event_id = ? AND user_id = ? AND status = 'going'", e["id"], uid)
    if not r and (r := logic.doorscan.spot_seat(con, e, uid, t)):
        # (a scan already on a row of a pasted list keeps it: no second row for the same person)
        if one(con, "SELECT 1 FROM qr_marks WHERE session_id = ? AND user_id = ? AND list_key IS NULL", s["id"], uid) \
                and one(con, "SELECT COUNT(*) FROM qr_expected WHERE session_id = ?", s["id"])[0] < ROWS:
            con.execute("INSERT OR IGNORE INTO qr_expected (session_id, email, full_name) VALUES (?, ?, ?)",
                        (s["id"], f"#u{uid}", _name(one(con, _PERSON + " WHERE u.id = ?", uid))))
            scanned(con, s["id"], uid)
    if r and not r["checked_in_at"] and not (e["price"] and not e["guest_list"] and logic.doorscan.flagged(con, r["id"])):
        logic.medals._came(con, e, uid, lambda: con.execute("UPDATE registrations SET checked_in_at = ?, checked_in_by = ?, checkin_manual = ?, updated_at = ? WHERE id = ?",
                                                             (t, by, int(by is not None), t, r["id"])))


def signs_up(con, s, t: int) -> bool:
    """This roll call seats a walk-in on the spot now (came): its scan by someone not signed in waits for the sign-in
    (checkin._mark says so; became_student seats them), instead of counting under a Telegram name."""
    e = s["roll_event_id"] and one(con, "SELECT * FROM events WHERE id = ?", s["roll_event_id"])
    return bool(e) and logic.doorscan.spot_open(con, e) and not logic.doorscan._admission_shut(con, e, t)


def _mine(con, v: Viewer, sid: int, door: bool = False):
    """A roll call I run (its club's events right, the app's admin); door: or whose door the volunteers ledger handed me
    (the board and Finish only: the list, its links and the CSV stay the organizers')."""
    s = checkin._mine(con, v, sid, cohost=False, door=door)
    if not s["roll"]:
        raise ApiError("not_found")
    return s


def _name(p) -> str:
    return " ".join(n for n in ((p["last_name"], p["first_name"]) if p["first_name"] else (p["tg_first_name"], p["tg_last_name"])) if n) or "?"


def start(con, key: bytes, v: Viewer, org: object, event: object, title: object) -> dict:
    """The one tap: my club's running roll call (this event's), else a new one, started. Whatever the event's status
    or day: it only names the session and gives the first list."""
    t = now()
    with tx(con):
        e = None
        if event is not None:
            e = isinstance(event, int) and one(con, "SELECT * FROM events WHERE id = ?", event)
            if not e:
                raise ApiError("not_found")
            org = e["org_id"]
        if not isinstance(org, int) or isinstance(org, bool):
            raise ApiError("bad_input")
        checkin._starts(con, v, org)
        x = one(con, "SELECT id FROM qr_sessions WHERE roll = 1 AND org_id = ? AND roll_event_id IS ? AND ended_at IS NULL ORDER BY id DESC",
                org, e and e["id"])
        if x:
            sid = x[0]
        else:
            name = (e["title"] if e else " ".join(str(title or "").split()))[:80] or "Roll call · " + time.strftime("%d %b", time.gmtime(t + 5 * 3600))
            sid = checkin._club(con, v, org, name, "all", t)  # its caps and log; the volunteers ledger's club: its meet (checkin.new)
            con.execute("UPDATE qr_sessions SET roll = 1, roll_event_id = ? WHERE id = ?", (e and e["id"], sid))
            if e:
                _seed(con, sid, e["id"])
        s = one(con, "SELECT * FROM qr_sessions WHERE id = ?", sid)
        if con.execute("UPDATE qr_sessions SET started_at = ?, lease_until = ? WHERE id = ? AND started_at IS NULL AND ended_at IS NULL",
                       (t, t + checkin.ROLL_LEASE, sid)).rowcount:
            logic.vol.started(con, s, v)
    return board(con, key, v, sid)


def _seed(con, sid: int, eid: int) -> None:
    """The event's list as the roll call starts: who holds a seat (matched by the account itself: '#u<id>', no ID or
    username copied) and the organizers' own guest list still waiting for its people."""
    for p in rows(con, _PERSON + " JOIN registrations r ON r.user_id = u.id AND r.event_id = ? AND r.status = 'going' LIMIT ?", eid, ROWS):
        con.execute("INSERT OR IGNORE INTO qr_expected (session_id, email, full_name) VALUES (?, ?, ?)", (sid, f"#u{p['id']}", _name(p)))
    left = ROWS - one(con, "SELECT COUNT(*) FROM qr_expected WHERE session_id = ?", sid)[0]
    for g in rows(con, "SELECT student_id, name, username FROM event_guests WHERE event_id = ? LIMIT ?", eid, max(left, 0)):
        known = logic.STUDENT_ID.fullmatch(g["student_id"] or "")
        if g["name"] or known:
            _add(con, sid, {"name": g["name"] or g["student_id"], "sid": g["student_id"] if known else None, "tg": (g["username"] or "").lower() or None})


def _add(con, sid: int, r: dict) -> None:
    con.execute("INSERT INTO qr_expected (session_id, email, full_name, student_id, tg) VALUES (?, ?, ?, ?, ?)",
                (sid, "#" + secrets.token_hex(8), r["name"], r["sid"], r["tg"]))  # '#…': no mail, so nothing keyed by mail finds it


def add_list(con, key: bytes, v: Viewer, sid: int, text: object) -> dict:
    """Paste more of the list (a row it already has is skipped), then every scan not on a row yet looks again."""
    found = parse(text)
    if not found:
        raise ApiError("bad_input", "no_rows")
    with tx(con):
        _mine(con, v, sid)
        have = {(x["full_name"].casefold(), x["student_id"], x["tg"]) for x in rows(con, "SELECT full_name, student_id, tg FROM qr_expected WHERE session_id = ?", sid)}
        new = []
        for r in found:
            k = (r["name"].casefold(), r["sid"], r["tg"])
            if k not in have:
                have.add(k)
                new.append(r)
        if len(have) > ROWS:
            raise ApiError("bad_input", "too_many")
        for r in new:
            _add(con, sid, r)
        free = _free(con, sid)  # once per paste: a row taken leaves it
        for p in rows(con, _PERSON + " JOIN qr_marks m ON m.user_id = u.id WHERE m.session_id = ? AND m.list_key IS NULL ORDER BY m.scanned_at", sid):
            if key := pick(free, p):
                con.execute("UPDATE qr_marks SET list_key = ? WHERE session_id = ? AND user_id = ?", (key, sid, p["id"]))
                free = [x for x in free if x["door_key"] != key]
        log_action(con, v.id, "roll_list", f"qr:{sid}", json.dumps({"n": len(new)}))
    return board(con, key, v, sid, lease=False)


def clear_list(con, key: bytes, v: Viewer, sid: int) -> dict:
    """The list gone (a wrong paste): its hand marks with it (the table's trigger), every scan back to "not on the list"."""
    with tx(con):
        _mine(con, v, sid)
        con.execute("DELETE FROM qr_expected WHERE session_id = ?", (sid,))
        con.execute("UPDATE qr_marks SET list_key = NULL WHERE session_id = ?", (sid,))
        log_action(con, v.id, "roll_list", f"qr:{sid}", json.dumps({"n": 0}))
    return board(con, key, v, sid, lease=False)


def hand(con, key: bytes, v: Viewer, sid: int, row: object, on: bool) -> dict:
    """A row of the list marked by hand (someone with no phone), or that mark taken back; a scan is never undone here."""
    with tx(con):
        s = _mine(con, v, sid)
        x = isinstance(row, str) and one(con, "SELECT email FROM qr_expected WHERE session_id = ? AND door_key = ?", sid, row)
        if not x:
            raise ApiError("not_found")
        u, t = re.fullmatch(r"#u(\d+)", x["email"]), now()  # u: an event's sign-up row (_seed), that account
        if on:
            if con.execute("INSERT OR IGNORE INTO qr_hand_marks (session_id, who, marked_by, at) VALUES (?, ?, ?, ?)", (sid, "x" + row, v.id, t)).rowcount and u:
                came(con, s, int(u[1]), t, v.id)
        else:
            h = one(con, "SELECT marked_by, at FROM qr_hand_marks WHERE session_id = ? AND who = ?", sid, "x" + row)
            con.execute("DELETE FROM qr_hand_marks WHERE session_id = ? AND who = ?", (sid, "x" + row))
            r = h and u and s["roll_event_id"] and one(con, """SELECT id FROM registrations WHERE event_id = ? AND user_id = ? AND checkin_manual = 1
                AND checked_in_by = ? AND checked_in_at = ?""", s["roll_event_id"], int(u[1]), h["marked_by"], h["at"])
            if r:  # the check-in this hand mark made (came), taken back with it
                logic.medals._uncame(con, s["roll_event_id"], int(u[1]), lambda: con.execute("""UPDATE registrations SET checked_in_at = NULL,
                    checked_in_by = NULL, checkin_manual = 0, updated_at = ? WHERE id = ?""", (t, r["id"])))
        log_action(con, v.id, "checkin_hand" if on else "checkin_unhand", f"qr:{sid}", json.dumps({"who": "x"}))
    return board(con, key, v, sid, lease=False)


def link(con, key: bytes, v: Viewer, sid: int, uid: object, row: object) -> dict:
    """The organizer's tap: this scan is that row of the list (None: no row, back to "not on the list")."""
    with tx(con):
        _mine(con, v, sid)
        if not isinstance(uid, int) or not one(con, "SELECT 1 FROM qr_marks WHERE session_id = ? AND user_id = ?", sid, uid):
            raise ApiError("not_found")
        if row is not None:
            if not isinstance(row, str) or not one(con, "SELECT 1 FROM qr_expected WHERE session_id = ? AND door_key = ?", sid, row):
                raise ApiError("not_found")
            if one(con, "SELECT 1 FROM qr_marks WHERE session_id = ? AND list_key = ? AND user_id != ?", sid, row, uid):
                raise ApiError("conflict", "taken")
        con.execute("UPDATE qr_marks SET list_key = ? WHERE session_id = ? AND user_id = ?", (row, sid, uid))
        log_action(con, v.id, "roll_link", f"user:{uid}", json.dumps({"session": sid, "on": row is not None}))
    return board(con, key, v, sid, lease=False)


def finish(con, key: bytes, v: Viewer, sid: int) -> dict:
    _mine(con, v, sid, door=True)
    checkin.control(con, key, v, sid, "finish")
    return board(con, key, v, sid, lease=False)


def board(con, key: bytes, v: Viewer, sid: int, lease: bool = True) -> dict:
    """The one screen: the session's QR (each read renews its lease: the board is what shows it), the list's rows with
    who came (by a scan, by hand), and the scans on no row.
    ponytail: the whole board every poll (a 1000-row list is ~60 KB); a `since` cursor if lists that long get common."""
    s = _mine(con, v, sid, door=True)
    if lease:
        checkin._lease(con, sid)
    marks = rows(con, _PERSON.replace("SELECT", "SELECT m.scanned_at, m.list_key,", 1) + " JOIN qr_marks m ON m.user_id = u.id WHERE m.session_id = ? ORDER BY m.scanned_at DESC", sid)
    hands = dict(rows(con, "SELECT substr(who, 2), at FROM qr_hand_marks WHERE session_id = ? AND who LIKE 'x%'", sid))
    by_row = {m["list_key"]: m for m in marks if m["list_key"]}
    out = []
    for x in rows(con, "SELECT door_key, full_name, student_id, tg FROM qr_expected WHERE session_id = ? ORDER BY full_name COLLATE NOCASE", sid):
        k, m = x["door_key"], by_row.get(x["door_key"])
        out.append({"key": k, "name": x["full_name"], "note": x["student_id"] or (x["tg"] and "@" + x["tg"]) or None, "user": m and m["id"],
                    "at": m["scanned_at"] if m else hands.get(k), "how": "scan" if m else "hand" if k in hands else None})
    keys = {x["key"] for x in out}
    st = checkin._state(con, key, one(con, "SELECT * FROM qr_sessions WHERE id = ?", sid))
    return {"session": sid, "org": s["org_id"], "event": s["roll_event_id"], "title": s["title"], "started": st["started"], "ended": st["ended"],
            "param": st["param"], "next": st["next"], "rows": out,
            "other": [{"user": m["id"], "name": _name(m), "note": m["tg_username"] and "@" + m["tg_username"], "at": m["scanned_at"], "student": m["manual"] == 0}
                      for m in marks if m["list_key"] not in keys]}


def export(con, key: bytes, v: Viewer, sid: int) -> tuple[str, str, dict]:
    """The board as the CSV's rows, for the asker's chat with the bot: (their language, the title, the board)."""
    with tx(con):  # recheck the request's Telegram before reading names for an external send
        _mine(con, v, sid)  # the names leave the app: the organizers only, never the ledger's door holder
        logic.core.export_attempt(con, v)
        b = board(con, key, v, sid, lease=False)
        log_action(con, v.id, "checkin_csv", f"qr:{sid}")  # names: who took the list is on record
        return one(con, "SELECT lang FROM users WHERE id = ?", v.id)[0], b["title"], b
