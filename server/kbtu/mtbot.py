"""/all's member list (call everyone, as other tag bots do): the Bot API lists no members, but our bot
signed in over MTProto (Telethon, with its own token) may read a group's participants. Never the userbot (userbot.py,
a person's account): a separate client, signed in as the bot. It only ever lists the participants of the chat an /all
was just typed in, at that moment. The Forum recovery also reads recent message IDs already admitted by its gate.
The client connects for each read and disconnects after it, with no catch-up or handlers. Names and usernames Telegram
returns are not cached (_NoNames). The sign-in (dc, address, port, auth key:
nothing else) is kept in <database>.mtbot-<bot id>.session beside the database, 0600, so a deploy doesn't sign in
again; never in the database, its backups (backups/ and R2 copy the database file, receipts, deletions.log and media alone) or a log. The list is used for that run and kept
nowhere (a two-minute memory per chat so a lone caller can't make it read Telegram on every message); only Telegram
ids, the deleted ones and whether members are hidden leave this module.
TG_API_ID and TG_API_HASH unset, Telethon missing, the sign-in refused or a long FloodWait: no list, one log line,
/all calls whom the app knows and the bot saw."""
from __future__ import annotations

import asyncio
import logging
import os
import stat
import tempfile
import time
from pathlib import Path
from typing import NamedTuple

from .config import Config

log = logging.getLogger("kbtu.mtbot")

TIMEOUT = 10        # a hung MTProto call never holds /all longer than this
FLOOD_SLEEP = 5     # a FloodWait this short is slept off (Telethon's own), a longer one: no list until it ends
RETRY = 600         # after a failed sign-in or a dead session, tried again no sooner
KEEP = 120          # a chat's list (or its failure) remembered this long, per process
MEMO_MAX = 1000


class Roster(NamedTuple):
    ids: list[int]      # people in the chat (never a bot or a deleted account), at most the cap
    hidden: bool        # the chat hides its members from members (only its admins may see them)
    skip: set[int]      # bots and deleted accounts Telegram listed: never called this run, whatever else knows them


# Only the process holding the bot's lock (bot.run's flock on <database>.bot.lock: /all is heard by its poller alone)
# reads, writes or uses the file, so one auth key is never written by two processes or connected from two at once. The
# file is named as the lock is (after the database) and after the bot (the token's public id, never its secret): two
# databases in one directory, or another bot's token, never share it.
_client = None
_loop = None
_lock: asyncio.Lock | None = None
_down_until = 0.0
_photos_until, _photos_failed = 0.0, 0  # the forum's old photos: a backoff of their own (doubling), so a slow batch never costs /all its list
_said: set[str] = set()     # each reason it's off logged once a process
_memo: dict[int, tuple[float, Roster | None]] = {}


def _off(why: str) -> None:
    if why not in _said:
        _said.add(why)
        log.warning("mtbot: off (%s)", why)


def _path(cfg: Config) -> Path | None:
    bot = cfg.bot_token.partition(":")[0]
    return None if cfg.db_path == ":memory:" or not bot.isdigit() else Path(f"{cfg.db_path}.mtbot-{bot}.session")


def _save(cfg: Config, auth: str) -> None:
    """Atomic and 0600 from its first byte: a fresh temp name nobody could plant (mkstemp: O_CREAT|O_EXCL|O_NOFOLLOW),
    synced, then renamed over the old file (a rename replaces a planted link itself, never its target). A failed
    write: signed in for this process only."""
    if not (p := _path(cfg)) or not auth:
        return
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=f"{p.name}.", suffix=".tmp")
        with os.fdopen(fd, "w") as f:
            f.write(auth)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
    except OSError as exc:
        log.warning("mtbot: session not saved (%s)", type(exc).__name__)
        if tmp:
            Path(tmp).unlink(missing_ok=True)


def _load(p: Path | None) -> str | None:
    """The saved string, only from a regular file of ours that nobody else may read (no link followed, no FIFO waited
    on); anything else raises."""
    if not p:
        return None
    try:
        fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(fd) as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
            raise PermissionError("not a private file of ours")
        return f.read().strip() or None


def _forget(cfg: Config) -> None:
    """Never raises: a file that won't go is logged, and the in-memory session is dropped by the caller anyway."""
    try:
        if p := _path(cfg):
            p.unlink(missing_ok=True)
    except OSError as exc:
        log.warning("mtbot: session file not deleted (%s)", type(exc).__name__)


def _new_client(cfg: Config):
    from telethon import TelegramClient
    from telethon.sessions import StringSession

    class _NoNames(StringSession):  # its string holds the auth alone (dc, address, port, key)
        def process_entities(self, tlo) -> None:  # Telethon would keep every name and username it saw: nothing
            pass
    try:
        session = _NoNames(_load(_path(cfg)))
    except Exception as exc:  # noqa: BLE001 - unreadable, not ours or not a session: deleted, a fresh sign-in
        log.warning("mtbot: saved session unusable (%s)", type(exc).__name__)
        _forget(cfg)
        session = _NoNames()
    return TelegramClient(session, int(cfg.tg_api_id), cfg.tg_api_hash, receive_updates=False, catch_up=False,
                          flood_sleep_threshold=FLOOD_SLEEP)


async def members(cfg: Config, chat: int, cap: int) -> Roster | None:
    """The people in a group now by Telegram's own list (Bot API chat id: a supergroup -100<id>, a basic group -<id>),
    at most `cap` of them, read no further. None: no list (off, no right to see the members, a FloodWait, a timeout).
    One read at a time a process (they share the connection), each bounded by TIMEOUT."""
    global _client, _loop, _lock, _down_until
    t = time.monotonic()
    for k in [k for k, (at, _) in _memo.items() if t - at >= KEEP]:
        del _memo[k]
    if chat in _memo:
        return _memo[chat][1]
    if not (cfg.tg_api_id.isdigit() and cfg.tg_api_hash):
        _off("no TG_API_ID / TG_API_HASH")
        return None
    try:
        from telethon.errors import AuthKeyError, AuthKeyNotFound, FloodWaitError, UnauthorizedError
    except ImportError:
        _off("telethon is not installed")
        return None
    loop = asyncio.get_running_loop()
    if _loop is not loop:  # one client per event loop (the bot's one); a new loop (tests) starts afresh
        _client, _loop, _lock = None, loop, asyncio.Lock()
    got = None
    async with _lock:
        if time.monotonic() < _down_until:
            return None
        try:
            got = await asyncio.wait_for(_session(cfg, chat, cap), TIMEOUT)
        except FloodWaitError as exc:  # longer than FLOOD_SLEEP: no list until Telegram's wait ends
            _down_until = time.monotonic() + exc.seconds
            log.warning("mtbot: FloodWait %d s, /all without the member list", exc.seconds)
        # refused, revoked, duplicated (RPC errors), or a key the server no longer knows (AuthKeyNotFound, raised by the
        # connection itself, not an RPCError): a fresh sign-in after RETRY
        except (UnauthorizedError, AuthKeyError, AuthKeyNotFound) as exc:
            _down_until = time.monotonic() + RETRY
            log.warning("mtbot: session dropped (%s)", type(exc).__name__)  # never the token
            _forget(cfg)  # the next try signs in afresh, not with the dead key
            await close()
        except Exception as exc:  # noqa: BLE001 - hidden members, kicked meanwhile, a timeout, the network: no list
            log.warning("mtbot: members: %s", type(exc).__name__)
        finally:
            await _hang_up()
    if len(_memo) >= MEMO_MAX:
        _memo.clear()
    _memo[chat] = (time.monotonic(), got)
    return got


async def _session(cfg: Config, chat: int, cap: int) -> Roster:
    return await _read(await _connected(cfg), chat, cap)


async def _connected(cfg: Config):
    global _client
    if _client is None:
        _client = _new_client(cfg)
    await _client.connect()
    if not await _client.is_user_authorized():
        await _client.sign_in(bot_token=cfg.bot_token)
        _save(cfg, _client.session.save())
        log.warning("mtbot: signed in as the bot")
    return _client


async def comment_media(cfg: Config, comments: dict[int, tuple[int, int]], channel_name: str | None, max_bytes: int) -> dict[int, tuple[str, bytes | None]] | None:
    """What these messages hold (tgc_photos.KINDS) and its picture, by exact admitted message and sender, using the bot session."""
    global _client, _loop, _lock, _down_until, _photos_until, _photos_failed
    from telethon import utils
    from telethon.errors import FloodWaitError
    from telethon.tl.functions.channels import GetFullChannelRequest
    from telethon.tl.types import PhotoSize, PhotoSizeProgressive

    loop = asyncio.get_running_loop()
    if _loop is not loop:
        _client, _loop, _lock = None, loop, asyncio.Lock()
    async with _lock:
        if time.monotonic() < max(_down_until, _photos_until):
            return None
        _photos_until = time.monotonic() + min(RETRY * 2 ** _photos_failed, 86400)  # until this round proves itself
        _photos_failed += 1
        try:
            async with asyncio.timeout(TIMEOUT):
                client = await _connected(cfg)
                try:
                    chat = await client.get_input_entity(cfg.tgc_chat)
                except ValueError:
                    channel = await client.get_input_entity(channel_name or cfg.forum_channel)
                    if utils.get_peer_id(channel) != cfg.forum_channel:
                        return None
                    full = await client(GetFullChannelRequest(channel))
                    chat = next((c for c in full.chats if utils.get_peer_id(c) == cfg.tgc_chat), None)
                    if chat is None:
                        return None
                messages = await client.get_messages(chat, ids=list(comments))
                found = {}
                for m in messages:
                    if not m or m.chat_id != cfg.tgc_chat or m.id not in comments or m.sender_id != comments[m.id][1]:
                        continue
                    kind = next((k for k, has in (("photo", m.photo), ("sticker", m.sticker), ("gif", m.gif), ("round", m.video_note), ("video", m.video),
                                                  ("voice", m.voice), ("audio", m.audio), ("file", m.document)) if has), None)
                    if not kind:
                        continue
                    if kind == "sticker" and m.file.mime_type in ("image/webp", "video/webm") and (m.file.size or 0) <= max_bytes:
                        found[m.id] = kind, await client.download_media(m, bytes)
                        continue
                    sizes = [(s.size if isinstance(s, PhotoSize) else max(s.sizes, default=0), s)
                             for s in (m.photo.sizes if m.photo else m.document.thumbs or ()) if isinstance(s, (PhotoSize, PhotoSizeProgressive))]
                    best = max(((n, s) for n, s in sizes if 0 < n <= max_bytes), key=lambda pair: pair[0], default=None)
                    data = await client.download_media(m, bytes, thumb=best[1].type) if best else None
                    found[m.id] = kind, data if data and len(data) <= max_bytes else None
                _photos_until, _photos_failed = 0.0, 0
                return found
        except FloodWaitError as exc:
            _down_until = time.monotonic() + exc.seconds
        except Exception as exc:  # noqa: BLE001
            log.warning("mtbot: forum photo lookup: %s", type(exc).__name__)
        finally:
            await _hang_up()
    return None


async def _read(client, chat: int, cap: int) -> Roster:
    from telethon import utils
    from telethon.tl.functions.channels import GetFullChannelRequest
    from telethon.tl.types import PeerChannel
    pid, kind = utils.resolve_id(chat)
    ent = await client.get_input_entity(kind(pid))
    hidden = kind is PeerChannel and bool((await client(GetFullChannelRequest(ent))).full_chat.participants_hidden)
    ids, skip = [], set()
    async for u in client.iter_participants(ent, limit=cap):
        if u.bot or u.deleted:
            skip.add(u.id)
        else:
            ids.append(u.id)
    return Roster(ids, hidden, skip)


async def _hang_up() -> None:
    """Disconnected between reads (the session stays signed in, in memory and in its file)."""
    if _client is not None:
        try:
            await _client.disconnect()
        except Exception:  # noqa: BLE001
            pass


async def close() -> None:
    """The bot's shutdown, or a dead session: disconnected and forgotten here (the file stays: members() drops it on a dead one)."""
    global _client
    await _hang_up()
    _client = None
