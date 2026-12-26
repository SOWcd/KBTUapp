"""Group chats with the bot (bot_ears.hear hands each message here): an event's or a club's group (its card, the bare
/start@bot), /all, a club's plans and any group's announcements as drafts (logic/groupev.py, groupfind.py), and the
channel's discussion group (the rules under each new post). The swear filter is bot_swear.py, the video replies bot_video.py."""
from __future__ import annotations

import asyncio
import contextlib
import html
import logging
import random
import re
import time

import httpx

from . import bot, db, logic, mirror, mtbot, texts, tgc
from .bot import FRESH, _call, _nap, _send, _tg, premium
from .chores import chat_card
from .config import Config
from .logic import one

log = logging.getLogger("kbtu.bot")

TAG_GAP = 3.0               # /all's messages: a group takes about 20 a minute
TAG_FAST, TAG_BURST = 0.4, 18  # its first messages go quickly (90 people in a few seconds), the rest at TAG_GAP
TAG_SAY = 200               # the caller's words repeated over each five, at most this long
TAG_MARKS = tuple("\U0001F525 \u2B50 \u26A1 \U0001F3AF \U0001F680 \U0001F48E \U0001F389 \U0001F44B \U0001F4E3 \U0001F514 \u2728 \U0001F4A5 \U0001F31F \U0001F3C6 \U0001F388 \u2764 \U0001F499 \U0001F49A \U0001F49B \U0001F49C \U0001F9E1".split())  # the link text, one per person (no names): five different ones a message, the pack's animated ones when it has them
_tagging: set[int] = set()  # ponytail: chats with an /all running, per worker (the bot runs in one: its lock); a table if that changes
_tagged: dict[int, float] = {}  # a chat's last /all finished then (ALL_AGAIN); per worker as _tagging, a few bytes a group
ALL_AGAIN = 300             # a chat's next /all no sooner than this after the last ended: no calling everyone in a loop
EMPTY_WAIT = 60             # after an /all that called nobody: no rescan of the chat's roster on every message
_moved: dict[int, int] = {}  # a group turned supergroup: old id -> new (a run that spans it records its wait under the new)
TAG_MAX = 300               # people one /all calls at most: 60 messages, about 3 minutes at TAG_GAP


async def _member(cfg: Config, http: httpx.AsyncClient, con, upd: dict) -> None:
    """Our bot added to a chat or taken out of it (my_chat_member). Made admin by someone who may edit a club's chats:
    his Studio pick, or a chat on the club's page, links it; else it's remembered for him to link from Studio."""
    chat, status = upd.get("chat") or {}, (upd.get("new_chat_member") or {}).get("status")
    if chat.get("type") == "private":  # the person blocked the bot or unblocked it: whether the bot may write follows
        # (never on a deleted account's row: it hears from the bot again once they come back)
        con.execute(f"UPDATE users SET can_dm = ? WHERE tg_id = ? AND NOT ({logic.account.deletion.EMPTIED})", (int(status == "member"), chat.get("id")))
        return
    logic.chatsync.bot_status(con, chat.get("id"), status)  # a linked chat where the bot isn't an admin any more: paused
    if chat.get("id"):  # the swear filter pauses without its rights and goes on when they're back
        logic.chatmod.rights(con, chat["id"], logic.chatmod.missing(upd.get("new_chat_member") or {}))
        logic.chattree.invites(con, chat["id"], upd.get("new_chat_member") or {})
    if chat.get("id") and status != "administrator":
        logic.bot_unwait(con, chat["id"])  # a remembered chat needs our bot an admin there
    if status in ("left", "kicked"):
        logic.bot_left(con, chat["id"])
        return
    # every link needs our bot made an admin: only a chat's admin can do that, a plain member adding us proves nothing
    # (else someone else's open group can be claimed); a later promotion comes as another update.
    # A plain member's group links only by its admin's /start oc_<id> (_group)
    if status != "administrator" or chat.get("type") not in ("channel", "group", "supergroup"):
        return
    invite = None
    try:  # an admin bot is told the chat's primary invite link
        r = (await _tg(cfg, http, "getChat", {"chat_id": chat["id"]})).json()
        invite = (r.get("result") or {}).get("invite_link") if r.get("ok") else None
    except (httpx.HTTPError, ValueError) as exc:  # matched by its @name then
        log.warning("bot added: %s", type(exc).__name__)
    who = int((upd.get("from") or {}).get("id") or 0)  # the action's performer (Telegram's `from`)
    if cid := logic.pick_claim(con, who, chat, invite) or logic.bot_added(con, who, chat, invite):  # Studio's picker first
        await chat_card(cfg, http, con, cid, chat["id"])
    else:  # no club's yet: his to link from Studio → Chats for ten minutes
        logic.bot_admin(con, who, chat, invite)


async def may_invite(cfg: Config, http: httpx.AsyncClient, con, chat: int, lock: asyncio.Lock | None = None) -> bool:
    """Telegram asked now: may our bot let people into this chat? No answer: not this time. lock: the postman's, for its shared connection."""
    try:
        r = (await _tg(cfg, http, "getChatMember", {"chat_id": chat, "user_id": int(cfg.bot_token.split(":")[0])})).json()
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("club chat: %s", type(exc).__name__)
        return False
    if not r.get("ok") and r.get("error_code") not in (400, 403):  # Telegram's own trouble says nothing about the chat
        return False
    async with lock or contextlib.nullcontext():
        return logic.chattree.invites(con, chat, r.get("result") or {})


async def one_time_link(cfg: Config, http: httpx.AsyncClient, chat: int) -> str | None:
    """A link into a club's chat for the one who just tapped: one person, ten minutes."""
    try:
        r = (await _tg(cfg, http, "createChatInviteLink", {"chat_id": chat, "member_limit": 1, "expire_date": int(time.time()) + 600})).json()
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("club chat: %s", type(exc).__name__)
        return None
    if not r.get("ok"):
        log.warning("club chat: %s", str(r.get("description"))[:200])
        return None
    return r["result"]["invite_link"]


HELLO_EVERY = 60            # a group's bare /start@bot gets one answer a minute
ALL_NO_TTL = 15             # "nobody to call" or "only people in the app" lives this long; one such answer a chat in that time
_denied: dict[int, float] = {}  # ponytail: as _hello below
_hello: dict[int, float] = {}  # ponytail: per worker and never pruned (a few bytes a group); a table if it's ever abused


def _seen(con, msg: dict) -> None:
    """/all's memory of who is in a club's chat: a person who writes or joins (never an anonymous admin or a channel),
    forgotten on leaving. Before the swear filter: a message it deletes still shows its sender is in the chat."""
    chat = msg["chat"]["id"]
    if not msg.get("sender_chat"):
        logic.chatlist.seen(con, chat, msg.get("from"))
        if (who := msg.get("from")) and not msg.get("new_chat_members") and not msg.get("left_chat_member"):
            logic.bday.wrote(con, chat, int(who.get("id") or 0))  # only for someone who let this chat greet them
    for u in msg.get("new_chat_members") or []:
        logic.chatlist.seen(con, chat, u)
    if gone := (msg.get("left_chat_member") or {}).get("id"):
        logic.chatlist.unseen(con, chat, int(gone))


async def _group(cfg: Config, http: httpx.AsyncClient, con, msg: dict) -> None:
    """In a group: "/start ec_<token>" (sent by Telegram when the organizer added the bot by the app's "Create chat")
    links it to the event and makes its join-request link; a group turned supergroup keeps its event."""
    chat = msg["chat"]
    if new := msg.get("migrate_to_chat_id"):
        with db.tx(con):
            logic.chatlist.seen_moved(con, chat["id"], new)  # first; the links then in the holder's order (chatlist._holder)
            con.execute("UPDATE chat_sync SET chat_id = ? WHERE chat_id = ?", (new, chat["id"]))
            con.execute("UPDATE chats SET tg_chat_id = ? WHERE tg_chat_id = ?", (new, chat["id"]))
            con.execute("UPDATE events SET chat_id = ? WHERE chat_id = ?", (new, chat["id"]))
            logic.groupfind.moved(con, chat["id"], new)
            logic.bday.moved(con, chat["id"], new)
        logic.chatmod.stale()  # its swear filter goes on under the new id at once
        if chat["id"] in _tagged:  # /all's wait goes on under the new id too
            _tagged[new] = _tagged[chat["id"]]
        _moved[chat["id"]] = new  # a few bytes, once in a group's life
        return
    words = str(msg.get("text") or "").split()
    # "@all": ours alone where another bot answers /all too; the plain words people really type: "\u043a\u0430\u043b\u043b",
    # "\u043a\u043e\u043b\u043b" first in a message, "call" only as the whole message (it starts ordinary English sentences)
    cmd = rf"/(all|tag)(@{re.escape(cfg.bot_username)})?|@all|\u043a[\u0430\u043e]\u043b\u043b[!.]*"
    # ... or last, after their own words (as in "meeting at 6, \u043a\u0430\u043b\u043b"); never in the middle of a sentence
    last = len(words) > 1 and not re.fullmatch(cmd, words[0], re.I) and bool(re.fullmatch(cmd, words[-1], re.I))
    if words and (re.fullmatch(cmd, words[0], re.I) or last or len(words) == 1 and re.fullmatch(r"call[!.]*", words[0], re.I)):
        sender = msg.get("from") or {}
        # the sender of this very message, a person: never a forward, an anonymous admin or a channel (sender_chat), an old one
        if sender.get("is_bot") or msg.get("sender_chat") or msg.get("forward_origin") or msg.get("forward_date") \
                or msg.get("is_automatic_forward") or time.time() - int(msg.get("date") or 0) > FRESH:
            return
        # a channel's discussion group: anyone may comment there without joining, so a message proves nothing: no /all
        # at all. Known by the forum's group (FORUM_GROUP) or a comment under a channel post (a reply to its automatic forward)
        if chat["id"] == cfg.tgc_chat or (msg.get("reply_to_message") or {}).get("is_automatic_forward"):
            return
        who = int(sender.get("id") or 0)
        # _tag_all also verifies the caller's Telegram membership and authority before reading the roster.
        if logic.chatlist.banned(con, who):
            return
        if chat["id"] in _tagging or time.time() - _tagged.get(chat["id"], 0) < ALL_AGAIN:  # one run, then ALL_AGAIN: silence
            return
        if not logic.chatlist.student(con, who):  # no account in the app: told so, nobody is called
            _refuse(cfg, http, chat["id"], msg["message_id"], sender.get("language_code"), "all_app")
            return
        if not bot._bot_room("group_call", who):
            return
        r = msg.get("reply_to_message")  # under the message they answered (a topic's own start isn't one), else their command
        to = r["message_id"] if r and not r.get("forum_topic_created") else msg["message_id"]
        _tagging.add(chat["id"])  # before any await: a second /all in the same batch is refused
        say = " ".join(words[:-1] if last else words[1:]).rstrip(",")[:TAG_SAY]  # their own words beside the command, in this very chat
        tgc.spawn(_tag_all(cfg, http, chat["id"], to, who, say, msg["message_id"], sender.get("language_code")), f"all:{chat['id']}")
        return
    if len(words) == 2 and re.fullmatch(r"/start(@\w+)?", words[0]) and re.fullmatch(r"oc_\d+", words[1]):  # Studio's "Add our bot" deep link identifies the club.
        sender = int((msg.get("from") or {}).get("id") or 0)
        if not bot._bot_room("group_link", sender):
            return
        # only the group's own admin links it (whoever added the bot as an admin is one), as for an event's chat
        me = (await _tg(cfg, http, "getChatMember", {"chat_id": chat["id"], "user_id": sender})).json()
        if not (me.get("ok") and (me.get("result") or {}).get("status") in ("creator", "administrator")):
            return
        if cid := logic.bot_added(con, sender, chat, cid=int(words[1][3:])):
            await chat_card(cfg, http, con, cid, chat["id"])
        return
    if len(words) == 1 and words[0].lower() == f"/start@{cfg.bot_username}".lower():  # someone just asks: am I on duty here?
        t = time.time()
        if t - int(msg.get("date") or 0) <= FRESH and t - _hello.get(chat["id"], 0) > HELLO_EVERY \
                and bot._bot_room("group_hello", (msg.get("from") or {}).get("id")):
            _hello[chat["id"]] = t
            lang = (msg.get("from") or {}).get("language_code")
            on = one(con, "SELECT 1 FROM chats WHERE tg_chat_id = ? AND status IN ('live', 'org')", chat["id"])
            text, button = texts.bot_message(lang if lang in ("kk", "en") else "ru", "group_on" if on else "group_off")
            await _send(cfg, http, {"chat_id": chat["id"], "text": text, "parse_mode": "HTML", "reply_markup": {"inline_keyboard": [[
                {"text": button, "url": f"https://t.me/{cfg.bot_username}?startapp"}]]}})
        return
    if len(words) != 2 or not re.fullmatch(r"/start(@\w+)?", words[0]) or not words[1].startswith("ec_"):
        _plan(cfg, http, con, msg)  # any other message: a club's plan or an announcement, maybe
        return
    sender = int((msg.get("from") or {}).get("id") or 0)
    if not bot._bot_room("group_link", sender):
        return
    # only the group's own admin links it (whoever added the bot as an admin is one): a member can't hand it to an event
    me = (await _tg(cfg, http, "getChatMember", {"chat_id": chat["id"], "user_id": sender})).json()
    admin = me.get("ok") and (me.get("result") or {}).get("status") in ("creator", "administrator")
    e = logic.chat_claim(con, words[1][3:], sender, chat["id"]) if admin else None
    if not e:
        await _send(cfg, http, {"chat_id": chat["id"], "text": texts.CHAT_BAD, "parse_mode": "HTML"})
        return
    r = (await _tg(cfg, http, "createChatInviteLink", {"chat_id": chat["id"], "name": e["title"][:32], "creates_join_request": True})).json()
    if not r.get("ok"):  # the bot isn't an admin that may invite: say what to fix
        log.warning("chat link: %s", str(r.get("description"))[:200])
        await _send(cfg, http, {"chat_id": chat["id"], "text": texts.CHAT_NO_RIGHTS, "parse_mode": "HTML"})
        return
    con.execute("UPDATE events SET chat_link = ? WHERE id = ?", (r["result"]["invite_link"], e["id"]))
    await _send(cfg, http, {"chat_id": chat["id"], "text": texts.CHAT_LINKED.format(title=html.escape(e["title"])), "parse_mode": "HTML"})


def _plan(cfg: Config, http: httpx.AsyncClient, con, msg: dict) -> None:
    """A new message in a club's own group that looks like a plan (logic/groupev.py), or in any group an announcement
    (logic/groupfind.py): its one model look beside the ears, one org's after another (a second message about the same
    plan finds the first one's draft). Never a bot's, a command, an old one, a group the admin turned off; in a club's
    own group never a channel's voice or its post copied into its discussion group (the channel's posts are autoev's: a
    second draft of the same post otherwise), and another org's post forwarded there is that org's announcement."""
    text, chat = str(msg.get("text") or msg.get("caption") or ""), msg["chat"]
    if (msg.get("from") or {}).get("is_bot") and not msg.get("sender_chat") or not text or text.startswith("/") \
            or time.time() - int(msg.get("date") or 0) > FRESH or chat["id"] == cfg.tgc_chat or logic.groupfind.off(con, chat["id"]):
        return
    oid = logic.groupev.org_of(con, chat["id"])
    if oid and (logic.fwdev._source(con, msg) or oid) == oid:
        if not msg.get("sender_chat") and not msg.get("is_automatic_forward") and logic.groupev.worth(text):
            tgc.spawn(_plan_bg(cfg, http, oid, chat["id"], msg["message_id"], text, int(msg["date"])), f"plan:{oid}")
    elif not _mirrored(con, msg) and logic.groupfind.wants(con, chat, text, True):
        posted = int((msg.get("forward_origin") or {}).get("date") or msg["date"])
        tgc.spawn(_found_bg(cfg, http, logic.groupfind.org_in(con, msg, text), logic.groupfind.link(chat, msg["message_id"]), text, posted), "found")


def _mirrored(con, msg: dict) -> bool:
    """A post of a channel the mirror takes, copied or forwarded here: its own look (autoev.py) already has it."""
    o = (msg.get("forward_origin") or {}).get("chat") or msg.get("sender_chat") or {}
    tid = mirror.tid(o.get("id"))
    return tid is not None and mirror.source(con, tid) is not None


async def _found_bg(cfg: Config, http: httpx.AsyncClient, org: int | None, url: str | None, text: str, posted: int) -> None:
    con = db.connect(cfg.db_path)
    try:
        await logic.groupfind.propose(con, cfg, http, org, url, text, posted)
    except Exception:  # noqa: BLE001
        log.exception("group announcement")
    finally:
        con.close()


async def _plan_bg(cfg: Config, http: httpx.AsyncClient, oid: int, chat: int, mid: int, text: str, posted: int) -> None:
    con = db.connect(cfg.db_path)
    try:
        await logic.groupev.propose(con, cfg, http, oid, chat, mid, text, posted)
    except Exception:  # noqa: BLE001
        log.exception("group plan")
    finally:
        con.close()


def _refuse(cfg: Config, http: httpx.AsyncClient, chat: int, mid: int, lang: str | None, key: str) -> None:
    """/all answered without calling (all_none, all_app): one such answer a chat each ALL_NO_TTL, one pending."""
    pending = tgc._last.get(f"allno:{chat}")
    if time.time() - _denied.get(chat, 0) > ALL_NO_TTL and not (pending and not pending.done()):  # one waiting a chat at most
        _denied[chat] = time.time()
        tgc.spawn(_all_no(cfg, http, chat, mid, lang, key), f"allno:{chat}")


async def _all_no(cfg: Config, http: httpx.AsyncClient, chat: int, mid: int, lang: str | None, key: str) -> None:
    """/all not run: a template under the command, deleted later; the person's own message always stays."""
    text, _ = texts.bot_message(lang if lang in ("kk", "en") else "ru", key)
    sent = await _call(cfg, http, "sendMessage", {"chat_id": chat, "text": text, "parse_mode": "HTML", "reply_parameters": {"message_id": mid, "allow_sending_without_reply": True}}, 0)
    await _nap(ALL_NO_TTL)  # a stop deletes it early: no process would be left to do it later
    if m := ((sent or {}).get("result") or {}).get("message_id"):
        await _call(cfg, http, "deleteMessage", {"chat_id": chat, "message_id": m}, 0)


def _inert(say: str) -> str:
    """The caller's words, repeated: never a mention, a link, a command, a hashtag (a word joiner after the sign)."""
    return re.sub(r"([@#$/.:])", "\\1\u2060", say)


async def _tag_all(cfg: Config, http: httpx.AsyncClient, chat: int, to: int, who: int, say: str = "", mid: int = 0, lang: str | None = None) -> None:
    """/all by `who`: everyone in the chat, five a message (Telegram notifies only the first five mentions), each an emoji
    linked by id (no username needed), as replies under `to`; stops at the first refusal. Whom: the app's list, the seen
    ones, then the chat's participants Telegram lists to our bot right now (mtbot.members; none if it can't: the first two
    alone); logic.tag_all. Those Telegram just listed are in the chat; each of the others is asked (getChatMember, ten at a
    time) and one not there forgotten. `say`: the caller's own words after the command, repeated over each five (a
    push then shows why one is called, as every tag bot does): plain text, escaped, short. Fast at first
    (TAG_BURST messages TAG_FAST apart: a group takes about 20 a minute), then TAG_GAP.
    At most TAG_MAX people: past it the rest aren't called this run, and the chat waits ALL_AGAIN like after any run.
    Nobody to call (alone there, or nobody known): a template under the command (`mid`), and no wait after."""
    gone: list[int] = []
    called = sent_n = 0
    failed = False
    head = f"{html.escape(_inert(say))}\n\n" if say else ""
    body = {"chat_id": chat, "parse_mode": "HTML", "reply_parameters": {"message_id": to, "allow_sending_without_reply": True},
            "link_preview_options": {"is_disabled": True}}
    quiet = False

    async def send(batch: list[int]) -> bool:
        nonlocal called, sent_n, failed
        marks = random.sample(TAG_MARKS, len(batch))
        gap = 0 if not sent_n else TAG_FAST if sent_n < TAG_BURST else TAG_GAP  # the first one at once
        sent = await _call(cfg, http, "sendMessage", {**body, "text": head + "".join(f'<a href="tg://user?id={t}">{premium(m)}</a>' for m, t in zip(marks, batch))}, gap)
        if sent and not sent.get("ok") and bot._custom_re:  # the pack's emoji refused inside a mention: the plain ones
            sent = await _call(cfg, http, "sendMessage", {**body, "text": head + "".join(f'<a href="tg://user?id={t}">{m}</a>' for m, t in zip(marks, batch))}, gap)
        if not (sent and sent.get("ok")):  # the network, no rights, the chat gone: no more of it
            log.warning("tag all: %s", str((sent or {}).get("description"))[:120])
            failed = True
            return False
        called, sent_n = called + len(batch), sent_n + 1
        return True

    try:
        # the caller is in the chat now, by Telegram (one call per run; a guest in a channel's comments isn't)
        t0 = time.monotonic()
        me = await _call(cfg, http, "getChatMember", {"chat_id": chat, "user_id": who}, 0)
        st = (me or {}).get("result") or {} if me and me.get("ok") else {}
        status = st.get("status")
        if not (status in ("creator", "administrator", "member") or status == "restricted" and st.get("is_member")):
            quiet = True
            return
        admin = status in ("creator", "administrator")
        con = db.connect(cfg.db_path)
        try:
            if not logic.chatlist.may_call(con, chat, who, admin):
                quiet = True
                return
            t1 = time.monotonic()
            roster = await mtbot.members(cfg, chat, TAG_MAX)  # read no further than the cap: a 10 000 group costs 300 ids
            # where a slow /all spends its time: durations only, no chat and no person
            log.warning("tag all: caller %.1f s, members %.1f s (%s)", t1 - t0, time.monotonic() - t1, "list" if roster else "no list")
            # members hidden in the chat: the bot never shows a roster the caller couldn't see (its admins can)
            live = roster.ids if roster and (not roster.hidden or admin) else []
            people = [t for t in logic.tag_all(con, chat, who, live) if not roster or t not in roster.skip]  # deleted, bots
        finally:
            con.close()
        sure = set(live)
        batch: list[int] = []
        for i in range(0, len(people), 10):
            some = people[i:i + 10]
            ask = [tg for tg in some if tg not in sure]
            told = dict(zip(ask, await asyncio.gather(*(_call(cfg, http, "getChatMember", {"chat_id": chat, "user_id": tg}, 0) for tg in ask))))
            for tg in some:
                m = told.get(tg)
                if tg in sure or m and m.get("ok") and logic.chatsync.in_chat(m["result"]) and not (m["result"].get("user") or {}).get("is_bot"):
                    batch.append(tg)
                elif m and m.get("ok"):  # Telegram says not in the chat: forgotten if the bot remembered them
                    gone.append(tg)
            while len(batch) >= 5 and called < TAG_MAX:
                n = min(5, TAG_MAX - called)
                if not await send(batch[:n]):
                    return
                batch = batch[n:]
            if called >= TAG_MAX:
                return
        if batch and called < TAG_MAX:
            await send(batch[:TAG_MAX - called])
    finally:
        _tagging.discard(chat)
        now_id = _moved.get(chat, chat)  # turned supergroup meanwhile: the wait goes on under its new id
        if quiet:
            pass
        elif called or failed:
            _tagged[now_id] = time.time()
        else:  # nobody called: a short wait only; never silence for a call on purpose (the bot unable to send stays silent)
            _tagged[now_id] = time.time() - max(0, ALL_AGAIN - EMPTY_WAIT)
            if mid:
                _refuse(cfg, http, chat, mid, lang, "all_none")
        if gone:
            con = db.connect(cfg.db_path)
            try:
                for tg in gone:
                    logic.chatlist.unseen(con, chat, tg)
            finally:
                con.close()


def _event_copy(cfg: Config, msg: dict) -> bool:
    """Telegram's copy of an events channel post in its discussion group."""
    channel = cfg.events_channel.lstrip("@").lower()
    return bool(channel) and bool(msg.get("is_automatic_forward")) and str((msg.get("sender_chat") or {}).get("username") or "").lower() == channel


async def _discussion_bg(cfg: Config, http: httpx.AsyncClient, msg: dict) -> None:
    """_discussion beside the ears (tgc.spawn): its wait for the post's id never holds up the batch."""
    con = db.connect(cfg.db_path)
    try:
        await _discussion(cfg, http, con, msg)
    except Exception:  # noqa: BLE001
        log.exception("discussion")
    finally:
        con.close()


async def _discussion(cfg: Config, http: httpx.AsyncClient, con, msg: dict) -> bool:
    """The channel's discussion group: Telegram forwards each post there by itself, and the comments are replies to that
    copy. Under an event's post the bot writes the first comment, the rules and "Sign up", and keeps its link for the
    app's "Discuss". True: the message was such a copy. Needs the bot in that group, as an admin
    (a bot that isn't one doesn't see the group's messages)."""
    channel = cfg.events_channel.lstrip("@").lower()
    if not _event_copy(cfg, msg):
        return False
    post = int((msg.get("forward_origin") or {}).get("message_id") or msg.get("forward_from_message_id") or 0)
    # the copy can come before post_channel, running beside us, has stored the post's id: give it a moment
    # ponytail: a channel post that is no event's waits these 3 s too; a few a week
    for wait in (0, 1, 2):
        await asyncio.sleep(wait)
        if e := logic.channel_discussion(con, post):
            break
        if one(con, "SELECT 1 FROM events WHERE channel_msg = ?", post):
            return True  # commented already
    else:
        return True
    keys = {"inline_keyboard": [[{"text": texts.CHANNEL_BUTTON, "url": f"https://t.me/{cfg.bot_username}?startapp=ev_{e['id']}"}]]}
    r = (await _send(cfg, http, {
        "chat_id": msg["chat"]["id"], "text": texts.CHANNEL_RULES, "parse_mode": "HTML", "reply_markup": keys,
        "reply_parameters": {"message_id": msg["message_id"]}})).json()
    if not r.get("ok"):
        log.warning("discussion %d: %s", e["id"], str(r.get("description"))[:200])
        return True
    con.execute("UPDATE events SET channel_link = ? WHERE id = ?", (f"https://t.me/{channel}/{e['channel_msg']}?comment={r['result']['message_id']}", e["id"]))
    # where the post's copy sits in the group: deleting the event deletes it too (logic.delete_event)
    con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (f"thread:{e['id']}", f"{msg['chat']['id']} {msg['message_id']}"))
    return True
