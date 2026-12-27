"""Photos on a forum post: uploads, their shapes, a reported post with photos (fchannel.py is the map)."""
from __future__ import annotations

from .. import media
from ..db import tx
from .core import ApiError, Viewer, log, log_action, need_student, one, rows


# Photos on a post: up to PHOTOS_MAX, re-encoded by media (EXIF and every other byte of the phone's file
# gone) under a random name (the content hash would match the same picture elsewhere, an avatar: an anonymous author's).
# Uploaded first, each on its own (add_photo), then named in the post. Nobody looks at the pictures themselves, before or
# after: the AI reads the words alone, and reports take a bad picture out (reported).
PHOTOS_MAX = 4
CAPTION_MAX = 900       # the words under photos (Telegram's caption is 1024, the signature goes under them)
PHOTO_FRESH = 3600      # an upload on no post this long is swept (picked, then not posted)
PHOTO_HIDE_AT = 2       # distinct people's open reports that take a post with photos out at once (organizing.PHOTO_SHOWN's two)


def photo_room(con, v: Viewer) -> None:
    """Before the decode: a student, and one of the hour's uploads taken, in one statement (two at once can't both
    pass the last one). Its own count: putting photos on a post, deleting them or a failed upload give
    nothing back. ponytail: an hour's bucket, so up to twice PHOTO_UPLOADS across its edge; a sliding window if abused"""
    need_student(v)
    with tx(con):
        core.need_current_student(con, v)
        n = photo_slot(con, v.id)
    if n > fchannel.PHOTO_UPLOADS * (fchannel.FLOOD if fchannel.on(con, "free") else 1):
        raise ApiError("rate_limited", "photos")


def photo_slot(con, uid: int) -> int:
    return one(con, """INSERT INTO meta (key, value) VALUES (?, '1') ON CONFLICT (key) DO UPDATE SET value = CAST(value AS INTEGER) + 1
        RETURNING CAST(value AS INTEGER)""", f"fchup:{uid}:{core.now() // 3600}")[0]


PHOTO_RATIO = 20  # Telegram's sendPhoto: neither side more than 20 times the other (a thin strip is refused for good)


def add_photo(con, v: Viewer, saved: dict) -> dict:
    """A processed upload (media.store under a random name) waiting for my post: its id to name, its picture to show.
    The route took the hour's slot (photo_room) and drops the files if this refuses."""
    need_student(v)
    if max(saved["width"], saved["height"]) > PHOTO_RATIO * min(saved["width"], saved["height"]):
        raise ApiError("bad_input", "photo_shape")
    with tx(con):
        core.need_current_student(con, v)
        # Old composers can still hold a swept id from before this sequence was introduced.
        fid = core.next_id(con, "fchan_photos", floor=core.now())
        con.execute("INSERT INTO fchan_photos (id, user_id, path, width, height, color, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (fid, v.id, saved["path"], saved["width"], saved["height"], saved["color"], core.now()))
    return {"id": fid} | _pic(saved)


def _pic(r) -> dict:
    """types.ts Media."""
    return {"url": f"media/{r['path']}.webp", "thumb": f"media/{r['path']}.t.webp", "w": r["width"], "h": r["height"], "blur": "", "color": r["color"]}


def _photos(con, ids, own=()) -> dict[int, list[dict]]:
    """The posts' photos in order, one query for all of them; on my own posts (own) with their ids, for Edit to name."""
    ids = list(ids)
    out: dict[int, list[dict]] = {}
    for r in rows(con, f"""SELECT f.*, p.status FROM fchan_photos f JOIN fchan_posts p ON p.id = f.post_id
            WHERE f.post_id IN ({','.join('?' * len(ids))}) ORDER BY f.post_id, f.n""", *ids) if ids else []:
        pic = lend(_pic(r)) if r["status"] == "hidden" else _pic(r)  # its author's and the moderators' alone
        out.setdefault(r["post_id"], []).append(pic | ({"id": r["id"]} if r["post_id"] in own else {}))
    return out


def _has_photos(con, pid: int) -> bool:
    return one(con, "SELECT 1 FROM fchan_photos WHERE post_id = ?", pid) is not None


def pics_gone(con, root, prefix="fchpic:") -> None:
    """Photo files whose rows left (the trigger of migration 152) off the disk (the bot's round). Unlinked before their
    keys go, in one write: a crash in between leaves the keys for the next round, never an orphan file; a file that
    can't be removed is logged and let go, as before."""
    bounds = (prefix, prefix[:-1] + ";")
    if not one(con, "SELECT 1 FROM meta WHERE key >= ? AND key < ?", *bounds):  # a read: a DELETE takes the write lock every round
        return
    with tx(con):
        for (k,) in rows(con, "DELETE FROM meta WHERE key >= ? AND key < ? RETURNING key", *bounds):
            try:
                media.drop(root, [k[len(prefix):]])
            except OSError:  # one unremovable file never blocks the round (the channel's take-downs come after it)
                log.exception("forum photo %s", k[len(prefix):])


def reported(con, pid: int) -> None:
    """moderation.report on a post with photos: PHOTO_HIDE_AT distinct people's open reports, and no moderator kept it
    before, hide it at once (a picture can't wait for the queue), its messages leaving after the undo minute as any
    take-down's (a Keep inside it saves the comments); the reports stay open, the
    moderator's call removes it for good or brings it back (moderation.resolve_report). Words alone wait in the queue."""
    # a moderator's keep holds for what they saw: an edit after it (new photos) is judged again
    if not _has_photos(con, pid) or one(con, """SELECT 1 FROM reports r JOIN fchan_posts p ON p.id = r.target_id WHERE r.target = 'fpost' AND r.target_id = ?
            AND r.status = 'dismissed' AND COALESCE(r.resolved_at, 0) >= COALESCE(p.edited_at, 0)""", pid):
        return
    if one(con, """SELECT COUNT(DISTINCT r.reporter_id) FROM reports r JOIN students s ON s.user_id = r.reporter_id AND s.manual = 0
            WHERE r.target = 'fpost' AND r.target_id = ? AND r.status = 'open'""", pid)[0] < PHOTO_HIDE_AT:  # a guest's (iPhone) waits for a moderator
        return
    p = one(con, "SELECT * FROM fchan_posts WHERE id = ? AND status = 'live'", pid)
    if p:
        _unpost(con, p, "moderator", fchannel.UNDO_WINDOW)
        _post_off(con, pid, fchannel.UNDO_WINDOW)
        _edits_off(con, pid)
        con.execute("UPDATE fchan_posts SET status = 'hidden', why = 'reports', tg_msg = NULLIF(tg_msg, 0) WHERE id = ?", (pid,))
        log_action(con, None, "fchan_auto_hide", f"fchan:{pid}")


# the other domains' and the sibling files', imported last: each needs the other's names only when a function runs
from . import core  # noqa: E402
from .held import lend  # noqa: E402
from . import fchannel  # noqa: E402  (its knobs: tests tune them there)
from .fchannel_edits import _edits_off  # noqa: E402
from .fchannel_replies import _post_off  # noqa: E402
from .fchannel_post import _unpost  # noqa: E402
