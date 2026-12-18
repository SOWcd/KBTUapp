"""My own live forum post edited, through the same gates and AI look as a new one (fchannel.py is the map)."""
from __future__ import annotations

import json

from ..db import tx
from .core import ApiError, PERSON, Viewer, log_action, need_student, one, person_ref, rows
from .fchannel import CHECK_OVER, _clean, _meaningful, _mod_at, _nick, _repeat


# ---- my own live post edited: the words (and photos) through the same gates and the same AI look as a new post; its
# yes changes the post at once and the bot's round edits the channel message in place (its comments, hearts and
# reactions stay). The AI's no leaves the post as it was, its author told why; a doubt (a person, a flag, no answer)
# or an anonymous post with photos waits for a moderator, the live post untouched meanwhile. The pace counts an edit
# as a post. An edit row has no user id (through its post, as a reply): an anonymous author stays one.
# ponytail: photos are replaced one for one (an album's size can't change by an edit in Telegram); removing or adding
# one means sending the album anew (mod_republish's way), comments lost, if students ask for it

def edit_reserve(con, v: Viewer, pid: int, body: dict) -> tuple[int, str]:
    """An edit of my live post, held ('check') before the AI looks, the pace counted in the same transaction. photos:
    the post's photo ids and my fresh uploads, in order, as many as it has now. An edit still waiting for a moderator
    (or one whose look never ended) is replaced by this one; one the AI is reading now is not."""
    need_student(v)
    pics = _pics(body)
    # a review keeps its subject line: only the words after it are the author's (checked, then the line put back)
    was = one(con, "SELECT topic, body FROM fchan_posts WHERE id = ? AND user_id = ?", pid, v.id)
    head = was["body"].split("\n\n", 1)[0] if was and (was["topic"] or "").startswith("sj:") else None
    raw = str(body.get("body") or "").strip()
    text = _clean(raw[len(head):] if head and raw.startswith(head) else raw)  # an older app sends the line back too
    if not _meaningful(text):
        raise ApiError("bad_input", "short")
    text = with_head(head, text, pics)
    with tx(con):
        core.need_current_student(con, v)
        p = one(con, "SELECT * FROM fchan_posts WHERE id = ? AND user_id = ? AND status = 'live' AND tg_msg > 0", pid, v.id)
        if not p or _expired(p):
            raise ApiError("not_found")
        if _is_poll(con, pid):  # the votes were given to these words
            raise ApiError("bad_input", "poll")
        if one(con, "SELECT 1 FROM fchan_edits WHERE post_id = ? AND status = 'check' AND created_at > ?", pid, core.now() - CHECK_OVER):
            raise ApiError("conflict", "editing")
        if nxt := next_post(con, v.id):
            raise ApiError("rate_limited", "posts", {"retry": nxt})
        old = [r[0] for r in rows(con, "SELECT id FROM fchan_photos WHERE post_id = ? ORDER BY n", pid)]
        if len(pics) != len(old):
            raise ApiError("bad_input", "photos")
        new = [x for x in pics if x not in old]
        if new and one(con, f"""SELECT COUNT(*) FROM fchan_photos WHERE user_id = ? AND post_id IS NULL AND edit_id IS NULL
                AND id IN ({','.join('?' * len(new))})""", v.id, *new)[0] < len(new):
            raise ApiError("bad_input", "photos")
        if text == p["body"] and pics == old:
            raise ApiError("bad_input", "same")
        if _repeat(con, v.id, text, pid):
            raise ApiError("bad_input", "duplicate")
        _edits_off(con, pid)
        eid = _next_id(con, "fchan_edits")
        con.execute("INSERT INTO fchan_edits (id, post_id, body, photos, status, created_at) VALUES (?, ?, ?, ?, 'check', ?)",
                    (eid, pid, text, json.dumps(pics) if pics != old else None, core.now()))
        for x in new:  # my uploads onto the edit: no user id on them now either (one link, the post's)
            con.execute("UPDATE fchan_photos SET user_id = NULL, edit_id = ? WHERE id = ?", (eid, x))
        return eid, text


def _edit_shape(e) -> dict:
    state = {"done": "done", "refused": "refused", "held": "held", "check": "held"}.get(e["status"], "gone")
    return {"id": e["id"], "post": e["post_id"], "state": state}


def edit_settle(con, v: Viewer, eid: int, verdict: str | None) -> dict:
    """The AI's word on my edit (untouched meanwhile): 'ok' changes the post (a reported one, or an anonymous one with
    photos, waits for a moderator: the AI can't judge pictures); 'noise' or 'ad' refuse it, the post as it was, my new photos back to me
    (to try again); 'person', a 'flag' or no answer wait for a moderator."""
    with tx(con):
        e = one(con, """SELECT e.*, p.anon, p.status AS post_status FROM fchan_edits e JOIN fchan_posts p ON p.id = e.post_id
                        WHERE e.id = ? AND p.user_id = ?""", eid, v.id)
        if not e:
            raise ApiError("not_found")
        if e["status"] == "check" and e["post_status"] != "live":  # taken down meanwhile: the edit goes with it
            _edits_off(con, e["post_id"])
        elif e["status"] == "check":
            if verdict in ("noise", "ad"):
                con.execute("UPDATE fchan_edits SET status = 'refused', why = ?, body = '', photos = NULL WHERE id = ?", (verdict, eid))
                con.execute("UPDATE fchan_photos SET user_id = ?, edit_id = NULL, created_at = ? WHERE edit_id = ?", (v.id, core.now(), eid))
            elif verdict == "ok" and one(con, "SELECT 1 FROM reports WHERE target = 'fpost' AND target_id = ?", e["post_id"]):
                # someone reported it: any edit, words or photos, to a moderator (a swap to harmless words under a report,
                # then back after the decision, would pass nobody)
                con.execute("UPDATE fchan_edits SET status = 'held', why = 'reported' WHERE id = ?", (eid,))
            elif verdict == "ok" and e["anon"] and _has_photos(con, e["post_id"]):  # the AI can't judge an anonymous post's pictures
                con.execute("UPDATE fchan_edits SET status = 'held', why = 'photo' WHERE id = ?", (eid,))
            elif verdict == "ok":
                _apply_edit(con, e)
            else:
                con.execute("UPDATE fchan_edits SET status = 'held', why = ? WHERE id = ?", ({"person": "person", "flag": "ai"}.get(verdict or "", "check"), eid))
        return _edit_shape(one(con, "SELECT * FROM fchan_edits WHERE id = ?", eid))


def _apply_edit(con, e) -> None:
    """A passed edit onto its live post, inside the caller's transaction: the words, the photos slot by slot (a changed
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
    con.execute("UPDATE fchan_posts SET body = ?, edited_at = ?, edit_sync = ? WHERE id = ?", (e["body"], core.now(), e["id"], pid))
    con.execute("UPDATE fchan_edits SET status = 'done', why = NULL, body = '', photos = NULL WHERE id = ?", (e["id"],))


def _edits_off(con, pid: int) -> None:
    """The post's edits still waiting go (the post deleted, taken down, or a newer edit of mine): words wiped, the new
    photos with them; the rows stay their day for the pace."""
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
    es = rows(con, """SELECT e.*, p.user_id, p.anon, p.nick_a, p.nick_n, p.body AS was FROM fchan_edits e
        JOIN fchan_posts p ON p.id = e.post_id AND p.status = 'live'
        WHERE e.status = 'held' OR e.status = 'check' AND e.created_at < ? ORDER BY e.id""", core.now() - CHECK_OVER)
    ids = {e["user_id"] for e in es if not e["anon"]}
    people = {p["id"]: person_ref(p) for p in rows(con, f"{PERSON} WHERE u.id IN ({','.join('?' * len(ids))})", *ids)} if ids else {}
    me_owner = _owner(con, v) if es else False
    return [{"id": e["post_id"], "body": e["body"], "anon": bool(e["anon"]), "nick": _nick(e), "status": "held", "at": _mod_at(e["anon"], e["created_at"]),
             "photos": _edit_pics(con, e), "own": e["user_id"] == v.id and not me_owner, "why": e["why"] or "check", "aiWhy": None,
             "author": None if e["anon"] else people.get(e["user_id"]), "edit": {"id": e["id"], "was": e["was"]}} for e in es]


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
    signature, its photos as (photo id, n, message, file path, sync)); a post on its way out too (an Undo keeps it)."""
    out = []
    for p in rows(con, "SELECT * FROM fchan_posts WHERE edit_sync IS NOT NULL AND tg_msg > 0 AND status IN ('live', 'hidden') ORDER BY id LIMIT 5"):
        pics = [tuple(r) for r in rows(con, "SELECT id, n, msg, path, sync FROM fchan_photos WHERE post_id = ? ORDER BY n", p["id"])]
        # ponytail: five a round, oldest first; a message Telegram keeps answering with a server error holds the rest
        # (a 400 gives up), back off per post if it ever does
        out.append((p["id"], p["edit_sync"], p["tg_msg"], p["body"], _sign(con, p), pics))
    return out


def edit_synced(con, pid: int, mark: int, photos: list[int]) -> None:
    """The channel message has the post's words (or Telegram refused for good): these photos' files are in, and the post
    is done, unless a newer edit came meanwhile (another mark): then all of it goes again next round."""
    with tx(con):
        if con.execute("UPDATE fchan_posts SET edit_sync = NULL WHERE id = ? AND edit_sync = ?", (pid, mark)).rowcount:
            for x in photos:
                con.execute("UPDATE fchan_photos SET sync = 0 WHERE id = ? AND post_id = ?", (x, pid))


# the other domains' and the sibling files', imported last: each needs the other's names only when a function runs
from . import core  # noqa: E402
from .oversight import _mod, _owner  # noqa: E402
from .fchannel_photos import _has_photos, _photos, _pic  # noqa: E402
from .fchannel_polls import _expired, _is_poll  # noqa: E402
from .fchannel_bot import _sign  # noqa: E402
from .fchannel_post import _next_id, _pics, next_post, with_head  # noqa: E402
