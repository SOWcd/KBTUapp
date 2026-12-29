"""Private storage for the Forum's app attachments and sanitized Telegram mirrors."""
from __future__ import annotations

import hashlib
import secrets
from pathlib import Path

from .. import media
from ..db import tx
from . import core
from .core import ApiError, one, rows
from .fchannel import HID_SQL
from .fchannel_photos import CAPTION_MAX, PHOTOS_MAX, PHOTO_FRESH, PHOTO_RATIO


def directory(db_path: str) -> Path:
    return Path(db_path).resolve().parent / "media" / "forum-comments"


def save(data: bytes, root: Path, sticker: bool = False) -> dict:
    key = secrets.token_bytes(32)
    try:
        saved = media.save_sticker(data, root, key) if sticker else media.save(data, root, key, capture_time=False)
    except OSError:
        media.drop(root, [path_of(hashlib.sha256(key).hexdigest())])
        raise
    if max(saved["width"], saved["height"]) > PHOTO_RATIO * min(saved["width"], saved["height"]):
        media.drop(root, [saved["path"]])
        raise media.BadImage("photo_shape")
    return saved


def _store(con, saved, *, uid=None, mid=None) -> str:
    con.execute("""INSERT INTO fchan_comment_photos (path, user_id, comment_id, width, height, color, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)""", (saved["path"], uid, mid, saved["width"], saved["height"], saved["color"], core.now()))
    return saved["path"].split("/")[1]


def draft(con, v, saved: dict) -> dict:
    with tx(con):
        core.need_current_student(con, v)
        return {"id": _store(con, saved, uid=v.id)}


def path_of(key: str) -> str:
    return f"{key[:2]}/{key}"


def discard(con, v, key: str) -> None:
    con.execute("DELETE FROM fchan_comment_photos WHERE path = ? AND user_id = ?", (path_of(key), v.id))


def input_for(body, clean) -> tuple[list[str], str]:
    if "photos" not in body:
        return [], clean(body.get("body"))
    keys = body["photos"]
    if not isinstance(keys, list) or len(keys) > PHOTOS_MAX or any(not valid_key(k) for k in keys):
        raise ApiError("bad_input", "photos")
    if len(keys) != len(set(keys)):
        raise ApiError("bad_input", "photos")
    return keys, text_for(body.get("body"), bool(keys), clean)


def text_for(raw, photo: bool, clean) -> str:
    text = "" if photo and raw in (None, "") else clean(raw, short=photo)
    if photo and len(text.encode("utf-16-le", errors="surrogatepass")) // 2 > CAPTION_MAX:
        raise ApiError("bad_input", "long")
    return text


def valid_key(key) -> bool:
    return isinstance(key, str) and len(key) == 64 and all(c in "0123456789abcdef" for c in key)


def check_drafts(con, uid: int, pid: int, keys: list[str]) -> None:
    for key in keys:
        pic = one(con, """SELECT f.user_id, f.created_at, r.post_id, r.status, COALESCE(s.user_id, p.user_id) AS author
            FROM fchan_comment_photos f LEFT JOIN fchan_replies r ON r.id = f.reply_id
            LEFT JOIN fchan_signed s ON s.reply_id = r.id LEFT JOIN fchan_posts p ON p.id = r.post_id
            WHERE f.path = ?""", path_of(key))
        if pic and pic["author"] == uid and pic["post_id"] == pid and pic["status"] != "gone":
            raise ApiError("bad_input", "duplicate")
        if not pic or pic["user_id"] != uid or pic["created_at"] <= core.now() - PHOTO_FRESH:
            raise ApiError("bad_input", "photos")


def attach(con, rid: int, keys: list[str]) -> None:
    con.executemany("UPDATE fchan_comment_photos SET user_id = NULL, reply_id = ?, n = ? WHERE path = ?",
                    [(rid, n, path_of(key)) for n, key in enumerate(keys)])


def pictures(con, replies=(), telegram=()) -> dict:
    result: dict = {}
    for field, ids in (("reply_id", list(replies)), ("comment_id", list(telegram))):
        if not ids:
            continue
        for r in rows(con, f"SELECT * FROM fchan_comment_photos WHERE {field} IN ({','.join('?' * len(ids))}) ORDER BY n", *ids):
            key = r["path"].split("/")[1]
            url = f"/api/forum-comment-photos/{key}"
            result.setdefault((field == "comment_id", r[field]), []).append(
                {"url": url, "thumb": f"{url}?thumb=1", "w": r["width"], "h": r["height"], "blur": "", "color": r["color"]})
    return result


def has_photos(con, rid: int) -> bool:
    return one(con, "SELECT 1 FROM fchan_comment_photos WHERE reply_id = ?", rid) is not None


def readable(con, v, path: str, chat: int) -> bool:
    """The picture to whom the thread shows its comment (fchannel_replies.thread: not one removed in Telegram, nor
    from someone they blocked), its author, and the moderators."""
    free = lambda u, masked: f"({masked} OR {core.NOT_BLOCKED.format(u=u)})"  # noqa: E731
    post = free("p.user_id", "p.anon = 1 OR p.org_id IS NOT NULL")
    mod = v.role in ("admin", "moderator")
    return bool(one(con, f"""SELECT 1 FROM fchan_comment_photos f
        LEFT JOIN fchan_replies r ON r.id = f.reply_id LEFT JOIN fchan_signed s ON s.reply_id = r.id
        LEFT JOIN fchan_comments c ON c.msg_id = f.comment_id
        JOIN fchan_posts p ON p.id = COALESCE(r.post_id, c.post_id)
        WHERE f.path = ? AND (
            r.id IS NOT NULL AND r.status != 'gone' AND p.status != 'gone' AND (
                r.status = 'live' AND r.tg_msg > 0 AND p.status = 'live' AND p.tg_msg > 0
                    AND {free("s.user_id", "s.user_id IS NULL OR s.anon = 1 OR s.org_id IS NOT NULL")} AND {post}
                OR COALESCE(s.user_id, p.user_id) = ? AND p.status = 'live' AND (r.status IN ('held', 'live') OR {HID_SQL})
                OR ?
            )
            OR c.body IS NOT NULL AND p.status = 'live' AND p.tg_msg > 0 AND (
                ? AND EXISTS (SELECT 1 FROM tgc_comments t WHERE t.chat_id = ? AND t.msg_id = c.msg_id)
                OR ? AND c.gone = 0 AND c.photo_hidden = 0 AND {core.NOT_BLOCKED.format(u="c.user_id")} AND {post}
                    AND NOT EXISTS (SELECT 1 FROM tgc_comments t WHERE t.chat_id = ? AND t.msg_id = c.msg_id
                        AND t.status IN ('deleting', 'deleted', 'restored'))
            )
        )""", path, v.id, v.id, v.id, mod, mod, chat, v.student, v.id, v.id, chat))


def queue(con, mid: int, uid: int, file_id: str, chat: int, source: str | None = None) -> None:
    from .fchannel import FLOOD, PHOTO_UPLOADS, on
    from .fchannel_photos import photo_slot
    with tx(con):
        if (not one(con, """SELECT 1 FROM fchan_comments c JOIN fchan_posts p ON p.id = c.post_id
                JOIN users u ON u.id = c.user_id JOIN students s ON s.user_id = u.id
                WHERE c.msg_id = ? AND c.user_id = ? AND c.gone = 0 AND c.photo_hidden = 0 AND c.body IS NOT NULL
                AND p.status = 'live' AND u.banned_at IS NULL AND s.manual = 0
                AND c.photo_file IS NULL AND NOT EXISTS (SELECT 1 FROM fchan_comment_photos WHERE comment_id = c.msg_id)
                AND NOT EXISTS (SELECT 1 FROM tgc_comments t WHERE t.chat_id = ? AND t.msg_id = c.msg_id
                    AND t.status IN ('deleting', 'deleted', 'restored'))""", mid, uid, chat)
                or photo_slot(con, uid) > PHOTO_UPLOADS * (FLOOD if on(con, "free") else 1)):
            return
        con.execute("UPDATE fchan_comments SET photo_file = ?, photo_source = ?, photo_retry = 1 WHERE msg_id = ?", (file_id, source, mid))


def imported(con, mid: int, file_id: str, saved, chat: int) -> bool:
    with tx(con):
        if not con.execute("""UPDATE fchan_comments SET photo_file = NULL, photo_retry = -1 WHERE msg_id = ? AND photo_file = ?
            AND gone = 0 AND photo_hidden = 0 AND body IS NOT NULL
            AND EXISTS (SELECT 1 FROM fchan_posts p WHERE p.id = fchan_comments.post_id AND p.status = 'live' AND p.tg_msg > 0)
            AND EXISTS (SELECT 1 FROM users u JOIN students s ON s.user_id = u.id AND s.manual = 0
                WHERE u.id = fchan_comments.user_id AND u.banned_at IS NULL)
            AND NOT EXISTS (SELECT 1 FROM tgc_comments t WHERE t.chat_id = ? AND t.msg_id = ? AND t.status IN ('deleting', 'deleted', 'restored'))""",
                           (mid, file_id, chat, mid)).rowcount:
            return False
        _store(con, saved, mid=mid)
        return True
