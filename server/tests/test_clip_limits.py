"""Group video links (tiktok.py, clipguard.py): one fetch per video however many ask at once, the caps per person, chat
and source, deadlines that end a stuck child process, sizes counted on the bytes that arrive, and no redirect inside."""
from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import os
import subprocess
import tempfile
import time
from pathlib import Path
from threading import Event

import httpx
import pytest

from kbtu import bot_groups, download, tiktok
from test_core import env  # noqa: F401  (env: the fixture)
from test_tiktok import CFG, CLIP, _file_format, FORMAT, _fresh, _hear, movies, _msg, _patch, REEL, _routes, SHORT, _source, _Telegram, URL, VIDEO  # noqa: F401  (_fresh: autouse)


def test_same_video_at_once_is_fetched_once(monkeypatch, caplog):
    """Three chats at once: two with the same short link, one with the video's full link. The short link resolves once,
    the file goes to Telegram once, and the others get its file id."""
    caplog.set_level("INFO", logger="uvicorn.error")
    fetched = []
    full = "https://www.tiktok.com/@x/video/123"

    async def go():
        gate = asyncio.Event()

        async def fetch(http, url):
            fetched.append(url)
            await gate.wait()
            return CLIP
        _patch(monkeypatch, "fetch", fetch)
        http = _Telegram()
        msgs = [_msg(31 + i, url, mid=10 + i, chat={"type": "group", "id": -10 - i}) for i, url in enumerate((URL, URL, full))]
        jobs = [asyncio.create_task(bot_groups._tiktok(CFG, http, m, tiktok.link(m))) for m in msgs]
        await asyncio.sleep(0.05)
        assert fetched == [URL, full] and len(tiktok._flights) == 2  # the second short link waits for the first
        gate.set()
        await asyncio.gather(*jobs)
        return http
    http = asyncio.run(go())
    sent = [b["video"] for b, _ in http.said("sendVideo")]
    assert sorted(sent) == ["fid", "fid", FORMAT["url"]] and fetched == [URL, full]
    assert {b["chat_id"] for b, _ in http.said("sendVideo")} == {-10, -11, -12}
    assert _routes(caplog) == ["cache", "cache", "url"] and tiktok._flights == {}


def test_dedupe_shares_nothing_there_but_not_a_failure(monkeypatch):
    """A link with nothing behind it is asked for once for everyone waiting; a failure lets the next one try itself."""
    asked = []

    async def go(answer):
        gate = asyncio.Event()

        async def fetch(http, url):
            asked.append(url)
            await gate.wait()
            if isinstance(answer, Exception):
                raise answer
            return answer
        _patch(monkeypatch, "fetch", fetch)
        http = _Telegram()
        jobs = [asyncio.create_task(bot_groups._tiktok(CFG, http, _msg(31 + i, mid=10 + i, chat={"type": "group", "id": -i}), URL))
                for i in range(3)]
        await asyncio.sleep(0.02)
        gate.set()
        await asyncio.gather(*jobs)
        return http
    http = asyncio.run(go(None))
    assert asked == [URL] and not http.said("sendVideo")
    asked.clear()
    http = asyncio.run(go(tiktok.SourceDown("tikwm")))
    assert asked == [URL] * 3 and not http.said("sendVideo") and tiktok._flights == {}


def test_dedupe_survives_a_cancelled_waiter_and_a_cancelled_first(monkeypatch):
    fetched = []

    async def go():
        gate = asyncio.Event()

        async def fetch(http, url):
            fetched.append(url)
            await gate.wait()
            return CLIP
        _patch(monkeypatch, "fetch", fetch)
        http = _Telegram()
        start = lambda i: asyncio.create_task(bot_groups._tiktok(CFG, http, _msg(31, mid=i, chat={"type": "group", "id": -i}), URL))  # noqa: E731
        first = start(1)
        await asyncio.sleep(0.01)
        waiter = start(2)
        await asyncio.sleep(0.01)
        waiter.cancel()  # gave up while waiting: the first one carries on, the flight is let go
        gate.set()
        await first
        with pytest.raises(asyncio.CancelledError):
            await waiter
        assert tiktok._flights == {} and fetched == [URL] and len(http.said("sendVideo")) == 1
        tiktok._files.clear()
        gate.clear()
        first, second = start(3), None
        await asyncio.sleep(0.01)
        second = start(4)
        await asyncio.sleep(0.01)
        first.cancel()  # the first one cancelled mid-fetch: the next one fetches itself, nothing hangs
        await asyncio.sleep(0.01)
        assert fetched == [URL, URL, URL]
        gate.set()
        await second
        assert tiktok._flights == {} and http.said("sendVideo")[-1][0]["chat_id"] == -4
    asyncio.run(go())


def test_a_slideshow_is_downloaded_once_for_every_chat(monkeypatch):
    downloads = []

    async def fetch(http, url):
        return ["https://v1.tiktokcdn.com/p/1.jpg", "https://v1.tiktokcdn.com/p/2.jpg"]

    async def photos(http, urls):
        downloads.append(urls)
        return [b"1", b"2"]
    _patch(monkeypatch, "fetch", fetch)
    _patch(monkeypatch, "photos", photos)
    http = _Telegram()
    for i in (1, 2):
        asyncio.run(bot_groups._tiktok(CFG, http, _msg(31, mid=i, chat={"type": "group", "id": -i}), URL))
    (first, files), (again, none) = http.said("sendMediaGroup")
    assert len(downloads) == 1 and set(files) == {"p0", "p1"} and none is None
    assert again["media"] == [{"type": "photo", "media": "ph0"}, {"type": "photo", "media": "ph1"}]
    assert again["chat_id"] == -2 and again["reply_parameters"]["message_id"] == 2 and "caption" not in again


def test_per_person_caps_and_bounded_memory(monkeypatch):
    t = 1000
    assert all(tiktok.room(-1, t, user=7, video=f"v{i}") for i in range(tiktok.USER_CAP))
    assert not tiktok.room(-1, t, user=7, video="other") and not tiktok.room(-2, t, user=7, video="other")  # all chats
    # one person never takes the chat's whole budget: the others still have the rest of it
    assert all(tiktok.room(-1, t, user=8 + i, video="v") for i in range(tiktok.CHAT_CAP - tiktok.USER_CAP))
    assert not tiktok.room(-1, t, user=20, video="v")  # the chat's cap
    # the same person's same video: once a WINDOW in a chat (another group may get it); a refusal costs no budget
    assert tiktok.room(-3, t, user=30, video="same") and not tiktok.room(-3, t + 1, user=30, video="same")
    assert tiktok.room(-4, t + 2, user=30, video="same") and tiktok.room(-3, t + tiktok.WINDOW, user=30, video="same")
    # idle keys go, and there are never more than SENT_KEYS
    assert tiktok.room(-9, t + 10 * tiktok.WINDOW, user=1) and len(tiktok._sent) == 2
    _patch(monkeypatch, "SENT_KEYS", 50)
    for i in range(200):
        tiktok.room(-100 - i, t + 10 * tiktok.WINDOW, user=i, video=str(i))
    assert len(tiktok._sent) == 50


def test_one_person_cannot_use_up_a_chat(env, monkeypatch):
    c, cfg = env
    cfg = dataclasses.replace(cfg, tiktok=True)
    links = [f"https://vm.tiktok.com/Z{i}/" for i in range(tiktok.CHAT_CAP)]
    _, asked = _hear(cfg, monkeypatch, *[_msg(31, url, mid=20 + i) for i, url in enumerate(links)],
                     _msg(32, URL, mid=40), _msg(32, URL, mid=41))  # the same link twice: answered once
    assert asked == [*links[:tiktok.USER_CAP], URL]


def test_fetch_has_a_wall_clock_limit(media_dns):
    """A server that sends a byte now and then (each read within its step timeout) is cut off at the deadline."""
    async def trickle():
        while True:
            yield b"x"
            await asyncio.sleep(0.02)

    async def go():
        transport = httpx.MockTransport(lambda req: httpx.Response(200, content=trickle()))
        async with httpx.AsyncClient(transport=transport) as http:
            start = time.monotonic()
            got = await download.fetch(http, "https://v1.tiktokcdn.com/v.mp4", download.TIKTOK_FILES, 10**9, seconds=0.2)
            return got, time.monotonic() - start
    got, took = asyncio.run(go())
    assert got is None and took < 2


def test_a_hanging_source_and_a_hanging_reply_time_out(monkeypatch, caplog):
    caplog.set_level("INFO", logger="uvicorn.error")
    _patch(monkeypatch, "REPLY_SECONDS", 0.05)

    async def fetch(http, url):
        await asyncio.sleep(30)
    _patch(monkeypatch, "fetch", fetch)
    http = _Telegram()
    start = time.monotonic()
    asyncio.run(bot_groups._tiktok(CFG, http, _msg(31), URL))
    assert time.monotonic() - start < 2 and not http.said("sendVideo") and _routes(caplog) == ["TimeoutError"]
    assert tiktok._flights == {}


def test_a_thread_past_its_deadline_keeps_its_slot_until_it_ends(monkeypatch):
    """yt-dlp runs in a thread, which can't be killed: the caller stops waiting at the deadline, the thread sees it
    (here: like a progress hook), and its slot frees only when it has really ended."""
    ended = []
    started, release = Event(), Event()

    def work():
        started.set()
        try:
            while True:
                tiktok._limit({"downloaded_bytes": 1})  # raises Expired past the deadline
                time.sleep(0.01)
        finally:
            release.wait(5)  # keep the worker busy until both callers have given up
            ended.append(True)

    async def go():
        gate = asyncio.Semaphore(1)
        start = time.monotonic()
        try:
            with pytest.raises(TimeoutError):
                await tiktok._threaded(gate, 0.1, work)
            assert started.is_set()
            assert time.monotonic() - start < 1 and gate.locked() and not ended
            with pytest.raises(TimeoutError):  # no second thread starts while the first one runs (the reply's deadline)
                async with asyncio.timeout(0.05):
                    await tiktok._threaded(gate, 1, lambda: pytest.fail("ran beside a late thread"))
        finally:
            release.set()
        while gate.locked():
            await asyncio.sleep(0.01)
        assert ended and await tiktok._threaded(gate, 1, lambda: 42) == 42
    asyncio.run(go())


def test_extraction_has_a_deadline(monkeypatch):
    _patch(monkeypatch, "EXTRACT_SECONDS", 0.5)
    seen = []

    def extract(match):
        seen.append(tiktok._downloader().params["socket_timeout"])  # each read: never past the deadline either
        while True:
            tiktok._left()
            time.sleep(0.01)
    _patch(monkeypatch, "_extract", extract)
    tiktok._downloader()  # warm: yt-dlp's cold imports alone can outlast the whole deadline on a slow runner
    start = time.monotonic()
    with pytest.raises(TimeoutError):
        asyncio.run(tiktok.fetch(None, SHORT))  # asyncio.run returns once the thread has ended too
    assert time.monotonic() - start < 5 and seen and seen[0] <= 1


def _gone(pid: int, orphan: bool = False) -> bool:
    """The process no longer exists. An orphan (a killed child's child) counts once it is a zombie: reaping it is init's."""
    for _ in range(300):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        try:
            if orphan and Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()[:1] == ["Z"]:
                return True
        except (FileNotFoundError, ProcessLookupError):  # reaped between the two looks
            return True
        time.sleep(0.01)
    return False


@pytest.fixture
def stuck_ffmpeg(tmp_path, monkeypatch):
    """An ffmpeg that starts a child of its own and never ends; it writes both process ids."""
    bin_dir, pids = tmp_path / "bin", tmp_path / "pids"
    bin_dir.mkdir()
    fake = bin_dir / "ffmpeg"
    fake.write_text('#!/bin/sh\nsleep 30 &\necho "$$ $!" > "$FAKE_PIDS"\nexec sleep 30\n')
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_PIDS", str(pids))
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(work))
    return pids, work


def test_a_stuck_ffmpeg_is_killed_with_its_children_and_leaves_no_files(monkeypatch, stuck_ffmpeg):
    pids, work = stuck_ffmpeg
    _patch(monkeypatch, "FFMPEG_SECONDS", 0.75)  # allow time for the fake to fork and record both PIDs
    start = time.monotonic()
    assert tiktok.upload(tiktok.Version(FORMAT), VIDEO) is None
    assert time.monotonic() - start < 8
    ffmpeg, child = map(int, pids.read_text().split())
    assert _gone(ffmpeg) and _gone(child, orphan=True) and not list(work.iterdir())
    with pytest.raises(ChildProcessError):  # reaped: no zombie left for anyone to wait on
        os.waitpid(ffmpeg, os.WNOHANG)


def test_the_deadline_cuts_a_child_process_short(stuck_ffmpeg):
    pids, work = stuck_ffmpeg

    async def go():
        gate = asyncio.Semaphore(1)
        with contextlib.suppress(TimeoutError):  # the caller's limit and the child's are the same deadline
            assert await tiktok._threaded(gate, 0.75, tiktok.upload, tiktok.Version(FORMAT), VIDEO) is None
        while gate.locked():
            await asyncio.sleep(0.01)
    start = time.monotonic()
    asyncio.run(go())
    assert time.monotonic() - start < 8
    ffmpeg, child = map(int, pids.read_text().split())
    assert _gone(ffmpeg) and _gone(child, orphan=True) and not list(work.iterdir())


def test_ytdlp_children_are_bounded_by_the_deadline():
    """yt-dlp's own children (the YouTube challenge solver) wait no longer than the work's deadline."""
    from yt_dlp.utils import Popen
    tiktok._guard()
    pid = []

    def solve():
        with Popen(["sleep", "30"], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
            pid.append(proc.pid)
            proc.communicate_or_kill(b"")

    async def go():
        with pytest.raises((subprocess.TimeoutExpired, TimeoutError)):
            await tiktok._threaded(asyncio.Semaphore(1), 0.2, solve)
    start = time.monotonic()
    asyncio.run(go())
    assert time.monotonic() - start < 5 and _gone(pid[0])


def test_sizes_are_counted_on_the_bytes_that_arrive(media_dns):
    body = b"x" * 100

    def handle(req):
        if req.url.path == "/lies":  # says 10 bytes, sends 100
            return httpx.Response(200, headers={"Content-Length": "10"}, content=body)
        if req.url.path == "/chunked":  # says nothing
            async def chunks():
                for _ in range(10):
                    yield body[:10]
            return httpx.Response(200, content=chunks())
        if req.url.path == "/page":
            return httpx.Response(200, headers={"Content-Type": "text/html"}, content=b"<html>")
        return httpx.Response(200, headers={"Content-Type": "video/mp4"}, content=body)

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
            get = lambda path, cap, types=(): download.fetch(  # noqa: E731
                http, f"https://v1.tiktokcdn.com{path}", download.TIKTOK_FILES, cap, types=types)
            return [await get("/lies", 50), await get("/chunked", 50), await get("/chunked", 100),
                    await get("/page", 100, tiktok.MEDIA_TYPES), await get("/v.mp4", 100, tiktok.MEDIA_TYPES)]
    lies, chunked, fits, page, video = asyncio.run(go())
    assert lies is None and chunked is None and fits == body and page is None and video == body


def test_photo_caps_and_types(media_dns, monkeypatch):
    sizes = {"/p/big.jpg": tiktok.PHOTO_BYTES + 1}

    def handle(req):
        if req.url.path == "/p/page.jpg":
            return httpx.Response(200, headers={"Content-Type": "text/html"}, content=b"<html>")
        return httpx.Response(200, headers={"Content-Type": "image/jpeg"}, content=b"j" * sizes.get(req.url.path, 10))

    async def go(names):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
            return await tiktok.photos(http, [f"https://v1.tiktokcdn.com/p/{n}.jpg" for n in names])
    assert asyncio.run(go(["big", "page", "ok"])) == [b"j" * 10]  # too large, not a photo: skipped
    assert len(asyncio.run(go([str(i) for i in range(20)]))) == tiktok.ALBUM
    _patch(monkeypatch, "MAX_BYTES", 25)
    assert asyncio.run(go(["a", "b", "c"])) == []  # the album together past the cap: nothing


def test_url_cap_needs_a_known_size():
    assert not tiktok.Version({**FORMAT, "filesize": 0}).direct  # unknown: we download (counting) instead
    assert tiktok.Version(FORMAT).direct
    assert not tiktok.Version({**FORMAT, "filesize": tiktok.URL_BYTES + 1}).direct


def test_a_probe_refuses_a_page_and_learns_the_size(media_dns, movies):
    payload = movies("32x48")
    kinds = {"/v.mp4": "video/mp4", "/page.mp4": "text/html"}

    def handle(req):
        start, end = map(int, req.headers["range"][6:].split("-"))
        return httpx.Response(206, headers={"Content-Type": kinds[req.url.path],
                                            "Content-Range": f"bytes {start}-{len(payload) - 1}/{len(payload)}"},
                              content=payload[start:end + 1])
    video = {"url": "https://v1.tiktokcdn.com/v.mp4", "ext": "mp4", "protocol": "https"}
    page = {**video, "url": "https://v1.tiktokcdn.com/page.mp4"}

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
            return await tiktok.versions(http, tiktok.Clip("tt:1", 0, [video, page]))
    (only,) = asyncio.run(go())
    assert only.video is video and video["filesize"] == len(payload) and "filesize" not in page


def test_duration_cap_for_ytdlp_sources(env, monkeypatch, movies):
    _, cfg = env
    reel = [_file_format("reel", host="scontent.cdninstagram.com")]
    assert not _source(monkeypatch, cfg, REEL, {"duration": tiktok.MAX_SECONDS + 1.5, "formats": reel})[1]
    assert _source(monkeypatch, cfg, REEL, {"duration": tiktok.MAX_SECONDS + 0.04, "formats": reel})[1]  # a full reel
    # the length the file itself has, whatever the listing said (yt-dlp's download writes a 0.25 s movie)
    from yt_dlp import YoutubeDL
    movie = movies("32x48")
    monkeypatch.setattr(YoutubeDL, "dl", lambda dl, path, info: (Path(path).write_bytes(movie), (True, True))[1])
    _patch(monkeypatch, "MAX_SECONDS", -0.9)
    assert tiktok.upload(tiktok.Version(_file_format("x", acodec="aac"))) is None
    _patch(monkeypatch, "MAX_SECONDS", 10)
    assert tiktok.upload(tiktok.Version(_file_format("x", acodec="aac")))


@pytest.mark.parametrize("location, resolves", [
    ("https://localhost/x", None), ("https://127.0.0.1/x", None), ("https://169.254.169.254/latest", None),
    ("https://[::1]/x", None), ("http://v2.tiktokcdn.com/x", None), ("https://v2.tiktokcdn.com:8443/x", None),
    ("https://v2.tiktokcdn.com/x", "10.0.0.5"), ("https://v2.tiktokcdn.com/x", "169.254.169.254"),
    ("https://v2.tiktokcdn.com/x", "::ffff:127.0.0.1"), ("https://v2.tiktokcdn.com/x", "fd00::1"),
    ("https://v2.tiktokcdn.com/x", "100.64.0.1")])
def test_redirects_never_reach_inside(monkeypatch, location, resolves):
    """Each hop: on the allowlist, https on 443, and every address its name has public."""
    names = {"v1.tiktokcdn.com": ["93.184.216.34"], "v2.tiktokcdn.com": ["93.184.216.35", resolves]}

    async def addresses(host):
        return [a for a in names.get(host, ["93.184.216.36"]) if a]
    monkeypatch.setattr(download, "_addresses", addresses)
    seen = []

    def handle(req):
        seen.append(req.url.host)
        return httpx.Response(302, headers={"Location": location})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
            return await download.fetch(http, "https://v1.tiktokcdn.com/v.mp4", download.TIKTOK_FILES, 100)
    assert asyncio.run(go()) is None and seen == ["93.184.216.34"]


def test_media_urls_outside_the_source_are_dropped(monkeypatch):
    """yt-dlp's formats and covers, and tikwm's photos, only from the source's own hosts."""
    inside = _file_format("ok", protocol="https")
    outside = [_file_format("a", host="127.0.0.1", protocol="https"), _file_format("b", host="evil.example", protocol="https"),
               {**_file_format("c", protocol="https"), "url": "https://rr1.googlevideo.com.evil.example/c.mp4"},
               {**_file_format("d", protocol="https"), "url": "https://user@rr1.googlevideo.com/d.mp4"}]
    clip = tiktok.Clip("yt:1", 10, [*outside, inside], hosts=("googlevideo.com",), source="youtube")
    assert [v.video for v in asyncio.run(tiktok.versions(None, clip))] == [inside]

    def handle(req):
        return httpx.Response(200, json={"code": 0, "data": {"images": [
            "https://127.0.0.1/p/1.jpg", "https://v1.tiktokcdn.com.evil.example/p/2.jpg", "https://v1.tiktokcdn.com/p/3.jpg"]}})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
            return await tiktok.fetch(http, URL)
    monkeypatch.setattr(download, "_addresses", lambda host: asyncio.sleep(0, ["93.184.216.34"]))
    assert asyncio.run(go()) == ["https://v1.tiktokcdn.com/p/3.jpg"]
