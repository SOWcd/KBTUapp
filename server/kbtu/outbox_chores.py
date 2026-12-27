"""Maintenance and scheduled jobs that run before the outbox queue is drained."""
from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from pathlib import Path

import anyio.to_thread
import httpx

from . import akosend, bookings, db, instagram, logic, restore, texts, tgc, tiktokfeed, youtube
from .bot import _tg
from .chores import _chores, _userpics, offsite_round, post_channel, purge_cdn, refresh_chats
from .config import Config
from .logic import now, rows

log = logging.getLogger("kbtu.bot")


async def _withdrawn_offers(cfg: Config, http: httpx.AsyncClient, con) -> None:
    """Replace a withdrawn study offer's Telegram card and remove its buttons."""
    for c in rows(con, """SELECT c.id, c.offer_message, u.tg_id, u.lang FROM contacts c JOIN users u ON u.id = c.to_id
            WHERE c.withdrawn_at IS NOT NULL AND c.offer_message IS NOT NULL ORDER BY c.id LIMIT 50"""):
        target = json.loads(c["offer_message"])
        if target["chat_id"] == c["tg_id"]:
            try:
                r = await _tg(cfg, http, "editMessageText", {**target, "parse_mode": "HTML",
                              "text": texts.bot_message(c["lang"], "contact_withdrawn")[0], "reply_markup": {"inline_keyboard": []}})
                if r.status_code == 429 or r.status_code >= 500:
                    return  # try again next round
            except (httpx.HTTPError, ValueError):
                return
        con.execute("UPDATE contacts SET offer_message = NULL WHERE id = ? AND offer_message = ?", (c["id"], c["offer_message"]))


async def _chore(name: str, aw: Awaitable | Callable[[], None]) -> None:
    """One of the round's chores (a coroutine, or a quick call on the loop): its failure (Telegram slow, a bug on one
    row) is logged, never the queue's: the messages below still go this round."""
    try:
        await aw if isinstance(aw, Awaitable) else aw()
    except Exception:  # noqa: BLE001
        log.exception("postman chore %s", name)


async def _turn(con, key: str, slot: int) -> bool:
    """A periodic chore's turn (logic._once): a busy database skips the turn, never the queue."""
    try:
        return await anyio.to_thread.run_sync(logic._once, con, key, str(slot))
    except Exception:  # noqa: BLE001
        log.exception("postman chore %s", key)
        return False


async def forum(cfg: Config, http: httpx.AsyncClient, con) -> None:
    if cfg.enable_forum:
        await _chore("tgc", tgc.tick(cfg, http, con))  # the forum channel's comments: strangers' texts after the hour, deletions, unbans
        await _chore("tgc posts", tgc.post_tick(cfg, http, con))  # the forum channel's posts: taken down, then the new ones published


async def run(cfg: Config, http: httpx.AsyncClient, con) -> None:
    await anyio.to_thread.run_sync(restore.before_chores, con)
    await _chore("chores", anyio.to_thread.run_sync(_chores, cfg, con))
    await _chore("restored", anyio.to_thread.run_sync(restore.hold, cfg, con))  # before anything sends
    await _chore("recap", anyio.to_thread.run_sync(logic.recap.sweep, Path(cfg.db_path).resolve().parent / "recap"))  # shared pictures past their ten minutes
    await _chore("cdn", purge_cdn(con))  # hidden pictures out of Cloudflare's cache
    await _chore("offsite", lambda: offsite_round(cfg, con))  # and that copy, encrypted, to R2 (Sundays the media too)
    if not db.room(cfg.db_path):
        log.error("the disk is full: nothing is sent until there is room")
        return
    if restore.pending(con):
        return  # hold failed (logged): tried again next round
    if logic.stars.due(con) and await _turn(con, "stars_again", now() // 60):
        await _chore("stars", logic.stars.again(cfg, http, con))
    await _chore("channel", post_channel(cfg, http, con))  # public events to @KBTUevents, edits and cancels too
    if cfg.enable_forum:
        await forum(cfg, http, con)
        await _chore("offers", _withdrawn_offers(cfg, http, con))
    else:
        await _chore("tgc photos", lambda: tgc.drop_post_photos(cfg, con))  # orphaned files on the normal retention schedule
    await _chore("ako", akosend.tick(cfg, http, con))  # applicants' interview reminders (AKO_REMIND), once a minute
    await _chore("important", anyio.to_thread.run_sync(logic.newsfeed.remind, con))  # the day before an important post's last one (IMPORTANT_NEWS)
    await _chore("userpics", _userpics(cfg, http, con))  # Telegram photos copied to /media: t.me takes ~1 s on every open
    if await _turn(con, "slots_10m", now() // 600):
        await _chore("slots", anyio.to_thread.run_sync(bookings.sweep, con))  # past appointments' reminders
    if await _turn(con, "yt_hour", now() // 3600):
        await _chore("youtube", youtube.sweep(cfg, http, con))  # hourly: the clubs' YouTube channels' new videos as their posts
    if cfg.tiktok and await _turn(con, "tt_hour", now() // 3600):
        await _chore("tiktok", tiktokfeed.sweep(cfg, http, con))  # hourly: the clubs' TikTok profiles' new videos as their posts
    if instagram.enabled(cfg) and await _turn(con, "ig_half", now() // 1800):
        await _chore("instagram", instagram.sweep(cfg, http, con))  # every half hour: the clubs' Instagram posts as their posts
    if await _turn(con, "chats_day", now() // 86400):
        await _chore("chats", refresh_chats(cfg, http, con))  # daily: the chats' avatars and members from their t.me pages
