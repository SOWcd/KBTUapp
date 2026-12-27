"""Who is in a chat the bot sits in: /all's list, whom the bot saw, and its leaving (split from chatlist)."""
from __future__ import annotations

import time

from ..db import tx

from .core import _qs, one, rows


def banned(con, tg: int) -> bool:
    """Banned in the app: may not /all."""
    return bool(one(con, "SELECT 1 FROM users WHERE tg_id = ? AND banned_at IS NOT NULL", tg))


def student(con, tg: int) -> bool:
    """Signed up in the app (a student's account, not a guest's first opening): only they may /all."""
    return bool(one(con, "SELECT 1 FROM users u JOIN students s ON s.user_id = u.id WHERE u.tg_id = ? AND s.manual = 0 AND u.banned_at IS NULL", tg))


def may_call(con, chat: int, tg: int, admin: bool) -> bool:
    """/all: the group's own Telegram admins alone, verified in the app (owner, Nov 24: never a club role by itself)."""
    return admin and student(con, tg)


def tag_all(con, tg_chat: int, tg_from: int, live: list[int] | tuple = ()) -> list[int]:
    """/all in a group (bot_groups._tag_all checks the caller): whom to mention, each once, in this order:
    as far as the app knows (a club's chat: a synced department chat its department, a club chat the club's members, an
    event's chat its going people), then whom the bot saw there (chat_seen; a chat no club holds: chat_seen_free), then
    `live`: the chat's participants Telegram just listed (mtbot.members). Never the caller, Telegram's service accounts or
    anyone banned in the app. The bot asks Telegram whether each one not in `live` is in the chat before tagging."""
    link, card, oid = _holder(con, tg_chat)
    app = []
    if oid:
        who = "SELECT user_id FROM member_tags WHERE tag_id = ?" if link and link["tag_id"] else \
            "SELECT user_id FROM org_members WHERE org_id = ?" if link or card else \
            "SELECT r.user_id FROM registrations r JOIN events e ON e.id = r.event_id WHERE e.chat_id = ? AND e.org_id = ? AND r.status = 'going'"
        args = (link["tag_id"],) if link and link["tag_id"] else (oid,) if link or card else (tg_chat, oid)
        app = [r[0] for r in rows(con, f"""SELECT DISTINCT u.tg_id FROM users u WHERE u.id IN ({who}) AND u.tg_id > 0
            AND u.tg_id != ? AND u.banned_at IS NULL ORDER BY u.id""", *args, tg_from)]
    # and whom the bot saw in the chat while this club held it (chat_seen; no club: chat_seen_free), the latest first
    held = "chat_seen WHERE chat_id = ? AND org_id = ?" if oid else "chat_seen_free WHERE chat_id = ?"
    seen = [r[0] for r in rows(con, f"""SELECT tg_id FROM {held} AND tg_id != ? AND tg_id NOT IN
        (SELECT tg_id FROM users WHERE banned_at IS NOT NULL) ORDER BY seen_at DESC, tg_id""", tg_chat, *([oid] if oid else []), tg_from)]
    out = [t for t in live if t > 0 and t != tg_from and t not in TG_SERVICE]
    bad = {r[0] for r in rows(con, f"SELECT tg_id FROM users WHERE banned_at IS NOT NULL AND tg_id IN ({_qs(out)})", *out)} if out else set()
    bad |= {int(r[0]) for r in rows(con, "SELECT value FROM meta WHERE key = 'userbot_id'")}  # and our own userbot (userbot.py), never called
    return [t for t in dict.fromkeys(app + seen + out) if t not in bad]


def _holder(con, tg_chat: int) -> tuple:
    """The club that holds a chat: (its chat_sync link, its chats card, the club's id or None). The same order as
    the chat_seen triggers in schema.sql."""
    link = one(con, "SELECT org_id, tag_id FROM chat_sync WHERE chat_id = ?", tg_chat)
    card = one(con, "SELECT org_id FROM chats WHERE tg_chat_id = ? AND org_id IS NOT NULL ORDER BY id LIMIT 1", tg_chat)
    ev = one(con, "SELECT org_id FROM events WHERE chat_id = ? AND org_id IS NOT NULL ORDER BY id DESC LIMIT 1", tg_chat)
    return link, card, (link or card or ev or [None])[0]


# Who the bot saw in a club's chat (/all calls them too): the row itself says when a person was last written, so a
# chatty group costs one primary-key read a message and a write a person a day, the same in every worker.
HELD_TTL = 600
SEEN_EVERY = 86400
SEEN_KEEP = 180 * 86400  # daily.stats_day forgets older ones
TG_SERVICE = {777000, 1087968824, 136817688}  # Telegram itself, the anonymous admin, a channel's voice: never people
_unheld: dict[int, float] = {}  # chats no club holds, when last asked (a chat linked meanwhile waits HELD_TTL at most)


def seen(con, tg_chat: int, user: dict | None) -> None:
    """A person wrote or joined in a chat: remembered with the club that holds it. Never a bot, a Telegram service
    account or someone banned in the app; only Telegram's id."""
    tg, t = int((user or {}).get("id") or 0), time.time()
    if tg <= 0 or (user or {}).get("is_bot") or tg in TG_SERVICE or \
            (r := one(con, "SELECT seen_at FROM chat_seen WHERE chat_id = ? AND tg_id = ?", tg_chat, tg)) and t - r[0] < SEEN_EVERY or banned(con, tg):
        return
    # a chat no club holds (/all works there too, its Telegram admins call): chat_seen_free, no club
    if (fresh := t - _unheld.get(tg_chat, 0) < HELD_TTL) or not (oid := _holder(con, tg_chat)[2]):
        if not fresh:
            if len(_unheld) > 10_000:  # a few bytes a chat; the bot sits in few
                _unheld.clear()
            _unheld[tg_chat] = t
        if (r := one(con, "SELECT seen_at FROM chat_seen_free WHERE chat_id = ? AND tg_id = ?", tg_chat, tg)) and t - r[0] < SEEN_EVERY:
            return
        con.execute("""INSERT INTO chat_seen_free (chat_id, tg_id, seen_at) VALUES (?, ?, ?)
            ON CONFLICT (chat_id, tg_id) DO UPDATE SET seen_at = excluded.seen_at""", (tg_chat, tg, int(t)))
        return
    con.execute("""INSERT INTO chat_seen (chat_id, tg_id, org_id, seen_at) VALUES (?, ?, ?, ?)
        ON CONFLICT (chat_id, tg_id) DO UPDATE SET org_id = excluded.org_id, seen_at = excluded.seen_at""", (tg_chat, tg, oid, int(t)))


def unseen(con, tg_chat: int, tg: int) -> None:
    """Someone left the chat (or Telegram says they aren't in it): forgotten."""
    con.execute("DELETE FROM chat_seen WHERE chat_id = ? AND tg_id = ?", (tg_chat, tg))
    con.execute("DELETE FROM chat_seen_free WHERE chat_id = ? AND tg_id = ?", (tg_chat, tg))


def members(con, tg_chat: int, ids: set[int], whole: bool) -> None:
    """The userbot listed a group's members (userbot.Mirror.members): each one seen, and when the list is `whole` (not
    capped, nobody hidden) whoever the chat remembers beyond it forgotten. Telegram ids only."""
    with tx(con):
        con.execute("INSERT OR IGNORE INTO meta (key, value) VALUES (?, '1')", (f"ub_listed:{int(tg_chat)}",))
        for tg in ids:
            seen(con, tg_chat, {"id": tg})
        if whole:
            for t in ("chat_seen", "chat_seen_free"):
                for (tg,) in rows(con, f"SELECT tg_id FROM {t} WHERE chat_id = ?", tg_chat):
                    if tg not in ids:
                        unseen(con, tg_chat, tg)


def listed(con) -> set[int]:
    """The groups the userbot has listed once (members): its sign-in catch-up skips them."""
    return {int(r[0].split(":", 1)[1]) for r in rows(con, "SELECT key FROM meta WHERE key LIKE 'ub_listed:%'")}


def seen_moved(con, old: int, new: int) -> None:
    """A group turned supergroup: who was seen moves with it (before its links move: their triggers keep only the
    holder's rows)."""
    con.execute("INSERT OR IGNORE INTO chat_seen (chat_id, tg_id, org_id, seen_at) SELECT ?, tg_id, org_id, seen_at FROM chat_seen WHERE chat_id = ?", (new, old))
    _unheld.pop(new, None)
    con.execute("DELETE FROM chat_seen WHERE chat_id = ?", (old,))
    con.execute("UPDATE OR IGNORE chat_seen_free SET chat_id = ? WHERE chat_id = ?", (new, old))


def bot_left(con, tg_chat: int) -> None:
    """Our bot is out of a chat: its card comes from the t.me page again; whom it saw there is forgotten."""
    for (cid,) in rows(con, "SELECT id FROM chats WHERE tg_chat_id = ? AND org_id IS NOT NULL", tg_chat):
        chatmod.forget(con, cid)
    con.execute("UPDATE chats SET tg_chat_id = NULL WHERE tg_chat_id = ? AND org_id IS NOT NULL", (tg_chat,))
    con.execute("UPDATE bday_chats SET on_at = NULL WHERE chat_id = ?", (tg_chat,))  # its birthday greetings: off until switched on again
    con.execute("DELETE FROM chat_seen WHERE chat_id = ?", (tg_chat,))  # an event's or a sync link's chat too
    con.execute("DELETE FROM group_reads WHERE chat_id = ? AND mode IS NOT 0", (tg_chat,))  # groupfind: a group turned off stays so


from . import chatmod  # noqa: E402  (imported last, as in chatlist)
