"""Private chats with the bot (bot.py's ears hand each message here): /start's welcome and the chat picker, a chat link
suggested, the class timetable sent as a saved page, a Kaspi receipt (a PDF or a picture) to the sender's seat on hold,
and the taps on the buttons under the bot's messages ("Don't send these" among them)."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import re
import secrets
import time
from collections import OrderedDict
from pathlib import Path

import anyio.to_thread
import httpx

from . import db, logic, media, portal, receipt, texts
from .bot import FRESH, _answer, _bot_room, _student, _tg
from .chores import _avatar, _drop_free
from .config import Config
from .logic import notifications, now, one, rows, web_auth
from .logic.core import ApiError

log = logging.getLogger("kbtu.bot")


def _welcome(con, cfg: Config, msg: dict) -> dict | None:
    """The answer to a private message: what the app is and a button into it, in the person's language (the app's if
    they have used it, else Telegram's). /start's parameter (t.me/KBTUappBot?start=ev_5) is handed on to the app."""
    chat = msg.get("chat") or {}
    if chat.get("type") != "private" or now() - int(msg.get("date") or 0) > FRESH:
        return None
    u = one(con, "SELECT lang FROM users WHERE tg_id = ?", chat["id"])
    words = str(msg.get("text") or "").split()
    arg = words[1] if len(words) == 2 and words[0] == "/start" and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", words[1]) else ""
    if words[:1] == ["/exit"]:
        arg = "exit"
    if arg.startswith("login_"):
        sender = msg.get("from") or {}
        if sender.get("id") != chat["id"] or sender.get("is_bot"):
            return None
        ask = web_auth.bot_ask(con, arg[6:], logic.now())
        text, button = texts.bot_message(_lang(con, msg), "web_login_ask" if ask else "web_login_gone", device=ask[1] if ask else "")
        return {"chat_id": chat["id"], "text": text, "parse_mode": "HTML", "link_preview_options": {"is_disabled": True},
                **({"reply_markup": {"inline_keyboard": [[{"text": button, "callback_data": f"wl:{ask[0]}"}]]}} if ask else {})}
    if arg.startswith("ako_") and logic.ako.BOT:  # an applicant's "Remind me in Telegram" (AKO_REMIND): this chat, or why not
        lang = logic.ako.bind(con, arg, chat["id"])
        tg_lang = u["lang"] if u else str((msg.get("from") or {}).get("language_code") or "")[:2]
        return {"chat_id": chat["id"], "text": texts.bot_message(lang or tg_lang, "ako_linked" if lang else "ako_gone")[0], "parse_mode": "HTML"}
    if arg.startswith("sh_"):  # a share card made outside the Mini App (core.share_hold)
        return _share_start(cfg, con, chat["id"], arg[3:], u["lang"] if u else str((msg.get("from") or {}).get("language_code") or "")[:2])
    if [w.split("@")[0] for w in words[:1]] == ["/chat"] or arg == "chat":  # "Suggest a chat" uses Telegram's own chat picker.
        return _chat_picker(con, cfg, msg)
    # /exit or ?start=exit: "help me get out" as a message with its button, to forward to any chat
    text, button = texts.bot_message(u["lang"] if u else str((msg.get("from") or {}).get("language_code") or "")[:2], "exit" if arg == "exit" else "welcome")
    return {"chat_id": chat["id"], "text": text, "parse_mode": "HTML",
            "reply_markup": {"inline_keyboard": [[{"text": button, "url": f"https://t.me/{cfg.bot_username}?startapp{'=' + arg if arg else ''}"}]]}}



def _share_start(cfg: Config, con, chat_id: int, secret: str, lang: str) -> dict:
    """t.me/<bot>?start=sh_<secret>, from the app outside Telegram (a browser, the phone apps: tg.ts shareVia): the card
    as it will look, with one button that opens Telegram's chat picker and drops the same card there (inline_answer).
    Not the card's own button: the giver's tap on "Claim" would use up a one-time link."""
    card = logic.share_card(con, chat_id, secret, start=True, forum=cfg.enable_forum)
    if not card:  # another account's (a one-time right stays its maker's), or expired or opened already
        text, button = texts.bot_message(lang, "share_other" if logic.share_other(con, chat_id, secret) else "share_gone")
        return {"chat_id": chat_id, "text": text, "parse_mode": "HTML",
                "reply_markup": {"inline_keyboard": [[{"text": button, "url": f"https://t.me/{cfg.bot_username}?startapp"}]]}}
    keys = {"inline_keyboard": [[{"text": texts.pick(texts.SHARE_SEND, lang), "switch_inline_query_chosen_chat": {
        "query": f"sh_{secret}", "allow_user_chats": True, "allow_group_chats": True, "allow_channel_chats": True}}]]}
    if card["type"] == "photo":
        return {"chat_id": chat_id, "photo": card["photo_url"], "caption": card["caption"], "parse_mode": "HTML", "reply_markup": keys}
    m = card["input_message_content"]
    return {"chat_id": chat_id, "text": m["message_text"], "parse_mode": "HTML", "link_preview_options": m["link_preview_options"], "reply_markup": keys}


def _lang(con, msg: dict) -> str:
    u = one(con, "SELECT lang FROM users WHERE tg_id = ?", (msg.get("chat") or {}).get("id"))
    return u["lang"] if u else str((msg.get("from") or {}).get("language_code") or "")[:2]


def _chat_picker(con, cfg: Config, msg: dict) -> dict:
    """Two buttons that open Telegram's own list of the student's chats: channels, groups. Any of them; a closed one then needs its invite link, since we can't make one. A student only."""
    chat, lang = msg["chat"], _lang(con, msg)
    if not _student(con, chat["id"]):
        return _reply(chat["id"], *texts.bot_message(lang, "chat_signin"), "", cfg)
    channel, group = texts.bot_message(lang, "chat_buttons")
    pick = lambda rid, label: [{"text": label, "request_chat": {"request_id": rid, "chat_is_channel": rid == 1,  # noqa: E731
                                                              "request_title": True, "request_username": True}}]
    return {"chat_id": chat["id"], "text": texts.bot_message(lang, "chat_pick")[0], "parse_mode": "HTML",
            "reply_markup": {"keyboard": [pick(1, channel), pick(2, group)], "resize_keyboard": True, "one_time_keyboard": True}}


async def _tg_chat(cfg: Config, http: httpx.AsyncClient | None, url: str) -> dict | None:
    """A public chat as Telegram itself sees it (getChat by its @name): type, title, description, topics. None for an
    invite link (Telegram won't say), a person or a typo, or no answer."""
    if "/+" in url or http is None:
        return None
    try:
        r = (await _tg(cfg, http, "getChat", {"chat_id": "@" + url.rsplit("/", 1)[1]})).json()
    except (httpx.HTTPError, ValueError, AttributeError):
        return None
    c = r.get("result") if isinstance(r, dict) and r.get("ok") else None
    return c if isinstance(c, dict) and c.get("type") in ("channel", "group", "supergroup") else None


async def suggest(cfg: Config, http: httpx.AsyncClient | None, con, uid: int, url: str, tg_chat: int | None = None,
                  channel: bool | None = None, gate: bool = True, *, tg_id: int | None = None) -> tuple[str, str, str]:
    """A chat suggested by a student (the bot's picker, a message to the bot, or the app's sheet): checked, looked up
    (Telegram's getChat for a public one, its t.me page for the avatar and members; a person or a bot is neither), then
    waiting for the admins. (outcome, title, kind): outcome sent, waiting, exists, org (a club's: on its page), limit,
    later (Telegram didn't answer), slow (within 10 s of the last; gate=False: the caller checked), notchat; kind
    channel, group, forum or invite (a closed chat), with the title, for sent and the known ones."""
    root, peek = Path(cfg.db_path).resolve().parent / "media", {}
    try:
        logic.suggest_check(con, uid, url, tg_chat)
        if gate and not await asyncio.to_thread(logic._once, con, f"suggest_at:{uid}", str(now() // 10)):  # one look at t.me per 10 s per student
            return "slow", "", ""
        peek = await media.chat_peek(http, url)
        if not peek["ok"]:
            return "later", "", ""
        tg = await _tg_chat(cfg, http, url)
        if peek["members"] is None and not tg:
            return "notchat", "", ""
        await _avatar(peek, root)
        if tg:
            peek |= {"title": tg.get("title") or peek.get("title"), "about": tg.get("description") or peek.get("about")}
            kind = "channel" if tg["type"] == "channel" else "forum" if tg.get("is_forum") else "group"
        else:
            kind = "channel" if (channel if channel is not None else peek.get("channel")) else "group"
        title = await asyncio.to_thread(logic.suggest_chat, con, uid, url, kind, tg_chat, peek, tg_id=tg_id)  # writes: lock waits off the loop
        _drop_free(con, root, peek.get("photo"))  # a club's row took the suggestion: it keeps its own avatar
        return "sent", title, "invite" if "/+" in url else kind
    except logic.ApiError as exc:  # caught again inside the write (two at once): the saved avatar goes if nothing shows it
        _drop_free(con, root, peek.get("photo"))
        if exc.code != "conflict":
            return "limit", "", ""
        if exc.message == "pending":
            await asyncio.to_thread(logic.chat_asked_too, con, uid, url, tg_chat, tg_id=tg_id)  # told too when it's approved
        c = logic.known_chat(con, url, tg_chat)
        return ({"pending": "waiting", "org": "org"}.get(exc.message, "exists"), c["title"] if c else "",
                ("invite" if "/+" in c["url"] else "forum" if c["forum"] else c["kind"]) if c else "")


async def _suggest(cfg: Config, http: httpx.AsyncClient, con, msg: dict) -> dict | None:
    """The chats a private message names, straight into the moderation queue: picked in the picker (chat_shared), or
    linked in a message typed or forwarded (logic.chat_links, 10 at most). One template answer naming each chat as
    Telegram calls it, never the sender's own words. Nothing joins the catalog before staff approve it, whoever sent
    it; a club's own channel is linked in Studio, not here."""
    chat = msg.get("chat") or {}
    if chat.get("type") != "private" or now() - int(msg.get("date") or 0) > FRESH:
        return None
    lang, shared = _lang(con, msg), msg.get("chat_shared") or {}
    done = lambda text: {"chat_id": chat["id"], "text": text, "parse_mode": "HTML", "reply_markup": {"remove_keyboard": True}}  # noqa: E731
    u = _student(con, chat["id"])
    if not u:
        return _reply(chat["id"], *texts.bot_message(lang, "chat_signin"), "", cfg)
    if shared and not shared.get("username"):
        return done(texts.bot_message(lang, "chat_invite")[0])  # a closed chat from the picker: its invite link, please
    urls = [f"https://t.me/{str(shared['username']).lower()}"] if shared else logic.chat_links(msg)
    if not urls:
        return done(texts.bot_message(lang, "chat_private")[0])
    if not logic._once(con, f"suggest_at:{u['id']}", str(now() // 10)):  # one message's look at t.me per 10 s per student
        return done(texts.bot_message(lang, "chat_later")[0])
    got = [await suggest(cfg, http, con, u["id"], url, shared.get("chat_id") if shared else None,
                         shared.get("request_id") == 1 if shared else None, gate=False, tg_id=chat["id"]) for url in urls]
    return done(texts.chat_reply(lang, got))


def announcement(msg: dict) -> bool:
    """A forwarded message in a private chat with cues for an event announcement."""
    return (msg.get("chat") or {}).get("type") == "private" and bool(msg.get("forward_origin")) \
        and logic.fwdev.worth(logic.fwdev.text_of(msg))


# the answer for each outcome of fwdev.take: its template and the button's start parameter
_FWD_START = {"draft": lambda d: f"ed_{d['org']}_{d['event']}", "published": lambda d: f"ev_{d['event']}",
              "suggested": lambda d: f"cl_{d['org']}"}


async def _forward(cfg: Config, http: httpx.AsyncClient | None, con, msg: dict, pick: int | None = None) -> dict | None:
    """An announcement forwarded to the bot (logic/fwdev.py) to a club's draft or suggestion: a template answer, sent
    only once it is saved, with the club's name (never the sender's words) and a button into the app. Several clubs:
    which one, as buttons answering the forward itself (the tap finds it in reply_to_message: nothing kept between)."""
    chat = msg.get("chat") or {}
    if chat.get("type") != "private" or pick is None and now() - int(msg.get("date") or 0) > FRESH:
        return None
    lang = _lang(con, msg)
    outcome, d = await logic.fwdev.take(con, cfg, http, chat["id"], msg, pick)
    if outcome == "pick":
        return _fwd_pick(chat["id"], lang, "fwd_pick", d["orgs"], msg["message_id"])
    org = one(con, "SELECT name FROM orgs WHERE id = ?", d["org"]) if d.get("org") else None
    text, button = texts.bot_message(lang, f"fwd_{outcome}", org=org["name"] if org else "")
    start = _FWD_START[outcome](d) if outcome in _FWD_START else ""
    return _reply(chat["id"], text, button, start, cfg)


def _fwd_pick(chat: int, lang: str, kind: str, orgs: list[dict], fwd: int) -> dict:
    keys = [[{"text": o["name"][:60], "callback_data": f"fw:{o['id']}"}] for o in orgs]
    keys.append([{"text": texts.bot_message(lang, "fwd_other")[0], "callback_data": "fo:0"}])
    return {**_reply(chat, texts.bot_message(lang, kind)[0], keys=keys), "reply_parameters": {"message_id": fwd}}


def fwd_asked(msg: dict) -> int | None:
    """The forward (its message id) this message names an organisation for: a typed answer to "which organisation?",
    whose own link carries the id (nothing kept between)."""
    asked, text = msg.get("reply_to_message") or {}, str(msg.get("text") or "")
    if (msg.get("chat") or {}).get("type") != "private" or not (asked.get("from") or {}).get("is_bot") or not text or text.startswith("/"):
        return None
    return next((int(m[1]) for e in asked.get("entities") or [] if (m := re.search(r"[?&]fwd=(\d{1,15})$", str(e.get("url") or "")))), None)


def _fwd_find(con, msg: dict, fwd: int) -> dict | None:
    """The organisations a typed name finds, as buttons answering the forward."""
    if now() - int(msg.get("date") or 0) > FRESH:
        return None
    orgs = logic.fwdev.find(con, msg["text"])
    return _fwd_pick(msg["chat"]["id"], _lang(con, msg), "fwd_pick" if orgs else "fwd_notfound", orgs, fwd)


def _file(msg: dict) -> dict | None:
    """A receipt in a message: Kaspi's PDF (Share → Telegram sends it as a file), a picture sent as a file, or a photo."""
    d = msg.get("document") or {}
    if d.get("mime_type") == "application/pdf" or str(d.get("mime_type") or "").startswith("image/"):
        return d
    return (msg.get("photo") or [None])[-1]  # the biggest size comes last


SCHED_FILES = (".webarchive", ".mht", ".mhtml", ".html", ".htm")
SCHED_MIMES = {"application/x-webarchive", "multipart/related", "message/rfc822", "text/html"}
SCHED_MAX = 20 * 1024 * 1024  # what a bot may download (getFile); a saved schedule page is ~0.4-7 MB


def _sched_file(msg: dict) -> dict | None:
    """The portal's schedule page saved on the phone: Safari's Web Archive, Chrome's .mht (or the page itself)."""
    d = msg.get("document") or {}
    name, mime = str(d.get("file_name") or "").lower(), str(d.get("mime_type") or "").lower()
    # iOS sometimes sends "..._webarchive" (the dot turned into "_"), so the type and that spelling count too
    if name.endswith(SCHED_FILES) or name.endswith(tuple("_" + e[1:] for e in SCHED_FILES)) or mime in SCHED_MIMES:
        return d
    # Telegram may show a saved page as just "file" (no extension, octet-stream or no mime): a candidate whose content
    # decides (portal.page_html sniffs it), in a private chat only; a receipt (pdf, image) never is
    return d if (d and not _file(msg) and (msg.get("chat") or {}).get("type") == "private"
                 and (mime in ("", "application/octet-stream") or "." not in name)) else None


def _sched_named(msg: dict) -> bool:
    d = msg.get("document") or {}
    name, mime = str(d.get("file_name") or "").lower(), str(d.get("mime_type") or "").lower()
    return name.endswith(SCHED_FILES) or name.endswith(tuple("_" + e[1:] for e in SCHED_FILES)) or mime in SCHED_MIMES


async def _schedule(cfg: Config, http: httpx.AsyncClient, con, msg: dict, pick: str = "", pick_at: int = 0) -> dict | None:
    """A student's week from the portal's schedule page (portal.py; Share -> Web Archive ->
    Telegram -> the bot): it replaces their classes when the page's name is theirs (the Microsoft one), each class
    keeping its names in the languages sent before (the portal switched to another language, the page sent again).
    The answer has counts and language names only. The file is read in memory and never kept; nothing of the page
    goes to the log. A page with another student ID than the account's changes nothing. When the page
    doesn't say its term, the answer names the one taken and has a button for the other; `pick`: the term they tapped (the
    answer replies to the file's own message, as a receipt's does, so the tap reads the same file)."""
    chat = msg.get("chat") or {}
    if not cfg.enable_timetable or chat.get("type") != "private":
        return None
    u = _student(con, chat["id"])
    lang = u["lang"] if u else str((msg.get("from") or {}).get("language_code") or "")[:2]
    say = lambda kind, start="", **f: _reply(chat["id"], *texts.bot_message(lang, kind, **f), start, cfg)  # noqa: E731
    if not u:  # a file that only might be a page isn't the student's to be told off for: the welcome
        return say("sched_signin") if _sched_named(msg) else _welcome(con, cfg, msg)
    d = _sched_file(msg) or {}
    if int(d.get("file_size") or 0) > SCHED_MAX:
        return say("sched_big")
    if not _bot_room("schedule", chat["id"]):
        return None
    try:
        r = await http.get(f"https://api.telegram.org/bot{cfg.bot_token}/getFile", params={"file_id": d.get("file_id")})
        data = (await http.get(f"https://api.telegram.org/file/bot{cfg.bot_token}/{r.json()['result']['file_path']}")).content
        week = await asyncio.to_thread(lambda: portal.parse(portal.page_html(data)))
    except portal.NotSchedule as exc:
        log.info("schedule: not a schedule page (%s)", exc)
        return say("sched_not")
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        log.warning("schedule: %s", type(exc).__name__)
        return say("sched_bad")
    # the Cyrillic names or the Latin ones (the portal may write either, transliterated its own way)
    if not any(portal.same_person(week.name, f or "", l or "") for f, l in ((u["first_name"], u["last_name"]), (u["first_lat"], u["last_lat"]))):
        return say("sched_other")
    # a namesake's page ("Testov A." is Ali's and Aru's) or a typo in my ID: the page can't tell which, so nothing changes
    # and I'm told, the same whether anyone holds that ID or not. Staff have no ID of their own to compare.
    if week.sid and week.sid != u["student_id"] and not logic.core.is_staff(u):
        return say("sched_sid", "me", sid=week.sid)
    term, other = logic.week_terms(con, u["id"], week.dates(time.strftime("%Y-%m-%d", time.gmtime(logic.core.now() + logic.core.TZ))), week.lessons)
    if pick and pick != term:
        term, other = pick, term
    got = await asyncio.to_thread(logic.save_schedule, con, u["id"], week.lessons, week.lang, tg_id=chat["id"], term=term, other=other, pick=bool(pick), pick_at=pick_at)
    if got is None:  # the account deleted or moved while the page was read
        return say("sched_signin")

    def termed(body: dict, saved: bool = True) -> dict:
        if not other:
            return body
        words = texts.pick(texts.SCHED_TERM, lang)
        to = other if saved else max(term, other, key=logic.account.schedules._rank)  # refused: the later term is the one to say it is
        keys = [*body.get("reply_markup", {}).get("inline_keyboard", []), [{"text": words[to[5:]][1], "callback_data": f"st:{to}"}]]
        return {**body, "text": body["text"] + ("\n" + words[term[5:]][0] if saved else ""), "reply_markup": {"inline_keyboard": keys},
                "reply_parameters": {"message_id": msg.get("message_id")}}
    if got.get("old"):
        return termed(say("sched_old"), False)
    page, words = got["lang"], texts.pick(texts.SCHED_LANG, lang)
    same, changes = page in got["had"], got["added"] + got["removed"] + got["moved"]
    if pick or not got["was"] or not page or not same and len(got["has"]) < 2:
        return termed(say("sched_ok", "sched", n=len(week.lessons)))  # the first week, or a new language with nothing of the old left
    said = (texts.bot_message(lang, "sched_same", language=words[page]) if same else
            texts.bot_message(lang, "sched_added", language=words[page], languages=", ".join(words[x] for x in got["has"])))[0]
    if changes or same:
        said += " " + texts.bot_message(lang, "sched_changed" if changes else "sched_nochange", n=changes)[0]
    return termed(_reply(chat["id"], said, texts.bot_message(lang, "sched_ok", n=len(week.lessons))[1], "sched", cfg))


def _reply(chat: int, text: str, button: str | None = None, start: str = "", cfg: Config | None = None, keys: list | None = None) -> dict:
    body: dict = {"chat_id": chat, "text": text, "parse_mode": "HTML"}
    if keys or button:
        body["reply_markup"] = {"inline_keyboard": keys or [[{"text": button, "url": f"https://t.me/{cfg.bot_username}?startapp{'=' + start if start else ''}"}]]}
    return body


async def _receipt(cfg: Config, http: httpx.AsyncClient, con, msg: dict, eid: int | None = None, update_id: int | None = None) -> dict | None:
    """A receipt sent to the bot (Kaspi → Share → Telegram → the bot): it goes to the sender's seat on hold, the
    only one, or the one they pick (the buttons answer the receipt's own message, so the pick finds the file in
    reply_to_message: nothing to keep in between). The answer to send, or None for a group chat."""
    chat = msg.get("chat") or {}
    if chat.get("type") != "private":
        return None
    u = _student(con, chat["id"])
    lang = u["lang"] if u else str((msg.get("from") or {}).get("language_code") or "")[:2]
    say = lambda kind, start="", **f: _reply(chat["id"], *texts.bot_message(lang, kind, **f), start, cfg)  # noqa: E731

    pictures = logic.timetable_photo.on(cfg)  # a timetable's screenshot is taken too (bot_timetable.py)

    def short(body: dict) -> dict:  # without "a timetable's screenshot won't do"
        return {**body, "text": body["text"].split("\n\n\U0001F4C5")[0]} if pictures else body

    def explain(kind: str, start: str = "", **fields) -> dict | None:
        return short(say(kind, start, **fields)) if _bot_room("receipt_reply", chat["id"]) else None

    if not u:
        return explain("receipt_signin")

    def taken(eid: int, title: str, c: dict) -> dict:
        if flags := (c["my"] or {}).get("receiptFlags"):  # looks wrong: the ticket stays, the app's ticket takes another file
            return say("receipt_check", f"tk_{eid}", title=title, why=texts.receipt_why(lang, flags))
        if one(con, "SELECT 1 FROM events WHERE id = ? AND team_max IS NOT NULL", eid):  # a team event: the team is the next step, on the event's page
            return say("receipt_ok_team", f"ev_{eid}", title=title)
        return say("receipt_ok", f"tk_{eid}", title=title)
    viewer = logic.Viewer(u["id"], u["role"], True)
    # The bot processes updates in order. Its last committed receipt identifies an exact update, even if
    # the process stopped before acknowledging it or another event got a hold in the meantime.
    replay_key = f"{cfg.bot_token.split(':', 1)[0]}:{update_id}:" if update_id is not None else None
    if replay_key and (last := one(con, "SELECT value FROM meta WHERE key = 'bot_receipt'")) and last[0].startswith(replay_key):
        e = one(con, """SELECT e.* FROM registrations r JOIN events e ON e.id = r.event_id
            WHERE r.user_id = ? AND r.status = 'going' AND e.status = 'published' AND e.id = ?""",
                u["id"], int(last[0][len(replay_key):]))
        return taken(e["id"], e["title"], logic.card(con, viewer, e)) if e else explain("receipt_none")
    logic.sweep_holds(con)
    holds = rows(con, """SELECT e.id, e.title FROM registrations r JOIN events e ON e.id = r.event_id
        WHERE r.user_id = ? AND (r.status = 'hold' OR r.status = 'going' AND e.guest_list = 1
            AND NOT EXISTS (SELECT 1 FROM receipts c WHERE c.registration_id = r.id AND c.created_at >= r.created_at))
        AND r.hold_until >= ? AND e.status = 'published'
        AND COALESCE(e.ends_at, e.starts_at + ?) > ? ORDER BY r.hold_until""", u["id"], now(), logic.NO_END, now())
    if pictures and eid is None and bot_timetable._image(msg):
        if not _bot_room("receipt_pick", chat["id"]):
            return None
        body = bot_timetable.ask(msg, lang)
        if holds:
            body["reply_markup"]["inline_keyboard"] += [
                [{"text": texts.bot_message(lang, "sched_pic_receipt", title=h["title"][:45])[0],
                  "callback_data": f"rc:{h['id']}"}] for h in holds]
        return body
    if eid is None and len(holds) > 1:
        if not _bot_room("receipt_pick", chat["id"]):
            return None
        body = _reply(chat["id"], texts.bot_message(lang, "receipt_which")[0], keys=[[{"text": h["title"][:60], "callback_data": f"rc:{h['id']}"}] for h in holds])
        return {**body, "reply_parameters": {"message_id": msg["message_id"]}}
    if eid is None and holds:
        eid = holds[0]["id"]
    if eid not in {h["id"] for h in holds}:  # none on hold: just expired (paid too late), or never tapped "Going"
        late = one(con, """SELECT e.id, e.title FROM registrations r JOIN events e ON e.id = r.event_id WHERE r.user_id = ?
            AND r.cancel_reason = 'hold_expired' AND r.updated_at > ? ORDER BY r.updated_at DESC""", u["id"], now() - 7200)
        return explain("receipt_late", f"ev_{late['id']}", title=late["title"]) if late else explain("receipt_none")
    f = _file(msg) or {}
    if int(f.get("file_size") or 0) > media.MAX_BYTES:
        return explain("receipt_bad")
    try:
        with db.tx(con):
            if not one(con, "SELECT 1 FROM users WHERE id = ? AND tg_id = ?", viewer.id, chat["id"]):
                raise ApiError("forbidden")
            logic.receipt_open(con, viewer, eid)
    except logic.ApiError as exc:
        return explain("receipt_wait" if exc.code == "rate_limited" else "receipt_none")
    root = Path(cfg.db_path).resolve().parent / "receipts"
    try:
        r = await http.get(f"https://api.telegram.org/bot{cfg.bot_token}/getFile", params={"file_id": f.get("file_id")})
        path = r.json()["result"]["file_path"]
        data = (await http.get(f"https://api.telegram.org/file/bot{cfg.bot_token}/{path}")).content
        saved, read = await asyncio.to_thread(receipt.take, data, root)  # as app.py
    except receipt.NotReceipt:
        return short(say("receipt_not"))
    except (httpx.HTTPError, ValueError, KeyError, TypeError, media.BadImage) as exc:
        log.warning("receipt: %s", type(exc).__name__)
        return say("receipt_bad")
    try:
        with db.tx(con):
            if not one(con, "SELECT 1 FROM users WHERE id = ? AND tg_id = ?", viewer.id, chat["id"]):
                raise ApiError("forbidden")
            c, gone = logic.add_receipt(con, viewer, eid, saved, read, via="bot")
            if replay_key:
                con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('bot_receipt', ?)", (f"{replay_key}{eid}",))
    except BaseException as exc:
        media.drop(root, [saved["path"]])  # every upload has its own path
        if isinstance(exc, ApiError):
            return say("receipt_none")
        raise
    media.drop(root, gone)
    return taken(eid, next(h["title"] for h in holds if h["id"] == eid), c)


def _feedback_token(cfg: Config, chat: int, action: str, category: str, nonce: str, mid: int = 0) -> str:
    key = f"nf:{action}:{category}:{nonce}"
    mac = hmac.new(cfg.token_key, f"{key}:{chat}:{mid}".encode(), hashlib.sha256).hexdigest()[:20]
    return f"{key}:{mac}"


def _feedback_buttons(cfg: Config, chat: int, lang: str, category: str) -> list[dict]:
    nonce = secrets.token_hex(8)
    return [{"text": texts.bot_message(lang, f"feedback_{action}")[0],
             "callback_data": _feedback_token(cfg, chat, action, category, nonce)} for action in ("off",)]


# Telegram holds the button state. ponytail: keep the last 512 edits in memory for taps already in
# Telegram's queue with an older snapshot. Increase the buffer if that backlog ever outgrows it.
_feedback_edits: OrderedDict[str, set[str]] = OrderedDict()


async def _feedback_tap(cfg: Config, http: httpx.AsyncClient, con, cq: dict, msg: dict, data: str) -> None:
    match = re.fullmatch(r"nf:(off|undo):([A-Za-z]+):([0-9a-f]{16}):[0-9a-f]{20}", data)
    chat = msg.get("chat") or {}
    tg, mid, sent_at = chat.get("id"), msg.get("message_id"), msg.get("date")
    if not match or chat.get("type") != "private" or tg != (cq.get("from") or {}).get("id") or not tg or not mid or not sent_at:
        return
    action, category, nonce = match.groups()
    if category not in notifications.CATEGORIES or not hmac.compare_digest(
            data, _feedback_token(cfg, tg, action, category, nonce, mid if action == "undo" else 0)):
        return
    keyboard = (msg.get("reply_markup") or {}).get("inline_keyboard") or []
    if not keyboard or not any(b.get("callback_data") == data for b in keyboard[-1]):
        return
    edits = _feedback_edits.get(nonce, set())
    if action in edits:
        return
    ids = {"chat_id": tg, "message_id": mid}
    links = keyboard[:-1]
    undo = _feedback_token(cfg, tg, "undo", category, nonce, mid)
    card = undo.rsplit(":", 1)[1]
    state = await anyio.to_thread.run_sync(notifications.switch_from_chat, con, tg, category, action == "undo", card, sent_at)
    if state is None:
        return
    lang, on, can_undo = state
    original = msg.get("text") or ""
    if action == "undo":
        for locale in texts.BOT:
            off = texts.bot_message(locale, "feedback_disabled")[0]
            original = "" if original == off else original.removesuffix(f"\n\n{off}")
    status, button = texts.bot_message(lang, "feedback_enabled" if on else "feedback_disabled")
    edited = f"{original}\n\n{status}" if original else status
    entities = msg.get("entities") or []
    if len(edited) > 4096:
        edited, entities = status, []
    keys = [*links, [{"text": button, "callback_data": undo}]] if can_undo else links
    r = await _tg(cfg, http, "editMessageText", {**ids, "text": edited, "entities": entities,
        "link_preview_options": {"is_disabled": True}, "reply_markup": {"inline_keyboard": keys}})
    if r.json().get("ok"):
        _feedback_edits[nonce] = edits | {action}
        _feedback_edits.move_to_end(nonce)
        if len(_feedback_edits) > 512:
            _feedback_edits.popitem(last=False)


async def _login_tap(cfg: Config, http: httpx.AsyncClient, con, cq: dict, msg: dict, ask: str) -> None:
    """The question becomes the notice; the browser gets its session only once Telegram shows that notice."""
    sender, chat = cq.get("from") or {}, (msg.get("chat") or {}).get("id")
    if not msg.get("message_id") or sender.get("id") != chat or (msg.get("chat") or {}).get("type") != "private":
        return
    signed = web_auth.bot_sign_in(con, ask, sender, cfg.token_key, cfg.admins, logic.now())
    text, _ = texts.bot_message(_lang(con, {**msg, "from": sender}), "web_login" if signed else "web_login_gone", device=signed[1] if signed else "")
    r = await _tg(cfg, http, "editMessageText", {"chat_id": chat, "message_id": msg["message_id"], "text": text, "parse_mode": "HTML",
                                                 "link_preview_options": {"is_disabled": True}, "reply_markup": {"inline_keyboard": []}})
    if signed and r.status_code == 200 and r.json().get("ok") is True:
        web_auth.bot_delivered(con, signed[0], chat)


async def _tapped(cfg: Config, http: httpx.AsyncClient, con, cq: dict, update_id: int | None = None) -> None:
    """A tap on the bot's buttons under a message they answer: "which event" for a receipt (rc:); and on the forum's
    cards (ct:, ps:). The question turns into the answer; someone else's tap does nothing."""
    msg, data = cq.get("message") or {}, str(cq.get("data") or "")
    sender = (cq.get("from") or {}).get("id")
    orig = msg.get("reply_to_message") or {}
    m = re.fullmatch(r"(rc|fw|fo):(\d+)", data)
    same_sender = bool(sender and (orig.get("from") or {}).get("id") == sender)
    receipt_tap = bool(m and m[1] == "rc" and same_sender and _file(orig))
    room = _bot_room("callback", sender)
    if not room and not receipt_tap:
        return
    if data.startswith("tp:"):  # yes, read my timetable's picture
        if same_sender:
            await bot_timetable.tap(cfg, http, con, cq)
        return
    f = re.fullmatch(r"(ct|ps):(\d+)(?::([0-9a-f]{8}))?(?::([yn]))?|an:([yn])", data)
    ack = {"callback_query_id": cq["id"]}
    if room and (not f or f[1] != "ct" or not cfg.enable_forum):
        await _tg(cfg, http, "answerCallbackQuery", ack)
    if data.startswith("nf:"):
        await _feedback_tap(cfg, http, con, cq, msg, data)
        return
    if re.fullmatch(r"wl:[A-Za-z0-9_-]{43}", data):  # "Yes, it's me" under a browser's sign-in question (_welcome): only then is it signed in
        await _login_tap(cfg, http, con, cq, msg, data[3:])
        return
    if v := re.fullmatch(r"bv:([01]):([a-z0-9_]{1,40})", data):  # a broadcast's Interesting / Not interesting: the tapper's own vote, changeable
        u = one(con, "SELECT id FROM users WHERE tg_id = ?", (cq.get("from") or {}).get("id"))
        if u:
            # a vote only on a broadcast the tapper was sent (callback data is the client's: a made-up name never counts);
            # "don't send these" is their own setting, kept even after the old outbox row is gone (daily.py)
            if one(con, "SELECT 1 FROM bot_outbox WHERE user_id = ? AND kind = 'app_broadcast' AND ref = ?", u["id"], v[2]):
                con.execute("INSERT OR REPLACE INTO broadcast_votes (name, user_id, vote, at) VALUES (?, ?, ?, ?)", (v[2], u["id"], int(v[1]), int(time.time())))
            with db.tx(con):
                notifications.set_preference(con, u["id"], "nBroadcasts", v[1] == "1")
        if msg.get("message_id") and (kb := (msg.get("reply_markup") or {}).get("inline_keyboard")):  # the vote row says thanks, the link stays
            await _tg(cfg, http, "editMessageReplyMarkup", {
                "chat_id": (msg.get("chat") or {}).get("id"), "message_id": msg["message_id"], "reply_markup": {"inline_keyboard": kb[:1]}})
        return
    if i := re.fullmatch(r"ir:(\d+)", data):  # an important post's Read: the tapper's own notice, no app needed
        u = one(con, "SELECT id FROM users WHERE tg_id = ?", (cq.get("from") or {}).get("id"))
        if u and logic.newsfeed.read_notice(con, u["id"], int(i[1])) and msg.get("message_id") \
                and (kb := (msg.get("reply_markup") or {}).get("inline_keyboard")):
            await _tg(cfg, http, "editMessageReplyMarkup", {
                "chat_id": (msg.get("chat") or {}).get("id"), "message_id": msg["message_id"],
                "reply_markup": {"inline_keyboard": [r for row in kb if (r := [b for b in row if b.get("callback_data") != data])]}})
        return
    if e := re.fullmatch(r"ee:(\d+):([yn])", data):  # has the event ended? (logic/evend.py): my own ask's answer, the first one
        u = one(con, "SELECT id, lang FROM users WHERE tg_id = ?", (cq.get("from") or {}).get("id"))
        if u and msg.get("message_id") and logic.evend.answer(con, u["id"], int(e[1]), e[2] == "y"):
            await _answer(cfg, http, {"chat_id": (msg.get("chat") or {}).get("id"), "message_id": msg["message_id"],
                                      "text": texts.bot_message(u["lang"], "end_thanks")[0], "reply_markup": {"inline_keyboard": []}})
        return
    if x := re.fullmatch(r"fx:([pr]):(\d+)", data):  # Remove under a forum text the AI doubts: the founder's alone (fchannel_free)
        if msg.get("message_id") and (left := logic.fchannel.flag_tap(con, sender, msg, x[1], int(x[2]), data)):
            await _answer(cfg, http, {"chat_id": (msg.get("chat") or {}).get("id"), "message_id": msg["message_id"],
                                      "text": left[0], "entities": msg.get("entities") or [], "reply_markup": {"inline_keyboard": left[1]}})
        return
    # the forum's cards: Accept/Decline an offer, stop the pings; an: more messages like the elective's? (the tapper's own row)
    if f:
        if not cfg.enable_forum:  # every forum card, the elective's an:y/n too (f[1] is None there)
            return
        u = one(con, "SELECT id, lang FROM users WHERE tg_id = ?", (cq.get("from") or {}).get("id"))
        if not u or not msg:
            if f[1] == "ct":
                await _tg(cfg, http, "answerCallbackQuery", ack)
            return
        if f[5]:
            con.execute("UPDATE users SET announce_ok = ? WHERE id = ?", (int(f[5] == "y"), u["id"]))
            said = "announce_yes" if f[5] == "y" else "announce_no"
        elif f[1] == "ps":
            with db.tx(con):
                notifications.set_preference(con, u["id"], "nProjectPings", False)
            said = "ask_stopped"
        else:
            st = logic.decide_contact(con, u["id"], int(f[2]), f[4] == "y", f[3])  # f[3]: the offer's token
            if not st and one(con, "SELECT 1 FROM contacts WHERE id = ? AND to_id = ? AND token = ? AND withdrawn_at IS NOT NULL",
                              int(f[2]), u["id"], f[3]):
                await _tg(cfg, http, "answerCallbackQuery", {**ack, "text": texts.bot_message(u["lang"], "contact_withdrawn")[0]})
                return
            await _tg(cfg, http, "answerCallbackQuery", ack)
            said = {"accepted": "contact_yes", "declined": "contact_no"}.get(st or "", "contact_gone")
        chat, thanks = (msg.get("chat") or {}).get("id"), texts.bot_message(u["lang"], said)[0]
        if f[5]:  # the post stays with its link; the question's buttons give way to the thanks
            await _answer(cfg, http, {"chat_id": chat, "message_id": msg["message_id"], "text": f"{msg.get('text', '')}\n\n{thanks}",
                                      "entities": msg.get("entities") or [], "reply_markup": {"inline_keyboard": [
                                          r for r in (msg.get("reply_markup") or {}).get("inline_keyboard", []) if all("url" in b for b in r)]}})
            return
        await _answer(cfg, http, {"chat_id": chat, "message_id": msg["message_id"], "parse_mode": "HTML",
                                  "text": thanks, "reply_markup": {"inline_keyboard": []}})
        return
    if (s := re.fullmatch(r"st:(\d{4}-(?:spring|summer|fall))", data)) and same_sender and _sched_file(orig):  # which term a timetable is for: the file, taken again
        if body := await _schedule(cfg, http, con, orig, s[1], msg.get("date", 0)):
            await _answer(cfg, http, {**body, "message_id": msg["message_id"], "reply_markup": body.get("reply_markup", {"inline_keyboard": []})})
        return
    if not m or not same_sender:
        return
    if m[1] == "fo":  # another organisation: its name, typed as an answer to this (fwd_asked)
        if announcement(orig):
            link = f"https://{cfg.domain}/?fwd={orig['message_id']}"
            await _answer(cfg, http, {**_reply(msg["chat"]["id"], texts.bot_message(_lang(con, msg), "fwd_find", link=link)[0]),
                                      "reply_markup": {"force_reply": True}, "link_preview_options": {"is_disabled": True}})
        return
    if m[1] == "fw":  # which club a forwarded announcement is for: the forward itself, taken again with the pick
        body = await _forward(cfg, http, con, orig, int(m[2])) if announcement(orig) else None
    else:
        body = await _receipt(cfg, http, con, orig, int(m[2]), update_id) if _file(orig) else None
    if body:
        await _answer(cfg, http, {**body, "message_id": msg["message_id"], "reply_markup": body.get("reply_markup", {"inline_keyboard": []})}, update_id)


from . import bot_timetable  # noqa: E402  (last: it takes this module's helpers)
