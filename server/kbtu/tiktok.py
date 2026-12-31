"""Captionless group video replies. Resolve and compare source formats before transferring a video.

This module is the map; each part lives in its own file beside it, and every name stays importable from here:
- tiktok.py     the settings (sizes, times, caps), which links count (link), the chat's and person's caps (room), the
                shapes (Clip, Version, Album, Part), a video's key and the file-id cache: what bot_video reads
- clipguard.py  each source's circuit breaker, one fetch at a time per video, the deadline in the work's thread,
                yt-dlp's guarded connections (_threaded, _downloader)
- clipfind.py   what a link holds (fetch): tikwm, yt-dlp's extraction, Instagram's session for stories and
                login-only posts
- clipsend.py   photos and albums, a video's versions, its download, remux and thumbnail (prepare_upload, upload)
A test patching one of these names patches it where it now lives too (test_tiktok._patch).
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import time
from collections import OrderedDict
from dataclasses import dataclass
from urllib.parse import urlsplit

from . import download

API = "https://www.tikwm.com/api/"
LINK = re.compile(
    r"https?://(?:"
    r"(?P<tiktok>(?:(?:www|m|vm|vt)\.)?tiktok\.com/[^\s<>\"']+)|"
    r"(?:(?:(?:www|m)\.)?youtube\.com/shorts/|(?P<short_host>(?:www\.)?youtu\.be)/)(?P<youtube>(?a:[\w-]{11}))"
    # a post, a reel, an IGTV video, also under its author's name (/<name>/p/<code>); never a story or a share link
    r"|(?:www\.)?instagram\.com/(?:(?!stories/|share/)(?a:[\w.]+)/)?(?:reels?|p|tv)/(?P<instagram>(?a:[\w-]+))"
    # one story (never a highlights reel: a playlist of a hundred): acted on only with INSTAGRAM_COOKIES (link)
    r"|(?:www\.)?instagram\.com/stories/(?!highlights/)(?P<story_user>(?a:[\w.]{1,30}))/(?P<story>[0-9]{1,30})"
    r")/?(?=$|[\s?#.,!;:)\]}<>\"'])", re.I)
MAX_BYTES = 50 * 1024 * 1024  # the most a bot may upload
URL_BYTES = 20 * 1024 * 1024  # the most Telegram fetches by URL itself
PHOTO_BYTES = 10 * 1024 * 1024  # and one photo
MUSIC_BYTES = 10 * 1024 * 1024  # and a slideshow's music (a minute is about half a megabyte)
MUSIC_TYPES = ("audio/",)
ALBUM = 10                    # items in one album at most (Telegram's limit)
ALBUM_BYTES = MAX_BYTES - 1024 * 1024  # an album's files together: one request, with room for the form around them
THUMB_BYTES = 200_000         # a video's thumbnail at most
INSTAGRAM_FILES = ("cdninstagram.com", "fbcdn.net", "instagram.com")
MAX_SECONDS = 180             # the longest yt-dlp source (a Short's limit; an Instagram reel's too)
MEDIA_TYPES = ("video/", "audio/", "application/mp4", "application/octet-stream", "binary/octet-stream")
PHOTO_TYPES = ("image/",)
log = logging.getLogger("kbtu.tiktok")
# Instagram stories, and posts Instagram shows only to a signed-in account, through the owner's spare account
# (README "Instagram stories"). Only the env variable says where its cookies are, read at each call; the path and the
# cookies never reach a log line, an error, the database or yt-dlp's own cookie file (it would write the jar back).
COOKIES = "INSTAGRAM_COOKIES"
COOKIE_BYTES = 256 * 1024              # a cookies file of instagram.com is a few kB; past this it's not one
SESSION_HOSTS = ("instagram.com",)     # the only hosts a signed-in request may connect to, its cookies' only domain
SIGNED = "instagram-session"           # the breaker of signed-in extractions: a dead session never rests reels
SESSION_CAP = 60                       # signed-in extractions an hour, all chats together (the account reads like a person)
SESSION_CHAT_CAP = 15                  # of them for one chat, an hour
SESSION_USER_CAP = 5                   # and for one person, all chats together: nobody drains the rest's
MISS_SECONDS = 3600                    # a link the session found nothing behind isn't asked with it again for this long
CHECK_SECONDS = 30                     # the event loop looks at the cookies file at most this often (_configured)
_PLAIN_HEADERS = frozenset(("user-agent", "accept", "accept-language", "sec-fetch-mode", "referer", "origin"))
# Wall-clock limits, end to end however slowly a source answers (each request step: download.TIMEOUT).
TIMEOUT = 30                  # seconds for one source request (tikwm, one probe)
EXTRACT_SECONDS = 60          # one yt-dlp extraction
DOWNLOAD_SECONDS = 150        # yt-dlp: the chosen streams, their remux and thumbnail; tikwm: the file alone
REMUX_SECONDS = 90            # tikwm: the remux and thumbnail of the downloaded file
REPLY_SECONDS = 300           # one link, from the first request to Telegram's last answer
ALBUM_SECONDS = 120           # an album's items together (after extraction, before the upload): what is ready is sent
FFMPEG_SECONDS = 60           # each child process, and never past the deadline of the work it is part of
_extractors = asyncio.Semaphore(2)  # leave the shared thread pool available to receipts and other bot updates
_transfers = asyncio.Semaphore(2)
_probes = asyncio.Semaphore(4)
CHAT_CAP = 5                  # answers a chat a minute: a burst of links never turns the chat into a feed
USER_CAP = 3                  # answers one person gets a minute, all chats together: never a chat's whole CHAT_CAP
WINDOW = 60                   # seconds the caps count over; the same person's same video in a chat again only after it
SENT_KEYS = 4096
# ponytail: per worker (the bot polls in one); a table if that changes. Keys idle for a WINDOW are pruned, and the
# least recently used go past SENT_KEYS (a chat, a person, a person's video: ~1400 answers a minute to reach it).
_sent: OrderedDict[tuple, list[float]] = OrderedDict()


def link(msg: dict) -> str | None:
    """The first supported link a person wrote (the text or a caption). Never a bot's: another downloader bot answers its
    links with a video too, and two such bots would answer each other. Never the channel's own copy of a post in its
    discussion group: the post is the channel's, not a message someone sent to the chat."""
    if (msg.get("from") or {}).get("is_bot") or msg.get("is_automatic_forward"):
        return None
    for m in LINK.finditer(str(msg.get("text") or msg.get("caption") or "")):
        if not m["story"] or _configured():  # a story without the cookies: as if it weren't there (no request at all)
            return m.group(0)
    return None


def room(chat: int, now: float | None = None, *, user: int = 0, video: str = "") -> bool:
    """One more answer this minute in this chat (CHAT_CAP) and for this person (USER_CAP), and not this person's same
    video (key) again in this chat within WINDOW (sharing it to another group is fine). Counted only when all three
    say yes."""
    now = time.time() if now is None else now
    while _sent and now - next(iter(_sent.values()))[-1] >= WINDOW:
        _sent.popitem(last=False)
    caps = {("chat", chat): CHAT_CAP, ("user", user): USER_CAP}
    if video:
        caps[("same", chat, user, video)] = 1
    recent = {k: [t for t in _sent.get(k, ()) if now - t < WINDOW] for k in caps}
    if any(len(recent[k]) >= cap for k, cap in caps.items()):
        return False
    for k in caps:
        _sent[k] = [*recent[k], now]
        _sent.move_to_end(k)
    while len(_sent) > SENT_KEYS:
        _sent.popitem(last=False)
    return True



@dataclass
class Clip:
    key: str
    duration: float
    formats: list[dict]
    cover: str = ""
    hosts: tuple[str, ...] = download.TIKTOK_FILES
    source: str = "tikwm"
    down: bool = False  # one of its downloads failed and was counted: the next versions don't count again
    private: bool = False  # extracted with the session: its files are fetched by us only (_sealed)


@dataclass
class Version:
    video: dict
    audio: dict | None = None
    private: bool = False  # its clip's: never a URL for Telegram to fetch

    @property
    def size(self) -> int:
        return _size(self.video) + _size(self.audio or {})

    @property
    def direct(self) -> bool:
        """Telegram may fetch it by URL: one file, its size known (a server's header, not only a listing) and small."""
        f = self.video
        return (not self.private and not self.audio and f["protocol"] == "https" and f.get("ext") == "mp4" and 0 < self.size <= URL_BYTES
                and bool(f.get("vcodec") and f.get("acodec") and f.get("width") and f.get("height")))


def _size(f: dict) -> int:
    return int(f.get("filesize") or f.get("filesize_approx") or 0)


@dataclass
class Album:
    """A post of several items, or of photos only (Instagram). Each item a photo's URL or a video, in the post's order."""
    key: str
    items: list[str | Clip]
    hosts: tuple[str, ...] = INSTAGRAM_FILES  # where its photos may come from


class Slides(list):
    """A TikTok slideshow's photo URLs, in order. music: its track's url, title, performer and duration; None if it has none."""
    music: dict | None = None


@dataclass
class Part:
    """One album item ready to upload: a photo, or a video (tracks: its duration, width, height) and its thumbnail."""
    data: bytes
    thumb: bytes = b""
    tracks: dict | None = None

    @property
    def size(self) -> int:
        return len(self.data) + len(self.thumb)


CACHE_SIZE = 512
# A video's file id, or an album's items (a slideshow's photos and, last, its music; a post's photos and videos) as
# Telegram's InputMedia
_files: OrderedDict[str, tuple[str | tuple[dict, ...], float]] = OrderedDict()


def key(url: str) -> str:
    m = LINK.match(url)
    if m["youtube"]:
        return "yt:" + m["youtube"]
    if m["instagram"]:
        return "ig:" + m["instagram"]
    if m["story"]:
        return "igs:" + m["story"]
    parts = urlsplit(url)
    if found := re.fullmatch(r"/@[^/]+/video/(\d+)/?", parts.path):
        return "tt:" + found[1]
    if parts.hostname in ("vm.tiktok.com", "vt.tiktok.com") and re.fullmatch(r"/[\w-]+/?", parts.path):
        return parts.hostname + parts.path.rstrip("/")
    # Other short links can depend on their query. Keep a bounded alias without storing the shared URL.
    return "link:" + hashlib.sha256(url.encode()).hexdigest()


def cached(k: str) -> tuple[str | tuple[dict, ...], float] | None:
    if entry := _files.get(k):
        _files.move_to_end(k)
        return entry
    return None


def forget(k: str) -> None:
    _files.pop(k, None)


def remember(k: str, file_id: str | tuple[dict, ...], duration: float) -> None:
    if k:
        _files[k] = (file_id, duration)
        _files.move_to_end(k)
        if len(_files) > CACHE_SIZE:
            _files.popitem(last=False)


from .clipguard import (Expired, FAILURES, Paused, REST, SourceDown, TooLarge, _Bound, _Flight,  # noqa: E402,F401
    _bound, _cap, _chain, _clock, _connect, _downloader, _flights, _guard, _guarding, _health, _left, _limit,
    _login_wall, _outage, _ready, _report, _source, _threaded, flight)
from .clipfind import (_DOMAIN, _NAME, _NO_SESSION, _PATH, _SIGN_IN, _VALUE, _checked, _clip,  # noqa: E402,F401
    _configured, _cookie_path, _cookies, _extract, _netscape, _photo_url, _post, _sealed, _session_misses,
    _session_refund, _session_take, _session_uses, _signed, _signed_fetch, _signed_in, _story, _tell, _told, asker,
    fetch)
from .clipsend import (_mp4_info, _run, _tracks, _upload, _video_part, gather, photos,  # noqa: E402,F401
    prepare_upload, sendable, upload, versions)
