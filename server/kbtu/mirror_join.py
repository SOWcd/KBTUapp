"""The userbot's bookkeeping for mirror.py: which public channels and forum groups are sources, which it joins or
leaves, and how far it read each one."""
from __future__ import annotations

import json
import re

from .logic import now, one, rows, tx
from .logic.chatlist import TG_PAGES, chat_handle
from .logic.clubs import social_links


def username(url: str) -> str | None:
    """A public chat's name from its t.me link; None for an invite link."""
    m = re.fullmatch(r"https://t\.me/([A-Za-z][A-Za-z0-9_]{3,31})/?", url or "")
    return m.group(1).lower() if m else None


def invite(url: str) -> str | None:
    """A closed chat's invite hash from its t.me link; None for a public one."""
    m = re.fullmatch(r"https://t\.me/(?:\+|joinchat/)([A-Za-z0-9_-]{8,64})/?", url or "", re.I)
    return m.group(1) if m else None


_SOCIAL_HOST = re.compile(r"^(?:https?://)?(?:www\.)?(?:t|telegram)\.(?:me|dog)/", re.I)


def _social_url(url: str) -> str:
    return _SOCIAL_HOST.sub("https://t.me/", re.split(r"[?#]", url.strip(), maxsplit=1)[0])


def social_username(url: str) -> str | None:
    """A public Telegram username from a stored social link, excluding bots and Telegram's own pages."""
    name = chat_handle(_social_url(url))
    return name if name and name.isascii() and name not in TG_PAGES and not name.endswith("bot") else None


def tid(tg_chat_id: int | None) -> int | None:
    """A supergroup's Telethon id from its Bot API id (-100<id>); None for anything else."""
    s = str(tg_chat_id or "")
    return int(s[4:]) if s.startswith("-100") and s[4:].isdigit() else None


_GROUP_SRC = "{a}.news_topic IS NOT NULL AND {a}.kind = 'group' AND {a}.tg_chat_id IS NOT NULL"  # a chats row (alias a) as a group source
# the switch on AND the channel proven the org's own: our bot an admin there (tg_chat_id), or an admin vouched (mirror = 2:
# an office's channel, admin office); else any club could mirror a public channel it doesn't run (logic.chatlist.mirrored)
_MIRRORED = "(c.mirror = 2 OR (c.mirror = 1 AND c.tg_chat_id IS NOT NULL))"


def groups(con) -> dict[int, dict]:
    """The forum groups an active org picked as its news source (chats.news_topic), by Telethon id: the chat row."""
    out = {}
    for c in rows(con, f"""SELECT c.* FROM chats c JOIN orgs o ON o.id = c.org_id
            WHERE {_GROUP_SRC.format(a='c')} AND o.status = 'active' ORDER BY c.id"""):
        if (t := tid(c["tg_chat_id"])) is not None:
            out.setdefault(t, dict(c))
    return out


def wanted(con) -> dict[str, int]:
    """The active orgs' public Telegram sources by name, with Studio controlling each org's main channel."""
    out, managed = {}, set()
    for c in rows(con, f"""SELECT c.url, c.org_id, {_MIRRORED} AND NOT EXISTS (
            SELECT 1 FROM chats g WHERE g.org_id = o.id AND {_GROUP_SRC.format(a='g')}) AS enabled
            FROM chats c JOIN orgs o ON o.id = c.org_id
            WHERE c.main = 1 AND c.kind = 'channel' AND o.status = 'active' ORDER BY c.id"""):
        if name := username(c["url"]):
            managed.add((name, c["org_id"]))
            if c["enabled"]:
                out.setdefault(name, c["org_id"])
    for o in rows(con, "SELECT id, links FROM orgs WHERE status = 'active' AND links != '[]' ORDER BY id"):
        for url in social_links(o["links"]):
            if (name := social_username(url)) and (name, o["id"]) not in managed:
                out.setdefault(name, o["id"])
    return out


def has_channel(con, oid: int) -> bool:
    """The org's main chat is a public channel, or it announces in a group's topic: one the userbot can mirror (admin
    channel-ask asks the rest for one)."""
    if one(con, f"SELECT 1 FROM chats c WHERE c.org_id = ? AND {_GROUP_SRC.format(a='c')} AND c.news_topic > 0", oid):
        return True
    c = one(con, "SELECT kind, url FROM chats WHERE org_id = ? AND main = 1", oid)
    return bool(c and c["kind"] == "channel" and username(c["url"]))


def socials(con) -> dict[str, int]:
    """The admin's counts of the active clubs' Telegram channels: their channels in Studio (chats) and the t.me links
    typed among their socials before Studio took them (orgs.links, kept unseen); public ones, those the mirror reads
    (wanted), the rest, and invite links (no name to read a channel by)."""
    urls = [c["url"] for c in rows(con, "SELECT c.url FROM chats c JOIN orgs o ON o.id = c.org_id WHERE c.kind = 'channel' AND o.status = 'active'")]
    for o in rows(con, "SELECT links FROM orgs WHERE status = 'active'"):
        urls += social_links(o["links"])
    names, invites = set(), set()
    for url in urls:
        if name := social_username(url):
            names.add(name)
        elif invite(url := _social_url(url)):
            invites.add(url)
    read = names & set(wanted(con))
    return {"public": len(names), "mirrored": len(read), "not_mirrored": len(names - read), "invites": len(invites)}


def to_join(con) -> list[str]:
    have = {r[0] for r in rows(con, "SELECT username FROM tg_channels")}
    return [n for n in wanted(con) if n not in have]


def groups_to_join(con) -> list[tuple[int, str]]:
    """The source groups the userbot is not known to be in yet: (Telethon id, the group's link to join by)."""
    have = {r[0] for r in rows(con, "SELECT id FROM tg_channels")}
    return [(t, c["url"]) for t, c in groups(con).items() if t not in have]


def to_leave(con) -> list[tuple[int, str]]:
    """Channels and groups the userbot joined that are no source any more."""
    keep, gs = wanted(con), groups(con)
    return [(r["id"], r["username"]) for r in rows(con, "SELECT id, username FROM tg_channels ORDER BY id")
            if r["username"] not in keep and r["id"] not in gs]


def stays(con, channel: int) -> bool:
    """The userbot was in this group before it became a source (added by hand): forgotten, never left."""
    return bool(one(con, "SELECT stay FROM tg_channels WHERE id = ?", channel)["stay"])


def joined(con, channel: int, name: str, stay: bool = False) -> None:
    """A channel by its t.me name, a group as '#<id>' (never a channel's name)."""
    con.execute("""INSERT INTO tg_channels (id, username, joined_at, stay) VALUES (?, ?, ?, ?)
        ON CONFLICT (id) DO UPDATE SET username = excluded.username""", (channel, name.lower(), now(), int(stay)))


def left(con, channel: int) -> None:
    con.execute("DELETE FROM tg_channels WHERE id = ?", (channel,))


def unpick(con, group: int) -> None:
    """The userbot can't use the group the club picked (not a forum, another group behind the link, it asks to be let
    in): no more its source (Studio shows the channel again), so it is never tried again by itself."""
    con.execute("UPDATE chats SET news_topic = NULL WHERE tg_chat_id = ?", (int(f"-100{group}"),))


def seen(con, channel: int, msg_id: int) -> None:
    """A source read up to here: its post taken or intentionally skipped. The next sweep starts after it."""
    con.execute("UPDATE tg_channels SET last_msg = MAX(last_msg, ?) WHERE id = ?", (msg_id, channel))


def failed(con) -> set[tuple[int, int]]:
    """(channel, message) of the posts still to be read again (failed_are), of channels still joined."""
    return {(c, m) for c, m in rows(con, """SELECT json_extract(j.value, '$[0]'), json_extract(j.value, '$[1]') FROM meta, json_each(meta.value) j
        WHERE meta.key = 'mirror_retry' AND json_extract(j.value, '$[0]') IN (SELECT id FROM tg_channels)""")}


def failed_are(con, posts: set[tuple[int, int]]) -> None:
    """Kept over a restart: last_msg may be past them already, so no later sweep would find them."""
    con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('mirror_retry', ?)", (json.dumps(sorted(posts)),))


def _source(con, channel: int) -> dict | None:
    """What a joined chat is mirrored as now: org, topic (None: a channel; 0: a group whose topic isn't picked yet)
    and the title an untitled post takes; None: not (or no more) a source."""
    c = one(con, "SELECT username FROM tg_channels WHERE id = ?", channel)
    if not c:
        return None
    if g := groups(con).get(channel):
        return {"org": g["org_id"], "topic": g["news_topic"], "title": g["title"], "url": g["url"]}
    if (oid := wanted(con).get(c["username"])) is None:
        return None
    url = f"https://t.me/{c['username']}"
    m = one(con, "SELECT title FROM chats WHERE org_id = ? AND main = 1 AND rtrim(lower(url), '/') = ?", oid, url)
    return {"org": oid, "topic": None, "title": m["title"] if m else c["username"], "url": url}


def source(con, channel: int) -> int | None:
    """The org a joined channel is mirrored into now; None: not (or no more) a mirror: its posts are let be."""
    s = _source(con, channel)
    return s["org"] if s else None


def topic(con, channel: int) -> int | None:
    """A source group's picked topic (0: none yet); None for a channel or no source."""
    s = _source(con, channel)
    return s["topic"] if s else None


def topics(con, channel: int, got: list[tuple[int, str]]) -> None:
    """A source group's topics as the userbot listed them, for Studio's picker: titles only, all anew; never General
    (id 1: the members' chat)."""
    if not (g := groups(con).get(channel)):
        return
    with tx(con):
        con.execute("DELETE FROM chat_topics WHERE chat_id = ?", (g["id"],))
        con.executemany("INSERT OR IGNORE INTO chat_topics (chat_id, topic, title) VALUES (?, ?, ?)",
                        [(g["id"], int(t), " ".join(str(x).split())[:80] or "#") for t, x in got[:100] if int(t) > 1])


def _link(s: dict, channel: int, msg: int) -> str:
    """A taken message's t.me address: a public chat's, or a closed group's (opens for its members)."""
    name = username(s["url"])
    return f"https://t.me/{name}/{msg}" if name else f"https://t.me/c/{channel}/{s['topic']}/{msg}"


def last(con, channel: int) -> int:
    """The newest message handled from the source; 0 on a first link (then FIRST_TAKE of the last FIRST_DAYS)."""
    c = one(con, "SELECT last_msg FROM tg_channels WHERE id = ?", channel)
    return c["last_msg"] if c else 0

