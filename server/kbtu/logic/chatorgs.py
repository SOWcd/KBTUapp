"""An org's own Telegram chats: Studio links them, the bot binds the ones it is an admin in (split from chatlist)."""
from __future__ import annotations

import json
import sqlite3

from ..db import tx

from .core import ApiError, Viewer, _admin, can, log_action, one, rows
from .chatlist import SAME_CHAT, _closed, _line, _owned, photo_free


# ---------------------------------------------------------------- an org's own chats
# A club's or school's Telegram chats on its page: channels, groups, topics groups, open and closed. chats.org_id says
# whose a chat is (a catalog row shows on the page too; one linked only from Studio waits as status 'org', out of the
# catalog); one public channel is the MAIN one, with the big Subscribe button (and later the userbot mirror's source).
# A closed chat shows with a lock, its title, photo and members, and no way in: its invite link never leaves Studio.
# The cards come from the chat's t.me page, and once its President adds our bot, from Telegram itself (chores.py
# refresh_chats: getChat, getChatMemberCount); the bot never reads or keeps a message.

ORG_CHATS = 12  # a club's chats on its page at most
MIRROR_VOUCHED = 2  # chats.mirror: on with no bot inside, on an admin's word (an office's channel: admin office)
PICK_TTL = 600  # "Link a group / channel": Telegram's own picker, then our bot added there, within ten minutes
WAITS = 5  # remembered chats a person (the oldest go)


def org_chats(con, oid: int, editor: bool = False) -> list[dict]:
    """The org's chats, the main channel first, then by size. editor (Studio): the invite links too and whether our bot
    keeps the card, and a news source group's topics (the userbot lists them: mirror.topics)."""
    out, tops = [], {}
    for r in rows(con, """SELECT t.chat_id, t.topic, t.title FROM chat_topics t JOIN chats c ON c.id = t.chat_id
            WHERE c.org_id = ? AND c.news_topic IS NOT NULL ORDER BY t.topic""", oid) if editor else []:
        tops.setdefault(r["chat_id"], []).append({"id": r["topic"], "title": r["title"]})
    for c in rows(con, "SELECT * FROM chats WHERE org_id = ? ORDER BY main DESC, COALESCE(members, -1) DESC, title", oid):
        x = {"id": c["id"], "title": c["title"], "kind": "forum" if c["forum"] else c["kind"], "members": c["members"], "about": c["about"],
             "photo": f"media/{c['photo']}.t.webp" if c["photo"] else None, "closed": _closed(c), "main": bool(c["main"]),
             "url": c["url"] if editor or not _closed(c) else None}
        out.append({**x, "bot": c["tg_chat_id"] is not None, "mirror": mirrored(c), "news": c["news_topic"], "topics": tops.get(c["id"], []),
                    "swear": bool(c["swear"]), "swearMiss": c["swear_miss"].split(",") if c["swear_miss"] else []} if editor else x)
    return out


def may_chats(con, v: Viewer, oid: int) -> sqlite3.Row:
    """Who links an org's chats: its Vice+ (the profile right: Studio's profile is Vice+
    too), and the admin (AdminChats links any chat; here: a school with no President yet). The org."""
    o = one(con, "SELECT * FROM orgs WHERE id = ? AND status != 'archived'", oid)
    if not o:
        raise ApiError("not_found")
    if not can(con, v, oid, "profile") and v.role != "admin":
        raise ApiError("forbidden")
    return o


def _org_chat(con, v: Viewer, oid: int, cid: int) -> sqlite3.Row:
    """One of this org's chats, for whoever links its chats (may_chats); else not found."""
    may_chats(con, v, oid)
    c = one(con, "SELECT * FROM chats WHERE id = ? AND org_id = ?", cid, oid)
    if not c:
        raise ApiError("not_found")
    return c


def add_org_chat(con, v: Viewer, oid: int, url: str, peek: dict) -> tuple[list[dict], list[str]]:
    """A chat for the org by its link (chat_link: @name, a t.me link or an invite link), looked up on its t.me page
    (peek). A chat in the catalog becomes the org's (another org's stays theirs); a new one waits out of the catalog.
    The first public channel is the main one. Studio's list, and the avatar to remove when the catalog's is kept."""
    if not peek.get("ok"):
        raise ApiError("unavailable", "telegram")
    if peek.get("members") is None:
        raise ApiError("bad_input", "notchat")  # a person, a bot, a dead link
    with tx(con):
        may_chats(con, v, oid)
        c = one(con, f"SELECT * FROM chats WHERE {SAME_CHAT}", url, url, None)
        if c and c["org_id"] not in (None, oid):
            raise ApiError("conflict", "taken")  # the app's team sorts it out (the admin edits both clubs' lists)
        if c and c["org_id"] is None and v.role != "admin":
            raise ApiError("conflict", "catalog")  # a catalog chat is the admin's to give to a club
        if (not c or c["org_id"] != oid) and one(con, "SELECT COUNT(*) FROM chats WHERE org_id = ?", oid)[0] >= ORG_CHATS:
            raise ApiError("conflict", "limit")
        if c:  # the catalog's row keeps its avatar (the daily look renews it)
            con.execute("UPDATE chats SET org_id = ? WHERE id = ?", (oid, c["id"]))
            cid, gone = c["id"], [peek.get("photo")]
        else:
            cid, gone = con.execute("""INSERT INTO chats (title, kind, forum, url, photo, members, about, added_by, created_at, status, org_id)
                VALUES (?, ?, 0, ?, ?, ?, ?, ?, ?, 'org', ?)""", (_line(peek.get("title")) or url.replace("https://t.me/", "@"),
                "channel" if peek.get("channel") else "group", url, peek.get("photo"), peek["members"],
                _line(peek.get("about"), 300) or None, v.id, core.now(), oid)).lastrowid, []
        _main_if_first(con, oid, cid)
        log_action(con, v.id, "org_chats", f"org:{oid}", f"add {url}")
    return org_chats(con, oid, True), [p for p in gone if p and photo_free(con, p)]


def main_org_chat(con, v: Viewer, oid: int, cid: int) -> list[dict]:
    """This public channel is the org's main one (the Subscribe button); the one before stays on the page."""
    with tx(con):
        c = _org_chat(con, v, oid, cid)
        if c["kind"] != "channel" or _closed(c):
            raise ApiError("bad_input", "notchannel")  # nobody can subscribe to a group or a closed channel from the page
        con.execute("UPDATE chats SET main = 0 WHERE org_id = ? AND main = 1", (oid,))
        con.execute("UPDATE chats SET main = 1 WHERE id = ?", (cid,))
        log_action(con, v.id, "org_chats", f"org:{oid}", f"main {c['url']}")
    return org_chats(con, oid, True)


def mirrored(c: sqlite3.Row) -> bool:
    """The switch on and the channel proven the org's own (mirror._MIRRORED, the same rule in SQL)."""
    return c["mirror"] == MIRROR_VOUCHED or bool(c["mirror"] and c["tg_chat_id"] is not None)


def mirror_org_chat(con, v: Viewer, oid: int, cid: int, on: object) -> list[dict]:
    """Studio's switch under the main channel: its posts in the club's news, or not. On needs our bot an admin in the
    channel (only its owners can add it), else any club could fill its news from a channel it doesn't run; the admin
    may vouch instead (MIRROR_VOUCHED). The posts already mirrored stay the club's news; off, the userbot leaves."""
    if not isinstance(on, bool):
        raise ApiError("bad_input")
    with tx(con):
        c = _org_chat(con, v, oid, cid)
        if on and c["tg_chat_id"] is None and v.role != "admin":
            raise ApiError("bad_input", "nobot")
        con.execute("UPDATE chats SET mirror = ? WHERE id = ?", (MIRROR_VOUCHED if on and c["tg_chat_id"] is None else int(on), cid))
        log_action(con, v.id, "org_chats", f"org:{oid}", f"mirror {'on' if on else 'off'} {c['url']}")
    return org_chats(con, oid, True)


def news_org_chat(con, v: Viewer, oid: int, cid: int, topic: object) -> list[dict]:
    """Studio: the org's news from this forum group's topic instead of its main channel (mirror.py). None: not any more;
    0: this group, its topic picked once the userbot has listed them; else a listed topic. One group at a time."""
    from .. import mirror  # it imports this package
    if topic is not None and (not isinstance(topic, int) or isinstance(topic, bool) or topic < 0):
        raise ApiError("bad_input")
    with tx(con):
        c = _org_chat(con, v, oid, cid)
        if topic is not None:
            if c["kind"] != "group" or mirror.tid(c["tg_chat_id"]) is None:
                raise ApiError("bad_input", "nobot")  # our bot inside says which group it is
            if topic and not one(con, "SELECT 1 FROM chat_topics WHERE chat_id = ? AND topic = ?", cid, topic):
                raise ApiError("bad_input", "topic")
            con.execute("UPDATE chats SET news_topic = NULL WHERE org_id = ? AND id != ?", (oid, cid))
        if c["news_topic"] != topic:
            con.execute("UPDATE chats SET news_topic = ? WHERE id = ?", (topic, cid))
            if t := mirror.tid(c["tg_chat_id"]):  # another topic: its last few posts are taken first (userbot.first)
                con.execute("UPDATE tg_channels SET last_msg = 0 WHERE id = ?", (t,))
            log_action(con, v.id, "org_chats", f"org:{oid}", f"news {'off' if topic is None else topic} {c['url']}")
    return org_chats(con, oid, True)


def drop_org_chat(con, v: Viewer, oid: int, cid: int) -> tuple[list[dict], list[str]]:
    """The chat off the org's page: one of its own goes, a catalog row stays in the catalog, nobody's. Studio's list and
    the avatar to remove."""
    with tx(con):
        c = _org_chat(con, v, oid, cid)
        gone = _unlink(con, c)
        log_action(con, v.id, "org_chats", f"org:{oid}", f"drop {c['url']}")
    return org_chats(con, oid, True), [gone] if gone and photo_free(con, gone) else []


def set_chat_org(con, v: Viewer, cid: int, oid: int | None) -> dict:
    """AdminChats: whose a catalog chat is (t.me/kbtusite is SITE's), or nobody's."""
    _admin(v)
    if oid is not None and (not isinstance(oid, int) or isinstance(oid, bool) or not one(con, "SELECT 1 FROM orgs WHERE id = ? AND status != 'archived'", oid)):
        raise ApiError("bad_input")
    with tx(con):
        c = one(con, "SELECT * FROM chats WHERE id = ?", cid)
        if not c:
            raise ApiError("not_found")
        if c["status"] == "org" and oid is None:
            raise ApiError("bad_input")  # out of the catalog and nobody's: removed from the club's list instead
        if c["org_id"] != oid:
            con.execute("UPDATE chats SET org_id = ?, main = 0, news_topic = NULL WHERE id = ?", (oid, cid))  # never the new club's source
            chatmod.forget(con, cid)  # the old club's switch and record don't pass to the new one
            if c["tg_chat_id"] and con.execute("DELETE FROM chat_sync WHERE chat_id = ? AND org_id = ?", (c["tg_chat_id"], c["org_id"])).rowcount:
                # nor its roster sync: joiners never land in the old club (as _unlink)
                log_action(con, v.id, "chat_sync_unlink", f"chat:{c['tg_chat_id']}", json.dumps({"org": c["org_id"], "kind": "move"}))
            if c["main"] and (nxt := one(con, """SELECT id FROM chats WHERE org_id = ? AND kind = 'channel' AND url NOT LIKE '%/+%'
                    ORDER BY COALESCE(members, -1) DESC LIMIT 1""", c["org_id"])):  # the old org's next public channel
                con.execute("UPDATE chats SET main = 1 WHERE id = ?", (nxt["id"],))
            if oid:
                _main_if_first(con, oid, cid)
            log_action(con, v.id, "chat_org", f"chat:{cid}", str(oid or ""))
    return _owned(con, cid)


def _unlink(con, c: sqlite3.Row) -> str | None:
    """A chat off its org: its own row goes, a catalog row stays in the catalog, nobody's. A closed one waiting for the
    catalog only through its club goes too: nobody's, its invite link must not end up there. Its avatar, to remove if free."""
    chatmod.forget(con, c["id"])
    if con.execute("DELETE FROM chat_sync WHERE chat_id = ? AND org_id = ? AND kind = 'main'", (c["tg_chat_id"], c["org_id"])).rowcount:
        # its members don't follow it any more (chatsync.py), and no other starts by itself (chatauto.py)
        log_action(con, None, "chat_sync_unlink", f"chat:{c['tg_chat_id']}", json.dumps({"org": c["org_id"], "kind": "main"}))
    if c["status"] == "org" or (c["status"] == "pending" and _closed(c)):
        con.execute("DELETE FROM chats WHERE id = ?", (c["id"],))
        return c["photo"]
    con.execute("UPDATE chats SET org_id = NULL, main = 0, news_topic = NULL WHERE id = ?", (c["id"],))
    return None


def _main_if_first(con, oid: int, cid: int) -> None:
    """A public channel becomes the org's main one when it has none yet."""
    c = one(con, "SELECT * FROM chats WHERE id = ?", cid)
    if c["kind"] == "channel" and not _closed(c) and not one(con, "SELECT 1 FROM chats WHERE org_id = ? AND main = 1", oid):
        con.execute("UPDATE chats SET main = 1 WHERE id = ?", (cid,))


def chat_pick(con, v: Viewer, oid: int) -> None:
    """Studio's "Link a group / channel" (no typing @names): Telegram's add-the-bot picker opens next; the
    chat our bot lands in from me in the next ten minutes becomes this org's (pick_claim). One pending pick a person."""
    may_chats(con, v, oid)
    tg = one(con, "SELECT tg_id FROM users WHERE id = ?", v.id)["tg_id"]
    con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (f"chpick:{tg}", f"{oid}:{core.now() + PICK_TTL}"))


def pick_claim(con, tg_from: int, chat: dict, invite: str | None) -> int | None:
    """Our bot just made admin in a chat by someone with a fresh chat_pick: the chat is that org's now (bind's rules).
    The pick is read and spent in the same transaction (two updates can't both use it). Its id."""
    key = f"chpick:{tg_from}"
    with tx(con):
        m = one(con, "SELECT value FROM meta WHERE key = ?", key)
        if not m:
            return None
        oid, until = map(int, m["value"].split(":"))
        u = one(con, "SELECT id, role FROM users WHERE tg_id = ? AND banned_at IS NULL", tg_from)
        if until < core.now() or not u:
            con.execute("DELETE FROM meta WHERE key = ?", (key,))
            return None
        if not (chat.get("username") or invite):  # a basic group before Telegram upgrades it: the pick waits
            return None
        if cid := _bind(con, u, oid, chat, invite):
            con.execute("DELETE FROM meta WHERE key = ?", (key,))  # spent only once it worked
    return cid


def _bind(con, u: sqlite3.Row, oid: int, chat: dict, invite: str | None) -> int | None:
    """Inside a transaction: a chat our bot is an admin in becomes this org's card, claimed by `u` (users' id, role):
    the same rules as add_org_chat (u may edit the org's chats; a chat any other club holds, by a card, an event or a
    sync link, stays theirs; a catalog chat is the admin's to give; the page's limit). The card's id."""
    url = f"https://t.me/{chat['username']}" if chat.get("username") else invite
    if not url:
        return None
    v = Viewer(u["id"], u["role"], bool(one(con, "SELECT 1 FROM students WHERE user_id = ? AND manual = 0", u["id"])))  # as app._viewer_user
    try:
        may_chats(con, v, oid)
    except ApiError:
        return None
    if core.chat_owners(con, chat["id"]) - {oid}:
        return None
    c = one(con, f"SELECT * FROM chats WHERE {SAME_CHAT}", url, url, chat["id"])
    held = one(con, "SELECT * FROM chats WHERE tg_chat_id = ?", chat["id"])  # the bot's chat id is the proof (a closed chat's links differ)
    if held and (not c or held["id"] != c["id"]):
        c = held
    if c and (c["org_id"] not in (None, oid) or c["org_id"] is None and v.role != "admin"):
        return None
    if (not c or c["org_id"] != oid) and one(con, "SELECT COUNT(*) FROM chats WHERE org_id = ?", oid)[0] >= ORG_CHATS:
        return None
    if c:
        con.execute("UPDATE chats SET org_id = ?, tg_chat_id = ? WHERE id = ?", (oid, chat["id"], c["id"]))
        cid = c["id"]
    else:
        cid = con.execute("""INSERT INTO chats (title, kind, forum, url, tg_chat_id, added_by, created_at, status, org_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'org', ?)""", (_line(chat.get("title")) or "Telegram", "channel" if chat.get("type") == "channel" else "group",
                                                        int(bool(chat.get("is_forum"))), url, chat["id"], v.id, core.now(), oid)).lastrowid
    _main_if_first(con, oid, cid)
    con.execute("DELETE FROM chat_waits WHERE chat_id = ?", (chat["id"],))  # held now: nobody's to pick any more
    log_action(con, v.id, "org_chats", f"org:{oid}", f"pick {url}")
    return cid


def bot_admin(con, tg_from: int, chat: dict, invite: str | None) -> None:
    """Our bot made admin in a chat no club holds, and no pick or card claimed it (any order works):
    remembered for the one who did it (Telegram's `from`, the action's performer) for PICK_TTL; Studio → Chats then
    lists it to him alone, and he links it to a club he may edit (claim_wait). Nothing is linked by itself."""
    u = one(con, "SELECT id FROM users WHERE tg_id = ? AND banned_at IS NULL", tg_from)
    if not u or core.chat_owners(con, chat["id"]):
        return
    con.execute("""INSERT INTO chat_waits (user_id, chat_id, chat, invite, until) VALUES (?, ?, ?, ?, ?)
        ON CONFLICT (user_id, chat_id) DO UPDATE SET chat = excluded.chat, invite = excluded.invite, until = excluded.until""",
                (u["id"], chat["id"], json.dumps({k: chat.get(k) for k in ("id", "type", "title", "username", "is_forum")}), invite, core.now() + PICK_TTL))
    con.execute("""DELETE FROM chat_waits WHERE user_id = ? AND id NOT IN
        (SELECT id FROM chat_waits WHERE user_id = ? ORDER BY until DESC, id DESC LIMIT ?)""", (u["id"], u["id"], WAITS))


def bot_unwait(con, tg_chat: int) -> None:
    """Our bot no longer an admin there (demoted, removed): no proof left, the remembered chat goes."""
    con.execute("DELETE FROM chat_waits WHERE chat_id = ?", (tg_chat,))


def my_waits(con, v: Viewer, oid: int) -> list[dict]:
    """Studio → Chats: the chats I made our bot an admin in, still free, to link to this org (only mine, only here)."""
    may_chats(con, v, oid)
    return [{"id": r["id"], "title": _line((c := json.loads(r["chat"])).get("title")) or "Telegram",
             "kind": "channel" if c.get("type") == "channel" else "group"}
            for r in rows(con, "SELECT id, chat_id, chat FROM chat_waits WHERE user_id = ? AND until >= ? ORDER BY until DESC", v.id, core.now())
            if not core.chat_owners(con, r["chat_id"])]


def wait_target(con, v: Viewer, oid: int, wid: int) -> tuple[int, int]:
    """The Telegram chat behind one of my remembered chats (to ask Telegram, before claim_wait), and my Telegram id."""
    may_chats(con, v, oid)
    r = one(con, "SELECT w.chat_id, u.tg_id FROM chat_waits w JOIN users u ON u.id = w.user_id WHERE w.id = ? AND w.user_id = ? AND w.until >= ?",
            wid, v.id, core.now())
    if not r:
        raise ApiError("not_found")
    return r["chat_id"], r["tg_id"]


def claim_wait(con, v: Viewer, oid: int, wid: int) -> list[dict]:
    """«Link» on a remembered chat (Telegram just said our bot and I are its admins): consumed at once, whatever comes
    of it, then bound under my rights by bind's rules. The org's chats; conflict when it can't be linked."""
    with tx(con):
        r = one(con, "DELETE FROM chat_waits WHERE id = ? AND user_id = ? AND until >= ? RETURNING chat, invite", wid, v.id, core.now())
        if not r:
            raise ApiError("not_found")
        u = one(con, "SELECT id, role FROM users WHERE id = ? AND banned_at IS NULL", v.id)
        if not u or not _bind(con, u, oid, json.loads(r["chat"]), r["invite"]):
            raise ApiError("conflict", "taken")
    return org_chats(con, oid, True)


def bot_added(con, tg_from: int, chat: dict, invite: str | None = None, cid: int | None = None) -> int | None:
    """Our bot is in a chat now, made admin there (or a group's own admin said /start oc_<id>): which org chat it is,
    among those of the orgs the one who added it may edit (the admin: any) and not yet kept by the bot. A group by
    Studio's link says (its /start oc_<id>); a channel can't carry one, so by its @name or its invite link (getChat
    gives one to an admin bot); never by a title (a title proves nothing). The chat's id."""
    u = one(con, "SELECT id, role FROM users WHERE tg_id = ? AND banned_at IS NULL", tg_from)
    if not u:
        return None
    v = Viewer(u["id"], u["role"], bool(one(con, "SELECT 1 FROM students WHERE user_id = ? AND manual = 0", u["id"])))  # as app._viewer_user
    name = str(chat.get("username") or "").lower()
    owners = core.chat_owners(con, chat["id"])
    if one(con, "SELECT 1 FROM chats WHERE tg_chat_id = ?", chat["id"]):  # a chat another card already holds stays its
        return None
    for c in rows(con, "SELECT * FROM chats WHERE org_id IS NOT NULL AND tg_chat_id IS NULL AND (? IS NULL OR id = ?) ORDER BY id", cid, cid):
        if v.role != "admin" and not can(con, v, c["org_id"], "profile"):
            continue
        if owners - {c["org_id"]}:
            if cid:
                return None  # another club's event or synced chat stays theirs
            continue
        if cid or (name and c["url"].rstrip("/").lower() == f"https://t.me/{name}") or (invite and c["url"].rstrip("/") == invite.rstrip("/")):
            con.execute("UPDATE chats SET tg_chat_id = ? WHERE id = ?", (chat["id"], c["id"]))
            con.execute("DELETE FROM chat_waits WHERE chat_id = ?", (chat["id"],))
            return c["id"]
    return None


# imported last, as in chatlist: chatmod imports this package too
from . import chatmod, core  # noqa: E402
