"""A club's TikTok profile in its news, by itself, like its YouTube channel (youtube.py): a profile among the club's links
(orgs.links, tiktok.com/@handle) is read hourly through yt-dlp (no key, no login), with tikwm's JSON list as a fallback,
and each new video becomes one of the club's posts: its caption's first line
as the title, the caption and the video's link as the body (the tap opens TikTok), its cover as the photo. Nobody is
notified; the club's rules for stories hold (clubs.stories_open). A link taken off the club takes its posts down.
Off unless TIKTOK=1 (the same switch as the group replies). Here the parsing; sweep() does the network, one profile
at a time and a second apart, each on its own (one bad profile fails nothing). Failed reads are logged and retried
next hour without advancing the first-read cursor."""
from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

from . import download
from .clipguard import _chain, _downloader, _threaded
from .feeds import Feed
from .logic import now

API = "https://www.tikwm.com/api/user/posts"
PAGES = ("tikwm.com",)
COVERS = ("tikwm.com", "tiktokcdn.com", "tiktokcdn-us.com", "tiktokcdn-eu.com")
TITLE, BODY = 120, 2000       # what an app post holds (logic.create_post)
LIST_BYTES = 1024 * 1024
TIMEOUT = 10                  # seconds for a list or a cover
GAP = 1.1                     # seconds between two lists: tikwm's free rate
BUDGET = 60                   # seconds a pass may start new profiles in; the rest wait an hour (shuffled)
PROFILE_SECONDS = 30          # whole yt-dlp lookup, including waiting for a previous thread to finish
TAKE = 30                     # newest entries only; flat extraction never opens each video's page
_profiles = asyncio.Semaphore(1)

_LINK = re.compile(r"https://(?:www\.|m\.)?tiktok\.com/@([\w.]{2,24})/?(?:[?#].*)?", re.I)
_VIDEO = re.compile(r"\d{8,25}")
log = logging.getLogger("kbtu.tiktokfeed")


def handle(url: str) -> str | None:
    """A club link that is a TikTok profile: its handle, lowercase, without @; a single video's link is not a profile."""
    m = _LINK.fullmatch(url.strip())
    return m.group(1).lower() if m and not m.group(1).endswith(".") else None


def parse_list(raw: bytes) -> list[dict] | None:
    """tikwm's profile list: its videos newest first, {id, caption, cover, at}; None when tikwm knew no such profile.
    Anything malformed is skipped, never raised."""
    try:
        doc = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(doc, dict) or doc.get("code") != 0 or not isinstance(doc.get("data"), dict):
        return None
    out = []
    videos = doc["data"].get("videos")
    if not isinstance(videos, list):
        return None
    for v in videos[:TAKE]:
        if not isinstance(v, dict):
            continue
        vid, at, caption, cover = str(v.get("video_id") or ""), v.get("create_time"), v.get("title"), v.get("cover")
        if _VIDEO.fullmatch(vid) and isinstance(at, int) and at > 0:
            out.append({"id": vid, "caption": caption.strip() if isinstance(caption, str) else "", "at": at,
                        "cover": cover if isinstance(cover, str) and download.allowed(cover, COVERS) else None})
    return sorted(out, key=lambda x: -x["at"])


def parse_playlist(doc: object) -> list[dict] | None:
    """yt-dlp's flat JSON playlist, normalized to the same shape as the mirror's list."""
    if not isinstance(doc, dict) or not isinstance(doc.get("entries"), list):
        return None
    out = []
    for v in doc["entries"][:TAKE]:
        if not isinstance(v, dict):
            continue
        vid, at = str(v.get("id") or ""), v.get("timestamp")
        if at is None and isinstance(v.get("upload_date"), str):
            try:
                at = int(datetime.strptime(v["upload_date"], "%Y%m%d").replace(tzinfo=timezone.utc).timestamp())
            except ValueError:
                pass
        if not _VIDEO.fullmatch(vid) or type(at) not in (int, float) or not 0 < at <= now():
            continue
        caption = v.get("description") if isinstance(v.get("description"), str) else v.get("title")
        thumbs = v.get("thumbnails")
        covers = [v.get("thumbnail"), *[t.get("url") for t in thumbs if isinstance(t, dict)]] if isinstance(thumbs, list) else [v.get("thumbnail")]
        cover = next((c for c in covers if isinstance(c, str) and download.allowed(c, COVERS)), None)
        out.append({"id": vid, "caption": caption.strip() if isinstance(caption, str) else "", "cover": cover, "at": int(at)})
    # A populated but unusable response is a failure, not an empty profile that advances its cursor.
    return sorted(out, key=lambda x: -x["at"]) if out or not doc["entries"] else None


def _extract(h: str) -> list[dict] | None:
    # Reuse the video reader's host/DNS guards and deadline, with no cookies, cache or media downloads.
    with _downloader(extract_flat="in_playlist", playlistend=TAKE, noplaylist=False, skip_download=True,
                     ignoreerrors=False, socket_timeout=TIMEOUT, retries=0, extractor_retries=0) as ydl:
        return parse_playlist(ydl.extract_info(f"https://www.tiktok.com/@{h}", download=False))


def _reason(exc: Exception) -> str:
    """Useful failure categories without logging extractor text, URLs, cookies or profile metadata."""
    chain = _chain(exc)
    if any(isinstance(e, TimeoutError) for e in chain):
        return "timeout"
    for e in chain:
        if isinstance(status := getattr(e, "status", None), int):
            return f"HTTP {status}"
    message = " ".join(str(e).lower() for e in chain)
    for words, reason in ((('challenge', 'blocked', 'captcha'), "challenge or IP block"),
                          (('private', 'login', 'sign in'), "private or login required"),
                          (('json',), "invalid JSON"), (('secondary user id',), "profile ID unavailable")):
        if any(word in message for word in words):
            return reason
    return type(exc).__name__


def video_url(h: str, video: str) -> str:
    return f"https://www.tiktok.com/@{h}/video/{video}"


def _text(v: dict, name: str) -> tuple[str, str]:
    """The title is the caption's first line (the club's name when it has none); the body the whole caption, then the link."""
    first = next((line.strip() for line in v["caption"].splitlines() if line.strip()), "")
    link = video_url(v["handle"], v["id"])
    title = first if len(first) <= TITLE else first[:TITLE - 1].rstrip() + "…"
    body = f"{v['caption']}\n\n{link}" if v["caption"] and v["caption"] != first else link
    return title or name, body if len(body) <= BODY else f"{v['caption'][:BODY - len(link) - 3].rstrip()}…\n\n{link}"


feed = Feed("tt_accounts", "tt_videos", "handle", "tt_id", "video_id", handle, _text, lambda v: v["cover"], COVERS, TIMEOUT, backlog=True)


async def _list(http: httpx.AsyncClient, h: str) -> list[dict] | None:
    try:
        async with asyncio.timeout(PROFILE_SECONDS):
            videos = await _threaded(_profiles, PROFILE_SECONDS, _extract, h, hosts=("tiktok.com",))
        if videos is not None:
            return videos
        reason = "invalid playlist"
    except Exception as exc:  # one provider's failure still permits the JSON fallback
        reason = _reason(exc)
    log.warning("tiktok %s: yt-dlp %s; trying tikwm", h, reason)
    raw = await download.fetch(http, f"{API}?unique_id=@{h}&count={TAKE}&cursor=0", PAGES, LIST_BYTES,
                               types=("application/json",), seconds=TIMEOUT)
    videos = parse_list(raw) if raw is not None else None
    if videos is None:
        log.warning("tiktok %s: tikwm returned no usable JSON; retry next hour", h)
    return videos


async def sweep(cfg, http: httpx.AsyncClient, con) -> int:
    """One pass over every linked profile (outbox, hourly, with TIKTOK=1): read each list, post what is new. A profile
    that fails is skipped till the next hour. The posts made."""
    root = Path(cfg.db_path).resolve().parent / "media"
    await asyncio.to_thread(feed.forget, con, root)
    made, end = 0, time.monotonic() + BUDGET
    ws = await asyncio.to_thread(feed.wanted, con)
    random.shuffle(ws)
    for n, w in enumerate(ws):
        if time.monotonic() >= end:
            break
        if n:
            await asyncio.sleep(GAP)
        try:
            videos = await _list(http, w["handle"])
            if videos is None:
                continue  # no answer this hour (nothing marked read: a first read stays a first read)
            w["account"] = w["handle"]
            await asyncio.to_thread(feed.read, con, w["org"], w["handle"], w["handle"])
            made += await feed.post(con, http, root, w, [{**v, "handle": w["handle"]} for v in videos])
        except Exception as exc:  # noqa: BLE001  one profile's trouble never stops the others or the round
            log.warning("tiktok %s: %s; retry next hour", w["handle"], _reason(exc))
    return made
