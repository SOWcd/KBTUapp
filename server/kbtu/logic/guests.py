"""Off-app tickets and age marks for the event's door."""
from __future__ import annotations

import csv
import hmac
import json
import re
from collections.abc import Iterable

from ..db import tx
from . import core, seats
from .core import ApiError, one, rows

KEY = b""  # app.create and the admin CLI derive this key from TOKEN_KEY
_HASH_BYTES = 16


def _name_words(name: str | None) -> set[str]:
    from ..roster import _words

    return _words((name or "").casefold().replace("'", "-").replace("\u2019", "-"))


def _surnames(student) -> list[set[str]]:
    return [words for col in ("last_name", "last_lat") if (words := _name_words(student[col]))]


def _surname_hash(eid: int, sid: str, word: str) -> bytes:
    # Use the event and student number as the row's salt, and a server key against surname guesses.
    return hmac.digest(KEY, f"{eid}:{sid}:{word}".encode(), "sha256")[:_HASH_BYTES]


def _proves_surname(code: bytes | None, eid: int, sid: str, surnames: list[set[str]]) -> bool:
    if not code:
        return False
    hashes = {code[i:i + _HASH_BYTES] for i in range(0, len(code), _HASH_BYTES)}
    return any(all(_surname_hash(eid, sid, word) in hashes for word in surname) for surname in surnames)


def set_age(con, rid: int, adult: int | bool, by: int | None) -> None:
    con.execute("""INSERT INTO reg_age (registration_id, adult, set_by, set_at) VALUES (?, ?, ?, ?)
        ON CONFLICT (registration_id) DO UPDATE SET adult = excluded.adult, set_by = excluded.set_by,
            set_at = excluded.set_at WHERE excluded.set_by IS NOT NULL
            OR (reg_age.set_by IS NULL AND reg_age.adult != excluded.adult)""", (rid, adult, by, core.now()))


def _ticket(con, eid: int, uid: int, adult: int | None) -> None:
    """Record an off-app ticket without queueing a bot message or running the normal sign-up flow."""
    t = core.now()
    r = one(con, "SELECT id, status, hold_until FROM registrations WHERE event_id = ? AND user_id = ?", eid, uid)
    if not r:
        rid = con.execute("""INSERT INTO registrations (event_id, user_id, status, ticket_code, created_at, updated_at)
            VALUES (?, ?, 'going', ?, ?, ?)""", (eid, uid, seats._ticket_code(con, eid), t, t)).lastrowid
    else:
        rid = r["id"]
        if r["status"] != "going":
            seats.renew_cancelled_ticket(con, eid, r)
            # The sheet can arrive while a buyer's first receipt is in flight. Keep that hold's receipt deadline on
            # the guest ticket. A ticket made from any other row doesn't inherit a previous seat's receipt.
            con.execute("""UPDATE registrations SET status = 'going', cancel_reason = NULL, waitlisted_at = NULL,
                hold_until = CASE WHEN status = 'hold' AND hold_until >= ? THEN hold_until END,
                created_at = CASE WHEN status = 'hold' AND hold_until >= ? THEN created_at
                    ELSE MAX(?, COALESCE((SELECT MAX(created_at) + 1 FROM receipts WHERE registration_id = ?), 0)) END,
                updated_at = ? WHERE id = ?""", (t, t, t, rid, t, rid))
    if adult is not None:
        set_age(con, rid, adult, None)


def _carry_door(con, g, uid: int) -> None:
    con.execute("UPDATE registrations SET door_team = COALESCE(door_team, ?) WHERE event_id = ? AND user_id = ?",
                (g["team"], g["event_id"], uid))
    if g["came_at"] is not None:
        con.execute("""UPDATE registrations SET checked_in_at = ?, checkin_manual = 1
            WHERE event_id = ? AND user_id = ? AND checked_in_at IS NULL""", (g["came_at"], g["event_id"], uid))
    account, guest = f"#u{uid}", f"#g{g['door_key']}"
    # If the account already has a row on this board, move its marks before dropping the duplicate.
    for sid, old_key, new_key in rows(con, """SELECT g.session_id, g.door_key, u.door_key FROM qr_expected g
            JOIN qr_expected u ON u.session_id = g.session_id AND u.email = ? WHERE g.email = ?""", account, guest):
        con.execute("""UPDATE qr_marks SET list_key = CASE WHEN user_id = ? THEN ? END
            WHERE session_id = ? AND list_key = ?""", (uid, new_key, sid, old_key))
        con.execute("UPDATE OR IGNORE qr_hand_marks SET who = ? WHERE session_id = ? AND who = ?",
                    ("x" + new_key, sid, "x" + old_key))
        con.execute("DELETE FROM qr_expected WHERE door_key = ?", (old_key,))
    con.execute("UPDATE qr_expected SET email = ? WHERE email = ?", (account, guest))


def parse_csv(source: Iterable[str]) -> tuple[list, int]:
    """The list's valid rows as (student ID or None, adult, username, name words), and the count of bad rows"""
    from ..roster import tg_of

    parsed = []
    bad = 0
    for i, line in enumerate(source):
        # IDs and age flags are single-line fields. A malformed row cannot consume the next one.
        try:
            row = next(csv.reader([line.lstrip("\ufeff") if i == 0 else line], strict=True))
        except csv.Error:
            bad += 1
            continue
        row = [value.strip() for value in row]
        if i == 0:
            header = [value.lower() for value in row]
            if (len(header) == 4 and header[:2] == ["student_id", "adult"]
                    and header[2] in ("username", "tg_username", "telegram_username")):
                continue
        if len(row) != 4 or row[1] not in ("0", "1", ""):
            bad += 1
            continue
        sid = row[0].upper()
        if not core.STUDENT_ID.fullmatch(sid):
            sid = None
        username = tg_of(row[2]) if sid is None else None
        words = _name_words(row[3])
        if not words or not (sid or username):
            bad += 1
            continue
        parsed.append((sid, int(row[1]) if row[1] else None, username, words))
    return parsed, bad


def import_csv(con, eid: int, source: Iterable[str], age: bool = True) -> tuple[int, int, int, int]:
    parsed, bad = parse_csv(source)
    if not parsed:
        raise ApiError("bad_input", "guest CSV has no valid rows")

    with tx(con):
        if not one(con, "SELECT 1 FROM users WHERE is_founder = 1"):
            raise ApiError("forbidden")
        registered, pending, offline, _ = _place(con, eid, parsed, age=age)
        _relist(con, eid)
    return registered, pending, offline, bad


def _place(con, eid: int, parsed: list, age: bool) -> tuple[int, int, int, int]:
    """The list's rows with a student ID or a username, inside the caller's tx: a ticket for whoever is in the app
    under that surname, a pending row (a one-way surname code) for a student ID not in the app yet. The first list
    makes it a guest-list event: paid seats, active payment holds and check-ins stay, as do app sign-ups the list names. An ended event gives no new
    ticket, only claims those the door let in. (registered, pending, offline, seats dropped)"""
    registered = pending = offline = dropped = 0
    matched = set()
    e = one(con, "SELECT guest_list, price, COALESCE(ends_at, starts_at + ?) <= ? AS ended FROM events WHERE id = ?",
            core.NO_END, core.now(), eid)
    if not e:
        raise ApiError("not_found")
    activating = not e["guest_list"] and not e["ended"]
    con.execute("UPDATE events SET guest_list = 1, age_check = CASE WHEN ? THEN 1 ELSE age_check END WHERE id = ?", (int(age), eid))
    for sid, adult, username, words in parsed:
        if sid:
            u = one(con, "SELECT user_id, last_name, last_lat FROM students WHERE student_id = ? AND manual = 0", sid)
        else:
            # A reused handle can still be cached on the old account, even if only one account is verified.
            found = rows(con, f"""SELECT s.user_id, s.last_name, s.last_lat FROM users u LEFT JOIN students s
                ON s.user_id = u.id AND s.manual = 0 AND NOT {core.staff_sql()}
                WHERE lower(u.tg_username) = ? LIMIT 2""", username)
            u = found[0] if len(found) == 1 and found[0][0] is not None else None
        surnames = _surnames(u) if u else []
        if any(surname <= words for surname in surnames) and not e["ended"]:
            old = one(con, "SELECT * FROM event_guests WHERE event_id = ? AND student_id = ?", eid, sid) if sid else None
            proved = old and _proves_surname(old["surname_hash"], eid, sid, surnames)
            if adult is None and proved:
                adult = old["adult"]
            _ticket(con, eid, u[0], adult)
            if proved:
                _carry_door(con, old, u[0])
            if old and (proved or old["came_at"] is None):
                con.execute("DELETE FROM event_guests WHERE event_id = ? AND student_id = ?", (eid, sid))
            matched.add(u[0])
            registered += 1
        elif sid:
            # Keep the hashes of possible surnames. A reimport cannot change the proof used at the door, nor a row
            # the door already let in (its 18+ is from the ID card).
            code = b"".join(sorted(_surname_hash(eid, sid, word) for word in words))
            pending += con.execute("""INSERT INTO event_guests (event_id, student_id, adult, surname_hash) VALUES (?, ?, ?, ?)
                ON CONFLICT (event_id, student_id) DO UPDATE SET surname_hash = excluded.surname_hash,
                adult = COALESCE(excluded.adult, CASE WHEN excluded.surname_hash = event_guests.surname_hash
                    THEN event_guests.adult END) WHERE event_guests.came_at IS NULL""", (eid, sid, adult, code)).rowcount
        else:
            offline += 1
    if activating:
        for r in rows(con, """SELECT r.* FROM registrations r WHERE r.event_id = ? AND r.status != 'cancelled' AND r.checked_in_at IS NULL
            AND NOT (r.status = 'hold' AND r.hold_until >= ? AND EXISTS (SELECT 1 FROM students s WHERE s.user_id = r.user_id AND s.manual = 0))
            AND NOT (r.status = 'going' AND ((? IS NOT NULL AND r.free = 0) OR EXISTS (
                SELECT 1 FROM receipts c WHERE c.registration_id = r.id AND c.status = 'accepted' AND c.created_at >= r.created_at)))""",
                      eid, core.now(), e["price"]):
            if r["user_id"] not in matched and seats._seat_out(con, r, "removed"):
                dropped += 1
                if r["status"] == "going":
                    seats.notify(con, r["user_id"], "seat_removed", f"event:{eid}:{core.now()}", seats.as_was(con, eid))
    registered += claim_event(con, eid)
    return registered, pending, offline, dropped


def erase_pending(con, uid: int) -> None:
    for g in rows(con, """SELECT g.*, s.last_name, s.last_lat FROM students s JOIN event_guests g ON g.student_id = s.student_id
            WHERE s.user_id = ? AND s.manual = 0""", uid):
        if _proves_surname(g["surname_hash"], g["event_id"], g["student_id"], _surnames(g)):
            con.execute("DELETE FROM event_guests WHERE event_id = ? AND student_id = ?", (g["event_id"], g["student_id"]))


def claim(con, uid: int) -> None:
    _claim(con, "s.user_id", uid)


def claim_event(con, eid: int) -> int:
    return _claim(con, "g.event_id", eid)


def _claim(con, column: str, key: int) -> int:
    from ..checkin import GRACE  # imports logic: here, not at the top
    claimed = 0
    with tx(con):
        for g in rows(con, f"""SELECT g.*, s.user_id, s.last_name, s.last_lat FROM students s JOIN event_guests g ON g.student_id = s.student_id
            JOIN events e ON e.id = g.event_id WHERE {column} = ?1 AND s.manual = 0 AND e.guest_list = 1
            AND e.status != 'cancelled' AND (COALESCE(e.ends_at, e.starts_at + ?2) > ?3
                OR (e.starts_at IS NULL AND e.ends_at IS NULL) OR g.came_at IS NOT NULL
                OR EXISTS (SELECT 1 FROM qr_marks m JOIN qr_sessions q ON q.id = m.session_id WHERE m.user_id = s.user_id AND m.done_at IS NULL
                    AND q.roll_event_id = e.id AND m.scanned_at > ?4 AND m.scanned_at <= COALESCE(e.ends_at, e.starts_at + ?2)))""",
                      key, core.NO_END, core.now(), core.now() - GRACE):  # scanned at the door in time, at Microsoft as it ended (became_student)
            if not _proves_surname(g["surname_hash"], g["event_id"], g["student_id"], _surnames(g)):
                continue
            uid = g["user_id"]
            _ticket(con, g["event_id"], uid, g["adult"])
            _carry_door(con, g, uid)
            con.execute("DELETE FROM event_guests WHERE event_id = ? AND student_id = ?", (g["event_id"], g["student_id"]))
            claimed += 1
    return claimed


def totals(con, eid: int) -> tuple[int, int]:
    """The guest list's people without a seat in the app, for the club's report: how many were on it, how many came
    (the door's walk-ins too). The rows go a day after the event (daily.guest_age_round), these two numbers stay."""
    n, listed, came = one(con, "SELECT COUNT(*), COALESCE(SUM(walk_in = 0), 0), COUNT(came_at) FROM event_guests WHERE event_id = ?", eid)
    if not n and (kept := one(con, "SELECT value FROM meta WHERE key = ?", f"guests:{eid}")):
        listed, came = map(int, kept[0].split(":"))
    return listed, came


def pending_count(con, eid: int) -> dict:
    """The list's buyers not in the app yet: how many, how many let in by hand."""
    n, came = one(con, "SELECT COUNT(*), COUNT(came_at) FROM event_guests WHERE event_id = ?", eid)
    return {"pending": n, "pendingCame": came}


ADULT = {"1": 1, "\u0434\u0430": 1, "yes": 1, "0": 0, "\u043d\u0435\u0442": 0, "no": 0}


def door_names(con, eid: int, lines) -> tuple[int, int]:
    """The organizers' sheet (student_id,name,adult,username,team) gives the door its list by name: a pending buyer's
    row gets the name; someone with no ticket in the app and no student ID on the list gets a row of their own."""
    items = []
    for row in csv.reader(lines):
        if len(row) < 2 or not row[1].strip():
            continue
        items.append((row[0].strip().upper(), " ".join(row[1].split())[:120],
                      ADULT.get((row[2] if len(row) > 2 else "").strip().casefold()),
                      (row[3] if len(row) > 3 else "").strip().lstrip("@").casefold(),
                      " ".join((row[4] if len(row) > 4 else "").split())[:80] or None))
    known = {x[1] for x in items if x[0] or x[3]}  # a bare name beside the same one with an ID or username: that person again
    items = {(x[0], x[3], x[1]): x for x in items if x[0] or x[3] or x[1] not in known}
    with tx(con):
        done = _name(con, eid, items.values())[:2]
        _relist(con, eid)
        return done


def _relist(con, eid: int) -> None:
    from .. import roll  # imports logic: here, not at the top
    roll.relist(con, eid)


def _next_key(con, eid: int) -> int:
    """The next free number of a row with no student ID (x1, x2, ...): the highest, not a count (a corrected list
    removes rows)."""
    return one(con, """SELECT COALESCE(MAX(CAST(substr(student_id, 2) AS INTEGER)), 0) + 1 FROM event_guests
        WHERE event_id = ? AND student_id LIKE 'x%'""", eid)[0]


def _name(con, eid: int, items) -> tuple[int, int, set[str]]:
    """door_names' rows (sid, name, adult, username, team), inside the caller's tx: (named, added, the rows' keys).
    Each item is its own person: two of one name are two rows, told apart by the ID or the username."""
    named = added = 0
    used: set[str] = set()
    n = _next_key(con, eid) - 1
    bare = {x[1] for x in items if not x[0] and not x[3]}
    for sid, name, adult, user, team in sorted(items, key=lambda x: (not x[0], not x[3])):  # a bare name last: it never takes a namesake's row
        if sid and con.execute("UPDATE event_guests SET name = ?, username = COALESCE(?, username), team = COALESCE(?, team) WHERE event_id = ? AND student_id = ?",
                               (name, user or None, team, eid, sid)).rowcount:
            named += 1
            used.add(sid)
            continue
        reg = (sid and one(con, """SELECT r.id FROM registrations r JOIN students s ON s.user_id = r.user_id
                WHERE r.event_id = ? AND s.student_id = ? AND r.status = 'going'""", eid, sid)) or (user and one(con, """SELECT r.id
                FROM registrations r JOIN users u ON u.id = r.user_id WHERE r.event_id = ? AND lower(u.tg_username) = ? AND r.status = 'going'""", eid, user))
        if reg:
            if team:
                con.execute("UPDATE registrations SET door_team = ? WHERE id = ?", (team, reg[0]))
            continue
        if sid and core.STUDENT_ID.fullmatch(sid):
            continue  # a student ID the import already placed (ticket or pending): never a second row
        # a @username takes its own row, or a bare one nobody came on and the sheet has no more; a bare name takes the bare
        # row, else whoever of that name is in already: nobody inherits another's admission, @username or student ID
        same = []
        for g in rows(con, "SELECT student_id, username, came_at, walk_in FROM event_guests WHERE event_id = ? AND name = ?", eid, name):
            plain, came = g["student_id"].startswith("x") and g["username"] is None, g["came_at"] is not None
            if g["student_id"] not in used and (g["username"] == user or plain and not came and name not in bare if user else plain or came):
                same.append(g)
        if same:
            g = min(same, key=lambda g: (g["username"] != (user or None), g["walk_in"], not g["student_id"].startswith("x")))
            used.add(g["student_id"])
            if user or team:  # loaded before usernames and teams were kept: add them now
                con.execute("UPDATE event_guests SET username = COALESCE(username, ?), team = COALESCE(?, team) WHERE event_id = ? AND student_id = ?",
                            (user or None, team, eid, g["student_id"]))
            continue
        n += 1
        used.add(f"x{n}")
        con.execute("INSERT INTO event_guests (event_id, student_id, adult, name, username, team) VALUES (?, ?, ?, ?, ?, ?)", (eid, f"x{n}", adult, name, user or None, team))
        added += 1
    return named, added, used


LIST_ROWS, LIST_CHARS, CELL = 3000, 600_000, 200  # one event's sheet; a bigger one is refused, not cut
WALK_INS = 1000  # an event's guests added at the door


def _cell(v: object) -> str:
    if v is None:
        return ""
    if not isinstance(v, str):
        raise ApiError("bad_input")
    return v


def load(con, eid: int, table: object) -> dict:
    """Studio's guest list (inside the caller's tx and rights): the organizers' sheet as rows of [name, student ID,
    18+, Telegram username, team], the columns already picked in the app. The same placing as the admin's `guests`
    and `guest-names` (_place, _name). A corrected file again: rows it no longer has go, except whoever came already
    and the guests added at the door; a ticket in the app stays (its holder may be at the door now). Every value is
    stored as typed: plain text, never run (the CSV out quotes a formula, texts._cell)."""
    from ..roster import tg_of

    if not isinstance(table, list) or not table:
        raise ApiError("bad_input")
    if len(table) > LIST_ROWS:
        raise ApiError("bad_input", "too_many")
    if not all(isinstance(r, list) and len(r) == 5 for r in table):
        raise ApiError("bad_input")
    cells = [[_cell(v) for v in r] for r in table]
    if sum(len(v) for r in cells for v in r) > LIST_CHARS:
        raise ApiError("bad_input", "too_big")
    bad, seen, dupes, parsed, items, adults = [], set(), 0, [], [], False
    for i, (name, sid, adult, user, team) in enumerate(cells, 1):
        if any(len(v) > CELL for v in (name, sid, adult, user, team)):
            bad.append({"row": i, "why": "long", "value": next(v for v in cells[i - 1] if len(v) > CELL)[:24]})
            continue
        name, sid, team = " ".join(name.split())[:120], sid.strip().upper(), " ".join(team.split())[:80] or None
        words = _name_words(name)
        handle = tg_of(user) if user.strip() else None
        age = ADULT.get(adult.strip().casefold(), -1) if adult.strip() else None
        why = ("name" if not words else "student_id" if sid and not core.STUDENT_ID.fullmatch(sid)
               else "username" if user.strip() and not handle else "adult" if age == -1 else None)
        if why:
            column = {"name": 0, "student_id": 1, "adult": 2, "username": 3}[why]
            bad.append({"row": i, "why": why, "value": cells[i - 1][column][:24]})
            continue
        key = sid or (handle and "@" + handle) or "n:" + name.casefold()
        if key in seen:
            dupes += 1
            continue
        seen.add(key)
        adults = adults or age is not None
        if sid or handle:
            parsed.append((sid or None, age, None if sid else handle, words))
        items.append((sid, name, age, handle or "", team))
    if not items:
        raise ApiError("bad_input", "no_rows")
    registered, pending, offline, dropped = _place(con, eid, parsed, age=adults)
    keep = sorted(_name(con, eid, items)[2] | {x[0] for x in items if x[0]})
    removed = con.execute("""DELETE FROM event_guests WHERE event_id = ? AND came_at IS NULL AND walk_in = 0
        AND student_id NOT IN (SELECT value FROM json_each(?))""", (eid, json.dumps(keep))).rowcount
    _relist(con, eid)
    return {"rows": len(items), "inApp": registered, "onList": len(items) - registered, "dupes": dupes,
            "bad": bad[:50], "badCount": len(bad), "dropped": dropped, "removed": removed}


def walk_in(con, eid: int, name: object, team: object, adult: int | None, t: int) -> dict:
    """Someone not on the list let in at the door (inside the caller's tx and rights): a row of the door's own,
    checked in at once; a corrected list never removes it."""
    if not isinstance(name, str) or (team is not None and not isinstance(team, str)):
        raise ApiError("bad_input")
    name, team = " ".join(name.split()), " ".join((team or "").split()) or None
    if not _name_words(name) or len(name) > 120 or (team and len(team) > 80):
        raise ApiError("bad_input")
    if one(con, "SELECT COUNT(*) FROM event_guests WHERE event_id = ? AND walk_in = 1", eid)[0] >= WALK_INS:
        raise ApiError("rate_limited", "walk_ins")
    sid = f"x{_next_key(con, eid)}"
    con.execute("""INSERT INTO event_guests (event_id, student_id, adult, name, team, came_at, walk_in)
        VALUES (?, ?, ?, ?, ?, ?, 1)""", (eid, sid, adult, name, team, t))
    key = one(con, "SELECT door_key FROM event_guests WHERE event_id = ? AND student_id = ?", eid, sid)[0]  # set by trigger event_guests_key
    return {"key": key, "name": name, "adult": None if adult is None else bool(adult), "came": True, "at": t, "team": team,
            "walkIn": True, **pending_count(con, eid)}


def _short(name: str) -> str:
    """A sheet's "Last First Middle" as the door's short name ("First L")."""
    w = name.split()
    return f"{w[1]} {w[0][:1]}" if len(w) > 1 else name


def export(con, eid: int, full: bool = True) -> list[dict]:
    """The list's rows for the CSV after the event: name, team, came at, a walk-in. full: as door_list, the whole name
    only for who runs the events (a Member, a co-host's team or a door helper gets the door's short name)."""
    return [{"name": r["name"] if full else _short(r["name"]), "team": r["team"], "at": r["came_at"], "walkIn": bool(r["walk_in"])}
            for r in rows(con, "SELECT name, team, came_at, walk_in FROM event_guests WHERE event_id = ? AND name IS NOT NULL ORDER BY name", eid)]


def scanned(con, eid: int) -> set[str]:
    """The guest rows (door_key) someone's own scan of the event's roll call holds."""
    return {k for (k,) in rows(con, """SELECT substr(x.email, 3) FROM qr_sessions q JOIN qr_marks m ON m.session_id = q.id
        JOIN qr_expected x ON x.door_key = m.list_key WHERE q.roll_event_id = ? AND x.email LIKE '#g%'""", eid)}


def door_list(con, eid: int, full: bool = False) -> list[dict]:
    own = scanned(con, eid)  # theirs: nothing of a helper's to undo
    return [{"key": r["door_key"], "name": r["name"] if full else _short(r["name"]), "adult": None if r["adult"] is None else bool(r["adult"]),
             "came": bool(r["came_at"]), "at": r["came_at"], "team": r["team"], **({"walkIn": True} if r["walk_in"] else {}), **({"theirs": True} if r["door_key"] in own else {})}
            for r in rows(con, "SELECT door_key, name, adult, came_at, team, walk_in FROM event_guests WHERE event_id = ? AND name IS NOT NULL ORDER BY name", eid)]


def tick(con, eid: int, key: object, t: int, adult: object = None, came: bool | None = True) -> dict:
    """The door taps a name on its list: let in (the door saw the ID card), 18+ there if given. `already`: another
    helper let that name in before. came None: the age alone, of someone who is in (it never lets them in)."""
    if not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{32}", key) or (adult is not None and not isinstance(adult, bool)):
        raise ApiError("bad_input")
    g = one(con, "SELECT * FROM event_guests WHERE event_id = ? AND door_key = ? AND name IS NOT NULL", eid, key)
    if not g:
        raise ApiError("not_found")
    if came is None and g["came_at"] is None:
        raise ApiError("conflict")
    con.execute("UPDATE event_guests SET came_at = CASE WHEN ? THEN COALESCE(came_at, ?) END, adult = COALESCE(?, adult) WHERE event_id = ? AND door_key = ?",
                (int(came is not False), t, None if adult is None else int(adult), eid, key))
    return {**pending_count(con, eid), **({"at": g["came_at"] or t} if came else {}), **({"already": g["came_at"]} if came and g["came_at"] is not None else {})}


def claim_username(con, uid: int, tg: dict) -> None:
    """Opening the app with a Telegram username on an event's list hands that row's ticket over at once (no KBTU
    sign-in): the username is Telegram's, one account at a time. Checked in already if the door ticked them. A verified
    student under another surname gets nothing, as in _place (a mistyped or reused handle): the row stays the door's."""
    username = tg.get("username")
    if not username:
        return
    name = username.lower()
    # Most opens have no ticket waiting. The locked read must still agree with the signed Telegram identity.
    if not one(con, "SELECT 1 FROM event_guests WHERE username = ? AND student_id LIKE 'x%' AND surname_hash IS NULL", name):
        return
    with tx(con):
        s = one(con, "SELECT last_name, last_lat FROM students WHERE user_id = ? AND manual = 0", uid)
        surnames = _surnames(s) if s else []
        for g in rows(con, """SELECT g.* FROM event_guests g JOIN events e ON e.id = g.event_id
                JOIN users u ON u.id = ? AND u.tg_id = ? AND lower(u.tg_username) = g.username
                WHERE g.username = ? AND g.student_id LIKE 'x%' AND g.surname_hash IS NULL AND e.guest_list = 1
                AND e.status != 'cancelled' AND COALESCE(e.ends_at, e.starts_at + ?) > ?""",
                      uid, tg["id"], name, core.NO_END, core.now()):
            if surnames and not any(surname <= _name_words(g["name"]) for surname in surnames):
                continue
            _ticket(con, g["event_id"], uid, g["adult"])
            _carry_door(con, g, uid)
            con.execute("DELETE FROM event_guests WHERE event_id = ? AND student_id = ?", (g["event_id"], g["student_id"]))
