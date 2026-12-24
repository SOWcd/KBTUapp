"""Admin clubs and offices, their channels, team lists and admissions setup."""
from __future__ import annotations

import json
import re
import sqlite3
import sys
import time
from pathlib import Path

from . import config, db
from .admin_common import _user, print
from .logic import RANK, ApiError, Viewer, _slug_free, create_org, log_action, notify, now, one, rows, set_role
from .logic import autoev
from .logic.core import TZ


def _office(con, slug: str, short: str, emoji: str, ru: str, kk: str, en: str, channel: str) -> None:
    """A KBTU service (admin office): kind office, official, named as typed in each language (no "KBTU" cut: it is
    KBTU's own), guests private; its public channel looked up on t.me and linked as the main chat, mirror on."""
    import asyncio
    import httpx
    from . import media, mirror
    from .logic import add_org_chat, chat_link
    from .logic.chatlist import MIRROR_VOUCHED
    names = [" ".join(x.split()) for x in (ru, kk, en)]
    if not re.fullmatch(r"[a-z0-9]{2,24}", slug) or not 1 <= len(short) <= 2 or not re.fullmatch(r"[a-z0-9_]{1,40}", emoji) \
            or not all(2 <= len(x) <= 80 for x in names):
        sys.exit("slug: [a-z0-9]{2,24}; short: 1-2 letters; emoji: a key of the 3D set; names: 2-80 characters each")
    url = chat_link(channel)
    if not url or not mirror.username(url):
        sys.exit("the channel: a public one, @name or https://t.me/name")
    if not _slug_free(con, slug, None):
        sys.exit(f"{slug}: taken")
    boss = one(con, "SELECT id FROM users WHERE is_founder = 1 AND role = 'admin'") or sys.exit("no owner (the founder admin) yet")

    async def peek() -> dict:
        async with httpx.AsyncClient(timeout=10) as http:
            return await media.chat_peek(http, url)
    p = asyncio.run(peek())
    if not p["ok"] or not p.get("channel"):
        sys.exit(f"{url}: Telegram shows no public channel there (try again later if t.me is down)")
    p.pop("image", None)  # its avatar comes with the chats' daily look
    with db.tx(con):
        oid = create_org(con, None, names[0], short, emoji, True, slug, "office")
        con.execute("UPDATE orgs SET name = ?, i18n = ?, lang = 'ru' WHERE id = ?",
                    (names[0], json.dumps({"kk": {"name": names[1]}, "en": {"name": names[2]}}, ensure_ascii=False), oid))
        con.execute("INSERT INTO org_flags (org_id, guests_private) VALUES (?, 1)", (oid,))
        try:
            add_org_chat(con, Viewer(boss["id"], "admin", True), oid, url, p)
        except ApiError as exc:
            sys.exit(f"{url}: {exc}")  # another org's already: the transaction rolls back, nothing is made
        c = one(con, "SELECT main, mirror FROM chats WHERE org_id = ? AND url = ?", oid, url)
        if not c or not c["main"]:
            sys.exit(f"{url}: not linked as the main channel")
        # on the admin's word (MIRROR_VOUCHED): an office runs its channel, but our bot isn't an admin there
        con.execute("UPDATE chats SET mirror = ? WHERE org_id = ? AND url = ?", (MIRROR_VOUCHED, oid, url))
    print(f"created office {slug} (id {oid}): {url} mirrored; auto-publish off (admin auto-publish {slug} on)")


def _org_logo(con, slug: str, channel: str, root: Path) -> None:
    """A public chat's avatar (its t.me page) as the org's logo, stored as an uploaded one is (dark frame cut off)."""
    import asyncio
    import httpx
    from . import media
    from .logic import chat_link
    o = one(con, "SELECT id FROM orgs WHERE slug = ?", slug) or sys.exit(f"{slug}: no such org")
    url = chat_link(channel) or sys.exit("the channel: @name or https://t.me/name")

    async def peek() -> dict:
        async with httpx.AsyncClient(timeout=10) as http:
            return await media.chat_peek(http, url)
    image = asyncio.run(peek())["image"] or sys.exit(f"{url}: no avatar there (try again later if t.me is down)")
    try:
        saved = media.save(image, root, logo=True)
    except media.BadImage:
        sys.exit(f"{url}: the avatar is not a readable picture")
    with db.tx(con):
        fid = con.execute("""INSERT INTO files (sha256, kind, mime, bytes, width, height, path, created_at, color)
            VALUES (?, 'org_logo', 'image/webp', ?, ?, ?, ?, ?, ?)""", (saved["sha256"], saved["bytes"], saved["width"],
                          saved["height"], saved["path"], now(), saved["color"])).lastrowid
        con.execute("UPDATE orgs SET logo_file_id = ? WHERE id = ?", (fid, o["id"]))
        log_action(con, None, "org_logo", f"org:{o['id']}", url)
    print(f"{slug}: logo set from {url} ({saved['width']}x{saved['height']})")


def _logos_trim(con, root: Path, apply: bool) -> None:
    """Every club's logo through media.trim_frame, as an upload now goes: one with a dark frame gets new files (named by
    content, cached forever) on the same files row, so everything pointing at the logo shows it; the old files leave the
    disk once nothing else shows them. Without apply: which ones would change, nothing written."""
    from . import media
    from .logic.chatlist import photo_free
    changed = 0
    for o in rows(con, "SELECT o.slug, f.id, f.path FROM orgs o JOIN files f ON f.id = o.logo_file_id ORDER BY o.id"):
        src = root / f"{o['path']}.webp"
        if not src.exists():
            continue
        im = media.decode(src.read_bytes())
        out = media.trim_frame(im)
        if out is im:
            continue
        changed += 1
        print(f"{o['slug']}: {im.width}x{im.height} -> {out.width}x{out.height}")
        if not apply:
            continue
        saved = media.store(out, out.tobytes(), root)
        with db.tx(con):
            con.execute("UPDATE files SET sha256 = ?, path = ?, width = ?, height = ?, bytes = ?, color = ? WHERE id = ?",
                        (saved["sha256"], saved["path"], saved["width"], saved["height"], saved["bytes"], saved["color"], o["id"]))
            if photo_free(con, o["path"]):
                media.drop(root, [o["path"]])
    print(f"{'trimmed' if apply else 'would trim'} {changed}")



def _vol_import(con, rest: list[str], usage: str | None) -> None:
    from . import xlsx
    from .logic import vol
    path, opts = rest[0], rest[1:]
    apply, vals = False, {}
    while opts:
        o = opts.pop(0)
        if o == "--apply":
            apply = True
        elif o in ("--balance", "--source") and opts:
            vals[o] = opts.pop(0)
        else:
            sys.exit(usage)
    org = vol.org_id(con) or sys.exit("VOLUNTEERS is off or names no club")
    try:
        p = vol.plan(Path(path).read_bytes(), vals.get("--balance"))
    except (OSError, xlsx.Bad) as exc:
        sys.exit(f"can't read it: {exc}")
    for name, info in p["sheets"].items():
        print(f"sheet {name!r}: {info['rows']} rows, {info['new']} new people, {info['matched']} matched to the first sheet")
        for head, role in info["headers"]:
            print(f"   {head!r} -> {role or 'kept raw'}")
    c = vol.counts(p)
    print(f"people {c['people']}, with a starting balance {c['withBalance']}, formula cells (their saved value taken) {c['formulas']}")
    for x in p["problems"]:
        print("problem:", x)
    if not apply:
        print("dry run: nothing written (--apply --source \"...\" to import)")
        return
    if not vals.get("--source", "").strip():
        sys.exit('--apply needs --source "<who gave the list, when>"')
    got = vol.apply(con, org, p, vals["--source"].strip())
    print(f"batch {got['batch']}: " + ("this file was imported already, nothing added" if got["again"] else f"{got['added']} added, {got['there']} already there"))


def _chatsync(con, cfg, rest: list[str], usage: str | None) -> None:
    from .logic import account, chatsync
    if not cfg.chat_sync:
        sys.exit("CHAT_SYNC is off")
    chatsync.POLICY = account.CONSENT
    sub, ids = rest[:1], [int(x) for x in rest[1:3] if re.fullmatch(r"-?\d+", x)]
    try:
        if sub == ["list"] and len(rest) == 1:
            for c in chatsync.links(con):
                print(c["chat_id"], c["slug"], c["kind"], c["tag"] or "", f"paused ({c['paused']})" if c["paused"] else "live",
                      f"sweep {c['sweep']} at {c['sweep_pos']}" if c["sweep"] else "", c["result"] or "")
        elif sub == ["link"] and len(rest) in (4, 5) and re.fullmatch(r"-?\d+", rest[2]) and (rest[3:] == ["main"] or rest[3] == "dept" and rest[4:]):
            chatsync.link(con, rest[1], int(rest[2]), rest[3], rest[4] if rest[4:] else None)
            print("linked: chatsync run", rest[2], "for a dry run")
        elif sub == ["auto"] and len(rest) == 1:
            from .logic import chatauto
            got = chatauto.state(con)
            print("linked by themselves:", len(got["linked"]), *got["linked"])
            for g in got["ask"]:
                print("in doubt:", one(con, "SELECT slug FROM orgs WHERE id = ?", g["org"])[0], g["chat"], g["title"], g["members"], g["why"])
        elif sub == ["unlink"] and len(rest) == 2 and ids:
            print("unlinked" if chatsync.unlink(con, ids[0]) else "no such link")
        elif sub == ["run"] and ids and rest[2:] in ([], ["--apply"]):
            if not chatsync.start(con, ids[0], bool(rest[2:])):
                sys.exit("no such link")
            print("queued: the server's bot runs it (Ctrl-C stops waiting, not the sweep)")
            while (c := one(con, "SELECT sweep, result FROM chat_sync WHERE chat_id = ?", ids[0])) and c["sweep"]:
                time.sleep(5)
            print(c["result"] if c else "unlinked meanwhile")
        else:
            sys.exit(usage)
    except ApiError as e:
        sys.exit(f"{e.code} {e.message}".strip())



def run(con, cfg: config.Config, args: list[str], gz: bytes | None, usage: str | None) -> None:
    cmd = args[0]
    if cmd == "orgs":
        for o in rows(con, "SELECT * FROM orgs ORDER BY id"):
            team = rows(con, """SELECT m.role, u.tg_username, u.tg_first_name FROM org_members m JOIN users u ON u.id = m.user_id
                WHERE m.org_id = ?""", o["id"])
            team = sorted(team, key=lambda m: -RANK[m["role"]])
            print(f"{o['slug']:<12} {o['name']}{' ✓' if o['official'] else ''}: " +
                  (", ".join(f"{m['role']} @{m['tg_username'] or m['tg_first_name']}" for m in team) or "nobody yet"))
    elif cmd == "org" and len(args) >= 5:
        slug, name, short, emoji = args[1:5]
        if not re.fullmatch(r"[a-z0-9]{2,24}", slug) or not 1 <= len(short) <= 2 or not re.fullmatch(r"[a-z0-9_]{1,40}", emoji):
            sys.exit("slug: [a-z0-9]{2,24}; short: 1–2 letters; emoji: a key of the 3D set, e.g. laptop_3d")
        with db.tx(con):
            if not _slug_free(con, slug, None):  # nor a short link's, nor an old one's
                sys.exit(f"{slug}: taken")
            create_org(con, None, name, short, emoji, "--official" in args, slug, "school" if "--school" in args else "club")
        print(f"created {slug}")
    elif cmd == "office" and len(args) == 8:
        _office(con, *args[1:])
    elif cmd == "ako" and len(args) == 2:
        from .logic import ako
        o = one(con, "SELECT id FROM orgs WHERE slug = ?", args[1]) or sys.exit(f"{args[1]}: no such org")
        print(f"{args[1]}: {ako.seed(con, o['id'])} programs")
    elif cmd == "ako-review" and len(args) in (3, 4) and args[3:] in ([], ["off"]):
        o = one(con, "SELECT id FROM orgs WHERE slug = ?", args[1]) or sys.exit(f"{args[1]}: no such org")
        u = _user(con, args[2])
        with db.tx(con):
            if args[3:]:
                con.execute("DELETE FROM ako_reviewers WHERE org_id = ? AND user_id = ?", (o["id"], u["id"]))
            else:
                con.execute("INSERT OR IGNORE INTO ako_reviewers (org_id, user_id) VALUES (?, ?)", (o["id"], u["id"]))
            log_action(con, None, "ako_review", f"org:{o['id']}", json.dumps({"user": u["id"], "on": not args[3:]}))
        print(f"{args[1]}: {args[2]} {'no longer reviews' if args[3:] else 'reviews'} its packages")
    elif cmd == "ako-preview" and len(args) == 2:  # the applicants' reminders with sample data, before AKO_REMIND goes on
        uid, t = _user(con, args[1])["id"], now()
        with db.tx(con):
            for kind in ("ako_linked", "ako_d1", "ako_h1"):
                notify(con, uid, kind, f"p{t}")
        print("queued 3")
    elif cmd == "auto-publish" and len(args) == 3 and args[2] in ("on", "off"):
        with db.tx(con):
            o = one(con, "SELECT id FROM orgs WHERE slug = ?", args[1]) or sys.exit(f"{args[1]}: no such org")
            con.execute("""INSERT INTO org_flags (org_id, auto_publish) VALUES (?, ?)
                ON CONFLICT (org_id) DO UPDATE SET auto_publish = excluded.auto_publish""", (o["id"], int(args[2] == "on")))
            log_action(con, None, "org_auto_publish", f"org:{o['id']}", json.dumps({"on": args[2] == "on"}))
        print(f"{args[1]}: auto-publish {args[2]}" + ("" if autoev.SELF_PUBLISH or args[2] == "off" else " (kept, but nothing publishes itself now: autoev.SELF_PUBLISH is off, a person reviews every draft)"))
    elif cmd == "org-logo" and len(args) == 3:
        _org_logo(con, args[1], args[2], Path(cfg.db_path).resolve().parent / "media")
    elif cmd == "logos-trim" and args[1:] in ([], ["--apply"]):
        _logos_trim(con, Path(cfg.db_path).resolve().parent / "media", "--apply" in args)
    elif cmd == "rename" and len(args) == 3 and args[2].strip():  # e.g. "Moments" without its sparkles
        o = one(con, "SELECT id, name FROM orgs WHERE slug = ?", args[1]) or sys.exit(f"{args[1]}: no such club")
        con.execute("UPDATE orgs SET name = ? WHERE id = ?", (args[2].strip(), o["id"]))
        print(f"{args[1]}: {o['name']} -> {args[2].strip()}")
    elif cmd in ("org-award", "org-award-del") and len(args) == 4 and args[2].isdigit():
        from .logic.clubs import set_award
        key = args[1].strip()
        o = one(con, "SELECT id, name FROM orgs WHERE id = ?", int(key)) if key.isdigit() else \
            one(con, "SELECT id, name FROM orgs WHERE slug = ? OR name = ? ORDER BY slug = ? DESC LIMIT 1", key, key, key)
        if not o:
            sys.exit(f"{key}: no such organization (see `orgs`)")
        on = cmd == "org-award"
        try:
            done = set_award(con, None, o["id"], int(args[2]), args[3], on)
        except ApiError:
            sys.exit("year: 2000-2100; title: 1-80 characters, one line")
        print(f"{o['name']}: {'added' if on else 'removed'} {args[2]} {args[3].strip()!r}" if done else f"{o['name']}: {'already has' if on else 'has no'} {args[2]} {args[3].strip()!r}")
    elif cmd == "org-role" and len(args) in (3, 4) and args[1].isdigit():
        from .logic.teams import SLOT, _also, normalize_role, role_tr
        try:
            titles = {k: _also({k: x}, k) for k, x in zip(("ru", "kk"), args[2:])}
        except ApiError:
            sys.exit("a title is 24 characters at most")
        if not all(titles.values()):
            sys.exit("a title can't be empty")
        rid = int(args[1])
        with db.tx(con):
            r = one(con, "SELECT * FROM org_roles WHERE id = ?", rid) or sys.exit(f"{rid}: no such role")
            if r["fixed"]:
                sys.exit(f"{rid}: Vice and Head keep their names")
            if r["src"] is None:
                normalize_role(con, r)
                r = one(con, "SELECT * FROM org_roles WHERE id = ?", rid)
            src, hand = role_tr(r)  # the typed language is never the translator's already (queues.ai_save)
            try:
                con.execute(f"UPDATE org_roles SET {', '.join(SLOT[k] + ' = ?' for k in titles)}, hand = ? WHERE id = ?",
                            (*titles.values(), ",".join(sorted(hand | set(titles) - {src})), rid))
            except sqlite3.IntegrityError:
                sys.exit(f"{titles['ru']}: another role of this club has this title")
            log_action(con, None, "org_role_fix", f"org:{r['org_id']}", json.dumps({"role": rid, "old": {k: r[SLOT[k]] for k in titles}, "new": titles}, ensure_ascii=False))
        print(f"role {rid}: " + ", ".join(f"{k} {r[SLOT[k]]} -> {x}" for k, x in titles.items()))
    elif cmd == "role" and len(args) == 4:
        u, role = _user(con, args[1]), args[3]
        o = one(con, "SELECT * FROM orgs WHERE slug = ?", args[2]) or sys.exit(f"{args[2]}: no such club")
        if role not in (*RANK, "none"):
            sys.exit("role: member, head, vice, president or none")
        set_role(con, None, u["id"], o["id"], role, "cli")  # one president per club: the old one steps down to vice
        student = one(con, "SELECT 1 FROM students WHERE user_id = ?", u["id"])
        print(f"@{u['tg_username'] or u['tg_id']} → {role} in {o['slug']}" + ("" if student else " (counts after they sign in with KBTU)"))
    elif cmd == "links" and len(args) >= 2:
        links = args[2:]
        if len(links) > 6 or any(not re.fullmatch(r"https://[^\s]{4,300}", x) for x in links):
            sys.exit("links: up to 6, each https://…")
        if not con.execute("UPDATE orgs SET links = ? WHERE slug = ?", (json.dumps(links), args[1])).rowcount:
            sys.exit(f"{args[1]}: no such club")
        print(f"{args[1]}: {len(links)} link(s)")
    elif cmd == "feeds" and len(args) == 1:
        from . import instagram, mirror, tiktokfeed, youtube
        for name, f in (("youtube", youtube.feed), ("instagram", instagram.feed)):
            t = f.tally(con)
            state = "" if name == "youtube" else " (off: no Graph credentials or Instagram cookies)" if not instagram.enabled(cfg) \
                else " (paused)" if instagram.paused(con, now()) else ""
            print(f"{name}{state}: {t['links']} link(s), {t['read']} read, {t['found']} found, {t['posts']} post(s)")
        t = mirror.socials(con)
        print(f"telegram: {t['public']} public channel(s), {t['mirrored']} mirrored, {t['not_mirrored']} not mirrored"
              f"; {t['invites']} invite link(s)")
        t = tiktokfeed.feed.tally(con)
        print(f"tiktok{'' if cfg.tiktok else ' (off: TIKTOK unset)'}: {t['links']} link(s), {t['read']} read, {t['found']} found, {t['posts']} post(s)")
    elif cmd == "channel-ask" and args[1:] in ([], ["--send"]):  # run it only while meta userbot_ok is fresh
        from . import mirror
        clubs = [o for o in rows(con, """SELECT o.id, o.name, u.id AS uid, u.can_dm, u.banned_at FROM orgs o
                LEFT JOIN org_members m ON m.org_id = o.id AND m.role = 'president' LEFT JOIN users u ON u.id = m.user_id
                WHERE o.kind = 'club' AND o.status = 'active' AND o.can_broadcast = 0 ORDER BY o.name""") if not mirror.has_channel(con, o["id"])]
        nobody = [o["name"] for o in clubs if not o["uid"]]
        mute = [o["name"] for o in clubs if o["uid"] and (not o["can_dm"] or o["banned_at"])]
        asked = {o["id"] for o in clubs if o["uid"] and one(con, "SELECT 1 FROM bot_outbox WHERE user_id = ? AND kind = 'channel_ask' AND ref = ?",
                                                             o["uid"], f"ca:{o['id']}")}
        todo = [o for o in clubs if o["uid"] and o["can_dm"] and not o["banned_at"] and o["id"] not in asked]
        print(f"clubs without a public channel {len(clubs)}: to ask {len(todo)}, asked before {len(asked)}, "
              f"President can't get DMs {len(mute)}, no President {len(nobody)}")
        for title, names in (("to ask", [o["name"] for o in todo]), ("no DMs (Studio shows them the row)", mute), ("no President", nobody)):
            if names:
                print(f"{title}: " + ", ".join(names))
        if "--send" in args:
            for o in todo:
                notify(con, o["uid"], "channel_ask", f"ca:{o['id']}")
            print(f"queued {len(todo)}")
        else:
            print("nothing sent (add --send)")
    elif cmd == "roster" and args[1:2] == ["load"] and (len(args) == 4 or (len(args) == 2 and gz is not None)):
        from . import roster
        try:
            if gz is not None:  # the prod gate passes arguments only: {"rows": [...], "map": {...}} as `--gz`
                given = json.loads(gz)
                items, orgmap = given["rows"], given["map"]
            else:
                items, orgmap = json.loads(Path(args[2]).read_text(encoding="utf-8")), json.loads(Path(args[3]).read_text(encoding="utf-8"))
            got = roster.load(con, items, orgmap)
        except ValueError as exc:
            sys.exit(str(exc))
        print(f"rows {got['rows']}, new {got['added']}, clubs made {len(got['orgs_made'])}, joined now {got['joined']}, "
              f"a President on the sheet made Vice (the club has one in the app) {got['president_as_vice']}")  # counts only
    elif cmd == "vol" and args[1:2] == ["import"] and len(args) >= 3:
        _vol_import(con, args[2:], usage)
    elif cmd == "vol" and args[1:] == ["autolink"]:
        from .logic import vol
        org = vol.org_id(con) or sys.exit("VOLUNTEERS is off or names no club")
        print(f"linked {vol.autolink(con, org)}")
    elif cmd == "vol" and args[1:] == ["batches"]:
        for b in rows(con, "SELECT * FROM vol_batches ORDER BY id"):
            print(b["id"], time.strftime("%Y-%m-%d %H:%M", time.gmtime(b["created_at"] + TZ)), "undone" if b["undone_at"] else "", b["source"], b["counts"])
    elif cmd == "vol" and len(args) == 3 and args[1] == "undo" and args[2].isdigit():
        from .logic import vol
        org = vol.org_id(con) or sys.exit("VOLUNTEERS is off or names no club")
        try:
            print(vol.undo(con, org, int(args[2])))
        except ApiError:
            sys.exit(f"no batch {args[2]} to undo")
    elif cmd == "chatsync":
        _chatsync(con, cfg, args[1:], usage)
    else:
        sys.exit(usage)
