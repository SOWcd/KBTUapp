"""What a group video link holds: tikwm's answer for TikTok, yt-dlp's for Shorts and Instagram, and Instagram's
stories and login-only posts through the owner's spare account (tiktok.py is the map)."""
from __future__ import annotations

import http.cookiejar
import itertools
import json
import math
import os
import re
import stat
import time
from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar

import httpx

from . import download


_SIGN_IN = object()  # _extract's answer: Instagram shows this post only to a signed-in account


def _extract(match: re.Match) -> Clip | Album | object | None:
    youtube = match["youtube"]
    if not youtube:
        try:
            return _post(match)
        except Exception as exc:
            # Instagram's login wall for anonymous readers: the session may see it (no outage, so not counted for the
            # anonymous breaker either way). Anything else, or without the cookies: exactly as before.
            if not _login_wall(exc) or not _cookie_path():
                raise
        return _SIGN_IN
    url = f"https://www.youtube.com/watch?v={youtube}"
    with _downloader(allowed_extractors=["youtube"], format="best*") as dl:
        info = dl.extract_info(url, download=False, process=False)
        if not info:
            return None
        duration = info.get("duration") or 0
        if not 0 < duration <= MAX_SECONDS or (match["short_host"] and duration >= 180):
            return None
        return _clip(dl, info, key(match[0]), "youtube")


def _clip(dl, info: dict, k: str, source: str) -> Clip | None:
    duration = info.get("duration") or 0
    if info.get("_type", "video") != "video" or info.get("is_live") or duration > MAX_SECONDS + 1:  # 180.04 s reels
        return None
    _left()
    info = dl.process_ie_result(info, download=False)
    hosts = ("googlevideo.com",) if source == "youtube" else INSTAGRAM_FILES
    cover = info.get("thumbnail") or ""
    cover = cover if isinstance(cover, str) and download.allowed(cover, (*hosts, "ytimg.com")) else ""
    return Clip(k, duration, info.get("formats") or [info], cover, hosts, source)


def _post(match: re.Match, cookies: list[http.cookiejar.Cookie] | None = None) -> Clip | Album | None:
    """An Instagram post: a reel or a video post as a Clip; photos, or several items (a carousel), as an Album of its
    first ALBUM items. A carousel with a single video that can be sent is that video. Each video is checked as a reel.
    With `cookies`: as the signed-in account (_signed), its videos _sealed."""
    url = f"https://www.instagram.com/p/{match['instagram']}/"
    k = key(match[0])
    # a photo post has no formats: not an error here (it would count against the source's breaker)
    options = {"allowed_extractors": ["instagram"], "format": "best*", "ignore_no_formats_error": True}
    with _signed_in(cookies, **options) if cookies else _downloader(**options) as dl:
        info = dl.extract_info(url, download=False, process=False)
        if not info:
            return None
        entries = (info.get("entries") or ()) if info.get("_type") == "playlist" else (info,)
        items: list[str | Clip] = []
        for entry in itertools.islice(entries, ALBUM):
            if not isinstance(entry, dict) or entry.get("_type", "video") != "video":
                continue
            if entry.get("formats"):
                if entry is not info:
                    dl.add_default_extra_info(entry, dl.get_info_extractor("Instagram"), url)
                try:
                    clip = _clip(dl, entry, "", "instagram")
                except Expired:
                    raise
                except Exception as exc:  # noqa: BLE001 - one item yt-dlp can't make sense of: the others still go
                    log.debug("group video: an album item failed: %s", type(exc).__name__)
                    clip = None
                if clip:
                    items.append(_sealed(clip) if cookies else clip)
            elif not entry.get("duration") and (photo := _photo_url(entry)):  # a video without formats is no photo
                items.append(photo)
        if len(items) == 1 and isinstance(items[0], Clip):
            items[0].key = k
            return items[0]
        return Album(k, items) if items else None


# (chat, person) whose link is being answered (bot_video._tiktok sets it): the session's caps per chat and per person
asker: ContextVar[tuple[int, int] | None] = ContextVar("tiktok_asker", default=None)
_NO_SESSION = object()  # _signed's answer: no usable cookies, nothing was asked
# ponytail: per worker (the bot polls in one), as _sent; keys idle an hour pruned, at most SENT_KEYS of them
_session_uses: OrderedDict[tuple, list[float]] = OrderedDict()
_session_misses: OrderedDict[str, float] = OrderedDict()


def _session_take(now: float) -> list[tuple] | None:
    """One signed-in extraction counted against SESSION_CAP, and the asker's chat and person caps; None past any."""
    while _session_uses and now - next(iter(_session_uses.values()))[-1] >= 3600:
        _session_uses.popitem(last=False)
    who = asker.get()
    caps = {("all",): SESSION_CAP}
    if who is not None:
        caps |= {("chat", who[0]): SESSION_CHAT_CAP, ("user", who[1]): SESSION_USER_CAP}
    recent = {k: [t for t in _session_uses.get(k, ()) if now - t < 3600] for k in caps}
    if len(recent[("all",)]) >= SESSION_CAP:
        _tell("the Instagram session's hourly cap is reached; stories and login-only posts wait")
        return None
    if any(len(recent[k]) >= cap for k, cap in caps.items()):
        return None
    for k in caps:
        _session_uses[k] = [*recent[k], now]
        _session_uses.move_to_end(k)
    while len(_session_uses) > SENT_KEYS:
        _session_uses.popitem(last=False)
    return list(caps)


def _session_refund(taken: list[tuple], now: float) -> None:
    """Nothing was asked after all (no usable cookies, the breaker said no): the slots go back."""
    for k in taken:
        uses = _session_uses.get(k)
        if uses and now in uses:
            uses.remove(now)
            if not uses:
                del _session_uses[k]


async def _signed_fetch(match: re.Match) -> Clip | Album | None:
    """_signed in a thread, or None without a request: no readable cookies file, the link found empty with the session
    within MISS_SECONDS, or past a cap. A resting breaker raises Paused before a slot is taken; a call that asked
    nothing (no session in the file, Paused) gives its slot back. A link with nothing behind it is remembered."""
    if not _configured():
        return None
    k = key(match[0])
    now = _clock()
    if now - _session_misses.get(k, -math.inf) < MISS_SECONDS:
        return None
    failures, until = _health.get(SIGNED, (0, 0.0))
    if failures >= FAILURES and now < until:
        raise Paused(SIGNED)
    if (taken := _session_take(now)) is None:
        return None
    try:
        got = await _threaded(_extractors, EXTRACT_SECONDS, _signed, match, hosts=SESSION_HOSTS, source=SIGNED)
    except Paused:
        _session_refund(taken, now)
        raise
    if got is _NO_SESSION:
        _session_refund(taken, now)
        return None
    if got is None:
        _session_misses[k] = now
        _session_misses.move_to_end(k)
        while len(_session_misses) > CACHE_SIZE:
            _session_misses.popitem(last=False)
    return got


def _story(match: re.Match, cookies: list[http.cookiejar.Cookie]) -> Clip | None:
    """One story's video, as the signed-in account sees it. The pinned yt-dlp lists a story's videos only (a photo
    story: nothing) and, with noplaylist, returns the linked one alone (None if it is gone)."""
    url = f"https://www.instagram.com/stories/{match['story_user']}/{match['story']}/"
    with _signed_in(cookies, allowed_extractors=["instagram:story"], format="best*") as dl:
        info = dl.extract_info(url, download=False, process=False)
        clip = _clip(dl, info, key(match[0]), "instagram") if isinstance(info, dict) else None
    return _sealed(clip) if clip else None


def _signed(match: re.Match) -> Clip | Album | None:
    """A story, or a post only a signed-in account sees, through the owner's spare account. Runs in _threaded with
    SESSION_HOSTS alone (no connection anywhere else, a redirect neither) under its own breaker (SIGNED). The cookies are
    read here, at call time, and live only in this thread's yt-dlp jar: no cookie file of yt-dlp's, nothing written
    back. No readable cookies: _NO_SESSION before any request."""
    cookies = _cookies()
    if not cookies:
        return _NO_SESSION
    return _story(match, cookies) if match["story"] else _post(match, cookies)


@contextmanager
def _signed_in(cookies: list[http.cookiejar.Cookie], **options):
    """A downloader whose jar holds the session's cookies (instagram.com's only, secure only: never sent to a CDN, a
    redirect elsewhere or over plain HTTP). Never `cookiefile`: yt-dlp would save the jar to it on close (rewriting
    the owner's file, failing on a read-only mount). Instagram's answers may update the jar: dropped with it."""
    with _downloader(**options) as dl:
        jar = dl.cookiejar
        for cookie in cookies:
            jar.set_cookie(cookie)
        try:
            yield dl
        finally:
            # yt-dlp drops the session when Instagram sends the login page; Instagram may also expire it itself
            if not any(c.name == "sessionid" for c in jar):
                _tell("the Instagram cookies were signed out; stories wait for new ones (README)")
            jar.clear()


def _sealed(clip: Clip) -> Clip:
    """A clip found with the session: its files are fetched without it. No cookies of the extraction go with its
    formats (upload() would load them), no headers but plain ones, no URL handed to Telegram (Version.private), no
    remote cover."""
    clip.private, clip.cover = True, ""
    for f in clip.formats:
        f.pop("cookies", None)
        headers = f.get("http_headers") or {}
        f["http_headers"] = {k: v for k, v in headers.items() if str(k).lower() in _PLAIN_HEADERS}
    return clip


def _cookie_path() -> str:
    """INSTAGRAM_COOKIES, read at each call: the path if it names a readable file, else "" (stories off)."""
    path = os.environ.get(COOKIES, "").strip()
    return path if path and os.path.isfile(path) and os.access(path, os.R_OK) else ""


_checked: tuple[str, float, str] | None = None  # (the variable's value, when, _cookie_path's answer)


def _configured() -> str:
    """_cookie_path() for the event loop (link, before a signed-in fetch): unset costs nothing, a set one is looked at
    once per CHECK_SECONDS (a stalled network mount would hold up the poller on every story link). The thread's own
    read (_cookies) is the one that counts."""
    global _checked
    value = os.environ.get(COOKIES, "")
    if not value.strip():
        return ""
    now = _clock()
    if _checked is None or _checked[0] != value or not 0 <= now - _checked[1] < CHECK_SECONDS:
        _checked = (value, now, _cookie_path())
    return _checked[2]


def _cookies() -> list[http.cookiejar.Cookie]:
    """The session's cookies from the file, read-only and at most COOKIE_BYTES; [] if it can't be read or holds no
    Instagram session. An error here names the path: dropped where it happens, the log gets a fixed line only."""
    path = _cookie_path()
    if not path:
        return []
    raw = None
    try:  # O_NONBLOCK: a FIFO put there never hangs the thread
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC), "rb") as f:
            if stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                raw = f.read(COOKIE_BYTES + 1)
    except OSError:
        pass
    if raw is None or len(raw) > COOKIE_BYTES:
        _tell("the Instagram cookies can't be read; stories wait for new ones (README)")
        return []
    cookies = _netscape(raw.decode("utf-8", "replace"))
    if not any(c.name == "sessionid" for c in cookies):
        _tell("the Instagram cookies hold no session; stories wait for new ones (README)")
        return []
    return cookies


_NAME = re.compile(r"[!#-+\-.0-9A-Z^-z|~]{1,256}")    # a cookie's name: a token
_VALUE = re.compile(r"[!-:<-~]{0,4096}")                # its value: printable ASCII but ';' (nothing to break a header)
_DOMAIN = re.compile(r"\.?(?:[a-z0-9-]{1,63}\.){1,8}[a-z]{2,63}")
_PATH = re.compile(r"/[!-~]{0,1024}")


def _netscape(text: str) -> list[http.cookiejar.Cookie]:
    """Netscape cookies-file lines (as browsers' exporters write them), instagram.com's only, unexpired, each made
    secure. Anything else is skipped without a word (a line may hold a value)."""
    now = time.time()
    out = []
    for line in text.split("\n"):  # not splitlines: a value's \v or \x1c would split it into a "line" of its own
        line = line.removesuffix("\r")
        http_only = line.startswith("#HttpOnly_")
        if http_only:
            line = line[len("#HttpOnly_"):]
        elif line.startswith("#"):
            continue
        fields = line.split("\t")
        if len(fields) != 7:
            continue
        domain, _, path, _, expires, name, value = fields
        domain = domain.lower()
        if not (_DOMAIN.fullmatch(domain) and download.host_allowed(domain.lstrip("."), SESSION_HOSTS)
                and _NAME.fullmatch(name) and _VALUE.fullmatch(value) and re.fullmatch(r"[0-9]{1,12}", expires)):
            continue
        expiry = int(expires) or None  # 0: a session cookie
        if expiry is not None and expiry <= now:
            continue
        dot = domain.startswith(".")
        out.append(http.cookiejar.Cookie(
            0, name, value, None, False, domain, dot, dot, path if _PATH.fullmatch(path) else "/", True, True,
            expiry, expiry is None, None, None, {"HttpOnly": None} if http_only else {}))
    return out


_told: dict[str, float] = {}


def _tell(what: str) -> None:
    """The owner's hint in the log, once an hour for each: a fixed phrase of ours, never the path or a cookie."""
    now = _clock()
    if now - _told.get(what, -math.inf) >= 3600:
        _told[what] = now
        log.warning("group video: %s", what)


def _photo_url(entry: dict) -> str:
    """A photo item's largest image on Instagram's own hosts ("" if none)."""
    def area(t: dict) -> int:
        try:
            return int(t.get("width") or 0) * int(t.get("height") or 0)
        except (TypeError, ValueError):
            return 0
    shots = [t for t in entry.get("thumbnails") or () if isinstance(t, dict) and isinstance(t.get("url"), str)]
    shots.sort(key=area)
    if isinstance(entry.get("thumbnail"), str):
        shots.insert(0, {"url": entry["thumbnail"]})
    return next((t["url"] for t in reversed(shots) if download.allowed(t["url"], INSTAGRAM_FILES)), "")


async def fetch(http: httpx.AsyncClient, url: str) -> Clip | Album | Slides | None:
    """What the link holds: a Clip, an Album (an Instagram post of photos or several items), a slideshow's Slides
    (photo URLs and the music), or None (nothing to send: private, deleted, ...). Paused while the source rests after
    failures; a failure of the source itself raises (SourceDown, TimeoutError, yt-dlp's transport errors) and counts."""
    match = LINK.match(url)
    if not match:
        return None
    if match["story"]:
        return await _signed_fetch(match)  # stories need the session; none: no request at all
    if not match["tiktok"]:
        got = await _threaded(_extractors, EXTRACT_SECONDS, _extract, match,
                              source="youtube" if match["youtube"] else "instagram")
        return await _signed_fetch(match) if got is _SIGN_IN else got
    with _source("tikwm"):
        raw = await download.fetch(http, API, ("www.tikwm.com",), 1024 * 1024, form={"url": match[0], "hd": "1"},
                                   seconds=TIMEOUT)
        try:
            body = json.loads(raw) if raw else None
        except ValueError:
            body = None
        if not isinstance(body, dict):
            raise SourceDown("tikwm")
    data = body.get("data") if body.get("code") == 0 else None  # not 0: private, deleted, or not a video
    if not isinstance(data, dict):
        return None
    if images := data.get("images"):  # its "play" is only the music
        if not isinstance(images, list):
            return None
        slides = Slides(u for u in images[:ALBUM] if isinstance(u, str) and download.allowed(u, download.TIKTOK_FILES))
        track = str(data.get("play") or "")
        if download.allowed(track, download.TIKTOK_FILES):
            info = data["music_info"] if isinstance(data.get("music_info"), dict) else {}
            names = {name: " ".join(str(info.get(key) or "").split())[:64] for name, key in (("title", "title"), ("performer", "author"))}
            seconds = info.get("duration")  # Telegram reads none from TikTok's files itself
            names["duration"] = seconds if isinstance(seconds, int) and 0 < seconds < 3600 else 0
            slides.music = {"url": track, **{k: v for k, v in names.items() if v}}
        return slides or None
    formats = [{"url": data[field], "ext": "mp4", "protocol": "https", "filesize": int(data.get(size) or 0)}
               for field, size in (("play", "size"), ("hdplay", "hd_size"))
               if download.allowed(str(data.get(field) or ""), download.TIKTOK_FILES) and int(data.get(size) or 0) <= MAX_BYTES]
    if formats:
        cover = data.get("origin_cover") or data.get("cover") or ""
        return Clip("tt:" + str(data["id"]) if data.get("id") else key(url),
                    data.get("duration") or 0, list({f["url"]: f for f in formats}.values()),
                    cover if isinstance(cover, str) and download.allowed(cover, download.TIKTOK_FILES) else "")


# the other parts, imported last: they import this module too
from .clipguard import (FAILURES, Expired, Paused, SourceDown, _clock, _downloader, _health, _left, _login_wall,  # noqa: E402
    _source, _threaded)
from .tiktok import (ALBUM, API, CACHE_SIZE, CHECK_SECONDS, COOKIE_BYTES, COOKIES, EXTRACT_SECONDS, INSTAGRAM_FILES,  # noqa: E402
    LINK, MAX_BYTES, MAX_SECONDS, MISS_SECONDS, SENT_KEYS, SESSION_CAP, SESSION_CHAT_CAP, SESSION_HOSTS,
    SESSION_USER_CAP, SIGNED, TIMEOUT, _PLAIN_HEADERS, _extractors, Album, Clip, Slides, key, log)
