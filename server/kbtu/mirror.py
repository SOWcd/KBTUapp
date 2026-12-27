"""An org's Telegram channels in its news: what the userbot (userbot.py) saw,
written as the org's posts. Here only the database: the Telegram side hands over messages (Msg), so the rules
are tested without Telegram.

Sources include public channels in the org's stored socials and its main public channel in Studio. The Studio channel
needs its switch on (chats.main, chats.mirror) and our bot an admin there (or an admin's say-so: chats.mirror = 2).
The userbot joins a source and leaves it when unlinked. A post is a channel post (an album is one post): its text as typed (the
first line the title), its photo copied, a video or a file only as a link to the post; edits follow, a deletion takes
it down and wipes its text and photo; Telegram's views and reaction counts show instead of ours, and comments stay in Telegram. Nobody is notified
of a mirrored post. Nothing but the channel's own posts is kept.

A club that announces in a forum group instead (no channel, an "Announcements" topic) picks that group and topic in
Studio (chats.news_topic; it then replaces the main channel). Our bot must be in the group (tg_chat_id says which one it
is); the userbot joins it by its link (or was added by hand: then it never leaves it, stay) and lists its topics for the
picker. Only that topic's top-level posts by the group's admins (or sent as the group) are taken, like a channel's
posts; every other message (other topics, General, members, replies) is dropped unread."""
from __future__ import annotations

import html
import json
import re
import time

import httpx

from .logic import ApiError, now, one, rows
from .logic.core import per_minute
from .mirror_join import (_MIRRORED, failed, failed_are, groups, groups_to_join, has_channel,  # noqa: F401
                          invite, joined, last, left, seen, social_username, socials, source, stays, tid, to_join, to_leave,
                          topic, topics, unpick, username, wanted)
from .mirror_post import (BODY, COMMENT_DAYS, COUNT_DAYS, FIRST_DAYS, FIRST_TAKE, FOLD_GAP, PIC_GAP, TITLE,  # noqa: F401
                          Entity, Msg, _photo, _split, comments, gone, legacy_album_siblings, needs_photo, take,
                          to_comment)


def alive(con) -> None:
    """The userbot's heartbeat (each sign-in, each finished sweep): chores.userbot_round tells the owner when it stops."""
    con.execute("INSERT INTO meta (key, value) VALUES ('userbot_ok', ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value", (str(now()),))


def recent(con, channel: int) -> list[int]:
    """The messages of the channel's posts of the last week, still up: their counts are refreshed now and then (and
    one gone missing meanwhile was deleted)."""
    return [r[0] for r in rows(con, """SELECT m.msg_id FROM tg_post_msgs m JOIN posts p ON p.id = m.post_id
        WHERE m.channel = ? AND p.hidden_at IS NULL AND p.created_at > ? ORDER BY m.msg_id""", channel, now() - COUNT_DAYS * 86400)]


def shape(p) -> dict | None:
    """What a mirrored post shows instead of our reactions and comments (types.ts Post.tg); None for an app post."""
    if not p["tg_url"]:
        return None
    return {"url": p["tg_url"], "views": p["tg_views"], "reactions": json.loads(p["tg_reactions"]) if p["tg_reactions"] else [], "media": p["tg_media"]}


def i18n(p) -> dict | None:
    """A post's other languages for the app (api/client.ts localize: title and body), official or our AI's."""
    return {k: {"title": x.get("title", ""), "body": x.get("body", ""), **{f: x[f] for f in ("titleFmt", "fmt") if f in x}}
            for k, x in json.loads(p["i18n"]).items()} if p["i18n"] else None


# Read the public embed page (t.me/<channel>/<id>?embed=1) for the CDN URL so the app can play the video inline.
# The address is built from our own row, never the
# client's; what comes back must be a CDN file, or it's not_found and the app frames Telegram's widget instead (a long
# video's embed has no file either). The file's token expires: resolved on a tap, kept a few minutes, never stored.
_POST = re.compile(r"https://t\.me/([A-Za-z0-9_]{4,32})/(\d{1,12})")
_CDN = re.compile(r"https://[a-z0-9-]+\.(?:telesco\.pe|cdn-telegram\.org)/file/[^\s\"'<>()\\]+")
_SRC = re.compile(r"<video\b[^>]*?\bsrc=\"([^\"]+)\"")
_THUMB = re.compile(r"tgme_widget_message_video_thumb\"[^>]*?background-image:url\('([^']+)'\)")
VIDEO_TTL, VIDEO_PER_MIN, PAGE_MAX = 300, 20, 256 * 1024
# ponytail: per-worker memory (each uvicorn worker resolves on its own, a per-user limit is per worker); fine at our
# size, a shared table if it ever matters
_videos: dict[str, tuple[float, dict]] = {}
_asks: dict[int, list[float]] = {}


def video_page(tg_url: str | None) -> str | None:
    """The embed page of a mirrored post's own t.me address; None for anything else."""
    m = _POST.fullmatch(tg_url or "")
    return m and f"https://t.me/{m[1]}/{m[2]}?embed=1"


def parse_video(page: str) -> dict | None:
    """The first video's file and its poster on an embed page; None when it has no CDN file."""
    m = _SRC.search(page)
    src = html.unescape(m[1]) if m else ""
    if not _CDN.fullmatch(src):
        return None
    t = _THUMB.search(page)
    poster = html.unescape(t[1]) if t else None
    return {"src": src, "poster": poster if poster and _CDN.fullmatch(poster) else None}


def _video_url(con, pid: int) -> str | None:
    p = one(con, """SELECT p.tg_url FROM posts p JOIN orgs o ON o.id = p.org_id
        WHERE p.id = ? AND p.tg_media = 'video' AND p.hidden_at IS NULL AND o.status != 'hidden'""", pid)
    return video_page(p[0]) if p else None


async def video(con, uid: int, pid: int, http: httpx.AsyncClient) -> dict:
    """A visible mirrored video's playable file and poster."""
    url = _video_url(con, pid)
    if not url:
        raise ApiError("not_found")
    t = time.monotonic()
    if (hit := _videos.get(url)) and hit[0] > t:
        return hit[1]
    per_minute(_asks, uid, VIDEO_PER_MIN, t)
    try:
        async with http.stream("GET", url, follow_redirects=False) as r:
            page = b""
            async for chunk in r.aiter_bytes():
                page += chunk
                if len(page) > PAGE_MAX:
                    break
            ok = r.status_code == 200
    except httpx.HTTPError:
        ok = False
    found = parse_video(page.decode("utf-8", "replace")) if ok else None
    if not found or _video_url(con, pid) != url:
        raise ApiError("not_found")
    if len(_videos) > 500:
        _videos.clear()  # stale tokens only; the next taps fetch again
    _videos[url] = (t + VIDEO_TTL, found)
    return found
