"""The semester recap: a student's own facts, counted when they ask and kept nowhere, and counts over the whole campus
to fill a short story. The classes' part is counted on the phone from the week it already holds (web lib/recap.ts).
Grades, attendance of classes, anonymous posts and other people's names never come into it.
`admin recap on|staff|off` opens it; off by default."""
from __future__ import annotations

import io
import re
import secrets
import threading
import time
from pathlib import Path

from .. import db, media
from . import core, profiles
from .core import Viewer, one

SWITCH = "recap"            # its meta key: "on" everyone, "staff" the admins and moderators, no row: off
CROWD = 30                  # a campus count goes out only with at least this many people behind it
DAYS = 30                   # what `visits` keeps
SIZE = (1080, 1920)
PICTURE_BYTES = 6 * 1024 * 1024
PICTURE_KEPT = 1 << 20      # and as we keep it: a real one is about 250 KB, a photo or noise far more
FULL = 500                  # pictures at once, everyone's: half a gigabyte at the very most
KEEP = 600                  # a shared picture's life, seconds: Telegram takes it at once (the phone reuses it for half of that: recapShare.ts)
NAME = re.compile(r"[\w-]{32}", re.ASCII)


def on(con, v: Viewer) -> bool:
    row = one(con, "SELECT value FROM meta WHERE key = ?", SWITCH)
    return (bool(row) and (row[0] == "on" or v.role in ("admin", "moderator"))
            # not in the week before my account goes: so no picture of mine (KEEP) outlives it
            and not one(con, "SELECT 1 FROM users WHERE id = ? AND delete_at IS NOT NULL", v.id))


# shortcut: all the app has, not the semester's dates: the app opened this autumn, so they are the same; bound them by the term next time
def mine(con, v: Viewer, forum: bool) -> dict:
    """My own facts; what I have none of is left out, never a zero."""
    if not v.student:
        return {}
    count = lambda sql, *a: one(con, sql, *a)[0]  # noqa: E731
    games = one(con, """SELECT COUNT(*), COALESCE(SUM(result = CASE WHEN white_id = ?1 THEN 'w' ELSE 'b' END), 0) FROM chess_games
        WHERE ?1 IN (white_id, black_id) AND result IN ('w', 'b', 'draw')""", v.id)
    facts = {
        "no": count("SELECT card_no FROM users WHERE id = ?", v.id),  # the order of the first KBTU sign-in (profiles.card_no)
        "clubs": count("SELECT COUNT(*) FROM org_members m JOIN orgs o ON o.id = m.org_id WHERE m.user_id = ? AND o.kind = 'club' AND o.status = 'active'", v.id),
        "events": len(profiles.attended(con, v.id)),
        "friends": len(core.friend_ids(con, v.id)),
        "days": count("SELECT COUNT(*) FROM visits WHERE user_id = ? AND day > ?", v.id, core.day_of(core.now()) - DAYS),
        "chess": games[0],
        "chessWins": games[1],
        "posts": count("SELECT COUNT(*) FROM fchan_posts WHERE user_id = ? AND anon = 0 AND org_id IS NULL AND status = 'live' AND tg_msg > 0", v.id) if forum else 0,
    }
    return {k: n for k, n in facts.items() if n}


# each: the count, then how many different people are behind it
_CAMPUS = {
    "students": f"""SELECT COUNT(*), COUNT(*) FROM students s JOIN users u ON u.id = s.user_id
        WHERE s.manual = 0 AND u.banned_at IS NULL AND NOT {core.staff_sql()}""",
    "friendships": "SELECT (SELECT COUNT(*) FROM friendships), (SELECT COUNT(*) FROM (SELECT a FROM friendships UNION SELECT b FROM friendships))",
    "events": """SELECT COUNT(DISTINCT r.event_id), COUNT(DISTINCT r.user_id) FROM registrations r JOIN events e ON e.id = r.event_id
        WHERE r.checked_in_at IS NOT NULL AND e.status = 'published' AND e.visibility = 'public'""",
    "checkins": """SELECT COUNT(*), COUNT(DISTINCT r.user_id) FROM registrations r JOIN events e ON e.id = r.event_id
        WHERE r.checked_in_at IS NOT NULL AND e.status = 'published' AND e.visibility = 'public'""",
    "memberships": """SELECT COUNT(*), COUNT(DISTINCT m.user_id) FROM org_members m JOIN orgs o ON o.id = m.org_id
        WHERE o.kind = 'club' AND o.status = 'active'""",
    "posts": "SELECT COUNT(*), COUNT(DISTINCT user_id) FROM fchan_posts WHERE anon = 0 AND org_id IS NULL AND status = 'live' AND tg_msg > 0 AND topic IS NOT 'team'",
}
_COUNTED: dict = {}  # forum -> (until, the counts): the same for everyone, so read once in five minutes per worker
_COUNTED_LOCK = threading.Lock()


def campus(con, forum: bool) -> dict:
    with _COUNTED_LOCK:  # one count at a time: the others wait for its answer
        until, out = _COUNTED.get(forum, (0, {}))
        if until > time.monotonic():
            return out
        out = {}
        for key, sql in _CAMPUS.items():
            n, people = one(con, sql)
            if people >= CROWD and (forum or key != "posts"):
                out[key] = n
        _COUNTED[forum] = time.monotonic() + 300, out
        return out


# ---- the picture on its way into a Telegram story, which takes only a public address: a random name nobody can guess,
# re-encoded (so nothing rides in it but what is seen), tied to no account, gone after KEEP

def keep_picture(data: bytes, root: Path) -> str:
    im = media.decode(data)
    if im.size != SIZE:
        raise media.BadImage("size")
    im.info.clear()
    out = io.BytesIO()
    im.save(out, "JPEG", quality=90)
    if out.tell() > PICTURE_KEPT:
        raise media.BadImage("size")
    root.mkdir(exist_ok=True)
    if sum(1 for _ in root.glob("*.jpg")) >= FULL or not db.room(root):
        raise core.ApiError("unavailable")
    name = secrets.token_urlsafe(24)
    (root / f"{name}.jpg").write_bytes(out.getvalue())
    return name


def _fresh(f: Path) -> bool:
    try:
        return f.stat().st_mtime > time.time() - KEEP
    except FileNotFoundError:
        return False


def picture(root: Path, name: str) -> Path | None:
    f = root / f"{name}.jpg"
    return f if NAME.fullmatch(name) and _fresh(f) else None


def sweep(root: Path) -> None:
    for f in root.glob("*.jpg"):
        if not _fresh(f):
            f.unlink(missing_ok=True)

