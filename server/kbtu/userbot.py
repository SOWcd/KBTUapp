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
import time
from pathlib import Path

import httpx

from . import db, logic, media, mirror
from .logic import chatlist
from .config import Config

log = logging.getLogger("kbtu.userbot")

JOIN_GAP = 240          # one join or leave every 4 minutes at most (fresh joins in a row get an account limited)
SWEEP_GAP = 1800        # every 30 minutes: missed posts, edits and deletions, views and reaction counts
RETRY = 60              # after a dropped connection
COMMENT_GAP = 7200      # a post's comments looked at again after 2 hours at most
MEMBERS_CAP = 1000      # a group's members listed at most (a bigger one: those, nobody forgotten)
GROUP_GAP = 2           # between two groups' lists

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
    retry: set[tuple[int, int]] = set()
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


class Mirror:
    """One connection's work: the handlers for new, edited and deleted posts, the joins and the sweeps."""

    def __init__(self, cfg: Config, client, con, me: int = 0, *, retry: set[tuple[int, int]] | None = None) -> None:
        self.client, self.con, self.root = client, con, Path(cfg.db_path).resolve().parent / "media"
        self.me, self.bot = me, int(cfg.bot_token.split(":", 1)[0]) if cfg.bot_token.split(":", 1)[0].isdigit() else 0
        self.asked: dict[tuple[int, int], float] = {}  # (channel, post): when its comments were last looked at
        self.cfg, self.http, self.looks = cfg, None, set()  # the model's looks at new posts (logic/autoev.py), in the background
        self.admins: dict[int, tuple[float, set[int]]] = {}  # a source group's admins' ids (in memory only): when listed, who
        self.retry = retry if retry is not None else set()  # failed posts, kept across reconnects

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
            (self.retry.discard if ok else self.retry.add)((channel, m.id))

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

    async def entity(self, ref):
        """The chat behind a name or a peer, or None (no such name, not among its dialogs)."""
        with contextlib.suppress(ValueError, TypeError):
            return await self.client.get_entity(ref)
        return None

    async def joins(self) -> None:
        """Every few minutes one step: leave a channel that stopped being a mirror, or join the next one and take its
        last few posts. Public channels only (mirror.wanted); a megagroup or a dead name is skipped for a day. Then a
        club's source group (mirror.groups_to_join), by its link."""
        from telethon.errors import FloodWaitError, RPCError
        from telethon.tl.functions.channels import JoinChannelRequest, LeaveChannelRequest
        from telethon.tl.types import Channel, PeerChannel
        skip: dict[str, float] = {}
        aliases: dict[str, int] = {}
        try:  # Mute and archive the rest too so joining outside the sync cannot leave a chat loud or in the main list.
            async for d in self.client.iter_dialogs():
                ns = getattr(d.dialog, "notify_settings", None)
                loud = not (ns and ns.mute_until and ns.mute_until.timestamp() > time.time())
                if (d.is_group or d.is_channel) and (loud or d.folder_id != 1):
                    await self.mute(d.entity)
                    await asyncio.sleep(1)
        except FloodWaitError as exc:
            log.warning("userbot: mute sweep, flood wait %ds", exc.seconds)
        except Exception:  # noqa: BLE001
            log.exception("userbot mute sweep")
        while True:
            key = label = None  # the channel or group this step joins: an RPCError skips it for a day
            try:
                if out := mirror.to_leave(self.con):
                    channel, name = out[0]
                    if not mirror.stays(self.con, channel):  # a group it was added to by hand stays as it was
                        try:
                            await self.client(LeaveChannelRequest(await self.client.get_input_entity(PeerChannel(channel))))
                        except FloodWaitError:
                            raise
                        except (ValueError, TypeError, RPCError):
                            pass  # not in it any more: forget it all the same
                    mirror.left(self.con, channel)
                    for alias in [n for n, peer in aliases.items() if peer == channel]:
                        del aliases[alias]
                        skip.pop(alias, None)
                    self.retry.difference_update({key for key in self.retry if key[0] == channel})
                    log.warning("userbot: left @%s", name)
                elif todo := [n for n in mirror.to_join(self.con) if skip.get(n, 0) < time.time()]:
                    key = name = todo[0]
                    label = f"@{name}"
                    ent = await self.entity(name)
                    if not isinstance(ent, Channel) or not ent.broadcast:
                        skip[name] = time.time() + 86400  # no such channel, or a group: the bot keeps its card, nothing to mirror
                    elif logic.one(self.con, "SELECT 1 FROM tg_channels WHERE id = ?", ent.id):
                        aliases[name] = ent.id
                        skip[name] = time.time() + 86400  # another username of a channel we already mirror
                    else:
                        await self.client(JoinChannelRequest(ent))
                        await self.mute(ent)
                        mirror.joined(self.con, ent.id, name)
                        log.warning("userbot: joined @%s", name)
                        await self.first(ent)
                elif todo := [g for g in mirror.groups_to_join(self.con) if skip.get(f"#{g[0]}", 0) < time.time()]:
                    group, url = todo[0]
                    key, label = f"#{group}", f"group {group}"
                    if not await self.join_group(group, url):
                        mirror.unpick(self.con, group)
                        log.warning("userbot: group %d can't be a source, unpicked", group)
            except FloodWaitError as exc:  # the account's backoff still applies to every channel
                log.warning("userbot: flood wait %ds", exc.seconds)
                await asyncio.sleep(exc.seconds + 5)
            except RPCError as exc:
                if key is None:
                    log.exception("userbot joins")
                else:
                    skip[key] = time.time() + 86400
                    log.warning("userbot: skipping %s for a day (%s)", label, type(exc).__name__)
            except Exception:  # noqa: BLE001
                log.exception("userbot joins")
            await asyncio.sleep(JOIN_GAP)

    async def join_group(self, group: int, url: str) -> bool:
        """A club's source group: found by its invite link or name, joined unless it is in it already (then it stays
        when the club picks another source), muted, its topics listed. False: not that forum group, or it asks to be
        let in (a join request is never sent)."""
        from telethon.tl.functions.channels import JoinChannelRequest, LeaveChannelRequest
        from telethon.tl.functions.messages import CheckChatInviteRequest, ImportChatInviteRequest
        from telethon.tl.types import Channel, ChatInviteAlready, PeerChannel
        ent = await self.entity(PeerChannel(group))  # among its dialogs already (added by hand before it signed in): no link needed, even a revoked one
        inside, now = isinstance(ent, Channel) and not ent.left, False
        if not inside:
            ent = None
            if code := mirror.invite(url):
                r = await self.client(CheckChatInviteRequest(code))
                if isinstance(r, ChatInviteAlready):
                    ent, inside = r.chat, True
                elif getattr(r, "megagroup", False) and not getattr(r, "request_needed", False):
                    ent = next((c for c in (await self.client(ImportChatInviteRequest(code))).chats if isinstance(c, Channel)), None)
                    now = True
            elif name := mirror.username(url):
                ent = await self.entity(name)  # none: not a group, False below
                inside = isinstance(ent, Channel) and not ent.left
                if isinstance(ent, Channel) and ent.id == group and ent.megagroup and ent.forum and not inside:
                    await self.client(JoinChannelRequest(ent))
                    now = True
        if not isinstance(ent, Channel) or ent.id != group or not ent.megagroup or not ent.forum:
            if now and isinstance(ent, Channel):
                await self.client(LeaveChannelRequest(ent))  # joined, but not the forum group the club linked
            return False
        await self.mute(ent)
        mirror.joined(self.con, group, f"#{group}", stay=inside)
        log.warning("userbot: joined group %d%s", group, " (already in)" if inside else "")
        await self.list_topics(ent, group)
        return True

    async def list_topics(self, ent, group: int) -> None:
        """A source group's topics for Studio's picker (titles only), one call."""
        from telethon.tl.functions.messages import GetForumTopicsRequest
        from telethon.tl.types import ForumTopic
        r = await self.client(GetForumTopicsRequest(peer=ent, offset_date=None, offset_id=0, offset_topic=0, limit=100))
        mirror.topics(self.con, group, [(t.id, t.title) for t in r.topics if isinstance(t, ForumTopic)])

    async def mute(self, ent) -> None:
        """Silence a chat it's in for good and move it to the archive: the account's phone stays quiet and its main
        chat list stays for people."""
        from telethon.tl.functions.account import UpdateNotifySettingsRequest
        from telethon.tl.types import InputNotifyPeer, InputPeerNotifySettings
        await self.client(UpdateNotifySettingsRequest(InputNotifyPeer(await self.client.get_input_entity(ent)),
                                                      InputPeerNotifySettings(mute_until=2**31 - 1)))
        await self.client.edit_folder(ent, 1)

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
                                self.retry.discard((channel, mid))
                    await asyncio.sleep(2)
                mirror.alive(self.con)
            except FloodWaitError as exc:
                log.warning("userbot: flood wait %ds", exc.seconds)
                await asyncio.sleep(exc.seconds + 5)
            except Exception:  # noqa: BLE001 - not a CancelledError (a BaseException): a cancel still stops it
                log.exception("userbot sweep")
            await asyncio.sleep(SWEEP_GAP)

    async def met(self, ev) -> None:
        """The userbot or our bot joined (or was added to) a group: the pair may have just met, the group listed now,
        once. No polling: Telegram's own service message is the cue; anyone else's join is dropped."""
        if not (ev.user_joined or ev.user_added) or not ({self.me, self.bot} & set(ev.user_ids or [])):
            return
        if (ent := await ev.get_chat()) is not None and (chat := self.group_id(ent)) is not None:
            await self.guard(self.list_group(chat, ent))

    async def catch_up(self) -> None:
        """Once at sign-in: each group it shares with our bot and never listed (met while it was away, or before this
        existed). Read only, one group at a time; a FloodWait slept off and the rest done after it."""
        from telethon.errors import FloodWaitError
        todo: set[int] | None = None
        while todo is None or todo:
            try:
                groups = await self.groups()
                if todo is None:
                    todo = set(groups) - chatlist.listed(self.con)
                for chat in sorted(todo):
                    if chat in groups:
                        await self.list_group(chat, groups[chat])
                        await asyncio.sleep(GROUP_GAP)
                    todo.discard(chat)
            except FloodWaitError as exc:
                log.warning("userbot: flood wait %ds", exc.seconds)
                await asyncio.sleep(exc.seconds + 5)
            except Exception:  # noqa: BLE001
                log.exception("userbot members")
                return

    @staticmethod
    def group_id(e) -> int | None:
        """A group's Bot API id: a megagroup -100<id>, a basic group -<id>; None for a broadcast channel, a user, a
        basic group gone supergroup."""
        from telethon.tl.types import Channel, Chat
        if isinstance(e, Channel) and e.megagroup:
            return int(f"-100{e.id}")
        if isinstance(e, Chat) and not e.deactivated and not getattr(e, "migrated_to", None):
            return -e.id
        return None

    async def groups(self) -> dict[int, object]:
        """The groups it is in, by their Bot API id (group_id)."""
        return {chat: d.entity async for d in self.client.iter_dialogs() if (chat := self.group_id(d.entity)) is not None}

    async def list_group(self, chat: int, ent) -> None:
        """One group's members into our bot's memory (chatlist.members), when our bot is there too: Telegram ids only.
        A capped or hidden list (fewer than Telegram's count) forgets nobody."""
        from telethon.errors import FloodWaitError, RPCError
        from telethon.tl.types import Channel, ChannelParticipantsBots
        try:
            if isinstance(ent, Channel):
                if self.bot not in {u.id for u in await self.client.get_participants(ent, filter=ChannelParticipantsBots())}:
                    return  # not listed: our bot joining later lists it (met)
                got = await self.client.get_participants(ent, limit=MEMBERS_CAP)
            else:
                got = await self.client.get_participants(ent)
                if self.bot not in {u.id for u in got}:
                    return
        except FloodWaitError:
            raise
        except RPCError as exc:  # no right to see members (hidden), kicked meanwhile: skipped, not marked
            log.warning("userbot: members of a group: %s", type(exc).__name__)
            return
        ids = {u.id for u in got if not u.bot and not u.deleted and u.id != self.me}
        chatlist.members(self.con, chat, ids, whole=len(got) >= (getattr(got, "total", None) or 0) and len(got) < MEMBERS_CAP)
