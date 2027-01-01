"""The bot's background work queues: the AI translator (ai.py) and videos (video.py)."""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

from .. import video
from ..db import tx

from .core import ApiError, Viewer, one, organizes, rows


# ------------------------------------------------------------ translations (ai.py)
# The postman's translator takes one text at a time: an upcoming public event (never drafts, team-only ones or
# meetings: only what anyone may read goes to Cloudflare, as the privacy policy says), else an active club's
# description, else a public channel's mirrored post that got no translation from the channel itself (mirror.py) in
# AI_POST_WAIT. An edit clears lang (update_event, update_org, mirror.take), so the row comes back; 3 failed calls
# leave it as typed.

AI_TRIES = 3
AI_LIMITS = {"title": 80, "description": 2000}
AI_ORG_LIMITS = {"description": 600}
AI_POST_LIMITS = {"title": 120, "body": 2000}
AI_POST_WAIT = 7200       # a channel's post waits 2 h for its own translations (folded posts, its comments) before AI
AI_LIMIT = {"event": AI_LIMITS, "org": AI_ORG_LIMITS, "post": AI_POST_LIMITS, "role": {"title": 24}}


def ai_next(con) -> tuple[str, int, dict[str, str]] | None:
    """("event" | "role" | "org" | "post", id, its texts as they are now), or None."""
    e = one(con, """SELECT e.id, e.title, e.description FROM events e JOIN orgs o ON o.id = e.org_id
        WHERE e.lang IS NULL AND e.ai_tries < ? AND e.status = 'published' AND e.visibility = 'public' AND e.meeting = 0
          AND e.hidden_at IS NULL AND o.status = 'active' AND COALESCE(e.ends_at, e.starts_at) > ? ORDER BY e.updated_at DESC LIMIT 1""", AI_TRIES, core.now())
    if e:
        return "event", e["id"], {"title": e["title"], "description": e["description"]}
    r = one(con, """SELECT r.* FROM org_roles r JOIN orgs o ON o.id = r.org_id WHERE r.ai_wait = 1 AND r.ai_tries < ? AND r.fixed = 0
        AND r.src IS NOT NULL AND o.status = 'active' ORDER BY r.id DESC LIMIT 1""", AI_TRIES)
    if r:  # a club role's title, typed once (teams.save_role)
        return "role", r["id"], {"title": r[SLOT[r["src"]]] or r["name"]}
    o = one(con, "SELECT id, description FROM orgs WHERE lang IS NULL AND ai_tries < ? AND status = 'active' AND trim(description) != '' ORDER BY id DESC LIMIT 1", AI_TRIES)
    if o:
        return "org", o["id"], {"description": o["description"]}
    p = one(con, """SELECT p.id, p.title, p.body FROM posts p JOIN orgs o ON o.id = p.org_id WHERE p.tg_url IS NOT NULL AND p.lang IS NULL
        AND p.tr_by IS NULL AND p.ai_tries < ? AND p.hidden_at IS NULL AND o.status = 'active' AND p.created_at BETWEEN ? AND ?
        ORDER BY p.created_at DESC LIMIT 1""", AI_TRIES, core.now() - 7 * 86400, core.now() - AI_POST_WAIT)
    return ("post", p["id"], {"title": p["title"], "body": p["body"]}) if p else None


def ai_save(con, kind: str, rid: int, was: dict[str, str], src: str, tr: dict[str, dict[str, str]]) -> None:
    """The translations, unless the text was edited meanwhile (then the edit's own turn comes)."""
    with tx(con):
        if kind == "event":
            n = con.execute("UPDATE events SET i18n = ?, lang = ? WHERE id = ? AND title = ? AND description = ? AND lang IS NULL",
                        (json.dumps({k: {"title": x.get("title", was["title"]), "description": x.get("description", "")} for k, x in tr.items()}, ensure_ascii=False),
                         src, rid, was["title"], was["description"])).rowcount
            if not n:
                return
        elif kind == "role":  # unless retyped meanwhile; a correction by hand stays; a Russian title another role has: not that one
            r = one(con, "SELECT * FROM org_roles WHERE id = ? AND ai_wait = 1", rid)
            if not r or not r["src"] or (r[SLOT[r["src"]]] or r["name"]) != was["title"]:
                if r:  # a try counted: a row that never matches can't hold the queue
                    con.execute("UPDATE org_roles SET ai_tries = ai_tries + 1 WHERE id = ?", (rid,))
                return
            hand = set(r["hand"].split(",")) | {r["src"]}  # the row's own language, whatever the letters said (`src`)
            for k, x in tr.items():
                if k not in hand:
                    try:
                        con.execute(f"UPDATE org_roles SET {SLOT[k]} = ? WHERE id = ?", (x["title"], rid))
                    except sqlite3.IntegrityError:
                        pass
            con.execute("UPDATE org_roles SET ai_wait = 0 WHERE id = ?", (rid,))
        elif kind == "post":  # unless the channel's own translations came meanwhile
            if not con.execute("UPDATE posts SET i18n = ?, lang = ?, tr_by = 'ai' WHERE id = ? AND title = ? AND body = ? AND tr_by IS NULL",
                               (json.dumps({k: {"title": x.get("title", was["title"]), "body": x.get("body", "")} for k, x in tr.items()}, ensure_ascii=False),
                                src, rid, was["title"], was["body"])).rowcount:
                return
        else:
            o = one(con, "SELECT i18n FROM orgs WHERE id = ? AND description = ? AND lang IS NULL", rid, was["description"])
            if not o:
                return
            have = json.loads(o["i18n"]) if o["i18n"] else {}
            have = {k: {a: b for a, b in x.items() if a != "description"} for k, x in have.items()}  # a name or a school's abbr stays
            for k, x in tr.items():
                have.setdefault(k, {})["description"] = x["description"]
            con.execute("UPDATE orgs SET i18n = ?, lang = ? WHERE id = ?", (json.dumps({k: x for k, x in have.items() if x}, ensure_ascii=False), src, rid))
        _ai_note(con, done=True)


def ai_failed(con, kind: str, rid: int, why: str) -> None:
    with tx(con):
        con.execute(f"UPDATE {({'event': 'events', 'post': 'posts', 'role': 'org_roles'}).get(kind, 'orgs')} SET ai_tries = ai_tries + 1 WHERE id = ?", (rid,))  # a table from the three above
        _ai_note(con, error=f"{kind} {rid}: {why}"[:200])


def _ai_note(con, done: bool = False, error: str | None = None, on: bool | None = None) -> None:
    """What the admin panel shows (admin_stats): on or off, translated today (UTC, Cloudflare's day), the last error."""
    day = time.strftime("%Y-%m-%d", time.gmtime())
    if done:
        n = one(con, "SELECT value FROM meta WHERE key = 'ai:done'")
        count = int(n[0].split()[1]) + 1 if n and n[0].startswith(day) else 1
        con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('ai:done', ?)", (f"{day} {count}",))
    if error is not None:
        con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('ai:error', ?)", (f"{day} {error}",))
    if on is not None:
        con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('ai:on', ?)", ("1" if on else "0",))


def ai_note(con, error: str | None = None, on: bool | None = None) -> None:
    with tx(con):
        _ai_note(con, error=error, on=on)


def ai_state(con) -> dict:
    meta = dict(rows(con, "SELECT key, value FROM meta WHERE key LIKE 'ai:%'"))
    day = time.strftime("%Y-%m-%d", time.gmtime())
    done = meta.get("ai:done", "")
    return {"on": meta.get("ai:on") == "1", "today": int(done.split()[1]) if done.startswith(day) else 0, "error": meta.get("ai:error")}




# ------------------------------------------------------------ videos (video.py)

def video_shape(x: sqlite3.Row) -> dict:
    """types.ts Video: the poster is a photo named like the video."""
    ready = x["status"] == "ready"
    return {"id": x["id"], "status": x["status"], "url": f"media/{x['path']}.mp4" if ready else None, "duration": x["duration"],
            "poster": {"url": f"media/{x['path']}.webp", "thumb": f"media/{x['path']}.t.webp", "w": x["width"], "h": x["height"],
                       "blur": "", "color": x["color"]} if ready else None, "error": x["error"]}


UNUSED_VIDEOS = 4  # a person's ready clips on no event kept for an unsaved editor (as account.settings.UNUSED_COVERS)
VIDEO_IDLE = 1800  # no piece for this long: given up (a dropped line, the editor closed); an 8 MB piece on a slow line takes minutes


def new_video(con, v: Viewer, size, wide: object = False, uploads: Path | None = None) -> dict:
    """An upload starts (Head+, as a cover): its size is said up front, the pieces follow (PUT, app.py). `wide`: for the
    sheet's background, compressed for it. `uploads`: where the pieces land; my own uploads idle there past VIDEO_IDLE
    fail and their files go, so two given up on a bad network don't hold the cap below until the daily sweep."""
    if not organizes(con, v):
        raise ApiError("forbidden")
    if not isinstance(size, int) or isinstance(size, bool) or not 0 < size <= video.MAX_BYTES:
        raise ApiError("bad_input", "too_big")
    # unfinished ones wait for the daily sweep: without a cap, uploads could fill the disk the database lives on
    with tx(con):
        core.upload_attempt(con, v, "video")  # completed and failed encodes also spend a slot
        if uploads is not None:
            _give_up(con, uploads, v.id)
        if one(con, "SELECT COUNT(*) FROM videos WHERE owner_id = ? AND status IN ('uploading', 'queued', 'working')", v.id)[0] >= 2:
            raise ApiError("rate_limited")
        # clips made and put on no event: the newest few wait for the editor's Save, the rest would only fill the disk
        retire_videos(con, *(r[0] for r in rows(con, f"""SELECT id FROM videos WHERE owner_id = ? AND status = 'ready' AND id NOT IN {_ON_EVENT}
            ORDER BY id DESC LIMIT -1 OFFSET ?""", v.id, UNUSED_VIDEOS)))
        # an id never used: the upload's file is uploads/<id>, and a swept newest row's leftover file or stale editor tab
        # would otherwise land on the next upload
        vid = core.next_id(con, "videos")
        con.execute("INSERT INTO videos (id, owner_id, status, size, created_at, wide) VALUES (?, ?, 'uploading', ?, ?, ?)",
                    (vid, v.id, size, core.now(), int(wide is True)))
    return {"id": vid, "at": 0}


def my_video(con, v: Viewer, vid: int) -> sqlite3.Row:
    x = one(con, "SELECT * FROM videos WHERE id = ? AND owner_id = ?", vid, v.id)
    if not x:
        raise ApiError("not_found")
    return x


def _uploading_video(con, v: Viewer, vid: int) -> sqlite3.Row:
    x = my_video(con, v, vid)
    v = core.viewer_of(con, v.id)
    # The creator can start a video from Admin. The app sends the club header only on creation.
    if not organizes(con, v) and not _owner(con, v):
        raise ApiError("forbidden")
    if x["status"] != "uploading":
        raise ApiError("conflict")
    return x


def video_offset(con, v: Viewer, vid: int, path: Path) -> tuple[int, int]:
    """Read the committed offset before a retry can stream the same piece again."""
    with tx(con):
        x = _uploading_video(con, v, vid)
        return (path.stat().st_size if path.is_file() else 0), x["size"]


def video_part(con, v: Viewer, vid: int, path: Path, at: int, data: bytes) -> dict:
    """Only the append holds the write lock. A simultaneous retry learns the committed offset."""
    with tx(con):
        x = _uploading_video(con, v, vid)
        path.parent.mkdir(exist_ok=True)
        with path.open("ab") as out:
            have = out.tell()
            if have != at:
                return {"at": have}
            if have + len(data) > x["size"] or len(data) > 2 * video.PIECE:
                raise ApiError("bad_input", "too_big")
            out.write(data)
        return {"at": have + len(data)}


def video_uploaded(con, v: Viewer, vid: int, path: Path) -> dict:
    """Check the final file size under the same write lock as each append."""
    with tx(con):
        x = _uploading_video(con, v, vid)
        if not path.is_file() or path.stat().st_size != x["size"]:
            raise ApiError("conflict")
        con.execute("UPDATE videos SET status = 'queued' WHERE id = ?", (vid,))
        return video_shape(my_video(con, v, vid))


def next_video(con) -> sqlite3.Row | None:
    with tx(con):
        x = one(con, "SELECT * FROM videos WHERE status = 'queued' ORDER BY id LIMIT 1")
        if x:
            con.execute("UPDATE videos SET status = 'working' WHERE id = ?", (x["id"],))
    return x


def video_done(con, vid: int, out: dict | None, error: str | None = None) -> None:
    if out:
        con.execute("""UPDATE videos SET status = 'ready', path = ?, width = ?, height = ?, duration = ?, bytes = ?, color = ?
            WHERE id = ?""", (out["path"], out["width"], out["height"], out["duration"], out["bytes"], out["color"], vid))
    else:
        con.execute("UPDATE videos SET status = 'failed', error = ? WHERE id = ?", (error, vid))
    core._SHARED.clear()  # a card shows its video once ready: here at once (other workers: core.SHARED_TTL)


_ON_EVENT = """(SELECT video_id FROM events WHERE video_id IS NOT NULL
                           UNION SELECT wide_video_id FROM events WHERE wide_video_id IS NOT NULL)"""


def retire_videos(con, *vids: int | None) -> None:
    """Ready videos no event holds any more: the rows go now, the files with the bot's next round (as settings.retire).
    One still on its way waits for stale_videos. Inside the caller's tx."""
    for vid in filter(None, set(vids)):
        r = one(con, f"DELETE FROM videos WHERE id = ? AND status = 'ready' AND id NOT IN {_ON_EVENT} RETURNING path", vid)
        if r and r["path"]:  # the same clip on another row: drain_deleted_files keeps its files
            con.execute("INSERT OR IGNORE INTO meta (key, value) VALUES (?, '1')", (f"del-file:media:{r['path']}",))


def _give_up(con, uploads: Path, uid: int | None = None) -> None:
    """Uploads with no piece for VIDEO_IDLE (one person's, or everyone's) fail, and the phone's own file goes."""
    for r in rows(con, "SELECT id, created_at FROM videos WHERE status = 'uploading' AND (?1 IS NULL OR owner_id = ?1)", uid):
        f = uploads / str(r["id"])
        if max(r["created_at"], int(f.stat().st_mtime) if f.is_file() else 0) < core.now() - VIDEO_IDLE:
            con.execute("UPDATE videos SET status = 'failed', error = 'abandoned' WHERE id = ?", (r["id"],))
            f.unlink(missing_ok=True)


def stale_videos(con, uploads: Path | None = None) -> list[tuple[int, str | None]]:
    """Videos no event holds a day after their upload (never saved, or taken off before they were ready): their
    rows go; the caller deletes the files. (id, path). uploads: where the pieces land, the idle ones given up."""
    with tx(con):
        if uploads is not None:
            _give_up(con, uploads)
        old = rows(con, f"SELECT id, path FROM videos WHERE created_at < ? AND status != 'working' AND id NOT IN {_ON_EVENT}", core.now() - 86400)
        con.executemany("DELETE FROM videos WHERE id = ?", [(r["id"],) for r in old])
        # files are named by their content: the same clip kept by another row keeps its files
        return [(r["id"], None if r["path"] and one(con, "SELECT 1 FROM videos WHERE path = ?", r["path"]) else r["path"]) for r in old]


def _video(con, v: Viewer, body: dict, keep: int | None, key: str = "videoId") -> int | None:
    """The editor's videoId (wideVideoId: the sheet's background), like coverId: absent keeps, null takes it off, an id
    must be my own upload for that slot that didn't fail."""
    if key not in body:
        return keep
    vid = body[key]
    if vid is None:
        return None
    if type(vid) is not int or not 0 < vid < 2**63:
        raise ApiError("bad_input")
    x = one(con, "SELECT id FROM videos WHERE id = ? AND owner_id = ? AND status != 'failed' AND wide = ?",
            vid, v.id, int(key == "wideVideoId"))
    if not x:
        raise ApiError("bad_input")
    return x["id"]


# the other domains', imported last: they import this one too, and each needs the other's names only
# when a function runs
from . import core  # noqa: E402
from .teams import SLOT  # noqa: E402
from .oversight import _owner  # noqa: E402
