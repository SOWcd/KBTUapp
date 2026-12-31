"""A picture sent to the bot: "is this your timetable?", with an explicit receipt choice when a paid seat waits.
The tap on Yes is the student's own consent (logic/timetable_photo.py PHOTO_YES) to reading only this picture. The picture is fetched from Telegram into memory at the tap, beside
the bot's loop; what was read waits in the app, and the answer's button opens it there to check and save."""
from __future__ import annotations

import asyncio
import contextlib
import logging

import httpx

from . import db, logic, media, texts, tgc
from .bot import _answer, _student, _tg
from .bot_dm import _file, _reply
from .config import Config
from .logic import ApiError, timetable_photo

log = logging.getLogger("kbtu.bot")

_reading: set[tuple[int, int]] = set()  # the questions being answered now (chat, message id): a second tap reads nothing twice


def _image(msg: dict) -> dict | None:
    f = _file(msg)
    return None if f and f is msg.get("document") and f.get("mime_type") == "application/pdf" else f


def ask(msg: dict, lang: str) -> dict:
    """Consent covers only the replied-to picture, even if it belongs to an album."""
    return {**_question(msg["chat"]["id"], lang), "reply_parameters": {"message_id": msg["message_id"]}}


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
    if (chat, mid) in _reading:
        await _tg(cfg, http, "answerCallbackQuery", {"callback_query_id": cq["id"]})
        return
    _reading.add((chat, mid))
    try:
        if not u:
            raise ApiError("need_student")
        rid = await asyncio.to_thread(timetable_photo.claim_agreed, con, u["id"], chat)
        await _tg(cfg, http, "answerCallbackQuery", {"callback_query_id": cq["id"], "text": texts.bot_message(lang, "sched_pic_reading")[0]})
    except ApiError as exc:  # not signed in, not on the policy in force, or the allowance is spent
        _reading.discard((chat, mid))
        await _tg(cfg, http, "answerCallbackQuery", {"callback_query_id": cq["id"]})
        body = (_reply(chat, texts.bot_message(lang, "sched_pic_limit")[0]) if exc.code == "rate_limited"
                else _reply(chat, *texts.bot_message(lang, "sched_signin"), "", cfg))
        await _answer(cfg, http, {**body, "message_id": mid})
        return
    except BaseException:
        _reading.discard((chat, mid))
        raise
    files = [first]
    tgc.spawn(_read(cfg, http, chat, mid, u["id"], lang, files, rid=rid), f"timetable:{chat}")


async def _read(cfg: Config, http: httpx.AsyncClient, chat: int, mid: int, uid: int, lang: str, files: list[dict], *, rid: int | None = None) -> None:
    said: list[str] = []
    try:
        with contextlib.closing(db.connect(cfg.db_path)) as con:
            for f in files:
                try:
                    if rid is None:
                        rid = await asyncio.to_thread(timetable_photo._claim, con, uid, chat)
                    said.append(await timetable_photo.read(cfg, http, con, uid, await _fetch(cfg, http, f), chat, rid=rid))
                except ApiError as exc:
                    said.append({"rate_limited": "limit", "forbidden": "gone"}.get(exc.code, "fail"))
                    if exc.code in ("rate_limited", "forbidden"):  # the day's cap, or the yes, the account or its Telegram gone meanwhile
                        break
                finally:
                    rid = None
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
        r.raise_for_status()
        data = bytearray()
        async with http.stream("GET", f"https://api.telegram.org/file/bot{cfg.bot_token}/{r.json()['result']['file_path']}") as got:
            got.raise_for_status()
            async for chunk in got.aiter_bytes(64 * 1024):
                if len(data) + len(chunk) > media.MAX_BYTES:
                    raise ApiError("bad_input", "too_big")
                data.extend(chunk)
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        log.warning("timetable picture: %s", type(exc).__name__)  # never the address: it has the bot's token
        raise ApiError("unavailable") from None
    return bytes(data)
