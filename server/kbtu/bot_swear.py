"""The swear filter in a club's group (logic/chatmod.py switches it on, swear.py finds the words; bot_ears.hear hands each
new or edited group message here): the message deleted, a template warning naming nobody, the third muted for an hour."""
from __future__ import annotations

import asyncio
import logging
import time

import httpx

from . import db, logic, swear, texts, tgc
from .bot import FRESH, _call, _nap
from .config import Config

log = logging.getLogger("kbtu.bot")

SWEAR_CAP = 1               # a person's swear warnings a minute in a chat; past it (a flood) their messages only go
SWEAR_CHAT_CAP = 10         # a chat's warnings a minute: a group takes about 20 messages a minute, the bot keeps its voice
WARN_FOR = 60               # a swear warning stays this long, then the bot removes it
# ponytail: per worker (the bot polls in one) and its keys never pruned (a few bytes a swearer); a table if that changes
_swore: dict[tuple[int, int], list[float]] = {}  # (chat, person; 0: the chat) -> this minute's warnings


def _swear_hit(con, msg: dict) -> tuple[int, str] | None:
    """Shared by moderation and early video dispatch so a filtered link gets no reply."""
    chat, sender = msg.get("chat") or {}, msg.get("from") or {}
    if chat.get("type") not in ("group", "supergroup") or not sender.get("id") or sender.get("is_bot") or msg.get("sender_chat") \
            or time.time() - int(msg.get("edit_date") or msg.get("date") or 0) > FRESH or not logic.chatmod.chat_on(con, chat["id"]):
        return None
    poll = msg.get("poll") or {}
    text = _own_words(msg.get("text") or "", msg.get("entities")) + "\n" + _own_words(msg.get("caption") or "", msg.get("caption_entities")) \
        + "\n" + "\n".join([poll.get("question") or "", *((o.get("text") or "") for o in poll.get("options") or ())])
    # the cached list may be 30 s behind a switch turned off in another worker: a hit asks the database itself
    if (stem := swear.find(text)) and (cid := logic.chatmod.on_now(con, chat["id"])):
        return cid, stem
    return None


async def _swear(cfg: Config, http: httpx.AsyncClient, con, msg: dict) -> bool:
    if not (hit := _swear_hit(con, msg)):
        return False
    cid, stem = hit
    chat, sender = msg["chat"], msg["from"]
    lang = sender.get("language_code")
    topic = msg.get("message_thread_id") if msg.get("is_topic_message") else None  # a forum's topic (General: none; a reply's thread isn't one)
    tgc.spawn(_swear_act(cfg, http, chat["id"], cid, msg["message_id"], sender["id"], stem, lang if lang in ("kk", "en") else "ru", topic),
              f"swear:{chat['id']}")
    return True


def _own_words(text: str, entities: list | None) -> str:
    """The text without its mentions, links and emails: someone named "a swear word" (a first name, a username) must not
    get whoever mentions them deleted and muted. Entities count UTF-16 units."""
    b = text.encode("utf-16-le")
    for e in sorted(entities or (), key=lambda e: -int(e.get("offset", 0))):
        if e.get("type") in ("mention", "text_mention", "url", "email"):
            o, n = 2 * int(e.get("offset", 0)), 2 * int(e.get("length", 0))
            b = b[:o] + " ".encode("utf-16-le") + b[o + n:]
    return b.decode("utf-16-le", "ignore")


async def swear_rights(cfg: Config, http: httpx.AsyncClient, chat: int) -> list[str] | None:
    """The rights our bot lacks in a chat for the swear filter ("delete", "ban"); None: Telegram didn't answer."""
    r = await _call(cfg, http, "getChatMember", {"chat_id": chat, "user_id": int(cfg.bot_token.split(":")[0])}, 0)
    return logic.chatmod.missing(r["result"] or {}) if r and r.get("ok") else None


async def _swear_act(cfg: Config, http: httpx.AsyncClient, chat: int, cid: int, mid: int, tg: int, stem: str, lang: str,
                     topic: int | None = None) -> None:
    """A chat's admin: nothing (never deleted, never muted). Else delete; then, once a minute a person (SWEAR_CAP, and
    SWEAR_CHAT_CAP for the chat) the hit is recorded and a template warning naming nobody is said (in the message's
    topic), the third muted for an hour (not one already restricted: our hour's end would lift their restriction too);
    the warning goes after a minute. A refused delete or mute: the bot's rights are asked, a lacking one pauses the filter there (Studio
    says which). Logs Telegram's word only."""
    m = await _call(cfg, http, "getChatMember", {"chat_id": chat, "user_id": tg})
    if not (m and m.get("ok")) or (status := (m.get("result") or {}).get("status")) in ("creator", "administrator"):
        return
    con = db.connect(cfg.db_path)
    try:
        r = await _call(cfg, http, "deleteMessage", {"chat_id": chat, "message_id": mid})
        if not (r and r.get("ok")):  # gone already (another admin was faster), or our rights
            log.warning("swear: %s", str((r or {}).get("description"))[:120])
            if (miss := await swear_rights(cfg, http, chat)) is not None:
                logic.chatmod.rights(con, chat, miss)
            return
        t = time.monotonic()
        mine, room = (_swore.setdefault(k, []) for k in ((chat, tg), (chat, 0)))
        mine[:], room[:] = [x for x in mine if t - x < 60], [x for x in room if t - x < 60]
        if len(mine) >= SWEAR_CAP or len(room) >= SWEAR_CHAT_CAP:  # a flood: only deleted, nothing counted or said
            return
        mine.append(t)
        room.append(t)
        rid, n = logic.chatmod.hit(con, cid, tg, stem)
        kind = "warn"
        if n >= logic.chatmod.WARNS and status != "restricted":
            no = dict.fromkeys(("can_send_messages", "can_send_audios", "can_send_documents", "can_send_photos", "can_send_videos",
                                "can_send_video_notes", "can_send_voice_notes", "can_send_polls", "can_send_other_messages",
                                "can_add_web_page_previews"), False)
            x = await _call(cfg, http, "restrictChatMember", {"chat_id": chat, "user_id": tg, "permissions": no,
                                                               "until_date": int(time.time()) + logic.chatmod.MUTE})
            if x and x.get("ok"):
                logic.chatmod.muted(con, rid)
                kind = "mute"
            else:
                log.warning("swear mute: %s", str((x or {}).get("description"))[:120])
                if (miss := await swear_rights(cfg, http, chat)) is not None:
                    logic.chatmod.rights(con, chat, miss)
        sent = await _call(cfg, http, "sendMessage", {"chat_id": chat, "text": texts.swear(lang, kind),
                                                      "parse_mode": "HTML", **({"message_thread_id": topic} if topic else {})})
        if sent and sent.get("ok"):
            u = asyncio.get_running_loop().create_task(_unsay(cfg, http, chat, sent["result"]["message_id"]))
            tgc._tasks.add(u)
            u.add_done_callback(tgc._tasks.discard)
    finally:
        con.close()


async def _unsay(cfg: Config, http: httpx.AsyncClient, chat: int, mid: int) -> None:
    await _nap(WARN_FOR)  # a stop deletes it early: no process would be left to do it later
    await _call(cfg, http, "deleteMessage", {"chat_id": chat, "message_id": mid})
