"""A club's TikTok profile in its news, by itself, like its YouTube channel (youtube.py): a profile among the club's links
(orgs.links, tiktok.com/@handle) is read hourly through tikwm's public profile list (the source tiktok.py already
uses for single videos; no key, no login), and each new video becomes one of the club's posts: its caption's first line
as the title, the caption and the video's link as the body (the tap opens TikTok), its cover as the photo. Nobody is
notified; the club's rules for stories hold (clubs.stories_open). A link taken off the club takes its posts down.
Off unless TIKTOK=1 (the same switch as the group replies). Here the parsing; sweep() does the network, one profile
at a time and a second apart (tikwm answers one request a second), each on its own (one bad profile fails nothing).
ponytail: tikwm is a third-party mirror; if it closes, the profiles stay unread (nothing breaks) until another source
replaces `_list` here."""
from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import time
from pathlib import Path

import httpx

from . import download
from .feeds import Feed
from .logic import now

API = "https://www.tikwm.com/api/user/posts"
PAGES = ("tikwm.com",)
COVERS = ("tikwm.com", "tiktokcdn.com", "tiktokcdn-us.com")
RETRY = 86400                 # a handle tikwm did not know is tried again a day later
TITLE, BODY = 120, 2000       # what an app post holds (logic.create_post)
LIST_BYTES = 1024 * 1024
TIMEOUT = 10                  # seconds for a list or a cover
GAP = 1.1                     # seconds between two lists: tikwm's free rate
BUDGET = 60                   # seconds a pass may start new profiles in; the rest wait an hour (shuffled)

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
    for v in doc["data"].get("videos") or []:
        if not isinstance(v, dict):
            continue
        vid, at, caption, cover = str(v.get("video_id") or ""), v.get("create_time"), v.get("title"), v.get("cover")
        if _VIDEO.fullmatch(vid) and isinstance(at, int) and at > 0:
            out.append({"id": vid, "caption": caption.strip() if isinstance(caption, str) else "", "at": at,
                        "cover": cover if isinstance(cover, str) and download.allowed(cover, COVERS) else None})
    return sorted(out, key=lambda x: -x["at"])


def video_url(h: str, video: str) -> str:
    return f"https://www.tiktok.com/@{h}/video/{video}"


def _text(v: dict, name: str) -> tuple[str, str]:
    """The title is the caption's first line (the club's name when it has none); the body the whole caption, then the link."""
    first = next((line.strip() for line in v["caption"].splitlines() if line.strip()), "")
    link = video_url(v["handle"], v["id"])
    title = first if len(first) <= TITLE else first[:TITLE - 1].rstrip() + "…"
    body = f"{v['caption']}\n\n{link}" if v["caption"] and v["caption"] != first else link
    return title or name, body if len(body) <= BODY else f"{v['caption'][:BODY - len(link) - 3].rstrip()}…\n\n{link}"


feed = Feed("tt_accounts", "tt_videos", "handle", "tt_id", "video_id", handle, _text, lambda v: v["cover"], COVERS, TIMEOUT)


async def _list(http: httpx.AsyncClient, h: str) -> bytes | None:
    return await download.fetch(http, f"{API}?unique_id=@{h}&count=12&cursor=0", PAGES, LIST_BYTES, seconds=TIMEOUT)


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
            if w["account"] is None and w["checked"] is not None and now() - w["checked"] <= RETRY:
                continue  # an unknown handle waits a day
            raw = await _list(http, w["handle"])
            if raw is None:
                continue  # no answer this hour (nothing marked read: a first read stays a first read)
            if (videos := parse_list(raw)) is None:
                if w["checked"] is None or w["account"] is not None:
                    await asyncio.to_thread(feed.read, con, w["org"], w["handle"], None)
                continue
            if w["account"] is None:
                w["account"] = w["handle"]
                await asyncio.to_thread(feed.read, con, w["org"], w["handle"], w["handle"])
            made += await feed.post(con, http, root, w, [{**v, "handle": w["handle"]} for v in videos])
        except Exception as exc:  # noqa: BLE001  one profile's trouble never stops the others or the round
            log.warning("tiktok %s: %s", w["handle"], type(exc).__name__)
    return made
