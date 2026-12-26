"""The birthday greetings' way to the chats (logic/bday.py has the rules): a loop of its own in the one process that
holds the bot's lock. Telegram is asked first (the chat's size, is each person still in it), then `claim` checks
everything again and writes the sent row, then the message goes, once: an answer that got lost is never tried again."""
from __future__ import annotations

import html
import logging

import httpx

from . import db, texts
from .bot import _call, _nap, _stopping, _tg
from .config import Config
from .logic import bday
from .logic.chatsync import in_chat

log = logging.getLogger("kbtu.bot")

ROUND = 60      # seconds between rounds
AGAIN = 10      # rounds before a chat where nobody could be named is asked about again


def _body(cfg: Config, post: dict) -> dict:
    """The fixed template and KBTU names, plain text without mentions; one button into the app."""
    text, button = texts.bday_chat(post["lang"], "week" if post["big"] else "day", ", ".join(html.escape(n) for n in post["names"]))
    return {"chat_id": post["chat"], "text": text, "parse_mode": "HTML", "link_preview_options": {"is_disabled": True},
            "reply_markup": {"inline_keyboard": [[{"text": button, "url": f"https://t.me/{cfg.bot_username}?startapp=bd_{post['key']}"}]]}}


async def _inside(cfg: Config, http: httpx.AsyncClient, chat: int, people: list[int]) -> tuple[int, set[int]] | None:
    """The chat's size and which of these people are in it, as Telegram says now; None: it did not answer, later then."""
    r = await _call(cfg, http, "getChatMemberCount", {"chat_id": chat})
    if not r or not r.get("ok"):
        return None
    found = set()
    for tg in people:
        m = await _call(cfg, http, "getChatMember", {"chat_id": chat, "user_id": tg})
        if m is None:
            return None
        if m.get("ok") and in_chat(m.get("result") or {}):  # any refusal: not known to be there, so not named
            found.add(tg)
    return int(r["result"]), found


async def _greet(cfg: Config, http: httpx.AsyncClient, con, chat: int, people: list[int]) -> int:
    """Rounds before this chat is looked at again; 0: it needs nothing more today."""
    if not (now := await _inside(cfg, http, chat, people)) or not (post := bday.claim(con, chat, *now)):
        return AGAIN
    try:
        r = await _tg(cfg, http, "sendMessage", _body(cfg, post))
        answer = r.json()
    except (httpx.HTTPError, ValueError) as exc:  # it may have arrived: never again
        log.warning("birthday greeting: %s", type(exc).__name__)
        return 0
    if r.status_code == 429:
        bday.refused(con, post["id"])
        return 1 + int((answer.get("parameters") or {}).get("retry_after", 0)) // ROUND
    if answer.get("ok"):
        bday.sent(con, post["id"], answer["result"]["message_id"])
    else:
        log.warning("birthday greeting: %s", str(answer.get("description"))[:120])
    return 0


async def _redo(cfg: Config, http: httpx.AsyncClient, con) -> None:
    """A name taken back leaves the greeting; the last one takes the message with it."""
    for post in bday.redo(con):
        at = {"chat_id": post["chat"], "message_id": post["message"]}
        if post["names"]:
            r = await _call(cfg, http, "editMessageText", _body(cfg, post) | at)
        else:
            r = await _call(cfg, http, "deleteMessage", at)
            if r and not r.get("ok"):  # too old to delete: the words go
                r = await _call(cfg, http, "editMessageText", at | {"text": texts.bday_chat(post["lang"], "gone", "")[0]})
        if r and not r.get("ok"):
            log.warning("birthday greeting's edit: %s", str(r.get("description"))[:120])
        if r and r.get("error_code", 0) < 500:  # Telegram's own trouble: next round again
            bday.redone(con, post)


async def step(cfg: Config, http: httpx.AsyncClient, con, waits: dict[int, int]) -> None:
    """One round. waits: chat -> rounds until it is asked about again."""
    await _redo(cfg, http, con)
    if not bday.on(con):
        return
    bday.disown(con)
    bday.open_today(con)
    bday.evening(con)
    for chat, people in bday.due(con):
        if _stopping():  # a greeting started now might lose its answer; the next process sends it
            return
        if waits.get(chat, 0) > 0:
            waits[chat] -= 1
        elif n := await _greet(cfg, http, con, chat, people):
            waits[chat] = n


async def run(cfg: Config, http: httpx.AsyncClient) -> None:
    """Ends by itself at stop(), after the message it is sending (bot._wind_down): a cut one's number would be lost, and
    with it the way to take a name out."""
    con, waits = db.connect(cfg.db_path), {}
    while not _stopping():
        try:
            await step(cfg, http, con, waits)
        except Exception:  # noqa: BLE001 - the loop must outlive one bad round
            log.exception("birthday greetings")
        await _nap(ROUND)
