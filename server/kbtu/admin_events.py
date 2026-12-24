"""Admin event publishing, scheduling and store demo tickets."""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

from . import admin_common as cli, config, db, push
from .admin_common import CLI_ID, EVENT_STDIN, print
from .logic import ApiError, Viewer, log_action, notify, now, one, rows
from .logic.core import TZ


def _event_picture(body: dict, field: str, root: Path) -> dict | None:
    import base64
    from . import media
    raw = body.pop(field, None)
    if raw is None:
        return None
    try:
        data = base64.b64decode(raw, validate=True)
        if not data or len(data) > media.MAX_BYTES:
            raise ValueError
        return media.save(data, root)
    except (TypeError, ValueError):
        sys.exit(f"{field}: not a base64 picture")


def _staged_event(con, cfg: config.Config, v: Viewer, org_id: int, body: dict, src: dict, field: str, then=None, edit: int | None = None, **kw) -> int:
    """A club's event made (or, `edit`, that event changed) by the server, its picture (base64 in src[field]) staged beside
    the public media directory: `then(eid)` runs in the same transaction, and only a kept event moves its picture into the public one."""
    from tempfile import TemporaryDirectory
    from .logic import add_photo, staff_create_event, update_event
    photos = Path(cfg.db_path).resolve().parent / "media"
    with TemporaryDirectory(dir=photos.parent) as staged:
        saved = _event_picture(src, field, Path(staged))
        with db.tx(con):
            if saved:
                body["coverId"] = add_photo(con, v, saved)["id"]
            eid = update_event(con, v, edit, body)["id"] if edit else staff_create_event(con, v, org_id, body, "server", **kw)["id"]
            if then:
                then(eid)
            if saved:
                src_, dst = Path(staged) / saved["path"], photos / saved["path"]
                dst.parent.mkdir(parents=True, exist_ok=True)
                for variant in src_.parent.glob(f"{src_.name}.*"):
                    variant.replace(dst.parent / variant.name)
    return eid


def _event_new(con, cfg: config.Config, org_ref: str, gz: bytes | None = None) -> None:
    from .logic import publish_event
    boss = one(con, "SELECT id FROM users WHERE is_founder = 1")
    if not boss:
        sys.exit("needs the creator (`founder`)")
    org = one(con, "SELECT id FROM orgs WHERE slug = ? AND status = 'active'", org_ref)
    if not org and re.fullmatch(r"[0-9]{1,19}", org_ref) and int(org_ref) < 2**63:
        org = one(con, "SELECT id FROM orgs WHERE id = ? AND status = 'active'", int(org_ref))
    if not org:
        sys.exit("no active organization (see `orgs`)")
    raw = cli._event_input(gz)
    if raw.get("guest_list") is not True or raw.get("age_check") is not True:
        sys.exit("guest_list and age_check must be true")
    fields = ("title", "description", "place")
    if any(not isinstance(raw.get(k), str) for k in fields):
        sys.exit("title, description and place must be strings")
    body = {k: raw[k] for k in fields}
    body.update(startsAt=cli._event_time(raw.get("starts_at"), "starts_at"), emoji="sparkles_3d", color="#3B6BFF", seats=None)  # a guest list: no cap
    if raw.get("ends_at") is not None:
        body["endsAt"] = cli._event_time(raw["ends_at"], "ends_at")
    v = Viewer(boss[0], "admin", True, staff_org=org[0])

    def publish(eid: int) -> None:
        publish_event(con, v, eid, announce=False)
        log_action(con, v.id, "staff_event", f"event:{eid}", json.dumps({"do": "publish", "via": "server"}))
    try:
        eid = _staged_event(con, cfg, v, org[0], body, raw, "poster_b64", publish, guest_list=True)
    except ApiError as exc:
        sys.exit(f"refused: {exc.code} {exc.message or ''}".rstrip())
    print(f"published {eid}")
    print(f"https://t.me/{cfg.bot_username}?startapp=ev_{eid}")


def _event_new_quiet(con, cfg: config.Config, slug: str, raw: bytes) -> None:
    """`event new`: event create's draft, by the editor's own rules, then published in the same transaction with no
    word to anyone (silent_publish: no follower message, no channel post); a refused one leaves nothing behind."""
    import base64
    from .logic import publish_event
    boss = one(con, "SELECT id FROM users WHERE is_founder = 1") or sys.exit("needs the creator (`founder`)")
    org = one(con, "SELECT id FROM orgs WHERE slug = ? AND status = 'active'", slug) or sys.exit(f"no active club {slug!r} (see `orgs`)")
    body = cli._event_input(raw)
    status = body.pop("status", "published")
    if status not in ("draft", "published"):
        sys.exit("status: draft or published")
    for k in ("startsAt", "endsAt"):
        if isinstance(body.get(k), str):
            body[k] = cli._event_time(body[k], k)
    if (cover := body.pop("coverPath", None)) is not None:
        try:
            body["cover"] = base64.b64encode(Path(cover).read_bytes()).decode()
        except (OSError, TypeError):
            sys.exit("coverPath: no such file")
    body = {"emoji": "sparkles_3d", "color": "#3B6BFF", "seats": None} | body
    v = Viewer(boss[0], "admin", True, staff_org=org[0])

    def publish(eid: int) -> None:
        publish_event(con, v, eid, announce=False)
        log_action(con, v.id, "staff_event", f"event:{eid}", json.dumps({"do": "publish", "via": "server"}))
    try:
        eid = _staged_event(con, cfg, v, org[0], body, body, "cover", publish if status == "published" else None)
    except ApiError as exc:  # the code alone: its message may be a field's name, never the event's words
        sys.exit(f"refused: {exc.code} {exc.message or ''}".rstrip())
    print(f"{status} {eid}")
    print(f"https://t.me/{cfg.bot_username}?startapp=ev_{eid}")


# the fields the editor's save always rewrites (evfields.clean_event): an edit starts from the event's own
EDIT_BASE = {"title": "title", "description": "description", "startsAt": "starts_at", "endsAt": "ends_at", "place": "place",
             "placeUrl": "place_url", "emoji": "emoji", "color": "color", "seats": "seats", "regUntil": "reg_until",
             "meetingTag": "meeting_tag", "volunteers": "volunteers", "visibility": "visibility", "leadersFrom": "leaders_from"}
EDIT_FLAGS = {"lateSignup": "late_signup", "firstYear": "first_year", "needsPhone": "needs_phone", "meeting": "meeting",
              "forBoard": "for_board", "volunteersSenior": "volunteers_senior"}


def _event_edit(con, cfg: config.Config, ref: str, raw: bytes) -> None:
    """`event edit`: the given fields of a draft or a published event changed by the editor's own rules (update_event),
    as the creator from Admin (a President's rights there: the price too); the rest kept. In the audit log by field name."""
    import base64
    e = one(con, "SELECT * FROM events WHERE id = ?", int(ref)) if CLI_ID.fullmatch(ref) else None
    boss = one(con, "SELECT id FROM users WHERE is_founder = 1") or sys.exit("needs the creator (`founder`)")
    if not e:
        sys.exit("no such event")
    given = cli._event_input(raw)
    for k in ("startsAt", "endsAt", "regUntil"):
        if isinstance(given.get(k), str):
            given[k] = cli._event_time(given[k], k)
    if (cover := given.pop("coverPath", None)) is not None:
        try:
            given["cover"] = base64.b64encode(Path(cover).read_bytes()).decode()
        except (OSError, TypeError):
            sys.exit("coverPath: no such file")
    body = {k: e[c] for k, c in EDIT_BASE.items()} | {k: bool(e[c]) for k, c in EDIT_FLAGS.items()} | given
    v = Viewer(boss[0], "admin", True, staff_org=e["org_id"], lent_full=True)

    def log(eid: int) -> None:
        log_action(con, v.id, "staff_event", f"event:{eid}", json.dumps({"do": "edit", "via": "server", "fields": sorted(given)}))
    try:
        eid = _staged_event(con, cfg, v, e["org_id"], body, body, "cover", log, edit=e["id"])
    except ApiError as exc:  # the code alone: its message may be a field's name, never the event's words
        sys.exit(f"refused: {exc.code} {exc.message or ''}".rstrip())
    print(f"edited {eid}")


def _almaty_time(value: str) -> int:
    import calendar
    from datetime import datetime
    try:
        return calendar.timegm(datetime.strptime(value, "%Y-%m-%d %H:%M").timetuple()) - TZ
    except ValueError:
        sys.exit("date must be YYYY-MM-DD HH:MM (Almaty)")


def _demo_seed(con, eids: list[int]) -> None:
    """The stores' reviewers see the app with something in it (android/README.md): the demo account gets a ticket with
    its QR to each event given (a coming, published, free one the owner's own club runs; its door list shows the made-up
    name). Only into a free seat, never one a student is waiting for; no bot message: nobody real is told.
    `play-demo unseed` takes them all back."""
    from .logic import seats, taken, web_auth
    t = now()
    with db.tx(con):
        uid = web_auth.demo_user(con, t)
        for eid in eids:
            e = one(con, "SELECT starts_at, status, price, hidden_at, seats FROM events WHERE id = ?", eid)
            if not e or e["status"] != "published" or e["hidden_at"] or e["starts_at"] <= t or e["price"]:
                sys.exit(f"event {eid}: not a coming, published, free event (nothing seeded)")
            if e["seats"] is not None and taken(con, eid) >= e["seats"] and not one(
                    con, "SELECT 1 FROM registrations WHERE event_id = ? AND user_id = ? AND status = 'going'", eid, uid):
                sys.exit(f"event {eid}: full, the seat is a student's (nothing seeded)")
            con.execute("""INSERT INTO registrations (event_id, user_id, status, ticket_code, created_at, updated_at)
                VALUES (?, ?, 'going', ?, ?, ?) ON CONFLICT (event_id, user_id) DO UPDATE SET status = 'going', cancel_reason = NULL""",
                        (eid, uid, seats._ticket_code(con, eid), t, t))
        log_action(con, None, "demo_seed", "demo", json.dumps({"events": eids}))
    print(len(eids), "demo tickets")


def run(con, cfg: config.Config, args: list[str], gz: bytes | None, usage: str | None) -> None:
    cmd = args[0]
    if cmd == "event-new" and len(args) == 2:
        _event_new(con, cfg, args[1], gz)
    elif cmd == "event" and args[1:2] in (["new"], ["edit"]) and (len(args) == 3 and gz is not None or len(args) == 5 and args[3] == "--json"):
        try:
            raw = gz if gz is not None else getattr(sys.stdin, "buffer", sys.stdin).read(EVENT_STDIN + 1) if args[4] == "-" else Path(args[4]).read_bytes()
        except OSError:
            sys.exit(f"{args[4]}: can't read it")
        change = _event_new_quiet if args[1] == "new" else _event_edit
        change(con, cfg, args[2], raw)
    elif cmd == "event" and len(args) == 3 and args[1] == "list":
        org = one(con, "SELECT id FROM orgs WHERE slug = ?", args[2]) or sys.exit(f"no club {args[2]!r} (see `orgs`)")
        for e in rows(con, "SELECT id, status, starts_at, title FROM events WHERE org_id = ? ORDER BY starts_at DESC", org[0]):
            print(e["id"], e["status"], time.strftime("%Y-%m-%d %H:%M", time.gmtime(e["starts_at"] + TZ)), e["title"], sep="\t")
    elif cmd == "event" and len(args) == 3 and args[1] in ("create", "publish"):
        from .logic import publish_event
        boss = one(con, "SELECT id FROM users WHERE is_founder = 1")
        if not boss:
            sys.exit("needs the creator (`founder`)")
        try:
            if args[1] == "publish":
                e = one(con, "SELECT org_id FROM events WHERE id = ?", int(args[2])) if CLI_ID.fullmatch(args[2]) else None
                if not e:
                    sys.exit("no such event")
                with db.tx(con):
                    publish_event(con, Viewer(boss[0], "admin", True, staff_org=e["org_id"]), int(args[2]))
                    log_action(con, boss[0], "staff_event", f"event:{int(args[2])}", json.dumps({"do": "publish", "via": "server"}))
                print(f"published {int(args[2])}")
                return
            org = one(con, "SELECT id FROM orgs WHERE slug = ? AND status = 'active'", args[2])
            if not org:
                sys.exit(f"no active club {args[2]!r} (see `orgs`)")
            body = cli._event_input(gz)  # a refused event keeps no cover row or public file
            print(f"draft {_staged_event(con, cfg, Viewer(boss[0], 'admin', True, staff_org=org[0]), org[0], body, body, 'cover')}")
        except ApiError as exc:  # the code alone: its message may be a field's name, never the event's words
            sys.exit(f"refused: {exc.code} {exc.message or ''}".rstrip())
    elif cmd == "groups-draw" and len(args) == 4 and all(re.fullmatch(r"[0-9]{1,4}", a) for a in args[1:]):
        from .logic import tournament
        boss, e = one(con, "SELECT id FROM users WHERE is_founder = 1"), one(con, "SELECT org_id FROM events WHERE id = ?", int(args[1]))
        if not boss or not e:
            sys.exit("needs the creator (`founder`) and an existing event")
        try:
            got = tournament.groups_draw(con, Viewer(boss[0], "admin", True, staff_org=e[0]), int(args[1]), {"size": int(args[2]), "advance": int(args[3])})
        except ApiError as exc:
            sys.exit(f"refused: {exc.code}")
        print("groups", " ".join(f"{g['name']}:{len(g['standings'])}" for g in got["groups"]))
    elif cmd == "reg-until" and len(args) == 3 and CLI_ID.fullmatch(args[1]):
        at = cli._event_time(args[2], "time")
        with db.tx(con):
            if not con.execute("UPDATE events SET reg_until = ?, late_signup = 0 WHERE id = ? AND starts_at > ?", (at, int(args[1]), at)).rowcount:
                sys.exit("no such event, or it starts before that time")
        print("sign-up closes", args[2])
    elif cmd == "event-link" and len(args) == 3 and CLI_ID.fullmatch(args[1]) and re.fullmatch(r"https://\S{1,300}", args[2]):
        with db.tx(con):  # the "register elsewhere" button's link (an organizer's ask), in the audit log
            if not con.execute("UPDATE events SET external_url = ? WHERE id = ?", (args[2], int(args[1]))).rowcount:
                sys.exit("no such event")
            log_action(con, None, "event_link", f"event:{args[1]}", json.dumps({"url": args[2]}))
        print("link", args[2])
    elif cmd == "play-demo" and args[1:] in ([], ["revoke"]):
        from .logic import web_auth
        if not args[1:] and not cfg.play_demo:
            sys.exit("PLAY_DEMO is off: set it to 32+ random characters (python -c 'import secrets;print(secrets.token_urlsafe(32))')")
        with db.tx(con):
            if args[1:]:
                web_auth.revoke_demo(con)  # never refused: an odd demo row is when it's needed most
            else:
                web_auth.demo_user(con, now())
        print("demo sessions signed out" if args[1:] else f"https://{cfg.domain}/play-demo?k={cfg.play_demo}")
    elif cmd == "play-demo" and args[1:2] == ["seed"] and len(args) >= 3 and all(re.fullmatch(r"[0-9]{1,9}", a) for a in args[2:]):
        _demo_seed(con, [int(a) for a in args[2:]])
    elif cmd == "play-demo" and args[1:] == ["unseed"]:
        from .logic import promote, web_auth
        with db.tx(con):
            demo = "SELECT id FROM users WHERE tg_id = ?"
            coming = rows(con, f"""SELECT DISTINCT e.* FROM registrations r JOIN events e ON e.id = r.event_id
                WHERE r.user_id IN ({demo}) AND e.starts_at > ?""", web_auth.DEMO_TG_ID, now())
            n = con.execute(f"DELETE FROM registrations WHERE user_id IN ({demo})", (web_auth.DEMO_TG_ID,)).rowcount
            for e in coming:  # the seat it held goes to whoever waits (as a deleted account's, account.delete_me)
                if e["status"] == "published" and not e["hidden_at"]:
                    promote(con, e)
            log_action(con, None, "demo_unseed", "demo", json.dumps({"tickets": n}))
        print(n, "demo tickets removed")
    elif cmd == "round-nudge" and len(args) in (2, 3) and args[1].isdigit() and args[2:] in ([], ["--dry"]):
        from . import casting
        n = casting.nudge_now(con, int(args[1]), dry=bool(args[2:]))
        print(f"{'would send now' if args[2:] else 'sending now'} {n}")
    elif cmd == "meeting" and len(args) == 7 and args[1] == "new" and CLI_ID.fullmatch(args[4]):
        from .logic import create_event, publish_event
        at = _almaty_time(args[3])
        try:
            with db.tx(con):
                boss = one(con, "SELECT id FROM users WHERE is_founder = 1")
                org = one(con, "SELECT id FROM orgs WHERE slug = 'dmp'")
                if not boss or not org:
                    sys.exit("needs the creator and the dmp office")
                v = Viewer(boss[0], "admin", True, staff_org=org[0])
                e = create_event(con, v, org[0], {"title": args[2], "startsAt": at, "endsAt": at + int(args[4]) * 60, "place": args[5],
                                                  "description": args[6], "emoji": "megaphone_3d", "color": "#2F5BEA", "visibility": "leaders", "leadersFrom": "head", "seats": None}, capped=False)
                publish_event(con, v, e["id"])
        except ApiError as exc:
            sys.exit(f"refused: {exc.code} {exc.message or ''}".rstrip())
        print(f"published event {e['id']}")
    elif cmd == "meeting" and len(args) in (3, 4) and args[1] == "call" and args[2].isdigit() and args[3:] in ([], ["--test"], ["--send"]):
        from .logic.organizing import _invited_leaders
        e = one(con, """SELECT e.* FROM events e JOIN orgs o ON o.id = e.org_id AND o.slug = 'dmp'
            WHERE e.id = ? AND e.status = 'published' AND e.visibility = 'leaders' AND e.starts_at > ?""", int(args[2]), now())
        if not e:
            sys.exit("no upcoming DMP leaders meeting with that id")
        if args[3:] == ["--test"]:
            with db.tx(con):
                for (uid,) in rows(con, "SELECT id FROM users WHERE is_founder = 1"):
                    notify(con, uid, "meet_call", f"mc:{e['id']}:test{int(time.time())}")
            print("queued to the creator")
        else:
            ref = f"mc:{e['id']}"
            told = {r[0] for r in rows(con, "SELECT user_id FROM bot_outbox WHERE kind = 'meet_call' AND ref = ?", ref)}
            to = [r[0] for r in _invited_leaders(con, e) if r[0] not in told]
            if args[3:]:
                with db.tx(con):
                    for uid in to:
                        notify(con, uid, "meet_call", ref, after=max(now(), e["starts_at"] - 3600))
            print(f"club boards invited, not told yet: {len(to)}" + (" (queued for an hour before)" if args[3:] else " (dry run)"))
    elif cmd == "casting" and len(args) == 4 and args[1] == "from-event" and CLI_ID.fullmatch(args[2]):
        # Reuse the casting post text, cover and place for its event without sending a follower notification.
        from .logic.newsfeed import _casting_input
        until = _almaty_time(args[3])
        try:
            with db.tx(con):
                e = one(con, "SELECT * FROM events WHERE id = ?", int(args[2]))
                if not e or not e["place"]:
                    sys.exit("no such event, or it has no place")
                boss = one(con, "SELECT user_id FROM org_members WHERE org_id = ? AND role = 'president'", e["org_id"]) or one(con, "SELECT id FROM users WHERE is_founder = 1")
                if not boss:
                    sys.exit("needs the club's president or the creator")
                t = now()
                start, end, place = _casting_input({"from": t, "to": until, "place": e["place"]})
                if one(con, "SELECT 1 FROM posts WHERE org_id = ? AND hidden_at IS NULL AND casting_cancelled_at IS NULL AND casting_to > ?", e["org_id"], t):
                    sys.exit("this club already has a casting on")
                pid = con.execute("""INSERT INTO posts (org_id, author_id, audience, title, body, photo_file_id, created_at, casting_from, casting_to, casting_place)
                    VALUES (?, ?, 'public', ?, ?, ?, ?, ?, ?, ?)""", (e["org_id"], boss[0], e["title"], e["description"][:2000], e["cover_file_id"], t, start, end, place)).lastrowid
        except ApiError as exc:
            sys.exit(f"refused: {exc.code} {exc.message or ''}".rstrip())
        print(f"casting post {pid}")
    elif cmd == "photo-call" and len(args) in (2, 3) and CLI_ID.fullmatch(args[1]) and args[2:] in ([], ["--send"]):
        e = one(con, "SELECT id, title FROM events WHERE id = ? AND status = 'published'", int(args[1]))
        if not e:
            sys.exit("no published event with that id")
        to = [r[0] for r in rows(con, f"""SELECT r.user_id FROM registrations r JOIN users u ON u.id = r.user_id WHERE r.event_id = ?
            AND r.checked_in_at IS NOT NULL AND {push.reach(now())} AND u.banned_at IS NULL AND u.tg_id > 0
            AND NOT EXISTS (SELECT 1 FROM bot_outbox b WHERE b.user_id = u.id AND b.kind = 'photo_call' AND b.ref = ?)""", e["id"], f"ph2:{e['id']}")]
        if args[2:]:
            with db.tx(con):
                for uid in to:
                    notify(con, uid, "photo_call", f"ph2:{e['id']}")
        print(f"{e['title']!r}: came and not called yet {len(to)}" + (" (queued)" if args[2:] else " (dry run; --send queues)"))
    else:
        sys.exit(usage)
