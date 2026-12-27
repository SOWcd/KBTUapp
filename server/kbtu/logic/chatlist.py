"""Telegram chats: KBTU's directory and an org's own chats."""
from __future__ import annotations

import json
import re
import sqlite3

from ..db import tx

from .core import (ApiError, Viewer, _org, _qs, log_action, need_student, one, org_ref, rows)


# ---------------------------------------------------------------- the chats directory

def _line(x: object, n: int = 80) -> str:
    """Telegram's title or about as one line, cut to n."""
    return " ".join(str(x or "").split())[:n]


def _chat(c: sqlite3.Row, opened: set[int], orgs: dict | None = None) -> dict:
    """orgs: org id -> its ref, for the catalog's chip of whose chat it is."""
    return {"id": c["id"], "title": c["title"], "kind": "forum" if c["forum"] else c["kind"], "url": c["url"], "members": c["members"],
            "photo": f"media/{c['photo']}.t.webp" if c["photo"] else None, "school": c["school"], "course": c["course"], "opened": c["id"] in opened,
            "org": (orgs or {}).get(c["org_id"]), "section": c["section"], "sectionAi": bool(c["section_ai"])}


def chats(con, v: Viewer) -> dict:
    """Curated Telegram chats, the biggest first (A8); "for you" are the ones aimed at my school and
    course plus those for everyone (my school and course first, by size within); a club's or school's chat says whose
    (no tick on the ones I opened: it isn't clear what one means)."""
    st = one(con, "SELECT school, course FROM students WHERE user_id = ?", v.id) if v.student else None
    opened = {r[0] for r in rows(con, "SELECT chat_id FROM chat_opens WHERE user_id = ?", v.id)} if v.student else set()
    # a closed chat's invite link (t.me/+…) only to signed-in students: it lets anyone in (any chat)
    live = rows(con, "SELECT * FROM chats WHERE status = 'live' ORDER BY COALESCE(members, -1) DESC, title")
    orgs = _org_refs(con, {c["org_id"] for c in live if c["org_id"]})
    everything = [_chat(c, opened, orgs) for c in live if v.student or not _closed(c)]
    fits = lambda c: (c["school"] in (None, st["school"])) and (c["course"] in (None, st["course"]))  # noqa: E731
    mine = sorted((c for c in everything if st and fits(c)), key=lambda c: (c["school"] is None, c["course"] is None))  # mine first
    out = {"forYou": mine if st else [c for c in everything if c["school"] is None and c["course"] is None], "all": everything,
           "student": dict(st) if st else None}  # match an early launch reply against the verified profile
    if v.role in ("admin", "moderator"):
        out["pending"] = pending_chats(con)
    return out


def pending_chats(con) -> list[dict]:
    """The suggestions waiting for a look, newest first, with whose each is (for the moderator)."""
    waiting = rows(con, "SELECT * FROM chats WHERE status = 'pending' ORDER BY id DESC")
    whose = _org_refs(con, {c["org_id"] for c in waiting if c["org_id"]})
    return [{**_chat(c, set(), whose), "at": c["created_at"]} for c in waiting]


def _org_refs(con, ids: set[int]) -> dict[int, dict]:
    """The chats' clubs as org_ref shows them, their logos in one read (one per club would run on every app start)."""
    found = rows(con, f"SELECT * FROM orgs WHERE id IN ({_qs(ids)})", *ids) if ids else []
    logos = core._by_id(con, "files", (o["logo_file_id"] for o in found))
    return {o["id"]: org_ref(con, o, logos) for o in found}


def chat_opened(con, v: Viewer, cid: int) -> None:
    with tx(con):
        need_student(v)
        if not one(con, "SELECT 1 FROM chats WHERE id = ? AND status = 'live'", cid):
            raise ApiError("not_found")
        con.execute("INSERT OR IGNORE INTO chat_opens (user_id, chat_id, opened_at) VALUES (?, ?, ?)", (v.id, cid, core.now()))


def chat_input(v: Viewer, body: dict) -> str:
    """Checks a new chat before the app looks it up on t.me; returns its link."""
    _mod(v)
    title, url, kind = str(body.get("title") or "").strip(), str(body.get("url") or "").strip(), body.get("kind")
    school = str(body.get("school") or "").strip() or None
    course = body.get("course")
    url = chat_link(url)
    if not len(title) <= 80 or not url or kind not in ("channel", "group", "forum") or (school and len(school) > 40) \
            or not (course is None or (isinstance(course, int) and not isinstance(course, bool) and 1 <= course <= 6)):
        raise ApiError("bad_input")
    return url


def add_chat(con, v: Viewer, body: dict, peek: dict) -> dict:
    """A chat for the directory (moderators and the admin): a t.me link, a channel, a group or a topics group, for
    everyone or a school and/or a course. The title may be left empty: then the chat's own; peek (its t.me page) brings
    the avatar (a saved photo's path) and the members."""
    url = chat_input(v, body)
    title = str(body.get("title") or "").strip() or _line(peek.get("title"))
    if len(title) < 2:
        raise ApiError("bad_input")
    kind, forum = "channel" if body["kind"] == "channel" else "group", int(body["kind"] == "forum")
    school, course = str(body.get("school") or "").strip() or None, body.get("course")
    with tx(con):  # the catalog's new row and its audit line, as one
        if c := one(con, f"SELECT id, url FROM chats WHERE status = 'org' AND ({SAME_CHAT})", url, url, None):
            if _closed(c):
                raise ApiError("conflict", "org")  # a club's closed chat stays off the catalog
            # a club's own channel joins the catalog as that row: still the club's
            con.execute("UPDATE chats SET title = ?, kind = ?, forum = ?, school = ?, course = ?, status = 'live' WHERE id = ?",
                        (title, kind, forum, school, course, c["id"]))
            cid = c["id"]
        else:
            cid = con.execute("""INSERT INTO chats (title, kind, forum, url, photo, members, school, course, added_by, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", (title, kind, forum, url, peek.get("photo"), peek.get("members"), school,
                                                          course, v.id, core.now())).lastrowid
        log_action(con, v.id, "chat_add", f"chat:{cid}", json.dumps({"title": title}, ensure_ascii=False))
    return _owned(con, cid)


def _owned(con, cid: int) -> dict:
    """A catalog chat with the chip of whose it is."""
    c = one(con, "SELECT * FROM chats WHERE id = ?", cid)
    return _chat(c, set(), {c["org_id"]: org_ref(con, _org(con, c["org_id"]))} if c["org_id"] else {})


def chat_refreshed(con, cid: int, peek: dict) -> str | None:
    """The daily look at a chat's t.me page: a new avatar and members count; returns the old photo's path to remove."""
    c = one(con, "SELECT photo FROM chats WHERE id = ?", cid)
    if not c:
        return None
    photo = peek.get("photo") or c["photo"]
    con.execute("UPDATE chats SET photo = ?, members = COALESCE(?, members), about = COALESCE(?, about) WHERE id = ?", (photo, peek.get("members"), peek.get("about"), cid))
    return c["photo"] if c["photo"] and c["photo"] != photo else None


# A chat any student suggests is picked in the bot's own
# chat picker, sent to it, or typed in the app's sheet; any chat: a closed
# one by its invite link, which only signed-in students then see (chats()) and the admin sees marked before approving.
HANDLE = re.compile(r"(?:@|(?:https?://)?(?:t|telegram)\.me/(?:s/)?)([A-Za-z][A-Za-z0-9_]{3,31})/?", re.I)
INVITE = re.compile(r"(?:https?://)?(?:t|telegram)\.me/(?:\+|joinchat/)([A-Za-z0-9_-]{8,64})/?", re.I)


# one chat, whatever the link's case (a public name; an invite hash is case-sensitive) or its Telegram id: url, url, tg_chat_id
SAME_CHAT = """(rtrim(lower(url), '/') = lower(?) AND url NOT LIKE '%/+%' AND url NOT LIKE '%/joinchat/%')
    OR rtrim(CASE WHEN url LIKE 'https://t.me/joinchat/%' THEN 'https://t.me/+' || substr(url, 23) ELSE url END, '/') = ?
    OR (tg_chat_id IS NOT NULL AND tg_chat_id = ?)"""


def chat_handle(text: str) -> str | None:
    """A public chat's @name from "@name" or a t.me link, lowercased; None for anything else (an invite link too)."""
    m = HANDLE.fullmatch(text.strip())
    return m.group(1).lower() if m else None


def chat_link(text: str) -> str | None:
    """Any chat a student can name: a public one by @name or its t.me link,
    a closed one by its invite link (t.me/+…, t.me/joinchat/…); its t.me address, or None."""
    if name := chat_handle(text):
        return f"https://t.me/{name}"
    m = INVITE.fullmatch(text.strip())
    return f"https://t.me/+{m.group(1)}" if m else None


# t.me paths that are Telegram's own pages, never a chat
TG_PAGES = {"addstickers", "addemoji", "addlist", "addtheme", "bg", "boost", "confirmphone", "contact", "iv", "joinchat",
            "login", "proxy", "setlanguage", "share", "socks", "invoice", "giftcode", "c", "s"}
ANY_LINK = re.compile(r"(?<![\w.-])(?:https?://)?(?:www\.)?(?:t|telegram)\.me/([^\s?#<>\"'«»()]+)", re.I)


def chat_links(msg: dict) -> list[str]:
    """The chats a message (typed or forwarded) links to, in order, each once, ten at most: their t.me addresses (chat_link). From
    its text or caption and their hidden links (text_link); a whole message "@name" too. Not a post (t.me/name/123,
    t.me/c/...), Telegram's own pages, or a bot (its name ends in "bot")."""
    text = str(msg.get("text") or msg.get("caption") or "")
    if (whole := chat_link(text)) and not whole.lower().endswith("bot"):
        return [whole]
    found = [text] + [str(e.get("url") or "") for e in (msg.get("entities") or msg.get("caption_entities") or []) if e.get("type") == "text_link"]
    out: list[str] = []
    for m in (m for x in found for m in ANY_LINK.finditer(x)):
        parts = m.group(1).rstrip("/.,;:!").split("/")
        if len(parts) == 2 and parts[0].lower() in ("s", "joinchat"):  # a channel's web view; an old invite link
            parts = [parts[1] if parts[0].lower() == "s" else f"+{parts[1]}"]
        if len(parts) != 1 or parts[0].lower() in TG_PAGES or parts[0].lower().endswith("bot"):
            continue  # a post, a topic, Telegram's own page, a bot
        if (url := chat_link(f"t.me/{parts[0]}")) and url not in out:
            out.append(url)
    return out[:10]


def known_chat(con, url: str, tg_chat: int | None = None) -> sqlite3.Row | None:
    """The directory's row for this chat, if it has one (live, waiting, or a club's own)."""
    return one(con, f"SELECT * FROM chats WHERE {SAME_CHAT}", url, url, tg_chat)


def suggest_check(con, uid: int, url: str, tg_chat: int | None) -> None:
    """Before the server looks the chat up on t.me: 10 suggestions a day (a club head with several chats
    mustn't hit it), nothing twice: "already in the catalog" or "already waiting"."""
    # a public name in any case; an invite hash is case-sensitive
    if c := one(con, f"SELECT status, url FROM chats WHERE {SAME_CHAT}", url, url, tg_chat):
        if c["status"] != "org":
            raise ApiError("conflict", c["status"])  # live | pending
        if _closed(c):
            raise ApiError("conflict", "org")  # a club's closed chat: on its page already, never in the catalog (its invite link)
    if one(con, "SELECT COUNT(*) FROM chats WHERE added_by = ? AND created_at > ? AND status != 'org'", uid, core.now() - 86400)[0] >= 10:
        raise ApiError("rate_limited")


def suggest_chat(con, uid: int, url: str, kind: str, tg_chat: int | None, peek: dict, *, tg_id: int | None = None) -> str:
    """The suggestion, waiting (kind: channel, group or forum); the admins and moderators hear of it once a day at most.
    The AI sorts it into a section soon after (sort_next). Its title."""
    title = _line(peek.get("title")) or url.replace("https://t.me/", "@")
    with tx(con):
        if tg_id is not None and not one(con, "SELECT 1 FROM users WHERE id = ? AND tg_id = ?", uid, tg_id):
            raise ApiError("forbidden")  # the bot's lookup overlapped an account recovery
        suggest_check(con, uid, url, tg_chat)  # again inside the write: two taps at once
        if c := one(con, f"SELECT id FROM chats WHERE status = 'org' AND ({SAME_CHAT})", url, url, tg_chat):  # a club's own: it stays theirs
            con.execute("UPDATE chats SET status = 'pending', added_by = ?, created_at = ? WHERE id = ?", (uid, core.now(), c["id"]))
            cid = c["id"]
        else:
            cid = con.execute("""INSERT INTO chats (title, kind, forum, url, tg_chat_id, photo, members, about, added_by, created_at, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')""", (title, "channel" if kind == "channel" else "group", int(kind == "forum"),
                url, tg_chat, peek.get("photo"), peek.get("members"), _line(peek.get("about"), 300) or None, uid, core.now())).lastrowid
        con.execute("INSERT OR IGNORE INTO chat_asks (chat_id, user_id) VALUES (?, ?)", (cid, uid))
        notify_staff(con, [r[0] for r in rows(con, "SELECT id FROM users WHERE role IN ('admin', 'moderator')")], "chat_suggested",
                     f"cs:{core.day_of(core.now())}")
    return title


def chat_asked_too(con, uid: int, url: str, tg_chat: int | None, *, tg_id: int | None = None) -> None:
    """Another student suggested a chat already waiting: they hear too when it's approved (chat_asks)."""
    with tx(con):
        if tg_id is not None and not one(con, "SELECT 1 FROM users WHERE id = ? AND tg_id = ?", uid, tg_id):
            return
        if c := one(con, f"SELECT id FROM chats WHERE status = 'pending' AND ({SAME_CHAT})", url, url, tg_chat):
            con.execute("INSERT OR IGNORE INTO chat_asks (chat_id, user_id) VALUES (?, ?)", (c["id"], uid))


def approve_chat(con, v: Viewer, cid: int) -> dict:
    """A suggested chat goes into the catalog; each who suggested it hears so once (if they let the bot write)."""
    _mod(v)
    with tx(con):
        c = one(con, "SELECT * FROM chats WHERE id = ? AND status = 'pending'", cid)
        if not c:
            raise core.decided(con, f"chat:{cid}")
        con.execute("UPDATE chats SET status = 'live' WHERE id = ?", (cid,))
        log_action(con, v.id, "chat_approve", f"chat:{cid}", json.dumps({"title": c["title"]}))
        asked = {r[0] for r in rows(con, "SELECT user_id FROM chat_asks WHERE chat_id = ?", cid)} | ({c["added_by"]} if c["added_by"] else set())
        for uid in asked:
            notify(con, uid, "chat_approved", f"ca:{cid}")
        con.execute("DELETE FROM chat_asks WHERE chat_id = ?", (cid,))
    return _owned(con, cid)


# ---------------------------------------------------------------- sections: what a chat is for
SECTIONS = ("study", "reviews", "admission", "schools", "clubs", "fun")
SORT_AGAIN = 3600  # an AI that didn't answer is asked about the chat again an hour later
CHAT_UNDO = 7 * 86400  # a removed chat or a declined suggestion can be taken back this long (delete_chat)


def sort_next(con) -> sqlite3.Row | None:
    """The next directory chat (live or waiting) with no section the AI wasn't asked about within the hour, the newest
    suggestion first; marked as asked now (a failed ask waits, the next chat goes)."""
    with tx(con):
        c = one(con, """SELECT id, title, about FROM chats WHERE section IS NULL AND status IN ('live', 'pending')
            AND COALESCE(section_try, 0) < ? ORDER BY status = 'pending' DESC, id DESC LIMIT 1""", core.now() - SORT_AGAIN)
        if c:
            con.execute("UPDATE chats SET section_try = ? WHERE id = ?", (core.now(), c["id"]))
    return c


def sort_save(con, cid: int, section: str) -> None:
    """The AI's section, applied at once and marked unchecked; never over one staff chose meanwhile."""
    if section in SECTIONS:
        con.execute("UPDATE chats SET section = ?, section_ai = 1 WHERE id = ? AND section IS NULL", (section, cid))


def set_chat_section(con, v: Viewer, cid: int, section: object) -> dict:
    """Admin: a chat's section by staff, checked from now on (the AI's mark goes)."""
    _mod(v)
    if section not in SECTIONS:
        raise ApiError("bad_input")
    with tx(con):
        if not one(con, "SELECT 1 FROM chats WHERE id = ?", cid):
            raise ApiError("not_found")
        con.execute("UPDATE chats SET section = ?, section_ai = 0 WHERE id = ?", (section, cid))
        log_action(con, v.id, "chat_section", f"chat:{cid}", str(section))
    return _owned(con, cid)


def delete_chat(con, v: Viewer, cid: int) -> None:
    """A chat out of the catalog, or a suggestion declined, with an Undo for CHAT_UNDO (Admin → Done): the row is kept
    in meta (`chatdel:<id>`), its avatar stays on disk till then (chats_gone). Who suggested or asked for it isn't kept: declined,
    nobody is told (quietly). A second decline of the same suggestion is a conflict."""
    _mod(v)
    with tx(con):
        c = one(con, "SELECT * FROM chats WHERE id = ? AND status IN ('live', 'pending')", cid)
        if not c:
            raise core.decided(con, f"chat:{cid}") if one(con, "SELECT 1 FROM chats WHERE id = ?", cid) or one(con, "SELECT 1 FROM meta WHERE key = ?", f"chatdel:{cid}") else ApiError("not_found")
        con.execute("DELETE FROM chat_asks WHERE chat_id = ?", (cid,))
        con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (f"chatdel:{cid}", json.dumps({"at": core.now(), "row": {**dict(c), "added_by": None}})))
        if c["org_id"]:  # a club's chat leaves the catalog, not the club's page
            con.execute("UPDATE chats SET status = 'org' WHERE id = ?", (cid,))
        else:
            con.execute("DELETE FROM chats WHERE id = ?", (cid,))
        log_action(con, v.id, "chat_decline" if c["status"] == "pending" else "chat_remove", f"chat:{cid}", json.dumps({"title": c["title"]}))


def undo_chat(con, v: Viewer, cid: int) -> None:
    """A declined suggestion back in the waiting list, a removed chat back in the catalog, as they were (the opens and
    the askers aside). Not when the same chat came back meanwhile."""
    _mod(v)
    with tx(con):
        by = one(con, "SELECT actor_id FROM audit_log WHERE target = ? AND action IN ('chat_decline', 'chat_remove') ORDER BY id DESC LIMIT 1", f"chat:{cid}")
        if by and by[0] != v.id and v.role != "admin":  # a moderator takes back his own; the admin anyone's
            raise ApiError("forbidden")
        k = one(con, "DELETE FROM meta WHERE key = ? RETURNING value", f"chatdel:{cid}")
        if not k:
            raise ApiError("not_found")
        row = json.loads(k[0])["row"]
        now = one(con, "SELECT * FROM chats WHERE id = ?", cid)
        if now and now["status"] == "org":  # a club's: only its catalog status comes back
            con.execute("UPDATE chats SET status = ? WHERE id = ?", (row["status"], cid))
        elif now or one(con, f"SELECT 1 FROM chats WHERE {SAME_CHAT}", row["url"], row["url"], row["tg_chat_id"]):
            raise ApiError("conflict", "again")
        else:
            if row["org_id"] and not one(con, "SELECT 1 FROM orgs WHERE id = ?", row["org_id"]):
                row["org_id"] = None
            con.execute(f"INSERT INTO chats ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))
        log_action(con, v.id, "chat_undo", f"chat:{cid}")


def chats_gone(con) -> list[str]:
    """The bot's round: removed chats past their Undo; their avatars when nothing else shows them (to delete)."""
    out = []
    with tx(con):
        for k, val in rows(con, "SELECT key, value FROM meta WHERE key LIKE 'chatdel:%'"):
            d = json.loads(val)
            if d["at"] + CHAT_UNDO <= core.now():
                con.execute("DELETE FROM meta WHERE key = ?", (k,))
                if d["row"]["photo"]:
                    out.append(d["row"]["photo"])
    return [p for p in out if photo_free(con, p)]


def _closed(c: sqlite3.Row) -> bool:
    return "/+" in c["url"] or "/joinchat/" in c["url"].lower()


def chat_card(con, cid: int, card: dict) -> str | None:
    """The bot's look at a chat it sits in: title, about, members, avatar (a saved photo's path); the old avatar to remove."""
    c = one(con, "SELECT title, about, photo FROM chats WHERE id = ?", cid)
    if not c:
        return None
    title = _line(card.get("title")) or c["title"]
    about = _line(card["about"], 300) if card.get("about") is not None else c["about"]
    photo = card.get("photo") or c["photo"]
    con.execute("UPDATE chats SET title = ?, about = ?, photo = ?, members = COALESCE(?, members) WHERE id = ?", (title, about or None, photo, card.get("members"), cid))
    return c["photo"] if c["photo"] and c["photo"] != photo else None


def photo_free(con, path: str) -> bool:
    """No chat, file record, video or Telegram photo copy shows this picture any more (pictures are named by their content: shared)."""
    return not con.execute("""SELECT 1 FROM chats WHERE photo = :p UNION ALL SELECT 1 FROM files WHERE path = :p
        UNION ALL SELECT 1 FROM users WHERE tg_photo_path = :p UNION ALL SELECT 1 FROM videos WHERE path = :p""", {"p": path}).fetchone()


# the other domains', imported last: they import this one too, and each needs the other's names only
# when a function runs
from . import chatmod, core  # noqa: E402
# the parts beside this module, re-exported: callers keep using chatlist.<name>
from .chatorgs import (ORG_CHATS, MIRROR_VOUCHED, PICK_TTL, WAITS, org_chats, may_chats, _org_chat, add_org_chat,  # noqa: E402,F401
    main_org_chat, mirrored, mirror_org_chat, news_org_chat, drop_org_chat, set_chat_org, _unlink, _main_if_first, chat_pick,
    pick_claim, _bind, bot_admin, bot_unwait, my_waits, wait_target, claim_wait, bot_added)
from .chatseen import (banned, student, may_call, tag_all, _holder, HELD_TTL, SEEN_EVERY, SEEN_KEEP, TG_SERVICE,  # noqa: E402,F401
    seen, unseen, members, listed, seen_moved, bot_left, _unheld)
from . import clubs, teams  # noqa: E402,F401  (unused here: loaded at this point, the package's import cycle needs them)
from .oversight import _mod  # noqa: E402
from .seats import notify, notify_staff  # noqa: E402
