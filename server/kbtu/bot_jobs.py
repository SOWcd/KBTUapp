"""The bot's loops beside the ears and the postman (bot._lead starts them under the bot's lock): the chat sync, event
videos, translations and the directory's sorting, the channel mirror; and the "/" menu set at each start."""
from __future__ import annotations

import asyncio
import functools
import logging
import time
from pathlib import Path

import anyio.to_thread
import httpx

from . import ai, bot, db, llm, logic, mtbot, texts, userbot, video, media
from .config import Config

log = logging.getLogger("kbtu.bot")

AI_GAP = 10                 # seconds between translations (ai.py): a backlog drains without a burst


async def _chat_sync(cfg: Config, http: httpx.AsyncClient) -> None:
    """Clubs mirrored from their chats (CHAT_SYNC, logic/chatsync.py): the sweeps, a step at a time at about 4 calls a
    second; a 429 waits as told. Never inside a request or the postman."""
    bot_id, call = int(cfg.bot_token.split(":")[0]), functools.partial(bot._call, cfg, http)
    con = db.connect(cfg.db_path)
    while True:
        try:
            if (chat := logic.chatsync.to_list(con)) and (found := await mtbot.members(cfg, chat, 5000)):
                logic.chatsync.listed(con, chat, found.ids)
            if not await logic.chatsync.ask_step(con, call) and not await logic.chatsync.step(con, call, bot_id) \
                    and not await logic.chatauto.daily(con, call, bot_id, cfg.tgc_chat):
                await asyncio.sleep(30)
        except Exception:  # noqa: BLE001 - the loop must outlive one bad round
            log.exception("chat sync")
            await asyncio.sleep(30)


async def _videos(cfg: Config) -> None:
    """Event videos (video.py), one at a time in this one process: whatever was being compressed when the last postman
    died starts over. Videos no event holds leave the disk a day after their upload."""
    con = db.connect(cfg.db_path)  # one thread at a time uses it (check_same_thread=False), as in send_due
    root = Path(cfg.db_path).resolve().parent
    swept, reset = 0.0, False
    while True:
        try:
            if not reset:  # inside the guard: a busy database at start is tried again, not the loop's end
                await anyio.to_thread.run_sync(con.execute, "UPDATE videos SET status = 'queued' WHERE status = 'working'")
                reset = True
            if time.monotonic() - swept > 600:
                swept = time.monotonic()
                old = await anyio.to_thread.run_sync(logic.stale_videos, con, root / "uploads")
                for vid, _ in old:
                    for name in (str(vid), f"{vid}.out.mp4"):  # the second: an encode the process died in
                        (root / "uploads" / name).unlink(missing_ok=True)
                media.drop(root / "media", [path for _, path in old])
            x = await anyio.to_thread.run_sync(logic.next_video, con)
            if not x:
                await asyncio.sleep(3)
                continue
            src = root / "uploads" / str(x["id"])
            try:
                done = await video.compress(src, root / "media", bool(x["wide"]))
                await anyio.to_thread.run_sync(logic.video_done, con, x["id"], done)
            except (video.BadVideo, OSError) as exc:
                log.warning("video %d: %s", x["id"], str(exc)[-200:])
                await anyio.to_thread.run_sync(logic.video_done, con, x["id"], None, "too_long" if str(exc) == "too_long" else "not_a_video")
            src.unlink(missing_ok=True)
        except Exception:  # noqa: BLE001 - the loop must outlive one bad video
            log.exception("videos")
            await asyncio.sleep(30)


async def _translator(cfg: Config) -> None:
    """Event and club texts into the other two languages (ai.py), one every few seconds, on the AI chain (llm.py); off
    without any of its keys. Every link resting: back in a few minutes."""
    on = llm.available(cfg)
    log.warning("ai translation: %s", "on" if on else "off (no AI keys)")
    try:  # never let the translator take the postman down with it (asyncio.gather)
        con = db.connect(cfg.db_path)
        logic.ai_note(con, on=on)
    except Exception:  # noqa: BLE001
        log.exception("translator start")
        return
    if not on:
        return
    async with httpx.AsyncClient(timeout=120) as http:
        while True:
            try:
                job = logic.ai_next(con)
                if not job:
                    await sort_chat(cfg, http, con)  # nothing to translate: a directory chat into its section
                else:
                    kind, rid, was = job
                    try:
                        src, tr = await ai.translate(cfg, http, was, logic.AI_LIMIT[kind], con)
                        logic.ai_save(con, kind, rid, was, src, tr)
                    except ai.Busy as exc:
                        logic.ai_note(con, error=f"busy: {exc}")
                        await asyncio.sleep(300)
                    except ai.Failed as exc:
                        log.warning("ai %s %d: %s", kind, rid, exc)
                        logic.ai_failed(con, kind, rid, str(exc))
                    except Exception as exc:  # noqa: BLE001 - a surprise counts a try, so one row never blocks the rest
                        log.exception("ai %s %d", kind, rid)
                        logic.ai_failed(con, kind, rid, type(exc).__name__)
                await asyncio.sleep(AI_GAP)
            except Exception:  # noqa: BLE001 - the loop must outlive one bad answer
                log.exception("translator")
                await asyncio.sleep(30)


async def sort_chat(cfg: Config, http: httpx.AsyncClient, con) -> bool:
    """One directory chat into its section by the AI (ai.chat_section: its public title and description), applied at
    once; no answer: it stays unsorted and is asked about again in an hour (logic.sort_next). False: none waiting."""
    c = logic.sort_next(con)
    if not c:
        return False
    if section := await ai.chat_section(cfg, http, c["title"], c["about"], con):
        logic.sort_save(con, c["id"], section)
    return True


async def _userbot(cfg: Config) -> None:
    """The channel mirror (userbot.py); never takes the postman down with it (asyncio.gather)."""
    try:
        await userbot.run(cfg)
    except Exception:  # noqa: BLE001
        log.exception("userbot")


async def _commands(cfg: Config, http: httpx.AsyncClient) -> None:
    """Telegram's "/" menu, set at each start (cheap, idempotent): English is the default, ru and kk by the user's language."""
    for scope, by_lang in texts.COMMANDS.items():
        for lang, cmds in by_lang.items():
            try:
                await bot._tg(cfg, http, "setMyCommands", {
                    "scope": {"type": scope}, **({} if lang == "en" else {"language_code": lang}),
                    "commands": [{"command": c, "description": d} for c, d in cmds]})
            except httpx.HTTPError:
                log.warning("setMyCommands failed")  # the menu waits for the next start; the bot works without it
    # "add to group as admin" opens with every right on: a link's admin= can't turn on tags or join requests on iOS
    rights = {f"can_{r}": True for r in ("manage_chat", "delete_messages", "manage_video_chats", "restrict_members",
              "promote_members", "change_info", "invite_users", "post_stories", "edit_stories", "delete_stories",
              "pin_messages", "manage_topics", "manage_tags")}
    try:
        res = await bot._tg(cfg, http, "setMyDefaultAdministratorRights", {"rights": {"is_anonymous": False, **rights}})
        log.warning("default admin rights: %s", res.text[:200])
    except httpx.HTTPError:
        log.warning("setMyDefaultAdministratorRights failed")
