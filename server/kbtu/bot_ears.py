"""The bot's ears (bot.py runs them): the long poll and each update handed to its area, where they are (meta bot_offset)
so a deploy neither loses nor repeats one, Stars' pre-checkouts answered within their 10 s, and join requests."""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import sqlite3
import time
from collections import deque

import httpx

from . import bot, bot_inline, db, logic, texts, tgc
from .config import Config
from .logic import one, rows
from .bot import _answer, _bot_room, _disk, _has_ticket, _receipt_event, _wait_for

log = logging.getLogger("kbtu.bot")

PEEK = 2                    # seconds between looks for Stars' pre-checkouts while a batch of updates runs (_checkout_watch)
CHECKOUT_HTTP = 3          # one answerPreCheckoutQuery at most: answers go in turn, so a hung one eats its neighbours' 10 s
CHECKOUT_RETRY = 1         # seconds between rounds of retries of the answers that failed
CHECKOUT_WINDOW = 8        # stop retrying after this: Telegram allows 10 s, and a try started later would land too late
_checked: deque[str] = deque(maxlen=256)  # pre-checkouts already answered: the look and the next round see the same ones
WAIT = 25                   # getUpdates: Telegram holds the request this long while nobody writes
OFFSET_KEEP = 86400         # a stored offset older than this isn't trusted: Telegram keeps updates a day (and picks random ids after a week of silence)
_replay: int | None = None  # the update the last process died in the middle of (stored busy): handled again only where that is safe


async def _join(cfg: Config, http: httpx.AsyncClient, con, req: dict) -> None:
    """A join request to an event's group: those signed up (and volunteers, the team) in, the rest declined. A club's
    chat linked in the app (the bot an admin that may add members): a confirmed student in, a banned person out, anyone
    else left to the chat's admins. In a chat
    whose guard bot we are (a query_id, answered within 10 s): a student in at once, a stranger gets the app to sign up
    (POST /api/guard lets them in after), a banned person out."""
    chat, who = req["chat"]["id"], req["from"]["id"]
    if qid := req.get("query_id"):
        d = logic.guard_join(con, chat, who)
        url = f"https://{cfg.domain}/?startapp=gq_{logic.guard_token(bot.guard_key(cfg), chat, who, qid)}"
        r = await bot._tg(cfg, http, "sendChatJoinRequestWebApp" if d == "app" else "answerChatJoinRequestQuery",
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
    await bot._tg(cfg, http, f"{'approve' if ok else 'decline'}ChatJoinRequest", {"chat_id": chat, "user_id": who})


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
    from .bot_video import _video_updates  # here: it imports bot.py
    before = set(bot._video_seen)
    _video_updates(cfg, http, updates)
    if bot._video_seen <= before:
        return
    try:
        with contextlib.closing(db.connect(cfg.db_path)) as con:  # its own: the batch's may be inside a thread's transaction right now
            _meta(con, "bot_videos", sorted(bot._video_seen))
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
        bot._video_seen.update(i for i in vids if type(i) is int)
    _replay = s["next"] if s.get("busy") else None
    reply = s["reply"] if age <= bot.FRESH and isinstance(s.get("reply"), dict) else None
    if reply and "sealed_login" in reply:
        # Old deploys persisted a return link and buttons; never replay that obsolete reply.
        reply = None
    if reply and (eid := _receipt_event(cfg, con, s["next"] - 1)) and not _has_ticket(con, eid, reply.get("chat_id")):
        reply = None
    return s["next"], reply


async def _checkout_watch(cfg: Config, http: httpx.AsyncClient, offset: int, done: asyncio.Event) -> None:
    """Telegram allows 10 s for a pre-checkout and a batch can spend longer on one receipt's OCR, so while a batch runs
    this looks for new ones. getUpdates at the batch's own offset confirms nothing (they all come again to the next
    round, which only skips the answered ones), and it never overlaps the long poll: hear waits for this to end."""
    while not await bot._nap(PEEK, done):
        try:
            # ponytail: getUpdates hands out the first 100 pending updates, so a pre-checkout behind a backlog of 100+ can
            # miss its 10 s and the donor taps again; upgrade: a webhook (a look past the batch would confirm what it hasn't run)
            r = await http.get(f"https://api.telegram.org/bot{cfg.bot_token}/getUpdates", params={"offset": offset, "timeout": 0, "allowed_updates": _wanted(cfg)})
            updates = r.json().get("result") or []
            if not bot._stopping():  # a video started now would be cut by the drain and then skipped as seen; the next process starts it
                _start_videos(cfg, http, updates)
            await _checkouts(cfg, http, updates)
        except Exception as exc:  # noqa: BLE001 - hear awaits this: nothing here may cost the batch its offset
            log.warning("checkouts: %s", type(exc).__name__)


async def hear(cfg: Config, http: httpx.AsyncClient, offset: int) -> int:
    """One long poll: answers what came and returns the next offset (the same one when the round failed). Each update
    handled is stored (_save) before the next starts; after stop() the poll ends at once and a batch at its next update."""
    from .bot_dm import _file, _forward, _fwd_find, _lang, _receipt, _reply, _sched_file, _schedule, _suggest, _tapped, _welcome, announcement, fwd_asked  # here: they import bot.py
    from .bot_groups import _discussion_bg, _event_copy, _group, _member, _seen
    from .bot_swear import _swear
    global _replay
    try:
        r = await bot._or_stop(http.get(f"https://api.telegram.org/bot{cfg.bot_token}/getUpdates",
                                    params={"offset": offset, "timeout": WAIT, "allowed_updates": _wanted(cfg)}, timeout=WAIT + 10))
        if r is None:  # stopped while waiting: nothing of this poll is confirmed, the next process gets it all
            return offset
        answer = r.json()
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("ears: %s", type(exc).__name__)
        await bot._nap(5)
        return offset
    if not answer.get("ok"):  # 409: a webhook is set elsewhere, so this bot's messages go there; say so, now and then
        log.warning("ears: %s", str(answer.get("description", r.status_code))[:200])
        await bot._nap(60)
        return offset
    batch = answer["result"]
    if bot._stopping():  # it came as the stop did: left for the next process, unconfirmed (pre-checkouts can't wait for it)
        await _checkouts(cfg, http, batch)
        return offset
    if cfg.tiktok:
        bot._video_seen.intersection_update(u["update_id"] for u in batch)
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
            if bot._stopping():  # the rest of the batch goes to the next process, from here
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
                        if bot._locked(exc):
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
                        if bot._locked(exc) or _disk(exc):
                            await bot._nap(1 if bot._locked(exc) else PAID_AGAIN)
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
                        await bot._tg(cfg, http, "answerInlineQuery", bot_inline.inline_answer(cfg, con, upd["inline_query"]))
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
                if bot._locked(exc) and (retry_receipt or not once and _busy[0] != upd["update_id"]):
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
        late = bot._take_late(cfg, con)
        offset, reply = _resume(cfg, con)
    for item in late:
        _wait_for(cfg, http, item, 0)
    if reply:
        await _answer(cfg, http, reply, offset - 1)
    while not bot._stopping():
        try:
            offset = await hear(cfg, http, offset)
        except Exception:  # a bug in one round must not stop the ears
            log.exception("ears round")
            await bot._nap(5)
    # stopped between updates: once more, waiting longer (the drain has time), so a write the batch skipped on a busy
    # database doesn't leave an answer to send again or a finished update marked started (an update a retry path left
    # unfinished runs again either way)
    with contextlib.closing(db.connect(cfg.db_path)) as con:
        _save(cfg, con, offset, False, ms=3000)
PAID_AGAIN = 10             # seconds before a payment that couldn't be written down (a full disk) is tried again
_busy: list[int] = [0]      # the update a locked database stopped, already given its second run
