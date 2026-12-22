"""Club TikTok feeds: bounded flat yt-dlp reads, JSON-only fallback, hourly retries and unchanged club posts.
Provider responses use made-up club data; no network."""
from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

import pytest

from kbtu import download, tiktokfeed
from test_core import env, login, tma  # noqa: F401  (env: the fixture)
from test_youtube import _club, _thumb, _web

DAY = 86400
LIST = "https://www.tikwm.com/api/user/posts?unique_id=@kbtuchess"


@pytest.fixture(autouse=True)
def no_live_extractor(monkeypatch):
    original = tiktokfeed._extract
    def unavailable(h):
        raise RuntimeError("extractor unavailable")
    monkeypatch.setattr(tiktokfeed, "_extract", unavailable)
    return original


def _playlist():
    """Synthetic flat-playlist sample; replace with a sanitized live recording when network access is available."""
    return json.loads((Path(__file__).parent / "fixtures/tiktok-playlist.json").read_text())


def _list(videos: list[tuple[str, str, int]], code: int = 0) -> bytes:
    """tikwm's answer for a profile: (video id, caption, created) each."""
    return json.dumps({"code": code, "msg": "success", "data": {"videos": [
        {"video_id": v, "title": t, "create_time": at, "cover": f"https://www.tikwm.com/video/cover/{v}.webp"} for v, t, at in videos]}}).encode()


def _sweep(cfg, con) -> int:
    return asyncio.run(tiktokfeed.sweep(cfg, None, con))


def test_profile_links_and_the_list():
    assert tiktokfeed.handle("https://www.tiktok.com/@KBTU.Chess?lang=ru") == "kbtu.chess"
    assert tiktokfeed.handle("https://tiktok.com/@kbtu_chess/") == "kbtu_chess"
    for no in ("https://www.tiktok.com/@kbtu/video/7300000000000000000", "https://vm.tiktok.com/ZMabc/", "http://www.tiktok.com/@kbtu",
               "https://tiktok.com.evil.kz/@kbtu", "https://www.youtube.com/@kbtu"):
        assert tiktokfeed.handle(no) is None, no
    got = tiktokfeed.parse_list(_list([("7300000000000000001", "Old", 100), ("7300000000000000002", "New\nmore", 200), ("bad", "x", 300)]))
    assert [v["id"] for v in got] == ["7300000000000000002", "7300000000000000001"] and got[0]["cover"].startswith("https://www.tikwm.com/")
    assert tiktokfeed.parse_list(_list([], code=-1)) is None and tiktokfeed.parse_list(b"<html>") is None
    evil = json.loads(_list([("7300000000000000003", "x", 1)]))
    evil["data"]["videos"][0]["cover"] = "https://evil.example/x.jpg"
    assert tiktokfeed.parse_list(json.dumps(evil).encode())[0]["cover"] is None


def test_new_videos_become_the_club_posts(env, monkeypatch):
    c, cfg, con, oid = _club(env, ["https://www.youtube.com/watch?v=abcdefghijk", "https://www.tiktok.com/@kbtuchess"])
    login(c, 1, "ann")
    now = int(time.time())
    recent = [(f"73000000000000001{n:02d}", f"Game {n}\nfull story {n}", now - (n + 1) * 3600) for n in range(7)]
    old = [("7200000000000000000", "Old", now - 40 * DAY)]
    _web(monkeypatch, {LIST: _list(recent + old), "https://www.tikwm.com/video/cover/": _thumb()})
    monkeypatch.setattr(tiktokfeed, "GAP", 0)
    assert _sweep(cfg, con) == 5  # a round takes the newest 5
    posts = c.get(f"/api/posts?scope=org:{oid}", headers=tma(1)).json()
    assert [p["title"] for p in posts] == [f"Game {n}" for n in range(5)]
    assert posts[0]["body"] == "Game 0\nfull story 0\n\nhttps://www.tiktok.com/@kbtuchess/video/7300000000000000100"
    assert posts[0]["photo"] and all(p["sourceKind"] == "tiktok" for p in posts)
    assert not con.execute("SELECT 1 FROM bot_outbox").fetchone()
    assert _sweep(cfg, con) == 3  # then the rest of the list, however old (a club's whole video list comes in)
    assert _sweep(cfg, con) == 0  # nothing new, nothing twice
    # the link taken off: its posts go down
    con.execute("UPDATE orgs SET links = '[]' WHERE id = ?", (oid,))
    assert _sweep(cfg, con) == 0 and c.get(f"/api/posts?scope=org:{oid}", headers=tma(1)).json() == []


def test_failed_profile_retries_next_sweep_without_advancing_cursor(env, monkeypatch, caplog):
    _, cfg, con, oid = _club(env, ["https://www.tiktok.com/@kbtuchess"])
    asked: list[str] = []
    _web(monkeypatch, {LIST: b"<html><title>Just a moment...</title></html>"}, asked)
    assert _sweep(cfg, con) == 0 and len(asked) == 1
    assert not con.execute("SELECT 1 FROM tt_accounts WHERE org_id = ?", (oid,)).fetchone()
    assert _sweep(cfg, con) == 0 and len(asked) == 2
    assert "yt-dlp RuntimeError" in caplog.text and "no usable JSON; retry next hour" in caplog.text
    # Rows left by the old reader's HTML-as-unknown bug must not wait a day either.
    tiktokfeed.feed.read(con, oid, "kbtuchess", None)
    assert _sweep(cfg, con) == 0 and len(asked) == 3
    assert con.execute("SELECT seen_until FROM tt_accounts").fetchone()[0] is None
    _web(monkeypatch, {LIST: None}, asked)
    con.execute("DELETE FROM tt_accounts")
    assert _sweep(cfg, con) == 0 and not con.execute("SELECT 1 FROM tt_accounts").fetchone()  # no answer: nothing recorded
    assert download.allowed("https://p16-sign.tiktokcdn.com/x.jpg", tiktokfeed.COVERS)


def test_flat_playlist_sample():
    got = tiktokfeed.parse_playlist(_playlist())
    assert [v["id"] for v in got] == ["7300000000000000002", "7300000000000000001"]
    assert got[0] == {"id": "7300000000000000002", "caption": "Chess night\nJoin our club", "at": 1797076800,
                      "cover": "https://p16-sign.tiktokcdn.com/club-cover.jpeg"}
    assert got[1]["caption"] == "Training" and got[1]["at"] == 1796947200
    assert got[1]["cover"] == "https://p16-sign.tiktokcdn-eu.com/club-training.jpeg"
    assert tiktokfeed.parse_playlist({"entries": []}) == []
    for bad in (None, [], {"entries": None}, {"entries": [None, {}, {"id": "bad"}]}):
        assert tiktokfeed.parse_playlist(bad) is None
    doc = _playlist()
    doc["entries"][0]["thumbnail"] = "https://evil.example/cover.jpg"
    doc["entries"][0]["thumbnails"] = [{"url": "https://tiktokcdn.com.evil.example/cover.jpg"}]
    assert tiktokfeed.parse_playlist(doc)[0]["cover"] is None
    for at in (True, "123", float("inf"), float("nan"), -1, int(time.time()) + DAY):
        doc["entries"][0]["timestamp"] = at
        assert len(tiktokfeed.parse_playlist(doc)) == 1


def test_extraction_is_flat_small_and_never_downloads(monkeypatch, no_live_extractor):
    class Downloader:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def extract_info(self, url, *, download):
            assert url == "https://www.tiktok.com/@kbtuchess" and download is False
            return _playlist()

    def downloader(**options):
        assert options["extract_flat"] == "in_playlist" and options["playlistend"] == 30
        assert options["skip_download"] and not options["noplaylist"] and not options["ignoreerrors"]
        assert options["socket_timeout"] == 10 and options["extractor_retries"] == 0
        return Downloader()

    # The autouse fixture blocks live extraction; use the original implementation for this contract check.
    monkeypatch.setattr(tiktokfeed, "_downloader", downloader)
    assert no_live_extractor("kbtuchess") == tiktokfeed.parse_playlist(_playlist())


def test_ytdlp_posts_and_admin_counts_without_tikwm(env, monkeypatch):
    c, cfg, con, oid = _club(env, ["https://www.tiktok.com/@kbtuchess"])
    login(c, 1, "ann")
    doc = _playlist()
    doc["entries"][0]["timestamp"] = int(time.time()) - 3600
    doc["entries"][1]["timestamp"] = int(time.time()) - 7200
    monkeypatch.setattr(tiktokfeed, "_extract", lambda h: tiktokfeed.parse_playlist(doc))
    asked = []
    _web(monkeypatch, {"https://p16-sign.tiktokcdn": _thumb()}, asked)
    assert _sweep(cfg, con) == 2
    assert tiktokfeed.feed.tally(con) == {"links": 1, "read": 1, "found": 1, "posts": 2}
    posts = c.get(f"/api/posts?scope=org:{oid}", headers=tma(1)).json()
    assert posts[0]["title"] == "Chess night"
    assert posts[0]["body"] == "Chess night\nJoin our club\n\nhttps://www.tiktok.com/@kbtuchess/video/7300000000000000002"
    assert all(p["sourceKind"] == "tiktok" and p["photo"] for p in posts)
    assert _sweep(cfg, con) == 0
    assert not any("tikwm" in url for url in asked)
    assert not con.execute("SELECT 1 FROM bot_outbox").fetchone()


def test_extractor_deadline_uses_json_fallback(monkeypatch, caplog):
    async def stalled(gate, seconds, fn, h, **kw):
        assert kw["hosts"] == ("tiktok.com",)
        await asyncio.Event().wait()

    async def fetch(http, url, hosts, cap, **kw):
        assert kw["types"] == ("application/json",) and kw["seconds"] == 10
        return _list([("7300000000000000001", "Recovered", 100)])

    monkeypatch.setattr(tiktokfeed, "_threaded", stalled)
    monkeypatch.setattr(tiktokfeed, "PROFILE_SECONDS", 0.01)
    monkeypatch.setattr(download, "fetch", fetch)
    got = asyncio.run(tiktokfeed._list(None, "kbtuchess"))
    assert got[0]["caption"] == "Recovered" and "yt-dlp timeout" in caplog.text


def test_one_failure_does_not_stop_other_profiles(env, monkeypatch, caplog):
    _, cfg, con, _ = _club(env, ["https://www.tiktok.com/@kbtuchess", "https://www.tiktok.com/@kbtumusic"])
    calls, gaps = [], []

    def extract(h):
        calls.append(h)
        if h == "kbtuchess":
            raise ValueError("challenge at https://example.invalid/private-metadata")
        return []

    async def sleep(seconds):
        gaps.append(seconds)

    monkeypatch.setattr(tiktokfeed, "_extract", extract)
    monkeypatch.setattr(tiktokfeed.random, "shuffle", lambda ws: None)
    monkeypatch.setattr(tiktokfeed.asyncio, "sleep", sleep)
    _web(monkeypatch, {LIST: b"<html>challenge</html>"})
    assert _sweep(cfg, con) == 0
    assert calls == ["kbtuchess", "kbtumusic"] and gaps == [tiktokfeed.GAP]
    assert tiktokfeed.feed.tally(con) == {"links": 2, "read": 1, "found": 1, "posts": 0}
    assert "challenge or IP block" in caplog.text and "private-metadata" not in caplog.text
