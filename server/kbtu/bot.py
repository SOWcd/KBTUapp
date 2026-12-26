"""The bot, inside the web app's event loop (app.py lifespan): the Telegram call (_tg, _call), the
polling, the ears and the postman's loop. The areas live beside it and import this module's plumbing:

- outbox.py, the postman: sends what logic.notify() queued in bot_outbox (_postman runs its send_due).
- bot_dm.py, private chats: whatever someone writes to the bot (/start first of all) is answered with what the
  app is and a button into it; a receipt (Kaspi's PDF or a picture) goes to the sender's seat on hold.
- bot_groups.py, group chats: the cards, the swear filter, /all, the video replies.
- chores.py, the postman's chores: the backup, the retention sweep, the chats' cards, the userpics.
No KBTU session outlives a request, so the bot keeps none to refresh schedules with."""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import json
import fcntl
import functools
import logging
import os
import re
import sqlite3
import time
from collections import deque
from pathlib import Path

import anyio.to_thread
import httpx

from . import ai, db, llm, logic, media, mtbot, receipt, texts, tgc, userbot, video
from .config import Config
from .logic import now, one, rows

log = logging.getLogger("kbtu.bot")

POLL = 2                    # seconds between outbox checks
LOOK = 0.4                  # seconds between looks for a forum post to send, inside POLL
AI_GAP = 10                 # seconds between translations (ai.py): a backlog drains without a burst
PAID_AGAIN = 10             # seconds before a payment that couldn't be written down (a full disk) is tried again
PEEK = 2                    # seconds between looks for Stars' pre-checkouts while a batch of updates runs (_checkout_watch)
CHECKOUT_HTTP = 3          # one answerPreCheckoutQuery at most: answers go in turn, so a hung one eats its neighbours' 10 s
CHECKOUT_RETRY = 1         # seconds between rounds of retries of the answers that failed
CHECKOUT_WINDOW = 8        # stop retrying after this: Telegram allows 10 s, and a try started later would land too late
_checked: deque[str] = deque(maxlen=256)  # pre-checkouts already answered: the look and the next round see the same ones
WAIT = 25                   # getUpdates: Telegram holds the request this long while nobody writes
FRESH = 300                 # an older message isn't answered: what piled up while nobody listened
SYNC_GAP = 0.25             # a chat sync's getChatMember calls: about 4 a second, beside the postman (logic/chatsync.py)
BOT_PER_MINUTE = {
    # inline: Telegram asks again on each typed letter
    "private": 20, "inline": 120, "callback": 60, "support": 6, "schedule": 10,
    "receipt_reply": 8, "receipt_pick": 8, "group_link": 6, "group_call": 4, "group_hello": 6,
}
_bot_asks: dict[str, dict[int, list[float]]] = {}
# A deploy stops the container (SIGTERM; Docker's grace is 10 s, then SIGKILL): stop() ends the long poll at once, a batch
# at its next update, the postman at its next message; jobs spawned beside the ears get the rest of DRAIN, then go.
# The port stays open meanwhile (app.py leave), and the lifespan waits DRAIN + 2 s before it cancels.
# ponytail: 6 s fits Docker's default grace; a longer stop_grace_period on the host can buy a longer DRAIN
DRAIN = 6
OFFSET_KEEP = 86400         # a stored offset older than this isn't trusted: Telegram keeps updates a day (and picks random ids after a week of silence)
_stop: asyncio.Event | None = None  # run()'s, while it runs; set by stop()
_stop_by = float("inf")     # time.monotonic() when the drain ends
_late: list[dict] = []  # answers Telegram turned away for now (_answer's items): tried again by _again, or by the next process
_busy: list[int] = [0]      # the update a locked database stopped, already given its second run
_replay: int | None = None  # the update the last process died in the middle of (stored busy): handled again only where that is safe


# A bot whose owner has Telegram Premium can use custom emoji. If Telegram rejects them but accepts
# the plain version, disable the pack so subsequent messages send on the first try.
# Use the bot pack first and the others to fill gaps.
EMOJI_PACKS = ("NewsEmoji", "AnimatedAsianEmoji", "RestrictedEmoji")
_custom: dict[str, str] = {}   # plain emoji (no variation selector) -> custom_emoji_id
_custom_re: re.Pattern | None = None


def _bot_room(kind: str, sender: int | None) -> bool:
    """The polling worker's own quota, before Telegram calls or downloads."""
    if not sender:
        return False
    try:
        logic.core.per_minute(_bot_asks.setdefault(kind, {}), sender, BOT_PER_MINUTE[kind], time.monotonic())
    except logic.ApiError:
        return False
    return True


async def load_pack(cfg: Config, http: httpx.AsyncClient) -> None:
    global _custom_re
    for pack in EMOJI_PACKS:
        try:
            answer = (await http.get(f"https://api.telegram.org/bot{cfg.bot_token}/getStickerSet", params={"name": pack})).json()
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("emoji pack %s: %s", pack, type(exc).__name__)
            continue
        for st in (answer.get("result") or {}).get("stickers") or []:  # the first sticker for an emoji wins
            if st.get("custom_emoji_id") and st.get("emoji"):
                _custom.setdefault(st["emoji"].replace("\ufe0f", ""), st["custom_emoji_id"])
        log.warning("emoji pack %s: %d in all so far%s", pack, len(_custom), "" if answer.get("ok") else f" ({answer.get('description')})")
    _custom_re = re.compile("|".join(re.escape(e) + "\ufe0f?" for e in sorted(_custom, key=len, reverse=True))) if _custom else None


def premium(text: str) -> str:
    """Our plain emoji as the pack's, in HTML (parse_mode HTML everywhere the bot writes)."""
    if not _custom_re:
        return text
    if "<tg-emoji" in text:  # already the pack's (a mention's mark): wrapped once, never inside itself
        return re.sub(r"(<tg-emoji[^>]*>.*?</tg-emoji>)|([^<]+)", lambda m: m.group(1) or premium(m.group(2)), text, flags=re.S)
    return _custom_re.sub(lambda m: f'<tg-emoji emoji-id="{_custom[m.group(0).replace(chr(0xFE0F), "")]}">{m.group(0)}</tg-emoji>', text)


# Buttons' colours (Bot API "style"), by the tap's data: "it ended", accepting a contact green;
# declining a contact red. Every other tap (votes, mutes, pick lists, "still on") keeps Telegram's own look.
_SUCCESS, _DANGER = re.compile(r"ee:\d+:y$|ct:.*:y$|wl:"), re.compile(r"ct:.*:n$")


def paint(keyboard: list) -> list:
    """An inline keyboard with its buttons' styles: the first link (or share) button is the message's way in, "primary";
    a tap by `_SUCCESS` / `_DANGER`; a style already set (a keyboard Telegram sent back to edit) stays."""
    main, rows = True, []
    for row in keyboard:
        out = []
        for b in row:
            data = b.get("callback_data")
            style = ("success" if _SUCCESS.match(data) else "danger" if _DANGER.match(data) else None) if data else "primary" if main else None
            main = main and bool(data)
            out.append({**b, "style": style} if style and "style" not in b else b)
        rows.append(out)
    return rows


def styled(body: dict) -> dict:
    """A Telegram call's body with its keyboards painted: the message's own, an inline query's results', a prepared message's."""
    def mark(item):
        kb = isinstance(item, dict) and isinstance(m := item.get("reply_markup"), dict) and m.get("inline_keyboard")
        return {**item, "reply_markup": {**m, "inline_keyboard": paint(kb)}} if kb else item
    out = mark(body)
    if isinstance(body.get("results"), list):
        out = {**out, "results": [mark(r) for r in body["results"]]}
    if isinstance(body.get("result"), dict):
        out = {**out, "result": mark(body["result"])}
    return out


async def _tg(cfg: Config, http: httpx.AsyncClient, method: str, body: dict, files: dict | None = None) -> httpx.Response:
    """A Telegram call whose text or caption (HTML) gets the pack's emoji (everywhere the bot writes, the
    channel and groups too); refused for them (400), once more plain, and the pack is off until a restart.
    Its buttons get their colours (`styled`)."""
    global _custom_re
    body = styled(body)
    url, key = f"https://api.telegram.org/bot{cfg.bot_token}/{method}", "caption" if "caption" in body else "text"
    fancy = {**body, key: premium(body[key])} if body.get(key) and body.get("parse_mode") == "HTML" else body

    async def post(b: dict) -> httpx.Response:
        if files:  # a form: its keyboard goes as JSON text
            return await http.post(url, data={k: json.dumps(v) if isinstance(v, (dict, list)) else v for k, v in b.items()}, files=files)
        return await http.post(url, json=b)
    r = await post(fancy)
    if fancy is not body and fancy[key] != body[key] and r.status_code == 400 and re.search(r"emoji|entit", why := str(r.json().get("description")), re.I):
        r = await post(body)
        if r.status_code == 200:  # it was the emoji: the pack goes off (broken HTML fails plain too and leaves it on)
            log.warning("emoji pack refused: %s", why[:200])
            _custom_re = None
    return r


async def _send(cfg: Config, http: httpx.AsyncClient, body: dict, files: dict | None = None) -> httpx.Response:
    return await _tg(cfg, http, "sendPhoto" if "photo" in body else "sendMessage", body, files)  # a photo: an event's share card (_share_start), a broadcast's picture


def _refused(r: httpx.Response) -> float | None:
    """Seconds until a call Telegram turned away for now (a flood wait, an outage) may go again; None: it answered."""
    if r.status_code != 429 and r.status_code < 500:
        return None
    try:
        return float(r.json()["parameters"]["retry_after"]) or 0.1
    except (ValueError, KeyError, TypeError):  # none given, or a proxy's page
        return 5.0


async def _try(cfg: Config, http: httpx.AsyncClient, item: dict) -> float | None:
    """One try at an answer (an edit when it names its message); the seconds until the next one, None when there is none.
    A gateway's 5xx can follow a message Telegram already took: a new message goes once more after it, an edit repeats freely."""
    body, edit = item["body"], "message_id" in item["body"]
    try:
        r = await (_tg(cfg, http, "editMessageText", body) if edit else _send(cfg, http, body))
        if r.status_code >= 500 and not edit:
            if item.get("5xx"):
                return None
            item["5xx"] = 1
        return _refused(r)
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as exc:
        log.warning("answer: %s", type(exc).__name__)
        return 5.0
    except httpx.HTTPError as exc:  # it may have arrived: never twice
        log.warning("answer: %s", type(exc).__name__)
        return None


async def _answer(cfg: Config, http: httpx.AsyncClient, body: dict, update_id: int | None = None) -> None:
    """The bot's answer to a person. Turned away for now: again beside the ears, so one chat's wait holds nobody else.
    update_id: the update it answers, whose receipt's ticket must still be there when it goes late."""
    item = {"body": body, "at": int(time.time())}
    if (wait := await _try(cfg, http, item)) is None:
        return
    if update_id is not None:  # now: the next receipt replaces bot_receipt
        with contextlib.closing(db.connect(cfg.db_path)) as con:
            item["event"] = _receipt_event(cfg, con, update_id)
    _wait_for(cfg, http, item, wait)


def _wait_for(cfg: Config, http: httpx.AsyncClient, item: dict, wait: float) -> None:
    _late.append(item)
    tgc.spawn(_again(cfg, http, item, wait), f"late:{item['body'].get('chat_id')}")


async def _again(cfg: Config, http: httpx.AsyncClient, item: dict, wait: float) -> None:
    """Until it goes, it is no longer FRESH, or a stop (what is left in _late then goes to the next process, _keep_late)."""
    while not (wait and await _nap(wait)) and time.time() - item["at"] <= FRESH:
        _late.remove(item)  # off the list while it is on its way: cut there, it may have arrived
        if item.get("event"):
            with contextlib.closing(db.connect(cfg.db_path)) as con:
                if not _has_ticket(con, item["event"], item["body"]["chat_id"]):
                    return
        if (wait := await _try(cfg, http, item)) is None:
            return
        _late.append(item)
    if not _stopping():
        _late.remove(item)


def _keep_late(cfg: Config) -> None:
    """At the stop, the jobs drained: the answers still waiting, for the next process. Inside bot_offset, which every
    version overwrites whole (_save): after a rollback nobody's chat and words stay in the database."""
    if _late:
        try:
            with contextlib.closing(db.connect(cfg.db_path)) as con:
                db.maybe(con, con.execute, "UPDATE meta SET value = json_set(value, '$.late', json(?)) WHERE key = 'bot_offset'",
                         (json.dumps(_late),), ms=1500)
        except sqlite3.Error as exc:
            log.warning("late: %s", type(exc).__name__)
        _late.clear()


def _take_late(cfg: Config, con) -> list[dict]:
    """At start: what this bot's last process left (_keep_late), taken out before it goes: never sent a second time."""
    try:
        s = one(con, "SELECT json_extract(value, '$.late') FROM meta WHERE key = 'bot_offset' AND json_extract(value, '$.bot') = ?",
                cfg.bot_token.split(":")[0])
        if not (s and s[0]):
            return []
        con.execute("UPDATE meta SET value = json_remove(value, '$.late') WHERE key = 'bot_offset'")
        return json.loads(s[0])
    except (sqlite3.Error, ValueError) as exc:
        log.warning("late: %s", type(exc).__name__)
        return []


def _receipt_event(cfg: Config, con, update_id: int) -> int | None:
    """The event whose receipt this update committed, while it is the last one taken (meta bot_receipt)."""
    key = f"{cfg.bot_token.split(':')[0]}:{update_id}:"
    last = one(con, "SELECT value FROM meta WHERE key = 'bot_receipt'")
    return int(last[0][len(key):]) if last and last[0].startswith(key) else None


def _has_ticket(con, eid: int, tg_id: int | None) -> bool:
    """A committed receipt's saved answer may outlive the event or the ticket: then it isn't sent."""
    return bool(one(con, """SELECT 1 FROM events e JOIN registrations r ON r.event_id = e.id
        JOIN users u ON u.id = r.user_id WHERE e.id = ? AND e.status = 'published' AND r.status = 'going' AND u.tg_id = ?""", eid, tg_id))


def _student(con, tg_id: int | None) -> sqlite3.Row | None:
    """Who writes to the bot, if a student signed in with KBTU (a typed-in row waiting for Microsoft is nobody yet)."""
    return one(con, """SELECT u.id, u.role, u.lang, s.first_name, s.last_name, s.first_lat, s.last_lat, s.student_id, s.consent_version FROM users u
        JOIN students s ON s.user_id = u.id AND s.manual = 0 WHERE u.tg_id = ?""", tg_id)


_video_seen: set[int] = set()  # unconfirmed update IDs can appear both in a peek and in the next poll


def guard_key(cfg: Config) -> bytes:
    return hmac.new(cfg.token_key, b"kbtu-guard", hashlib.sha256).digest()


async def _join(cfg: Config, http: httpx.AsyncClient, con, req: dict) -> None:
    """A join request to an event's group: those signed up (and volunteers, the team) in, the rest declined. A club's
    chat linked in the app (the bot an admin that may add members): a confirmed student in, a banned person out, anyone
    else left to the chat's admins. In a chat
    whose guard bot we are (a query_id, answered within 10 s): a student in at once, a stranger gets the app to sign up
    (POST /api/guard lets them in after), a banned person out."""
    chat, who = req["chat"]["id"], req["from"]["id"]
    if qid := req.get("query_id"):
        d = logic.guard_join(con, chat, who)
        url = f"https://{cfg.domain}/?startapp=gq_{logic.guard_token(guard_key(cfg), chat, who, qid)}"
        r = await _tg(cfg, http, "sendChatJoinRequestWebApp" if d == "app" else "answerChatJoinRequestQuery",
                      {"chat_join_request_query_id": qid, **({"web_app_url": url} if d == "app" else {"result": d})})
        if not r.json().get("ok"):
            log.warning("guard: %s", str(r.json().get("description"))[:200])
        return
    ok = logic.chat_join(con, chat, who)
    if ok is None:  # not an event's chat: a chat linked in the app lets a confirmed student in (owner, Nov 24)
        d = logic.guard_join(con, chat, who)
        if d not in ("approve", "decline"):  # someone we don't know, or a chat we don't know: its admins decide
            return
        ok = d == "approve"
    await _tg(cfg, http, f"{'approve' if ok else 'decline'}ChatJoinRequest", {"chat_id": chat, "user_id": who})


INLINE_EVENTS = 5  # the empty query's upcoming events; a typed one shows up to 20 matches
INLINE_POSTS = 3  # the empty query's own forum posts, newest first


def inline_answer(cfg: Config, con, q: dict) -> dict:
    """answerInlineQuery's body for "@KBTUappBot <words>" in any chat: only our templates, each with a button into the
    app. A student: my friend link, each club whose team link is live and that I may share (the "team" right; a typing
    pop-up never makes one), my recent signed forum posts live in the channel, and the afisha's upcoming events as an anonymous student sees them. Anyone else: one button."""
    tg = (q.get("from") or {}).get("id")
    if held := re.fullmatch(r"sh_([\w-]{22})", str(q.get("query") or "").strip()):  # _share_start's button: that card alone, to its maker alone
        card = logic.share_card(con, tg, held[1], forum=cfg.enable_forum)
        return {"inline_query_id": q["id"], "results": [card] if card else [], "is_personal": True, "cache_time": 0}
    me = _student(con, tg)
    lang = me["lang"] if me else str((q.get("from") or {}).get("language_code") or "")[:2]
    body: dict = {"inline_query_id": q["id"], "results": [], "is_personal": True, "cache_time": 10}
    if not me:
        body["button"] = {"text": texts.bot_message(lang, "welcome")[1], "web_app": {"url": f"https://{cfg.domain}/"}}
        return body
    app = f"https://t.me/{cfg.bot_username}?startapp="

    def article(rid: str, title: str, text: str, button: str, start: str, **more) -> dict:
        return {"type": "article", "id": rid, "title": title, **more,
                "input_message_content": {"message_text": text, "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}},
                "reply_markup": {"inline_keyboard": [[{"text": button, "url": app + start}]]}}

    words = str(q.get("query") or "").strip()[:64]
    out = body["results"]
    if not words:
        v = logic.Viewer(me["id"], me["role"], True)
        name = logic.shown_name(one(con, logic.PERSON + " WHERE u.id = ?", me["id"]))
        out.append(article("rf", *texts.share_invite("rf", lang, name=name), f"r_{logic._qr_code(con, me['id'], 'link_code')}"))
        mine = [oid for oid, r in logic._rights(con, v).items() if "team" in r]
        for o in rows(con, f"""SELECT o.id, o.name, i.token, i.expires_at, i.created_by FROM orgs o JOIN org_invites i ON i.org_id = o.id AND i.multi = 1
                AND i.revoked_at IS NULL AND i.expires_at > ? WHERE o.status = 'active' AND o.id IN ({','.join('?' * len(mine)) or 'NULL'})
                ORDER BY o.name""", now(), *mine):
            if not logic.teams.member_invite_issuer(con, o["id"], o["created_by"]):
                continue
            title, text, button = texts.share_invite("jm", lang, club=o["name"], until=texts.when(o["expires_at"], lang).split(",")[0])
            out.append(article(f"jm-{o['id']}", title, text, button, f"join_{o['id']}_{o['token']}"))
        # my own live forum posts, signed ones only: the one who sends an inline card shows in the chat, so an anonymous
        # post here would tell whose it is
        if cfg.enable_forum:
            for p in rows(con, """SELECT id, body FROM fchan_posts WHERE user_id = ? AND anon = 0 AND status = 'live' AND tg_msg > 0
                    ORDER BY id DESC LIMIT ?""", me["id"], INLINE_POSTS):
                title, text, button, desc = texts.share_post(lang, p["body"])
                out.append(article(f"fp-{p['id']}", title, text, button, f"fp_{p['id']}", **({"description": desc} if desc else {})))
    # the afisha as a nobody sees it: published, public, on the general afisha (never drafts, hidden or members-only)
    evs = [e for e in logic.seats.events(con, logic.Viewer(0, "user", False)) if e["status"] == "published"
           and (not words or logic.search.hit(words, [e["title"], *((x or {}).get("title") for x in (e.get("i18n") or {}).values())]))]
    for e in evs[:20 if words else INLINE_EVENTS]:
        place = texts.where(e["place"], e["online"], lang)
        caption, button = texts.share_event(lang, e["title"], e["startsAt"], place, texts.event_org(e, lang), e["price"], e["taken"])
        poster = f"https://{cfg.domain}/og/poster.jpg?c={(e['color'] or e['tint'] or '#3B6BFF').lstrip('#')}&e={e['emoji'] or 'sparkles_3d'}"
        out.append(article(f"ev-{e['id']}", e["title"], caption, button, f"ev_{e['id']}", thumbnail_url=poster,
                           description=" · ".join([texts.when(e["startsAt"], lang), *([place] if place else [])])))
    return body


def _wanted(cfg: Config) -> str:
    # edits: the forum's group, and a club's group with its swear filter on (an edit mustn't smuggle a word in)
    return json.dumps(["message", "edited_message", "callback_query", "inline_query", "chat_join_request", "my_chat_member", "pre_checkout_query",
                       # the forum channel's reactions (sent only where the bot is the channel's admin, and only when asked for)
                       *(["message_reaction_count"] if cfg.forum_channel else []),
                       # someone joining or leaving a chat where the bot is an admin: a club's linked chat (logic/chatsync.py),
                       # /all's memory (logic/chatlist.py), the app's own channel and group (logic/appchats.py)
                       "chat_member"])


async def _answer_checkout(cfg: Config, http: httpx.AsyncClient, q: dict) -> bool:
    """One try. True when there is no use in another: answered, or refused for good (a query too old, 400)."""
    good = logic.stars.checkout_ok(cfg.bot_token, q, (q.get("from") or {}).get("id")) and db.room(cfg.db_path)  # no room to write it down: no charge
    why = {} if good else {"error_message": texts.pick(texts.STARS_REFUSED, str((q.get("from") or {}).get("language_code") or ""))}
    try:
        r = await http.post(f"https://api.telegram.org/bot{cfg.bot_token}/answerPreCheckoutQuery", timeout=CHECKOUT_HTTP,
                            json={"pre_checkout_query_id": q["id"], "ok": good, **why})
        answered = r.status_code == 200 and r.json().get("ok") is True
    except (httpx.HTTPError, ValueError, AttributeError) as exc:
        log.warning("checkouts: %s", type(exc).__name__)  # the type only: the URL holds the token
        return False
    if not answered:
        log.warning("checkouts: %s", r.status_code)
    if answered or (400 <= r.status_code < 500 and r.status_code != 429):
        _checked.append(q["id"])
        return True
    return False


async def _checkouts(cfg: Config, http: httpx.AsyncClient, updates: list[dict]) -> None:
    """Stars' pre-checkouts, answered once each: no database, nothing slow. Everyone's first try comes before anyone's
    retry, so one failing answer doesn't spend its neighbours' 10 s."""
    todo = [q for u in updates if (q := u.get("pre_checkout_query")) and q["id"] not in _checked]
    end = time.monotonic() + CHECKOUT_WINDOW
    while todo := [q for q in todo if not await _answer_checkout(cfg, http, q)]:
        if time.monotonic() + CHECKOUT_RETRY >= end:
            return  # not marked answered: the next look tries again, and a query gone stale ends with its 400
        await asyncio.sleep(CHECKOUT_RETRY)


def stop() -> None:
    """The lifespan's shutdown (SIGTERM, a deploy): what is under way finishes, within DRAIN; nothing new starts."""
    global _stop, _stop_by
    if _stop is None:  # before run() got going: it sees this and doesn't start
        _stop = asyncio.Event()
    if not _stop.is_set():
        _stop_by = time.monotonic() + DRAIN
        _stop.set()


def _stopping() -> bool:
    return _stop is not None and _stop.is_set()


async def _nap(seconds: float, until: asyncio.Event | None = None) -> bool:
    """asyncio.sleep, cut short by `until` (stop() by default); True when that came."""
    if (ev := until or _stop) is None:
        await asyncio.sleep(seconds)
        return False
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(ev.wait(), seconds)
    return ev.is_set()


async def _or_stop(aw):
    """aw's result, or None when stop() comes first (aw is cancelled)."""
    task = asyncio.ensure_future(aw)
    if _stop is None:
        return await task
    waiter = asyncio.ensure_future(_stop.wait())
    try:
        await asyncio.wait({task, waiter}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        waiter.cancel()
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    return None if task.cancelled() else task.result()


def _save(cfg: Config, con, offset: int, busy: bool, reply: dict | None = None, ms: int = 1000) -> None:
    """Where the ears are (meta bot_offset), after each update: the next process resumes there (_resume), so nothing
    handled before a stop or a crash is handled again. busy: the update at `offset` has started (a crash may leave it
    half done); reply: its answer, the work behind it done, which the next process sends if this one dies sending it.
    Best effort, a second at most: a skipped write costs only this (Telegram's own confirmation at the next poll holds)."""
    _meta(con, "bot_offset", {"bot": cfg.bot_token.split(":")[0], "next": offset, "at": int(time.time()),
                              **({"busy": 1} if busy else {}), **({"reply": reply} if reply else {})}, ms)


def _meta(con, key: str, value, ms: int = 1000) -> None:
    """meta[key] = value (JSON), best effort: skipped while a burst holds the write lock."""
    try:
        db.maybe(con, con.execute, "INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                 (key, json.dumps(value)), ms=ms)
    except sqlite3.Error as exc:
        log.warning("offset: %s", type(exc).__name__)


def _start_videos(cfg: Config, http: httpx.AsyncClient, updates: list[dict]) -> None:
    """The batch's group videos started, and those started (_video_seen) kept beside the offset: a batch the next process
    gets again doesn't send them twice."""
    from .bot_groups import _video_updates  # here: it imports bot.py
    before = set(_video_seen)
    _video_updates(cfg, http, updates)
    if _video_seen <= before:
        return
    try:
        with contextlib.closing(db.connect(cfg.db_path)) as con:  # its own: the batch's may be inside a thread's transaction right now
            _meta(con, "bot_videos", sorted(_video_seen))
    except sqlite3.Error as exc:
        log.warning("offset: %s", type(exc).__name__)


def _resume(cfg: Config, con) -> tuple[int, dict | None]:
    """At start: the stored offset, and the answer the last process died sending (handed out once, and only while
    FRESH). 0 when none is stored, or it is another bot's, or too old (or from the future: the clock jumped) to trust;
    Telegram's own confirmation then decides, which lags by at most a batch. Also what the last process had started:
    its group videos, and the update it died in the middle of (_replay)."""
    global _replay
    _replay = None
    try:
        got = {k: json.loads(v) for k, v in rows(con, "SELECT key, value FROM meta WHERE key IN ('bot_offset', 'bot_videos')")}
        s, vids = got.get("bot_offset", {}), got.get("bot_videos", [])
    except (sqlite3.Error, ValueError) as exc:
        log.warning("offset: %s", type(exc).__name__)
        return 0, None
    if isinstance(s, dict) and s.get("reply"):  # once: dying while sending it again doesn't send it a third time
        try:
            con.execute("UPDATE meta SET value = ? WHERE key = 'bot_offset'", (json.dumps({k: v for k, v in s.items() if k != "reply"}),))
        except sqlite3.Error as exc:  # not forgotten: then not sent either
            log.warning("offset: %s", type(exc).__name__)
            s.pop("reply")
    if (not isinstance(s, dict) or type(s.get("next")) is not int or type(s.get("at")) is not int
            or s.get("bot") != cfg.bot_token.split(":")[0] or not -300 <= (age := time.time() - s["at"]) <= OFFSET_KEEP):
        return 0, None
    if isinstance(vids, list):
        _video_seen.update(i for i in vids if type(i) is int)
    _replay = s["next"] if s.get("busy") else None
    reply = s["reply"] if age <= FRESH and isinstance(s.get("reply"), dict) else None
    if reply and "sealed_login" in reply:
        # Old deploys persisted a return link and buttons; never replay that obsolete reply.
        reply = None
    if reply and (eid := _receipt_event(cfg, con, s["next"] - 1)) and not _has_ticket(con, eid, reply.get("chat_id")):
        reply = None
    return s["next"], reply


async def _drain() -> None:
    """After stop(): jobs spawned beside the ears (tgc.spawn: /all, swear warnings, group videos, the AI's looks) finish
    until the deadline; the rest are cancelled. None runs again: their updates are done (an /all cut short calls nobody
    twice, a group video isn't sent twice)."""
    while (pending := [t for t in tgc._tasks if not t.done()]) and (left := _stop_by - time.monotonic()) > 0:
        await asyncio.wait(pending, timeout=left)
    if pending := [t for t in tgc._tasks if not t.done()]:
        log.warning("stop: %d jobs cut", len(pending))
        for t in pending:
            t.cancel()
        await asyncio.gather(*pending, return_exceptions=True)


async def _wind_down(calm: list[asyncio.Task], rest: list[asyncio.Task]) -> None:
    """A child of run()'s group: at stop(), the ears, the postman and the birthday greetings end their update or message by themselves (until the
    deadline); the loops that start over anyway (videos, translations, the mirror, the chat sync) are cancelled."""
    await _stop.wait()
    for t in rest:
        t.cancel()
    _, late = await asyncio.wait(calm, timeout=max(0.0, _stop_by - time.monotonic()))
    for t in late:
        log.warning("stop: cut %s", t.get_coro().__name__)
        t.cancel()


async def _checkout_watch(cfg: Config, http: httpx.AsyncClient, offset: int, done: asyncio.Event) -> None:
    """Telegram allows 10 s for a pre-checkout and a batch can spend longer on one receipt's OCR, so while a batch runs
    this looks for new ones. getUpdates at the batch's own offset confirms nothing (they all come again to the next
    round, which only skips the answered ones), and it never overlaps the long poll: hear waits for this to end."""
    while not await _nap(PEEK, done):
        try:
            # ponytail: getUpdates hands out the first 100 pending updates, so a pre-checkout behind a backlog of 100+ can
            # miss its 10 s and the donor taps again; upgrade: a webhook (a look past the batch would confirm what it hasn't run)
            r = await http.get(f"https://api.telegram.org/bot{cfg.bot_token}/getUpdates", params={"offset": offset, "timeout": 0, "allowed_updates": _wanted(cfg)})
            updates = r.json().get("result") or []
            if not _stopping():  # a video started now would be cut by the drain and then skipped as seen; the next process starts it
                _start_videos(cfg, http, updates)
            await _checkouts(cfg, http, updates)
        except Exception as exc:  # noqa: BLE001 - hear awaits this: nothing here may cost the batch its offset
            log.warning("checkouts: %s", type(exc).__name__)


def _locked(exc: sqlite3.Error) -> bool:
    if not isinstance(exc, sqlite3.OperationalError):
        return False
    if (code := getattr(exc, "sqlite_errorcode", None)) is not None:
        return (code & 0xff) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)
    return str(exc) in ("database is busy", "database is locked", "database table is locked", "database schema is locked")


def _disk(exc: sqlite3.Error) -> bool:
    """The disk's trouble (full, failing, read-only), not the statement's."""
    if (code := getattr(exc, "sqlite_errorcode", None)) is not None:
        return (code & 0xff) in (sqlite3.SQLITE_FULL, sqlite3.SQLITE_IOERR, sqlite3.SQLITE_READONLY, sqlite3.SQLITE_CANTOPEN)
    return str(exc) == "database or disk is full"


async def hear(cfg: Config, http: httpx.AsyncClient, offset: int) -> int:
    """One long poll: answers what came and returns the next offset (the same one when the round failed). Each update
    handled is stored (_save) before the next starts; after stop() the poll ends at once and a batch at its next update."""
    from .bot_dm import _file, _forward, _fwd_find, _lang, _receipt, _reply, _sched_file, _schedule, _suggest, _tapped, _welcome, announcement, fwd_asked  # here: they import bot.py
    from .bot_groups import _discussion_bg, _event_copy, _group, _member, _seen, _swear
    global _replay
    try:
        r = await _or_stop(http.get(f"https://api.telegram.org/bot{cfg.bot_token}/getUpdates",
                                    params={"offset": offset, "timeout": WAIT, "allowed_updates": _wanted(cfg)}, timeout=WAIT + 10))
        if r is None:  # stopped while waiting: nothing of this poll is confirmed, the next process gets it all
            return offset
        answer = r.json()
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("ears: %s", type(exc).__name__)
        await _nap(5)
        return offset
    if not answer.get("ok"):  # 409: a webhook is set elsewhere, so this bot's messages go there; say so, now and then
        log.warning("ears: %s", str(answer.get("description", r.status_code))[:200])
        await _nap(60)
        return offset
    batch = answer["result"]
    if _stopping():  # it came as the stop did: left for the next process, unconfirmed (pre-checkouts can't wait for it)
        await _checkouts(cfg, http, batch)
        return offset
    if cfg.tiktok:
        _video_seen.intersection_update(u["update_id"] for u in batch)
        _start_videos(cfg, http, batch)
    await _checkouts(cfg, http, batch)  # Stars' pre-checkouts need no database and have 10 s to answer
    con = db.connect(cfg.db_path)
    done = asyncio.Event()
    watch = None
    try:  # the watcher only once connected: finally is what ends it, and a look alive past this round would clash with the next long poll (409)
        watch = asyncio.create_task(_checkout_watch(cfg, http, offset, done)) if batch else None
        # the forum channel's comments first: a stranger's comment is gone before anything slow in the batch runs
        if mine := [u for u in batch if tgc.ours(cfg, u)]:
            try:
                await tgc.gate(cfg, http, con, mine)
            except Exception as exc:  # noqa: BLE001 - the rest of the batch still goes
                log.warning("tgc: %s", type(exc).__name__)
        # guarded join requests next, before anything slow (10 s to answer) and before the ban skip (guard_join declines)
        for upd in batch:
            if (upd.get("chat_join_request") or {}).get("query_id"):
                try:
                    await _join(cfg, http, con, upd["chat_join_request"])
                except Exception as exc:  # noqa: BLE001 - the rest of the batch still goes
                    log.warning("guard: %s", type(exc).__name__)
        for upd in batch:
            if _stopping():  # the rest of the batch goes to the next process, from here
                offset = upd["update_id"]
                break
            _save(cfg, con, upd["update_id"], True)  # the ones before it done, this one started
            cut = upd["update_id"] == _replay  # the last process died in the middle of this one
            msg = {}
            # once: it may have half run when it fails, so it never runs again (a group's warnings, /all)
            once = ((upd.get("message") or upd.get("edited_message") or {}).get("chat") or {}).get("type") in ("group", "supergroup")
            retry_receipt = False  # paid: again for as long as the database is busy
            try:  # all of it: a locked database even in the ban check would replay the whole batch
                offset = upd["update_id"] + 1
                if not tgc.ours(cfg, upd) and ((upd.get("message") or {}).get("chat") or {}).get("type") in ("group", "supergroup"):
                    _seen(con, upd["message"])  # cheap, never blocks: first, so a message the swear filter deletes still counts
                if not tgc.ours(cfg, upd) and await _swear(cfg, http, con, upd.get("message") or upd.get("edited_message") or {}):
                    continue  # a club's group: a swear word, deleted (before the ban skip: the chat is everyone's)
                if "edited_message" in upd or "pre_checkout_query" in upd or tgc.ours(cfg, upd):  # edits matter only there; pre-checkouts are answered (above)
                    continue
                if cm := upd.get("chat_member"):  # a linked chat's join or leave; recorded before the offset moves on
                    try:
                        if logic.appchats.heard(con, cm):  # the app's own channel or group: Profile's two flags, nothing else kept
                            continue
                        new, where = cm.get("new_chat_member") or {}, (cm.get("chat") or {}).get("id")
                        if where and logic.chatsync.in_chat(new):  # /all's memory of who is in a club's chat (logic/chatlist.py)
                            logic.chatlist.seen(con, where, new.get("user"))
                        elif where:  # left, banned, or restricted out of it
                            logic.chatlist.unseen(con, where, int((new.get("user") or {}).get("id") or 0))
                        logic.chatsync.member_update(con, cm, upd["update_id"])
                    except sqlite3.Error as exc:
                        log.warning("chat sync: %s", type(exc).__name__)
                        if _locked(exc):
                            await asyncio.sleep(1)
                            return upd["update_id"]
                    continue
                if rc := upd.get("message_reaction_count"):
                    if (rc.get("chat") or {}).get("id") == cfg.forum_channel:
                        logic.fchannel.reacted(con, rc)
                    continue
                msg = upd.get("message") or {}
                if payment := msg.get("successful_payment"):  # before the ban skip: the Stars have arrived; no answer but Telegram's own receipt
                    try:
                        await asyncio.to_thread(logic.stars.paid, con, payment, (msg.get("from") or {}).get("id"), cfg.bot_token)
                    except sqlite3.Error as exc:
                        # not written down (busy, a full disk): this update again and nothing past it until it is, Telegram
                        # keeps it a day (paid is idempotent by the charge id). A bug would never pass: the rest go on
                        log.error("stars paid: %s", type(exc).__name__)
                        if _locked(exc) or _disk(exc):
                            await _nap(1 if _locked(exc) else PAID_AGAIN)
                            return upd["update_id"]
                    continue
                if (msg.get("chat") or {}).get("type") == "private" and str(msg.get("text") or "").split("@")[0].split()[:1] == ["/paysupport"]:  # before the ban skip: Telegram's rules want it for every payer
                    if _bot_room("support", msg["chat"]["id"]):
                        await _answer(cfg, http, _reply(msg["chat"]["id"], *texts.bot_message(_lang(con, msg), "paysupport", tg_id=msg["chat"]["id"])))
                    continue
                cq = upd.get("callback_query") or {}
                receipt_tap = str(cq.get("data") or "").startswith("rc:")
                private_file = (msg.get("chat") or {}).get("type") == "private" and _file(msg) and not _sched_file(msg)
                retry_receipt = receipt_tap or bool(private_file)
                sender = ((cq or upd.get("inline_query") or upd.get("chat_join_request") or msg).get("from") or {}).get("id")
                group = (msg.get("chat") or {}).get("type") in ("group", "supergroup")  # a group's housekeeping serves everyone in it
                if sender and not group and one(con, "SELECT 1 FROM users WHERE tg_id = ? AND banned_at IS NOT NULL", sender):
                    continue  # banned: the bot neither answers nor acts for him
                if "callback_query" in upd:
                    # cut in the middle: an offer decided, a mute's "useful" counted may have run (once is safer: a
                    # button left untouched is tapped again); receipts safely run again
                    if cut and not receipt_tap:
                        log.warning("ears: a tap cut by the last stop, skipped")
                        continue
                    once = str(cq.get("data") or "").startswith("fw:")  # as a forward below
                    if receipt_tap:
                        msg = cq.get("message") or {}
                        if (msg.get("chat") or {}).get("id") != sender:
                            msg = {}  # a receipt failure only goes to the person who pressed the button in their own chat
                    await _tapped(cfg, http, con, cq, upd["update_id"] if receipt_tap else None)
                    continue
                if "inline_query" in upd:  # "@KBTUappBot ..." typed in any chat (inline mode, BotFather /setinline)
                    if _bot_room("inline", sender):
                        await _tg(cfg, http, "answerInlineQuery", inline_answer(cfg, con, upd["inline_query"]))
                    continue
                if "chat_join_request" in upd:
                    if not upd["chat_join_request"].get("query_id"):  # a guarded one was answered above
                        await _join(cfg, http, con, upd["chat_join_request"])
                    continue
                if "my_chat_member" in upd:
                    await _member(cfg, http, con, upd["my_chat_member"])
                    continue
                if group:  # an event's group: only its linking matters
                    if cut and not msg.get("migrate_to_chat_id"):  # /all or a chat's linking may have run: never twice
                        log.warning("ears: a group command cut by the last stop, skipped")
                        continue
                    if _event_copy(cfg, msg):
                        tgc.spawn(_discussion_bg(cfg, http, msg), "events")
                    else:
                        await _group(cfg, http, con, msg)
                    continue
                # a receipt is taken even if it waited (the hold decides); a stale hello isn't answered (FRESH)
                # chats a message links to (typed or forwarded; a photo or a file is a receipt unless forwarded); a
                # forwarded announcement first: its links and its poster are the event's, not a chat or a receipt
                forwarded = announcement(msg)
                fwd = None if forwarded else fwd_asked(msg)
                schedule = _sched_file(msg)
                file = _file(msg) if not schedule else None
                suggest = not (forwarded or fwd) and (msg.get("chat_shared") or
                    (msg.get("forward_origin") or not file) and not schedule and logic.chat_links(msg))
                receipt_msg = file and not (forwarded or fwd or suggest)
                once = bool(forwarded or suggest)  # their claims are in the database: a second run would answer something else
                retry_receipt = bool(receipt_msg)
                # a forwarded announcement has its own day cap (fwdev.FWD_MAX): a leader's batch of posts isn't a flood
                if (msg.get("chat") or {}).get("type") == "private" and not (receipt_msg or forwarded) and not _bot_room("private", msg["chat"]["id"]):
                    continue
                if forwarded:
                    if cut:  # its draft may be made already: the post's own key answers a forward again, never twice
                        log.warning("ears: a forward cut by the last stop, skipped")
                        continue
                    try:
                        body = await _forward(cfg, http, con, msg)
                    except Exception as exc:  # an error never records the forwarded message; the catch-all answers
                        log.warning("forward: %s", type(exc).__name__)
                        raise
                elif fwd:
                    body = _fwd_find(con, msg, fwd)
                elif suggest:
                    try:
                        body = await _suggest(cfg, http, con, msg)
                    except Exception:  # a full disk, a broken picture: the catch-all answers, never stuck on this update
                        log.exception("suggest")
                        raise
                elif receipt_msg:
                    body = await _receipt(cfg, http, con, msg, update_id=upd["update_id"])
                elif schedule:
                    body = await _schedule(cfg, http, con, msg) if cfg.enable_timetable else None
                else:
                    body = await asyncio.to_thread(_welcome, con, cfg, msg)  # a sign-in writes: lock waits off the loop
                if body:
                    # writing to the bot unblocks it; best effort: a busy database must not turn work already done into "failed"
                    db.maybe(con, con.execute, f"UPDATE users SET can_dm = 1 WHERE tg_id = ? AND NOT ({logic.account.deletion.EMPTIED})", (body["chat_id"],), ms=1000)
                    _save(cfg, con, offset, False, body)  # the work is done: a stop now costs at most the answer, which the next process sends
                    await _answer(cfg, http, body, upd["update_id"])
            except Exception as exc:  # one update that breaks (a page the parser chokes on) never stops the bot for everyone
                log.warning("ears: %s", type(exc).__name__)  # the type only: never a page's words
                if _locked(exc) and (retry_receipt or not once and _busy[0] != upd["update_id"]):
                    # a busy database: this update again next round, once: each run may hold everyone for the lock's 15 s
                    _busy[0] = upd["update_id"]
                    await asyncio.sleep(1)
                    return upd["update_id"]
                # a person in a private chat always hears that it failed and what to do (a receipt unanswered: paid, no seat)
                if not isinstance(exc, httpx.HTTPError) and (msg.get("chat") or {}).get("type") == "private":
                    kind = "sched_bad" if cfg.enable_timetable and _sched_file(msg) else "bot_failed"
                    try:
                        await _answer(cfg, http, _reply(msg["chat"]["id"], *texts.bot_message(_lang(con, msg), kind)))
                    except Exception as again:
                        log.warning("ears: %s", type(again).__name__)
        if batch:
            _save(cfg, con, offset, False)
        if _replay is not None and _replay < offset:
            _replay = None
    finally:
        done.set()
        if watch:
            await watch
        con.close()
    return offset


async def _ears(cfg: Config, http: httpx.AsyncClient) -> None:
    """Until stop(): from where the last process stopped (_resume), the answers it was left with first."""
    with contextlib.closing(db.connect(cfg.db_path)) as con:
        late = _take_late(cfg, con)
        offset, reply = _resume(cfg, con)
    for item in late:
        _wait_for(cfg, http, item, 0)
    if reply:
        await _answer(cfg, http, reply, offset - 1)
    while not _stopping():
        try:
            offset = await hear(cfg, http, offset)
        except Exception:  # a bug in one round must not stop the ears
            log.exception("ears round")
            await _nap(5)
    # stopped between updates: once more, waiting longer (the drain has time), so a write the batch skipped on a busy
    # database doesn't leave an answer to send again or a finished update marked started (an update a retry path left
    # unfinished runs again either way)
    with contextlib.closing(db.connect(cfg.db_path)) as con:
        _save(cfg, con, offset, False, ms=3000)


async def _postman(cfg: Config, http: httpx.AsyncClient) -> None:
    from .outbox import send_due  # here, not at the top: outbox imports bot.py's plumbing
    while not _stopping():
        try:
            await send_due(cfg, http)
        except Exception:  # a bug in one round must not stop the postman
            log.exception("bot round")
        await _rest(cfg)


async def _rest(cfg: Config) -> None:
    """POLL between rounds, cut short by a forum post or comment newly let out: open phones show it once it is sent. One
    the last round couldn't send (a flood wait) waits POLL as ever."""
    if not (cfg.enable_forum and cfg.forum_channel):
        await _nap(POLL)
        return
    try:
        with contextlib.closing(db.connect(cfg.db_path)) as con:
            had = logic.fchannel.waiting(con)
            for _ in range(round(POLL / LOOK)):
                if await _nap(LOOK) or logic.fchannel.waiting(con) - had:
                    return
    except sqlite3.Error as exc:
        log.warning("forum look: %s", type(exc).__name__)
        await _nap(POLL)


async def _call(cfg: Config, http: httpx.AsyncClient, method: str, params: dict, gap: float = SYNC_GAP) -> dict | None:
    """_tg paced beside the ears (the chat sync, /all): a 429 waits as told; None: the network, or still too fast."""
    for _ in range(5):
        await asyncio.sleep(gap)
        try:
            r = await _tg(cfg, http, method, params)
            answer = r.json()
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("%s: %s", method, type(exc).__name__)  # the type only: the URL holds the token
            await asyncio.sleep(10)  # the network: again in a while, not in a tight loop
            return None
        if r.status_code != 429:
            return answer
        await asyncio.sleep(float((answer.get("parameters") or {}).get("retry_after", 5)))
    return None


async def _chat_sync(cfg: Config, http: httpx.AsyncClient) -> None:
    """Clubs mirrored from their chats (CHAT_SYNC, logic/chatsync.py): the sweeps, a step at a time at about 4 calls a
    second; a 429 waits as told. Never inside a request or the postman."""
    bot_id, call = int(cfg.bot_token.split(":")[0]), functools.partial(_call, cfg, http)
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
                await _tg(cfg, http, "setMyCommands", {
                    "scope": {"type": scope}, **({} if lang == "en" else {"language_code": lang}),
                    "commands": [{"command": c, "description": d} for c, d in cmds]})
            except httpx.HTTPError:
                log.warning("setMyCommands failed")  # the menu waits for the next start; the bot works without it
    # "add to group as admin" opens with every right on: a link's admin= can't turn on tags or join requests on iOS
    rights = {f"can_{r}": True for r in ("manage_chat", "delete_messages", "manage_video_chats", "restrict_members",
              "promote_members", "change_info", "invite_users", "post_stories", "edit_stories", "delete_stories",
              "pin_messages", "manage_topics", "manage_tags")}
    try:
        res = await _tg(cfg, http, "setMyDefaultAdministratorRights", {"rights": {"is_anonymous": False, **rights}})
        log.warning("default admin rights: %s", res.text[:200])
    except httpx.HTTPError:
        log.warning("setMyDefaultAdministratorRights failed")


async def run(cfg: Config) -> None:
    """Forever, in one process: every worker (and, during a deploy, the other container) waits on a lock file next to
    the database, and whoever holds it is the postman, since Telegram's rate limit is the bot's, not a worker's; if
    that process dies, the lock goes with it and another takes over within seconds. Then the outbox, every few
    seconds, and the ears (one poller at a time: Telegram refuses a second). Until stop(): what is under way finishes
    (DRAIN), and only then is the lock let go, so the next leader starts where this one stopped (_resume)."""
    global _stop, _stop_by
    if not _stopping():
        _stop, _stop_by = asyncio.Event(), float("inf")
    try:
        await _lead(cfg)
    finally:
        _stop = None


async def _lead(cfg: Config) -> None:
    from . import bday_send  # it imports this module
    from .logic import fchannel_plus

    with open(f"{cfg.db_path}.bot.lock", "w") as lock:
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if _stopping():
                    return
                await _nap(5)
        log.warning("postman in process %d", os.getpid())  # one line per start (warning: the level the container's log keeps)
        log.warning("receipts ocr: %s", await asyncio.to_thread(receipt.ready))
        try:
            async with httpx.AsyncClient(timeout=15) as http:
                await load_pack(cfg, http)
                await _commands(cfg, http)
                # a failing child takes its siblings down, all awaited, then they start again under the same lock: no
                # poller outlives leadership (a plain gather leaves them running after the lock is let go)
                while not _stopping():
                    try:
                        async with asyncio.TaskGroup() as tg:
                            calm = [tg.create_task(_postman(cfg, http)), tg.create_task(_ears(cfg, http)), tg.create_task(bday_send.run(cfg, http))]
                            rest = [tg.create_task(job) for job in (_videos(cfg), _translator(cfg), _userbot(cfg),
                                                                    *([_chat_sync(cfg, http)] if cfg.chat_sync else []))]
                            if cfg.forum_plus and cfg.forum_channel:
                                rest.append(tg.create_task(fchannel_plus.run(cfg, http)))
                            tg.create_task(_wind_down(calm, rest))
                    except Exception:  # noqa: BLE001 - restarted under the same lock; a cancel (shutdown) goes through
                        log.exception("bot children")
                        await _nap(5)
                await _drain()  # inside: the jobs still use this client
                _keep_late(cfg)
        finally:
            await mtbot.close()  # the bot's MTProto session goes before the lock does
