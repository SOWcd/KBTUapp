"""Admin check-in sessions and event attendance, guest lists and seats."""
from __future__ import annotations

import json
import re
import sqlite3
import sys
from pathlib import Path

from . import admin_common as cli, db
from .admin_common import CLI_ID, _user, print
from .logic import ApiError, Viewer, guests, log_action, notify, now, one
from .logic.core import NO_END


def _checkin_people(raw: str | bytes) -> list[dict]:
    people = json.loads(raw)
    if not isinstance(people, list) or any(not isinstance(p, dict) for p in people):
        sys.exit("people: expected a JSON list of objects")
    return people


def run(con, args: list[str], gz: bytes | None, confirmed: bool, usage: str | None) -> None:
    cmd = args[0]
    if cmd == "guests" and (len(args) == 2 or (len(args) == 3 and (args[1] == "claim" and gz is None or args[1] == "came"))):
        if not re.fullmatch(r"[0-9]{1,19}", args[-1]):
            sys.exit(usage)
        eid = int(args[-1])
        if eid >= 2**63:
            sys.exit("no such event")
        came = args[1] == "came"
        if came and not one(con, "SELECT 1 FROM events WHERE id = ? AND COALESCE(ends_at, starts_at + ?) <= ?", eid, NO_END, now()):
            sys.exit("only for an event that has ended")
        if len(args) == 3 and not came:
            with db.tx(con):
                if not one(con, "SELECT 1 FROM users WHERE is_founder = 1"):
                    sys.exit("needs the creator")
                if not one(con, "SELECT 1 FROM events WHERE id = ?", eid):
                    sys.exit("no such event")
                claimed = guests.claim_event(con, eid)
            print(f"claimed {claimed}")
            return
        try:
            lines = gz.decode("utf-8", "replace").splitlines(keepends=True) if gz is not None else list(sys.stdin)
            registered, pending, offline, bad = guests.import_csv(con, eid, lines, age=not came)  # a list of who came: no 18+ check
        except ApiError as exc:
            if exc.code == "bad_input":
                sys.exit(exc.message)
            sys.exit("needs the creator" if exc.code == "forbidden" else "no such event")
        except UnicodeError:
            sys.exit("guest CSV must be UTF-8")
        print(f"registered {registered}, pending {pending}, offline {offline}, bad rows {bad}")
        if came:  # the organizer's list of who came, after the event: each row counts as let in at the start
            with db.tx(con):
                # only this list's rows: an earlier sale list's no-shows stay not-come; read by the import's own
                # parser, so a BOM, quotes or a header row can't drop or add a row
                sids = sorted({sid for sid, *_ in guests.parse_csv(lines)[0] if sid}) or [""]
                marked = con.execute(f"""UPDATE event_guests SET came_at = (SELECT starts_at FROM events WHERE id = ?)
                    WHERE event_id = ? AND came_at IS NULL AND walk_in = 0 AND student_id IN ({",".join("?" * len(sids))})""",
                    (eid, eid, *sids)).rowcount
            print(f"came {marked}, claimed {guests.claim_event(con, eid)}")
    elif cmd == "checkin" and len(args) in (4, 5) and args[1] == "expect" and CLI_ID.fullmatch(args[2]) and args[4:] in ([], ["--only"]):
        # ponytail: a session's expected list from a base64 gzip JSON argument ([{"name", "studentId"}]), for a team
        # list wanted on the spot; no file reaches the container otherwise
        raw = cli._unpack_gz("".join(args[3].split()), "people")
        try:
            people = _checkin_people(raw)
            for p in people:
                for field in ("name", "studentId"):
                    if not isinstance(p.get(field), str) or not p[field].strip():
                        sys.exit("people: each row needs a name and studentId")
                    p[field].encode("utf-8")  # SQLite requires valid Unicode even for escaped JSON strings.
        except (ValueError, RecursionError):
            sys.exit("people: expected valid JSON and Unicode text")
        sid = int(args[2])
        if args[4:]:
            cli._confirm(f"Replace the expected list for session {sid}", confirmed)
        with db.tx(con):
            if not one(con, "SELECT 1 FROM qr_sessions WHERE id = ?", sid):
                sys.exit("no such session")
            if args[4:]:  # --only: this list replaces the one frozen before (the club's roster)
                con.execute("DELETE FROM qr_expected WHERE session_id = ?", (sid,))
            for p in people:
                con.execute("INSERT OR IGNORE INTO qr_expected (session_id, email, full_name, student_id) VALUES (?, ?, ?, ?)",
                            (sid, f"id:{p['studentId']}".lower(), p["name"], p["studentId"]))
        print(f"session {sid}, {con.execute('SELECT COUNT(*) FROM qr_expected WHERE session_id = ?', (sid,)).fetchone()[0]} expected")
    elif cmd == "checkin" and len(args) in (4, 5) and args[1] == "new":
        from . import checkin
        org = (one(con, "SELECT id FROM orgs WHERE slug = ?", args[4]) or sys.exit(f"no club {args[4]!r} (see `orgs`)"))[0] if len(args) == 5 else None
        try:
            people = _checkin_people(Path(args[3]).read_text(encoding="utf-8"))
        except (ValueError, OSError, RecursionError):
            sys.exit("people: expected a readable UTF-8 JSON file")
        if any(p.get("email") and not isinstance(p["email"], str) for p in people):
            sys.exit("people: email must be text")
        try:
            sid = checkin.new(con, args[2], people, org)
        except (UnicodeError, OverflowError, sqlite3.IntegrityError, sqlite3.ProgrammingError):
            sys.exit("could not create check-in session: check the people file and club")
        except ApiError as exc:
            sys.exit(f"refused: {exc.code} {exc.message or ''}".rstrip())
        n = con.execute("SELECT COUNT(*) FROM qr_expected WHERE session_id = ?", (sid,)).fetchone()[0]
        who = f"{args[4]}'s organizers and the admin" if org else "the admin only"
        print(f"session {sid}, {n} expected; run by {who} (pair /show from the app)")
    elif cmd == "grant" and len(args) == 4 and args[1] == "session" and CLI_ID.fullmatch(args[2]):  # a badge to everyone counted in a check-in session
        from . import checkin
        owner = one(con, "SELECT id FROM users WHERE is_founder = 1 AND role = 'admin'")
        if not owner:
            sys.exit("no owner (the founder admin) yet")
        try:
            n = checkin.grant_all(con, Viewer(owner[0], 'admin', True), int(args[2]), args[3])["granted"]
        except ApiError as exc:
            sys.exit(f"refused: {exc.code} {exc.message or ''}".rstrip())
        print(f"granted {args[3]} to {n} people")
    elif cmd == "came" and len(args) == 3 and CLI_ID.fullmatch(args[2]):  # the creator alone, on the organizers' word
        uid, eid = _user(con, args[1])["id"], int(args[2])
        with db.tx(con):
            e = one(con, "SELECT starts_at FROM events WHERE id = ?", eid)
            if not e:
                raise SystemExit("no such event")
            guests._ticket(con, eid, uid, None)
            con.execute("""UPDATE registrations SET checked_in_at = COALESCE(checked_in_at, ?), checkin_manual = 1
                WHERE event_id = ? AND user_id = ?""", (e["starts_at"] or now(), eid, uid))
            log_action(con, None, "came_by_hand", f"event:{eid}", json.dumps({"user": uid}))
        print("came")
    elif cmd == "seat" and len(args) == 3 and CLI_ID.fullmatch(args[2]):  # the creator alone, by hand: e.g. a bank that won't share the receipt
        from .logic import seats
        print(seats.seat_by_hand(con, _user(con, args[1])["id"], int(args[2])))
    elif cmd == "guest-names" and len(args) == 2 and args[1].isdigit():  # the door's list by name: student_id,name,adult,username
        named, added = guests.door_names(con, int(args[1]), gz.decode("utf-8", "replace").splitlines() if gz is not None else sys.stdin)
        print(f"named {named}, added {added}")
    elif cmd == "unseat" and len(args) == 3 and CLI_ID.fullmatch(args[2]):  # the creator alone, by hand: an organizer's swap of a guest
        from .logic import seats
        uid, eid = _user(con, args[1])["id"], int(args[2])
        with db.tx(con):
            r = one(con, "SELECT * FROM registrations WHERE event_id = ? AND user_id = ? AND status != 'cancelled'", eid, uid)
            if not r:
                raise SystemExit("no seat")
            seats._seat_out(con, r, "removed")
            notify(con, uid, "seat_removed", f"event:{eid}:{now()}", seats.as_was(con, eid))  # the same template as an organizer's removal
            log_action(con, None, "unseat_by_hand", f"event:{eid}", json.dumps({"user": uid}))
        print("removed")
    else:
        sys.exit(usage)
