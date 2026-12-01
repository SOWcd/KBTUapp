"""Replies under a channel post: the anonymous author's through the bot, and signed comments (fchannel.py is the map)."""
from __future__ import annotations

import re

from .. import texts
from ..db import tx
from .core import ApiError, PERSON, Viewer, log_action, need_student, one, rows, short_name
from .fchannel import UNDO_WINDOW, _clean, _meaningful, _nick


# ---- the anonymous author's replies in the comments
# The author of an anonymous post answers under it through the bot, so the answer doesn't carry their Telegram account.
# No comment list in the app (other people's words are never stored): the reply goes to the thread, or to a comment
# whose Telegram link the author pasted, checked against fchan_comments. Its own AI look, then the bot sends it once
# (no pause). Stored without a user id: the post
# is the only way to its author (the owner's reveal, account deletion), and the replies go with it.
# A signed comment (comment_*) is the other kind of row in the same table: fchan_signed names its commenter, it is
# signed with their short name, and is never an anonymous author's (the caps and views below split on that table).

REPLY_GAP = 10            # seconds between an author's replies (a minute stalls a live talk)
# a post's replies a day: the others' comments under it the bot saw (fchan_comments: students', still up or not; the
# author's own from their account left out, or they could buy replies with them) and REPLIES_MORE on top: as many
# answers as there are people talking, plus a few for the thread
REPLIES_MORE = 5
COMMENT_LINK = re.compile(r"(?:https?://)?(?:t|telegram)\.me/(?:s/)?(\w{4,32})/(\d+)/?\?(?:[^#\s]*&)?comment=(\d+)(?:[&#]\S*)?", re.I)


def _my_anon_post(con, v: Viewer, pid: int):
    """My anonymous post, in the channel with its copy in the group (the thread to answer in); else not found."""
    p = one(con, "SELECT * FROM fchan_posts WHERE id = ? AND user_id = ? AND anon = 1 AND status = 'live' AND tg_msg > 0", pid, v.id)
    if not p or not one(con, "SELECT 1 FROM meta WHERE key = ?", f"fchcopy:{p['tg_msg']}"):
        raise ApiError("not_found")
    return p


def _reply_shape(r) -> dict:
    """What the author sees of a reply: its words and where it stands (checking, held, soon, sent, removed)."""
    state = ("checking" if r["why"] == "check" else "maybe" if r["why"] == "lost" else "held") if r["status"] == "held" else \
        ("sent" if r["tg_msg"] else "soon") if r["status"] == "live" else "missing" if r["why"] == "missing" else "removed"
    return {"id": r["id"], "body": r["body"], "comment": r["comment_msg"], "state": state, "at": r["created_at"]}


def replies(con, v: Viewer, pid: int) -> list[dict]:
    """My replies under my post, newest first (the author's own view, the only one that ties them to anyone)."""
    need_student(v)
    if not one(con, "SELECT 1 FROM fchan_posts WHERE id = ? AND user_id = ? AND anon = 1 AND status != 'gone'", pid, v.id):
        raise ApiError("not_found")
    return [_reply_shape(r) for r in rows(con, """SELECT * FROM fchan_replies WHERE post_id = ? AND (status != 'gone' OR why = 'missing')
        AND id NOT IN (SELECT reply_id FROM fchan_signed) ORDER BY id DESC LIMIT 30""", pid)]


def reply_reserve(con, v: Viewer, pid: int, body: dict) -> tuple[int, str]:
    """A reply, held ('check') before the AI looks, the caps counted in the same transaction: REPLY_GAP apart (all my
    posts), the day's cap under a post (REPLIES_MORE; deleting one buys nothing back). The comment by its link: under
    this post's message, a student's comment the bot saw (fchan_comments) and still up."""
    need_student(v)
    text = _clean(body.get("body"))
    link = str(body.get("link") or "").strip()
    with tx(con):
        p = _my_anon_post(con, v, pid)
        comment = None
        if link:
            m = COMMENT_LINK.fullmatch(link)
            # a student's comment from Telegram, or one signed in the app (the bot's message: fchan_comments never sees it)
            if not m or int(m[2]) != p["tg_msg"] or not (one(con, "SELECT 1 FROM fchan_comments WHERE msg_id = ? AND post_id = ? AND gone = 0", int(m[3]), pid)
                    or one(con, "SELECT 1 FROM fchan_replies r JOIN fchan_signed s ON s.reply_id = r.id WHERE r.tg_msg = ? AND r.post_id = ? AND r.status = 'live'", int(m[3]), pid)):
                raise ApiError("bad_input", "comment")
            comment = int(m[3])
        last = one(con, """SELECT MAX(r.created_at) FROM fchan_replies r JOIN fchan_posts p ON p.id = r.post_id
                           WHERE p.user_id = ? AND r.id NOT IN (SELECT reply_id FROM fchan_signed)""", v.id)[0]
        if last and last > core.now() - REPLY_GAP:
            raise ApiError("rate_limited", "replies")
        if one(con, "SELECT COUNT(*) FROM fchan_replies WHERE post_id = ? AND id NOT IN (SELECT reply_id FROM fchan_signed) AND created_at > ?", pid, core.now() - 86400)[0] >= reply_cap(con, p):
            raise ApiError("rate_limited", "replies")
        rid = _next_id(con, "fchan_replies")
        con.execute("INSERT INTO fchan_replies (id, post_id, comment_msg, body, status, why, created_at) VALUES (?, ?, ?, ?, 'held', 'check', ?)",
                    (rid, pid, comment, text, core.now()))
        return rid, text


def reply_cap(con, p) -> int:
    """This post's replies a day: the others' comments under it the bot saw, and REPLIES_MORE. ponytail: a friend's
    comments deleted in Telegram still count (no delete event reaches the bot); each reply still has its AI look and
    REPLY_GAP. Count DISTINCT user_id if friends ever farm it."""
    return one(con, """SELECT COUNT(*) FROM fchan_comments c JOIN students s ON s.user_id = c.user_id
                       WHERE c.post_id = ? AND c.user_id != ?""", p["id"], p["user_id"])[0] + REPLIES_MORE + \
        one(con, """SELECT COUNT(*) FROM fchan_replies r JOIN fchan_signed s ON s.reply_id = r.id
                    WHERE r.post_id = ? AND s.user_id != ? AND r.status != 'held'""", p["id"], p["user_id"])[0]  # the signed ones from the app, past their check


COMMENTS_DAY = 60  # a person's signed comments a day, all posts (their own rows counted: deleting one buys nothing back)


def comment_reserve(con, v: Viewer, pid: int, body: dict) -> tuple[int, str]:
    """A signed comment under any live post of the channel (not my own anonymous one: there I answer as the mask),
    held ('check') before the AI looks, REPLY_GAP apart and COMMENTS_DAY a day, counted in the same transaction. It
    goes under the post's copy in the group, signed with my short name, once the AI's yes or a moderator's."""
    need_student(v)
    text = _clean(body.get("body"))
    if not _meaningful(text):
        raise ApiError("bad_input", "short")
    with tx(con):
        p = one(con, "SELECT * FROM fchan_posts WHERE id = ? AND status = 'live' AND tg_msg > 0", pid)
        if not p:
            raise ApiError("not_found", "post")
        if not one(con, "SELECT 1 FROM meta WHERE key = ?", f"fchcopy:{p['tg_msg']}"):
            raise ApiError("not_found", "copy")
        if p["anon"] and p["user_id"] == v.id:
            raise ApiError("conflict", "own")
        mine = "FROM fchan_replies r JOIN fchan_signed s ON s.reply_id = r.id WHERE s.user_id = ?"
        last = one(con, "SELECT MAX(r.created_at) " + mine, v.id)[0]
        if last and last > core.now() - REPLY_GAP:
            raise ApiError("rate_limited", "comments")
        if one(con, "SELECT COUNT(*) " + mine + " AND r.created_at > ?", v.id, core.now() - 86400)[0] >= COMMENTS_DAY:
            raise ApiError("rate_limited", "comments")
        rid = _next_id(con, "fchan_replies")
        con.execute("INSERT INTO fchan_replies (id, post_id, body, status, why, created_at) VALUES (?, ?, ?, 'held', 'check', ?)", (rid, pid, text, core.now()))
        con.execute("INSERT INTO fchan_signed (reply_id, user_id) VALUES (?, ?)", (rid, v.id))
        return rid, text


def thread(con, v: Viewer, pid: int) -> list[dict]:
    """The comments written in the app under a live post, oldest first: the sent ones (signed with a name, or an anonymous
    author's mark: the same for every viewer) and my own signed ones with where each stands. Comments written in
    Telegram aren't here: the app never keeps other people's words."""
    p = one(con, "SELECT * FROM fchan_posts WHERE id = ? AND status = 'live' AND tg_msg > 0", pid)
    if not p:
        raise ApiError("not_found")
    rs = rows(con, """SELECT r.*, s.user_id AS who FROM fchan_replies r LEFT JOIN fchan_signed s ON s.reply_id = r.id
                      WHERE r.post_id = ? AND (r.status = 'live' AND r.tg_msg > 0 OR s.user_id = ? AND r.status IN ('held', 'live'))
                      ORDER BY r.id DESC LIMIT 100""", pid, v.id)[::-1]
    ids = sorted({r["who"] for r in rs if r["who"]})
    names = {x["id"]: x for x in rows(con, f"{PERSON} WHERE u.id IN ({','.join('?' * len(ids))})", *ids)} if ids else {}
    return [{"id": r["id"], "body": r["body"], "at": r["created_at"], "state": _reply_shape(r)["state"] if r["who"] == v.id else "sent",
             "mine": r["who"] == v.id, "anon": r["who"] is None, "nick": _nick(p) if r["who"] is None else None,
             "name": short_name(names[r["who"]]) if r["who"] in names else None} for r in rs]


def reply_settle(con, v: Viewer, pid: int, rid: int, verdict: str | None) -> dict:
    """The AI's word (ai.screen_reply): 'ok' goes out; 'person', 'flag' or no answer wait for a moderator."""
    with tx(con):
        if not one(con, """SELECT 1 FROM fchan_replies r JOIN fchan_posts p ON p.id = r.post_id LEFT JOIN fchan_signed s ON s.reply_id = r.id
                WHERE r.id = ? AND p.id = ? AND (s.user_id = ? OR s.user_id IS NULL AND p.user_id = ?)""", rid, pid, v.id, v.id):
            raise ApiError("not_found", "settle")
        if verdict == "ok":
            con.execute("UPDATE fchan_replies SET status = 'live', why = NULL, send_at = ? WHERE id = ? AND status = 'held' AND why = 'check'", (core.now(), rid))
        else:
            con.execute("UPDATE fchan_replies SET why = ? WHERE id = ? AND status = 'held' AND why = 'check'",
                        ({"person": "person", "flag": "ai"}.get(verdict or "", "check"), rid))
        return _reply_shape(one(con, "SELECT * FROM fchan_replies WHERE id = ?", rid))


def _drop(con, r, why: str, status: str = "gone", delay: int = 0) -> None:
    """A reply off: the words wiped when its author deletes it (a takedown keeps them 30 days for an undo); out of the
    group in the bot's round (now, or after the undo minute)."""
    con.execute("""UPDATE fchan_replies SET status = ?, why = ?, body = CASE WHEN ? = 'gone' THEN '' ELSE body END,
                   ai_reason = CASE WHEN ? = 'gone' THEN NULL ELSE ai_reason END, drop_at = ? WHERE id = ?""",
                (status, why, status, status, core.now() + delay, r["id"]))


def reply_delete(con, v: Viewer, rid: int) -> None:
    """The author deletes their reply: through the post (no user id on an anonymous reply); a signed comment, by its commenter."""
    with tx(con):
        r = one(con, """SELECT r.* FROM fchan_replies r JOIN fchan_posts p ON p.id = r.post_id LEFT JOIN fchan_signed s ON s.reply_id = r.id
                        WHERE r.id = ? AND (s.user_id = ? OR s.user_id IS NULL AND p.user_id = ?) AND r.status != 'gone'""", rid, v.id, v.id)
        if not r:
            raise ApiError("not_found")
        _drop(con, r, "author")


def _post_off(con, pid: int, delay: int = 0) -> None:
    """The post left (deleted, taken down): its replies leave the group with it (an undo of the post inside the minute
    keeps the sent ones: the round only takes a live reply out while its post isn't live); unsent ones never go."""
    con.execute("UPDATE fchan_replies SET drop_at = ? WHERE post_id = ? AND tg_msg >= 0", (core.now() + delay, pid))  # 0: on its way, reply_sent keeps it
    con.execute("UPDATE fchan_replies SET status = 'hidden', why = 'post' WHERE post_id = ? AND status IN ('held', 'live') AND tg_msg IS NULL", (pid,))


REPLY_HIDE_AT = 3  # distinct reporters, each verified over tgcomments.REPORTER_AGE ago: the reply leaves at once, a moderator decides


def reply_reported(con, reporter_tg: int, msg_id: int) -> bool:
    """/report on the bot's reply in the group (tgc._report): once per reporter (fchan_reply_reports), the reporter told
    as for a comment, the moderators pinged at once (one note a reply, at its first report; the Admin sheet lists it). REPLY_HIDE_AT
    long-verified reporters take it down at once (as a moderator's take-down: Undo, Bring back). False: not ours."""
    from .tgcomments import REPORTER_AGE, _mods, report_closed
    with tx(con):
        r = one(con, """SELECT r.*, COALESCE(s.user_id, p.user_id) AS author FROM fchan_replies r JOIN fchan_posts p ON p.id = r.post_id
            LEFT JOIN fchan_signed s ON s.reply_id = r.id
            WHERE r.tg_msg = ? AND r.tg_msg > 0 AND r.status = 'live' AND p.status = 'live'""", msg_id)
        u = one(con, "SELECT id FROM users WHERE tg_id = ?", reporter_tg)
        if not r or not u:
            return bool(r)
        if report_closed(con, u["id"]):
            return True
        if u["id"] != r["author"] and con.execute("INSERT OR IGNORE INTO fchan_reply_reports (reply_id, user_id, at) VALUES (?, ?, ?)",
                                                  (r["id"], u["id"], core.now())).rowcount:
            notify_staff(con, _mods(con), "fch_reply_queue", f"rq:{r['id']}")
            n = one(con, """SELECT COUNT(*) FROM fchan_reply_reports x JOIN students s ON s.user_id = x.user_id AND s.manual = 0
                WHERE x.reply_id = ? AND s.verified_at < ?""", r["id"], core.now() - REPORTER_AGE)[0]
            if n >= REPLY_HIDE_AT:
                _drop(con, r, "reports", "hidden", UNDO_WINDOW)
                log_action(con, None, "fchan_reply_auto_hide", f"fchanr:{r['id']}")
        notify(con, u["id"], "tgc_report_ok", f"rr:{r['id']}")
    return True


# the bot's side (tgc.post_tick)

def replies_to_send(con) -> list:
    """Replies due now: live, the post live in the channel (its author's ban plays no part: held back, it would tell
    staff who wrote an anonymous post), a signed one's commenter not banned: (id, words, the
    message to answer: the comment or the post's copy in the group, the signature: the post's nick or the plain mark)."""
    out = []
    for r in rows(con, """SELECT r.*, m.value AS root, p.nick_a, p.nick_n, s.user_id AS who FROM fchan_replies r
        JOIN fchan_posts p ON p.id = r.post_id AND p.status = 'live' AND p.tg_msg > 0
        LEFT JOIN fchan_signed s ON s.reply_id = r.id LEFT JOIN users c ON c.id = s.user_id
        JOIN meta m ON m.key = 'fchcopy:' || p.tg_msg WHERE r.status = 'live' AND r.tg_msg IS NULL AND r.send_at <= ?
        AND (s.user_id IS NULL OR c.banned_at IS NULL) ORDER BY r.send_at LIMIT 5""", core.now()):
        if r["who"]:  # a signed comment: the commenter's short name, as a signed post's
            who = one(con, PERSON + " WHERE u.id = ?", r["who"])
            sign = short_name(who) if who else "?"
        else:
            sign = texts.FCH_REPLY_NICK.format(nick=texts.nick(r["nick_a"], r["nick_n"])) if r["nick_a"] is not None else texts.FCH_REPLY_SIGN
        out.append((r["id"], r["body"], r["comment_msg"] or int(r["root"]), sign))
    return out


def reply_sending(con, rid: int) -> bool:
    return con.execute("UPDATE fchan_replies SET tg_msg = 0 WHERE id = ? AND status = 'live' AND tg_msg IS NULL", (rid,)).rowcount > 0


def reply_sent(con, rid: int, msg_id: int) -> None:
    """Its message id kept; it or its post deleted or taken down meanwhile, it leaves the group right away (a post's
    take-down keeps its undo minute: _post_off stamped drop_at). An erased row still queues its delivered message."""
    with tx(con):
        if con.execute("UPDATE fchan_replies SET tg_msg = ? WHERE id = ? AND tg_msg = 0", (msg_id, rid)).rowcount:
            r = one(con, "SELECT r.post_id, s.user_id FROM fchan_replies r JOIN fchan_signed s ON s.reply_id = r.id WHERE r.id = ?", rid)
            if r:  # a signed comment counts on its post, and tells its author as a comment from Telegram does
                con.execute("UPDATE fchan_posts SET comments = comments + 1 WHERE id = ?", (r["post_id"],))
                _comment_note(con, r["post_id"], r["user_id"], False)
        elif not one(con, "SELECT 1 FROM fchan_replies WHERE id = ? AND tg_msg = ?", rid, msg_id):  # not a repeat of this send
            con.execute("INSERT OR IGNORE INTO meta (key, value) VALUES (?, ?)", (f"fchdrop:{msg_id}", core.now()))
        con.execute("""UPDATE fchan_replies SET drop_at = COALESCE(drop_at, ?) WHERE id = ? AND (status != 'live'
            OR post_id IN (SELECT id FROM fchan_posts WHERE status != 'live'))""", (core.now(), rid))


def reply_unsend(con, rid: int) -> None:
    con.execute("UPDATE fchan_replies SET tg_msg = NULL WHERE id = ? AND tg_msg = 0", (rid,))


def reply_missing(con, rid: int) -> None:
    """Telegram: the comment answered is gone. The reply is dropped (never sent elsewhere), its author told."""
    r = one(con, """SELECT COALESCE(s.user_id, p.user_id) AS user_id FROM fchan_replies r JOIN fchan_posts p ON p.id = r.post_id
                    LEFT JOIN fchan_signed s ON s.reply_id = r.id WHERE r.id = ? AND r.tg_msg = 0""", rid)
    if r:
        con.execute("UPDATE fchan_replies SET status = 'gone', why = 'missing', body = '', ai_reason = NULL, tg_msg = NULL WHERE id = ?", (rid,))
        notify(con, r["user_id"], "fch_reply_gone", f"fg:{rid}")


def replies_lost(con) -> None:
    """A send with no answer: to a moderator, never sent twice by itself (as lost())."""
    con.execute("UPDATE fchan_replies SET status = 'held', why = 'lost', tg_msg = NULL WHERE status = 'live' AND tg_msg = 0")


def reply_drops(con) -> list:
    """Replies to take out of the group now: (id, message, why) deleted by the author, taken down, or their post left."""
    return [tuple(r) for r in rows(con, """SELECT r.id, r.tg_msg, CASE WHEN r.status = 'hidden' THEN 'moderator' ELSE 'author' END FROM fchan_replies r
        JOIN fchan_posts p ON p.id = r.post_id WHERE r.tg_msg > 0 AND r.drop_at <= ? AND (r.status != 'live' OR p.status != 'live')
        UNION ALL SELECT 0, CAST(substr(key, 9) AS INTEGER), CASE WHEN value LIKE '%:moderator' THEN 'moderator' ELSE 'author' END FROM meta
        WHERE key >= 'fchdrop:' AND key < 'fchdrop;' AND CAST(value AS INTEGER) <= ? LIMIT 20""", core.now(), core.now())]


def reply_dropped(con, rid: int, msg_id: int) -> None:
    """Out of the group: a live one whose post left is removed with it."""
    con.execute("""UPDATE fchan_replies SET tg_msg = NULL, drop_at = NULL, status = CASE WHEN status = 'live' THEN 'hidden' ELSE status END,
        why = CASE WHEN status = 'live' THEN 'post' ELSE why END WHERE id = ?""", (rid,))
    con.execute("DELETE FROM meta WHERE key = ?", (f"fchdrop:{msg_id}",))


def reply_drop_later(con, rid: int, msg_id: int) -> None:
    con.execute("UPDATE fchan_replies SET drop_at = ? WHERE id = ?", (core.now() + 600, rid))
    con.execute("UPDATE meta SET value = ? || CASE WHEN value LIKE '%:moderator' THEN ':moderator' ELSE '' END WHERE key = ?", (core.now() + 600, f"fchdrop:{msg_id}"))


# the other domains' and the sibling files', imported last: each needs the other's names only when a function runs
from . import core  # noqa: E402
from .seats import notify, notify_staff  # noqa: E402
from .fchannel_bot import _comment_note  # noqa: E402
from .fchannel_post import _next_id  # noqa: E402
