"""The postman: sends what logic.notify() queued in bot_outbox, as server templates (texts/) in the user's
language with a button into the app; only to users who let the bot write (can_dm). A user who blocked the bot loses
can_dm until Telegram says otherwise. bot.py's _postman runs send_due every POLL seconds, in the worker that leads.
Transport errors after the request went out, and a 5xx to a new message, leave contact_ask, birthday, an answer's notice, a dated important post's and tgc_* lost: Telegram may
already have accepted them (an edit answered 5xx is tried again). Other kinds use
at-least-once delivery after the lease expires, so a lost response can mean a duplicate. A worker crash also
leaves its leases available for retry. Pen pal and answer invitations are consumed before the network call:
even a crash or a refused request never retries them."""
from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import time
from collections.abc import Awaitable, Callable
from pathlib import Path

import anyio.to_thread
import httpx

from . import casting, db, logic, outbox_chores, push, restore, texts, tgc
from .bot import _locked, _nap, _refused, _send, _stopping, _tg
from .bot_dm import _feedback_buttons
from .bot_groups import may_invite
from .config import Config
from .logic import bday, birthdays, chess, friend_contact, fchannel_answers, fchannel_hot, fchannel_notices, gpaquest_notices, newcomer_notices, newsfeed, notifications, now, one, rows, stats
from .logic.core import day_start, night
from .outbox_render import render as _render

log = logging.getLogger("kbtu.bot")

GAP = 0.04                  # the postman's sends start this far apart: ≤ 25 a second overall (Telegram allows about 30)
SENDERS = 25                # chats the postman writes to at once (one message per chat at a time): its answers take a while
BATCH = 200                 # queued messages read at once; a full batch is followed by the next in the same round
LEASE = 60                  # a taken message is free again after this, if its postman died or the network was down
# automatic, non-urgent notices: held through the night (logic.core.night) and for an hour after an owner's broadcast
# reached the person (owner, Dec 9: 443 fch_hot at 23:35 right after a broadcast). Every other kind goes on time:
# reminders, door and tickets, codes, replies to the person's own action, an answer to their words (owner, Dec 30), staff work, the broadcast itself.
QUIET = frozenset({"fch_hot", "fch_reactions", "fch_answer", "fch_pick", "friend_contact_ask", "friend_contact_yes", "friend_new", "friend_request", "friend_invite",
                   "birthday", "achievement", "new_event", "casting_open", "round_open", "auto_event", "group_event",
                   "chat_suggested", "memo_ready", "penpal_invite", "rate", "broadcast", "photo_report", "probation_passed",
                   # a club's Secret Santa deadline or draw at midnight, an interview nudge 48 h after a late invite, and the
                   # daily sweeps' saved-tomorrow / place-to-be-named lists caught up after downtime: none is urgent at night
                   "santa_open", "santa_soon", "santa_nudge", "santa_drawn", "round_iv_nudge", "saved_tomorrow", "place_tba", "outside_new",
                   "important_news", "important_last", "newcomer_day2", *gpaquest_notices.OUTBOX, *logic.credits.NOTICES})
LOW_PRIORITY = QUIET | {"app_broadcast"}
AFTER_BROADCAST = 3600
# a broadcast template's picture (admin broadcast): texts/images/<template>.png, sent as a photo with the text as its
# caption; uploaded once per process, then its Telegram file_id (a deploy that changes the file restarts the process)
PICTURES = Path(texts.__file__).parent / "images"
CAPTION = 1024              # Telegram's caption limit; a longer text goes without its picture (admin broadcast refuses it)
_photo_ids: dict[Path, str] = {}
MARK_AGAIN = (1, 3)         # a delivered message's mark waits out a busy database this many more times (each up to BUSY_MS): then it stays held (_attempt)


def picture(name: str) -> Path | None:
    p = PICTURES / f"{name}.png"
    return p if p.is_file() else None


async def _photo(send: Callable, upload: asyncio.Lock, body: dict, m, pic: Path) -> httpx.Response | None:
    """body as a photo message: the cached file_id, or the file uploaded once while the other chats wait for its id."""
    async with upload:
        if pic not in _photo_ids:
            r = await send({**body, "photo": "attach://picture"}, m, {"picture": (pic.name, pic.read_bytes(), "image/png")})
            if r is not None and r.status_code == 200 and (sizes := r.json().get("result", {}).get("photo")):
                _photo_ids[pic] = sizes[-1]["file_id"]
            return r
    return await send({**body, "photo": _photo_ids[pic]}, m)


def _due(con) -> list:
    # the partial index outbox_todo (migration 109), named: else the planner picks outbox_due, which walks every failed row
    # pushable: this person's notifications go to the app (push.py): a live token, and the app picked in Settings (or
    # no Telegram to write to)
    t = now()
    due = f"""SELECT b.*, u.tg_id, u.lang, u.can_dm, u.banned_at,
        {push.LIVE.format("b.user_id")} AND (u.notify_via = 'app' OR u.can_dm = 0) AS pushable
        FROM bot_outbox b INDEXED BY outbox_todo JOIN users u ON u.id = b.user_id
        WHERE b.sent_at IS NULL AND b.error IS NULL AND b.send_after <= ?"""
    low = ",".join("?" for _ in LOW_PRIORITY)
    # Bring along any older due rows in the same chat, so priority cannot change that chat's order.
    priority = f"""(b.kind NOT IN ({low}) OR EXISTS (
        SELECT 1 FROM bot_outbox later WHERE later.user_id = b.user_id
        AND later.sent_at IS NULL AND later.error IS NULL AND later.send_after <= ?
        AND (later.send_after, later.id) > (b.send_after, b.id) AND later.kind NOT IN ({low})))"""
    order = "ORDER BY b.send_after, b.id LIMIT ?"
    args = (*push.bounds(t), t, *LOW_PRIORITY, t, *LOW_PRIORITY)
    with db.tx(con, write=False):
        first = rows(con, f"{due} AND {priority} {order}", *args, BATCH)
        if len(first) == BATCH:
            return first
        return first + rows(con, f"{due} AND NOT {priority} {order}", *args, BATCH - len(first))


def _pushes(cfg: Config, m, start) -> bool:
    """This message goes to the app instead of Telegram (push.py): a template with one way into the app (never a
    keyboard of votes or links, a forum comment's edits, or the credits' ask, which follow Telegram's own account)."""
    if m["kind"] == "apple_linked":
        return False  # a new way into the account: its Telegram hears, never the phone that was just let in
    if m["kind"] == "delete_soon" and m["can_dm"]:
        return False  # that phone may be the one asking: the account's Telegram hears of the deletion
    return push.on(cfg) and bool(m["pushable"]) and isinstance(start, str) and not m["kind"].startswith("tgc_") \
        and m["kind"] not in ("fch_comments", "credit_ask", "chess_invite", "birthday", "bday_card", "penpal_invite", "fch_answer", *chess.GAME_NOTICES, *logic.credits.NOTICES)


def _mark(con, m, sent: bool, error: str | None = None) -> None:
    # Deleting a post or account can retire this row while Telegram answers. SQLite can reuse its numeric id.
    con.execute("UPDATE bot_outbox SET sent_at = ?, error = ? WHERE id = ? AND user_id = ? AND kind = ? AND ref = ?",
                (now() if sent else None, error, m["id"], m["user_id"], m["kind"], m["ref"]))


def _attempt(con, m) -> None:
    """Off the queue before the network is asked: a worker killed before the mark, or a mark the disk has no room for,
    leaves it held (error 'attempted'), never sent twice. A send that failed while we live is put back (_release). To let a kind go after all:
    UPDATE bot_outbox SET error = NULL WHERE error = 'attempted' AND kind = ... (chores.held_day logs the counts)"""
    con.execute("""UPDATE bot_outbox SET error = 'attempted' WHERE id = ? AND user_id = ? AND kind = ? AND ref = ?
        AND sent_at IS NULL AND error IS NULL""", (m["id"], m["user_id"], m["kind"], m["ref"]))


def _release(con, m, certain: bool = False) -> None:
    if m["kind"] not in ("penpal_invite", "fch_answer", newcomer_notices.KIND, *logic.credits.NOTICES) or certain:
        con.execute("""UPDATE bot_outbox SET error = NULL WHERE id = ? AND user_id = ? AND kind = ? AND ref = ?
            AND sent_at IS NULL AND error = 'attempted'""", (m["id"], m["user_id"], m["kind"], m["ref"]))


PUSH_TRIES = 60             # a provider down this many leases (about an hour) in a row: the message is given up as no_dm


def _push_again(con, m) -> bool:
    """One more try counted on the row; False once its tries are used up."""
    return bool(con.execute("""UPDATE bot_outbox SET payload = json_set(payload, '$.push_tries', COALESCE(json_extract(payload, '$.push_tries'), 0) + 1)
        WHERE id = ? AND COALESCE(json_extract(payload, '$.push_tries'), 0) < ?""", (m["id"], PUSH_TRIES - 1)).rowcount)


def _preview(m) -> bool:
    """An explicitly requested CLI preview still reaches its recipient after they mute its category."""
    return m["kind"] == newcomer_notices.KIND and newcomer_notices.is_preview(m) or m["kind"] == "app_broadcast" and json.loads(m["payload"]).get("preview") == 1


def _take(con, m, forum_channel: bool, pushable: bool = False, enabled: bool = True, plus: bool = False):
    # The shared daily notice reservation and lease must be atomic across overlapping deploy workers.
    if m["kind"] in fchannel_hot.KINDS:
        with db.tx(con):
            return _take_tx(con, m, forum_channel, pushable, enabled, plus)
    return _take_tx(con, m, forum_channel, pushable, enabled, plus)


def _take_tx(con, m, forum_channel: bool, pushable: bool, enabled: bool, plus: bool):
    """One queued message taken and rendered, or None (the other postman has it, or it can't go: marked why).
    pushable: the app may get it (push.on and a live device), so no Telegram is no reason to drop it yet."""
    # take it first: during a deploy the old and the new container run side by side for a few seconds, and
    # both postmen see the same queue; whoever moves send_after on gets the message (back after LEASE if lost)
    t = now()
    if not con.execute("""UPDATE bot_outbox SET send_after = ? WHERE id = ? AND user_id = ? AND kind = ? AND ref = ?
                       AND send_after = ? AND sent_at IS NULL AND error IS NULL""",
                       (t + LEASE, m["id"], m["user_id"], m["kind"], m["ref"], m["send_after"])).rowcount:
        return None
    if not enabled:
        return _mark(con, m, False, "gone")
    if not m["can_dm"] and not pushable:
        return _mark(con, m, False, "no_dm")
    if m["banned_at"]:  # banned: the bot stops writing
        return _mark(con, m, False, "banned")
    try:
        if (category := notifications.CATEGORY_OF.get(m["kind"])) and not _preview(m) and not notifications.allowed(con, category, m["user_id"], m["tg_id"], pushable) \
                or m["kind"] in ("fch_comments", "fch_hot", "fch_pick", "fch_reactions", "fch_answer") and not forum_channel:
            if category and not one(con, "SELECT 1 FROM users WHERE id = ? AND tg_id = ?", m["user_id"], m["tg_id"]):
                return None  # the account moved after the batch was read; after the lease it goes to the new chat
            return _mark(con, m, False, "gone")
        after = _hold(con, m, t)
        if m["kind"] == "rate":  # a reminder queued with the old fallback may be due before ratings open
            e = one(con, "SELECT starts_at, ends_at FROM events WHERE id = ? AND ends_at IS NULL AND starts_at IS NOT NULL",
                    int(m["ref"].split(":")[1]))
            if e and logic.end_of(e) + 3600 > t:
                after = logic.end_of(e) + 3600
        if after:
            con.execute("""UPDATE bot_outbox SET send_after = ? WHERE id = ? AND user_id = ? AND kind = ? AND ref = ?
                        AND send_after = ? AND sent_at IS NULL AND error IS NULL""",
                        (after, m["id"], m["user_id"], m["kind"], m["ref"], t + LEASE))
            return None
        msg = _render(con, m, plus)
    except sqlite3.OperationalError as exc:  # busy or locked: passing, so it stays taken and goes again after its lease
        log.warning("postman: row %s kind %s render: %s", m["id"], m["kind"], type(exc).__name__)
        return None
    except Exception as exc:  # one malformed row must not cancel messages already in flight
        error = f"render: {type(exc).__name__}"
        log.warning("postman: row %s kind %s %s", m["id"], m["kind"], error)
        return _mark(con, m, False, error)
    if msg is None:
        _mark(con, m, False, "gone")
    elif m["kind"] in fchannel_hot.KINDS:
        # A separate reservation survives the lease moving or expiring. Workers may read rows in any order.
        con.execute("UPDATE bot_outbox SET payload = json_set(payload, '$.notice_at', ?) WHERE id = ?", (t, m["id"]))
    return msg


def _hold(con, m, t: int) -> int:
    """_held, and a mask's reactions late anew after it: the night's end is the same minute for all."""
    until = _held(con, m, t)
    return until + fchannel_notices.wait(con, m["ref"]) if until and m["kind"] == "fch_reactions" else until


def _held(con, m, t: int) -> int:
    """When a QUIET message may go instead of now (0: now): the night's end, or an hour after this person's broadcast
    went (one still queued for them counts as going now)."""
    if m["kind"] == "credit_ask":
        after = logic.credits.ask_after(con, m["user_id"])
        if after > t:
            return after
    if m["kind"] == "credit_shipped":
        last = one(con, """SELECT MAX(COALESCE(sent_at, json_extract(payload, '$.notice_at'),
                CASE WHEN error = 'attempted' THEN send_after END))
            FROM bot_outbox WHERE user_id = ? AND kind = 'credit_ask'""", m["user_id"])[0]
        if last and last + 86400 > t:
            return last + 86400
    if m["kind"] not in QUIET and not newsfeed.dated(m) or m["kind"] == newcomer_notices.KIND and newcomer_notices.is_preview(m):
        return 0
    if end := night(t):
        return end
    smart = fchannel_notices.enabled(con)
    # smart notices on: an anonymous post's reactions neither spend the day nor wait for it
    if m["kind"] in fchannel_hot.KINDS and not (smart and m["kind"] == "fch_reactions" and json.loads(m["payload"]).get("anon")):
        # what spends the day holds the rest back; an author's own fch_reactions waits behind any of them
        spends = f"b.kind IN {fchannel_hot.KINDS} AND {fchannel_hot._LIVE}" if m["kind"] == "fch_reactions" and not smart else fchannel_hot.SPENDS
        last = one(con, f"""SELECT MAX(COALESCE(sent_at, json_extract(payload, '$.notice_at'))) FROM bot_outbox b
            WHERE user_id = ? AND id != ? AND {spends}
            AND COALESCE(sent_at, json_extract(payload, '$.notice_at')) > ?""", m["user_id"], m["id"], t - 86400)[0]
        if last:
            return last + 86400
    b = one(con, """SELECT MAX(COALESCE(sent_at, ?)) FROM bot_outbox WHERE user_id = ? AND kind = 'app_broadcast'
        AND error IS NULL AND (sent_at IS NULL OR sent_at > ?)""", t, m["user_id"], t - AFTER_BROADCAST)[0]
    return b + AFTER_BROADCAST if b else 0


def _credit_attempt(con, m, enabled: bool = True):
    """Reserve the thank-you or name question with its final read, across workers and expired leases."""
    with db.tx(con):
        if not one(con, """SELECT 1 FROM bot_outbox WHERE id = ? AND user_id = ? AND kind = ? AND ref = ?
                AND sent_at IS NULL AND error IS NULL""", m["id"], m["user_id"], m["kind"], m["ref"]):
            return None
        fresh = _render(con, m) if enabled else None
        if fresh is None:
            _mark(con, m, False, "gone")
            return None
        if after := _hold(con, m, now()):
            con.execute("UPDATE bot_outbox SET send_after = ? WHERE id = ?", (after, m["id"]))
            return None
        con.execute("UPDATE bot_outbox SET error = 'attempted', payload = json_set(payload, '$.notice_at', ?) WHERE id = ?",
                    (now(), m["id"]))
        return fresh


def _invite_attempt(con, m, plus: bool = False) -> bool:
    """At the Telegram send slot, recheck and consume a pen pal or answer invitation before any network call.
    A lost response or worker crash may lose the invitation, but can never send a duplicate."""
    with db.tx(con):
        current = one(con, """SELECT 1 FROM bot_outbox WHERE id = ? AND user_id = ? AND kind = ?
            AND ref = ? AND error IS NULL AND sent_at IS NULL AND send_after <= ?""",
            m["id"], m["user_id"], m["kind"], m["ref"], now() + LEASE)
        if not current:
            return False  # another worker consumed or deferred it while this worker waited
        eligible = (fchannel_answers.render(con, m, plus) is not None and fchannel_answers.delivery_room(con, m["id"])) \
            if m["kind"] == "fch_answer" else logic.penpal.invite_ok(con, m["user_id"], m["tg_id"])
        if not eligible:
            _mark(con, m, False, "gone")
            return False
        if after := _hold(con, m, now()):
            con.execute("UPDATE bot_outbox SET send_after = ? WHERE id = ?", (after, m["id"]))
            return False
        con.execute("UPDATE bot_outbox SET error = 'attempted', payload = json_set(payload, '$.notice_at', ?) WHERE id = ?",
                    (now(), m["id"]))
        return True


def _news_attempt(con, m) -> bool:
    """At an important post's send slot, the app's and then Telegram's: asked again whether it still goes (the wait may be
    long), and off the queue (_attempt) in the same step."""
    with db.tx(con):
        if not one(con, """SELECT 1 FROM bot_outbox WHERE id = ? AND user_id = ? AND kind = ? AND ref = ?
                AND sent_at IS NULL AND error IS NULL""", m["id"], m["user_id"], m["kind"], m["ref"]):
            return False
        if newsfeed.notice(con, m["user_id"], int(m["ref"].split(":")[1]), m["kind"]) is None:
            _mark(con, m, False, "gone")
            return False
        if after := _hold(con, m, now()):
            con.execute("UPDATE bot_outbox SET send_after = ? WHERE id = ?", (after, m["id"]))
            return False
        _attempt(con, m)
        return True


def _newcomer_attempt(con, m, text: str) -> bool:
    """Recheck at the actual transport slot, then consume before calling it: even a crash never retries this notice."""
    with db.tx(con):
        if not one(con, """SELECT 1 FROM bot_outbox WHERE id = ? AND user_id = ? AND kind = ? AND ref = ?
                AND sent_at IS NULL AND error IS NULL""", m["id"], m["user_id"], m["kind"], m["ref"]):
            return False
        fresh = newcomer_notices.render(con, m)
        if not fresh or fresh[0] != text or not _preview(m) and not notifications.allowed(con, "nForumHot", m["user_id"], m["tg_id"], bool(m["pushable"])):
            _mark(con, m, False, "gone")
            return False
        if after := _hold(con, m, now()):
            con.execute("UPDATE bot_outbox SET send_after = ? WHERE id = ?", (after, m["id"]))
            return False
        con.execute("UPDATE bot_outbox SET error = 'attempted', payload = json_set(payload, '$.notice_at', ?) WHERE id = ?", (now(), m["id"]))
        return True


def _pushed(con, m, at: int | None = None) -> None:
    """Delivered (to the iPhone app now, or to Telegram at its date): marked sent and counted in its category."""
    with db.tx(con):
        _mark(con, m, True)
        if category := notifications.CATEGORY_OF.get(m["kind"]):
            notifications.delivered(con, category, at or now())
        if m["kind"] == fchannel_notices.KIND:
            fchannel_notices.delivered(con, m["user_id"])
        if m["kind"] == newcomer_notices.KIND and not newcomer_notices.is_preview(m):
            stats.bump(con, "newcomer.sent")


def _answered(con, m, status: int, answer: dict) -> None:
    with db.tx(con):  # all or nothing: a busy database rolls it back and _marked runs it again
        _answered_tx(con, m, status, answer)


def _answered_tx(con, m, status: int, answer: dict) -> None:
    if answer.get("ok"):
        if m["kind"] == "contact_ask" and (mid := (answer.get("result") or {}).get("message_id")):
            logic.subjects.offer_delivered(con, int(m["ref"].split(":")[1]), m["user_id"], m["tg_id"], mid)
        if m["kind"] in notifications.CATEGORY_OF:
            result = answer.get("result")
            _pushed(con, m, result.get("date") if isinstance(result, dict) else None)
        else:
            _mark(con, m, True)
        tgc.sent(con, m, answer)
    elif status == 403:  # blocked the bot or never started it
        con.execute("UPDATE users SET can_dm = 0 WHERE id = ?", (m["user_id"],))
        _mark(con, m, False, "blocked")
    else:
        _mark(con, m, False, str(answer.get("description", status))[:200])


async def send_due(cfg: Config, http: httpx.AsyncClient) -> None:
    con = db.connect(cfg.db_path)  # one connection, used by one thread at a time (check_same_thread=False)
    try:
        await outbox_chores.run(cfg, http, con)
        while db.room(cfg.db_path) and not restore.pending(con):  # batch after batch while the queue stays full (a broadcast)
            due = await anyio.to_thread.run_sync(_due, con)
            if not await _batch(cfg, http, con, due) or len(due) < BATCH:
                return
            await outbox_chores.forum(cfg, http, con)  # a post written during a broadcast doesn't wait for its end
    finally:
        con.close()


async def _batch(cfg: Config, http: httpx.AsyncClient, con, due: list) -> bool:
    """One batch side by side: up to SENDERS chats at once, one message per chat at a time and in the queue's order,
    the sends started GAP apart overall. False: stop the round (stop(), the network or a 429)."""
    lock, gate, halt, upload = asyncio.Lock(), asyncio.Semaphore(SENDERS), asyncio.Event(), asyncio.Lock()
    nxt = time.monotonic()
    telegram_gate, next_telegram = asyncio.Lock(), nxt

    async def turn() -> bool:  # this send's slot, GAP after the one before; False: the round is over
        nonlocal nxt
        at = max(nxt, time.monotonic())
        nxt = at + GAP
        await asyncio.sleep(at - time.monotonic())
        return not (halt.is_set() or _stopping())  # between messages: one cut mid-send stays held (_attempt)

    async def send(body: dict, m, files: dict | None = None) -> httpx.Response | None:
        # Concurrent push failures can reach Telegram together, after their original slots.
        nonlocal next_telegram
        async with telegram_gate:
            if (delay := next_telegram - time.monotonic()) > 0:
                await asyncio.sleep(delay)
            async with lock:
                if halt.is_set():
                    return None  # no new Telegram sends after a 429 or transport failure
                if not one(con, "SELECT 1 FROM users WHERE id = ? AND tg_id = ?", m["user_id"], body["chat_id"]):
                    return None  # an account can move while waiting for its Telegram send slot
                if m["kind"] in (*logic.credits.NOTICES, "credit_ask"):
                    fresh = _credit_attempt(con, m, m["kind"] == "credit_ask" or cfg.enable_credit_thanks)
                    if fresh is None:
                        return None
                    body["text"] = fresh[0]
                    body["reply_markup"]["inline_keyboard"][0][0]["text"] = fresh[1]
                if m["kind"] in ("birthday", "bday_card") and (birthdays if m["kind"] == "birthday" else bday).render(con, m) is None:
                    _mark(con, m, False, "gone")
                    return None  # consent, friendship or the day changed while waiting for this slot
                if (m["kind"] in friend_contact.NOTICES and not friend_contact.notice_allowed(con, m)
                        or m["kind"] in gpaquest_notices.OUTBOX and not gpaquest_notices.allowed(con, m)):
                    _mark(con, m, False, "gone")
                    return None  # a yes taken back, an account on its way out or a switch off while it waited
                if m["kind"] in chess.GAME_NOTICES:
                    if not one(con, "SELECT 1 FROM bot_outbox WHERE id = ? AND sent_at IS NULL AND error IS NULL", m["id"]):
                        return None
                    if (not notifications.allowed(con, "nFriends", m["user_id"], body["chat_id"])
                            or not chess.game_notice_allowed(con, m["user_id"], int(m["ref"].split(":")[1]), m["kind"])):
                        _mark(con, m, False, "gone")
                        return None
                if m["kind"] in ("fch_answer", "fch_pick"):
                    fresh = fchannel_answers.render(con, m, cfg.forum_plus) if m["kind"] == "fch_answer" else fchannel_notices.render(con, m)
                    if fresh is None or fresh[0] != body["text"]:
                        _mark(con, m, False, "gone")
                        return None
                if m["kind"] in ("penpal_invite", "fch_answer") and not _invite_attempt(con, m, cfg.forum_plus):
                    return None
                if newsfeed.dated(m) and not _news_attempt(con, m):
                    return None
                if m["kind"] == newcomer_notices.KIND and not _newcomer_attempt(con, m, body["text"]):
                    return None
                if m["kind"] in ("fch_hot", "fch_pick", "fch_reactions"):
                    with db.tx(con):
                        if after := _hold(con, m, now()):
                            con.execute("UPDATE bot_outbox SET send_after = ? WHERE id = ? AND sent_at IS NULL AND error IS NULL", (after, m["id"]))
                            return None
                        con.execute("UPDATE bot_outbox SET payload = json_set(payload, '$.notice_at', ?) WHERE id = ?", (now(), m["id"]))
                await anyio.to_thread.run_sync(_attempt, con, m)
            next_telegram = time.monotonic() + GAP
        return await _send(cfg, http, body, files)

    async def ask(chat_id: int) -> httpx.Response | None:
        """getChat in the sends' own pace; None: the round is over."""
        nonlocal next_telegram
        async with telegram_gate:
            if (delay := next_telegram - time.monotonic()) > 0:
                await asyncio.sleep(delay)
            if halt.is_set():
                return None
            next_telegram = time.monotonic() + GAP
        return await _tg(cfg, http, "getChat", {"chat_id": chat_id})

    async def chat(ms: list) -> None:
        async with gate:
            for m in ms:
                if not await turn():
                    return
                try:
                    await _deliver(cfg, http, con, m, lock, halt, send, upload, ask)
                except Exception:  # noqa: BLE001 - one message's failure ends its own chat's turn, never its neighbours' sends
                    # (a cancelled send may have reached Telegram: it stays held, _attempt)
                    log.exception("postman: row %s kind %s", m["id"], m["kind"])
                    return

    chats: dict[int, list] = {}
    for m in due:
        chats.setdefault(m["tg_id"], []).append(m)
    async with asyncio.TaskGroup() as tg:  # chat() keeps a message's failure to itself; none outlives the connection
        for ms in chats.values():
            tg.create_task(chat(ms))
    return not (halt.is_set() or _stopping())


async def _deliver(cfg: Config, http: httpx.AsyncClient, con, m, lock: asyncio.Lock, halt: asyncio.Event,
                   send: Callable[..., Awaitable[httpx.Response | None]], upload: asyncio.Lock,
                   ask: Callable[[int], Awaitable[httpx.Response | None]]) -> None:
    """One queued message taken, sent and marked. The connection serves one thread at a time (lock), the sends run
    side by side; the network down or a 429 sets halt."""
    async with lock:
        if halt.is_set():  # while this one waited its turn at the database
            return
        kind = m["kind"]
        disabled = (
            not cfg.enable_forum and (kind.startswith(("tgc_", "fch_")) or kind in ("ask_match", "ask_hidden", "contact_ask", "contact_ok", newcomer_notices.KIND))
            or not cfg.enable_kbtu_signin and kind in ("account_moved", "sid_check", "sid_free", "id_clash", "prefill_other_id", "prefill_id_held")
            or not cfg.enable_penpal and kind.startswith("penpal_") and kind != "penpal_reported"  # staff still close the open reports
            or not cfg.enable_credit_thanks and kind in logic.credits.NOTICES
        )
        msg = await anyio.to_thread.run_sync(_take, con, m, bool(cfg.forum_channel), push.on(cfg) and bool(m["pushable"]), not disabled, cfg.forum_plus)
        if msg is None:
            return
        text, button, start = msg
    news = newsfeed.dated(m)
    newcomer = kind == newcomer_notices.KIND
    # an app's notification has one way in: the post itself; the Read button beside it is Telegram's
    way = start[0][0].get("start") if kind in newsfeed.NOTICES and isinstance(start, list) else start
    # listed by @username (admin notice): ours may be old, given up and someone else's now, so Telegram says who holds it
    if kind == "notice" and (name := json.loads(m["payload"]).get("u")):
        try:
            r = await ask(m["tg_id"])
            if r is None:
                return
            if wait := _refused(r):
                halt.set()  # again after its LEASE
                if r.status_code == 429:
                    await _nap(wait)
                return
            held = (r.json().get("result") or {}).get("username") or ""
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("postman: %s", type(exc).__name__)
            halt.set()
            return
        if held.lower() != name:
            async with lock:
                if one(con, "SELECT 1 FROM users WHERE id = ? AND tg_id = ?", m["user_id"], m["tg_id"]):  # moved since: again after its LEASE, by the new chat
                    await anyio.to_thread.run_sync(_mark, con, m, False, "username")
            return
    async with lock:
        # a phone a KBTU password joined to an account that has got rights over others since: out before it hears anything
        ended = bool(m["pushable"]) and await anyio.to_thread.run_sync(logic.account.signin.outgrown, con, m["user_id"], cfg.admins)
        to_app = not ended and _pushes(cfg, m, way)
        if to_app and newcomer:
            if not await anyio.to_thread.run_sync(_newcomer_attempt, con, m, text):
                return
        elif to_app and news:
            if not await anyio.to_thread.run_sync(_news_attempt, con, m):
                return
        elif to_app:
            await anyio.to_thread.run_sync(_attempt, con, m)
    # Only database work takes the shared lock; Apple's network waits must not hold up other chats.
    pushed = to_app and await push.deliver(cfg, con, m["user_id"], text, way, now(), lock,
        (lambda: friend_contact.notice_allowed(con, m, app=True)) if kind in friend_contact.NOTICES else
        (lambda: newcomer_notices.render(con, m) == msg) if newcomer else
        (lambda: fchannel_notices.render(con, m) == msg) if kind == "fch_pick" else
        (lambda: newsfeed.notice(con, m["user_id"], int(m["ref"].split(":")[1]), kind) is not None) if news else
        (lambda: notifications.allowed(con, "nGpaQuest", m["user_id"], m["tg_id"], True) and gpaquest_notices.allowed(con, m)) if kind in gpaquest_notices.OUTBOX else None,
        (0 if _preview(m) else day_start(now()) + 18 * 3600) if newcomer else day_start(now()) + 23 * 3600 if kind == "important_last" else 0)
    if pushed == "ok":
        await _marked(lock, _pushed, con, m)
        return
    if newcomer and pushed in ("down", "maybe"):
        await _marked(lock, _mark, con, m, False, "lost")
        return  # one attempt; an uncertain push never becomes a second notice through Telegram
    if pushed == "maybe" and (news or kind in friend_contact.NOTICES):  # an uncertain push must not duplicate the notice in Telegram
        await _marked(lock, _mark, con, m, False, "lost")
        return
    if to_app:
        async with lock:
            await anyio.to_thread.run_sync(_release, con, m, newcomer and pushed == "")
    chat = None  # "you're in": the club's own chat beside the club, unless the round has a group link of its own (its button leads there)
    if kind in ("join_decided", "round_yes") and button:
        async with lock:
            who, club = logic.Viewer(m["user_id"], "user", True), int(start.removeprefix("cl_"))
            chat = None if casting.group_link(con, who, club) else logic.chattree.main_chat(con, who, club)
        chat = chat and await may_invite(cfg, http, con, chat, lock)
    async with lock:
        if pushed in ("down", "maybe") and not m["can_dm"] and _push_again(con, m):
            return  # Apple or the push service out for a moment, and no bot to fall back on: it stays taken, again after LEASE
        if not m["can_dm"]:
            await anyio.to_thread.run_sync(_mark, con, m, False, "no_dm")
            return
        to = m["tg_id"]
        if m["kind"] == "credit_ask":  # the account may have moved since the queue was read: to its Telegram of now, or not at all
            to = logic.credits.asking(con, m["user_id"])
            if to is None:
                _mark(con, m, False, "gone")
                return
        body = {"chat_id": to, "text": text, "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}}
        if m["kind"] == "birthday":
            body["disable_notification"] = True
        if isinstance(start, list) or button:  # a whole keyboard, or one button; "start" buttons open the app there
            keys = start if isinstance(start, list) else [[{"text": button, "start": start}]]
            if chat:
                keys[0].append({"text": texts.pick(texts.CLUB_CHAT, m["lang"]), "start": f"cj_{club}"})
            body["reply_markup"] = {"inline_keyboard": [[{"text": b["text"], "url": f"https://t.me/{cfg.bot_username}?startapp={b['start']}"}
                                                         if "start" in b else b for b in row] for row in keys]}
        if category := notifications.CATEGORY_OF.get(m["kind"]):
            # The settings may have changed while the worker rendered the card.
            if not _preview(m) and not notifications.allowed(con, category, m["user_id"], to):
                if one(con, "SELECT 1 FROM users WHERE id = ? AND tg_id = ?", m["user_id"], m["tg_id"]):
                    _mark(con, m, False, "gone")  # muted; an account that moved waits for the retry to its new chat
                return
            # CLI broadcasts already carry their off vote (also on photos); all other optional notices
            # use the shared off/undo row. Both update the same Settings preference.
            if m["kind"] != "app_broadcast":
                body.setdefault("reply_markup", {"inline_keyboard": []})["inline_keyboard"].append(
                    _feedback_buttons(cfg, to, m["lang"], category))
        pic = m["kind"] == "app_broadcast" and len(text) <= CAPTION and picture(m["ref"])
        if pic:
            body = {k: v for k, v in body.items() if k not in ("text", "link_preview_options")} | {"caption": text}
    at_most_once = kind in (*friend_contact.NOTICES, "contact_ask", "birthday", "bday_card", "fch_comments") or news or newcomer or kind.startswith("tgc_")
    try:
        async with lock:  # it reads the connection first (and returns at once for any other kind)
            if not one(con, "SELECT 1 FROM users WHERE id = ? AND tg_id = ?", m["user_id"], m["tg_id"]):
                return  # the account moved after the batch was read; the retry will use the new chat
            if m["kind"] == "chess_invite" and not chess.invitation_sender(con, m["user_id"], int(m["ref"].split(":")[1])):
                _mark(con, m, False, "gone")
                return
            if kind in chess.GAME_NOTICES and not chess.game_notice_allowed(con, m["user_id"], int(m["ref"].split(":")[1]), kind):
                _mark(con, m, False, "gone")
                return
            first = tgc.first_dm(con, m, body["chat_id"])
            edited = bool(first)  # an edit can go again after a lost answer: Telegram says "not modified", never a second message
        if first and halt.is_set():
            return
        r = await tgc.edit_first(cfg, http, first, body) if first else None  # a comment's verdict: its first message edited
        edited = r is not None
        if r is None:
            r = await (_photo(send, upload, body, m, pic) if pic else send(body, m))
        if r is None:
            return
        if wait := _refused(r):  # too fast, or Telegram is down (its proxy's page is no JSON): everyone
            halt.set()  # waits (as told for a 429); this one goes again after its LEASE
            async with lock:
                await anyio.to_thread.run_sync(_release, con, m)
            if r.status_code == 429:
                await _nap(wait)  # a stop doesn't sit it out
            elif at_most_once and not edited:  # a gateway's 5xx can follow a message Telegram took
                async with lock:
                    await anyio.to_thread.run_sync(_mark, con, m, False, "lost")
            return
        answer = r.json()
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("postman: %s", type(exc).__name__)
        halt.set()  # the network is down: the rest stays queued for the next round
        # A refused or timed-out connection never reached Telegram: those stay queued like any other kind.
        sent_maybe = not isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout))
        async with lock:
            await anyio.to_thread.run_sync(_release, con, m)
            if sent_maybe and at_most_once and not edited:
                await anyio.to_thread.run_sync(_mark, con, m, False, "lost")
        return
    await _marked(lock, _answered, con, m, r.status_code, answer)


async def _marked(lock: asyncio.Lock, fn: Callable, *args) -> None:
    """fn(*args), the mark of a message that already went out: a busy database is waited out (MARK_AGAIN) rather than
    left held as 'attempted' with nothing counted."""
    for again in (*MARK_AGAIN, None):
        try:
            async with lock:
                await anyio.to_thread.run_sync(fn, *args)
            return
        except sqlite3.OperationalError as exc:
            if again is None or not _locked(exc):
                raise
            log.warning("postman: mark %s, again in %s s", type(exc).__name__, again)
        await asyncio.sleep(again)
