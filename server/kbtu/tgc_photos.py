"""Download Telegram comment photos once, outside the discussion gate."""
from __future__ import annotations

import asyncio
import hashlib
import logging
import re

import httpx

from . import db, media
from .logic import now, one, rows
from .logic import fchannel_comment_photos as pictures

log = logging.getLogger("kbtu.tgc")
FILE_ID = re.compile(r"[A-Za-z0-9_-]{1,512}")
FILE_PATH = re.compile(r"(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+\.[A-Za-z0-9]+")
BATCH = 8
HISTORY_DAYS = 3


def file_id(msg: dict) -> tuple[str, str] | None:
    for size in reversed(msg.get("photo") or []):
        fid = size.get("file_id", "")
        if FILE_ID.fullmatch(fid) and (size.get("file_size") or 0) <= media.MAX_BYTES:
            source = size.get("file_unique_id") or fid
            return fid, hashlib.sha256(source.encode()).hexdigest()
    return None


async def download(cfg, http, fid: str) -> bytes:
    base = "https://api.telegram.org"
    async with asyncio.timeout(45):
        info = await http.get(f"{base}/bot{cfg.bot_token}/getFile", params={"file_id": fid}, follow_redirects=False)
        if info.status_code == 400:
            raise media.BadImage("file unavailable")
        info.raise_for_status()
        result = info.json().get("result") or {}
        path = result.get("file_path", "")
        if not isinstance(path, str) or not FILE_PATH.fullmatch(path) or (result.get("file_size") or 0) > media.MAX_BYTES:
            raise media.BadImage("file unavailable")
        async with http.stream("GET", f"{base}/file/bot{cfg.bot_token}/{path}", follow_redirects=False) as response:
            response.raise_for_status()
            data = bytearray()
            async for chunk in response.aiter_bytes():
                if len(data) + len(chunk) > media.MAX_BYTES:
                    raise media.BadImage("file too large")
                data.extend(chunk)
            return bytes(data)


async def run(cfg, http) -> None:
    con = db.connect(cfg.db_path)
    try:
        root = pictures.directory(cfg.db_path)
        for mid, fid in rows(con, """SELECT msg_id, photo_file FROM fchan_comments
            WHERE photo_file IS NOT NULL AND photo_file != ':history' AND photo_retry <= ? ORDER BY photo_retry, at LIMIT ?""", now(), BATCH):
            try:
                data = await download(cfg, http, fid)
                saved = await asyncio.to_thread(pictures.save, data, root)
                try:
                    kept = pictures.imported(con, mid, fid, saved, cfg.tgc_chat)
                except BaseException:
                    media.drop(root, [saved["path"]])
                    raise
                if not kept:
                    media.drop(root, [saved["path"]])
                    _done(con, mid, fid)
            except media.BadImage:
                _done(con, mid, fid)
            except (httpx.HTTPError, TimeoutError, ValueError):
                con.execute("UPDATE fchan_comments SET photo_retry = ? WHERE msg_id = ? AND photo_file = ?",
                            (now() + 300, mid, fid))
        await _history(cfg, con, root)
    except Exception as exc:  # never log Telegram's file id, token, or source path
        log.warning("forum comment photos: %s", type(exc).__name__)
    finally:
        con.close()


def _done(con, mid: int, fid: str) -> None:
    con.execute("UPDATE fchan_comments SET photo_file = NULL, photo_retry = -1 WHERE msg_id = ? AND photo_file = ?", (mid, fid))


async def _history(cfg, con, directory) -> None:
    if not cfg.tg_api_id.isdigit() or not cfg.tg_api_hash:
        return
    # Only ask for exact message IDs already admitted by the gate before this migration.
    # The lookback stays bounded by the migration time so later traffic cannot enter this scan.
    con.execute("UPDATE fchan_comments SET photo_file = NULL, photo_retry = 0 WHERE photo_file = ':history'")
    cutoff = one(con, "SELECT value FROM meta WHERE key = 'fch_photo_history'")[0]
    candidates = rows(con, """SELECT c.msg_id, c.user_id, u.tg_id FROM fchan_comments c JOIN users u ON u.id = c.user_id
        WHERE c.at BETWEEN ? AND ? AND c.gone = 0 AND c.body IS NOT NULL AND c.photo_retry = 0
            AND c.photo_file IS NULL AND u.banned_at IS NULL ORDER BY c.at DESC LIMIT ?""", int(cutoff) - HISTORY_DAYS * 86400, cutoff, BATCH)
    if not candidates:
        return
    from . import mtbot
    ids = {r["msg_id"]: (r["user_id"], r["tg_id"]) for r in candidates}
    from .logic.tgcomments import post_of
    root = one(con, """SELECT m.value FROM fchan_posts p JOIN meta m ON m.key = 'fchcopy:' || p.tg_msg
        WHERE p.status = 'live' AND p.tg_msg > 0 ORDER BY p.id DESC LIMIT 1""")
    post = post_of(con, int(root[0])) if root else None
    photos = await mtbot.comment_photos(cfg, ids, post[0] if post else None, media.MAX_BYTES)
    if photos is None:
        return
    for mid, (uid, _) in ids.items():
        con.execute("UPDATE fchan_comments SET photo_retry = -1 WHERE msg_id = ? AND photo_retry = 0", (mid,))
        if mid not in photos:
            continue
        # Reserve the same upload allowance and recheck visibility before any historical copy is written.
        marker = ":history"
        pictures.queue(con, mid, uid, marker, cfg.tgc_chat)
        if not one(con, "SELECT 1 FROM fchan_comments WHERE msg_id = ? AND photo_file = ?", mid, marker):
            continue
        try:
            saved = await asyncio.to_thread(pictures.save, photos[mid], directory)
        except media.BadImage:
            _done(con, mid, marker)
            continue
        try:
            kept = pictures.imported(con, mid, marker, saved, cfg.tgc_chat)
        except BaseException:
            media.drop(directory, [saved["path"]])
            raise
        if not kept:
            media.drop(directory, [saved["path"]])
            _done(con, mid, marker)
