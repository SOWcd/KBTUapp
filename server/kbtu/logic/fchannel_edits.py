"""Editing live Forum posts and comments, and mirroring the new words to Telegram."""
from __future__ import annotations

import json
from functools import partial

from ..db import tx
from .core import ApiError, PERSON, Viewer, log_action, need_student, one, person_ref, rows
from .fchannel import CHECK_OVER, HARM, _clean, _meaningful, _mod_at, _nick, _repeat, _stored_body, doubt


# ---- my own live post edited: the words (and photos) through the same gates as a new post, changed at once; the bot's
# round edits the channel message in place (its comments, hearts and reactions stay) and the AI looks at the new words
# after (fchannel_post.settle). An edit row has no user id (through its post, as a reply): an anonymous author stays one.
# Rows still 'check' or 'held' are from when an edit waited: their moderators decide them (edit_mod_decide).
# ponytail: photos are replaced one for one (an album's size can't change by an edit in Telegram); removing or adding
# one means sending the album anew (mod_republish's way), comments lost, if students ask for it

def edit(con, v: Viewer, pid: int, body: dict) -> tuple[dict, str | None]:
    """My live post's new words and photos, on it now. photos: the post's photo ids and my fresh uploads, in order, as
    many as it has. An edit still waiting for a moderator is replaced by this one. (the answer, the words for the AI's
    look; None: only the photos changed)"""
    need_student(v)
    apple.need_terms(con, v)
    pics, free = _pics(body), on(con, "free")
    # a review keeps its subject line: only the words after it are the author's (checked, then the line put back)
    was = one(con, "SELECT topic, body FROM fchan_posts WHERE id = ? AND user_id = ?", pid, v.id)
    head = was["body"].split("\n\n", 1)[0] if was and ((was["topic"] or "").startswith("sj:") or was["topic"] == MC) else None  # a build keeps its place
    raw = str(body.get("body") or "").strip()
    text = _clean(raw[len(head):] if head and raw.startswith(head) else raw, free=free)  # an older app sends the line back too
    if not free and not _meaningful(text):
        raise ApiError("bad_input", "short")
    text = _stored_body(with_head(head, text, pics))
    with tx(con):
        core.need_current_student(con, v)
        p = one(con, "SELECT * FROM fchan_posts WHERE id = ? AND user_id = ? AND status = 'live' AND tg_msg > 0", pid, v.id)
        if not p or _expired(p):
            raise ApiError("not_found")
        if p["org_id"]:
            club.may(con, v, p["org_id"])  # a club's words change only by who may still speak for it
        if _is_poll(con, pid):  # the votes were given to these words
            raise ApiError("bad_input", "poll")
        old = [r[0] for r in rows(con, "SELECT id FROM fchan_photos WHERE post_id = ? ORDER BY n", pid)]
        if len(pics) != len(old):
            raise ApiError("bad_input", "photos")
        new = [x for x in pics if x not in old]
        if new and one(con, f"""SELECT COUNT(*) FROM fchan_photos WHERE user_id = ? AND post_id IS NULL AND edit_id IS NULL
                AND id IN ({','.join('?' * len(new))})""", v.id, *new)[0] < len(new):
            raise ApiError("bad_input", "photos")
        if text == p["body"] and pics == old:
            raise ApiError("bad_input", "same")
        if not free and _repeat(con, v.id, text, pid):
            raise ApiError("bad_input", "duplicate")
        _edits_off(con, pid)
        eid = _next_id(con, "fchan_edits")
        con.execute("INSERT INTO fchan_edits (id, post_id, body, photos, status, created_at) VALUES (?, ?, ?, ?, 'check', ?)",
                    (eid, pid, text, json.dumps(pics) if pics != old else None, core.now()))
        _apply_edit(con, one(con, "SELECT * FROM fchan_edits WHERE id = ?", eid))
        if text != p["body"]:
            con.execute("UPDATE fchan_posts SET note = 'check' WHERE id = ?", (pid,))  # till the AI's look (settle)
        return {"id": eid, "post": pid, "state": "done"}, text if text != p["body"] else None


def _apply_edit(con, e) -> None:
    """An edit onto its live post, inside the caller's transaction: the words, the photos slot by slot (a changed
    slot keeps its album message and is marked for a new file there; the photos left out go, files and all), the
    "edited" mark; edit_sync (this edit's id) asks the bot's round to change the channel message."""
    pid = e["post_id"]
    if e["photos"] is not None:
        new = json.loads(e["photos"])
        old = {r["id"]: r for r in rows(con, "SELECT id, n, msg FROM fchan_photos WHERE post_id = ?", pid)}
        msgs = {r["n"]: r["msg"] for r in old.values()}
        con.execute(f"DELETE FROM fchan_photos WHERE post_id = ? AND id NOT IN ({','.join('?' * len(new))})", (pid, *new))
        for n, x in enumerate(new):
            moved = x not in old or old[x]["n"] != n
            con.execute("""UPDATE fchan_photos SET post_id = ?, n = ?, msg = ?, edit_id = NULL, user_id = NULL,
                           sync = CASE WHEN ? THEN 1 ELSE sync END WHERE id = ?""", (pid, n, msgs.get(n), int(moved), x))
    # the note was on the old words
    con.execute("""UPDATE fchan_posts SET note = CASE WHEN body = ? THEN note END, body = ?, edited_at = ?, edit_sync = ?, ai_reason = NULL,
        ai_fix = NULL, ai_quote = NULL, appealed_at = NULL WHERE id = ?""", (e["body"], e["body"], core.now(), e["id"], pid))
    con.execute("UPDATE fchan_edits SET status = 'done', why = NULL, body = '', photos = NULL WHERE id = ?", (e["id"],))


def _edits_off(con, pid: int) -> None:
    """The post's edits still waiting go (the post deleted, taken down, or a newer edit of mine): words wiped, the new
    photos with them; the rows stay their day."""
    waiting = "SELECT id FROM fchan_edits WHERE post_id = ? AND status IN ('check', 'held')"
    con.execute(f"DELETE FROM fchan_photos WHERE edit_id IN ({waiting})", (pid,))
    con.execute(f"UPDATE fchan_edits SET status = 'gone', body = '', photos = NULL WHERE id IN ({waiting})", (pid,))


def _edit_marks(con, ids) -> dict[int, str]:
    """My posts' newest edit, if it waits for a moderator ('held') or a moderator declined it ('declined', its day)."""
    if not ids:
        return {}
    stale = core.now() - CHECK_OVER
    got = rows(con, """SELECT post_id, status, created_at FROM fchan_edits WHERE id IN (SELECT MAX(id) FROM fchan_edits
        WHERE post_id IN (SELECT value FROM json_each(?)) GROUP BY post_id)""", json.dumps(sorted(ids)))
    return {r["post_id"]: "declined" if r["status"] == "declined" else "held" for r in got
            if r["status"] in ("held", "declined") or r["status"] == "check" and r["created_at"] < stale}


def _edit_pics(con, e) -> list[dict]:
    """A waiting edit's photos in its order: the post's kept ones and the new ones."""
    ids = json.loads(e["photos"]) if e["photos"] else None
    if ids is None:
        return _photos(con, [e["post_id"]]).get(e["post_id"], [])
    got = {r["id"]: r for r in rows(con, f"SELECT * FROM fchan_photos WHERE id IN ({','.join('?' * len(ids))})", *ids)}
    return [_pic(got[x]) for x in ids if x in got]


def edit_mod_queue(con, v: Viewer) -> list[dict]:
    """Edits waiting for a moderator (oldest first), each as its post would be with the new words and photos, the live
    words beside them (was); whose only on a named post, as the post's own card."""
    es = rows(con, """SELECT e.*, p.user_id, p.anon, p.org_id, p.nick_a, p.nick_n, p.body AS was FROM fchan_edits e
        JOIN fchan_posts p ON p.id = e.post_id AND p.status = 'live'
        WHERE e.status IN ('check', 'held') AND (e.status = 'held' OR e.created_at < ?) ORDER BY e.id""", core.now() - CHECK_OVER)
    ids = {e["user_id"] for e in es if not e["anon"] and not e["org_id"]}
    people = {p["id"]: person_ref(p) for p in rows(con, f"{PERSON} WHERE u.id IN ({','.join('?' * len(ids))})", *ids)} if ids else {}
    me_owner = _owner(con, v) if es else False
    clubs = club.voices(con, v, {(e["org_id"], e["user_id"]) for e in es})
    return [{"id": e["post_id"], "body": e["body"], "anon": bool(e["anon"]), "nick": _nick(e), "status": "held", "at": _mod_at(e["anon"], e["created_at"]),
             "photos": _edit_pics(con, e), "own": e["user_id"] == v.id and not me_owner, "why": e["why"] or "check", "aiWhy": None,
             **club.moderated(clubs, e, people.get(e["user_id"])), "edit": {"id": e["id"], "was": e["was"]}} for e in es]


def edit_mod_decide(con, v: Viewer, eid: int, ok: object) -> None:
    """A moderator's word on a waiting edit: out (the post changes, the bot edits the channel) or declined (the post
    stays as it was; its author sees it on the card). Not their own (the founder alone may), audited."""
    _mod(v)
    if not isinstance(ok, bool):
        raise ApiError("bad_input")
    with tx(con):
        e = one(con, """SELECT e.*, p.user_id FROM fchan_edits e JOIN fchan_posts p ON p.id = e.post_id AND p.status = 'live'
                        WHERE e.id = ? AND (e.status = 'held' OR e.status = 'check' AND e.created_at < ?)""", eid, core.now() - CHECK_OVER)
        if not e:
            raise core.decided(con, f"fchane:{eid}") if one(con, "SELECT 1 FROM fchan_edits WHERE id = ?", eid) else ApiError("not_found")
        if e["user_id"] == v.id and not _owner(con, v):
            raise ApiError("forbidden")
        if ok:
            _apply_edit(con, e)
        else:
            con.execute("DELETE FROM fchan_photos WHERE edit_id = ?", (eid,))
            con.execute("UPDATE fchan_edits SET status = 'declined', body = '', photos = NULL WHERE id = ?", (eid,))
        log_action(con, v.id, "fchan_edit_release" if ok else "fchan_edit_decline", f"fchane:{eid}")  # Done's lines (core.MOD_DONE), no undo


def edits_due(con) -> list:
    """Channel messages to edit to their post's words now (the bot's round): (post, its message, the words, the
    signature, its photos as (photo id, n, message, file path, sync)). A post taken down waits: nothing new is shown on its way out, and an
    Undo sends the edit then."""
    out = []
    for p in rows(con, "SELECT * FROM fchan_posts WHERE edit_sync IS NOT NULL AND tg_msg > 0 AND status = 'live' ORDER BY tg_msg LIMIT 5"):
        pics = [tuple(r) for r in rows(con, "SELECT id, n, msg, path, sync FROM fchan_photos WHERE post_id = ? ORDER BY n", p["id"])]
        # ponytail: five a round, oldest first; a message Telegram keeps answering with a server error holds the rest
        # (a 400 gives up), back off per post if it ever does
        out.append((p["id"], p["edit_sync"], p["tg_msg"], p["body"], _sign(con, p), pics))
    return out


def edit_due(con, pid: int, mark: int) -> bool:
    """Still to be sent: not taken down, deleted or edited again since the round read it."""
    return one(con, "SELECT 1 FROM fchan_posts WHERE id = ? AND edit_sync = ? AND tg_msg > 0 AND status = 'live'", pid, mark) is not None


def edit_synced(con, pid: int, mark: int, photos: list[int]) -> None:
    """The channel message has the post's words (or the message is gone from it): these photos' files are in, and the post
    is done, unless a newer edit came meanwhile (another mark): then all of it goes again next round."""
    with tx(con):
        if con.execute("UPDATE fchan_posts SET edit_sync = NULL WHERE id = ? AND edit_sync = ?", (pid, mark)).rowcount:
            for x in photos:
                con.execute("UPDATE fchan_photos SET sync = 0 WHERE id = ? AND post_id = ?", (x, pid))


def _my_comment(con, v: Viewer, rid: int):
    r = one(con, """SELECT r.*, s.user_id AS who, s.org_id, p.anon = 1 AND p.user_id = s.user_id OR s.user_id IS NULL AS mine,
        COALESCE(s.anon OR s.org_id IS NOT NULL, 1) AS anon
        FROM fchan_replies r JOIN fchan_posts p ON p.id = r.post_id AND p.status = 'live' AND p.tg_msg > 0
        LEFT JOIN fchan_signed s ON s.reply_id = r.id
        WHERE r.id = ? AND r.status = 'live' AND (s.user_id = ? OR s.user_id IS NULL AND p.anon = 1 AND p.user_id = ?)""", rid, v.id, v.id)
    if not r:
        raise ApiError("not_found")
    if one(con, "SELECT 1 FROM users WHERE id = ? AND banned_at IS NOT NULL", v.id):
        raise ApiError("forbidden", "banned")
    if r["org_id"]:
        club.may(con, v, r["org_id"])
    return r


def comment_edit_input(con, v: Viewer, rid: int, body: dict) -> tuple[int, str, bool]:
    """Check the owner's new caption or words before asking the same AI that screens new comments."""
    apple.need_terms(con, v)
    r = _my_comment(con, v, rid)
    photo = bool(one(con, "SELECT 1 FROM fchan_comment_photos WHERE reply_id = ?", rid))
    free = on(con, "free")
    text = comment_photos.text_for(body.get("body"), photo, partial(_clean, free=free))
    if not free and not photo and r["who"] and not _meaningful(text):
        raise ApiError("bad_input", "short")
    if _stored_body(text) == r["body"]:
        raise ApiError("bad_input", "same")
    if not free and not photo:
        _resent(con, r["post_id"], text, r["who"], r["comment_msg"], skip=rid)
    if r["mine"] and text:  # under my own anonymous post: the words the other face just said would tie the two
        _resent(con, r["post_id"], text, None if r["who"] else v.id, r["comment_msg"], skip=rid, why="twice")
    return r["edit_rev"], text, bool(r["anon"])


def comment_edit_save(con, v: Viewer, rid: int, body: dict, rev: int, text: str, verdict: str | None) -> dict:
    """The words replace the live ones unless the look finds harm. An intervening edit or takedown wins over a late verdict."""
    with tx(con):
        current, checked, anon = comment_edit_input(con, v, rid, body)
        core.need_current_student(con, v)
        if current != rev or checked != text:
            raise ApiError("conflict", "editing")
        note = "check" if verdict is None else doubt(verdict)  # no answer: saved all the same, as a new comment is
        if note in HARM and guarded(con, note):
            raise ApiError("bad_input", "edit_refused")
        con.execute("""UPDATE fchan_replies SET body = ?, note = ?, ai_reason = NULL, explained = NULL,
            edit_rev = edit_rev + 1, edit_sync = ? WHERE id = ?""", (_stored_body(text), note, core.now(), rid))
        return {"body": text, "edited": True}


def comment_edits_due(con) -> list:
    """The bot changes the caption or text in place, using the same signature as when it sends a comment."""
    return [(r["id"], r["edit_rev"], r["tg_msg"], reply_body(r), reply_sign(con, r), r["photo"]) for r in rows(con, """
        SELECT r.*, p.nick_a, p.nick_n, s.user_id AS who, s.anon AS masked, s.nick_a AS ca, s.nick_n AS cn, o.name AS org,
            EXISTS (SELECT 1 FROM fchan_comment_photos WHERE reply_id = r.id AND msg = r.tg_msg) AS photo
        FROM fchan_replies r JOIN fchan_posts p ON p.id = r.post_id AND p.status = 'live'
        LEFT JOIN fchan_signed s ON s.reply_id = r.id LEFT JOIN orgs o ON o.id = s.org_id
        WHERE r.edit_sync <= ? AND r.status = 'live' AND r.tg_msg > 0 ORDER BY r.edit_sync, r.tg_msg LIMIT 5""", core.now())]


def comment_edit_due(con, rid: int, rev: int, msg: int) -> bool:
    return one(con, """SELECT 1 FROM fchan_replies r JOIN fchan_posts p ON p.id = r.post_id AND p.status = 'live'
        WHERE r.id = ? AND r.edit_rev = ? AND r.tg_msg = ? AND r.status = 'live' AND r.edit_sync IS NOT NULL""", rid, rev, msg) is not None


def comment_edit_synced(con, rid: int, rev: int, msg: int, *, retry: bool = False) -> None:
    con.execute("UPDATE fchan_replies SET edit_sync = ? WHERE id = ? AND edit_rev = ? AND tg_msg = ?",
                (core.now() + 60 if retry else None, rid, rev, msg))


# the other domains' and the sibling files', imported last: each needs the other's names only when a function runs
from . import apple, core  # noqa: E402
from .oversight import _mod, _owner  # noqa: E402
from . import fchannel_club as club  # noqa: E402
from . import fchannel_comment_photos as comment_photos  # noqa: E402
from .fchannel_photos import _photos, _pic  # noqa: E402
from .fchannel_polls import _expired, _is_poll  # noqa: E402
from .fchannel_bot import _sign  # noqa: E402
from .fchannel_free import guarded, on  # noqa: E402
from .fchannel_post import MC, _next_id, _pics, with_head  # noqa: E402
from .fchannel_replies import _resent, reply_body, reply_sign  # noqa: E402
