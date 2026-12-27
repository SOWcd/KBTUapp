"""The bot, inside the web app's event loop (app.py lifespan): the Telegram call (_tg, _call), the leader's lock, the
stop and the postman's loop. The areas live beside it and import this module's plumbing:

- bot_ears.py, the ears: the long poll, each update to its area, the stored offset, Stars' pre-checkouts.
- bot_inline.py, inline mode ("@KBTUappBot <words>" in any chat).
- bot_jobs.py, the loops beside them: the chat sync, event videos, translations, the channel mirror, the "/" menu.
- outbox.py, the postman: sends what logic.notify() queued in bot_outbox (_postman runs its send_due).
- bot_dm.py, private chats: whatever someone writes to the bot (/start first of all) is answered with what the
  app is and a button into it; a receipt (Kaspi's PDF or a picture) goes to the sender's seat on hold.
- bot_groups.py, group chats: the cards, /all, plans; bot_swear.py the swear filter; bot_video.py the video replies.
- chores.py, the postman's chores: the backup, the retention sweep, the chats' cards, the userpics.
No KBTU session outlives a request, so the bot keeps none to refresh schedules with."""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import json
import fcntl
import logging
import os
import re
import sqlite3
import time

import httpx

from . import mtbot, receipt, tgc, db, logic
from .config import Config
from .logic import one

log = logging.getLogger("kbtu.bot")

POLL = 2                    # seconds between outbox checks
LOOK = 0.4                  # seconds between looks for a forum post to send, inside POLL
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
_stop: asyncio.Event | None = None  # run()'s, while it runs; set by stop()
_stop_by = float("inf")     # time.monotonic() when the drain ends
_late: list[dict] = []  # answers Telegram turned away for now (_answer's items): tried again by _again, or by the next process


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
    if fancy is not body and fancy[key] != body[key] and r.status_code == 400 and re.search(r"emoji|entit", str(r.json().get("description")), re.I):
        r = await post(body)
        if r.status_code == 200:  # it was the emoji: the pack goes off (broken HTML fails plain too and leaves it on)
            log.warning("emoji pack refused")  # Telegram's error may quote the message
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
    from .bot_ears import _ears  # here: they import this module
    from .bot_jobs import _chat_sync, _commands, _translator, _userbot, _videos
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
