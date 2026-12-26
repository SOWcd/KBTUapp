"""A picture sent to the bot that no paid seat waits for: "is this your timetable?", and the tap on Yes is the student's own
yes (logic/timetable_photo.py PHOTO_YES) to reading it. The picture is fetched from Telegram into memory at the tap, beside
the bot's loop; what was read waits in the app, and the answer's button opens it there to check and save."""
from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections import OrderedDict

import httpx

from . import db, logic, media, texts, tgc
from .bot import _answer, _student, _tg
from .bot_dm import _file, _reply
from .config import Config
from .logic import ApiError, timetable_photo

log = logging.getLogger("kbtu.bot")

ALBUM_FOR = 900  # seconds an album's other pictures wait for the tap
ALBUM_MOST = 10  # Telegram's own
# (chat, media_group_id): when it came and its files; Telegram sends an album as separate messages.
# shortcut: in memory: a restart before the tap leaves the one picture the question answers; a table if that is ever seen
_albums: OrderedDict[tuple[int, str], tuple[float, list[dict]]] = OrderedDict()
_reading: set[tuple[int, int]] = set()  # the questions being answered now (chat, message id): a second tap reads nothing twice


def _image(msg: dict) -> dict | None:
    f = _file(msg)
    return None if f and f is msg.get("document") and f.get("mime_type") == "application/pdf" else f


def in_album(msg: dict) -> bool:
    """One more picture of an album already asked about: kept with it, no second question."""
    got = _albums.get((msg["chat"]["id"], str(msg.get("media_group_id"))))
    f = _image(msg)
    if not got or not f or time.monotonic() - got[0] > ALBUM_FOR:
        return False
    if len(got[1]) < ALBUM_MOST:
        got[1].append(f)
    return True


def ask(msg: dict, lang: str) -> dict:
    """The question under the picture's own message, so the tap finds the file there."""
    chat = msg["chat"]["id"]
    if gid := msg.get("media_group_id"):
        while _albums and (len(_albums) >= 500 or time.monotonic() - next(iter(_albums.values()))[0] > ALBUM_FOR):
            _albums.popitem(last=False)
        _albums[(chat, str(gid))] = (time.monotonic(), [_image(msg)])
    return {**_question(chat, lang), "reply_parameters": {"message_id": msg["message_id"]}}


def _question(chat: int, lang: str) -> dict:
    text, button = texts.bot_message(lang, "sched_pic_ask")
    return _reply(chat, text, keys=[[{"text": button, "callback_data": "tp:" + timetable_photo.PHOTO_YES}]])


async def tap(cfg: Config, http: httpx.AsyncClient, con, cq: dict) -> None:
    """Yes: kept as the student's own, then the pictures are read beside the bot's loop. The question and its button stay
    until the answer takes their place: a reading cut by a restart is tapped again."""
    msg = cq.get("message") or {}
    orig, chat, mid = msg.get("reply_to_message") or {}, (msg.get("chat") or {}).get("id"), msg.get("message_id")
    u = _student(con, chat)
    lang = u["lang"] if u else str((cq.get("from") or {}).get("language_code") or "")[:2]
    first = _image(orig)
    if not timetable_photo.on(cfg) or not first or not mid or (msg.get("chat") or {}).get("type") != "private":
        await _tg(cfg, http, "answerCallbackQuery", {"callback_query_id": cq["id"]})
        return
    if cq.get("data") != "tp:" + timetable_photo.PHOTO_YES:  # asked in words since changed: a yes to those is none to these
        await _tg(cfg, http, "answerCallbackQuery", {"callback_query_id": cq["id"]})
        await _answer(cfg, http, {**_question(chat, lang), "message_id": mid})
        return
    await _tg(cfg, http, "answerCallbackQuery", {"callback_query_id": cq["id"], "text": texts.bot_message(lang, "sched_pic_reading")[0]})
    if (chat, mid) in _reading:
        return
    try:
        if not u:
            raise ApiError("need_student")
        await asyncio.to_thread(timetable_photo.agree, con, u["id"], timetable_photo.PHOTO_YES)
    except ApiError:  # not signed in, or not on the policy in force: the app asks for both
        await _answer(cfg, http, {**_reply(chat, *texts.bot_message(lang, "sched_signin"), "", cfg), "message_id": mid})
        return
    at, files = _albums.get((chat, str(orig.get("media_group_id"))), (0.0, []))
    files = list(files) if files and time.monotonic() - at <= ALBUM_FOR else [first]
    _reading.add((chat, mid))
    tgc.spawn(_read(cfg, http, chat, mid, u["id"], lang, files), f"timetable:{chat}")


async def _read(cfg: Config, http: httpx.AsyncClient, chat: int, mid: int, uid: int, lang: str, files: list[dict]) -> None:
    said: list[str] = []
    try:
        with contextlib.closing(db.connect(cfg.db_path)) as con:
            for f in files:
                try:
                    said.append(await timetable_photo.read(cfg, http, con, uid, await _fetch(cfg, http, f), chat))
                except ApiError as exc:
                    said.append({"rate_limited": "limit", "forbidden": "gone"}.get(exc.code, "fail"))
                    if exc.code in ("rate_limited", "forbidden"):  # the day's cap, or the yes, the account or its Telegram gone meanwhile
                        break
            n, ok = 0, said.count("ok")
            if ok:
                n = len((await asyncio.to_thread(timetable_photo.draft, con, cfg, logic.Viewer(uid, "user", True)))["classes"])
        if ok:
            text, button = texts.bot_message(lang, "sched_pic_ok" if ok == len(files) else "sched_pic_part", n=n, k=ok, m=len(files))
            body = _reply(chat, text, button, "schedcheck", cfg)
        elif "gone" in said:
            body = _reply(chat, *texts.bot_message(lang, "sched_signin"), "", cfg)
        else:
            kind = next(k for w, k in (("other", "sched_other"), ("limit", "sched_pic_limit"), ("fail", "sched_pic_fail"), ("not", "sched_pic_not")) if w in said)
            body = _reply(chat, texts.bot_message(lang, kind)[0])
    except Exception as exc:  # noqa: BLE001 - the student always hears; the type only, never what was read
        log.warning("timetable picture: %s", type(exc).__name__)
        body = _reply(chat, texts.bot_message(lang, "sched_pic_fail")[0])
    finally:
        _reading.discard((chat, mid))
    await _answer(cfg, http, {"reply_markup": {"inline_keyboard": []}, **body, "message_id": mid})


async def _fetch(cfg: Config, http: httpx.AsyncClient, f: dict) -> bytes:
    """The picture from Telegram, into memory alone."""
    if int(f.get("file_size") or 0) > media.MAX_BYTES:
        raise ApiError("bad_input", "too_big")
    try:
        r = await http.get(f"https://api.telegram.org/bot{cfg.bot_token}/getFile", params={"file_id": f.get("file_id")})
        got = await http.get(f"https://api.telegram.org/file/bot{cfg.bot_token}/{r.json()['result']['file_path']}")
        got.raise_for_status()
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        log.warning("timetable picture: %s", type(exc).__name__)  # never the address: it has the bot's token
        raise ApiError("unavailable") from None
    return got.content
