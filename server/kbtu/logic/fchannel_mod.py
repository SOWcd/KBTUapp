"""The forum channel's moderators (the Admin sheet): posts and replies; the owner's reveal (fchannel.py is the map)."""
from __future__ import annotations

import json

from ..db import tx
from .core import ApiError, PERSON, Viewer, log_action, one, person_ref, rows
from .fchannel import CHECK_OVER, HARM_SQL, MOD_RECENT, UNDO_WINDOW, _mod_at, _nick, _poll_texts, _shape


# ---- moderators: held posts, the ones the AI hid or doubts, recent live ones; the owner's reveal

def revealed(con) -> int:
    """The trust signal shown to every student: how many anonymous authors were ever revealed, forum posts' and anonymous appeals'
    (the audit log is never deleted). A count only."""
    return one(con, """SELECT COUNT(*) FROM audit_log WHERE action = 'reveal_anon'
        OR action = 'appeal_reveal' AND json_valid(data) AND json_extract(data, '$.anon') = 1""")[0]


WAITING = f"(status = 'held' AND why != 'queue' AND (why != 'check' OR created_at < ?) OR status = 'hidden' AND why IN {HARM_SQL})"
# a reported one is the reports' card already
# (an unread edit of an old post shows at once: counted from the edit, an author editing every minute would never be read)
NOTED = """(status = 'live' AND note IS NOT NULL AND (note != 'check' OR created_at < ?)
    AND NOT EXISTS (SELECT 1 FROM reports r WHERE r.target = 'fpost' AND r.target_id = fchan_posts.id AND r.status = 'open'))"""
REPLY_WAITING = f"""(r.status = 'held' AND (r.why != 'check' OR r.created_at < ?)
    OR r.status = 'hidden' AND (r.why = 'reports' OR r.why IN {HARM_SQL}) AND p.status = 'live')"""  # under a post that is off nothing can come back
REPLY_NOTED = "(r.note IS NOT NULL AND (r.note != 'check' OR r.created_at < ?))"


# the moment a row shows (_mod_at's, in SQL): the queues sort by it, never by an id or an anonymous author's own second
_POST_AT = "CASE WHEN anon = 1 THEN COALESCE(posted_at, created_at - created_at % 3600) ELSE created_at END"
_REPLY_AT = """CASE WHEN s.anon = 1 OR s.reply_id IS NULL AND p.anon = 1
    THEN COALESCE(r.published_at, r.created_at - r.created_at % 3600) ELSE r.created_at END"""


def mod_queue(con, v: Viewer) -> dict:
    """What waits (oldest first): held (from before posts went out at once, a lost or refused send) and hidden by the AI;
    noted: up, but the AI doubts them (hide, or dismiss the note); what went out this week (newest first, to take one
    down). Named posts show the author's name; anonymous ones show nobody, to moderators too."""
    _mod(v)
    held = rows(con, f"SELECT * FROM fchan_posts WHERE {WAITING} ORDER BY {_POST_AT}, id", core.now() - CHECK_OVER)
    noted = rows(con, f"SELECT * FROM fchan_posts WHERE {NOTED} ORDER BY {_POST_AT}, id", core.now() - CHECK_OVER)
    # (a banned author's signed ones that never went out are nowhere to be taken down from: to_send holds them)
    live = rows(con, f"SELECT * FROM fchan_posts WHERE status = 'live' AND created_at > ? AND (tg_msg > 0 OR anon = 1 OR org_id IS NOT NULL OR user_id NOT IN (SELECT id FROM users WHERE banned_at IS NOT NULL)) ORDER BY {_POST_AT} DESC, id DESC LIMIT 50",
                core.now() - MOD_RECENT)
    # removed by a moderator this week (by the take-down's audit line, newest first): the way back for a wrong call
    removed = rows(con, """SELECT p.*, MAX(a.at) AS gone_at FROM fchan_posts p
                           JOIN audit_log a ON a.target = 'fchan:' || p.id AND a.action = 'fchan_hide'
                           WHERE p.status = 'hidden' AND p.why = 'moderator' GROUP BY p.id HAVING gone_at > ?
                           ORDER BY gone_at DESC LIMIT 50""", core.now() - MOD_RECENT)
    every = held + noted + live + removed
    ids = {p["user_id"] for p in every if not p["anon"] and not p["org_id"] and p["topic"] != "team"}
    people = {p["id"]: person_ref(p) for p in rows(con, f"{PERSON} WHERE u.id IN ({','.join('?' * len(ids))})", *ids)} if ids else {}
    me_owner = _owner(con, v)
    clubs = club.voices(con, v, {(p["org_id"], p["user_id"]) for p in every})
    pics = _photos(con, {p["id"] for p in every})
    polls = _poll_texts(con, [p["id"] for p in every])
    shape = lambda p: _shape(p) | polls.get(p["id"], {}) | {"at": _mod_at(p["anon"], p["created_at"], p["posted_at"]), "photos": pics.get(p["id"], []), "own": p["user_id"] == v.id and not me_owner, "why": p["why"], "note": p["note"], "appeal": p["appealed_at"] is not None, "aiWhy": p["ai_reason"], **club.moderated(clubs, p, people.get(p["user_id"]))}  # noqa: E731
    return {"held": [shape(p) for p in held], "noted": [shape(p) for p in noted], "live": [shape(p) for p in live],
            "removed": [shape(p) | {"undo": _pending(con, p["tg_msg"])} for p in removed], "replies": reply_mod_queue(con, v),
            "edits": edit_mod_queue(con, v)}


def mod_decide(con, v: Viewer, pid: int, ok: object, again: object = False, seen: object = None) -> None:
    """A held post goes out (ok) or is removed; one the AI hid comes back (ok: mod_restore) or stays off for good; a live one
    is taken down (it leaves the channel) or, with the AI's note on it, kept (ok: the note dismissed). A lost send
    (may be in the channel already, untracked) goes out again only on again=True, as reply_mod_decide's. seen: the words
    the card showed; edited since, a Keep is refused (nobody read the new ones)."""
    _mod(v)
    if not isinstance(ok, bool):
        raise ApiError("bad_input")
    with tx(con):
        p = one(con, f"SELECT * FROM fchan_posts WHERE id = ? AND why IS NOT 'queue' AND (status IN ('held', 'live') OR status = 'hidden' AND why IN {HARM_SQL})", pid)
        if not p or p["status"] == "live" and ok and not p["note"]:  # gone, or published meanwhile: by whom, when the log says
            raise core.decided(con, f"fchan:{pid}") if one(con, "SELECT 1 FROM fchan_posts WHERE id = ?", pid) else ApiError("not_found")
        if p["user_id"] == v.id and not _owner(con, v):  # their own: another moderator decides (the founder alone may)
            raise ApiError("forbidden")
        if ok and p["status"] == "hidden":
            return mod_restore(con, v, pid)
        if ok and p["why"] == "lost" and again is not True:
            raise ApiError("conflict", "lost")
        if ok and p["status"] == "held" and (_expired(p) or question_past(p)):  # an ask for help past its time: out now, it would only vanish in the next round
            raise ApiError("conflict", "expired")
        if ok and isinstance(seen, str) and seen != p["body"]:
            raise ApiError("conflict", "edited")
        if ok:
            con.execute("UPDATE fchan_posts SET status = 'live', why = NULL, note = NULL WHERE id = ?", (pid,))
        elif p["status"] == "hidden":  # out already: the AI's word becomes the moderator's
            con.execute("UPDATE fchan_posts SET why = 'moderator' WHERE id = ?", (pid,))
        else:
            # its message stays a minute (UNDO_WINDOW), kept on the row: Undo puts it back as it was, comments and all
            _unpost(con, p, "moderator", UNDO_WINDOW)
            _post_off(con, pid, UNDO_WINDOW)
            _edits_off(con, pid)  # an edit waiting: never out over a take-down (an Undo brings the post back as it was)
            # (the note stays: an Undo must not make unread words look read)
            con.execute("UPDATE fchan_posts SET status = 'hidden', why = 'moderator', tg_msg = NULLIF(tg_msg, 0) WHERE id = ?", (pid,))
        if not ok and p["status"] != "live":  # it waited for this word: its author hears, after the undo minute (outbox.py checks it still is)
            notify(con, p["user_id"], "fch_declined", f"fd:{pid}", after=core.now() + UNDO_WINDOW + fchannel_notices.wait(con, f"fd:{pid}"))
        log_action(con, v.id, "fchan_hide" if not ok else "fchan_keep" if p["status"] == "live" else "fchan_release", f"fchan:{pid}",
                   _before(p) if not ok else "{}")


def _before(r) -> str:
    """A take-down's audit data: what the row was, if it wasn't up (an Undo puts exactly that back: unconfirm)."""
    return "{}" if r["status"] == "live" else json.dumps({"was": r["why"], "st": r["status"]})


def _lost(con, r, target: str, hide: str) -> bool:
    """Taken down as a lost send: a copy may be up already, so bringing it back asks first, as its card did."""
    a = r["why"] == "moderator" and one(con, "SELECT data FROM audit_log WHERE target = ? AND action = ? ORDER BY id DESC LIMIT 1", target, hide)
    return bool(a) and json.loads(a["data"] or "{}").get("was") == "lost"


def unconfirm(con, v: Viewer, target: str, why: str, status: str = "hidden") -> None:
    """Undo of a take-down of what was held or hidden already (inbox.undo, its data's "was" and "st"): it waits in the queue
    again, as it did; it never goes out by this."""
    kind, _, ref = target.partition(":")
    table, act = ("fchan_posts", "fchan_undo") if kind == "fchan" else ("fchan_replies", "fchan_reply_undo")
    with tx(con):
        if not con.execute(f"UPDATE {table} SET status = ?, why = ? WHERE id = ? AND status = 'hidden' AND why = 'moderator'", (status, why, int(ref))).rowcount:
            raise ApiError("not_found")
        if kind == "fchan":
            if why == "reports":  # the card is its reports': those this decision closed are open again
                con.execute("""UPDATE OR IGNORE reports SET status = 'open', resolved_by = NULL, resolved_at = NULL WHERE target = 'fpost' AND target_id = ?
                    AND status = 'actioned' AND resolved_at >= (SELECT MAX(at) FROM audit_log WHERE target = ? AND action = 'fchan_hide')""", (int(ref), target))
            # the next no tells its author anew, unless they heard this one
            con.execute("DELETE FROM bot_outbox WHERE kind = 'fch_declined' AND ref = ? AND sent_at IS NULL", (f"fd:{ref}",))
        log_action(con, v.id, act, target)


def _pending(con, msg_id) -> bool:
    """Its message is still in the channel, its delete not due yet (the undo minute, or a retry after a failed one)."""
    return bool(msg_id) and one(con, "SELECT 1 FROM tg_unpost WHERE msg_id = ? AND at > ?", msg_id, core.now()) is not None


def _not_over_admin(con, v: Viewer, target: str, hide: str) -> None:
    """Someone else's take-down is theirs or an admin's to undo (moderation.restore, inbox.undo): never a moderator over
    another moderator or an admin. The newest take-down line not undone since is the one in force; one by its reports alone has no actor."""
    last = one(con, """SELECT a.actor_id, (SELECT role FROM users WHERE id = a.actor_id) AS role FROM audit_log a WHERE a.target = ? AND a.action = ?
        AND NOT EXISTS (SELECT 1 FROM audit_log r WHERE r.target = a.target AND r.id > a.id AND r.action IN ('fchan_undo', 'fchan_restore', 'fchan_reply_undo', 'fchan_reply_restore'))
        ORDER BY a.id DESC LIMIT 1""",
               target, hide)
    if last and last["role"] in ("admin", "moderator") and last["actor_id"] != v.id and v.role != "admin":
        raise ApiError("forbidden")


def mod_restore(con, v: Viewer, pid: int) -> None:
    """A take-down (a moderator's, the reports', the AI's) undone. Inside the minute (its message still up): Undo, the pending delete dropped and the
    message kept, comments and all. Later: live with no message, the bot's round publishes it anew (the old one was
    deleted, or edited to the template). Same rules as mod_decide: not their own, audited."""
    _mod(v)
    with tx(con):
        p = one(con, f"SELECT user_id, tg_msg, help_until, why, topic, created_at FROM fchan_posts WHERE id = ? AND status = 'hidden' AND (why IN ('moderator', 'reports') OR why IN {HARM_SQL})", pid)
        if not p:
            raise ApiError("not_found")
        if p["user_id"] == v.id and not _owner(con, v):
            raise ApiError("forbidden")
        _not_over_admin(con, v, f"fchan:{pid}", "fchan_hide")
        if _lost(con, p, f"fchan:{pid}", "fchan_hide"):
            return unconfirm(con, v, f"fchan:{pid}", "lost", "held")
        if _expired(p):  # restored, it would be wiped next round, and the take-down's record with it
            raise ApiError("conflict", "expired")
        # only a delete not yet due is dropped: one the bot already took is under way, so the post goes out anew
        kept = bool(p["tg_msg"]) and con.execute("DELETE FROM tg_unpost WHERE msg_id = ? AND at > ?", (p["tg_msg"], core.now())).rowcount > 0
        if kept:  # an album's other photos stay with it
            con.execute("DELETE FROM tg_unpost WHERE at > ? AND msg_id IN (SELECT msg FROM fchan_photos WHERE post_id = ?)", (core.now(), pid))
        elif question_past(p):
            raise ApiError("conflict", "expired")
        else:  # anew: its photos' old messages leave as they were going to
            con.execute("UPDATE fchan_photos SET msg = NULL WHERE post_id = ?", (pid,))
            con.execute("UPDATE fchan_posts SET rules_msg = NULL, comments = 0 WHERE id = ?", (pid,))  # a new thread, as mod_republish's
        # the AI's hide was wrong: what it said goes, and a later take-down can be appealed anew. A moderator's take-down
        # undone has its note back (it may be on an edit the card didn't show), and words nobody read keep their 'check'
        con.execute("""UPDATE fchan_posts SET status = 'live', why = NULL, note = CASE WHEN why = 'moderator' OR note = 'check' THEN note END, tg_msg = ?, appealed_at = NULL, ai_reason = NULL,
            ai_fix = NULL, ai_quote = NULL WHERE id = ?""", (p["tg_msg"] if kept else None, pid))
        log_action(con, v.id, "fchan_undo" if kept else "fchan_restore", f"fchan:{pid}")


def mod_republish(con, v: Viewer, pid: int) -> None:
    """A live post sent anew (its channel message deleted by hand: the Bot API never says): the old message goes in the
    bot's round (already gone: fine; too old to delete: edited to say it moved), the post, same id, goes out as a new
    message the normal way, the bot's first comment under it. Audited."""
    _mod(v)
    with tx(con):
        p = one(con, "SELECT * FROM fchan_posts WHERE id = ? AND status = 'live' AND tg_msg > 0", pid)
        if not p:
            raise ApiError("not_found")  # not out yet (or on its way): the round sends it anyway
        if question_past(p):
            raise ApiError("conflict", "expired")
        _unpost(con, p, "moderator")
        con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, '1')", (f"fchmoved:{p['tg_msg']}",))
        con.execute("UPDATE fchan_posts SET tg_msg = NULL, rules_msg = NULL, comments = 0 WHERE id = ?", (pid,))
        con.execute("UPDATE fchan_photos SET msg = NULL WHERE post_id = ?", (pid,))
        log_action(con, v.id, "fchan_republish", f"fchan:{pid}")


def moved(con, msg_id: int) -> bool:
    """This message's post went out anew (mod_republish): too old to delete, it says so, not "removed"."""
    return one(con, "SELECT 1 FROM meta WHERE key = ?", f"fchmoved:{msg_id}") is not None


def reveal(con, actor: int, pid: int, reason: str):
    """Who wrote an anonymous post: the app's owner alone, from the server (admin `reveal`; no route, no button), each
    look and its reason in the audit log, which only the owner reads. None: no such anonymous post, or its author is gone."""
    with tx(con):
        p = one(con, """SELECT u.tg_first_name, u.tg_last_name, u.tg_username FROM fchan_posts f JOIN users u ON u.id = f.user_id
            WHERE f.id = ? AND f.status != 'gone' AND f.anon = 1 AND u.tg_id > 0""", pid)  # a deleted account's: gone for the owner too (policy, section 7)
        if p:
            log_action(con, actor, "reveal_anon", f"fchan:{pid}", json.dumps({"reason": reason}, ensure_ascii=False))
    return p


# moderators (the Admin sheet): held replies, this week's live ones (reported first), this week's take-downs

def _reply_mod_shape(r) -> dict:
    signed = r["who"] is not None  # a signed comment: not an anonymous author's, whatever its post is
    masked = bool(r["masked"])  # an anonymous comment: its own nick, its time blurred as an anonymous post's
    return {"id": r["id"], "body": reply_body(r), "post": r["post_id"], "postBody": r["pbody"], "why": r["why"], "reports": r["reports"],
            "anon": bool(r["anon"]) and not signed or masked, "nick": [r["ca"], r["cn"]] if masked else None if signed else _nick(r),
            "note": None if r["note"] == "check" and r["created_at"] >= core.now() - CHECK_OVER else r["note"], "aiWhy": r["ai_reason"], "at": r["shown_at"], "undo": bool(r["tg_msg"]) and (r["drop_at"] or 0) > core.now()}


def reply_mod_queue(con, v: Viewer) -> dict:
    """Shown as posts are: a named one's author (a reply with no signature is the post author's), the club for a club's,
    nobody for a mask or an anonymous post's author (no author key at all). own: under
    my post or my comment, another moderator decides (_mod_reply's rule)."""
    me_owner = _owner(con, v)
    q = f"""SELECT r.*, {_REPLY_AT} AS shown_at, p.body AS pbody, p.user_id AS post_user, p.org_id AS post_org, p.topic, p.anon, p.nick_a, p.nick_n, s.user_id AS who, s.org_id AS said_org, s.anon AS masked, s.nick_a AS ca, s.nick_n AS cn, (SELECT COUNT(*) FROM fchan_reply_reports x WHERE x.reply_id = r.id) AS reports
        FROM fchan_replies r JOIN fchan_posts p ON p.id = r.post_id LEFT JOIN fchan_signed s ON s.reply_id = r.id WHERE p.status != 'gone' AND """
    held = rows(con, q + f"{REPLY_WAITING} ORDER BY shown_at, r.id", core.now() - CHECK_OVER)
    # reported ones whatever their age (a report must reach someone), first; the ones the AI doubts; then this week's
    live = rows(con, q + f"""r.status = 'live' AND p.status = 'live' AND (r.created_at > ? OR {REPLY_NOTED} OR EXISTS (SELECT 1 FROM fchan_reply_reports x WHERE x.reply_id = r.id))
        ORDER BY reports DESC, NOT {REPLY_NOTED}, shown_at DESC, r.id DESC LIMIT 50""", core.now() - MOD_RECENT, core.now() - CHECK_OVER, core.now() - CHECK_OVER)
    removed = rows(con, q + "r.status = 'hidden' AND r.why IN ('moderator', 'reports') AND (r.created_at > ? OR r.why = 'reports') ORDER BY shown_at DESC, r.id DESC LIMIT 50", core.now() - MOD_RECENT)
    every = (*held, *live, *removed)
    pics = comment_photos.pictures(con, (r["id"] for r in every))
    said = {r["id"]: {"anon": r["masked"], "org_id": r["said_org"], "user_id": r["who"]} if r["who"] is not None
            else {"anon": r["anon"], "org_id": r["post_org"], "user_id": r["post_user"]} for r in every if r["who"] is not None or r["topic"] != "team"}
    said = {i: p for i, p in said.items() if not p["anon"]}
    ids = {p["user_id"] for p in said.values() if p["org_id"] is None}
    people = {p["id"]: person_ref(p) for p in rows(con, f"{PERSON} WHERE u.id IN ({','.join('?' * len(ids))})", *ids)} if ids else {}
    clubs = club.voices(con, v, {(p["org_id"], p["user_id"]) for p in said.values()})
    whose = {i: club.moderated(clubs, p, people.get(p["user_id"])) for i, p in said.items()}
    return {state: [_reply_mod_shape(r) | whose.get(r["id"], {}) | {"own": v.id in (r["post_user"], r["who"]) and not me_owner} | ({"photos": ps} if (ps := pics.get((False, r["id"]))) else {}) for r in rs]
            for state, rs in (("held", held), ("live", live), ("removed", removed))}


def _mod_reply(con, v: Viewer, rid: int, where: str):
    _mod(v)
    r = one(con, """SELECT r.*, p.user_id AS post_user, s.user_id AS who FROM fchan_replies r JOIN fchan_posts p ON p.id = r.post_id
                    LEFT JOIN fchan_signed s ON s.reply_id = r.id WHERE r.id = ? AND """ + where, rid)
    if not r:
        raise core.decided(con, f"fchanr:{rid}") if one(con, "SELECT 1 FROM fchan_replies WHERE id = ?", rid) else ApiError("not_found")
    if v.id in (r["post_user"], r["who"]) and not _owner(con, v):  # their own post's or comment: another moderator decides (the founder alone may)
        raise ApiError("forbidden")
    return r


def reply_mod_decide(con, v: Viewer, rid: int, ok: object, again: object = False, seen: object = None) -> None:
    """A held reply goes out or is removed; one the AI hid comes back or stays off; a live one: ok clears its reports and
    the AI's note (kept), else it
    is taken down (out of the group after the undo minute). A lost send (may be in the group already, the bot can't
    tell) goes out again only on the moderator's explicit again=True, after looking at the comments. seen: the words
    the card showed; edited since, a yes is refused, as mod_decide's. Audited."""
    if not isinstance(ok, bool):
        raise ApiError("bad_input")
    with tx(con):
        r = _mod_reply(con, v, rid, f"(r.status IN ('held', 'live') OR r.status = 'hidden' AND (r.why = 'reports' OR r.why IN {HARM_SQL}))")
        if ok and isinstance(seen, str) and seen != reply_body(r):
            raise ApiError("conflict", "edited")
        if ok and r["status"] == "hidden":
            return reply_mod_restore(con, v, rid)
        if ok and r["status"] == "held" and r["why"] == "lost" and again is not True:
            raise ApiError("conflict", "lost")
        if ok and r["status"] == "held":
            con.execute("UPDATE fchan_replies SET status = 'live', why = NULL, note = NULL, send_at = ? WHERE id = ?", (core.now(), rid))
            act = "fchan_reply_release"
        elif ok:  # the reports or the AI's doubt were wrong: cleared (a new report brings it back)
            con.execute("UPDATE fchan_replies SET note = NULL WHERE id = ?", (rid,))
            con.execute("DELETE FROM fchan_reply_reports WHERE reply_id = ?", (rid,))
            act = "fchan_reply_keep"
        else:
            if r["status"] == "hidden":  # out already: the AI's word becomes the moderator's (kept in note: its author still reads why)
                con.execute(f"UPDATE fchan_replies SET note = CASE WHEN why IN {HARM_SQL} THEN why ELSE note END, why = 'moderator' WHERE id = ?", (rid,))
            else:
                _drop(con, r, "moderator", "hidden", UNDO_WINDOW)
            act = "fchan_reply_hide"
        # a Keep names the version it read: a photo comment edited later loses its protection (_report_reply)
        log_action(con, v.id, act, f"fchanr:{rid}", _before(r) if not ok else json.dumps({"rev": r["edit_rev"]}) if r["edit_rev"] else "{}")


def reply_mod_restore(con, v: Viewer, rid: int) -> None:
    """A take-down undone: inside the minute the message stays as it was; later the reply goes out anew, and
    the old message is no longer its own: the bot may be deleting it this very second (reply_dropped)."""
    with tx(con):
        r = _mod_reply(con, v, rid, f"r.status = 'hidden' AND (r.why IN ('moderator', 'reports') OR r.why IN {HARM_SQL}) AND p.status = 'live'")
        _not_over_admin(con, v, f"fchanr:{rid}", "fchan_reply_hide")
        if _lost(con, r, f"fchanr:{rid}", "fchan_reply_hide"):
            return unconfirm(con, v, f"fchanr:{rid}", "lost", "held")
        con.execute("DELETE FROM fchan_reply_reports WHERE reply_id = ?", (rid,))
        kept = bool(r["tg_msg"]) and (r["drop_at"] or 0) > core.now()
        if r["tg_msg"] and not kept:
            _forget_message(con, rid, r["tg_msg"])
        # (tg_msg 0: it may be in the group, untracked; replies_lost asks a moderator before a second send)
        con.execute("UPDATE fchan_replies SET status = 'live', why = NULL, note = CASE WHEN note = 'check' THEN note END, ai_reason = NULL, drop_at = NULL, send_at = ? WHERE id = ?",
                    (r["send_at"] if kept else core.now(), rid))
        log_action(con, v.id, "fchan_reply_undo" if kept else "fchan_reply_restore", f"fchanr:{rid}")


# the other domains' and the sibling files', imported last: each needs the other's names only when a function runs
from . import core, fchannel_comment_photos as comment_photos, fchannel_notices  # noqa: E402
from .oversight import _mod, _owner  # noqa: E402
from .seats import notify  # noqa: E402
from . import fchannel_club as club  # noqa: E402
from .fchannel_photos import _photos  # noqa: E402
from .fchannel_polls import _expired  # noqa: E402
from .fchannel_question import question_past  # noqa: E402
from .fchannel_edits import _edits_off, edit_mod_queue  # noqa: E402
from .fchannel_replies import _drop, _forget_message, _post_off, reply_body  # noqa: E402
from .fchannel_post import _unpost  # noqa: E402
