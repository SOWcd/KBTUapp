"""The forum channel's discussion group (FORUM_GROUP), the bot's side of logic/tgcomments.py: who may comment,
/report, edits, and the bot round's deletions. The bot is the group's admin with "delete messages" and "ban users"
only. Each batch's comments here are handled before anything else the batch holds (bot_ears.hear), and the slow parts
(the AI's look) run as tasks beside the ears, so a stranger's comment never waits behind a receipt's OCR."""
from __future__ import annotations

import asyncio
import functools
import html
import json
import logging
import re
from pathlib import Path

import httpx

from . import ai, db, logic, media, texts, tgc_photos
from .config import Config
from .logic import now, one, rows
from .logic import fchannel_comment_photos as comment_photos
from .logic import tgcomments as rules
from .logic.orgnames import _skeleton

log = logging.getLogger("kbtu.tgc")

WARN_FOR = 60       # seconds the bot's warning stays in the thread
# what a person writes; joins, pins, title changes are Telegram's own lines and stay
CONTENT = ("text", "caption", "photo", "sticker", "animation", "video", "voice", "video_note", "audio", "document", "poll",
           "contact", "location", "venue", "dice", "story")

_tasks: set[asyncio.Task] = set()
_last: dict[str, asyncio.Task] = {}


def spawn(coro, chain: str | None = "tgc") -> None:
    """Run beside the poller. Named chains preserve order for moderation and event copies.
    Independent jobs such as group video replies start immediately."""
    prev = _last.get(chain) if chain is not None else None
    if prev and not prev.done():
        async def run():
            await asyncio.gather(prev, return_exceptions=True)
            await coro
        t = asyncio.create_task(run())
    else:
        t = asyncio.create_task(coro)
    if chain is not None:
        _last[chain] = t
        t.add_done_callback(lambda t: _last.pop(chain) if _last.get(chain) is t else None)  # a chain a chat: they would pile up
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)


async def settle() -> None:
    """Every job spawned so far, done (tests; a job's own failure is logged, not raised)."""
    # the pending ones only: gather over finished tasks completes without yielding, so the done callbacks that empty
    # _tasks would never run and this would spin forever
    while pending := [t for t in _tasks if not t.done()]:
        await asyncio.gather(*pending, return_exceptions=True)


def ours(cfg: Config, upd: dict) -> bool:
    m = upd.get("message") or upd.get("edited_message") or {}
    return bool(cfg.tgc_chat) and (m.get("chat") or {}).get("id") == cfg.tgc_chat


def _text(m: dict) -> str:
    return str(m.get("text") or m.get("caption") or "")


def _link(con, root: int | None, mid: int) -> str | None:
    """The way back to a comment's thread: the channel post, its comments open at that comment (or near it, if gone)."""
    p = rules.post_of(con, root) if root else None
    return f"https://t.me/{p[0]}/{p[1]}?comment={mid}" if p else None


def _is_report(cfg: Config, text: str) -> bool:
    m = re.match(r"/report(?:@(\w+))?(?:\s|$)", text)
    return bool(m) and (not m[1] or m[1].lower() == cfg.bot_username.lower())


async def _call(cfg: Config, http: httpx.AsyncClient, method: str, body: dict, files: dict | None = None, *, private: bool = False) -> dict:
    """bot._tg (the packs' emoji, plain again if Telegram refuses them) answered as a dict, {"ok": False} for the network
    ({"unsent": True} too when no connection was made: Telegram down or unreachable, so a send can go again).
    files: a Bot API call with files (multipart) instead, straight to Telegram."""
    from . import bot  # here: bot imports this module
    try:
        if files is None:
            r = (await bot._tg(cfg, http, method, body)).json()
        else:
            r = (await http.post(f"https://api.telegram.org/bot{cfg.bot_token}/{method}", data=body, files=files)).json()
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as exc:  # never left here: certainly not sent
        log.warning("tgc %s: %s", method, type(exc).__name__)
        return {"ok": False, "unsent": True}
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("tgc %s: %s", method, type(exc).__name__)
        return {"ok": False}
    if not r.get("ok"):  # private: Telegram's description may quote the message, the code never does
        log.warning("tgc %s: %s", method, r.get("error_code") if private else str(r.get("description"))[:200])
    return r


async def gate(cfg: Config, http: httpx.AsyncClient, con, upds: list[dict]) -> None:
    """One batch's messages in the group: a stranger's comment deleted (all in one call), warned once in its thread or
    banned; posting as another channel deleted and that channel banned; a student's /report taken (the command
    deleted); a reported comment's edit judged again. One message that breaks (a locked database) is logged and
    skipped; what was decided for the rest still goes out."""
    doomed: list[int] = []
    bans: set[int] = set()
    chans: set[int] = set()
    warns: list[tuple[int, str, bool]] = []  # (thread root, language, text kept)
    try:
        for upd in upds:
            try:
                _one(cfg, http, con, upd, doomed, bans, chans, warns)
            except Exception as exc:  # noqa: BLE001
                log.warning("tgc gate: %s", type(exc).__name__)
    finally:
        await _act(cfg, http, con, doomed, bans, chans, warns)


def _one(cfg: Config, http: httpx.AsyncClient, con, upd: dict, doomed: list, bans: set, chans: set, warns: list) -> None:
    """One message of the group: what to delete, ban and warn (gate sends it all at once)."""
    edit = "edited_message" in upd
    msg = upd.get("message") or upd["edited_message"]
    sender = msg.get("sender_chat") or {}
    if msg.get("is_automatic_forward"):  # the channel's post, copied in: the root of its comments
        if sender.get("username") and (post := (msg.get("forward_origin") or {}).get("message_id")):
            rules.post_of(con, msg["message_id"], sender["username"], int(post))
            if sender.get("id") == cfg.forum_channel:  # ours: its copy kept apart from any other channel's same number;
                logic.fchannel.copied(con, int(post), msg["message_id"])
                logic.fchannel.found(con, int(post), _text(msg))  # one whose send's answer was lost: found
            con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('tgc_channel', ?)", (str(sender["id"]),))
        return
    if not any(k in msg for k in CONTENT):
        return
    to = msg.get("reply_to_message") or {}
    root = msg.get("message_thread_id") or to.get("message_thread_id") or to.get("message_id")
    if sender:  # as a channel, or an anonymous admin: nobody to check. The forum channel's own admins may
        linked = (one(con, "SELECT value FROM meta WHERE key = 'tgc_channel'") or [""])[0]
        if str(sender.get("id")) != linked:
            doomed.append(msg["message_id"])
            # a ban only once the forum channel is known (its first post's copy): it mustn't ban itself in its own group
            if linked and sender.get("id") != cfg.tgc_chat:
                chans.add(sender["id"])
        return
    tg = int((msg.get("from") or {}).get("id") or 0)
    who = rules.commenter(con, tg)
    if who == "student" and posing(msg.get("from") or {}, _text(msg)):  # the anonymous author's mark: only the bot signs so
        doomed.append(msg["message_id"])
        if edit:  # in the app since it was written
            logic.fchannel.tg_comment_gone(con, msg["message_id"])
        return
    if who == "student":
        if not edit and _is_report(cfg, _text(msg)):
            doomed.append(msg["message_id"])
            try:
                _report(cfg, http, con, msg)
            except logic.ApiError as exc:
                if exc.code != "rate_limited":
                    raise
        elif edit:  # the app's thread shows the words as they are now; a reported one is judged again
            logic.fchannel.comment_edited(con, msg["message_id"], _text(msg), attached=tgc_photos.attachment(msg), chat=cfg.tgc_chat)
            if cid := rules.edited(con, cfg.tgc_chat, msg["message_id"], _text(msg)):
                spawn(_judge(cfg, http, cid, rules.fresh_edit(con, tg)))
        elif root and cfg.forum_channel:  # the Forum tab's count and thread, under a forum post's copy only (the bot's own never comes here)
            f = msg.get("from") or {}  # the display name as the group shows it; never the account's id or @username
            logic.fchannel.commented(con, root, msg["message_id"], tg, to.get("message_id") if to.get("from", {}).get("is_bot") else None,
                                     _text(msg), f"{f.get('first_name') or ''} {f.get('last_name') or ''}", to.get("message_id"),
                                     attached=tgc_photos.attachment(msg), chat=cfg.tgc_chat)
        return
    doomed.append(msg["message_id"])
    if edit:
        logic.fchannel.tg_comment_gone(con, msg["message_id"])
    if edit and who != "banned":  # a stranger's edit isn't a second comment (it came with the first, after a restart): it just goes
        return
    if who == "banned" or not tg:
        if tg:
            rules.banned(con, tg)  # on record: an unban in the app lifts it here too (unban_due)
        bans.add(tg)
        return
    act, raid = rules.stranger(con, tg, _text(msg), _link(con, root, msg["message_id"]), msg["message_id"])
    if act == "again":  # warned for this very message already: deleted again (gone: fine), nothing more
        return
    if act == "ban":
        bans.add(tg)
    elif not raid:
        warns.append((root, str((msg.get("from") or {}).get("language_code") or "")[:2], bool(_text(msg))))


def posing(sender: dict, text: str = "") -> bool:
    """The anonymous author's mark (texts.FCH_REPLY_SIGN's words, with or without the mask, any post's nick, an anonymous comment's mark, "Anon": fchannel.anon_mark)
    in a Telegram name, or as a line of its own in the text (the bot's signature line, first or last; a line with the mask that starts with a nick): read as letters only, NFKC, case and the common Latin and
    Cyrillic look-alikes folded, invisible characters gone (orgnames._skeleton). The mask alone in a name is fine. ponytail:
    a rename after commenting shows on old messages and the bot never hears of it; the bot's identity is the real mark"""
    mark, nicks, _ = logic.fchannel._marks()
    return logic.fchannel.anon_mark(f"{sender.get('first_name') or ''} {sender.get('last_name') or ''}") \
        or any(_poses(line, mark, nicks) for line in text.splitlines())


def _poses(line: str, mark: str, nicks: frozenset[str]) -> bool:
    """A line reading as one of the bot's signatures: the mark's words alone; after a mask, a nick or the mark first, whatever
    follows (bare, the author's or the old comment's tail, any language's word); without the mask, a nick with a mark's tail."""
    s = _skeleton(line)
    if s == mark:
        return True
    if "\U0001f3ad" in line:
        rest = _skeleton(line.split("\U0001f3ad", 1)[1])  # a mask after the words ("Fox, you are right 🎭") is no signature
        return any(rest[:i] in nicks or rest[:i] == mark for i in range(len(rest) + 1))
    return any(s[:i] in nicks and s[i:] in _tails() for i in range(len(s)))


@functools.cache
def _tails() -> frozenset[str]:
    return frozenset(map(_skeleton, texts.FCH_MARK_TAILS))


def _again(r: dict) -> bool:
    """A call worth trying again next round: the network, a flood wait, Telegram down; never a refusal (400, 403)."""
    code = r.get("error_code")
    return not r.get("ok") and (code is None or code == 429 or code >= 500)


async def _delete(cfg: Config, http: httpx.AsyncClient, con, ids: list[int]) -> None:
    """Messages in the group deleted, 100 a call (Telegram's cap); a call that may go through later is kept for the
    next round (rules.due_deletes), so a raid's flood wait never leaves spam up."""
    for i in range(0, len(ids), 100):
        if _again(await _call(cfg, http, "deleteMessages", {"chat_id": cfg.tgc_chat, "message_ids": ids[i:i + 100]})):
            for mid in ids[i:i + 100]:
                rules.later_delete(con, mid, now())


async def _act(cfg: Config, http: httpx.AsyncClient, con, doomed: list, bans: set, chans: set, warns: list) -> None:
    await _delete(cfg, http, con, doomed)
    for tg in bans - {0}:  # as long as the record (the policy's 90 days): Telegram lifts it by itself then
        await _call(cfg, http, "banChatMember", {"chat_id": cfg.tgc_chat, "user_id": tg, "until_date": now() + rules.STRANGER_KEEP})
    for ch in chans:
        await _call(cfg, http, "banChatSenderChat", {"chat_id": cfg.tgc_chat, "sender_chat_id": ch})
    for root, lang, kept in warns:
        text, button = texts.bot_message(lang, "tgc_warn" if kept else "tgc_warn_plain")
        body = {"chat_id": cfg.tgc_chat, "text": text, "parse_mode": "HTML",
                "reply_markup": {"inline_keyboard": [[{"text": button, "url": f"https://t.me/{cfg.bot_username}?startapp=cm"}]]}}
        if root:  # in the thread the stranger was writing in (a reply to the post's copy), else the group's main chat
            body["reply_parameters"] = {"message_id": root, "allow_sending_without_reply": True}
        r = await _call(cfg, http, "sendMessage", body)
        if r.get("ok"):
            rules.later_delete(con, r["result"]["message_id"], now() + WARN_FOR)


def _report(cfg: Config, http: httpx.AsyncClient, con, msg: dict) -> None:
    """/report as a reply to a comment: not the post's copy, not the bot's, not a channel's, not one's own. Counted,
    the reporter hears in DM (the outbox: only if he lets the bot write), the AI's look runs beside."""
    t = msg.get("reply_to_message") or {}
    author = t.get("from") or {}
    if author.get("is_bot") and t.get("message_id") and logic.fchannel.reply_reported(con, msg["from"]["id"], t["message_id"]):
        return  # an anonymous author's reply the bot sent (fchannel.reply_*): to the Admin sheet
    if not t or t.get("is_automatic_forward") or t.get("sender_chat") or author.get("is_bot") or not author.get("id"):
        return
    root = msg.get("message_thread_id") or t.get("message_thread_id")
    res, cid = rules.report(con, msg["from"]["id"], cfg.tgc_chat, t["message_id"], author["id"], _text(t), _link(con, root, t["message_id"]))
    if res == "ok":  # the report's burst quota is separate from the daily AI look allowance
        spawn(_judge(cfg, http, cid, rules.fresh_look(con, msg["from"]["id"])))


async def _judge(cfg: Config, http: httpx.AsyncClient, cid: int, fresh: bool = True) -> None:
    """The AI's look at a reported comment's text, then the rule (rules.judge); a deletion goes in the bot's next round.
    The same text looked at before: its verdict again, no AI call. fresh=False (the reporter's day of looks is used up):
    no new look, the rule decides without it (a moderator then)."""
    con = db.connect(cfg.db_path)
    try:
        body = (one(con, "SELECT body FROM tgc_comments WHERE id = ?", cid) or [""])[0]
        if (seen := rules.looked(con, cid)) is not None:
            verdict, rule = seen
        elif fresh and body.strip():  # a sticker: a moderator looks
            # commenter() doesn't ask for the policy in force: an author not yet on it gets the EU host alone
            author = one(con, "SELECT author_id FROM tgc_comments WHERE id = ?", cid)
            current = author and author[0] is not None and logic.account.accepted(con, author[0])
            only = ai.PUBLIC_PROVIDERS if current else ai.EU_ONLY
            verdict, rule = await ai.screen_comment(cfg, http, body, con, only=only)
        else:
            verdict, rule = None, None
        rules.judge(con, cid, verdict, rule, body=body)
    except Exception:  # noqa: BLE001 - one comment's look must not stop the next
        log.exception("tgc judge")
    finally:
        con.close()


async def tick(cfg: Config, http: httpx.AsyncClient, con) -> None:
    """The bot's round, with the group set: the bot's warnings past their minute, comments a moderator or the reports
    deleted, and new students unbanned. The old records are wiped by send_due (rules.sweep), on or off."""
    if not cfg.tgc_chat:
        return
    if gone := rules.due_deletes(con):
        await _delete(cfg, http, con, gone)
    for cid, chat, mid in rules.to_delete(con):
        r = await _call(cfg, http, "deleteMessage", {"chat_id": chat, "message_id": mid})
        if r.get("ok") or _gone(r):
            rules.deleted(con, cid, chat, mid)
        elif r.get("error_code") == 400:
            rules.delete_failed(con, cid, chat, mid)
        else:
            break  # the network, a flood wait, lost rights: next round (the unbans below still go)
    for tg in rules.unban_due(con):
        r = await _call(cfg, http, "unbanChatMember", {"chat_id": cfg.tgc_chat, "user_id": tg, "only_if_banned": True})
        if _again(r):
            break  # the record stays: the next round tries again
        rules.unbanned(con, tg)


async def _send_photos(cfg: Config, http: httpx.AsyncClient, text: str, jpgs: list[bytes], *, to: int | None = None) -> dict:
    """A post with photos: one photo with the words as its caption, or an album (the caption on its first)."""
    dest = {"chat_id": cfg.tgc_chat if to else cfg.forum_channel}
    if to:
        dest["reply_parameters"] = json.dumps({"message_id": to})
    if len(jpgs) == 1:
        return await _call(cfg, http, "sendPhoto", dest | {"caption": text, "parse_mode": "HTML"}, {"photo": ("photo.jpg", jpgs[0], "image/jpeg")})
    album = [{"type": "photo", "media": f"attach://p{i}", **({"caption": text, "parse_mode": "HTML"} if i == 0 else {})} for i in range(len(jpgs))]
    return await _call(cfg, http, "sendMediaGroup", dest | {"media": json.dumps(album)},
                       {f"p{i}": ("photo.jpg", b, "image/jpeg") for i, b in enumerate(jpgs)})


def _gone(r: dict) -> bool:
    """Telegram says the message isn't there (deleted already): nothing left to take down."""
    return r.get("error_code") == 400 and any(s in str(r.get("description")).lower()
        for s in ("message to delete not found", "message to edit not found"))


def _barred(r: dict) -> bool:
    """A 400 about the bot's place in the chat (its rights gone), not about this message: nothing wrong with the post."""
    return r.get("error_code") == 400 and any(s in str(r.get("description")).lower() for s in ("rights", "chat not found", "admin_required"))


def drop_post_photos(cfg: Config, con) -> None:
    logic.fchannel.pics_gone(con, Path(cfg.db_path).resolve().parent / "media")
    logic.fchannel.pics_gone(con, comment_photos.directory(cfg.db_path), "fchcpic:")


async def post_tick(cfg: Config, http: httpx.AsyncClient, con) -> None:
    """The forum channel's posts (logic/fchannel.py), in the bot's round: first what must leave (deleted by the author,
    taken down, a deleted account's), then their copies in the discussion group, then what is new or a moderator let
    out, then the bot's first comment under each. The words go escaped (only the signature under them is italic), no
    preview. The bot needs in the channel: post, edit and delete others' messages."""
    F = logic.fchannel
    pics_dir = Path(cfg.db_path).resolve().parent / "media"  # never `root`: the copies' loop below names its own
    drop_post_photos(cfg, con)
    if not cfg.forum_channel:
        return
    await asyncio.to_thread(F.lost, con)  # (in a thread: an UPDATE takes the write lock) a send cut off last round (a timeout, a crash): to a moderator, never sent twice by itself
    for u in F.unposts(con):
        r = await _call(cfg, http, "deleteMessage", {"chat_id": cfg.forum_channel, "message_id": u["msg_id"]})
        if r.get("ok") or _gone(r):
            F.copy_gone(con, u["msg_id"])  # its copy in the group goes next (below), whenever its mapping is known
        elif r.get("error_code") == 400:  # too old to delete (48 h), or rights lost: its words edited away (edits sync to the copy)
            kind = "fch_moved" if F.moved(con, u["msg_id"]) else "fch_gone" if u["why"] == "author" else "fch_removed"
            text = texts.bot_message("ru", kind)[0]
            if u["photo"]:  # a photo stays a photo: a blank one in its place, the template as its caption
                e = await _call(cfg, http, "editMessageMedia", {"chat_id": cfg.forum_channel, "message_id": u["msg_id"],
                                                                "media": json.dumps({"type": "photo", "media": "attach://x", "caption": text})}, {"x": media.blank_jpg()})
            else:
                e = await _call(cfg, http, "editMessageText", {"chat_id": cfg.forum_channel, "message_id": u["msg_id"], "text": text, "parse_mode": "HTML"})
            if not (e.get("ok") or _gone(e) or "not modified" in str(e.get("description"))):
                F.unpost_later(con, u["msg_id"])  # still public: tried again in 10 minutes (the warning is in the log)
                continue
        else:
            break  # the network, a flood wait: next round
        F.unposted(con, u["msg_id"])
    for msg, body, sign, photo in F.resigns(con):  # a deleted account's named post: its name off the signature, the words stay
        text = f"{html.escape(body)}\n\n<i>— {html.escape(sign)}</i>"
        r = await _call(cfg, http, "editMessageCaption", {"chat_id": cfg.forum_channel, "message_id": msg, "parse_mode": "HTML", "caption": text}) if photo else \
            await _call(cfg, http, "editMessageText", {"chat_id": cfg.forum_channel, "message_id": msg, "parse_mode": "HTML",
                                                       "text": text, "link_preview_options": {"is_disabled": True}})
        if r.get("ok") or _gone(r) or "not modified" in str(r.get("description")):
            F.resigned(con, msg)
        elif r.get("error_code") == 400:  # Telegram won't edit it (rights lost, too old): not tried forever, the owner told
            log.warning("forum channel: message %s keeps a deleted account's name, edit refused: %s", msg, r.get("description"))
            F.resigned(con, msg)
        else:
            break  # the network, a flood wait: next round
    for pid, mark, msg, body, sign, pics in F.edits_due(con):  # an edited post: its message changed in place, comments and all
        if not F.edit_due(con, pid, mark):
            continue
        text = f"{html.escape(body)}\n\n<i>— {html.escape(sign)}</i>"
        done, lost, refused, carried = [], False, False, False  # carried: the first photo's edit put the words in as its caption
        for x, n, m, path, sync in pics:  # a new photo into its own album message (the caption rides on the first)
            f = pics_dir / f"{path}.jpg"
            if not sync or not m or not f.exists():  # nothing to put in (a lost message, a file gone): the words below still go
                if sync:
                    done.append(x)
                continue
            r = await _call(cfg, http, "editMessageMedia", {"chat_id": cfg.forum_channel, "message_id": m, "media": json.dumps(
                {"type": "photo", "media": "attach://x", **({"caption": text, "parse_mode": "HTML"} if n == 0 else {})})}, {"x": f.read_bytes()})
            if not (r.get("ok") or "not modified" in str(r.get("description"))):
                refused = r.get("error_code") == 400 and not _barred(r)
                lost = not refused
                break
            carried = carried or n == 0
            done.append(x)
        if lost:
            break  # the network, a flood wait: next round, from the start
        if refused:  # the channel would keep the old picture: out, to a moderator as a refused send
            log.warning("forum channel: photo edit of post %s refused: %s", pid, str(r.get("description"))[:200])
            await asyncio.to_thread(F.edit_refused, con, pid, mark)
            continue
        if not carried:  # the words: the caption, or the message itself
            if not F.edit_due(con, pid, mark):  # taken down while a photo went in
                continue
            r = await _call(cfg, http, "editMessageCaption", {"chat_id": cfg.forum_channel, "message_id": msg, "parse_mode": "HTML", "caption": text}) if pics else \
                await _call(cfg, http, "editMessageText", {"chat_id": cfg.forum_channel, "message_id": msg, "parse_mode": "HTML",
                                                           "text": text, "link_preview_options": {"is_disabled": True}})
            if not (r.get("ok") or _gone(r) or "not modified" in str(r.get("description"))):  # gone: deleted by hand, Publish again sends it anew
                if r.get("error_code") != 400 or _barred(r):
                    break
                log.warning("forum channel: edit of message %s refused: %s", msg, str(r.get("description"))[:200])
                await asyncio.to_thread(F.edit_refused, con, pid, mark)
                continue
        await asyncio.to_thread(F.edit_synced, con, pid, mark, done)
    for key, root in F.copies(con):
        if not cfg.tgc_chat:
            break
        if root is not None:
            r = await _call(cfg, http, "deleteMessage", {"chat_id": cfg.tgc_chat, "message_id": root})
            if not (r.get("ok") or _gone(r)):
                break
        F.copy_done(con, key, root)
    for pid, body, sign, pics in F.to_send(con):
        jpgs = [(pics_dir / f"{p}.jpg").read_bytes() for p in pics if (pics_dir / f"{p}.jpg").exists()]
        if not F.sending(con, pid):  # marked "sending" (tg_msg 0, committed) before it goes; deleted meanwhile: skipped
            continue
        # no buttons on the post: a channel post with an inline keyboard loses Telegram's "Comments" bar (the way back
        # into the app is the bot's first comment, below). The words first, the signature under them like a quote's
        # (Telegram can't right-align; italic and the dash come closest); both escaped, never markup
        text = f"{html.escape(body)}\n\n<i>— {html.escape(sign)}</i>"
        r = await _send_photos(cfg, http, text, jpgs) if jpgs else await _call(cfg, http, "sendMessage", {
            "chat_id": cfg.forum_channel, "text": text, "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}})
        if r.get("ok"):
            ids = [m["message_id"] for m in r["result"]] if isinstance(r["result"], list) else [r["result"]["message_id"]]
            F.sent(con, pid, ids[0], ids if jpgs else None)
        elif r.get("error_code") == 400:  # refused for good (a picture's shape, its size): to a moderator, the rest still go
            F.refused_send(con, pid)
        elif r.get("error_code") or r.get("unsent"):  # a flood wait, a server error: it isn't in the channel, the next round tries again
            F.unsend(con, pid)
            break
        else:  # no answer: it may be in the channel or not; F.lost hands it to a moderator next round
            break
    if not cfg.tgc_chat:
        return
    job = _last.get("forum-comment-photos")
    if (not job or job.done()) and (cfg.tg_api_id.isdigit() and cfg.tg_api_hash
                                    or one(con, "SELECT 1 FROM fchan_comments WHERE photo_file IS NOT NULL AND photo_retry <= ?", now())):
        spawn(tgc_photos.run(cfg, http), "forum-comment-photos")
    await _replies(cfg, http, con)
    for pid, root in F.rules_due(con):  # the first comment under each post's copy: the rules, and the way to it in the app
        if not F.rules_claim(con, pid):  # claimed (committed) before it goes: once per post, across restarts and workers
            continue
        # HTML through bot._tg (_call): its emoji become the packs' animated ones, plain again if Telegram refuses
        r = await _call(cfg, http, "sendMessage", {
            "chat_id": cfg.tgc_chat, "text": html.escape(texts.FORUM_RULES), "parse_mode": "HTML", "link_preview_options": {"is_disabled": True},
            "reply_parameters": {"message_id": root},
            "reply_markup": {"inline_keyboard": [[{"text": texts.FORUM_BUTTON, "url": f"https://t.me/{cfg.bot_username}?startapp=fp_{pid}"}]]}})
        if r.get("ok"):
            F.rules_sent(con, pid, r["result"]["message_id"])
        elif r.get("error_code") == 400:  # the copy gone: never; else (rights, a setup slip) a few more rounds, then not
            if "replied not found" not in str(r.get("description")).lower():
                F.rules_retry(con, pid)
        elif r.get("error_code") or r.get("unsent"):  # a flood wait, a server error: next round (no answer: it may be there, not again)
            F.rules_unclaim(con, pid)
            break



async def _replies(cfg: Config, http: httpx.AsyncClient, con) -> None:
    """The anonymous authors' replies (fchannel.reply_*): first what must leave the group (deleted by the author, taken
    down, its post gone: deleted, or edited to the template once Telegram refuses), then what is due, each sent once
    (claimed before it goes; no answer: a moderator). Plain words, escaped, signed with the mark under them."""
    F = logic.fchannel
    await asyncio.to_thread(F.replies_lost, con)
    pic_dir = comment_photos.directory(cfg.db_path)
    for rid, mid, why in F.reply_drops(con):
        album = [r[0] for r in rows(con, "SELECT msg FROM fchan_comment_photos WHERE reply_id = ? AND msg IS NOT NULL ORDER BY n", rid)]
        photo = bool(album) or bool(one(con, "SELECT 1 FROM meta WHERE key = ? AND value LIKE '%:photo%'", f"fchdrop:{mid}"))
        done = True
        for m in album or [mid]:
            if not (done := await _remove_reply(cfg, http, m, why, photo)):
                break
        if done is None:
            break  # the network, a flood wait: next round
        (F.reply_dropped if done else F.reply_drop_later)(con, rid, mid)
    for rid, rev, mid, body, sign, photo in F.comment_edits_due(con):
        if not F.comment_edit_due(con, rid, rev, mid):
            continue
        params = {"chat_id": cfg.tgc_chat, "message_id": mid, "parse_mode": "HTML"}
        text = _reply_text(body, sign)
        if photo:
            r = await _call(cfg, http, "editMessageCaption", params | {"caption": text}, private=True)
        else:
            r = await _call(cfg, http, "editMessageText", params | {"text": text, "link_preview_options": {"is_disabled": True}}, private=True)
        done = r.get("ok") or _gone(r) or "not modified" in str(r.get("description"))
        F.comment_edit_synced(con, rid, rev, mid, retry=not done and (r.get("error_code") != 400 or _barred(r)))
    for rid, body, to, sign in F.replies_to_send(con):
        paths = rows(con, "SELECT path FROM fchan_comment_photos WHERE reply_id = ? ORDER BY n", rid)
        if not F.reply_sending(con, rid):
            continue
        text = _reply_text(body, sign)
        if paths:
            try:
                jpgs = await asyncio.to_thread(lambda: [(pic_dir / f"{p[0]}.jpg").read_bytes() for p in paths])
            except OSError:
                F.reply_unsend(con, rid, refused=True)
                continue
            r = await _send_photos(cfg, http, text, jpgs, to=to)
        else:
            r = await _call(cfg, http, "sendMessage", {"chat_id": cfg.tgc_chat, "text": text, "parse_mode": "HTML",
                "link_preview_options": {"is_disabled": True}, "reply_parameters": {"message_id": to}})
        if r.get("ok"):
            sent = r["result"] if isinstance(r["result"], list) else [r["result"]]
            F.reply_sent(con, rid, sent[0]["message_id"], [m["message_id"] for m in sent] if paths else None, sent[0].get("date"))
        elif r.get("error_code") == 400 and ("message to be replied not found" in str(r.get("description")).lower()
                                            or "reply message not found" in str(r.get("description")).lower()):
            F.reply_missing(con, rid)
        elif paths and r.get("error_code") == 400:
            F.reply_unsend(con, rid, refused=True)
        elif r.get("error_code") or r.get("unsent"):
            F.reply_unsend(con, rid)
            break
        else:
            break  # no answer: replies_lost hands it to a moderator next round


def _reply_text(body: str, sign: str) -> str:
    """A comment from the app in the group: who wrote it in bold on the first line, the words right under it (a post in the channel keeps its signature at the end)."""
    return f"<b>{html.escape(sign)}</b>" + (f"\n{html.escape(body)}" if body else "")


async def _remove_reply(cfg, http, mid: int, why: str, photo: bool) -> bool | None:
    """True: gone from the group (or its words are); False: Telegram refuses, try much later; None: no answer or a flood wait."""
    body = {"chat_id": cfg.tgc_chat, "message_id": mid}
    r = await _call(cfg, http, "deleteMessage", body)
    if r.get("error_code") == 400 and not _gone(r):
        text = texts.bot_message("ru", "fch_reply_removed" if why == "moderator" else "fch_reply_deleted")[0]
        if photo:
            picture = {"type": "photo", "media": "attach://x", "caption": text}
            r = await _call(cfg, http, "editMessageMedia", body | {"media": json.dumps(picture)}, {"x": ("photo.jpg", media.blank_jpg(), "image/jpeg")})
        else:
            r = await _call(cfg, http, "editMessageText", body | {"parse_mode": "HTML", "text": text})
    if r.get("ok") or _gone(r) or "not modified" in str(r.get("description")):
        return True
    return False if r.get("error_code") == 400 else None


# the author's messages about one comment, each said only while it's still true: "under review" while a moderator hasn't
# decided, then the verdict; the verdict edits the first message in place, so the chat holds one
AUTHOR = {"tgc_removed": "status = 'deleted' AND review = 1",
          "tgc_confirmed": "status = 'deleted' AND review = 0",
          "tgc_back": "status = 'restored'"}


def first_dm(con, m, chat: int) -> int | None:
    """The "under review" message a comment's verdict is edited into, if this chat has one."""
    if m["kind"] not in ("tgc_confirmed", "tgc_back"):
        return None
    return (one(con, "SELECT dm_id FROM tgc_comments WHERE id = ? AND author_id = ? AND dm_chat_id = ?",
                int(m["ref"].split(":")[1]), m["user_id"], chat) or [None])[0]


async def edit_first(cfg: Config, http: httpx.AsyncClient, mid: int, body: dict) -> httpx.Response | None:
    """A verdict on a comment: the "under review" message (first_dm) edited into it. None when Telegram won't (too old,
    deleted by him, blocked): the postman sends it new then (a block: the app's card, take_saved). A flood wait or an
    outage is no refusal: the postman tries the edit again, never a second message."""
    r = await http.post(f"https://api.telegram.org/bot{cfg.bot_token}/editMessageText",
                        json={k: x for k, x in body.items() if k != "link_preview_options"} | {"message_id": mid})
    if r.status_code == 429 or r.status_code >= 500 or (answer := r.json()).get("ok"):
        return r
    if "not modified" in str(answer.get("description")):  # an edit whose answer was lost: it says so already
        return httpx.Response(200, json={"ok": True, "result": {"message_id": mid}})
    return None


def sent(con, m, answer: dict) -> None:
    """The message to the author went out: its chat and id, for the verdict to edit; the app's card doesn't repeat it."""
    if m["kind"] in AUTHOR and isinstance(answer.get("result"), dict) and answer["result"].get("message_id"):
        con.execute("UPDATE tgc_comments SET dm_id = ?, dm_chat_id = ?, shown = 1 WHERE id = ? AND author_id = ?",
                    (answer["result"]["message_id"], m["tg_id"], int(m["ref"].split(":")[1]), m["user_id"]))


def render(con, m, lang: str) -> tuple[str, str | None, str] | None:
    """The postman's text for this feature's messages (outbox._render)."""
    kind, ref = m["kind"], m["ref"].split(":")
    if kind == "tgc_delete_failed":
        return (*texts.bot_message(lang, kind), "capps") if one(con, "SELECT 1 FROM tgc_comments WHERE id = ? AND status = 'queued'", int(ref[1])) else None
    if kind == "tgc_queue":  # to admins and moderators (hourly, or at once for 3+ reports): comments waiting, the backlog
        q = "SELECT COUNT(*) FROM tgc_comments WHERE (status IN ('open', 'queued') OR review = 1) AND (status = 'queued' OR review = 1)"  # the first term: the partial index tgc_comments_pending
        n, old = one(con, q)[0], one(con, q + " AND decided_at < ?", now() - 86400)[0]
        return (*texts.bot_message(lang, kind, n=n, old=old), "capps") if n else None
    if kind in AUTHOR:  # to the author: removed after reports (under review), then the verdict; his own words only with
        # "restored" (to post them again), to him alone (AGENTS.md's one exception for a user's own text)
        c = one(con, "SELECT body, clause FROM tgc_comments WHERE id = ? AND author_id = ? AND " + AUTHOR[kind], int(ref[1]), m["user_id"])
        rule = texts.pick(texts.TGC_RULES, lang).get(c["clause"] or "other") if c else ""
        head = texts.bot_message(lang, kind, rule=rule)[0] if c else ""
        # Telegram counts the words after its HTML is read: a 4096-character comment and the template must fit its 4096
        # UTF-16 units, two bytes each (an emoji is two units)
        room = 2 * 4096 - len(f"{head}\n\n".encode("utf-16-le"))
        words = "\n\n" + html.escape(c["body"].encode("utf-16-le")[:room].decode("utf-16-le", "ignore")) if c and kind == "tgc_back" else ""
        return (head + words, None, "") if c else None
    if kind == "tgc_good":  # to the owner: an accurate reporter, for him to decide about the moderator status
        p = one(con, logic.PERSON + " WHERE u.id = ?", int(ref[1]))
        return (*texts.bot_message(lang, kind, name=logic.short_name(p)), f"u_{p['id']}") if p else None
    return (*texts.bot_message(lang, kind), "")
