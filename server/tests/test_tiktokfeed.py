"""A club's TikTok profile in its news by itself (tiktokfeed.py): its link read hourly through tikwm, each new video one
of the club's posts (caption, link, cover) tagged tiktok, first reads capped, nothing twice, an unknown handle waits a
day, a link taken off takes its posts down. A recorded (made-up) list, no network."""
from __future__ import annotations

import asyncio
import json
import time

from kbtu import download, tiktokfeed
from test_core import env, login, tma  # noqa: F401  (env: the fixture)
from test_youtube import _club, _thumb, _web

DAY = 86400
LIST = "https://www.tikwm.com/api/user/posts?unique_id=@kbtuchess"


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
    assert _sweep(cfg, con) == 5  # a first read: the newest 5 of the last 30 days
    posts = c.get(f"/api/posts?scope=org:{oid}", headers=tma(1)).json()
    assert [p["title"] for p in posts] == [f"Game {n}" for n in range(5)]
    assert posts[0]["body"] == "Game 0\nfull story 0\n\nhttps://www.tiktok.com/@kbtuchess/video/7300000000000000100"
    assert posts[0]["photo"] and all(p["sourceKind"] == "tiktok" for p in posts)
    assert not con.execute("SELECT 1 FROM bot_outbox").fetchone()
    assert _sweep(cfg, con) == 0  # nothing new, nothing twice
    # the link taken off: its posts go down
    con.execute("UPDATE orgs SET links = '[]' WHERE id = ?", (oid,))
    assert _sweep(cfg, con) == 0 and c.get(f"/api/posts?scope=org:{oid}", headers=tma(1)).json() == []


def test_unknown_handle_waits_a_day(env, monkeypatch):
    _, cfg, con, oid = _club(env, ["https://www.tiktok.com/@kbtuchess"])
    asked: list[str] = []
    _web(monkeypatch, {LIST: _list([], code=-1)}, asked)
    assert _sweep(cfg, con) == 0 and len(asked) == 1
    assert con.execute("SELECT tt_id FROM tt_accounts WHERE org_id = ?", (oid,)).fetchone()[0] is None
    assert _sweep(cfg, con) == 0 and len(asked) == 1  # tried again a day later, not each hour
    con.execute("UPDATE tt_accounts SET checked_at = checked_at - ?", (DAY + 1,))
    assert _sweep(cfg, con) == 0 and len(asked) == 2  # the day passed: asked again, still unknown
    assert _sweep(cfg, con) == 0 and len(asked) == 2  # and that failed retry waits another day too
    _web(monkeypatch, {LIST: None}, asked)
    con.execute("DELETE FROM tt_accounts")
    assert _sweep(cfg, con) == 0 and not con.execute("SELECT 1 FROM tt_accounts").fetchone()  # no answer: nothing recorded
    assert download.allowed("https://p16-sign.tiktokcdn.com/x.jpg", tiktokfeed.COVERS)
