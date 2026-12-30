"""The bot's side of the forum channel (tgc.py calls these in its round) (fchannel.py is the map)."""
from __future__ import annotations

import functools
import json
import re

from .. import texts
from . import profiles
from ..db import tx
from .core import PERSON, one, rows, short_name
from .fchannel import HARM


# ---- the bot's side (tgc.py): what to send, what was sent, what to take down

def to_send(con) -> list:
    """Live posts not in the channel yet, oldest first, with their signature: the one fixed when written (signature(),
    never a @username) or the anonymous line; and their photos' files (media paths), in order. A signed post of someone
    banned since stays back (an anonymous one goes, and a club's: held back, it would tell staff who wrote it). ponytail: one person's
    burst goes first and Telegram's own rate limit spaces the round; an order by person would hint who wrote an
    anonymous post, so a flood is a moderator's (take-downs, a ban)"""
    ps = rows(con, """SELECT p.* FROM fchan_posts p LEFT JOIN users u ON u.id = p.user_id WHERE p.status = 'live' AND p.tg_msg IS NULL
        AND COALESCE(p.help_until, 1 << 62) > ? AND (p.anon = 1 OR p.org_id IS NOT NULL OR u.banned_at IS NULL) ORDER BY p.created_at, p.id LIMIT 5""", core.now())
    return [(p["id"], words(con, p["id"], p["body"]), _sign(con, p), [r[0] for r in rows(con, "SELECT path FROM fchan_photos WHERE post_id = ? ORDER BY n", p["id"])]) for p in ps]


def waiting(con) -> set[tuple[str, int]]:
    """The posts and comments due to go out now (bot._rest)."""
    return {("post", p[0]) for p in to_send(con)} | {("reply", r[0]) for r in replies_to_send(con)}


def anon_sign(body: str) -> str:
    """An anonymous post's signature, short and in the post's own script: "Anon" in Russian and Kazakh
    alike for any Cyrillic, else English."""
    return "\u0410\u043d\u043e\u043d\u0438\u043c" if re.search("[\u0400-\u04ff]", body or "") else "Anonymous"


@functools.cache
def _marks() -> tuple[str, frozenset[str], frozenset[str]]:
    """The reply signature's words, every nick (bare and as an anonymous comment's mark), the "Anon" signatures: as orgnames._skeleton reads them."""
    from .orgnames import _skeleton
    names = [texts.nick(a, n) for a in range(len(texts.NICK_ADJ)) for n in range(len(texts.NICK_NOUN))]
    return _skeleton(texts.FCH_REPLY_SIGN), frozenset(_skeleton(f(x)) for x in names for f in (str, lambda x: texts.FCH_COMMENT_NICK.format(nick=x))), \
        frozenset(_skeleton(x) for x in (anon_sign("\u0430"), anon_sign(""), "Anon"))


def anon_mark(name: str) -> bool:
    """A name that reads as an anonymous author's mark: the bot's reply signature's words, any post's nick, or "Anon"
    (letters only: orgnames._skeleton), or as the team's (texts.FCH_TEAM_SIGN). No app nick or Telegram name in the group may carry one (only the bot signs so)."""
    from .orgnames import _skeleton
    sign, nicks, anon = _marks()
    s = _skeleton(name)
    return sign in s or s in anon or re.search("kbt[uy]app", s) is not None or any(n in s for n in nicks)


def _anon_sign(p) -> str:
    """An anonymous post's signature: its nick (Russian, the channel's), or "Anon" for one from before nicks."""
    return texts.nick(p["nick_a"], p["nick_n"]) if p["nick_a"] is not None else anon_sign(p["body"])


def _sign(con, p) -> str:
    """The post's signature in the channel (its last line, after the dash): the one fixed when written, or the anonymous
    line (the channel speaks Russian). A post from before signatures were kept: the short name, as it was signed then."""
    if p["anon"]:
        return _anon_sign(p)
    if p["sign"]:
        return p["sign"]
    who = one(con, PERSON + " WHERE u.id = ?", p["user_id"])
    return short_name(who) if who else "?"


def sending(con, pid: int) -> bool:
    """Marked as on its way (tg_msg 0) before the bot sends it: a send cut off can't go twice by itself (lost())."""
    return con.execute("UPDATE fchan_posts SET tg_msg = 0 WHERE id = ? AND status = 'live' AND tg_msg IS NULL", (pid,)).rowcount > 0


def sent(con, pid: int, msg_id: int, pics: list[int] | None = None) -> None:
    """The bot sent it: its message id kept (an album's first, and each photo's own); deleted or taken down meanwhile,
    the messages go right back out (with the right words if it's past 48 h: a moderator's take-down isn't the
    author's delete)."""
    now = core.now()
    if con.execute("""UPDATE fchan_posts SET tg_msg = ?, posted_at = CASE WHEN tg_msg = 0 THEN ? ELSE COALESCE(posted_at, ?) END,
            edit_sync = NULL WHERE id = ? AND status = 'live' AND tg_msg IN (0, ?)""", (msg_id, now, now, pid, msg_id)).rowcount:
        con.execute("UPDATE fchan_photos SET sync = 0 WHERE post_id = ?", (pid,))  # sent as it is now: nothing left to edit in
        _poll_closes(con, pid)
        for n, m in enumerate(pics or []):
            con.execute("UPDATE fchan_photos SET msg = ? WHERE post_id = ? AND n = ?", (m, pid, n))
        # its author hears it went out (a template, to their own chat alone: an anonymous post stays so); once a post, and
        # only after a moderator let it out (one that went out at once: the app already says so)
        a = one(con, """SELECT f.user_id FROM fchan_posts f JOIN users u ON u.id = f.user_id WHERE f.id = ? AND u.tg_id > 0
                        AND EXISTS (SELECT 1 FROM audit_log WHERE action IN ('fchan_release', 'fchan_undo', 'fchan_restore', 'fchan_republish')
                                    AND target = 'fchan:' || f.id)""", pid)
        if a:
            notify(con, a["user_id"], "fch_posted", f"fp:{pid}", after=now + fchannel_notices.wait(con, f"fp:{pid}"))
        # its author deleted the account while it went out, signed with the name: the signature rewritten next round
        if one(con, "SELECT 1 FROM fchan_posts f JOIN users u ON u.id = f.user_id WHERE f.id = ? AND f.anon = 0 AND f.org_id IS NULL AND f.topic IS NOT 'team' AND u.tg_id < 0", pid):
            con.execute("INSERT OR IGNORE INTO meta (key, value) VALUES (?, '1')", (f"fch_resign:{msg_id}",))
    else:
        p = one(con, "SELECT status FROM fchan_posts WHERE id = ?", pid)
        why = "moderator" if p and p["status"] == "hidden" else "author"
        for m in dict.fromkeys([msg_id] + (pics or [])):
            con.execute("INSERT OR IGNORE INTO tg_unpost (msg_id, why, at, photo) VALUES (?, ?, ?, ?)", (m, why, core.now(), int(bool(pics))))


def edit_refused(con, pid: int, mark: int) -> None:
    """Telegram refused an edit for good (400): the channel would keep words or a picture the post no longer has. Out of
    the channel and held as a refused send (why 'tgno'): a moderator's release sends it anew, a take-down tells its
    author. A newer edit meanwhile (another mark): its own round tries again."""
    with tx(con):
        p = one(con, "SELECT * FROM fchan_posts WHERE id = ? AND status = 'live' AND edit_sync = ? AND tg_msg > 0", pid, mark)
        if not p:
            return
        _unpost(con, p, "moderator")
        _post_off(con, pid)
        con.execute("UPDATE fchan_photos SET msg = NULL, sync = 0 WHERE post_id = ?", (pid,))
        con.execute("UPDATE fchan_posts SET status = 'held', why = 'tgno', tg_msg = NULL, edit_sync = NULL WHERE id = ?", (pid,))


def refused_send(con, pid: int) -> None:
    """Telegram refused it for good (400: a picture's shape or size): not in the channel; a moderator decides (release
    tries once more, take-down tells its author). The round goes on to the next posts."""
    con.execute("UPDATE fchan_posts SET status = 'held', why = 'tgno', tg_msg = NULL WHERE id = ? AND tg_msg = 0", (pid,))


def unsend(con, pid: int) -> None:
    """Telegram refused it (it isn't in the channel): the next round tries again."""
    con.execute("UPDATE fchan_posts SET tg_msg = NULL WHERE id = ? AND tg_msg = 0", (pid,))


def lost(con) -> None:
    """Sends with no answer (a timeout, a crash between the send and sent()): the post may be in the channel or not, and
    a second send would leave a copy nobody can take down. A moderator looks at the channel and decides. ponytail: one
    deleted or taken down while its send was lost stays untracked if it did go out; the bot's one process makes that a
    crash in a two-second window"""
    con.execute("UPDATE fchan_posts SET status = 'held', why = 'lost', tg_msg = NULL WHERE status = 'live' AND tg_msg = 0")


def found(con, msg_id: int, text: str) -> None:
    """The channel post's copy reached the discussion group (tgc.gate): a send whose answer never came (on its way, or
    held as lost since) is in the channel after all. Its message id kept, so the author's delete and a take-down reach
    it; it was live when sent, so live again. Matched by the whole text as the copy shows it, in any format the bot
    used (a send lost across a deploy): the words, an empty line and "— name" (tgc.post_tick's, its italic gone; also
    the plain one), or the signature line first, an empty one, the words (bold gone);
    and only when exactly one post matches and no post holds that message yet:
    another student's same words must never become this one's."""
    if one(con, "SELECT 1 FROM fchan_posts WHERE tg_msg = ?", msg_id):
        return
    hits = [p for p in rows(con, """SELECT * FROM fchan_posts WHERE (status = 'live' AND tg_msg = 0 OR status = 'held' AND why = 'lost'
                OR status = 'hidden' AND tg_msg IS NULL)
            AND ? LIKE '%' || body || '%'""", text) if text in (f"{_sign(con, p)}\n\n{words(con, p['id'], p['body'])}", f"{words(con, p['id'], p['body'])}\n\n— {_sign(con, p)}")]
    if len(hits) == 1:
        p, pid = hits[0], hits[0]["id"]
        if p["status"] == "hidden":  # taken down while its send was on its way: the message goes, the post stays hidden
            pics = rows(con, "SELECT n FROM fchan_photos WHERE post_id = ?", pid)
            for m in {msg_id} | {msg_id + r["n"] for r in pics}:
                con.execute("INSERT OR IGNORE INTO tg_unpost (msg_id, why, at, photo) VALUES (?, 'moderator', ?, ?)", (m, core.now(), int(bool(pics))))
            return
        con.execute("UPDATE fchan_posts SET status = 'live', why = NULL, tg_msg = ?, posted_at = ? WHERE id = ?", (msg_id, core.now(), pid))
        _poll_closes(con, pid)
        # an album: the caption is on its first photo, and Telegram numbers one album's messages in a row, so photo n
        # is this one plus n; each then leaves with the post (else only the first does). ponytail: consecutive
        # ids are how Telegram sends a media group; match the copies' media_group_id if that ever changes
        con.execute("UPDATE fchan_photos SET msg = ? + n WHERE post_id = ?", (msg_id, pid))
        if p["note"] in HARM and guarded(con, p["note"]):  # the AI's look came while it was held as lost
            ai_hide(con, one(con, "SELECT * FROM fchan_posts WHERE id = ?", pid), p["note"])
        elif p["note"] and p["note"] != "check":
            flag(con, "p", pid)


RULES_LATE = 7 * 86400  # a post older than this gets no first comment (its copy never came: no group linked, updates lost)


def rules_due(con) -> list[tuple[int, int]]:
    """Live posts in the channel whose copy reached the group (tgc.gate maps it, fchcopy:<channel message>, the forum
    channel's alone) and that have no first comment of the bot's yet: (post, the copy's id in the group). Whichever
    comes first, the copy or the send's answer, the round after both finds it. rules_for is the channel message it was
    written under: a post brought back (a new message) gets one again."""
    return [(p[0], int(p[1])) for p in rows(con, """SELECT p.id, m.value FROM fchan_posts p JOIN meta m ON m.key = 'fchcopy:' || p.tg_msg
        WHERE p.status = 'live' AND p.tg_msg > 0 AND p.rules_for IS NOT p.tg_msg AND p.created_at > ? ORDER BY p.created_at, p.id LIMIT 5""", core.now() - RULES_LATE)]


def copied(con, msg_id: int, copy: int) -> None:
    """A forum channel message's copy in the group (tgc.gate, the sender checked): never another channel's same number."""
    con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (f"fchcopy:{msg_id}", str(copy)))


RULES_TRIES = 3  # a 400 that isn't "the copy is gone" (rights, a setup slip): tried again, this often, within a day


def rules_retry(con, pid: int) -> bool:
    """One more failed try of a post's first comment: True to try again next round (released), False to give up."""
    key = f"fchrules:{pid}"
    n, first = map(int, ((one(con, "SELECT value FROM meta WHERE key = ?", key) or ["0 " + str(core.now())])[0]).split())
    if n + 1 < RULES_TRIES and first > core.now() - 86400:
        con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, f"{n + 1} {first}"))
        rules_unclaim(con, pid)
        return True
    con.execute("DELETE FROM meta WHERE key = ?", (key,))
    return False


def rules_claim(con, pid: int) -> bool:
    return con.execute("UPDATE fchan_posts SET rules_for = tg_msg WHERE id = ? AND tg_msg > 0 AND rules_for IS NOT tg_msg", (pid,)).rowcount > 0


def rules_unclaim(con, pid: int) -> None:
    con.execute("UPDATE fchan_posts SET rules_for = NULL WHERE id = ?", (pid,))


def rules_sent(con, pid: int, msg_id: int) -> None:
    """The first comment's id in the group: the Forum tab's link opens the comments there (?comment=)."""
    con.execute("UPDATE fchan_posts SET rules_msg = ? WHERE id = ?", (msg_id, pid))
    con.execute("DELETE FROM meta WHERE key = ?", (f"fchrules:{pid}",))


def commented(con, root: int, msg_id: int, tg: int, bot_reply: int | None = None, body: str = "", name: str = "",
              reply_to: int | None = None, *, attached: tuple[str, str | None, str] | None = None, chat: int = 0) -> None:
    """A student's comment (msg_id in the group) in the thread under this group copy (tgc.gate): counted on the forum
    post it copies, if it is one, once per message (a batch replayed after a restart counts nothing twice), his face
    kept for the card, his words and Telegram display name kept for the app's thread (thread()), as the group shows them. ponytail: a comment its author deletes in Telegram stays counted (the Bot API never says); a
    report's deletion leaves (migration 107's trigger); fine for a hint. A scan of fchcopy: keys per comment; an index on value if it grows"""
    with tx(con):
        if bot_reply:
            original = one(con, """SELECT r.tg_msg FROM fchan_comment_photos f JOIN fchan_replies r ON r.id = f.reply_id
                WHERE f.msg = ? AND r.status = 'live'""", bot_reply)
            if original:
                if reply_to == bot_reply:
                    reply_to = original[0]
                if root == bot_reply:
                    root = original[0]
                bot_reply = original[0]
        p = one(con, """SELECT id FROM fchan_posts WHERE tg_msg > 0 AND tg_msg =
            (SELECT CAST(substr(key, 9) AS INTEGER) FROM meta WHERE key >= 'fchcopy:' AND key < 'fchcopy;' AND value = ?)""", str(root))
        answer = one(con, "SELECT post_id AS id, id IN (SELECT reply_id FROM fchan_signed) AS signed FROM fchan_replies WHERE tg_msg = ? AND tg_msg > 0 AND status = 'live'",
                     bot_reply) if bot_reply else None
        if not p and root == bot_reply:  # Telegram supplied just the parent message, which we sent under this post.
            p = answer
        u = one(con, "SELECT id FROM users WHERE tg_id = ?", tg)
        # Couch critic: a first comment under a post may raise its level (profiles.CRITIC), told like any level
        before = profiles._levels(con, u["id"]) if p and u and profiles.CRITIC_ON else None
        # reply_to: the comment it answers in the thread (never the post's copy), for the app's quote
        if p and u and con.execute("INSERT OR IGNORE INTO fchan_comments (msg_id, post_id, user_id, at, body, name, reply_to, media, photo_source, photo_retry) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, -1)",
                                   (msg_id, p["id"], u["id"], core.now(), body[:4096], " ".join(name.split())[:64],
                                    reply_to if reply_to and reply_to != root else None,
                                    attached and attached[0], attached and attached[2])).rowcount:
            if attached and attached[1]:
                comment_photos.queue(con, msg_id, u["id"], attached[1], chat, attached[2])
            con.execute("UPDATE fchan_posts SET comments = comments + 1 WHERE id = ?", (p["id"],))
            read(con, u["id"], p["id"])
            under = answer and answer["id"] == p["id"]
            # a comment the bot sent from the app, answered in Telegram (which tells nobody: the bot wrote it): its author
            told = answered(con, p["id"], bot_reply, u["id"]) if under and answer["signed"] else None
            if told != one(con, "SELECT user_id FROM fchan_posts WHERE id = ?", p["id"])[0]:
                _comment_note(con, p["id"], u["id"], bool(under and not answer["signed"]))
            if before is not None:
                profiles._celebrate(con, u["id"], before)


def comment_edited(con, msg_id: int, body: str, *, attached: tuple[str, str | None, str] | None = None, chat: int = 0) -> None:
    """Mirror the edited caption. A replaced photo revokes the old copy before any new file is fetched."""
    with tx(con):
        c = one(con, """UPDATE fchan_comments SET body = ?, media = ? WHERE msg_id = ? AND body IS NOT NULL AND gone = 0
            RETURNING user_id, post_id, photo_source""", body[:4096], attached and attached[0], msg_id)
        source = attached[2] if attached else None
        if c and source != c["photo_source"]:
            if con.execute("DELETE FROM fchan_comment_photos WHERE comment_id = ?", (msg_id,)).rowcount:
                con.execute("INSERT INTO live_log (topic, ref) VALUES ('fc', ?)", (c["post_id"],))
            con.execute("UPDATE fchan_comments SET photo_file = NULL, photo_source = ?, photo_retry = -1 WHERE msg_id = ?", (source, msg_id))
            if attached and attached[1]:
                comment_photos.queue(con, msg_id, c["user_id"], attached[1], chat, source)


_UNTOLD = "user_id = ? AND kind = 'fch_comments' AND ref IN (?, ?, ?) AND sent_at IS NULL AND error IS NULL"


def _of(uid: int, pid: int) -> tuple:
    return uid, f"fc:{pid}", f"fa:{pid}", f"fm:{pid}"


def untold(con, uid: int, pid: int) -> bool:
    """A notice of an answer under this post still waits for them (most readings find none: no write lock for those)."""
    return one(con, f"SELECT 1 FROM bot_outbox WHERE {_UNTOLD}", *_of(uid, pid)) is not None


def read(con, uid: int, pid: int) -> None:
    """They have this post's answers before them (the thread opened or read again, a comment written there in Telegram):
    a notice of them that has not gone yet goes no more. The name's and the mask's alike. When they read is not kept
    (send_after 0), and an answer that comes after it queues the notice again."""
    con.execute(f"UPDATE bot_outbox SET error = 'gone', send_after = 0 WHERE {_UNTOLD}", _of(uid, pid))


def _comment_note(con, pid: int, commenter: int, answer: bool, masked: bool = False) -> None:
    """One private outbox row per post. While delivery is pending, further comments are covered by that row; after it, each tells anew.
    masked: as fchannel_replies.answered (a signed post's author hears even of their own mask)."""
    t = core.now()
    con.execute("""INSERT INTO bot_outbox (user_id, kind, ref, payload, send_after)
        SELECT u.id, 'fch_comments', 'fc:' || p.id, ?, ? FROM fchan_posts p JOIN users u ON u.id = p.user_id
        WHERE p.id = ? AND p.status = 'live' AND p.tg_msg > 0 AND (u.id != ? OR ? AND p.anon = 0) AND u.n_forum_comments = 1
          AND u.tg_id > 0 AND u.can_dm = 1 AND u.banned_at IS NULL
        ON CONFLICT (user_id, kind, ref) DO UPDATE SET payload = excluded.payload, send_after = excluded.send_after,
          sent_at = NULL, error = NULL WHERE sent_at IS NOT NULL OR (error IS NOT NULL AND send_after <= ?)""",
        ('{"answer":true}' if answer else "{}", t + fchannel_notices.wait(con, f"fc:{pid}"), pid, commenter, masked, t))


def _reply_note(con, pid: int, uid: int, ref: str = "fa") -> None:
    """Someone answered my comment under this post (fchannel.answered): one private outbox row per post, as _comment_note
    (the same kind and switch; ref fa:<post>, rendered as fch_comment_reply). No word of who answered.
    ref fm: my comment under a mask, while smart notices are on: a row of its own, the name's never waits for it."""
    t = core.now()
    con.execute("""INSERT INTO bot_outbox (user_id, kind, ref, payload, send_after)
        SELECT u.id, 'fch_comments', ? || p.id, '{}', ? FROM fchan_posts p JOIN users u ON u.id = ?
        WHERE p.id = ? AND p.status = 'live' AND p.tg_msg > 0 AND u.n_forum_comments = 1
          AND u.tg_id > 0 AND u.can_dm = 1 AND u.banned_at IS NULL
        ON CONFLICT (user_id, kind, ref) DO UPDATE SET send_after = excluded.send_after,
          sent_at = NULL, error = NULL WHERE sent_at IS NOT NULL OR (error IS NOT NULL AND send_after <= ?)""",
        (f"{ref}:", t + fchannel_notices.wait(con, f"{ref}:{pid}"), uid, pid, t))


def reacted(con, upd: dict) -> None:
    """Telegram's message_reaction_count on a channel post (the bot is the channel's admin): the post's reactions now,
    {"👍": 3, "custom:<id>": 1, "paid": 2}, replacing the last ones (Telegram sends totals, a few minutes apart)."""
    out = {}
    for r in upd.get("reactions") or []:
        ty = r.get("type") or {}
        key = ty.get("emoji") if ty.get("type") == "emoji" else f"custom:{ty.get('custom_emoji_id')}" if ty.get("type") == "custom_emoji" else ty.get("type")
        if key and isinstance(r.get("total_count"), int) and r["total_count"] > 0:
            out[str(key)[:64]] = r["total_count"]
    con.execute("UPDATE fchan_posts SET reactions = ? WHERE tg_msg = ? AND tg_msg > 0",
                (json.dumps(out, ensure_ascii=False) if out else None, int(upd.get("message_id") or 0)))


def sweep(con) -> None:
    """What the privacy policy promises: a deleted post's wordless row after its day, a taken-down one after 30 days.
    Every 5 minutes (the bot's round): a DELETE takes the write lock even finding nothing."""
    expire_help(con)  # every round: an ask for help leaves on its minute
    if not core._once(con, "fch_sweep", str(core.now() // 300)):
        return
    # a taken-down one's 30 days run from the take-down (an old post hidden today still has its Undo and its appeal)
    fresh = "EXISTS (SELECT 1 FROM audit_log a WHERE a.target = '{}:' || {}.id AND a.action IN ({}) AND a.at >= ?)"
    expired = "status = 'gone' AND created_at < ? OR status = 'hidden' AND created_at < ? AND NOT " + fresh.format(
        "fchan", "fchan_posts", "'fchan_hide', 'fchan_ai_hide', 'fchan_auto_hide'")
    month = core.now() - 30 * 86400
    cutoff = (core.now() - 86400, month, month)
    with tx(con):
        con.execute(f"""INSERT OR IGNORE INTO meta (key, value) SELECT 'fchdrop:' || tg_msg,
            ? || CASE WHEN status = 'hidden' THEN ':moderator' ELSE '' END FROM fchan_replies
            WHERE tg_msg > 0 AND post_id IN (SELECT id FROM fchan_posts WHERE {expired})""", (core.now(), *cutoff))
        con.execute("DELETE FROM fchan_posts WHERE " + expired, cutoff)
    con.execute("DELETE FROM fchan_comment_photos WHERE user_id IS NOT NULL AND created_at <= ?", (core.now() - PHOTO_FRESH,))
    con.execute("DELETE FROM fchan_photos WHERE post_id IS NULL AND edit_id IS NULL AND created_at < ?", (core.now() - PHOTO_FRESH,))  # picked, never posted
    # edits after their day (the pace's), but never one still waiting for its moderator
    con.execute("DELETE FROM fchan_edits WHERE created_at < ? AND status NOT IN ('check', 'held')", (core.now() - 86400,))
    con.execute("DELETE FROM meta WHERE key >= 'fchup:' AND key < 'fchup;' AND CAST(substr(key, length(rtrim(key, '0123456789')) + 1) AS INTEGER) < ?",
                (core.now() // 3600 - 1,))  # the upload counts of past hours
    con.execute("""DELETE FROM bot_outbox WHERE (kind IN ('fch_posted', 'fch_declined', 'fch_comments', 'fch_hot', 'fch_reactions')
            OR kind = 'fch_hidden' AND ref LIKE 'fx:%') AND CAST(substr(ref, 4) AS INTEGER) NOT IN (SELECT id FROM fchan_posts)
        OR kind = 'fch_hidden' AND ref LIKE 'fy:%' AND CAST(substr(ref, 4) AS INTEGER) NOT IN (SELECT id FROM fchan_replies)
        OR kind = 'fch_comments' AND ref LIKE 'fm:%' AND send_after < ?
        OR kind = 'fch_pick' AND send_after < ?""", (core.now() - 86400, month))  # a swept post's notes too; a pick stays its month, it counts in the week's limit; who wears a mask here, a day
    # replies deleted, taken down or never decided, out of the group: after the same 30 days (a deleted one is wordless already)
    con.execute("DELETE FROM fchan_replies WHERE status IN ('gone', 'hidden', 'held') AND COALESCE(tg_msg, 0) = 0 AND created_at < ? AND NOT (status = 'hidden' AND "
                + fresh.format("fchanr", "fchan_replies", "'fchan_reply_hide', 'fchan_reply_ai_hide', 'fchan_reply_auto_hide'") + ")", (month, month))


def unposts(con) -> list:
    """Channel messages due to leave now, oldest first."""
    return rows(con, "SELECT msg_id, why, photo FROM tg_unpost WHERE at <= ? ORDER BY at LIMIT 20", core.now())


def unpost_later(con, msg_id: int) -> None:
    """Neither deleted nor edited (rights lost?): still public, so tried again in 10 minutes, never dropped."""
    con.execute("UPDATE tg_unpost SET at = ? WHERE msg_id = ?", (core.now() + 600, msg_id))


def copy_gone(con, msg_id: int) -> None:
    """A channel post left: its copy in the discussion group (the words again, the comments' root) is to go too, now or
    once the copy's mapping arrives (tgc.gate writes it when Telegram forwards the post into the group)."""
    con.execute("INSERT OR IGNORE INTO meta (key, value) VALUES (?, ?)", (f"fchgone:{msg_id}", str(core.now())))


def copies(con) -> list[tuple[str, int | None]]:
    """Group copies to delete: (key, the copy's id); None once a week passed with no mapping (no group linked)."""
    out = []
    for key, at in rows(con, "SELECT key, value FROM meta WHERE key >= 'fchgone:' AND key < 'fchgone;'"):
        root = one(con, "SELECT value FROM meta WHERE key = ?", f"fchcopy:{key.split(':')[1]}")  # the forum channel's copy alone
        if root:
            out.append((key, int(root[0])))
        elif int(at) < core.now() - 7 * 86400:
            out.append((key, None))
    return out


def copy_done(con, key: str, root: int | None) -> None:
    con.execute("DELETE FROM meta WHERE key IN (?, ?, ?)", (key, f"tgcpost:{root}", f"fchcopy:{key.split(':')[1]}"))


def unposted(con, msg_id: int) -> None:
    """Out of the channel: a taken-down post forgets its message (a Bring back is a new one)."""
    con.execute("DELETE FROM tg_unpost WHERE msg_id = ?", (msg_id,))
    con.execute("DELETE FROM meta WHERE key = ?", (f"fchmoved:{msg_id}",))
    for (pid,) in rows(con, "SELECT id FROM fchan_posts WHERE tg_msg = ? AND status = 'hidden'", msg_id):
        unsent_off(con, pid)  # the take-down stands now: its replies never sent never go
    con.execute("UPDATE fchan_posts SET tg_msg = NULL, rules_msg = NULL, comments = 0 WHERE tg_msg = ? AND status = 'hidden'", (msg_id,))
    con.execute("UPDATE fchan_photos SET msg = NULL WHERE msg = ? AND post_id IN (SELECT id FROM fchan_posts WHERE status = 'hidden')", (msg_id,))


# the other domains' and the sibling files', imported last: each needs the other's names only when a function runs
from . import core, fchannel_notices  # noqa: E402
from .seats import notify  # noqa: E402
from .fchannel_photos import PHOTO_FRESH  # noqa: E402
from . import fchannel_comment_photos as comment_photos  # noqa: E402
from .fchannel_polls import _poll_closes, expire_help, words  # noqa: E402
from .fchannel_replies import _post_off, answered, replies_to_send, unsent_off  # noqa: E402
from .fchannel_free import flag, guarded  # noqa: E402
from .fchannel_post import _unpost, ai_hide  # noqa: E402
