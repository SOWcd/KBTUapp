"""Admin broadcasts, notices and forum controls."""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

from . import config, db, push, texts
from .admin_common import _user, print
from .logic import log_action, notify, now, one, rows
from .logic.account.me_page import PLATFORMS
from .logic.core import ApiError, TZ


# broadcast-android's templates whose button opens the app's Google Play page instead of android.html (the referrer
# tells the Play Console these installs came from the bot)
PLAY_URL = "https://play.google.com/store/apps/details?id=kz.sow.kbtu&referrer=utm_source%3Dtelegram%26utm_medium%3Dbroadcast"
TO_PLAY = frozenset({"play_live"})


def _broadcast(con, name: str, url: str, target: str | None = None, platform: str | None = None, android: bool = False) -> None:
    """android (broadcast-android): to people seen on Android who haven't opened the installed app (android_app),
    the button to the configured android.html page in each one's language (TO_PLAY: the Google Play page as it is)."""
    if name == "penpal_invite":
        cfg = config.load()
        if not cfg.enable_penpal or platform is not None or android or url != f"https://t.me/{cfg.bot_username}?startapp=pp":
            sys.exit("broadcast: penpal_invite needs ENABLE_PENPAL and the configured bot's ?startapp=pp URL, without platform filters")
    if platform is not None and platform not in PLATFORMS:
        sys.exit(f"broadcast: --platform is one of {', '.join(PLATFORMS)}")
    if not android and not re.fullmatch(r"https://t\.me/[^\s\x00-\x1f\x7f-\x9f\\]*", url):
        sys.exit("broadcast: expected an https://t.me/ URL")
    if not all(texts.broadcast_message(lang, name) for lang in texts.BOT):
        sys.exit("broadcast: expected a translated bot template with a button and no required fields")
    from .outbox import CAPTION, picture
    if picture(name) and any(len(texts.broadcast_message(lang, name)[0]) > CAPTION for lang in texts.BOT):
        sys.exit(f"broadcast: a template with a picture is a caption of at most {CAPTION} characters")
    dry = target == "--dry"
    with db.tx(con, write=not dry):
        if not one(con, "SELECT 1 FROM users WHERE is_founder = 1 AND role = 'admin' AND banned_at IS NULL AND tg_id > 0"):
            sys.exit("broadcast: needs the active creator admin")
        only = None
        if target is not None and not dry:
            if re.fullmatch(r"@[A-Za-z0-9_]+", target):
                matches = rows(con, "SELECT id FROM users WHERE lower(tg_username) = lower(?) LIMIT 2", target[1:])
            elif re.fullmatch(r"[0-9]+", target):
                matches = rows(con, "SELECT id FROM users WHERE tg_id = ?", target)
            else:
                sys.exit("broadcast: expected @username or Telegram ID")
            if len(matches) != 1:
                sys.exit("broadcast: no unique preview recipient; use their Telegram ID")
            only = matches[0]["id"]
        if name == "penpal_invite":
            from .logic.penpal import invite_queue
            count = invite_queue(con, only, dry)
            print(f"{'would queue' if dry else 'queued'} {count}")
            return
        # everyone who hasn't turned broadcasts off (Settings, or the broadcast's own button); a preview goes regardless.
        # --platform: only those who opened the app on that kind of device in the last 90 days (user_platforms); a
        # preview goes regardless of it too
        recipients = """FROM users u WHERE u.can_dm = 1 AND u.banned_at IS NULL AND u.tg_id > 0 AND (u.n_broadcasts = 1 OR ? IS NOT NULL)
            AND (? IS NULL OR u.id = ?) AND (? IS NOT NULL OR NOT EXISTS (SELECT 1 FROM bot_outbox b
                WHERE b.user_id = u.id AND b.kind = 'app_broadcast' AND b.ref = ? AND b.error IS NULL))
            AND (? IS NULL OR ? IS NOT NULL OR EXISTS (SELECT 1 FROM user_platforms p WHERE p.user_id = u.id AND p.kind = ?))
            AND (? = 0 OR ? IS NOT NULL OR NOT EXISTS (SELECT 1 FROM android_app a WHERE a.user_id = u.id))"""  # a failed one, or a preview, may go again
        args = (only, only, only, only, name, platform, only, platform, android, only)
        # 'p': the row tells someone's device kind, so the nightly sweep deletes it after 90 days like user_platforms
        p = ", 'p', 1" if platform else ""
        if dry:
            count = one(con, f"SELECT COUNT(*) {recipients}", *args)[0]
        else:
            count = con.execute(f"""INSERT OR REPLACE INTO bot_outbox (user_id, kind, ref, payload, send_after)
                SELECT u.id, 'app_broadcast', ?, json_object('url', ? || CASE WHEN ? THEN '?lang=' || u.lang ELSE '' END{p}, 'preview', ?), ?
                {recipients} ORDER BY u.id""", (name, url, android and url != PLAY_URL, int(only is not None), now(), *args)).rowcount
    print(f"{'would queue' if dry else 'queued'} {count}")


def _notice_key(entry: str) -> str | None:
    """A list entry as a lowercase username or a Telegram ID: @Name, name, t.me/name, https://t.me/name; None: neither."""
    e = re.sub(r"^(?:https?://)?(?:www\.)?(?:t|telegram)\.me/", "", entry.strip(), flags=re.I).lstrip("@").split("?")[0].rstrip("/")
    return e.lower() if re.fullmatch(r"[0-9]{1,19}|[A-Za-z][A-Za-z0-9_]{3,31}", e) else None


def _notice(con, args: list[str], gz: bytes | None, usage: str | None) -> None:
    name, rest, params, to, dry, who = args[1], args[2:], {}, None, False, None
    while rest:
        flag = rest.pop(0)
        if flag == "--to" and rest and to is None:
            to = rest.pop(0)
        elif flag == "--param" and rest and re.fullmatch(r"[a-z]+=.+", rest[0], re.S):
            k, v = rest.pop(0).split("=", 1)
            params[k] = v
        elif flag == "--dry" and not dry and who is None:
            dry = True
        elif flag == "--preview" and rest and not dry and who is None:
            who = rest.pop(0)
        else:
            sys.exit(usage)
    if name not in texts.NOTICES:
        sys.exit(f"notice: the template is one of {', '.join(texts.NOTICES)}")
    try:
        for lang in texts.BOT:
            texts.bot_message(lang, name, **params)
    except KeyError as exc:
        sys.exit(f"notice: needs --param {exc.args[0]}=...")
    payload = json.dumps({"t": name, "p": params}, ensure_ascii=False)
    named = lambda u: json.dumps({"t": name, "p": params, "u": u}, ensure_ascii=False)  # noqa: E731  (by @username: outbox._deliver asks whose it is)
    with db.tx(con, write=not dry):
        owner = one(con, "SELECT id FROM users WHERE is_founder = 1 AND role = 'admin' AND banned_at IS NULL AND tg_id > 0") \
            or sys.exit("notice: needs the active creator admin")
        if who is not None:  # a preview goes again each time (the owner checks a changed text), reachable or not
            key = _notice_key(who) or sys.exit("notice: expected @username or Telegram ID")
            matches = rows(con, "SELECT id, can_dm FROM users WHERE tg_id = ?" if key.isdigit() else "SELECT id, can_dm FROM users WHERE lower(tg_username) = ? LIMIT 2", key)
            if len(matches) != 1 or not key.isdigit() and not matches[0]["can_dm"]:  # no chat with the bot: Telegram can't say whose the name is
                sys.exit("notice: no unique preview recipient; use their Telegram ID")
            ref = f"p{time.time_ns()}"
            con.execute("INSERT INTO bot_outbox (user_id, kind, ref, payload, send_after) VALUES (?, 'notice', ?, ?, ?)", (matches[0]["id"], ref, payload if key.isdigit() else named(key), now()))
            log_action(con, owner[0], "notice", f"notice:{ref}", json.dumps({"template": name, "params": params, "preview": 1}, ensure_ascii=False))
            print("queued preview 1")
            return
        if gz is not None:
            raw = gz
        elif to is not None:
            try:
                raw = Path(to).read_bytes()
            except OSError:
                sys.exit(f"notice: can't read {to}")
        else:
            sys.exit("notice: --to <file> (or --gz) names the list")
        try:
            entries = [e for e in re.split(r"[\s,;]+", raw.decode("utf-8-sig")) if e]
        except UnicodeError:
            sys.exit("notice: the list must be UTF-8 text")
        ref = f"{name}:{time.strftime('%Y-%m-%d', time.gmtime(now() + TZ))}"  # one a day per person: a rerun queues nobody twice
        reach, unreachable, missing, seen = {}, [], [], set()
        ok = {r[0]: r[1] for r in rows(con, f"SELECT id, can_dm FROM users u WHERE {push.reach(now())} AND banned_at IS NULL AND tg_id > 0")}  # once: a long list holds the lock
        for entry in entries:
            key = _notice_key(entry)
            if key is not None and key in seen:
                continue
            seen.add(key)
            us = rows(con, f"SELECT id FROM users WHERE {'tg_id = ?' if key.isdigit() else 'lower(tg_username) = ?'} LIMIT 2", key) if key else []
            if len(us) > 1:  # a username given up and taken by someone else: the app can't tell whose it is now
                missing.append(f"{entry} (several accounts: use their Telegram ID)")
                continue
            if us and not key.isdigit() and ok.get(us[0]["id"]) == 0:  # no chat with the bot: Telegram can't say whose the name is
                unreachable.append(f"{entry} (only in the app: use their Telegram ID)")
            elif us and us[0]["id"] in ok:
                # by @username: the postman asks Telegram whose it is before it sends (outbox._deliver); by ID nothing to ask
                reach[us[0]["id"]] = None if key.isdigit() or reach.get(us[0]["id"], key) is None else key
            else:
                (unreachable if us else missing).append(entry)
        if dry:
            print(f"reachable {len(reach)}, not reachable {len(unreachable)}, not found {len(missing)}")
            return
        queued = sum(con.execute("""INSERT INTO bot_outbox (user_id, kind, ref, payload, send_after) VALUES (?, 'notice', ?, ?, ?)
                                 ON CONFLICT (user_id, kind, ref) DO UPDATE SET payload = excluded.payload, send_after = excluded.send_after, error = NULL
                                 WHERE error = 'username'""",  # not theirs by name: the same day again, by their ID
                                 (uid, ref, named(u) if u else payload, now())).rowcount for uid, u in reach.items())
        log_action(con, owner[0], "notice", f"notice:{ref}", json.dumps({"template": name, "params": params, "queued": queued,
                   "unreachable": len(unreachable), "missing": len(missing)}, ensure_ascii=False))
    print(f"queued {queued} (already queued {len(reach) - queued}), not reachable {len(unreachable)}, not found {len(missing)}")
    for e in unreachable:
        print("not reachable", e)
    for e in missing:
        print("not found", e)



def run(con, cfg: config.Config, args: list[str], gz: bytes | None, usage: str | None) -> None:
    cmd = args[0]
    if cmd == "broadcast" and gz is None and len(args) - 2 * ("--platform" in args) in (3, 4):
        rest = args[1:]
        platform = None
        if "--platform" in rest:
            at = rest.index("--platform")
            if at < 2 or at + 1 >= len(rest):
                sys.exit("broadcast: --platform android | ios | desktop | web")
            platform = rest.pop(at + 1)
            rest.pop(at)
        _broadcast(con, *rest, platform=platform)
    elif cmd == "notice" and len(args) >= 2:
        _notice(con, args, gz, usage)
    elif cmd == "broadcast-android" and len(args) in (2, 3) and gz is None:
        page = PLAY_URL if args[1] in TO_PLAY else f"https://{cfg.domain}/android.html"
        _broadcast(con, args[1], page, *args[2:], platform="android", android=True)
    elif cmd == "android-welcome" and (len(args) == 2 or args[1:] == ["on", "--dry"]):
        from .logic.account import WELCOME
        if args[1] == "off":
            with db.tx(con):
                con.execute("DELETE FROM meta WHERE key = ?", (WELCOME,))
            print("off")
        elif args[1] == "on":  # from now on, and to whoever opened the installed app before the yes
            dry = args[2:] == ["--dry"]
            with db.tx(con, write=not dry):
                if dry:
                    n = one(con, """SELECT COUNT(*) FROM android_app a WHERE NOT EXISTS (SELECT 1 FROM bot_outbox b
                        WHERE b.user_id = a.user_id AND b.kind = ? AND b.ref = '')""", WELCOME)[0]
                else:
                    con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, 'on')", (WELCOME,))
                    n = con.execute("""INSERT OR IGNORE INTO bot_outbox (user_id, kind, ref, payload, send_after)
                        SELECT user_id, ?, '', '{}', ? FROM android_app ORDER BY user_id""", (WELCOME, now())).rowcount
            print(f"{'would queue' if dry else 'on, queued'} {n}")
        else:  # a preview to one person, again each time (its own ref)
            with db.tx(con):
                notify(con, _user(con, args[1])["id"], WELCOME, f"p{now()}")
            print("queued 1")
    elif cmd == "newcomer-notices" and len(args) == 2:
        from .logic import newcomer_notices
        if args[1] in ("on", "off"):
            newcomer_notices.set_enabled(con, args[1] == "on")
            print(args[1] + (" (waiting for forum-notices on)" if args[1] == "on" and not newcomer_notices.enabled(con) else ""))
        elif re.fullmatch(r"@[A-Za-z0-9_]+", args[1]):
            queued = newcomer_notices.preview(con, _user(con, args[1])["id"])
            print("queued 1 preview" if queued else "queued 0: no visible events in the next seven days")
        else:
            sys.exit("newcomer-notices: @username | on | off")
    elif cmd == "forum-answers" and args[1:] in (["on"], ["off"]):
        from .logic import fchannel_answers
        fchannel_answers.set_enabled(con, args[1] == "on")
        print(args[1])
    elif cmd == "recap" and args[1:] in (["on"], ["staff"], ["off"]):
        from .logic import recap
        with db.tx(con):
            if args[1] == "off":
                con.execute("DELETE FROM meta WHERE key = ?", (recap.SWITCH,))
            else:
                con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (recap.SWITCH, args[1]))
        print(args[1])
    elif cmd == "forum-notices" and args[1:] in (["on"], ["off"], ["stats"], ["dry"]):
        from .logic import fchannel_notices
        if args[1] in ("on", "off"):
            fchannel_notices.set_enabled(con, args[1] == "on")
        print(args[1] if args[1] in ("on", "off") else fchannel_notices.report(con) if args[1] == "stats" else fchannel_notices.dry(con))
    elif cmd == "join" and args[1:] in ([], ["a"], ["b"], ["off"], ["notice", "on"], ["notice", "off"], ["offer", "on"], ["offer", "off"]):
        from .logic import appchats
        if args[1:]:
            key, value = ((appchats.NOTICE if args[1] == "notice" else appchats.OFFER), args[2]) if len(args) == 3 else (appchats.SWITCH, args[1])
            with db.tx(con):
                con.execute("DELETE FROM meta WHERE key = ?" if value == "off" else "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                            (key,) if value == "off" else (key, value))
        print(appchats.counts(con))
    elif cmd == "bday" and args[1:] in ([], ["on"], ["off"]):  # the birthday card (logic/bday.py)
        from .logic import bday
        if args[1:]:
            with db.tx(con):
                bday.switch(con, args[1] == "on")
        print("on" if bday.on(con) else "off", "| chats that greet:", con.execute("SELECT COUNT(*) FROM bday_chats WHERE on_at IS NOT NULL").fetchone()[0])
    elif cmd == "friend-write" and args[1:] in ([], ["on"], ["off"]):  # Write on a friend's profile (logic/friend_contact.py)
        from .logic import friend_contact
        if args[1:]:
            with db.tx(con):
                friend_contact.set_enabled(con, args[1] == "on")
        print("on" if friend_contact.enabled(con) else "off")
    elif cmd == "friend-write" and len(args) == 3 and args[1] == "export" and args[2].isascii() and args[2].isdigit():
        from .logic import friend_contact
        uid = int(args[2])
        if not 0 < uid <= 2**53 - 1 or not one(con, "SELECT 1 FROM users WHERE id = ?", uid):
            sys.exit("friend-write export: no such user id")
        print(json.dumps(friend_contact.export_account(con, uid), ensure_ascii=False))  # works while the switch is off
    elif cmd == "forum" and args[1:] in (["clubs", "on"], ["clubs", "off"]):  # posts signed as a club: off by default
        from .logic import fchannel_club
        fchannel_club.set_enabled(con, args[2] == "on")
        print(f"clubs: {args[2]}")
    elif cmd == "forum" and (len(args) == 1 or len(args) == 3 and args[2] in ("on", "off")):
        from .logic import fchannel
        if len(args) == 3:
            if args[1] not in fchannel.SWITCHES:
                sys.exit(usage)
            fchannel.switch(con, args[1], args[2] == "on")
        for name in fchannel.SWITCHES:
            print(f"{name}: {'on' if fchannel.on(con, name) else 'off'}")
    elif cmd == "forum-streak" and args[1:] in (["flame"], ["medal"], ["off"]):
        from .logic import fchannel_streak
        fchannel_streak.switch(con, None if args[1] == "off" else args[1])
        print(args[1])
    elif cmd == "question" and (args[1:] in (["list"], ["on"], ["off"]) or args[1:2] == ["add"] and len(args) >= 3 or args[1:2] == ["drop"] and len(args) == 3 and args[2].isdigit()):
        from .logic import fchannel
        if args[1] == "add":
            try:
                print(f"question {fchannel.question_add(con, args[2], args[3:])}: waiting")
            except ApiError as e:
                sys.exit(f"question: {e.message or e.code} (2-6 different options, no links, a question up to 300 characters)")
        elif args[1] == "drop":
            print("dropped" if fchannel.question_drop(con, int(args[2])) else sys.exit(f"question {args[2]}: not waiting"))
        elif args[1] == "list":
            print("on" if one(con, "SELECT 1 FROM meta WHERE key = ? AND value = 'on'", fchannel.QUESTION) else "off")
            for q in fchannel.question_list(con):
                state = "waits" if q["why"] == "queue" else f"{time.strftime('%Y-%m-%d %H:%M', time.gmtime((q['posted_at'] or q['created_at']) + TZ))} {q['status']}, {q['votes']} votes, {q['comments']} comments"
                print(f"{q['id']}  {state}  {q['body']}  [{' | '.join(json.loads(q['options']))}]")
        else:
            fchannel.question_switch(con, args[1] == "on")
            print(args[1])
    elif cmd == "reveal" and len(args) == 4 and args[1].isdigit() and args[2] == "--reason":
        from .logic import fchannel
        reason = args[3].strip() or sys.exit("--reason: why, in words")
        owner = one(con, "SELECT id FROM users WHERE is_founder = 1 AND role = 'admin' AND banned_at IS NULL AND tg_id > 0") \
            or sys.exit("no owner (an active founder admin)")
        p = fchannel.reveal(con, owner[0], int(args[1]), reason) or sys.exit(f"post {args[1]}: no anonymous post (gone, signed, or its author deleted the account)")
        print(f"post {args[1]}: {p['tg_first_name']} {p['tg_last_name'] or ''}  @{p['tg_username'] or '-'}")
    else:
        sys.exit(usage)
