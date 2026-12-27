"""The userbot: an old Telegram account, signed in once (tools/userbot_login.py), that joins orgs' public
channels and mirrors their posts into the orgs' news (mirror.py has the rules). It runs in the bot's process
beside the postman (bot.run), never in a request: one account is one point of failure, and Telegram makes it wait
(FloodWait) when it hurries. TG_API_ID, TG_API_HASH and TG_SESSION in the environment; any missing: off, nothing else
changes. It reads the channels it mirrors (or the one topic of a club's forum group picked instead: mirror.py), and (/all calls everyone) the member list of a group it
shares with our bot, once, when the two meet in either order (Mirror.met, on Telegram's join message; Mirror.catch_up
at sign-in): only the members' Telegram ids are kept, as our bot's own memory of who is in the chat (chatlist.members),
never names or usernames. A public or listed group's announcement becomes a draft
(Mirror.heard). Updates from anywhere else are dropped unread, it never writes to anyone, and it keeps nothing else. Patterns from KRI's reader: catch_up off and a catch-up of our own, FloodWait slept off, a dead session
reported once and the userbot left off (a glitch reconnects)."""
from __future__ import annotations

import asyncio
import contextlib
import itertools
import logging
import sqlite3
import time
from pathlib import Path

import httpx

from . import db, logic, media, mirror
from .config import Config
from .userbot_join import JOIN_GAP, Joins  # noqa: F401
from .userbot_members import GROUP_GAP, MEMBERS_CAP, Members  # noqa: F401

log = logging.getLogger("kbtu.userbot")

SWEEP_GAP = 1800        # every 30 minutes: missed posts, edits and deletions, views and reaction counts
RETRY = 60              # after a dropped connection
COMMENT_GAP = 7200      # a post's comments looked at again after 2 hours at most

_ENTITY_KINDS = {f"MessageEntity{k.capitalize()}": k for k in
                 ("bold", "italic", "underline", "strike", "spoiler", "code", "pre", "blockquote", "url")} | {"MessageEntityTextUrl": "text_link"}


def missing(cfg: Config) -> str | None:
    """Why the userbot stays off, or None."""
    if not (cfg.tg_api_id and cfg.tg_api_hash and cfg.tg_session):
        return "no TG_API_ID / TG_API_HASH / TG_SESSION"
    if not cfg.tg_api_id.isdigit():
        return "TG_API_ID is not a number"
    return None


async def run(cfg: Config) -> None:
    """Forever, or until it's off for good: one line at start says which ("signed in as id <n>" or "off (<why>)")."""
    if why := missing(cfg):
        log.warning("userbot: off (%s)", why)
        return
    try:
        from telethon import TelegramClient
        from telethon.errors import AuthKeyDuplicatedError, AuthKeyUnregisteredError, SessionRevokedError, UserDeactivatedError
        from telethon.sessions import StringSession
    except ImportError:
        log.warning("userbot: off (telethon is not installed)")
        return
    dead = (AuthKeyDuplicatedError, AuthKeyUnregisteredError, SessionRevokedError, UserDeactivatedError)
    said = False
    retry: set[tuple[int, int]] | None = None
    while True:
        client = TelegramClient(StringSession(cfg.tg_session), int(cfg.tg_api_id), cfg.tg_api_hash, catch_up=False)
        tasks: list[asyncio.Task] = []
        con, work = None, None
        try:
            await client.connect()
            if not await client.is_user_authorized():
                log.warning("userbot: off (the session is not signed in)")
                return
            me = (await client.get_me()).id
            if not said:
                log.warning("userbot: signed in as id %d", me)  # never the phone or the name
                said = True
            con = db.connect(cfg.db_path)
            with db.tx(con):  # /all never calls this account (chatlist.tag_all)
                con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('userbot_id', ?)", (str(me),))
            mirror.alive(con)
            await client.get_dialogs()  # the joined channels' access hashes: a StringSession keeps no entities
            retry = mirror.failed(con) if retry is None else retry  # what the last process could not read
            work = Mirror(cfg, client, con, me, retry=retry)
            work.listen()
            tasks = [asyncio.create_task(work.joins()), asyncio.create_task(work.sweeps()), asyncio.create_task(work.catch_up())]
            await client.run_until_disconnected()
        except dead as exc:
            log.warning("userbot: off (session ended: %s)", type(exc).__name__)
            return
        except Exception:  # noqa: BLE001 - a glitch: connect again in a minute
            log.exception("userbot")
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            with contextlib.suppress(Exception):
                await client.disconnect()
            try:
                if work is not None:
                    looks = list(work.looks)  # disconnect has stopped handlers that could start another look
                    for t in looks:
                        t.cancel()
                    await asyncio.gather(*looks, return_exceptions=True)
                    if work.http is not None:
                        await work.http.aclose()
            finally:
                if con is not None:
                    con.close()
        await asyncio.sleep(RETRY)


class Mirror(Joins, Members):
    """One connection's work: the handlers for new, edited and deleted posts, the joins (userbot_join.py),
    the sweeps and the member lists (userbot_members.py)."""

    def __init__(self, cfg: Config, client, con, me: int = 0, *, retry: set[tuple[int, int]] | None = None) -> None:
        self.client, self.con, self.root = client, con, Path(cfg.db_path).resolve().parent / "media"
        self.me, self.bot = me, int(cfg.bot_token.split(":", 1)[0]) if cfg.bot_token.split(":", 1)[0].isdigit() else 0
        self.asked: dict[tuple[int, int], float] = {}  # (channel, post): when its comments were last looked at
        self.cfg, self.http, self.looks = cfg, None, set()  # the model's looks at new posts (logic/autoev.py), in the background
        self.admins: dict[int, tuple[float, set[int]]] = {}  # a source group's admins' ids (in memory only): when listed, who
        self.retry = retry if retry is not None else set()  # failed posts, kept across reconnects and restarts (_again)

    def listen(self) -> None:
        from telethon import events

        async def fresh(ev) -> None:
            await self.take(ev.message)

        async def deleted(ev) -> None:
            channel = getattr(ev.original_update, "channel_id", None)  # a deletion elsewhere has none: not ours
            if channel and mirror.source(self.con, channel) is not None:
                mirror.gone(self.con, channel, list(ev.deleted_ids), self.root)

        async def group(ev) -> None:
            if ev.is_group:
                await self.guard(self.heard(ev.message))

        self.client.add_event_handler(fresh, events.NewMessage())
        self.client.add_event_handler(fresh, events.MessageEdited())
        self.client.add_event_handler(deleted, events.MessageDeleted())
        self.client.add_event_handler(self.met, events.ChatAction())
        self.client.add_event_handler(group, events.NewMessage())

    async def guard(self, job) -> bool:
        """One post's work; FloodWait slept off, a bad post logged, never the listener down."""
        from telethon.errors import FloodWaitError
        try:
            await job
            return True
        except FloodWaitError as exc:
            log.warning("userbot: flood wait %ds", exc.seconds)
            await asyncio.sleep(exc.seconds + 5)
        except Exception:  # noqa: BLE001
            log.exception("userbot post")
        return False

    async def take(self, m, *, advance: bool = True) -> bool:
        """Remember a failed post for the next sweep; later successes may move the channel's cursor past it."""
        channel = getattr(m.peer_id, "channel_id", None)
        if not channel:
            return True
        ok = False
        try:
            ok = await self.guard(self.post(m, advance=advance))
            return ok
        finally:  # a cancelled take is retried too
            self._again(channel, m.id, not ok)

    def _again(self, channel: int, mid: int, failed: bool) -> None:
        """Whether the next sweep reads this post again; written down when it changes, for the next process too."""
        if failed == ((channel, mid) in self.retry):
            return
        (self.retry.add if failed else self.retry.discard)((channel, mid))
        try:
            mirror.failed_are(self.con, self.retry)
        except sqlite3.Error:  # busy: this process still knows, and the next change writes them all
            log.exception("userbot retries")

    # ponytail: mirror's writes on self.con run on the event loop (a busy database holds it up to busy_timeout); the
    # handlers share one connection, so a thread each needs its own connection or a lock: do it if the loop ever stalls
    async def post(self, m, *, advance: bool = True) -> None:
        """A channel post (new or edited) into its org's news; anything from a chat we don't mirror is dropped unread."""
        channel = getattr(m.peer_id, "channel_id", None)
        if not channel or m.action is not None or (oid := mirror.source(self.con, channel)) is None:
            return
        if (grp := mirror.topic(self.con, channel)) is not None:  # a group: only an admin's post opening in its topic
            if not grp or self.topic_of(m) != grp or not await self.own(channel, m):
                return  # another topic, General, a reply, a member: dropped unread
        msg = await self.read(channel, m, oid)
        if grp is not None:
            msg.topic, msg.own = grp, True
        new = not logic.one(self.con, "SELECT 1 FROM tg_post_msgs WHERE channel = ? AND msg_id = ?", channel, m.id)
        album_empty = False
        if msg.grouped and not msg.text.strip() and getattr(m, "edit_date", None) is not None:
            siblings = mirror.legacy_album_siblings(self.con, channel, msg)
            if siblings is not None:
                got = await self.client.get_messages(m.peer_id, ids=siblings) if siblings else []
                caption = next((x for x in got if x and (x.message or "").strip()), None)
                if not (album_empty := caption is None):
                    await self.post(caption, advance=advance)
        pid = mirror.take(self.con, channel, msg, album_empty=album_empty, advance=advance)
        if msg.photo and logic.photo_free(self.con, msg.photo["path"]):  # an album's second photo, an edit's same one
            self.drop(msg.photo["path"])
        if new and pid and logic.autoev.worth(msg.text):  # a new post that reads like an announcement: the model looks once
            self.http = self.http or httpx.AsyncClient()
            t = asyncio.create_task(self.guard(logic.autoev.propose(self.con, self.cfg, self.http, pid, msg.text, msg.date)))
            self.looks.add(t)  # held till done (the loop keeps only weak references); never holds up the listener
            t.add_done_callback(self.looks.discard)

    async def heard(self, m) -> None:
        """A new group message that reads like an announcement: the model's one look (logic/groupfind.py), never in a
        closed group the app doesn't list, a club's own (the bot's, bot_groups._plan) or one mirrored as a source.
        Nothing of it is kept here."""
        from telethon.tl.types import PeerChannel, PeerUser
        text, ent = m.message or "", await m.get_chat()
        chat = self.group_id(ent)
        if not text or text.startswith("/") or m.action is not None or chat is None or chat == self.cfg.tgc_chat \
                or getattr(m.sender, "bot", False) or logic.groupev.org_of(self.con, chat) or mirror.source(self.con, ent.id) is not None:
            return
        where = {"id": chat, "title": ent.title, "username": getattr(ent, "username", None)}
        came = getattr(getattr(m.fwd_from, "from_id", None), "channel_id", None)
        if came and mirror.source(self.con, came) is not None:
            return  # a mirrored channel's post: its own look (autoev.py) already has it
        if not logic.groupfind.wants(self.con, where, text, False):
            return
        msg: dict = {"chat": where}  # as the Bot API says it (groupfind.org_in), in memory only
        if isinstance(m.from_id, PeerUser):
            msg["from"] = {"id": m.from_id.user_id}
        elif isinstance(m.from_id, PeerChannel):
            msg["sender_chat"] = {"id": int(f"-100{m.from_id.channel_id}")}
        posted = int(m.date.timestamp())
        if f := m.fwd_from:
            posted = int(f.date.timestamp())
            msg["forward_origin"] = {"chat": {"id": int(f"-100{f.from_id.channel_id}")}} if isinstance(f.from_id, PeerChannel) else {"type": "user"}
        self.http = self.http or httpx.AsyncClient()
        t = asyncio.create_task(self.guard(logic.groupfind.propose(
            self.con, self.cfg, self.http, logic.groupfind.org_in(self.con, msg, text), logic.groupfind.link(where, m.id), text, posted)))
        self.looks.add(t)
        t.add_done_callback(self.looks.discard)

    async def read(self, channel: int, m, oid: int) -> mirror.Msg:
        """A Telethon message as mirror.Msg: its photo copied (only when the post needs one), a video or a file only named."""
        photo, kind = None, None
        if m.photo and (org := logic.one(self.con, "SELECT * FROM orgs WHERE id = ?", oid)) \
                and logic.clubs.stories_open(self.con, org) and mirror.needs_photo(self.con, channel, m.id, m.grouped_id):
            data = await self.client.download_media(m, bytes)
            if data and len(data) <= media.MAX_BYTES:
                with contextlib.suppress(media.BadImage):
                    photo = await asyncio.to_thread(media.save, data, self.root)
        elif m.video or m.gif or m.video_note:
            kind = "video"
        elif m.media is not None and not m.photo and not getattr(m, "web_preview", None):
            kind = "file"  # a document, a voice, a poll: in Telegram
        res = getattr(m.reactions, "results", None)
        reactions = [(getattr(r.reaction, "emoticon", None) or "★", r.count) for r in res] if res is not None else ([] if m.reactions is None else None)
        entities = [(style, e.offset, e.length, getattr(e, "url", None))
                    for e in getattr(m, "entities", None) or () if (style := _ENTITY_KINDS.get(type(e).__name__))]
        return mirror.Msg(id=m.id, date=int(m.date.timestamp()), text=m.message or "", grouped=m.grouped_id, photo=photo, media=kind,
                          views=m.views, reactions=reactions, entities=entities)

    @staticmethod
    def topic_of(m) -> int | None:
        """The forum topic a group message opens a post in; None for a reply to someone or a message in General."""
        r = m.reply_to
        if r is None or not getattr(r, "forum_topic", False) or getattr(r, "reply_to_top_id", None):
            return None
        return r.reply_to_msg_id

    async def own(self, channel: int, m) -> bool:
        """The sender may announce in the group: sent as the group itself (an anonymous admin) or by one of its admins
        (people, not bots; their ids listed at most every SWEEP_GAP, kept in memory only)."""
        from telethon.tl.types import ChannelParticipantsAdmins, PeerChannel
        f = m.from_id
        if (ch := getattr(f, "channel_id", None)) is not None:
            return ch == channel
        if (uid := getattr(f, "user_id", None)) is None:
            return False
        at, ids = self.admins.get(channel, (0.0, set()))
        if at < time.time() - SWEEP_GAP or uid not in ids and at < time.time() - 60:  # a new admin's first post counts
            ent = await self.client.get_input_entity(PeerChannel(channel))
            # never a bot: our own warnings, a welcome bot naming newcomers
            ids = {u.id for u in await self.client.get_participants(ent, filter=ChannelParticipantsAdmins()) if not u.bot}
            self.admins[channel] = (time.time(), ids)
        return uid in ids

    def drop(self, path: str) -> None:
        for ext in (".webp", ".t.webp", ".jpg"):
            (self.root / f"{path}{ext}").unlink(missing_ok=True)

    async def first(self, ent, topic: int | None = None, group: int = 0) -> None:
        """A first link: the channel's (or the group topic's admins') last few posts of the last month (an album is
        one), oldest first; skipped messages advance its cursor too."""
        since, picked, groups, skipped = time.time() - mirror.FIRST_DAYS * 86400, [], set(), None
        async for m in self.client.iter_messages(ent, limit=mirror.FIRST_TAKE * 10, reply_to=topic):
            if m.date.timestamp() < since:
                skipped = skipped or m
                break
            if m.action is not None or topic and (self.topic_of(m) != topic or not await self.own(group, m)):
                skipped = skipped or m
                continue
            key = m.grouped_id or -m.id
            if key not in groups:
                if len(groups) == mirror.FIRST_TAKE:
                    break
                groups.add(key)
            picked.append(m)
        for m in reversed(picked):
            await self.take(m)
        if skipped is not None:
            mirror.seen(self.con, skipped.peer_id.channel_id, skipped.id)

    async def translations(self, ent, channel: int) -> None:
        """A post's translations written by the channel itself in its comments: the replies are read in
        memory, those sent as the channel kept, everyone else's dropped at once: never stored, never logged. Each post
        at most every COMMENT_GAP, for mirror.COMMENT_DAYS."""
        from telethon.errors import FloodWaitError, RPCError
        from telethon.tl.types import PeerChannel
        for mid in mirror.to_comment(self.con, channel):
            if self.asked.get((channel, mid), 0) > time.time() - COMMENT_GAP:
                continue
            self.asked[(channel, mid)] = time.time()
            try:
                own = [m.message async for m in self.client.iter_messages(ent, reply_to=mid, limit=50)
                       if isinstance(m.from_id, PeerChannel) and m.from_id.channel_id == channel and m.message]
            except FloodWaitError:
                raise
            except RPCError:
                continue  # no discussion group, comments off
            mirror.comments(self.con, channel, mid, own)

    async def sweeps(self) -> None:
        """Every half hour, per mirrored channel: the posts missed while away, then the last week's posts again (views,
        reactions, an edit missed; one Telegram no longer has was deleted)."""
        from telethon.errors import FloodWaitError
        from telethon.tl.types import PeerChannel
        while True:
            try:
                for (channel,) in logic.rows(self.con, "SELECT id FROM tg_channels ORDER BY id"):
                    if mirror.source(self.con, channel) is None:
                        continue
                    try:
                        ent = await self.client.get_input_entity(PeerChannel(channel))
                    except (ValueError, TypeError):
                        continue  # not among its dialogs (left by hand?): the joins put it right
                    since = time.time() - mirror.FIRST_DAYS * 86400
                    if (grp := mirror.topic(self.con, channel)) is not None:  # a group: its topics anew, then its one topic's posts
                        await self.list_topics(ent, channel)
                        if not grp:
                            continue
                    pending = {mid for ch, mid in self.retry if ch == channel}
                    if not (last := mirror.last(self.con, channel)):
                        await self.first(ent, grp, channel)
                    else:
                        async for m in self.client.iter_messages(ent, min_id=last, reverse=True, limit=50, reply_to=grp):
                            if m.date.timestamp() < since or await self.take(m, advance=False):
                                mirror.seen(self.con, channel, m.id)
                    if grp is None:
                        await self.translations(ent, channel)
                    for chunk in itertools.batched(sorted(set(mirror.recent(self.con, channel)) | pending), 100):
                        got = await self.client.get_messages(ent, ids=chunk)
                        mirror.gone(self.con, channel, [n for n, m in zip(chunk, got) if m is None], self.root)
                        for mid, m in zip(chunk, got):
                            if m is not None:
                                # An individual retry can be ahead of the history page we just read.
                                await self.take(m, advance=False)
                            else:
                                self._again(channel, mid, False)
                    await asyncio.sleep(2)
                mirror.alive(self.con)
            except FloodWaitError as exc:
                log.warning("userbot: flood wait %ds", exc.seconds)
                await asyncio.sleep(exc.seconds + 5)
            except Exception:  # noqa: BLE001 - not a CancelledError (a BaseException): a cancel still stops it
                log.exception("userbot sweep")
            await asyncio.sleep(SWEEP_GAP)
