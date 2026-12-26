"""The Minecraft server's place in the Forum (FORUM_MC=1): a build is a forum post under the server's own head line (its
coordinates), read in a feed of its own and left out of the whole feed and of the tab's dot. The AI and Telegram are mocked."""
from __future__ import annotations

import dataclasses

from kbtu import db
from test_core import env, login, tma  # noqa: F401  (env: the fixture)
from test_fchan_replies import clock
from test_fchannel import setup, tick
from test_tgcomments import Telegram

HEAD = "\u26cf KBTU SMP \u00b7 X 120 Y 64 Z -340 \u00b7 \u041d\u0435\u0437\u0435\u0440"
SPOT = {"x": 120, "y": 64, "z": -340, "world": "nether"}


def test_a_build_keeps_its_place_and_its_own_feed(env, monkeypatch):
    c, cfg, said, seen = setup((None, dataclasses.replace(env[1], forum_mc=True)), monkeypatch)
    con = db.connect(cfg.db_path)
    t = clock(monkeypatch)
    tg = Telegram()
    login(c, 1, "ann")
    login(c, 2, "bob")
    assert c.get("/api/me", headers=tma(1)).json()["forumMc"] is True
    assert c.post("/api/forum-posts", headers=tma(2), json={"body": "Hello everyone"}).status_code == 200
    tick(cfg, tg, con)
    p = c.post("/api/forum-posts", headers=tma(1), json={"body": "My castle, come and see", "topic": "mc", "mc": SPOT})
    assert p.status_code == 200, p.text
    pid, body = p.json()["id"], HEAD + "\n\nMy castle, come and see"
    assert p.json()["body"] == body
    assert seen[-1] == body  # the AI reads the place with the words
    assert tuple(con.execute("SELECT topic, status FROM fchan_posts WHERE id = ?", (pid,)).fetchone()) == ("mc", "live")

    def feed(uid: int, q: str = "") -> list[tuple]:
        r = c.get(f"/api/forum-posts/feed/page?order=new{q}", headers=tma(uid))
        assert r.status_code == 200, r.text
        return [(x["body"], x["topic"]) for x in r.json()["posts"]]
    # on its way: in its own feed to its author alone, never in the whole one
    assert feed(1, "&tag=mc") == [(body, "mc")] and feed(2, "&tag=mc") == []
    assert feed(1) == [("Hello everyone", None)]
    tick(cfg, tg, con)
    assert feed(2, "&tag=mc") == [(body, "mc")]
    assert feed(2) == feed(1) == [("Hello everyone", None)]
    # the tab's dot is the whole feed's: the build lights nothing
    hello = c.get("/api/forum-posts/feed/page?order=new", headers=tma(2)).json()["posts"][0]["msg"]
    assert c.get("/api/forum-posts/visit", headers=tma(2)).json()["latest"] == hello
    assert con.execute("SELECT tg_msg FROM fchan_posts WHERE id = ?", (pid,)).fetchone()[0] > hello
    # it is a forum post like any other: a reaction, and an edit that keeps the place
    assert c.put(f"/api/forum-posts/{pid}/react", headers=tma(2), json={"emoji": "\U0001f525"}).json()["hearts"] == 1
    t[0] += 700
    assert c.post(f"/api/forum-posts/{pid}/edit", headers=tma(1), json={"body": "My castle, now with a moat"}).status_code == 200
    assert con.execute("SELECT body FROM fchan_posts WHERE id = ?", (pid,)).fetchone()[0] == HEAD + "\n\nMy castle, now with a moat"

    # the place is the server's line: whole numbers inside the world's border, a world it knows, never with a poll
    for bad in (None, {}, {**SPOT, "x": 1.5}, {**SPOT, "y": True}, {**SPOT, "z": "7"}, {**SPOT, "x": 30_000_001}, {**SPOT, "world": "moon"}):
        r = c.post("/api/forum-posts", headers=tma(2), json={"body": "A farm by the river", "topic": "mc", "mc": bad})
        assert r.status_code == 400, bad
    r = c.post("/api/forum-posts", headers=tma(2), json={"body": "Which base is better?", "topic": "mc", "mc": SPOT, "poll": {"options": ["Mine", "Yours"], "days": 1}})
    assert r.status_code == 400
    assert c.post("/api/forum-posts", headers=tma(2), json={"body": "A farm by the river", "topic": "mc", "mc": {**SPOT, "world": "overworld"}}).json()["body"] \
        == "\u26cf KBTU SMP \u00b7 X 120 Y 64 Z -340\n\nA farm by the river"
    con.close()


def test_off_by_default(env, monkeypatch):
    c, cfg, said, _ = setup(env, monkeypatch)
    assert not cfg.forum_mc
    login(c, 1, "ann")
    assert "forumMc" not in c.get("/api/me", headers=tma(1)).json()
    assert c.post("/api/forum-posts", headers=tma(1), json={"body": "My castle, come and see", "topic": "mc", "mc": SPOT}).status_code == 400
    assert c.get("/api/forum-posts/feed/page?order=new&tag=mc", headers=tma(1)).json()["posts"] == []
