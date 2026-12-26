"""Group video links (tiktok.py's file-id cache, bot_groups): a video uploaded once and reused in every chat, a
stale file id fetched again, a timeout that never replies twice, and the update loop never waiting on a video."""
from __future__ import annotations

import asyncio
import dataclasses
from pathlib import Path

import httpx
import pytest

from kbtu import bot_ears, bot_groups, bot_video, db, tiktok
from test_core import env  # noqa: F401  (env: the fixture)
from test_tiktok import CLIP, _drain, _file_format, FORMAT, _fresh, _Http, _msg, _patch, REEL, _Resp, SHORT, _source, URL, VIDEO, YT  # noqa: F401  (_fresh: autouse)


@pytest.mark.parametrize("cache_route", ["url", "upload"])
def test_send_once_then_reuse_across_chats(env, monkeypatch, cache_route, caplog):
    _, cfg = env
    attempts, resolved, uploaded = [], [], []
    async def fetch(http, url):
        resolved.append(url)
        return CLIP

    async def upload(http, clip, version):
        uploaded.append(version)
        return VIDEO, b"jpeg", {**FORMAT, "duration": 14}

    class Telegram(_Http):
        async def post(self, url, json=None, data=None, files=None, **_):
            if url.endswith("/sendChatAction"):
                raise httpx.ConnectError("action failed")
            attempts.append((json or data, files))
            if json and json["video"] == FORMAT["url"] and cache_route == "upload":
                return _Resp({"ok": False}, 400)
            return _Resp({"ok": True, "result": {"video": {"file_id": "cached-file"}}})

    _patch(monkeypatch, "fetch", fetch)
    _patch(monkeypatch, "prepare_upload", upload)
    caplog.set_level("INFO", logger="uvicorn.error")
    http = Telegram()
    for mid, url in enumerate((URL, URL + "?tracking=1", "https://www.tiktok.com/@x/video/123"), start=10):
        msg = _msg(31, url, mid=mid, chat={"type": "group", "id": -mid})
        asyncio.run(bot_video._tiktok(cfg, http, msg, url))
    assert resolved == [URL] and len(uploaded) == int(cache_route == "upload")
    if uploaded:
        body, files = attempts[1]
        assert body["height"] == 1280 and files["thumbnail"][1] == b"jpeg" and files["video"][1] == VIDEO
    assert [(b["chat_id"], b["reply_parameters"]["message_id"], b["video"]) for b, _ in attempts[-2:]] == [
        (-11, 11, "cached-file"), (-12, 12, "cached-file")]
    assert [line.split()[2] for line in caplog.messages] == [cache_route, "cache", "cache"]
    assert all(line.startswith("group video ") and float(line.split()[-1][:-1]) >= 0 for line in caplog.messages)
    assert all(x not in caplog.text for x in (URL, "v1.tiktokcdn.com", "cached-file", "tracking"))


def test_lru_and_video_ids(monkeypatch):
    _patch(monkeypatch, "CACHE_SIZE", 2)
    assert tiktok.key(YT) == tiktok.key(SHORT) != tiktok.key(REEL)
    assert tiktok.key(REEL) == tiktok.key(REEL.replace("/reel/", "/p/"))
    tiktok.remember("a", "one", 10)
    tiktok.remember("b", "two", 20)
    assert tiktok.cached("a") == ("one", 10)
    tiktok.remember("c", "three", 30)
    assert not tiktok.cached("b") and len(tiktok._files) == 2


def test_large_video_skips_remote_fetch_and_checks_actual_size(env, monkeypatch):
    _, cfg = env
    from yt_dlp import YoutubeDL
    _patch(monkeypatch, "URL_BYTES", 10)
    _patch(monkeypatch, "MAX_BYTES", len(VIDEO) - 1)
    touched = []
    def transfer(dl, path, info):
        touched.append(info["format_id"])
        Path(path).write_bytes(VIDEO)
        return True, True
    monkeypatch.setattr(YoutubeDL, "dl", transfer)
    hd = _file_format("hd", 1080, 1920, filesize_approx=50)
    _, ((body, _),) = _source(monkeypatch, cfg, SHORT, {"formats": [hd, _file_format("smaller", filesize=8)]})
    assert touched == ["hd"] and body["video"].endswith("/smaller.mp4")
    with pytest.raises(ValueError):
        tiktok._limit({"downloaded_bytes": len(VIDEO)})


def test_timeout_does_not_duplicate_a_reply(env, monkeypatch):
    _, cfg = env
    class Telegram(_Http):
        async def post(self, url, **kw):
            if url.endswith("/sendVideo"):
                self.calls.append(("sendVideo", kw["json"], None))
                raise httpx.ReadTimeout("reply may already have arrived")
            return await super().post(url, **kw)
    async def fetch(http, url):
        return CLIP
    _patch(monkeypatch, "fetch", fetch)
    _patch(monkeypatch, "upload", lambda *args: pytest.fail("ambiguous Telegram result"))
    http = Telegram()
    asyncio.run(bot_video._tiktok(cfg, http, _msg(31), URL))
    assert len(http.said("sendVideo")) == 1 and not tiktok.cached(tiktok.key(URL))


def test_checkout_is_answered_even_if_video_admission_cannot_open_db(env, monkeypatch):
    import sqlite3
    from test_stars import checkout

    _, cfg = env
    cfg = dataclasses.replace(cfg, tiktok=True)
    http = _Http([checkout("video-batch"), {"update_id": 2, "message": _msg(31, SHORT)}])

    def broken(_):
        raise sqlite3.OperationalError("unavailable")

    monkeypatch.setattr(db, "connect", broken)
    async def go():
        with pytest.raises(sqlite3.OperationalError):
            await bot_ears.hear(cfg, http, 0)
        await _drain()

    asyncio.run(go())
    assert http.said("answerPreCheckoutQuery") and not http.said("sendChatAction")


def test_links_start_while_earlier_updates_and_other_links_wait(env, monkeypatch):
    _, cfg = env
    cfg = dataclasses.replace(cfg, tiktok=True)
    async def go():
        ready = asyncio.Event()
        release = asyncio.Event()
        started = []
        async def fetch(http, url):
            started.append(url)
            if len(started) == 2:
                ready.set()
            await release.wait()
            return CLIP

        async def group(cfg, http, con, msg):
            if msg["message_id"] == 1:
                async with asyncio.timeout(3):
                    await ready.wait()
                assert len(http.said("sendChatAction")) == 2
                release.set()

        _patch(monkeypatch, "fetch", fetch)
        monkeypatch.setattr(bot_groups, "_group", group)
        updates = [{"update_id": i, "message": _msg(31, url, mid=i)} for i, url in enumerate(("other", SHORT, REEL), 1)]
        http = _Http(updates)
        try:
            assert await bot_ears.hear(cfg, http, 0) == 4
            assert started == [SHORT, REEL] and release.is_set()
            # An unconfirmed batch can be delivered twice.
            http.updates = updates
            await bot_ears.hear(cfg, http, 0)
            assert started == [SHORT, REEL]
        finally:
            release.set()
            await _drain()
    asyncio.run(go())


def test_link_arriving_during_a_slow_batch(env, monkeypatch):
    _, cfg = env
    cfg = dataclasses.replace(cfg, tiktok=True)
    monkeypatch.setattr(bot_ears, "PEEK", 0.01)
    async def go():
        sent = asyncio.Event()
        first = {"update_id": 1, "message": _msg(31, "other")}
        later = {"update_id": 2, "message": _msg(31, SHORT, mid=8)}
        class Telegram(_Http):
            async def get(self, url, params, **kw):
                updates = [first, later] if not params["timeout"] else ([first] if not params["offset"] else [later])
                return _Resp({"ok": True, "result": updates})

        async def fetch(http, url):
            sent.set()
            return CLIP

        async def group(cfg, http, con, msg):
            if msg is first["message"]:
                await asyncio.wait_for(sent.wait(), 3)

        _patch(monkeypatch, "fetch", fetch)
        monkeypatch.setattr(bot_groups, "_group", group)
        http = Telegram()
        assert await bot_ears.hear(cfg, http, 0) == 2 and sent.is_set()
        assert await bot_ears.hear(cfg, http, 2) == 3
        await _drain()
        assert len(http.said("sendVideo")) == 1
    asyncio.run(go())


def test_stale_file_id_resolves_again_and_respects_short_host_limit(env, monkeypatch):
    _, cfg = env
    class Telegram(_Http):
        async def post(self, url, **kw):
            r = await super().post(url, **kw)
            return _Resp({"ok": False}, 400) if kw.get("json", {}).get("video") == "expired" else r
    async def fetch(http, url):
        return tiktok.Clip(tiktok.key(SHORT), 180, [FORMAT])
    _patch(monkeypatch, "fetch", fetch)
    http = Telegram()
    tiktok.remember(tiktok.key(SHORT), "expired", 180)
    asyncio.run(bot_video._tiktok(cfg, http, _msg(31, YT), YT))
    assert not http.said("sendVideo")
    asyncio.run(bot_video._tiktok(cfg, http, _msg(31, SHORT), SHORT))
    assert [b["video"] for b, _ in http.said("sendVideo")] == ["expired", FORMAT["url"]]
    assert not tiktok.cached(tiktok.key(SHORT))
