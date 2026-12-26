"""Admin account access, identity corrections, imports and support desks."""
from __future__ import annotations

import json
import re
import sqlite3
import sys
import time

from . import admin_common as cli, db
from .admin_common import CLI_ID, EVENT_STDIN, _user, print
from .logic import ARCHIVE, STUDENT_ID, ApiError, fix_identity, guests, log_action, now, one, rows
from .logic.account import move
from .logic.account.signin import end_access, staff_row
from .logic.core import is_staff


def _confirmed_user(con, u: sqlite3.Row) -> sqlite3.Row:
    # A concurrent account move can change which app account a confirmed Telegram ID belongs to.
    return one(con, "SELECT * FROM users WHERE id = ? AND tg_id = ?", u["id"], u["tg_id"]) or sys.exit("account changed; retry the command")



def _staff_undo(con, uid: int) -> int:
    """The row a staff-ok or DMP's-list sign-in made (a policy version, not 'staff': `staff` typed by hand stays)."""
    return con.execute("DELETE FROM students WHERE user_id = ? AND student_id = ? AND consent_version != 'staff'", (uid, f"staff{uid}")).rowcount



def run(con, args: list[str], gz: bytes | None, confirmed: bool, usage: str | None) -> None:
    cmd = args[0]
    if cmd == "users":
        for u in rows(con, """SELECT u.tg_id, u.tg_username, u.tg_first_name, u.role, s.user_id IS NOT NULL AS student
                FROM users u LEFT JOIN students s ON s.user_id = u.id WHERE u.tg_id > 0 ORDER BY u.created_at"""):
            print(f"{u['tg_id']:>12}  @{u['tg_username'] or '-':<20} {u['tg_first_name']:<16} {'student' if u['student'] else 'guest':<8} {u['role']}")
    elif cmd == "founder" and len(args) == 2:
        u = _user(con, args[1])
        cli._confirm(f"Make Telegram {u['tg_id']} the sole Creator", confirmed)
        with db.tx(con):
            u = _confirmed_user(con, u)
            con.execute("UPDATE users SET is_founder = (id = ?)", (u["id"],))  # one Creator
            log_action(con, None, "founder", f"user:{u['id']}")
        print(f"@{u['tg_username'] or u['tg_id']} is the Creator")
    elif cmd in ("look-grant", "look-revoke") and len(args) == 3 and (args[2] in ARCHIVE or args[2] == "all-dota"):
        u = _user(con, args[1])
        looks = [x for x in ARCHIVE if x.startswith("dota_")] if args[2] == "all-dota" else [args[2]]
        with db.tx(con):
            u = _confirmed_user(con, u)
            for x in looks:
                if cmd == "look-grant":
                    con.execute("INSERT OR IGNORE INTO look_grants (user_id, look) VALUES (?, ?)", (u["id"], x))
                else:
                    con.execute("DELETE FROM look_grants WHERE user_id = ? AND look = ?", (u["id"], x))
            log_action(con, None, cmd, f"user:{u['id']}", json.dumps({"looks": looks}))
        print(f"@{u['tg_username'] or u['tg_id']}: " + ("granted " if cmd == "look-grant" else "revoked ") + ", ".join(looks))
    elif cmd == "mark" and len(args) == 3 and args[2] in ("idea", "none"):
        u = _user(con, args[1])
        with db.tx(con):
            if args[2] != "none":
                con.execute("UPDATE users SET mark = NULL WHERE mark = ?", (args[2],))  # one person each
            con.execute("UPDATE users SET mark = ? WHERE id = ?", (None if args[2] == "none" else args[2], u["id"]))
        print(f"@{u['tg_username'] or u['tg_id']}: mark {args[2]}")
    elif cmd == "move" and (len(args) == 3 or args[3:] == ["--merge-credits"]):  # the owner checked both Telegrams with the student: no in-app proof to phish
        a = one(con, "SELECT * FROM users WHERE id = ? AND tg_id < 0 AND created_at > 0", args[1][1:]) if args[1].startswith("#") else None
        a, b = a or _user(con, args[1]), _user(con, args[2])  # '#<account id>': one a restore shut (signin.shut_out), on no Telegram
        cli._confirm(f"Move the account from Telegram {a['tg_id']} to {b['tg_id']}", confirmed)
        with db.tx(con):
            a, b = _confirmed_user(con, a), _confirmed_user(con, b)
            try:  # the transaction rolls back on a refusal: nothing moved
                move.move(con, a, b, merge=len(args) == 4)
            except ValueError as exc:
                sys.exit(f"refused: {exc}")
            end_access(con, a["id"])
            log_action(con, None, "account_move", f"user:{a['id']}", json.dumps({"other": b["id"]}))
        print(f"moved: the account is on @{b['tg_username'] or b['tg_id']} now (run move again the other way to undo)")
        if a["banned_at"] is not None:
            print("both are banned now: lift the owner's in Admin, the old Telegram's stays")
    elif cmd == "unlink" and len(args) == 2:  # the card number stays (users.card_no): signing in again gets it back
        u = _user(con, args[1])
        cli._confirm(f"Unlink the KBTU account from Telegram {u['tg_id']}", confirmed)
        with db.tx(con):
            u = _confirmed_user(con, u)
            n = con.execute("DELETE FROM students WHERE user_id = ?", (u["id"],)).rowcount
            for t in ("schedule_classes", "timetable_reads", "timetable_yes"):
                con.execute(f"DELETE FROM {t} WHERE user_id = ?", (u["id"],))
            # a fresh start: staff again only by staff-ok (or DMP's list, added again)
            if con.execute("DELETE FROM staff_ok WHERE user_id = ?", (u["id"],)).rowcount + con.execute(
                    "DELETE FROM dmp_list WHERE tg_id = ?", (u["tg_id"],)).rowcount:
                log_action(con, None, "staff_ok_revoke", f"user:{u['id']}", json.dumps({"by": "unlink"}))
        print(f"@{u['tg_username'] or u['tg_id']}: " + ("unlinked, signing in with KBTU links again" if n else "wasn't linked"))
    elif cmd == "dmp" and args[1:] == ["list"]:  # by the id alone (a username can be stale); signed in: confirmed by Microsoft
        for r in rows(con, """SELECT d.*, u.tg_first_name, s.user_id AS signed FROM dmp_list d LEFT JOIN users u ON u.tg_id = d.tg_id
                LEFT JOIN students s ON s.user_id = u.id AND s.manual = 0 ORDER BY d.id"""):
            who = " = ".join(x for x in ("@" + r["tg_username"] if r["tg_username"] else "", str(r["tg_id"] or "")) if x)
            print(who + (f" ({r['tg_first_name']})" if r["tg_first_name"] else "") + ": "
                  + ("waiting: binds to whoever opens the app with this username first" if r["tg_id"] is None
                     else "signed in" if r["signed"] else "greeted" if r["greeted_at"] else "not greeted yet"))
    elif cmd == "dmp" and len(args) > 2 and args[1] in ("add", "del"):
        keys = []
        for w in (a.strip() for a in args[2:]):  # the whole batch checked before anything is written
            if re.fullmatch(r"[1-9][0-9]{0,15}", w):
                keys.append(("tg_id", int(w)))
            elif re.fullmatch(r"@?[A-Za-z][A-Za-z0-9_]{3,31}", w):
                keys.append(("tg_username", w.lstrip("@")))
            else:
                sys.exit(f"not a Telegram id or @username: {w!r}")
        undone = 0
        with db.tx(con):
            if args[1] == "add":
                n = sum(con.execute(f"INSERT OR IGNORE INTO dmp_list ({c}, added_at) VALUES (?, ?)", (x, now())).rowcount for c, x in keys)
            else:  # by id: its waiting username row too (one person, one removal)
                gone = [t for c, x in keys for (t,) in con.execute(
                    "DELETE FROM dmp_list WHERE tg_id = ? OR tg_id IS NULL AND tg_username = (SELECT tg_username FROM users WHERE tg_id = ?) RETURNING tg_id"
                    if c == "tg_id" else "DELETE FROM dmp_list WHERE tg_username = ? RETURNING tg_id", (x, x) if c == "tg_id" else (x,)).fetchall()]
                n, ids = len(gone), [t for t in gone if t is not None]
                # the sign-in the list let in goes with it, unless staff-ok still says so
                for (uid,) in rows(con, f"""SELECT id FROM users WHERE tg_id IN ({','.join('?' * len(ids))})
                        AND id NOT IN (SELECT user_id FROM staff_ok)""", *ids) if ids else []:
                    undone += _staff_undo(con, uid)
            log_action(con, None, f"dmp_{args[1]}", "dmp_list", json.dumps({"n": n, **({"undone": undone} if undone else {})}))
        print(f"{n} {'added' if args[1] == 'add' else 'removed'}" + (f" ({undone} sign-in undone)" if undone else "")
              + f", {one(con, 'SELECT COUNT(*) FROM dmp_list')[0]} on the list")
    elif cmd == "staff-ok" and args[1:] == ["list"]:
        for r in rows(con, """SELECT u.tg_id, u.tg_username, u.tg_first_name, k.granted_at, s.student_id FROM staff_ok k JOIN users u ON u.id = k.user_id
                LEFT JOIN students s ON s.user_id = u.id ORDER BY k.granted_at"""):
            print(f"@{r['tg_username'] or r['tg_id']} ({r['tg_first_name']}) since {time.strftime('%Y-%m-%d', time.gmtime(r['granted_at']))}: "
                  + ("signed in" if r["student_id"] else "not signed in yet"))
    elif cmd == "staff-ok" and len(args) in (2, 3) and (len(args) == 2 or args[1] == "revoke"):
        u = _user(con, args[-1])
        who = f"@{u['tg_username'] or u['tg_id']}"
        if len(args) == 2:
            s = one(con, "SELECT student_id FROM students WHERE user_id = ?", u["id"])
            if s and not s["student_id"].startswith("staff"):
                sys.exit(f"{who}: signed in as a student already (unlink first, or `staff {who}`)")
            with db.tx(con):
                if con.execute("INSERT OR IGNORE INTO staff_ok (user_id, granted_at) VALUES (?, ?)", (u["id"], now())).rowcount:
                    log_action(con, None, "staff_ok", f"user:{u['id']}")
            print(f"{who}: staff, signs in with Microsoft alone")
        else:
            with db.tx(con):
                n = con.execute("DELETE FROM staff_ok WHERE user_id = ?", (u["id"],)).rowcount
                n += con.execute("DELETE FROM dmp_list WHERE tg_id = ?", (u["tg_id"],)).rowcount  # DMP's list says the same: off it too
                gone = _staff_undo(con, u["id"])  # the next sign-in is a student's
                if n or gone:
                    log_action(con, None, "staff_ok_revoke", f"user:{u['id']}", json.dumps({"row": bool(gone)}))
            print(f"{who}: " + ("revoked" + (", its sign-in undone" if gone else "") if n or gone else "had no staff-ok"))
    elif cmd == "confirm" and len(args) == 2:
        u = _user(con, args[1])
        with db.tx(con):
            n = con.execute("UPDATE students SET manual = 0, verified_at = ? WHERE user_id = ? AND manual = 1", (now(), u["id"])).rowcount
            if n:
                guests.claim(con, u["id"])
        print(f"@{u['tg_username'] or u['tg_id']}: " + ("confirmed" if n else "nothing typed in to confirm"))
    elif cmd == "staff" and len(args) in (4, 5):  # the student ID can't be a real one, so a KBTU sign-in is refused
        u = _user(con, args[1])
        cli._confirm(f"Make Telegram {u['tg_id']} staff", confirmed)
        with db.tx(con):
            u = _confirmed_user(con, u)
            if one(con, "SELECT 1 FROM students WHERE user_id = ?", u["id"]):
                sys.exit(f"@{u['tg_username'] or u['tg_id']}: already signed in with KBTU or staff")
            staff_row(con, u["id"], args[2], args[3], args[4] if len(args) == 5 else None)
        print(f"@{u['tg_username'] or u['tg_id']}: staff, acts as a student")
    elif cmd == "staff" and len(args) == 2:
        u = _user(con, args[1])
        cli._confirm(f"Convert Telegram {u['tg_id']} to staff and retire their card number", confirmed)
        with db.tx(con):
            u = _confirmed_user(con, u)
            s = one(con, "SELECT student_id, consent_version FROM students WHERE user_id = ?", u["id"])
            if not s or is_staff(s):
                sys.exit(f"@{u['tg_username'] or u['tg_id']}: " + ("already staff" if s else "not signed in: use staff <who> <first> <last>"))
            con.execute("UPDATE students SET consent_version = 'staff' WHERE user_id = ?", (u["id"],))
            con.execute("UPDATE users SET card_no = NULL WHERE id = ?", (u["id"],))
            con.execute("DELETE FROM achievement_grants WHERE user_id = ? AND code = 'first50'", (u["id"],))
            log_action(con, None, "staff_convert", f"user:{u['id']}")
        # its number stays a gap: moving the later ones down would hand someone a deleted account's burnt number
        print(f"@{u['tg_username'] or u['tg_id']}: staff now, card {u['card_no']} retired")
    elif cmd == "student" and len(args) == 6:
        u, sid, t = _user(con, args[1]), args[2].upper(), now()
        if not STUDENT_ID.fullmatch(sid) or args[5] not in "123456" or len(args[5]) != 1:
            sys.exit("student id like 24B031234; course 1-6")
        if one(con, "SELECT 1 FROM students WHERE user_id = ? OR student_id = ?", u["id"], sid):
            sys.exit("this person or this student ID is linked already: unlink first")
        with db.tx(con):
            con.execute("""INSERT INTO students (user_id, student_id, first_name, last_name, course, consent_version, consent_at,
                verified_at, synced_at) VALUES (?, ?, ?, ?, ?, 'admin', ?, ?, ?)""", (u["id"], sid, args[3], args[4], int(args[5]), t, t, t))
            guests.claim(con, u["id"])
        print(f"@{u['tg_username'] or u['tg_id']}: student {sid}")
    elif cmd == "fix" and len(args) == 3 and args[2] == "reset":  # support: My data's one-time corrections again
        u = _user(con, args[1])
        with db.tx(con):
            n = con.execute("UPDATE students SET fixed = '', once_was = '{}' WHERE user_id = ?", (u["id"],)).rowcount
            if n:
                log_action(con, None, "identity_fix_reset", f"user:{u['id']}")
        print(f"@{u['tg_username'] or u['tg_id']}: " + ("can correct the student ID and name once more" if n else "not a student"))
    elif cmd == "fix" and len(args) == 4 and args[2] in ("sid", "last", "first", "middle", "last-lat", "first-lat", "middle-lat"):
        u = _user(con, args[1])
        col = {"sid": "student_id", "last": "last_name", "first": "first_name", "middle": "middle_name",
               "last-lat": "last_lat", "first-lat": "first_lat", "middle-lat": "middle_lat"}[args[2]]
        try:
            fix_identity(con, u["id"], col, args[3], admin=True)  # no once, no year rule, no name tolerance; the old value to the audit log
        except ApiError as e:
            sys.exit(f"refused: {e.code} {e.message}".strip())  # sid_taken: unlink the holder first
        print(f"@{u['tg_username'] or u['tg_id']}: {args[2]} changed")
    elif cmd in ("prefill-import", "prefill-rest") and len(args) == 3 and args[1] == "--list" and re.fullmatch(r"[A-Za-z0-9_.-]{1,40}", args[2]):
        # values never printed: an error names the line, not what's on it
        import csv
        import io
        from .logic.account import PREFILL_COLS, prefill_import, prefill_rest_import
        reader = csv.reader(io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8-sig", newline=""))
        try:
            got = list(reader)
        except (csv.Error, UnicodeDecodeError):
            sys.exit(f"line {reader.line_num + 1}: not a UTF-8 CSV line; nothing imported")
        if not got or tuple(c.strip().lower() for c in got[0]) != PREFILL_COLS:
            sys.exit("the first line must be: " + ",".join(PREFILL_COLS))
        for i, r in enumerate(got[1:], 2):
            if len(r) != len(PREFILL_COLS) or r[-1].strip() not in ("0", "1", ""):
                sys.exit(f"line {i}: {len(PREFILL_COLS)} columns wanted, came 0 or 1; nothing imported")
        if len(got) < 2:
            sys.exit("no rows")
        rest = cmd == "prefill-rest"
        try:
            n = (prefill_rest_import if rest else prefill_import)(con, [dict(zip(PREFILL_COLS, r)) for r in got[1:]], args[2])
        except ValueError:
            sys.exit(f"list {args[2]!r}: its rest was stored already, or prefill-import never ran it (run that first)" if rest
                     else f"list {args[2]!r} was imported already: each list runs once (a deleted account's row must not come back)")
        print("  ".join(f"{k} {n.get(k, 0)}" for k in (("rows", "in_prefill", "gone", "matched", "badged", "stored", "sits") if rest else (
            "rows", "kept", "same", "badged", "bad_email", "bad_id", "dup_email", "dup_id", "signed_up", "id_held", "bad_phone"))))
        table = "prefill_rest" if rest else "prefill"
        print(f"{one(con, f'SELECT COUNT(*) FROM {table}')[0]} rows wait in {table}")
    elif cmd == "latin-names" and args[1:] in ([], ["--apply"]):  # counts only, never a name
        from .logic.account import latin_names
        n = latin_names(con, "--apply" in args)
        for k in sorted(n):
            print(f"{n[k]:>8}  {k}")
        print("written" if "--apply" in args else "nothing written (add --apply)")
    elif cmd in ("claims-import", "claims-undo") and len(args) == 2 or cmd == "claims-forget" and len(args) == 1:
        from .logic import claims
        owner = one(con, "SELECT id FROM users WHERE is_founder = 1 AND role = 'admin' AND banned_at IS NULL AND tg_id > 0") \
            or sys.exit("needs the active creator admin: the audit log needs who did it")
        try:
            if cmd == "claims-undo":
                if not CLI_ID.fullmatch(args[1]):
                    sys.exit("claims-undo: a batch number")
                claims.undo(con, owner[0], int(args[1]))
                print(f"batch {args[1]} undone")
            elif cmd == "claims-forget":
                print(f"deleted {claims.forget(con, owner[0], (gz if gz is not None else sys.stdin.buffer.read(200))[:200].decode('utf-8', 'replace'))}")
            else:
                batch, saved, bad = claims.load(con, owner[0], args[1], gz if gz is not None else sys.stdin.buffer.read(EVENT_STDIN + 1))
                print(f"batch {batch}: {saved} rows saved")
                for why in sorted({w for _, w in bad}):
                    print(f"malformed ({why}): rows {', '.join(str(n) for n, w in bad if w == why)}")
        except ApiError as exc:
            sys.exit(f"refused: {exc.message or exc.code}")
    elif cmd in ("appeals", "help") and len(args) >= 2:  # SG's appeals queue, or the help desk (desk "help")
        from .logic import appeals, stats
        owner = one(con, "SELECT id FROM users WHERE is_founder = 1 AND role = 'admin'") \
            or sys.exit("no owner (the founder admin) yet" + (": the audit log needs who did it" if cmd == "appeals" else ""))
        if args[1] in ("grant", "revoke") and len(args) == 3:
            u = _user(con, args[2])
            appeals.grant(con, owner[0], u["id"], args[1] == "grant", "sg" if cmd == "appeals" else "help")
            print(f"{args[1]}: @{u['tg_username'] or '-'} {u['tg_first_name']}")
        elif args[1] == "list":
            for u in rows(con, f"""SELECT u.tg_id, u.tg_username, u.tg_first_name FROM {'appeal_staff' if cmd == 'appeals' else 'help_staff'} a
                    JOIN users u ON u.id = a.user_id ORDER BY a.at"""):
                print(f"{u['tg_id']:>12}  @{u['tg_username'] or '-':<20} {u['tg_first_name']}")
        elif cmd == "help":
            sys.exit(usage)
        elif args[1] == "reveal" and len(args) == 5 and args[2].isdigit() and args[3] == "--reason":
            reason = args[4].strip() or sys.exit("--reason: why, in words")
            p = appeals.reveal(con, owner[0], int(args[2]), reason) or sys.exit(f"appeal {args[2]}: none (deleted, or its author deleted the account)")
            u = one(con, "SELECT tg_id, tg_username FROM users WHERE id = ?", p["id"])
            print(f"appeal {args[2]}: {p['first_name'] or p['tg_first_name']} {p['last_name'] or ''}  @{u['tg_username'] or '-'}  tg {u['tg_id']}")
        elif args[1] == "funnel" and len(args) <= 3 and all(a.isdigit() for a in args[2:]):
            days = int(args[2]) if args[2:] else 30
            day = stats._today() + 1
            for k in stats.APPEALS:
                print(f"{k:<10} {one(con, 'SELECT COALESCE(SUM(n), 0) FROM usage_days WHERE key = ? AND day >= ?', k, day - days)[0]}")
            for m in appeals.months(con):
                print(m["month"], m["total"], " ".join(f"{k} {n}" for k, n in sorted(m["topics"].items())))
        else:
            sys.exit(usage)
    else:
        sys.exit(usage)
