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
from functools import lru_cache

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


# "son of" / "daughter of", over roster._words' spelling: the end of a patronymic, or a word of its own after the father's name
_SON = "uli|ulu|[gk]izi|[ou]gl[iu]|tegi"
_PATRONYMIC = re.compile(rf".(?:ich|[eo]vna|ichna|{_SON})$")


@lru_cache(maxsize=8192)  # as roster._words: a whole list's names on a scan
def _names(s: str | None) -> frozenset[str]:
    """roster._words with a patronymic (or a surname made as one) always one word: "Serik uly" is "Serikuly", and "o'g'li" is "ogli"."""
    return roster._words("".join(("" if re.fullmatch(_SON, "".join(roster._words(w))) else " ") + w for w in re.sub("['`\u2018\u2019\u02bb\u02bc]", "", s or "").split()))


def _full_name(sheet: str, p) -> bool:
    """A guest list's name is all this account's: the surname and a first name on it, and any other word a patronymic by
    its ending (never by the account's middle name: the student types that one). "Sarsenov Ali Bek" is not Ali Bek's ticket."""
    words, last, first = _names(sheet), _names(p["last_name"]), _names(p["first_name"])
    return bool(last <= words and first & words) and all(_PATRONYMIC.search(w) for w in words - last - first)


def pick(xs: list, p) -> str | None:
    """The free row of the list that is this person, by what proves most: the event's own sign-up, a student ID, a
    Telegram username, then the name (two words shared, or the only row with that surname alone; a guest list's row,
    a ticket, only by the full name: _full_name). A name counts only
    from a KBTU account (a Telegram name is anyone's to type); None: not on the list, the organizer may link it."""
    student = p["manual"] == 0
    sid = student and p["student_id"]
    tg = (p["tg_username"] or "").lower()
    # an ID is typed by anyone: a row with a real name takes it only from that name's own account
    # a guest-list row ('#g') still here by its ID or username alone is one the app refused them (guests.claim*: another surname)
    guest = lambda x: x["email"].startswith("#g")
    mine, last = _names(p["first_name"]) | _names(p["last_name"]), _names(p["last_name"])
    named = lambda x: len(_names(x["full_name"]) & mine) >= 2
    by_id = lambda x: sid and x["student_id"] == sid and (x["full_name"] == sid and not guest(x) or named(x))
    for test in (lambda x: x["email"] == f"#u{p['id']}", by_id, lambda x: tg and x["tg"] == tg and not guest(x)):
        if x := next((x for x in xs if test(x)), None):
            return x["door_key"]
    if not student or not p["last_name"]:
        return None
    # another's ID: another person; another's username too on a guest list (a pasted one may be an old handle)
    free = [x for x in xs if not x["email"].startswith("#u") and (not sid or not x["student_id"]) and (not tg or not guest(x) or not x["tg"] or x["tg"] == tg)]
    full = [x for x in free if named(x)]
    lone = full or [x for x in free if not guest(x) and len(w := _names(x["full_name"])) == 1 and w <= last]
    # two rows fit, or a guest's name only in part: the organizer says who it is
    return lone[0]["door_key"] if len(lone) == 1 and (not guest(lone[0]) or _full_name(lone[0]["full_name"], p)) else None


def _free(con, sid: int) -> list:
    """The rows nobody is on yet; never the event's guest list's (_guest_row)."""
    return rows(con, """SELECT door_key, email, full_name, student_id, tg FROM qr_expected WHERE session_id = ? AND email NOT LIKE '#g%'
        AND door_key NOT IN (SELECT list_key FROM qr_marks WHERE session_id = ? AND list_key IS NOT NULL)""", sid, sid)


def seatless(con, eid: int, uid: int | None = None) -> None:
    """This person's seat or check-in is taken back (None: the draft is published, its scans were a try): their scan at
    the event's roll calls, a finished one too (checkin.GRACE), lets nobody in and counts nowhere. A row of the guest list is a seat of its own and stays."""
    con.execute("""UPDATE qr_marks SET list_key = NULL, done_at = NULL WHERE user_id = COALESCE(?, user_id)
        AND session_id IN (SELECT id FROM qr_sessions WHERE roll_event_id = ?)
        AND NOT EXISTS (SELECT 1 FROM qr_expected x WHERE x.door_key = qr_marks.list_key AND x.email LIKE '#g%')""", (uid, eid))
    # and the seat's own row ticked by hand (a running roll call loses the whole row: signup._seat_out)
    con.execute("""DELETE FROM qr_hand_marks WHERE who IN (SELECT 'x' || x.door_key FROM qr_expected x JOIN qr_sessions s ON s.id = x.session_id
        WHERE s.roll_event_id = ? AND x.email LIKE '#u%' AND x.email = COALESCE('#u' || ?, x.email))""", (eid, uid))


_PERSON = """SELECT u.id, u.tg_first_name, u.tg_last_name, u.tg_username, st.first_name, st.last_name, st.student_id, st.manual
    FROM users u LEFT JOIN students st ON st.user_id = u.id"""


def scanned(con, sid: int, uid: int) -> None:
    """This scan's row of the list, once (a link by hand is never moved)."""
    if one(con, "SELECT 1 FROM qr_marks WHERE session_id = ? AND user_id = ? AND list_key IS NULL", sid, uid):
        own = one(con, """SELECT x.door_key FROM qr_expected x WHERE x.session_id = ? AND x.email = ?
            AND NOT EXISTS (SELECT 1 FROM qr_marks m WHERE m.session_id = x.session_id AND m.list_key = x.door_key)""", sid, f"#u{uid}")
        key = own[0] if own else pick(_free(con, sid), one(con, _PERSON + " WHERE u.id = ?", uid))
        if key:
            con.execute("UPDATE qr_marks SET list_key = ? WHERE session_id = ? AND user_id = ?", (key, sid, uid))


def _guest_row(con, s, e, uid: int) -> None:
    """Someone with no seat in the app who is on the event's guest list by name: their scan takes that row. Read from the
    list itself, not the board's copy (a file uploaded since, a list longer than the board). Two rows fit, or the one
    that fits is let in already or has another's username: the organizers say who it is."""
    if not e["guest_list"] or not one(con, "SELECT 1 FROM qr_marks WHERE session_id = ? AND user_id = ? AND list_key IS NULL", s["id"], uid):
        return
    p, gs = one(con, _PERSON + " WHERE u.id = ?", uid), {g["door_key"]: g for g in rows(
        con, "SELECT door_key, student_id, name, username, came_at FROM event_guests WHERE event_id = ? AND name IS NOT NULL", e["id"])}
    known = lambda g: g["student_id"] if logic.STUDENT_ID.fullmatch(g["student_id"]) else None
    # in already by their own scan or a tap that linked it, at an earlier roll call of the event: that row is theirs still
    mine = one(con, """SELECT substr(x.email, 3) FROM qr_sessions q JOIN qr_marks m ON m.session_id = q.id AND m.user_id = ? JOIN qr_expected x ON x.door_key = m.list_key
        WHERE q.roll_event_id = ? AND x.email LIKE '#g%'""", uid, e["id"])
    g = mine and gs.get(mine[0]) or gs.get(pick([{"door_key": k, "email": "#g" + k, "full_name": g["name"], "student_id": known(g), "tg": (g["username"] or "").lower() or None}
                                                 for k, g in gs.items()], p))
    if g and (mine and g["door_key"] == mine[0] or g["came_at"] is None and (known(g) or (g["username"] or "").lower() in ("", (p["tg_username"] or "").lower()))):
        _add_guest(con, s["id"], g)
        con.execute("""UPDATE qr_marks SET list_key = (SELECT door_key FROM qr_expected WHERE session_id = ?1 AND email = ?2)
            WHERE session_id = ?1 AND user_id = ?3""", (s["id"], "#g" + g["door_key"], uid))


def _door(con, s, t: int) -> tuple:
    """(event, None) while this roll call is its event's open door; (event, "not_open" or "over") while that is shut;
    (None, None): a list and no door (no event, a draft), where every scan is kept and lets nobody in."""
    e = s["roll_event_id"] and one(con, "SELECT * FROM events WHERE id = ?", s["roll_event_id"])
    if not e or e["status"] == "draft" or e["guest_host"]:
        return None, None
    shut = logic.doorscan._admission_shut(con, e, t)
    return e, shut and ("not_open" if shut == "not_open" else "over")


def _guest_in(con, s, key: str, t: int) -> str | None:
    """A guest-list row (event_guests' door_key) let in, as a tick in the door's list by name does (guests.tick)."""
    e, why = _door(con, s, t)
    if not e or why:
        return why
    return None if con.execute("UPDATE event_guests SET came_at = COALESCE(came_at, ?) WHERE event_id = ? AND door_key = ?", (t, e["id"], key)).rowcount else "no_seat"


def came(con, s, uid: int, t: int, by: int | None = None, fresh: bool = True) -> str | None:
    """An event's roll call counts at its door: who holds a seat there is checked in once, as the door scanner does
    (medals, the rating ask), and only while its door is open; `by`: the organizer's hand ("already": let in before it).
    A free event seats a student with no seat on the spot (doorscan.spot_seat: the walk-in's rules), on a row of the
    list of their own; a paid seat with a flagged receipt waits for the door's own look (doorscan._held). None: they are in (or it is a list only,
    _door); else why not: "not_open", "over", "flagged", "no_seat". fresh: False only looks (an old link never checks in)."""
    e, why = _door(con, s, t)
    if not e:
        scanned(con, s["id"], uid)
        return None
    # the volunteers ledger's club: its own people scan for their shift, not for a seat
    crew = logic.vol._mine(con, s) and one(con, "SELECT 1 FROM org_members WHERE org_id = ? AND user_id = ?", s["org_id"], uid)
    r = one(con, "SELECT id, checked_in_at FROM registrations WHERE event_id = ? AND user_id = ? AND status = 'going'", e["id"], uid)
    if by is not None and r and r["checked_in_at"] and not crew:
        return "already"  # a helper's badge scan of someone the door let in: a second person on one ticket, never a second green
    row = lambda: (one(con, """SELECT x.email FROM qr_marks m JOIN qr_expected x ON x.session_id = m.session_id AND x.door_key = m.list_key
        WHERE m.session_id = ? AND m.user_id = ?""", s["id"], uid) or [""])[0]
    # (the ledger's people are there before it opens: a seat of theirs counts, on the event's own day only)
    if why and not (crew and r and why == "not_open" and t >= e["starts_at"] - logic.core.DOOR_EARLY):
        # in before it shut, by a seat or a row of the organizers' list: a repeat, or leaving, is heard as ever
        if not crew and not (r and r["checked_in_at"]) and row()[:2] in ("", "#u"):
            return why
        scanned(con, s["id"], uid)
        return None
    if r and not r["checked_in_at"] and not fresh:
        return None if crew else "no_seat"
    # (in already: only a receipt sent since, the last one rejected after they came in; the one the door looked at is settled)
    if r and (fresh or s["phase"] != "out") and e["price"] and logic.doorscan.flagged(con, r["id"], r["checked_in_at"] or -1):
        return None if crew and by is None else "flagged"  # (their shift counts, the seat waits)
    r = r or (logic.doorscan.spot_seat(con, e, uid, t) if fresh else None)
    if r or crew or e["external_url"]:  # a pasted name tells the board who is here, it is no seat: only the organizer's own tap (link) lets in on it
        scanned(con, s["id"], uid)
    if r:
        # (a scan already on a row of a pasted list keeps it: no second row for the same person)
        if one(con, "SELECT 1 FROM qr_marks WHERE session_id = ? AND user_id = ? AND list_key IS NULL", s["id"], uid) \
                and one(con, "SELECT COUNT(*) FROM qr_expected WHERE session_id = ?", s["id"])[0] < ROWS:
            con.execute("INSERT OR IGNORE INTO qr_expected (session_id, email, full_name) VALUES (?, ?, ?)",
                        (s["id"], f"#u{uid}", _name(one(con, _PERSON + " WHERE u.id = ?", uid))))
            scanned(con, s["id"], uid)
        if r["checked_in_at"]:
            if by is None and fresh:  # their own scan proves it: a helper's Undo of the hand mark leaves it, as the scanner's (doorscan.checkin)
                con.execute("UPDATE registrations SET checkin_manual = 0 WHERE id = ? AND checkin_manual = 1", (r["id"],))
        else:
            logic.medals._came(con, e, uid, lambda: con.execute("UPDATE registrations SET checked_in_at = ?, checked_in_by = ?, checkin_manual = ?, updated_at = ? WHERE id = ?",
                                                                 (t, by, int(by is not None), t, r["id"])))
        return None
    # no seat in the app: in by the organizers' own list (its row), by the organizer's tap, or where the app seats nobody (signed up for elsewhere)
    if fresh:
        _guest_row(con, s, e, uid)
    x = row()
    if x and not x.startswith("#u"):
        return _guest_in(con, s, x[2:], t) if x.startswith("#g") else None
    return None if e["external_url"] or crew else "no_seat"


def settle(con, s, uid: int, t: int, by: int | None = None, fresh: bool = True) -> str | None:
    """came() for a mark just made: refused, the scan stays on the board as "not on the list", on no row and not
    counted, so nothing green says they are in."""
    why = came(con, s, uid, t, by, fresh)
    if why:  # scanned_at: the last try's, the one a sign-in after it counts from (checkin.became_student)
        con.execute("UPDATE qr_marks SET list_key = NULL, done_at = NULL, scanned_at = CASE WHEN ? THEN ? ELSE scanned_at END WHERE session_id = ? AND user_id = ?",
                    (fresh, t, s["id"], uid))
    return why


SHUT = ("not_open", "over")


def refuse(why: str) -> ApiError:
    return ApiError("closed" if why in SHUT else "conflict", why)


def signs_up(con, s, t: int) -> bool:
    """This roll call seats a walk-in on the spot now (came): its scan by someone not signed in waits for the sign-in
    (checkin._mark says so; became_student seats them), instead of counting under a Telegram name. So does a guest
    list: the sign-in hands over its ticket by student ID (guests.claim) or finds the name (_guest_row)."""
    e, why = _door(con, s, t)
    return bool(e) and not why and (logic.doorscan.spot_open(con, e) or bool(e["guest_list"] and one(
        con, "SELECT 1 FROM event_guests WHERE event_id = ? AND came_at IS NULL AND (student_id NOT LIKE 'x%' OR username IS NULL)", e["id"])))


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
    or day; a published event's marks people only while its door is open (_door; the board's `shut` says it isn't)."""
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
    for g in rows(con, """SELECT student_id, name, username, door_key FROM event_guests WHERE event_id = ?
            AND NOT EXISTS (SELECT 1 FROM qr_expected x WHERE x.session_id = ? AND x.email = '#g' || door_key) LIMIT ?""", eid, sid, max(left, 0)):
        _add_guest(con, sid, g)


def _add_guest(con, sid: int, g) -> None:
    known = logic.STUDENT_ID.fullmatch(g["student_id"] or "")
    if g["name"] or known:
        _add(con, sid, {"name": g["name"] or g["student_id"], "sid": g["student_id"] if known else None, "tg": (g["username"] or "").lower() or None}, "#g" + g["door_key"])


def relist(con, eid: int) -> None:
    """The event's guest list uploaded again (guests.load) while its roll call runs: the rows it dropped go, the new ones come."""
    for (sid,) in rows(con, "SELECT id FROM qr_sessions WHERE roll_event_id = ? AND ended_at IS NULL", eid):
        con.execute("""DELETE FROM qr_expected WHERE session_id = ? AND email LIKE '#g%'
            AND NOT EXISTS (SELECT 1 FROM event_guests g WHERE g.door_key = substr(email, 3))""", (sid,))
        con.execute("""UPDATE qr_expected SET full_name = COALESCE((SELECT g.name FROM event_guests g WHERE g.door_key = substr(email, 3)), full_name)
            WHERE session_id = ? AND email LIKE '#g%'""", (sid,))
        _seed(con, sid, eid)


# when the event's own door let a row's person in (the scanner, the lists by name), whoever's phone did it; ?: the event
_DOOR_AT = """CASE substr(x.email, 1, 2)
    WHEN '#u' THEN (SELECT r.checked_in_at FROM registrations r WHERE r.event_id = ? AND r.user_id = CAST(substr(x.email, 3) AS INTEGER) AND r.status = 'going')
    WHEN '#g' THEN (SELECT g.came_at FROM event_guests g WHERE g.door_key = substr(x.email, 3)) END"""


def _add(con, sid: int, r: dict, key: str | None = None) -> None:
    """key: '#g<door_key>', the event's guest-list row it stands for (guests._carry_door makes it '#u<id>' on a claim)."""
    con.execute("INSERT OR IGNORE INTO qr_expected (session_id, email, full_name, student_id, tg) VALUES (?, ?, ?, ?, ?)",
                (sid, key or "#" + secrets.token_hex(8), r["name"], r["sid"], r["tg"]))  # '#…': no mail, so nothing keyed by mail finds it


def add_list(con, key: bytes, v: Viewer, sid: int, text: object) -> dict:
    """Paste more of the list (a row it already has is skipped), then every scan not on a row yet looks again."""
    found = parse(text)
    if not found:
        raise ApiError("bad_input", "no_rows")
    with tx(con):
        s = _mine(con, v, sid)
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
        # once per paste: a row taken leaves it; the pasted rows only (a scan the door refused never gets its own seat's row by it)
        free = [x for x in _free(con, sid) if not x["email"].startswith("#u")]
        # at an event's door a name is no seat (came): only who is in by one looks for a row
        e = _door(con, s, now())[0]
        seated = """AND m.done_at IS NOT NULL AND NOT EXISTS (SELECT 1 FROM registrations r WHERE r.event_id = ? AND r.user_id = u.id
            AND r.status != 'going')""" if e and not e["external_url"] else ""
        for p in rows(con, f"{_PERSON} JOIN qr_marks m ON m.user_id = u.id WHERE m.session_id = ? AND m.list_key IS NULL {seated} ORDER BY m.scanned_at",
                      sid, *([e["id"]] if seated else [])):
            if row_key := pick(free, p):
                con.execute("UPDATE qr_marks SET list_key = ? WHERE session_id = ? AND user_id = ?", (row_key, sid, p["id"]))
                free = [x for x in free if x["door_key"] != row_key]
        log_action(con, v.id, "roll_list", f"qr:{sid}", json.dumps({"n": len(new)}))
    return board(con, key, v, sid)


def clear_list(con, key: bytes, v: Viewer, sid: int) -> dict:
    """The list gone (a wrong paste): its hand marks with it (the table's trigger), every scan back to "not on the list".
    The event's own guest list stays: it is cleared in the event, and who came by it is in."""
    with tx(con):
        _mine(con, v, sid)
        con.execute("DELETE FROM qr_expected WHERE session_id = ? AND email NOT LIKE '#g%'", (sid,))
        con.execute("UPDATE qr_marks SET list_key = NULL WHERE session_id = ?1 AND list_key NOT IN (SELECT door_key FROM qr_expected WHERE session_id = ?1)", (sid,))
        log_action(con, v.id, "roll_list", f"qr:{sid}", json.dumps({"n": 0}))
    return board(con, key, v, sid)


def hand(con, key: bytes, v: Viewer, sid: int, row: object, on: bool, at: object = None) -> dict:
    """A row of the list marked by hand (someone with no phone), or that mark taken back; a scan is never undone here.
    at: when the mark being taken back was made (another helper's newer one stays)."""
    with tx(con):
        s = _mine(con, v, sid)
        x = isinstance(row, str) and one(con, f"""SELECT x.email, {_DOOR_AT} AS door_at,
            EXISTS (SELECT 1 FROM qr_marks m WHERE m.session_id = x.session_id AND m.list_key = x.door_key) AS scan
            FROM qr_expected x WHERE x.session_id = ? AND x.door_key = ?""", s["roll_event_id"], sid, row)
        if not x:
            raise ApiError("not_found")
        # u: an event's sign-up row (_seed), that account; g: a row of its guest list
        u, g, t = re.fullmatch(r"#u(\d+)", x["email"]), x["email"].startswith("#g") and x["email"][2:], now()
        if on:
            # in already, by another helper's phone, the scanner or their own scan: said so, or a second person walks in on the name
            if x["scan"] or x["door_at"] or not con.execute("INSERT OR IGNORE INTO qr_hand_marks (session_id, who, marked_by, at) VALUES (?, ?, ?, ?)",
                                                            (sid, "x" + row, v.id, t)).rowcount:
                raise ApiError("conflict", "already")
            if why := came(con, s, int(u[1]), t, v.id) if u else _guest_in(con, s, g, t) if g else None:
                raise refuse(why)
        else:
            h = one(con, "SELECT marked_by, at FROM qr_hand_marks WHERE session_id = ? AND who = ?", sid, "x" + row)
            if h and at is not None and h["at"] != at:
                raise ApiError("conflict", "already")
            con.execute("DELETE FROM qr_hand_marks WHERE session_id = ? AND who = ?", (sid, "x" + row))
            r = h and u and s["roll_event_id"] and one(con, """SELECT id FROM registrations WHERE event_id = ? AND user_id = ? AND checkin_manual = 1
                AND checked_in_by = ? AND checked_in_at = ?""", s["roll_event_id"], int(u[1]), h["marked_by"], h["at"])
            if r:  # the check-in this hand mark made (came), taken back with it
                logic.medals._uncame(con, s["roll_event_id"], int(u[1]), lambda: con.execute("""UPDATE registrations SET checked_in_at = NULL,
                    checked_in_by = NULL, checkin_manual = 0, updated_at = ? WHERE id = ?""", (t, r["id"])))
            if h and g:
                con.execute("UPDATE event_guests SET came_at = NULL WHERE door_key = ? AND came_at = ?", (g, h["at"]))
        log_action(con, v.id, "checkin_hand" if on else "checkin_unhand", f"qr:{sid}", json.dumps({"who": "x"}))
    return board(con, key, v, sid)


def link(con, key: bytes, v: Viewer, sid: int, uid: object, row: object, was: object = None) -> dict:
    """The organizer's tap: this scan is that row of the list (None: no row, back to "not on the list"; was: the row it is
    taken off). A phone behind another's tap changes nothing: a scan on a row already is never moved, only taken off first."""
    with tx(con):
        s, t = _mine(con, v, sid), now()
        m = isinstance(uid, int) and one(con, """SELECT m.scanned_at, m.marked_by, m.list_key, x.email FROM qr_marks m LEFT JOIN qr_expected x
            ON x.session_id = m.session_id AND x.door_key = m.list_key WHERE m.session_id = ? AND m.user_id = ?""", sid, uid)
        if not m:
            raise ApiError("not_found")
        if m["email"] and m["list_key"] != (was or m["list_key"] if row is None else row):
            raise ApiError("conflict", "taken")
        if row != m["list_key"] and m["email"]:  # off the row it was on: what that scan did at the door goes with it
            if m["email"].startswith("#g"):
                con.execute("UPDATE event_guests SET came_at = NULL WHERE door_key = ?", (m["email"][2:],))
                # an earlier roll call's mark on it too, or their next scan takes the row back (_guest_row)
                con.execute("UPDATE qr_marks SET list_key = NULL WHERE user_id = ? AND list_key IN (SELECT door_key FROM qr_expected WHERE email = ?)", (uid, m["email"]))
            elif m["email"] == f"#u{uid}" and (r := one(con, """SELECT id FROM registrations WHERE event_id = ? AND user_id = ?
                    AND checked_in_at >= ? AND checked_in_by IS ?""", s["roll_event_id"], uid, m["scanned_at"], m["marked_by"])):
                logic.medals._uncame(con, s["roll_event_id"], uid, lambda: con.execute("""UPDATE registrations SET checked_in_at = NULL,
                    checked_in_by = NULL, checkin_manual = 0, updated_at = ? WHERE id = ?""", (t, r["id"])))
            if s["roll_event_id"]:
                con.execute("UPDATE qr_marks SET done_at = NULL WHERE session_id = ? AND user_id = ?", (sid, uid))
        if row is not None:
            x = isinstance(row, str) and one(con, f"SELECT x.email, {_DOOR_AT} AS door_at FROM qr_expected x WHERE x.session_id = ? AND x.door_key = ?",
                                             s["roll_event_id"], sid, row)
            if not x:
                raise ApiError("not_found")
            own, guest = x["email"] == f"#u{uid}", x["email"].startswith("#g")
            # a sign-up's row is its own account's; a guest the door let in already is somebody else
            if one(con, "SELECT 1 FROM qr_marks WHERE session_id = ? AND list_key = ? AND user_id != ?", sid, row, uid) \
                    or x["email"].startswith("#u") and not own or guest and x["door_at"] and row != m["list_key"] \
                    or not own and one(con, "SELECT 1 FROM qr_hand_marks WHERE session_id = ? AND who = ?", sid, "x" + row):
                raise ApiError("conflict", "taken")
            con.execute("UPDATE qr_marks SET list_key = ? WHERE session_id = ? AND user_id = ?", (row, sid, uid))
            if why := came(con, s, uid, t, m["marked_by"]) if own else _guest_in(con, s, x["email"][2:], t) if guest else None:
                raise refuse(why)
            if own and (r := one(con, """SELECT r.id FROM registrations r JOIN events e ON e.id = r.event_id AND e.price IS NOT NULL
                    WHERE r.event_id = ? AND r.user_id = ? AND r.checked_in_at IS NULL""", s["roll_event_id"], uid)) and logic.doorscan.flagged(con, r["id"]):
                raise refuse("flagged")  # (one of the ledger's people: their scan counts for the shift, never for an unchecked receipt's seat)
            con.execute("""UPDATE qr_marks SET done_at = COALESCE(done_at, ?) WHERE session_id = ? AND user_id = ? AND (done_at IS NOT NULL OR left_at IS NULL)
                AND EXISTS (SELECT 1 FROM students st WHERE st.user_id = qr_marks.user_id AND st.manual = 0)""", (t, sid, uid))
        con.execute("UPDATE qr_marks SET list_key = ? WHERE session_id = ? AND user_id = ?", (row, sid, uid))
        log_action(con, v.id, "roll_link", f"user:{uid}", json.dumps({"session": sid, "on": row is not None}))
    return board(con, key, v, sid)


def finish(con, key: bytes, v: Viewer, sid: int) -> dict:
    _mine(con, v, sid, door=True)
    checkin.control(con, key, v, sid, "finish")
    return board(con, key, v, sid, lease=False)


def board(con, key: bytes, v: Viewer, sid: int, lease: bool = True) -> dict:
    """The one screen: the session's QR (each read renews its lease: the board is what shows it), the list's rows with
    who came (by a scan, by hand), and the scans on no row. An action's answer renews the lease too: marks by hand, one
    after another, leave no time for a read between them.
    ponytail: the whole board every poll (a 1000-row list is ~60 KB); a `since` cursor if lists that long get common."""
    s = _mine(con, v, sid, door=True)
    if lease:
        checkin._lease(con, sid)
    marks = rows(con, _PERSON.replace("SELECT", "SELECT m.scanned_at, m.list_key,", 1) + " JOIN qr_marks m ON m.user_id = u.id WHERE m.session_id = ? ORDER BY m.scanned_at DESC", sid)
    hands = dict(rows(con, "SELECT substr(who, 2), at FROM qr_hand_marks WHERE session_id = ? AND who LIKE 'x%'", sid))
    by_row = {m["list_key"]: m for m in marks if m["list_key"]}
    out = []
    for x in rows(con, f"SELECT door_key, full_name, student_id, tg, {_DOOR_AT} AS door_at FROM qr_expected x WHERE session_id = ? ORDER BY full_name COLLATE NOCASE",
                  s["roll_event_id"], sid):
        k, m = x["door_key"], by_row.get(x["door_key"])
        out.append({"key": k, "name": x["full_name"], "note": x["student_id"] or (x["tg"] and "@" + x["tg"]) or None, "user": m and m["id"],
                    "at": m["scanned_at"] if m else hands.get(k) or x["door_at"], "how": "scan" if m else "hand" if k in hands else "door" if x["door_at"] else None})
    keys = {x["key"] for x in out}
    st = checkin._state(con, key, one(con, "SELECT * FROM qr_sessions WHERE id = ?", sid))
    return {"session": sid, "org": s["org_id"], "event": s["roll_event_id"], "title": s["title"], "shut": _door(con, s, now())[1], "started": st["started"], "ended": st["ended"],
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
