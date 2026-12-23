"""Group video links' guard (clipguard.py): yt-dlp's connections pinned to the address checked, each source's breaker:
what counts as its outage and what doesn't, and the failures' log lines with no link and no ids."""
from __future__ import annotations

import asyncio
import socket
import time
from threading import Event

import httpx
import pytest

from kbtu import bot_groups, download, tiktok
from test_tiktok import CFG, CLIP, _file_format, FORMAT, _fresh, _msg, _patch, REEL, _routes, SHORT, _Telegram, URL, VIDEO, _ytdlp_error  # noqa: F401  (_fresh: autouse)


def test_ytdlp_connections_are_pinned(monkeypatch):
    """yt-dlp's own requests (its downloads, every redirect hop, extraction too) reach only public addresses, and in a
    download only the source's hosts: a refused hop never gets a connection."""
    import http.server
    import threading

    hits = []

    class Hop(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append((self.server.server_port, self.path))
            self.send_response(302)
            self.send_header("Location", self.server.location)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args):
            pass

    servers = [http.server.ThreadingHTTPServer(("127.0.0.1", 0), Hop) for _ in range(2)]
    for s in servers:
        threading.Thread(target=s.serve_forever, daemon=True).start()
    first, inner = (s.server_port for s in servers)
    names = {"a.googlevideo.com": "127.0.0.1", "b.googlevideo.com": "127.0.0.2", "evil.example": "10.1.2.3"}
    real_resolve, real_public = socket.getaddrinfo, download.public
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, *a, **kw: real_resolve(names.get(host, host), *a, **kw))
    monkeypatch.setattr(download, "public", lambda a: a == "127.0.0.1" or real_public(a))  # the first hop stands for a CDN

    def get(url):
        with tiktok._downloader() as dl:
            dl.urlopen(url).read()

    async def run(url, hosts):
        with pytest.raises(Exception) as caught:
            await tiktok._threaded(asyncio.Semaphore(1), 10, get, url, hosts=hosts)
        return caught.value

    try:
        for location, why in ((f"http://localhost:{inner}/", "host not allowed"),
                              (f"http://127.0.0.1:{inner}/", "host not allowed"),
                              (f"http://b.googlevideo.com:{inner}/", "address not public")):
            servers[0].location = location
            hits.clear()
            error = asyncio.run(run(f"http://a.googlevideo.com:{first}/v", ("googlevideo.com",)))
            assert why in str(error) and hits == [(first, "/v")]
        hits.clear()
        error = asyncio.run(run(f"http://evil.example:{inner}/", ()))  # extraction: any host, public addresses only
        assert "address not public" in str(error) and not hits
    finally:
        for s in servers:
            s.shutdown()
            s.server_close()


def test_ytdlp_guard_is_installed():
    """The guard wraps the pinned yt-dlp's and urllib3's connection functions: if an upgrade moves them, this fails."""
    import urllib3.util.connection
    from yt_dlp.networking import _urllib
    from yt_dlp.utils import Popen
    tiktok._downloader().close()
    assert urllib3.util.connection.create_connection.guarded and _urllib.create_connection.guarded
    assert Popen.communicate_or_kill.guarded
    tiktok._guard()  # once only
    assert not getattr(urllib3.util.connection.create_connection.__closure__[0].cell_contents, "guarded", False)
    dl = tiktok._downloader()
    from yt_dlp.postprocessor.ffmpeg import FFmpegPostProcessor
    assert not FFmpegPostProcessor(dl).available  # yt-dlp never runs an ffmpeg of its own
    dl.close()


def test_breaker_rests_a_failing_source_and_tries_it_again(media_dns, monkeypatch, caplog):
    now = [1000.0]
    _patch(monkeypatch, "_clock", lambda: now[0])
    hits, status = [], [503]
    entered, release = asyncio.Event(), asyncio.Event()

    async def handle(req):
        hits.append(1)
        if status[0] == "slow":
            entered.set()
            await asyncio.wait_for(release.wait(), 2)
            return httpx.Response(200, json={"code": -1})
        return httpx.Response(status[0], json={"code": 0, "data": {"play": "https://v1.tiktokcdn.com/v.mp4", "size": 10}})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
            get = lambda: tiktok.fetch(http, URL)  # noqa: E731
            for _ in range(tiktok.FAILURES):
                with pytest.raises(tiktok.SourceDown):
                    await get()
            with pytest.raises(tiktok.Paused):
                await get()
            assert len(hits) == tiktok.FAILURES
            now[0] += tiktok.REST - 1
            with pytest.raises(tiktok.Paused):
                await get()
            now[0] += 2  # rested: one request tries; it fails, and the source rests again
            with pytest.raises(tiktok.SourceDown):
                await get()
            with pytest.raises(tiktok.Paused):
                await get()
            assert len(hits) == tiktok.FAILURES + 1
            now[0] += tiktok.REST + 1  # while one tries, the others don't
            status[0] = "slow"
            trial = asyncio.create_task(get())
            await asyncio.wait_for(entered.wait(), 2)
            with pytest.raises(tiktok.Paused):
                await get()
            release.set()
            assert await trial is None  # an answer (here: nothing to send) closes it
            status[0] = 200
            assert isinstance(await get(), tiktok.Clip)
            assert len(hits) == tiktok.FAILURES + 3
            # a trial that never reports (cancelled) can't keep the source shut for good
            for _ in range(tiktok.FAILURES):
                status[0] = 503
                with pytest.raises(tiktok.SourceDown):
                    await get()
            now[0] += tiktok.REST + 1
            status[0] = "slow"
            entered.clear()
            release.clear()
            trial = asyncio.create_task(get())
            await asyncio.wait_for(entered.wait(), 2)
            trial.cancel()
            with pytest.raises(asyncio.CancelledError):
                await trial
            now[0] += tiktok.REST + 1
            status[0] = 200
            assert await get()
    asyncio.run(go())
    assert [m for m in caplog.messages if "rests" in m] == [f"group video: tikwm rests {tiktok.REST}s"] * 2


def test_breaker_per_source_and_silent(monkeypatch, caplog):
    caplog.set_level("INFO", logger="uvicorn.error")
    calls = []

    def extract(match):
        calls.append(match[0])
        raise RuntimeError("source down")
    _patch(monkeypatch, "_extract", extract)
    for _ in range(tiktok.FAILURES):
        with pytest.raises(RuntimeError):
            asyncio.run(tiktok.fetch(None, SHORT))
    with pytest.raises(tiktok.Paused):
        asyncio.run(tiktok.fetch(None, SHORT))
    with pytest.raises(RuntimeError):  # Instagram is another source
        asyncio.run(tiktok.fetch(None, REEL))
    assert len(calls) == tiktok.FAILURES + 1
    http = _Telegram()
    asyncio.run(bot_groups._tiktok(CFG, http, _msg(31, SHORT), SHORT))
    assert [m for m, _, _ in http.calls] == ["sendChatAction"] and _routes(caplog) == ["Paused"]  # no words to anyone


def test_what_counts_as_an_outage():
    assert not tiktok._outage(_ytdlp_error("private"))
    assert not any(tiktok._outage(_ytdlp_error(code)) for code in ("403", "404", "410"))
    assert all(tiktok._outage(_ytdlp_error(kind)) for kind in ("429", "500", "503", "network", "broken"))
    assert tiktok._outage(TimeoutError()) and tiktok._outage(tiktok.SourceDown("x")) and tiktok._outage(RuntimeError())


def test_a_bad_link_never_rests_a_source(monkeypatch):
    """Private, deleted, age-gated links: nothing to send, and the source is fine (one person can't shut it)."""
    calls = []

    def extract(match):
        calls.append(1)
        raise _ytdlp_error("private" if len(calls) % 2 else "404")
    _patch(monkeypatch, "_extract", extract)
    for _ in range(3 * tiktok.FAILURES):
        assert asyncio.run(tiktok.fetch(None, REEL)) is None
    assert len(calls) == 3 * tiktok.FAILURES and tiktok._health["instagram"] == (0, 0.0)


def test_our_own_queue_is_not_a_source_failure(monkeypatch):
    """Seven links at once on a healthy source: they wait for the two extraction slots, and none of that waiting is
    the source's time or its failure."""
    _patch(monkeypatch, "_extractors", asyncio.Semaphore(2))
    _patch(monkeypatch, "EXTRACT_SECONDS", 0.3)

    def extract(match):
        time.sleep(0.2)
        return None
    _patch(monkeypatch, "_extract", extract)

    async def go():
        return await asyncio.gather(*(tiktok.fetch(None, SHORT) for _ in range(7)))
    assert asyncio.run(go()) == [None] * 7 and tiktok._health["youtube"] == (0, 0.0)


def test_a_cancelled_call_is_not_counted(monkeypatch):
    async def go():
        loop = asyncio.get_running_loop()
        entered, release = asyncio.Event(), Event()

        def extract(match):
            loop.call_soon_threadsafe(entered.set)
            release.wait(5)

        _patch(monkeypatch, "_extract", extract)
        job = asyncio.create_task(tiktok.fetch(None, SHORT))
        try:
            await asyncio.wait_for(entered.wait(), 2)
            job.cancel()  # the reply's own deadline, or a shutdown
            with pytest.raises(asyncio.CancelledError):
                await job
        finally:
            release.set()
    for _ in range(tiktok.FAILURES + 1):
        asyncio.run(go())
    assert tiktok._health.get("youtube", (0, 0.0))[0] == 0


def test_ytdlp_download_failures_count_once_per_clip(monkeypatch):
    from yt_dlp import YoutubeDL
    outcome = []

    def transfer(dl, path, info):
        raise outcome[0]
    monkeypatch.setattr(YoutubeDL, "dl", transfer)
    clip = lambda: tiktok.Clip("yt:1", 10, [], hosts=("googlevideo.com",), source="youtube")  # noqa: E731
    version = tiktok.Version(_file_format("v"))
    for gone in (tiktok.TooLarge("big"), _ytdlp_error("403"), _ytdlp_error("private")):  # this video, not the source
        outcome[:] = [gone]
        assert asyncio.run(tiktok.prepare_upload(None, clip(), version)) is None
    assert tiktok._health["youtube"] == (0, 0.0)
    outcome[:] = [_ytdlp_error("network")]
    one = clip()
    for _ in range(tiktok.FAILURES + 2):  # every version of one clip fails: one failure, never Paused mid-reply
        assert asyncio.run(tiktok.prepare_upload(None, one, version)) is None
    assert tiktok._health["youtube"][0] == 1
    for _ in range(tiktok.FAILURES - 1):
        assert asyncio.run(tiktok.prepare_upload(None, clip(), version)) is None
    with pytest.raises(tiktok.Paused):
        asyncio.run(tiktok.prepare_upload(None, clip(), version))


def test_a_resting_source_still_lets_a_later_version_go_by_url(monkeypatch, caplog):
    caplog.set_level("INFO", logger="uvicorn.error")
    big = {**_file_format("big", 1080, 1920), "protocol": "https", "filesize": tiktok.URL_BYTES + 1}
    small = {**_file_format("small"), "protocol": "https"}
    got = tiktok.Clip("yt:aB1234567_-", 10, [small, big], hosts=("googlevideo.com",), source="youtube")

    async def fetch(http, url):
        return got
    _patch(monkeypatch, "fetch", fetch)
    tiktok._health["youtube"] = (tiktok.FAILURES, time.monotonic() + 3600)
    http = _Telegram()
    asyncio.run(bot_groups._tiktok(CFG, http, _msg(31, SHORT), SHORT))
    assert [b["video"] for b, _ in http.said("sendVideo")] == [small["url"]] and _routes(caplog) == ["url"]


def test_a_format_available_only_past_the_deadline_is_skipped(monkeypatch):
    from yt_dlp import YoutubeDL
    monkeypatch.setattr(YoutubeDL, "dl", lambda *a: pytest.fail("yt-dlp would sleep until it is available"))
    later = tiktok.Version({**_file_format("v"), "available_at": time.time() + 3600})
    assert asyncio.run(tiktok._threaded(asyncio.Semaphore(1), 5, tiktok.upload, later)) is None


def test_a_slow_tiktok_download_leaves_the_remux_its_time(monkeypatch):
    _patch(monkeypatch, "DOWNLOAD_SECONDS", 0.3)
    _patch(monkeypatch, "REMUX_SECONDS", 0.5)
    remux = [0.1]

    async def fetch(http, url, hosts, cap, **kw):
        await asyncio.sleep(0.2)  # most of the download's time
        return VIDEO

    def upload(version, data):
        time.sleep(remux[0])
        return VIDEO, b"", {}
    monkeypatch.setattr(download, "fetch", fetch)
    _patch(monkeypatch, "upload", upload)
    assert asyncio.run(tiktok.prepare_upload(None, CLIP, tiktok.Version(FORMAT))) == (VIDEO, b"", {})
    remux[0] = 0.8  # a remux out of time: this version gives None, the next one is still tried
    assert asyncio.run(tiktok.prepare_upload(None, CLIP, tiktok.Version(FORMAT))) is None


def test_the_guard_covers_every_handler_and_ignores_proxies(monkeypatch):
    from yt_dlp.networking import _requests, _websockets
    from yt_dlp.networking.common import _REQUEST_HANDLERS
    with tiktok._downloader() as dl:
        assert dl.params["proxy"] == ""  # HTTPS_PROXY / ALL_PROXY from the environment never apply
    assert _requests.create_connection.guarded and _websockets.create_connection.guarded
    monkeypatch.setitem(_REQUEST_HANDLERS, "CurlCFFI", object)  # e.g. curl_cffi installed: its own sockets
    with pytest.raises(RuntimeError):
        tiktok._downloader()


def test_failures_log_no_link_and_no_ids(monkeypatch, caplog):
    caplog.set_level("DEBUG")
    secret = "https://vm.tiktok.com/ZSecret9/"

    async def fetch(http, url):
        raise tiktok.SourceDown("tikwm")
    _patch(monkeypatch, "fetch", fetch)
    msg = _msg(7777123, secret, mid=4242, chat={"type": "group", "id": -100987654})
    for _ in range(3):
        asyncio.run(bot_groups._tiktok(CFG, _Telegram(), msg, secret))
    _patch(monkeypatch, "REPLY_SECONDS", 0.05)
    _patch(monkeypatch, "fetch", lambda http, url: asyncio.sleep(1))
    asyncio.run(bot_groups._tiktok(CFG, _Telegram(), msg, secret))
    for _ in range(tiktok.FAILURES):
        tiktok._report("tikwm", False)
    assert caplog.messages and all(x not in caplog.text for x in ("ZSecret9", "7777123", "100987654", "4242"))
