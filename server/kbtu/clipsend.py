"""A group video ready to send: the photos, an album's items within its bytes and time, the best version of a video,
its streams downloaded, remuxed and checked with ffmpeg (tiktok.py is the map)."""
from __future__ import annotations

import asyncio
import io
import json
import os
import signal
import subprocess
import tempfile
import time
from contextlib import nullcontext
from pathlib import Path

import httpx

from . import download


async def photos(http: httpx.AsyncClient, urls: list[str],
                 hosts: tuple[str, ...] = download.TIKTOK_FILES) -> list[bytes]:
    album = []
    remaining = MAX_BYTES
    for u in urls[:ALBUM]:
        if p := await download.fetch(http, u, hosts, PHOTO_BYTES, types=PHOTO_TYPES, seconds=TIMEOUT):
            remaining -= len(p)
            if remaining < 0:
                return []
            album.append(p)
    return album


def sendable(photo: bytes) -> bool:
    """Telegram makes a photo of it: a JPEG, PNG or WebP, width and height at most 10000 together, the sides at most
    20:1 (Telegram refuses an album whole for one item it can't take). Reads only the header."""
    from PIL import Image
    try:
        with Image.open(io.BytesIO(photo)) as im:
            width, height = im.size
            return (im.format in ("JPEG", "PNG", "WEBP") and 0 < width + height <= 10000
                    and max(width, height) <= 20 * min(width, height))
    except Exception:  # noqa: BLE001 - Pillow raises many kinds on a broken or oversized header
        return False


async def gather(http: httpx.AsyncClient, album: Album) -> list[Part]:
    """The album's items ready to upload, in the post's order, within ALBUM_SECONDS. An item that fails (too large, not a
    photo Telegram takes, not H.264, a source error, out of time) is skipped and never holds up the others. All files
    together stay within ALBUM_BYTES: the photos first, then each video gets an even share of what is left (a share a
    video leaves unused goes to the next ones), and its best version within that share."""
    end = time.monotonic() + ALBUM_SECONDS
    ready: dict[int, Part] = {}
    budget = ALBUM_BYTES
    for i, url in enumerate(album.items):
        if not isinstance(url, str):
            continue
        try:
            async with asyncio.timeout(max(end - time.monotonic(), 0)):
                got = await photos(http, [url], album.hosts)
        except TimeoutError:
            break
        if got and len(got[0]) <= budget and sendable(got[0]):
            ready[i] = Part(got[0])
            budget -= len(got[0])
    videos = [(i, clip) for i, clip in enumerate(album.items) if isinstance(clip, Clip)]
    for n, (i, clip) in enumerate(videos):
        if time.monotonic() >= end:
            break
        clip.down = clip.down or any(c.down for _, c in videos)  # an album's outage counts once, as a clip's does
        try:
            part = await _video_part(http, clip, budget // (len(videos) - n), end)
        except Paused:
            break  # the source rests: its other videos would wait for a slot only to be refused; the photos still go
        if part:
            ready[i] = part
            budget -= part.size
    return [ready[i] for i in sorted(ready)]


async def _video_part(http: httpx.AsyncClient, clip: Clip, share: int, end: float) -> Part | None:
    """The clip's best version within `share` bytes, or None. Its download keeps its own time; the album's deadline
    only stops the wait (a cancellation: not the source's failure). Paused while the source rests."""
    cap = share - THUMB_BYTES
    try:
        async with asyncio.timeout(max(end - time.monotonic(), 0)):
            for version in await versions(http, clip):
                if cap <= 0 or version.size > cap:
                    continue  # a smaller version may fit
                # None: past the share for real, not H.264 after all, gone, or an outage (counted): the next may do
                upload = await prepare_upload(http, clip, version, cap=cap)
                if upload and len(upload[0]) <= cap and len(upload[1]) <= THUMB_BYTES:
                    return Part(*upload)
    except Paused:
        raise
    except Exception as exc:  # noqa: BLE001 - one item's failure (the album's deadline, ...) never sinks the album
        log.debug("group video: an album item failed: %s", type(exc).__name__)
    return None


async def _mp4_info(http, f, hosts) -> dict:
    """Read MP4 track headers. Seek over large media boxes, or stream past them once on a CDN without ranges."""
    offset, budget = 0, MAX_BYTES
    ranged = True
    boxes = 0
    while boxes < 24 and offset < MAX_BYTES:
        header = f"bytes={offset}-{MAX_BYTES - 1}" if ranged else None
        async with download.stream(http, f["url"], hosts, byte_range=header, media_headers=f.get("http_headers")) as r:
            if r is None:
                return {}
            if ranged and r.status_code in (400, 403, 405, 416):
                ranged = False
                continue
            if r.status_code not in (200, 206) or not download.typed(r, MEDIA_TYPES):
                return {}
            seek = ranged and r.status_code == 206
            total = r.headers.get("Content-Range", "").partition("/")[2] if seek else r.headers.get("Content-Length", "")
            if total.isdecimal():
                f["filesize"] = int(total)
                if f["filesize"] > MAX_BYTES:
                    return {}
            if not seek:
                offset = 0
            chunks = r.aiter_bytes(chunk_size=32768)
            buf = memoryview(b"")

            async def read(count, *, discard=False):
                nonlocal buf, budget
                out = bytearray()
                while count:
                    if not buf:
                        buf = memoryview(await anext(chunks, b""))
                        budget -= len(buf)
                        if not buf or budget < 0:
                            raise EOFError
                    take = min(count, len(buf))
                    if not discard:
                        out.extend(buf[:take])
                    buf = buf[take:]
                    count -= take
                return out

            try:
                while boxes < 24:
                    boxes += 1
                    box = await read(8)
                    size = int.from_bytes(box[:4])
                    if size == 1:
                        box += await read(8)
                        size = int.from_bytes(box[8:])
                    if size < len(box) or offset + size > MAX_BYTES:
                        return {}
                    payload = size - len(box)
                    if box[4:8] == b"moov":
                        if size > 1024 * 1024:
                            return {}
                        box += await read(payload)
                        return await asyncio.to_thread(_tracks, bytes(box))
                    offset += size
                    if seek and payload > len(buf) + 32768:
                        break
                    await read(payload, discard=True)
            except EOFError:
                return {}
    return {}


def _run(cmd: list[str], seconds: float, *, input: bytes | None = None, stdout=subprocess.DEVNULL) -> subprocess.CompletedProcess:
    """A child process with a hard wall-clock limit, cut to the work's deadline. On expiry (TimeoutExpired) it is killed
    with anything it started (its own process group) and reaped: no zombie, nothing left holding a pipe."""
    seconds = min(seconds, _left())
    with subprocess.Popen(cmd, stdin=subprocess.PIPE if input is not None else subprocess.DEVNULL, stdout=stdout,
                          stderr=subprocess.DEVNULL, start_new_session=True) as proc:
        try:
            out, _ = proc.communicate(input, timeout=seconds)
        except BaseException:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.communicate()
            raise
    return subprocess.CompletedProcess(cmd, proc.returncode, out)


def _tracks(source: bytes | Path) -> dict:
    pipe = isinstance(source, bytes)
    proc = _run(["ffprobe", "-v", "quiet", "-protocol_whitelist", "pipe" if pipe else "file", "-f", "mov",
                 "-show_entries", "stream=codec_type,codec_name,width,height:stream_side_data=rotation:format=duration",
                 "-of", "json", "pipe:0" if pipe else str(source)], 10, input=source if pipe else None, stdout=subprocess.PIPE)
    if proc.returncode:
        return {}
    info = json.loads(proc.stdout)
    streams = info.get("streams", [])
    v = next((s for s in streams if s["codec_type"] == "video"), {})
    a = next((s for s in streams if s["codec_type"] == "audio"), {})
    width, height = v.get("width"), v.get("height")
    if any(int(side.get("rotation") or 0) % 180 == 90 for side in v.get("side_data_list", ())):
        width, height = height, width
    return {"vcodec": v.get("codec_name", "none"), "acodec": a.get("codec_name", "none"),
            "width": width, "height": height, "duration": float(info.get("format", {}).get("duration") or 0)}


async def versions(http, clip: Clip) -> list[Version]:
    # Only the source's own media hosts: these URLs go to our downloads and to Telegram.
    formats = [f for f in clip.formats if f.get("protocol") in ("https", "m3u8", "m3u8_native", "http_dash_segments")
               and isinstance(f.get("url"), str) and download.allowed(f["url"], clip.hosts) and not f.get("has_drm")]
    # Some Instagram variants also omit their codecs. Inspect those just as we do tikwm's two files, and any file
    # whose size is unknown (its server's Content-Range then says it, before Telegram is given the URL).
    async def inspect(f):
        codecs = f.get("vcodec") and f.get("acodec")
        shape = f.get("vcodec") == "none" or (f.get("width") and f.get("height") and (clip.duration or f.get("duration")))
        if not (codecs and shape and _size(f)) and _size(f) <= MAX_BYTES and f["protocol"] == "https":
            try:
                async with _probes, asyncio.timeout(TIMEOUT):
                    f.update(await _mp4_info(http, f, clip.hosts))
            except (OSError, httpx.HTTPError, httpx.InvalidURL, ValueError, subprocess.SubprocessError):
                pass  # TimeoutError is an OSError
    await asyncio.gather(*(inspect(f) for f in formats))
    if clip.source != "tikwm":  # a duration the file's own header gives
        formats = [f for f in formats if (f.get("duration") or 0) <= MAX_SECONDS + 1]
    silent = bool(formats) and all(f.get("acodec") == "none" for f in clip.formats)
    # yt-dlp marks the original YouTube audio track with a higher language preference than any dub.
    preference = max((f.get("language_preference") or 0 for f in formats if f.get("acodec") != "none"), default=0)
    audio = [f for f in reversed(formats) if (f.get("acodec") or "").startswith(("aac", "mp4a.40"))
             and (f.get("language_preference") or 0) >= preference]
    pairs = []
    for f in reversed(formats):
        if not (f.get("vcodec") or "").startswith(("avc1", "h264")):
            continue
        if f in audio or silent:
            pairs.append(Version(f, private=clip.private))
        else:
            pairs.extend(Version(f, a, clip.private) for a in audio if a.get("vcodec") == "none")
    def quality(v: Version) -> tuple:
        width, height = v.video.get("width") or 0, v.video.get("height") or 0
        return min(width, height), width * height, v.direct, not v.audio, v.video.get("vbr") or 0

    return sorted((v for v in pairs if v.size <= MAX_BYTES), key=quality, reverse=True)



async def prepare_upload(http: httpx.AsyncClient, clip: Clip, version: Version, *, cap: int = 0):
    """The chosen version as (MP4, thumbnail, tracks), or None: past `cap` bytes (MAX_BYTES by default), not H.264,
    gone, too slow, or its source failed, so the next version may still come through. A clip's failures count once for
    its source's breaker. Paused while the source rests (the caller moves on)."""
    if clip.hosts == download.TIKTOK_FILES:
        data = await download.fetch(http, version.video["url"], clip.hosts, cap or MAX_BYTES, types=MEDIA_TYPES,
                                    seconds=DOWNLOAD_SECONDS)
        if not data:
            return None
        try:  # the remux has its own time: a slow download leaves it the same
            return await _threaded(_transfers, REMUX_SECONDS, upload, version, data, cap=cap)
        except TimeoutError:
            return None
    try:
        return await _threaded(_transfers, DOWNLOAD_SECONDS, upload, version, hosts=clip.hosts, source=clip.source,
                               count=not clip.down, cap=cap)
    except Paused:
        raise
    except Exception:  # an outage (_threaded returned None for the rest): counted, once for this clip
        clip.down = True
        return None


def upload(version: Version, source: bytes | None = None) -> tuple[bytes, bytes, dict] | None:
    """Download only the chosen streams. Copy them into a fast-start MP4 and take one frame for Telegram.
    Runs in _threaded: yt-dlp's connections pass _connect, every step sees the deadline. yt-dlp's errors propagate
    (_threaded tells an outage from a gone video); None for anything else that isn't sendable (too large, too long,
    not H.264, a child process out of time, or a format that becomes available only past the deadline)."""
    try:
        return _upload(version, source)
    except subprocess.SubprocessError:  # ffmpeg ran out of time (killed)
        return None


def _upload(version: Version, source: bytes | None) -> tuple[bytes, bytes, dict] | None:
    from .video import FORMATS, SAFE_IN
    if source is None and any((f.get("available_at") or 0) - time.time() >= _left()
                              for f in filter(None, (version.video, version.audio))):
        return None  # yt-dlp would sleep until then, past any deadline
    with tempfile.TemporaryDirectory() as tmp, (_downloader() if source is None else nullcontext()) as dl:
        inputs = []
        size = 0
        for i, f in enumerate(filter(None, (version.video, version.audio))):
            path = Path(tmp, f"source{i}")
            if source is not None:
                path.write_bytes(source)
            else:
                if f.get("cookies"):
                    dl._load_cookies(f["cookies"], autoscope=False)  # keep the extractor's domain and path
                try:
                    ok, _ = dl.dl(str(path), f)
                except TooLarge:
                    return None
                if not ok or not path.is_file():  # e.g. its Content-Length is past max_filesize
                    return None
            size += path.stat().st_size
            if not 0 < size <= _cap():
                return None
            inputs.extend(["-protocol_whitelist", "file", "-format_whitelist", FORMATS + ",mpegts,aac", "-i", str(path)])
        mp4 = Path(tmp, "video.mp4")
        ffmpeg = ["ffmpeg", "-nostdin", "-v", "error"]
        remux = _run([*ffmpeg, *inputs, "-map", "0:v:0", "-map", "1:a:0" if version.audio else "0:a:0?",
                      "-map_metadata", "-1", "-map_chapters", "-1", "-c", "copy", "-movflags", "+faststart", str(mp4)], FFMPEG_SECONDS)
        if remux.returncode or not mp4.is_file() or not 0 < mp4.stat().st_size <= _cap():
            return None
        tracks = _tracks(mp4)
        if tracks.get("vcodec") != "h264" or tracks.get("acodec") not in ("aac", "none"):
            return None
        if source is None and tracks.get("duration", 0) > MAX_SECONDS + 1:  # the real length, whatever was listed
            return None
        thumb = _run([*ffmpeg, *SAFE_IN, "-i", str(mp4), "-frames:v", "1", "-vf",
                      "scale=320:320:force_original_aspect_ratio=decrease", "-c:v", "mjpeg", "-threads", "1",
                      "-f", "image2pipe", "-"], 20, stdout=subprocess.PIPE)
        return mp4.read_bytes(), thumb.stdout if thumb.returncode == 0 and len(thumb.stdout) < THUMB_BYTES else b"", tracks


# the other parts, imported last: they import this module too
from .clipguard import Paused, TooLarge, _cap, _downloader, _left, _threaded  # noqa: E402
from .tiktok import (ALBUM, ALBUM_BYTES, ALBUM_SECONDS, DOWNLOAD_SECONDS, FFMPEG_SECONDS, MAX_BYTES, MAX_SECONDS,  # noqa: E402
    MEDIA_TYPES, PHOTO_BYTES, PHOTO_TYPES, REMUX_SECONDS, THUMB_BYTES, TIMEOUT, _probes, _size, _transfers, Album,
    Clip, Part, Version, log)
