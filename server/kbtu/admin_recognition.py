"""Admin badges, credits, team listings and manual donations."""
from __future__ import annotations

import re
import shlex
import sys
import time

from . import admin_common as cli, config, db
from .admin_common import CLI_ID, _user, print
from .logic import ApiError, Viewer, credits, now, one, rows
from .logic.core import TZ


def run(con, cfg: config.Config, args: list[str], confirmed: bool, usage: str | None) -> None:
    cmd = args[0]
    if cmd == "credit" and args[1:2] in (["add"], ["gh"], ["ship"], ["list"], ["del"], ["ask"]):  # the people of the app (logic/credits.py)
        try:
            if args[1] == "add" and len(args) >= 7:
                opts, rest = {}, args[7:]
                while rest:
                    opt = rest.pop(0)
                    if opt in opts:
                        sys.exit(usage)
                    if opt == "--gh" and rest and not rest[0].startswith("--"):
                        opts[opt] = rest.pop(0)
                    else:
                        sys.exit(usage)
                print(f"credit {credits.add(con, *args[2:7], gh=opts.get('--gh'))} (suggested; `credit ship` lists it)")
                print(f"check before shipping: {credits.REMIND}")
            elif args[1] == "gh" and len(args) == 4:
                credits.set_gh(con, int(args[2]), args[3])
                print(f"credit {int(args[2])}: gh {args[3]}")
            elif args[1] == "ship" and len(args) in (3, 4):
                print(f"credit {int(args[2])} shipped {credits.ship(con, int(args[2]), *args[3:])}")
            elif args[1] == "del" and len(args) == 3 and CLI_ID.fullmatch(args[2]):
                cli._confirm(f"Delete credit {int(args[2])}", confirmed)
                credits.delete(con, int(args[2]))
                print(f"credit {int(args[2])} deleted")
            elif args[1] == "ask" and args[2:] in ([], ["--dry"]):
                print(f"{'would queue' if args[2:] else 'queued'} {credits.ask(con, dry=bool(args[2:]))}")
            elif args[1] == "list" and len(args) == 2:
                for r in rows(con, f"""SELECT c.*, u.id AS uid, k.id AS rev, k.show, k.version FROM credits c
                        LEFT JOIN users u ON u.tg_id = c.tg_id AND u.tg_id > 0 {credits._LAST} ORDER BY c.id"""):
                    tg = None if r["tg_id"] is None else f"tg {r['tg_id']}" + ("" if r["uid"] else " (no account)")
                    who = " + ".join(x for x in (tg, r["gh"] and f"gh {r['gh']}", r["name"] and f"name {r['name']}") if x) or "deleted account"
                    said = {None: "no answer", True: "yes", False: "no"}[credits._said(r)]
                    print(f"#{r['id']}  {r['shipped_on'] or 'suggested'}  {r['kind']}  {who}, {said}  {r['ru']} | {r['kk']} | {r['en']}")
            else:
                sys.exit(usage)
        except ValueError as exc:
            sys.exit(str(exc))
    elif cmd == "team" and len(args) == 3 and args[1] in ("add", "del"):  # People of the app's Team (logic/credits.py)
        u = _user(con, args[2])
        changed = credits.team(con, u["id"], args[1] == "add")
        print(f"@{u['tg_username'] or u['tg_id']}: " + ("on the Team (shown after their yes; `credit ask` asks)" if args[1] == "add" else "off the Team")
              + ("" if changed else " already"))
    elif cmd == "donation" and args[1:2] == ["add"] and 4 <= len(args) - ("--again" in args) <= 5 and args[2].isdigit() and args[3].isdigit():
        from .logic import donations
        u = one(con, "SELECT id FROM users WHERE tg_id = ? AND tg_id > 0", int(args[2]))
        if not u:
            sys.exit(f"{args[2]}: not found — they must open the app once")
        try:
            did = donations.add_manual(con, u["id"], int(args[3]), *[a for a in args[4:] if a != "--again"], again="--again" in args)
        except ValueError:
            sys.exit("date: YYYY-MM-DD")
        except ApiError as e:
            sys.exit(f"{e.code} {e.message}".strip())
        sum_ = donations.total(con, u["id"])
        print(f"donation {did}: total {sum_} KZT, tier {donations.tier(sum_)}, "
              + ("public" if donations.public(con, u["id"]) else "hidden (their own switch on the Support page)"))
    elif cmd == "donation" and args[1:2] == ["remove"] and len(args) == 3 and CLI_ID.fullmatch(args[2]):  # a manual row typed wrong
        from .logic import donations
        cli._confirm(f"Remove donation {int(args[2])}", confirmed)
        try:
            uid = donations.remove_manual(con, int(args[2]))
        except ApiError as e:
            sys.exit(f"{e.code} {e.message}".strip())
        sum_ = donations.total(con, uid)
        print(f"donation {args[2]} removed: total {sum_} KZT, tier {donations.tier(sum_)}")
    elif cmd == "donation" and args[1:] == ["list"]:  # internal ids and amounts only: no name, no Telegram id
        from .logic import donations
        for r in rows(con, "SELECT id, user_id, amount, source, flags, status, created_at FROM donations ORDER BY id"):
            day = time.strftime("%Y-%m-%d", time.gmtime(r["created_at"] + 5 * 3600))
            print(f"#{r['id']}  user {r['user_id']}  {r['amount'] or '-'}  {'manual' if r['flags'] == 'manual' else r['source']}  {r['status']}  {day}  "
                  f"public {'yes' if donations.public(con, r['user_id']) else 'no'}")
    elif cmd in ("honor", "honor-off"):
        from .logic.profiles import grant, take_back
        confirmed = args[1:2] == ["--yes"]
        if confirmed:
            args = [cmd, *args[2:]]
        if len(args) < 2 or (cmd == "honor-off" and len(args) != 2):
            sys.exit("honor <user id or @username> [reason] | honor-off <user id or @username>")
        uid = _account(con, args[1])
        cli._confirm(f"{cmd} for app user {uid}", confirmed)
        try:
            with db.tx(con):
                v = _creator(con)
                if cmd == "honor":
                    grant(con, v, uid, "honor", reason=" ".join(args[2:]))
                    undo = ["honor-off", f"id:{uid}"]
                else:
                    prior = take_back(con, v, uid, "honor")["reason"]
                    undo = ["honor", f"id:{uid}"] + ([prior] if prior else [])
            print("Undo with", shlex.join(undo))
        except ApiError as e:
            sys.exit(f"refused: {e.code} {e.message}".strip())
    elif cmd == "grant" and args[1:2] == ["bug"]:  # +1 Bug hunter, as Admin -> a person's awards -> Bug hunter gives it
        from .logic.grants import grant
        confirmed = args[2:3] == ["--yes"]
        args = [*args[:2], *args[3:]] if confirmed else args
        if len(args) != 4 or not args[3].strip():
            sys.exit('grant bug [--yes] <@username | telegram id> "<note>"')
        uid = _account(con, args[2])
        u = one(con, """SELECT u.tg_username, s.user_id IS NOT NULL AS student, (SELECT COUNT(*) FROM achievement_grants
            WHERE user_id = u.id AND code = 'bugs') AS n FROM users u LEFT JOIN students s ON s.user_id = u.id WHERE u.id = ?""", uid)
        if not u["student"]:
            sys.exit("not a linked KBTU student: Bug hunter is for students only")
        print(f"Bug hunter +1 for app user {uid} (@{u['tg_username'] or '-'}): {u['n']} -> {u['n'] + 1}, note: {args[3]}")
        cli._confirm("Grant", confirmed)
        try:
            with db.tx(con):
                grant(con, _creator(con), uid, "bugs", reason=args[3])
        except ApiError as e:
            sys.exit(f"refused: {e.code} {e.message}".strip())
        print("granted; the bot's card goes in a minute if a level was reached. Undo: Admin -> their awards -> Bug hunter -> "
              "Take back (takes back all their Bug hunter grants)")
    elif cmd == "claim" and len(args) == 5 and args[1] == "new" and args[3] == "--until":
        import calendar
        from .logic.profiles import claim_link
        try:  # the end of that day in Almaty (UTC+5)
            token = claim_link(con, args[2], calendar.timegm(time.strptime(args[4], "%Y-%m-%d")) + 86400 - TZ)
        except (ValueError, ApiError):
            sys.exit("claim new <init26 | creator_laugh | creator_found> --until YYYY-MM-DD (today or later; the owner set: founder)")
        print(f"https://t.me/{cfg.bot_username}?startapp=gl_{token}")
        print(f"until {args[4]} 23:59 Almaty; to stop it early: claim close {token}")
    elif cmd == "claim" and len(args) == 3 and args[1] == "close":
        n = con.execute("UPDATE grant_links SET expires_at = ? WHERE token = ? AND multi = 1 AND expires_at > ?", (now(), args[2], now())).rowcount
        print("closed" if n else "no open claim link with that token")
    else:
        sys.exit(usage)


def _account(con, who: str) -> int:
    """One app account by id:<app id>, a bare number (app id or Telegram id) or @username; anything else exits."""
    if re.fullmatch(r"id:[0-9]+", who):
        matches = rows(con, "SELECT id FROM users WHERE id = ? AND tg_id > 0", who[3:])
    elif who.isascii() and who.isdecimal():
        matches = rows(con, "SELECT id FROM users WHERE (id = ? OR tg_id = ?) AND tg_id > 0", who, who)
    elif who.startswith("@") and len(who) > 1:
        matches = rows(con, "SELECT id FROM users WHERE tg_username = ? COLLATE NOCASE AND tg_id > 0", who[1:])
    else:
        sys.exit("expected a user id or @username")
    if len(matches) != 1:
        sys.exit("no unique match for that account; use id:<app user id> or @username")
    return matches[0]["id"]


def _creator(con) -> Viewer:
    """The active founder admin: CLI grants are given as theirs."""
    owner = one(con, "SELECT id FROM users WHERE is_founder = 1 AND role = 'admin' AND banned_at IS NULL AND tg_id > 0")
    if not owner:
        sys.exit("no active creator admin")
    return Viewer(owner[0], "admin", True)
