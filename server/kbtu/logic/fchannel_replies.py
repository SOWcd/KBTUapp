"""Replies under a channel post: the anonymous author's through the bot, and signed comments (fchannel.py is the map)."""
from __future__ import annotations

import re
import secrets
from functools import partial

from .. import ai, texts
from ..db import tx
from .core import ApiError, NOT_BLOCKED, PERSON, Viewer, log_action, need_student, one, person_ref, rows, short_name, shown_name
from .fchannel import HARM, HID_SQL, UNDO_WINDOW, _clean, _meaningful, _nick, _stored_body, doubt


# ---- the anonymous author's replies in the comments
# The author of an anonymous post answers under it through the bot, so the answer doesn't carry their Telegram account.
# No comment list in the app (other people's words are never stored): the reply goes to the thread, or to a comment
# whose Telegram link the author pasted, checked against fchan_comments. The bot sends it once, at once; its own AI look comes after
# (reply_settle). Stored without a user id: the post
# is the only way to its author (the owner's reveal, account deletion), and the replies go with it.
# A signed comment (comment_*) is the other kind of row in the same table: fchan_signed names its commenter, it is
# signed with their short name, and is never an anonymous author's (the views below split on that table).

COMMENT_LINK = re.compile(r"(?:https?://)?(?:t|telegram)\.me/(?:s/)?(\w{4,32})/(\d+)/?\?(?:[^#\s]*&)?comment=(\d+)(?:[&#]\S*)?", re.I)


OPAQUE_REPLY = 1 << 51  # a separate range within JavaScript's safe integers


def _reserve_id(con, anonymous: bool) -> int:
    if not anonymous:
        return _next_id(con, "fchan_replies", below=OPAQUE_REPLY)
    # Reservation IDs are public thread pointers. An anonymous one must not reveal its place in the write queue.
    while one(con, "SELECT 1 FROM fchan_replies WHERE id = ?", rid := OPAQUE_REPLY + secrets.randbelow(OPAQUE_REPLY)):
        pass
    return rid


def _my_anon_post(con, v: Viewer, pid: int):
    """My anonymous post, in the channel with its copy in the group (the thread to answer in); else not found."""
    p = one(con, "SELECT * FROM fchan_posts WHERE id = ? AND user_id = ? AND anon = 1 AND status = 'live' AND tg_msg > 0", pid, v.id)
    if not p or not one(con, "SELECT 1 FROM meta WHERE key = ?", f"fchcopy:{p['tg_msg']}"):
        raise ApiError("not_found")
    return p


def reply_body(r) -> str:
    # The original reply table requires two stored characters. The input cleaner strips this format character.
    return r["body"].rstrip("\u2063")


def _reply_shape(r) -> dict:
    """What the author sees of a reply: its words and where it stands (checking, held, soon, sent, removed)."""
    state = ("checking" if r["why"] == "check" else "maybe" if r["why"] == "lost" else "held") if r["status"] == "held" else \
        ("sent" if r["tg_msg"] else "soon") if r["status"] == "live" else "missing" if r["why"] == "missing" else "removed"
    harm = r["note"] if r["why"] == "moderator" else r["why"]
    # hidden by the AI: which harm, and its own reason once it gave one
    return {"id": r["id"], "body": reply_body(r), "comment": r["comment_msg"], "state": state, "at": r["created_at"]} | (
        {"why": harm, "reason": r["ai_reason"]} if r["status"] == "hidden" and harm in HARM else {})


def own_reply(con, rid: int) -> dict:
    return _reply_shape(one(con, "SELECT * FROM fchan_replies WHERE id = ?", rid)) | {"photos": comment_photos.pictures(con, [rid]).get((False, rid), [])}


def replies(con, v: Viewer, pid: int) -> list[dict]:
    """My replies under my post, newest first (the author's own view, the only one that ties them to anyone)."""
    need_student(v)
    if not one(con, "SELECT 1 FROM fchan_posts WHERE id = ? AND user_id = ? AND anon = 1 AND status != 'gone'", pid, v.id):
        raise ApiError("not_found")
    rs = rows(con, """SELECT * FROM fchan_replies WHERE post_id = ? AND (status != 'gone' OR why = 'missing')
        AND id NOT IN (SELECT reply_id FROM fchan_signed) ORDER BY created_at DESC, id DESC LIMIT 30""", pid)
    pics = comment_photos.pictures(con, (r["id"] for r in rs if r["status"] != "gone"))
    return [_reply_shape(r) | ({"photos": ps} if (ps := pics.get((False, r["id"]))) else {}) for r in rs]


def _target(con, pid: int, to: object) -> int | None:
    """The Telegram message a comment answers, from the thread's own pointer ({"id", "tg"}: a Telegram comment's message,
    or an app comment's id, sent and still up); None: the thread itself. Not found: the comment is gone."""
    if to is None:
        return None
    if not isinstance(to, dict) or not isinstance(to.get("id"), int) or isinstance(to.get("id"), bool):
        raise ApiError("bad_input", "to")
    if to.get("tg") is True:
        c = one(con, "SELECT msg_id FROM fchan_comments WHERE msg_id = ? AND post_id = ? AND gone = 0 AND photo_hidden = 0 AND body IS NOT NULL", to["id"], pid)
    else:
        c = one(con, "SELECT tg_msg FROM fchan_replies WHERE id = ? AND post_id = ? AND status = 'live' AND tg_msg > 0", to["id"], pid)
    if not c:
        raise ApiError("not_found", "to")
    return int(c[0])


def reply_reserve(con, v: Viewer, pid: int, body: dict) -> tuple[int, str]:
    """A reply, live at once (its id and the words for the AI's look after); as many and as often as they like (owner, Dec 23). The comment by its link: under
    this post's message, a student's comment the bot saw (fchan_comments) and still up."""
    need_student(v)
    apple.need_terms(con, v)
    pics, text = comment_photos.input_for(body, partial(_clean, free=on(con, "free")))
    link = str(body.get("link") or "").strip()
    with tx(con):
        if pics:
            core.need_current_student(con, v)
        p = _my_anon_post(con, v, pid)
        comment = _target(con, pid, body.get("to"))  # the comments sheet's Reply; a pasted link, the older way
        if link and comment is None:
            m = COMMENT_LINK.fullmatch(link)
            # a student's comment from Telegram, or one signed in the app (the bot's message: fchan_comments never sees it)
            if not m or int(m[2]) != p["tg_msg"] or not (one(con, "SELECT 1 FROM fchan_comments WHERE msg_id = ? AND post_id = ? AND gone = 0 AND photo_hidden = 0", int(m[3]), pid)
                    or one(con, "SELECT 1 FROM fchan_replies r JOIN fchan_signed s ON s.reply_id = r.id WHERE r.tg_msg = ? AND r.post_id = ? AND r.status = 'live'", int(m[3]), pid)):
                raise ApiError("bad_input", "comment")
            comment = int(m[3])
        if pics:
            comment_photos.check_drafts(con, v.id, pid, pics)
        elif body.get("again") is True or not on(con, "free"):
            _resent(con, pid, text, None, comment)
        if text:  # the same words I just signed here, now as the mask: they would say whose the post is
            _resent(con, pid, text, v.id, comment, why="twice")
        rid = _reserve_id(con, True)
        _publish(con, rid, pid, comment, text)
        comment_photos.attach(con, rid, pics)
        return rid, text


def _publish(con, rid: int, pid: int, to: int | None, text: str) -> None:
    con.execute("INSERT INTO fchan_replies (id, post_id, comment_msg, body, status, send_at, created_at, note) VALUES (?, ?, ?, ?, 'live', ?, ?, ?)",
                (rid, pid, to, _stored_body(text), core.now(), core.now(), "check" if text else None))


def _comment_nick(con, p, uid: int, *, private: bool = False) -> tuple[int, int]:
    """An anonymous commenter's nick under this post: the one they had here before (their talk reads as one voice), else
    a fresh one no other mask in this thread wears (the post's own nick, other commenters'). Nothing of the person goes in."""
    if private:
        had = one(con, """SELECT nick_a, nick_n FROM fchan_private WHERE post_id = ? AND user_id = ? AND anon = 1
            ORDER BY created_at DESC LIMIT 1""", p["id"], uid)
    else:
        had = one(con, """SELECT s.nick_a, s.nick_n FROM fchan_signed s JOIN fchan_replies r ON r.id = s.reply_id
            WHERE r.post_id = ? AND s.user_id = ? AND s.anon = 1 ORDER BY r.id DESC LIMIT 1""", p["id"], uid)
    if had:
        return had["nick_a"], had["nick_n"]
    taken = {(r[0], r[1]) for r in rows(con, """SELECT s.nick_a, s.nick_n FROM fchan_signed s JOIN fchan_replies r ON r.id = s.reply_id
                                               WHERE r.post_id = ? AND s.anon = 1
        UNION SELECT nick_a, nick_n FROM fchan_private WHERE post_id = ? AND anon = 1""", p["id"], p["id"])} | {(p["nick_a"], p["nick_n"])}
    return draw_nick(taken)


RESENT = 600  # the same words under the same post this soon: the first send's reply was lost, not a second comment (while free: only when the app says `again`)


def _resent(con, pid: int, text: str, uid: int | None, to: int | None, skip: int = 0, why: str = "duplicate") -> None:
    """A send repeated after its answer was lost on a bad network (the first one is in) would
    post the same words twice in the group: refused as a duplicate (why "twice": the other face of the same person, never a resend). uid: my signed comment; None: the anonymous
    author's own reply (unsigned rows under my post). to: the comment it answers (the same words to another is new)."""
    who = "r.id IN (SELECT reply_id FROM fchan_signed WHERE user_id = :uid)" if uid else "r.id NOT IN (SELECT reply_id FROM fchan_signed)"
    if con.execute(f"""SELECT 1 FROM fchan_replies r WHERE r.post_id = :pid AND r.body = :body AND r.status != 'gone'
            AND r.comment_msg IS :to AND r.created_at > :since AND r.id != :skip AND {who}""",
            {"pid": pid, "body": _stored_body(text), "to": to, "since": core.now() - RESENT, "uid": uid, "skip": skip}).fetchone():
        raise ApiError("bad_input", why)


def comment_reserve(con, v: Viewer, pid: int, body: dict) -> tuple[int, str]:
    """A comment under any live post of the channel (under my own anonymous one only signed: its mask answers there), signed with
    my short name or anonymous (anon: true) under a nick of its own (_comment_nick), live at once, the AI's look after;
    as many and as often as they like (owner, Dec 23). It goes under the post's copy in the group
    (or, with to, as a reply to that comment there). An anonymous one keeps my id on fchan_signed (my delete, account erasure),
    as an anonymous post keeps it on its row; no answer, mirror or log ever carries it."""
    need_student(v)
    apple.need_terms(con, v)
    anon = body.get("anon") is True
    free = on(con, "free")
    org = club.asked(body)  # signed as my club (fchannel_club)
    pics, text = comment_photos.input_for(body, partial(_clean, free=free))
    if not free and not pics and not _meaningful(text):
        raise ApiError("bad_input", "short")
    with tx(con):
        if pics:
            core.need_current_student(con, v)
        p = one(con, "SELECT * FROM fchan_posts WHERE id = ? AND status = 'live' AND tg_msg > 0", pid)
        if not p:
            raise ApiError("not_found", "post")
        if not one(con, "SELECT 1 FROM meta WHERE key = ?", f"fchcopy:{p['tg_msg']}"):
            raise ApiError("not_found", "copy")
        mask = p["anon"] and p["user_id"] == v.id  # my own anonymous post: its mask answers through reply_reserve
        if mask and (anon or org is not None):  # only my own name there, never a club's voice beside the mask
            raise ApiError("conflict", "own")
        if org is not None:
            club.signature(con, v, org)
        to = _target(con, pid, body.get("to"))  # Reply on a comment: the bot answers that message, not the thread
        if pics:
            comment_photos.check_drafts(con, v.id, pid, pics)
        elif body.get("again") is True or not free:
            _resent(con, pid, text, v.id, to)
        if mask and text:  # the same words as its mask a moment ago, now signed: they would say whose the post is
            _resent(con, pid, text, None, to, why="twice")
        nick = _comment_nick(con, p, v.id) if anon else (None, None)
        rid = _reserve_id(con, anon)
        _publish(con, rid, pid, to, text)
        con.execute("INSERT INTO fchan_signed (reply_id, user_id, anon, nick_a, nick_n, org_id) VALUES (?, ?, ?, ?, ?, ?)", (rid, v.id, int(anon), *nick, org))
        comment_photos.attach(con, rid, pics)
        return rid, text


THREAD = 100  # comments in a thread's answer: the newest, oldest first
QUOTE = 140   # characters of the answered comment a reply quotes
THREAD_AT = "COALESCE(NULLIF(r.published_at, 0), r.created_at)"
THREAD_ORDER = "CASE WHEN r.published_at > 0 AND r.tg_msg > 0 THEN r.tg_msg ELSE r.id END"
PUBLIC_POST = f"p.status = 'live' AND p.tg_msg > 0 AND (p.anon = 1 OR p.org_id IS NOT NULL OR {NOT_BLOCKED.format(u='p.user_id')})"
PUBLIC_REPLY = "r.status = 'live' AND r.tg_msg > 0"
VISIBLE_REPLY = f"(s.user_id IS NULL OR s.anon = 1 OR s.org_id IS NOT NULL OR {NOT_BLOCKED.format(u='s.user_id')})"
VISIBLE_TG = f"""FROM fchan_comments c WHERE {NOT_BLOCKED.format(u='c.user_id')} AND post_id = ? AND gone = 0 AND photo_hidden = 0 AND body IS NOT NULL
        AND NOT EXISTS (SELECT 1 FROM tgc_comments t WHERE t.chat_id = ? AND t.msg_id = c.msg_id
            AND t.status IN ('deleting', 'deleted', 'restored'))"""


def thread(con, v: Viewer, pid: int, before: int | None = None, *, plus: bool = False, chat: int = 0, cursor: str | None = None) -> list[dict] | dict:
    """A live post's comments, oldest first, THREAD of them (before: older than that time, the "earlier" page): the ones
    written in the app and sent (signed with a name, or a mask: the post author's nick, an anonymous commenter's own;
    the same for every viewer), my own with where each stands, and, to a verified student alone, the ones written in
    Telegram since the bot kept their words (tg; the words go after TG_KEEP days, daily.stats_day). A signed one, from
    the app or Telegram, carries its person (person_ref: the name and photo the app shows elsewhere). An anonymous one
    never says whose (mine: to me alone; the anonymous post's author sees their replies as the mask as theirs, with where
    each stands). A reply carries what it answers (to: the quote, as this viewer sees that one).
    Pass an empty cursor for the first page with a continuation, or the returned cursor for the next older page."""
    p = one(con, f"SELECT p.* FROM fchan_posts p WHERE p.id = ? AND {PUBLIC_POST}", pid, v.id)
    if not p:
        raise ApiError("not_found")
    until = before if isinstance(before, int) and before > 0 else core.now() + 86400
    # The last three fields break ties even across sources and for an entire page in one second.
    if cursor and not re.fullmatch(r"[0-9]{1,16}(?:\.[0-9]{1,16}){3}", cursor):
        raise ApiError("bad_input", "cursor")
    bound = tuple(map(int, cursor.split("."))) if cursor else (until, 0, 0, 0)
    limit = THREAD + (cursor is not None)
    mine = (v.id,)
    rs = rows(con, f"""SELECT r.*, s.user_id AS who, s.anon AS masked, s.nick_a AS ca, s.nick_n AS cn, s.org_id AS org FROM fchan_replies r
                      LEFT JOIN fchan_signed s ON s.reply_id = r.id
                      WHERE r.post_id = ? AND ({THREAD_AT}, 0, {THREAD_ORDER}, r.id) < (?, ?, ?, ?) AND ({PUBLIC_REPLY}
                        OR (s.user_id = ? OR s.user_id IS NULL AND ?) AND (r.status IN ('held', 'live') OR r.status = 'hidden' AND {HID_SQL}))
                        AND {VISIBLE_REPLY}
                      ORDER BY {THREAD_AT} DESC, {THREAD_ORDER} DESC, r.id DESC LIMIT ?""", pid, *bound, v.id, p["user_id"] == v.id, *mine, limit)
    tgs = rows(con, f"""SELECT msg_id, body, at, user_id, reply_to, media {VISIBLE_TG}
        AND (at, 3, msg_id, msg_id) < (?, ?, ?, ?) ORDER BY at DESC, msg_id DESC LIMIT ?""", *mine, pid, chat, *bound, limit) if v.student else []
    # each face as the app shows it elsewhere (person_ref); a Telegram commenter is always an app user (tgc.gate deletes
    # anyone else's message, commented() keeps only a known account's); a mask has none
    # what each one answers (a Reply in the sheet, or in Telegram): the comment it quotes, shown as the thread shows it
    tos = {r["comment_msg"] for r in rs if r["comment_msg"]} | {c["reply_to"] for c in tgs if c["reply_to"]}
    q = ",".join("?" * len(tos))
    to_rs = rows(con, f"""SELECT r.*, s.user_id AS who, s.anon AS masked, s.nick_a AS ca, s.nick_n AS cn, s.org_id AS org FROM fchan_replies r
        LEFT JOIN fchan_signed s ON s.reply_id = r.id WHERE r.post_id = ? AND r.status = 'live' AND r.tg_msg IN ({q}) AND {VISIBLE_REPLY}""", pid, *tos, *mine) if tos else []
    to_tgs = rows(con, f"SELECT msg_id, body, at, user_id, media {VISIBLE_TG} AND msg_id IN ({q})", *mine, pid, chat, *tos) if tos and v.student else []
    # each face as the app shows it elsewhere (person_ref); a Telegram commenter is always an app user (tgc.gate deletes
    # anyone else's message, commented() keeps only a known account's); a mask has none
    ids = sorted({r["who"] for r in (*rs, *to_rs) if r["who"] and not r["masked"] and not r["org"]} | {c["user_id"] for c in (*tgs, *to_tgs)})
    people = {x["id"]: x for x in rows(con, f"{PERSON} WHERE u.id IN ({','.join('?' * len(ids))})", *ids)} if ids else {}
    clubs = club.voices(con, v, {(r["org"], r["who"]) for r in (*rs, *to_rs)})

    flame = fchannel_streak.flames(con, v, ids)
    pics = comment_photos.pictures(con, {r["id"] for r in (*rs, *to_rs)}, {c["msg_id"] for c in (*tgs, *to_tgs)})

    def app(r) -> dict:
        me = r["who"] == v.id or r["who"] is None and p["user_id"] == v.id  # the post's author's own replies as its mask: to them alone
        own = _reply_shape(r) if me else {"state": "sent"}  # my hidden one says why, to me alone
        voice = clubs.get((r["org"], r["who"]), {})
        person = None if r["masked"] or r["org"] else people.get(r["who"])  # a club's: never its writer, who may be here by name too
        body = reply_body(r)
        return {k: own[k] for k in ("state", "why", "reason") if k in own} | {"id": r["id"], "body": body, "at": r["published_at"] or r["created_at"],
                "lang": ai.forum_lang(body) if r["status"] == "live" and (r["tg_msg"] or 0) > 0 else None,
                "mine": me, "anon": r["who"] is None or bool(r["masked"]),
                "nick": _nick(p) if r["who"] is None else [r["ca"], r["cn"]] if r["masked"] else None,
                "name": voice["org"]["name"] if voice.get("org") else shown_name(person) if person else None,
                "person": person_ref(person) if person else None, "tg": False,
                **({"edited": True} if r["edit_rev"] else {}),
                **({"flame": flame[r["who"]]} if person and r["who"] in flame else {}),
                "photos": pics.get((False, r["id"]), [])} | voice

    def tg(c) -> dict:
        # kind: what it holds besides words; the app names it in its own language (the server doesn't know which that is)
        body = "" if c["body"] in texts.WORDLESS else c["body"]
        return {"id": c["msg_id"], "body": body, "lang": ai.forum_lang(body), "kind": c["media"], "photos": pics.get((True, c["msg_id"]), []), "at": c["at"], "state": "sent", "mine": c["user_id"] == v.id, "anon": False,
                "nick": None, "name": shown_name(people[c["user_id"]]), "person": person_ref(people[c["user_id"]]), "tg": True,
                **({"flame": flame[c["user_id"]]} if c["user_id"] in flame else {})}

    def quote(c: dict) -> dict:  # the answered one, short: its pointer, its face (a mask stays a mask), its first words
        return {"id": c["id"], "tg": c["tg"], "body": c["body"][:QUOTE], "mine": c["mine"], "anon": c["anon"], "nick": c["nick"], "name": c["name"]} | ({"photo": True} if c["photos"] else {}) | ({"kind": c["kind"]} if c.get("kind") else {}) | ({"org": c["org"]} if c.get("org") else {})
    quoted = {r["tg_msg"]: quote(app(r)) for r in to_rs} | {c["msg_id"]: quote(tg(c)) for c in to_tgs}
    # a reply whose comment left (deleted, taken down, its words forgotten, or Telegram's out of a guest's view): {"gone": true}
    out = [app(r) | {"to": quoted.get(r["comment_msg"], {"gone": True}) if r["comment_msg"] else None} for r in rs]
    out += [tg(c) | {"to": quoted.get(c["reply_to"], {"gone": True}) if c["reply_to"] else None} for c in tgs]
    if plus:
        from . import fchannel_plus
        out += fchannel_plus.thread(con, v, p, bound, limit)
    sent_order = {r["id"]: r["tg_msg"] for r in rs if r["published_at"] and r["tg_msg"]}

    def order(c):
        kind = 3 if c["tg"] else 2 if c.get("assistant") else 1 if c.get("private") else 0
        return c["at"], kind, c["id"] if kind else sent_order.get(c["id"], c["id"]), c["id"]

    items = sorted(out, key=order)[-THREAD:]
    if cursor is None:
        return items
    return {"items": items, "cursor": ".".join(map(str, order(items[0]))) if len(out) > THREAD else None}


def reply_settle(con, rid: int, verdict: str | None) -> str | None:
    """The AI's look (ai.screen_reply) at a reply already out, as fchannel_post.settle: HARM hides it (the word is
    returned), another doubt is a note for the moderators, none clears the note it was written with, no answer leaves it."""
    if verdict is None:
        return None
    with tx(con):
        r = one(con, """SELECT r.*, COALESCE(s.user_id, p.user_id) AS author FROM fchan_replies r JOIN fchan_posts p ON p.id = r.post_id
            LEFT JOIN fchan_signed s ON s.reply_id = r.id WHERE r.id = ?""", rid)
        if not r or r["edit_rev"]:  # this look was for the first version; the edit has its own verdict
            return None
        note = doubt(verdict)
        if note and r["status"] not in ("live", "held"):  # taken down meanwhile; a fine one is read all the same, for an Undo
            return None
        if note not in HARM or r["status"] == "held" or not guarded(con, note):  # held: a lost or refused send, its moderator reads the note
            con.execute("UPDATE fchan_replies SET note = ? WHERE id = ? AND (? IS NOT NULL OR note = 'check')", (note, rid, note))
            return None
        _drop(con, r, note, "hidden")
        log_action(con, None, "fchan_reply_ai_hide", f"fchanr:{rid}")
        tell_hidden(con, r["author"], f"fy:{rid}")
        return note


def _drop(con, r, why: str, status: str = "gone", delay: int = 0) -> None:
    """A reply off: the words wiped when its author deletes it (a takedown keeps them 30 days for an undo); out of the
    group in the bot's round (now, or after the undo minute). A moderator's or the reports' leaves the note: an Undo must
    not make unread words look read."""
    con.execute("""UPDATE fchan_replies SET status = ?, why = ?, note = CASE WHEN ? IN ('moderator', 'reports') THEN note END, body = CASE WHEN ? = 'gone' THEN '' ELSE body END,
                   ai_reason = CASE WHEN ? = 'gone' THEN NULL ELSE ai_reason END, drop_at = ? WHERE id = ?""",
                (status, why, why, status, status, core.now() + delay, r["id"]))
    if status == "gone" and r["tg_msg"] is None:
        con.execute("DELETE FROM fchan_comment_photos WHERE reply_id = ?", (r["id"],))


def reply_delete(con, v: Viewer, rid: int) -> None:
    """The author deletes their reply: through the post (no user id on an anonymous reply); a signed comment, by its commenter;
    a club's, by whoever may write as it."""
    with tx(con):
        r = one(con, """SELECT r.*, COALESCE(s.user_id, p.user_id) AS writer, s.org_id AS org FROM fchan_replies r JOIN fchan_posts p ON p.id = r.post_id
                        LEFT JOIN fchan_signed s ON s.reply_id = r.id WHERE r.id = ? AND r.status != 'gone'""", rid)
        if not r or not club.may_delete(con, v, r["writer"], r["org"]):
            raise ApiError("not_found")
        _drop(con, r, "author")
        con.execute("DELETE FROM bot_outbox WHERE kind = 'fch_hidden' AND ref = ?", (f"fy:{rid}",))  # nothing ties me to it any more
        con.execute("""DELETE FROM bot_outbox WHERE user_id = ? AND kind = 'fch_comments' AND ref = ? AND NOT EXISTS (SELECT 1 FROM fchan_replies r
            JOIN fchan_signed s ON s.reply_id = r.id WHERE r.post_id = ? AND r.status = 'live' AND s.user_id = ? AND (s.anon = 1 OR s.org_id IS NOT NULL))""",
                    (v.id, f"fm:{r['post_id']}", r["post_id"], v.id))


TG_KEEP = 30  # days the app keeps a Telegram comment's words: one its author deleted there (the Bot API never says) leaves the app by then


def tg_comment_delete(con, v: Viewer, pid: int, msg_id: int) -> None:
    """My own comment written in Telegram, deleted from the app: out of the thread and its count now, its words wiped,
    out of the discussion group in the bot's round (tgc.tick: the same queue as its warnings)."""
    from .tgcomments import later_delete
    with tx(con):
        if not con.execute("UPDATE fchan_comments SET gone = 1, body = NULL, name = NULL WHERE msg_id = ? AND post_id = ? AND user_id = ? AND gone = 0",
                           (msg_id, pid, v.id)).rowcount:
            raise ApiError("not_found")
        _tg_uncount(con, pid, msg_id)
        later_delete(con, msg_id, core.now())


def tg_comment_gone(con, msg_id: int) -> None:
    """The bot takes a comment the app already mirrors out of the group (tgc._one): it leaves the app and the count too."""
    with tx(con):
        c = one(con, "UPDATE fchan_comments SET gone = 1, body = NULL, name = NULL WHERE msg_id = ? AND gone = 0 RETURNING post_id", msg_id)
        if c:
            _tg_uncount(con, c["post_id"], msg_id)


def _tg_uncount(con, pid: int, msg_id: int) -> None:
    """One comment fewer, unless it is of an older discussion (the present copy came after it): that count began at 0."""
    con.execute("""UPDATE fchan_posts SET comments = MAX(0, comments - 1) WHERE id = ? AND NOT EXISTS
        (SELECT 1 FROM meta WHERE key = 'fchcopy:' || fchan_posts.tg_msg AND CAST(value AS INTEGER) > ?)""", (pid, msg_id))


def tg_words_forget(con) -> None:
    """Nightly (daily.stats_day): Telegram comments' words and names older than TG_KEEP days leave the app (the row
    stays: the count and the faces)."""
    con.execute("UPDATE fchan_comments SET body = NULL, name = NULL WHERE body IS NOT NULL AND at < ?", (core.now() - TG_KEEP * 86400,))


def _post_off(con, pid: int, delay: int = 0) -> None:
    """The post left (deleted, taken down): its replies leave the group with it (an undo of the post inside the minute
    keeps the sent ones: the round only takes a live reply out while its post isn't live); unsent ones never go. With
    an undo minute (delay) the unsent ones keep their state till the message is out for good (fchannel.unposted): an
    Undo finds them as they were (the round sends nothing under a post that isn't live)."""
    # (0: on its way, reply_sent keeps it; one already leaving never waits longer for its post)
    con.execute("""UPDATE fchan_replies SET drop_at = CASE WHEN status = 'live' OR drop_at IS NULL THEN ? ELSE MIN(drop_at, ?) END
        WHERE post_id = ? AND tg_msg >= 0""", (core.now() + delay, core.now() + delay, pid))
    if not delay:
        unsent_off(con, pid)


def unsent_off(con, pid: int) -> None:
    con.execute("UPDATE fchan_replies SET status = 'hidden', why = 'post' WHERE post_id = ? AND status IN ('held', 'live') AND tg_msg IS NULL", (pid,))


REPLY_HIDE_AT = 3  # distinct reporters, each verified over tgcomments.REPORTER_AGE ago: the reply leaves at once, a moderator decides


_REPORTABLE = """SELECT r.*, COALESCE(s.user_id, p.user_id) AS author FROM fchan_replies r JOIN fchan_posts p ON p.id = r.post_id
    LEFT JOIN fchan_signed s ON s.reply_id = r.id WHERE r.tg_msg > 0 AND r.status = 'live' AND p.status = 'live' AND """


def reply_reported(con, reporter_tg: int, msg_id: int) -> bool:
    """/report on the bot's reply in the group (tgc._report): once per reporter (fchan_reply_reports), the reporter told
    as for a comment, the moderators pinged at once (one note a reply, at its first report; the Admin sheet lists it). REPLY_HIDE_AT
    long-verified reporters take it down at once (as a moderator's take-down: Undo, Bring back). False: not ours."""
    with tx(con):
        r = one(con, _REPORTABLE + "(r.tg_msg = ? OR r.id = (SELECT reply_id FROM fchan_comment_photos WHERE msg = ?))", msg_id, msg_id)
        u = one(con, "SELECT id FROM users WHERE tg_id = ?", reporter_tg)
        if r and u:
            _report_reply(con, u["id"], r)
    return bool(r)


def reply_report(con, v: Viewer, rid: int) -> None:
    """The app's Report on a comment sent from the app (the thread's ⋯): as a /report on it in the group. The same
    answer whoever wrote it (my own anonymous one too: nothing to learn from it)."""
    apple.may_report(v)
    with tx(con):
        r = one(con, _REPORTABLE + "r.id = ?", rid)
        if not r:
            raise ApiError("not_found")
        _report_reply(con, v.id, r)


def _report_reply(con, uid: int, r) -> None:
    from .tgcomments import REPORTER_AGE, _mods, report_closed
    from .fchannel_photos import PHOTO_HIDE_AT
    if not report_closed(con, uid):
        core.forum_report_attempt(con, uid)  # spend the same slot on your own anonymous reply
        if uid != r["author"] and con.execute("INSERT OR IGNORE INTO fchan_reply_reports (reply_id, user_id, at) VALUES (?, ?, ?)",
                                                  (r["id"], uid, core.now())).rowcount:
            notify_staff(con, _mods(con), "fch_reply_queue", f"rq:{r['id']}")
            n, older = one(con, """SELECT COUNT(*), COUNT(CASE WHEN s.verified_at < ? THEN 1 END)
                FROM fchan_reply_reports x JOIN students s ON s.user_id = x.user_id AND s.manual = 0 WHERE x.reply_id = ?""",
                           core.now() - REPORTER_AGE, r["id"])
            has_photos = comment_photos.has_photos(con, r["id"])
            kept = has_photos and one(con, """SELECT 1 FROM audit_log WHERE action = 'fchan_reply_keep' AND target = ?
                AND COALESCE(json_extract(data, '$.rev'), 0) = ?""", f"fchanr:{r['id']}", r["edit_rev"])  # a Keep of these very words
            if not kept and (n >= PHOTO_HIDE_AT if has_photos else older >= REPLY_HIDE_AT):
                _drop(con, r, "reports", "hidden", UNDO_WINDOW)
                log_action(con, None, "fchan_reply_auto_hide", f"fchanr:{r['id']}")
        notify(con, uid, "tgc_report_ok", f"rr:{r['id']}")


def tg_comment_report(con, v: Viewer, pid: int, msg_id: int, chat: int) -> tuple[int | None, bool]:
    """The app's Report on a comment written in Telegram: the same /report (tgcomments.report: counted, the AI's look,
    two long-verified reporters and its yes take it down), by my Telegram account. (the reported comment's id when the AI
    should look, whether a fresh look is in this reporter's day: tgc._judge)."""
    from . import tgcomments
    need_student(v)
    c = one(con, """SELECT c.body, a.tg_id AS author, m.value AS root, p.tg_msg, me.tg_id AS me FROM fchan_comments c
        JOIN fchan_posts p ON p.id = c.post_id AND p.status = 'live' AND p.tg_msg > 0 JOIN users a ON a.id = c.user_id
        JOIN meta m ON m.key = 'fchcopy:' || p.tg_msg JOIN users me ON me.id = ?
        WHERE c.msg_id = ? AND c.post_id = ? AND c.gone = 0 AND c.photo_hidden = 0 AND c.body IS NOT NULL""", v.id, msg_id, pid)
    if not c:
        raise ApiError("not_found")
    if not (c["me"] or 0) > 0:  # /report counts a Telegram account's reports
        raise ApiError("conflict", "telegram")
    p = tgcomments.post_of(con, int(c["root"]))
    res, cid = tgcomments.report(con, c["me"], chat, msg_id, c["author"] or 0, c["body"], f"https://t.me/{p[0]}/{p[1]}?comment={msg_id}" if p else None)
    return (cid, tgcomments.fresh_look(con, c["me"])) if res == "ok" else (None, False)


# the bot's side (tgc.post_tick)

def replies_to_send(con) -> list:
    """Replies due now: live, the post live in the channel (its author's ban plays no part: held back, it would tell
    staff who wrote an anonymous post; nor an anonymous comment's or a club's), a signed one's commenter not banned: (id, words, the
    message to answer: the comment or the post's copy in the group, the signature: the post's nick or the plain mark,
    an anonymous comment's own nick)."""
    out = []
    for r in rows(con, """SELECT r.*, m.value AS root, p.nick_a, p.nick_n, s.user_id AS who, s.anon AS masked, s.nick_a AS ca, s.nick_n AS cn, o.name AS org FROM fchan_replies r
        JOIN fchan_posts p ON p.id = r.post_id AND p.status = 'live' AND p.tg_msg > 0
        LEFT JOIN fchan_signed s ON s.reply_id = r.id LEFT JOIN users c ON c.id = s.user_id LEFT JOIN orgs o ON o.id = s.org_id
        JOIN meta m ON m.key = 'fchcopy:' || p.tg_msg WHERE r.status = 'live' AND r.tg_msg IS NULL AND r.send_at <= ?
        AND (s.user_id IS NULL OR s.anon = 1 OR s.org_id IS NOT NULL OR c.banned_at IS NULL) ORDER BY r.send_at LIMIT 5""", core.now()):
        out.append((r["id"], reply_body(r), r["comment_msg"] or int(r["root"]), reply_sign(con, r)))
    return out


def reply_sign(con, r) -> str:
    if r["masked"]:  # an anonymous comment has its own nick, never the account or the post author's bare mark
        return texts.FCH_COMMENT_NICK.format(nick=texts.nick(r["ca"], r["cn"]))
    if r["org"]:
        return r["org"]
    if r["who"]:
        who = one(con, PERSON + " WHERE u.id = ?", r["who"])
        return short_name(who) if who else "?"
    return texts.FCH_REPLY_NICK.format(nick=texts.nick(r["nick_a"], r["nick_n"])) if r["nick_a"] is not None else texts.FCH_REPLY_SIGN


def answered(con, pid: int, msg: int, by: int, masked: bool = False) -> int | None:
    """Someone answered this comment (msg: its message in the group) with a Reply from the app, or in Telegram to a
    comment the bot sent: its author hears it from the bot, a template and the post's button, never the words nor who
    (a mask stays one both ways, and so does whoever wrote as a club). A comment written in Telegram: Telegram tells its author itself. The anonymous post
    author's own reply: through the post (fch_reply_answer). Never to the one who answered. masked: a mask answers while smart notices
    are on, so a name hears even of its own mask (a note missing would tell). (who was told, or None)"""
    r = one(con, """SELECT COALESCE(s.user_id, p.user_id) AS uid, s.user_id AS signed, s.anon = 1 OR s.org_id IS NOT NULL AS masked, p.user_id AS author FROM fchan_replies r
        JOIN fchan_posts p ON p.id = r.post_id LEFT JOIN fchan_signed s ON s.reply_id = r.id
        WHERE r.post_id = ? AND r.tg_msg = ? AND r.tg_msg > 0 AND r.status = 'live'""", pid, msg)
    if not r or r["uid"] == by and not (masked and r["masked"] == 0):
        return None
    if not r["signed"]:
        _comment_note(con, pid, by, True)
        return r["uid"]
    if r["masked"] and fchannel_notices.enabled(con):
        if r["uid"] != r["author"]:  # a mask under its own post: the post's note tells it, a second light would say whose it is
            _reply_note(con, pid, r["uid"], "fm")
        return None  # beside whatever the name hears, never instead of it
    _reply_note(con, pid, r["uid"])
    return r["uid"]


def reply_sending(con, rid: int) -> bool:
    return con.execute("UPDATE fchan_replies SET tg_msg = 0 WHERE id = ? AND status = 'live' AND tg_msg IS NULL", (rid,)).rowcount > 0


def reply_sent(con, rid: int, msg_id: int, photos: list[int] | None = None, published_at: int | None = None) -> None:
    """Its message id kept; it or its post deleted or taken down meanwhile, it leaves the group right away (a post's
    take-down keeps its undo minute: _post_off stamped drop_at). An erased row still queues its delivered message."""
    with tx(con):
        # when it went out, as the group shows it: the thread never tells when it was written (a held one's moment)
        at = published_at or core.now()
        if con.execute("""UPDATE fchan_replies SET tg_msg = ?, published_at = CASE WHEN ? THEN ? ELSE COALESCE(published_at, ?) END
            WHERE id = ? AND tg_msg = 0""", (msg_id, bool(photos), at, at, rid)).rowcount:
            for n, mid in enumerate(photos or []):
                con.execute("UPDATE fchan_comment_photos SET msg = ? WHERE reply_id = ? AND n = ?", (mid, rid, n))
            r = one(con, """SELECT r.post_id, r.comment_msg, r.status, COALESCE(s.user_id, p.user_id) AS by, s.user_id AS signed, s.anon AS masked, p.user_id AS author
                FROM fchan_replies r JOIN fchan_posts p ON p.id = r.post_id LEFT JOIN fchan_signed s ON s.reply_id = r.id WHERE r.id = ?""", rid)
            masked = bool(r["masked"] or not r["signed"]) and fchannel_notices.enabled(con)
            up = r["status"] == "live"  # hidden while it went out: it's leaving, nobody is called to it
            told = answered(con, r["post_id"], r["comment_msg"], r["by"], masked) if up and r["comment_msg"] else None
            if r["signed"]:  # a signed comment counts on its post, and tells its author as a comment from Telegram does
                con.execute("UPDATE fchan_posts SET comments = comments + 1 WHERE id = ?", (r["post_id"],))
                if up and told != r["author"]:  # the post's author whose comment it answers: told that once
                    _comment_note(con, r["post_id"], r["by"], False, masked)
        elif not one(con, "SELECT 1 FROM fchan_replies WHERE id = ? AND tg_msg = ?", rid, msg_id):  # not a repeat of this send
            con.executemany("INSERT OR IGNORE INTO meta (key, value) VALUES (?, ?)",
                            [(f"fchdrop:{mid}", f"{core.now()}:photo" if photos else str(core.now())) for mid in photos or [msg_id]])
        con.execute("""UPDATE fchan_replies SET drop_at = COALESCE(drop_at, ?) WHERE id = ? AND (status != 'live'
            OR post_id IN (SELECT id FROM fchan_posts WHERE status != 'live'))""", (core.now(), rid))


def reply_unsend(con, rid: int, *, refused: bool = False) -> None:
    with tx(con):
        con.execute("""UPDATE fchan_replies SET tg_msg = NULL,
            why = CASE WHEN ? AND status = 'live' THEN 'tgno' ELSE why END,
            status = CASE WHEN ? AND status = 'live' THEN 'held' ELSE status END
            WHERE id = ? AND tg_msg = 0""", (refused, refused, rid))
        con.execute("""DELETE FROM fchan_comment_photos WHERE reply_id = ? AND EXISTS
            (SELECT 1 FROM fchan_replies WHERE id = ? AND tg_msg IS NULL AND status = 'gone')""", (rid, rid))


def reply_missing(con, rid: int) -> None:
    """Telegram: the comment answered is gone. A comment written in the app goes under the thread instead (its Reply was
    a quote, not a secret); the anonymous author's reply is dropped (never sent elsewhere), its author told."""
    if one(con, "SELECT 1 FROM fchan_replies WHERE id = ? AND tg_msg = 0 AND status != 'live'", rid):
        reply_unsend(con, rid)
        return
    if con.execute("""UPDATE fchan_replies SET comment_msg = NULL, tg_msg = NULL WHERE id = ? AND tg_msg = 0
            AND comment_msg IS NOT NULL AND id IN (SELECT reply_id FROM fchan_signed)""", (rid,)).rowcount:
        return
    if one(con, "SELECT 1 FROM fchan_signed WHERE reply_id = ?", rid):
        reply_unsend(con, rid, refused=True)  # the discussion root itself is gone: retain it for review, never loop
        return
    r = one(con, """SELECT COALESCE(s.user_id, p.user_id) AS user_id FROM fchan_replies r JOIN fchan_posts p ON p.id = r.post_id
                    LEFT JOIN fchan_signed s ON s.reply_id = r.id WHERE r.id = ? AND r.tg_msg = 0""", rid)
    if r:
        con.execute("DELETE FROM fchan_comment_photos WHERE reply_id = ?", (rid,))
        con.execute("UPDATE fchan_replies SET status = 'gone', why = 'missing', body = '', ai_reason = NULL, tg_msg = NULL WHERE id = ?", (rid,))
        if not fchannel_notices.enabled(con):  # on: in the app alone, its words say "anonymously" and no name ever gets it
            notify(con, r["user_id"], "fch_reply_gone", f"fg:{rid}")


def replies_lost(con) -> None:
    """A send with no answer: to a moderator, never sent twice by itself (as lost()). One taken down meanwhile may be in the
    group for good, its id unknown: its card says so."""
    con.execute("UPDATE fchan_replies SET note = 'lost' WHERE status = 'hidden' AND tg_msg = 0 AND note IS NOT 'lost'")
    con.execute("UPDATE fchan_replies SET status = 'held', why = 'lost', tg_msg = NULL WHERE status = 'live' AND tg_msg = 0")


def reply_drops(con) -> list:
    """Replies to take out of the group now: (id, message, why) deleted by the author, taken down, or their post left."""
    return [tuple(r) for r in rows(con, """SELECT r.id, r.tg_msg, CASE WHEN r.status = 'hidden' THEN 'moderator' ELSE 'author' END FROM fchan_replies r
        JOIN fchan_posts p ON p.id = r.post_id WHERE r.tg_msg > 0 AND r.drop_at <= ? AND (r.status != 'live' OR p.status != 'live')
        UNION ALL SELECT 0, CAST(substr(key, 9) AS INTEGER), CASE WHEN value LIKE '%:moderator%' THEN 'moderator' ELSE 'author' END FROM meta
        WHERE key >= 'fchdrop:' AND key < 'fchdrop;' AND CAST(value AS INTEGER) <= ? LIMIT 20""", core.now(), core.now())]


def reply_dropped(con, rid: int, msg_id: int) -> None:
    """Out of the group: a live one whose post left is removed with it. Only while it is still that message: brought back
    during the delete, it goes out anew (reply_mod_restore)."""
    if con.execute("UPDATE fchan_replies SET tg_msg = NULL, drop_at = NULL WHERE id = ? AND tg_msg = ?", (rid, msg_id)).rowcount:
        _uncount(con, rid, msg_id)
        con.execute("""UPDATE fchan_replies SET status = 'hidden', why = 'post' WHERE id = ? AND status = 'live'
            AND post_id IN (SELECT id FROM fchan_posts WHERE status != 'live')""", (rid,))
        con.execute("UPDATE fchan_comment_photos SET msg = NULL WHERE reply_id = ?", (rid,))
        con.execute("DELETE FROM fchan_comment_photos WHERE reply_id = ? AND EXISTS (SELECT 1 FROM fchan_replies WHERE id = ? AND status = 'gone')",
                    (rid, rid))
    con.execute("DELETE FROM meta WHERE key = ?", (f"fchdrop:{msg_id}",))


def _uncount(con, rid: int, msg_id: int) -> None:
    """A signed comment out of the group is out of its post's count (reply_sent counted it, and counts it again if it comes
    back). Only one of the post's present discussion: a post published anew counts from 0, its copy after every older message."""
    con.execute("""UPDATE fchan_posts SET comments = MAX(0, comments - 1)
        WHERE id = (SELECT r.post_id FROM fchan_replies r JOIN fchan_signed s ON s.reply_id = r.id WHERE r.id = ?)
        AND EXISTS (SELECT 1 FROM meta WHERE key = 'fchcopy:' || fchan_posts.tg_msg AND CAST(value AS INTEGER) < ?)""", (rid, msg_id))


def _forget_message(con, rid: int, msg_id: int) -> None:
    """The reply lets go of its message (and album), which leaves the group on its own (fchdrop)."""
    album = [r[0] for r in rows(con, "SELECT msg FROM fchan_comment_photos WHERE reply_id = ? AND msg IS NOT NULL", rid)]
    con.executemany("INSERT OR IGNORE INTO meta (key, value) VALUES (?, ?)",
                    [(f"fchdrop:{m}", f"{core.now()}:moderator" + (":photo" if album else "")) for m in {msg_id, *album}])
    con.execute("UPDATE fchan_comment_photos SET msg = NULL WHERE reply_id = ?", (rid,))
    con.execute("UPDATE fchan_replies SET tg_msg = NULL WHERE id = ?", (rid,))
    _uncount(con, rid, msg_id)


def reply_drop_later(con, rid: int, msg_id: int) -> None:
    con.execute("UPDATE fchan_replies SET drop_at = ? WHERE id = ? AND tg_msg = ?", (core.now() + 600, rid, msg_id))
    con.execute("UPDATE meta SET value = ? || CASE WHEN instr(value, ':') > 0 THEN substr(value, instr(value, ':')) ELSE '' END WHERE key = ?", (core.now() + 600, f"fchdrop:{msg_id}"))


# the other domains' and the sibling files', imported last: each needs the other's names only when a function runs
from . import apple, core, fchannel_comment_photos as comment_photos, fchannel_notices, fchannel_streak  # noqa: E402
from .seats import notify, notify_staff  # noqa: E402
from .fchannel_bot import _comment_note, _reply_note  # noqa: E402
from . import fchannel_club as club  # noqa: E402
from .fchannel_free import guarded, on  # noqa: E402
from .fchannel_post import _next_id, draw_nick, tell_hidden  # noqa: E402
