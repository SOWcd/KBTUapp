"""Pictures and videos kept on disk but no longer anyone's to see: what a moderator, reports or the AI took out and an
Undo may still bring back (a take-down's 30 days, an admin's deleted event's day, a club the admin hid). /media answers 404 for them
(routes/pages.py) unless the address carries lend's signature, which only the answers to who may still see the thing
have: a moderator's queue, the author's own post, the club's hidden event. What leaves goes out of the CDN too: the
triggers of migration 353 queue its paths, chores.purge_cdn asks Cloudflare."""
from __future__ import annotations

import hmac

from .. import media
from . import core


def held(con, rel: str) -> bool:
    return bool(core.one(con, _HELD, rel)) and not core.one(con, _SHOWN, rel)


def bare(path: str) -> str:
    """The path a picture's files share (media.EXTS), its signature's subject."""
    return next((path[:-len(x)] for x in sorted(media.EXTS, key=len, reverse=True) if path.endswith(x)), path)


def _sig(rel: str, day: int) -> str:
    return hmac.digest(media.KEY, f"held:{day}:{rel}".encode(), "sha256").hex()[:32]


def lend(x):
    """An answer with its media addresses signed, good today and tomorrow."""
    if isinstance(x, dict):
        return {k: lend(y) if isinstance(y, (dict, list)) or k in ("url", "thumb", "logo", "photo") else y for k, y in x.items()}
    if isinstance(x, list):
        return [lend(y) for y in x]
    return f"{x}?k={_sig(bare(x[6:]), core.now() // 86400)}" if isinstance(x, str) and x.startswith("media/") and "?" not in x else x


def lent(rel: str, k: str) -> bool:
    day = core.now() // 86400
    return any(hmac.compare_digest(k.encode(), _sig(rel, d).encode()) for d in (day, day - 1))


# last, as every domain here: evextras needs other modules that may be importing this one
from .evextras import PHOTO_SHOWN  # noqa: E402

_UP = PHOTO_SHOWN.replace("?", "0")  # not out by three people's reports, whoever looks
_ON = "(e.cover_file_id = f.id OR EXISTS (SELECT 1 FROM event_slides WHERE event_id = e.id AND file_id = f.id) OR EXISTS (SELECT 1 FROM event_covers WHERE event_id = e.id AND file_id = f.id))"
_FILE = "f.path = ?1 AND f.kind != 'receipt'"

_CLUB = "(SELECT id FROM orgs WHERE status = 'hidden')"  # a club the admin hid: its events and posts went with it
_OUT = f"(SELECT id FROM events WHERE hidden_at IS NOT NULL UNION SELECT id FROM events WHERE org_id IN {_CLUB})"

# every branch starts from the path or from the few hidden rows (partial indexes): it runs for each picture the CDN hasn't
_HELD = f"""SELECT 1 FROM takedowns t JOIN files f ON f.id = t.file_id WHERE {_FILE}
    UNION ALL SELECT 1 FROM files f JOIN posts p ON p.photo_file_id = f.id WHERE {_FILE} AND (p.hidden_at IS NOT NULL OR p.org_id IN {_CLUB})
    UNION ALL SELECT 1 FROM files f JOIN event_photos a ON a.file_id = f.id WHERE {_FILE} AND a.event_id IN {_OUT}
    UNION ALL SELECT 1 FROM files f WHERE {_FILE} AND f.kind = 'event_photo' AND NOT ({_UP})
    UNION ALL SELECT 1 FROM files f JOIN events e ON e.id IN {_OUT} AND {_ON} WHERE {_FILE}
    UNION ALL SELECT 1 FROM events e JOIN videos x ON x.id IN (e.video_id, e.wide_video_id) WHERE e.id IN {_OUT} AND x.path = ?1
    UNION ALL SELECT 1 FROM event_docs d WHERE d.event_id IN {_OUT} AND instr(d.pages, ?1)
    UNION ALL SELECT 1 FROM fchan_posts p JOIN fchan_photos x ON x.post_id = p.id WHERE p.status = 'hidden' AND x.path = ?1 LIMIT 1"""

# the same picture still up somewhere else (names are by content): it stays
_SHOWN = f"""SELECT 1 FROM files f WHERE {_FILE} AND (EXISTS (SELECT 1 FROM users WHERE avatar_file_id = f.id)
        OR EXISTS (SELECT 1 FROM orgs WHERE logo_file_id = f.id) OR EXISTS (SELECT 1 FROM outside_events WHERE cover_file_id = f.id)
        OR EXISTS (SELECT 1 FROM posts WHERE photo_file_id = f.id AND hidden_at IS NULL AND org_id NOT IN {_CLUB})
        OR EXISTS (SELECT 1 FROM events e WHERE e.id NOT IN {_OUT} AND {_ON})
        OR {_UP} AND (EXISTS (SELECT 1 FROM event_photos WHERE file_id = f.id AND event_id NOT IN {_OUT})
            OR EXISTS (SELECT 1 FROM gallery_photos WHERE file_id = f.id AND event_id IS NULL)))
    UNION ALL SELECT 1 FROM chats WHERE photo = ?1 UNION ALL SELECT 1 FROM users WHERE tg_photo_path = ?1
    UNION ALL SELECT 1 FROM events e JOIN videos x ON x.id IN (e.video_id, e.wide_video_id) WHERE e.id NOT IN {_OUT} AND x.path = ?1 LIMIT 1"""
