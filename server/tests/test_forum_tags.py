"""Forum topics (ai.POST_TAGS): the moderation call names a post's topic as a second word, the post keeps it, the feed
filters by it; all of it only with FORUM_TAGS=1. The AI and Telegram are mocked."""
from __future__ import annotations

import asyncio
import dataclasses
import types

from kbtu import ai, app as server, db, llm, logic
from test_core import env, login, tma  # noqa: F401  (env: the fixture)
from test_fchan_replies import clock
from test_fchannel import setup, tick
from test_tgcomments import Telegram


def test_split_tag():
    assert ai.split_tag("ok study") == ("ok", "study")
    assert ai.split_tag("flag career") == ("flag", "career")
    assert ai.split_tag("ok") == ("ok", None)
    assert ai.split_tag("ok sports") == ("ok", None)  # not one of ours: no topic, the verdict stands
    assert ai.split_tag(None) == (None, None)


def test_screen_post_names_the_topic_in_the_same_call(monkeypatch):
    asked, answer = [], [""]

    async def chat(cfg, http, msgs, check=None, **kw):
        asked.append(msgs)
        if not check(answer[0]):
            raise llm.BadAnswers()
        return answer[0], None
    monkeypatch.setattr(llm, "chat", chat)
    on, off = types.SimpleNamespace(ai_chain="", forum_tags=True), types.SimpleNamespace(ai_chain="", forum_tags=False)
    for said, want in (("OK STUDY", "ok study"), ("ok. campus", "ok campus"), ("OK\nEVENTS.", "ok events"), ("PERSON LIFE", "person life"),
                       ("AD MARKET", "ad market"), ("OK", "ok"), ("FLAG", "flag"), ("OK, but FLAG", None), ("OK SPORTS", None),
                       ("OK STUDY CAREER", None), ("STUDY", None), ("OK, STUDY", "ok study"), ("OK - CAREER", "ok career")):
        answer[0] = said
        assert asyncio.run(ai.screen_post(on, None, "a post")) == want, said
    assert len(asked) == 13  # one request a post: the topic rides on the verdict, never a call of its own
    assert asked[0][0]["content"] == ai.POST_PROMPT + ai.TAG_PROMPT
    assert asked[0][1]["content"] == '{"post": "a post", "author": "anonymous"}'  # nothing more about the author
    asked.clear()
    answer[0] = "OK STUDY"
    assert asyncio.run(ai.screen_post(off, None, "a post")) is None  # off: a topic was never asked for
    assert asked[0][0]["content"] == ai.POST_PROMPT
    answer[0] = "OK"
    assert asyncio.run(ai.screen_post(off, None, "a post")) == "ok"


def test_feed_filters_by_topic(env, monkeypatch):
    c, cfg, said, _ = setup((None, dataclasses.replace(env[1], forum_tags=True)), monkeypatch)
    assert cfg.forum_tags
    con = db.connect(cfg.db_path)
    t = clock(monkeypatch)
    tg = Telegram()
    for uid, name in ((1, "ann"), (2, "bob"), (3, "cat"), (4, "dan")):
        login(c, uid, name)
    assert c.get("/api/me", headers=tma(1)).json()["forumTags"] is True
    posts = {}
    for uid, word, body in ((1, "ok study", "Who has the calculus notes?"), (2, "ok events", "Chess club meets on Friday"),
                            (3, "ok study", "Physics exam was hard"), (4, "ok", "Hello everyone")):
        said["word"] = word
        p = c.post("/api/forum-posts", headers=tma(uid), json={"body": body}).json()
        assert p["status"] == "live"
        posts[body] = p["id"]
        tick(cfg, tg, con)
    t[0] += 700  # my next post's pace
    said["word"] = "threat study"  # hidden by the look: its topic is kept, and it reaches nobody else's feed
    held = c.post("/api/forum-posts", headers=tma(1), json={"body": "Another calculus question", "anon": True})
    assert con.execute("SELECT status FROM fchan_posts WHERE id = ?", (held.json()["id"],)).fetchone()[0] == "hidden"
    assert con.execute("SELECT tag FROM fchan_posts WHERE id = ?", (held.json()["id"],)).fetchone()[0] == "study"

    def feed(uid: int, q: str = "") -> list[str]:
        r = c.get(f"/api/forum-posts/feed/page?order=new{q}", headers=tma(uid))
        assert r.status_code == 200, r.text
        return [(x["body"], x["tag"]) for x in r.json()["posts"]]
    assert feed(2) == [("Hello everyone", None), ("Physics exam was hard", "study"), ("Chess club meets on Friday", "events"),
                       ("Who has the calculus notes?", "study")]
    assert feed(2, "&tag=study") == [("Physics exam was hard", "study"), ("Who has the calculus notes?", "study")]
    assert feed(2, "&tag=events") == [("Chess club meets on Friday", "events")]
    assert feed(2, "&tag=career") == []
    assert [b for b, _ in feed(1, "&tag=study")] == ["Another calculus question", "Physics exam was hard", "Who has the calculus notes?"]  # mine held: to me
    for bad in ("sports", "", "STUDY"):
        assert c.get(f"/api/forum-posts/feed/page?order=new&tag={bad}", headers=tma(2)).status_code == 400, bad

    # a topic's pages are a snapshot of their own: its cursor goes on inside the topic, never into the whole feed's
    monkeypatch.setattr(logic.fchannel, "FEED_MAX", 1)
    first = c.get("/api/forum-posts/feed/page?order=new&tag=study", headers=tma(2)).json()
    assert [x["body"] for x in first["posts"]] == ["Physics exam was hard"] and first["cursor"]
    nxt = c.get(f"/api/forum-posts/feed/page?order=new&tag=study&cursor={first['cursor']}", headers=tma(2)).json()
    assert [x["body"] for x in nxt["posts"]] == ["Who has the calculus notes?"] and nxt["cursor"] is None
    assert c.get(f"/api/forum-posts/feed/page?order=new&cursor={first['cursor']}", headers=tma(2)).status_code == 404
    con.close()


def test_edit_keeps_the_topic(env, monkeypatch):
    c, cfg, said, _ = setup(env, monkeypatch)
    con = db.connect(cfg.db_path)
    t = clock(monkeypatch)
    login(c, 1, "ann")
    said["word"] = "ok career"
    pid = c.post("/api/forum-posts", headers=tma(1), json={"body": "Internship at a bank, anyone?"}).json()["id"]
    tick(cfg, Telegram(), con)
    t[0] += 700
    said["word"] = "ok life"
    assert c.post(f"/api/forum-posts/{pid}/edit", headers=tma(1), json={"body": "Internship at a bank, anyone tried?"}).status_code == 200
    assert tuple(con.execute("SELECT body, tag FROM fchan_posts WHERE id = ?", (pid,)).fetchone()) == ("Internship at a bank, anyone tried?", "career")
    t[0] += 700
    said["word"] = "ad market"  # an ad: out all the same, a note; the post keeps its first topic
    r = c.post(f"/api/forum-posts/{pid}/edit", headers=tma(1), json={"body": "Buy my course, cheap"})
    assert r.status_code == 200
    assert tuple(con.execute("SELECT tag, note FROM fchan_posts WHERE id = ?", (pid,)).fetchone()) == ("career", "ad")
    t[0] += 700
    c.post("/api/forum-posts", headers=tma(1), json={"body": "Selling my notes, cheap"})  # a new post: its own topic, noted
    assert tuple(con.execute("SELECT tag, note FROM fchan_posts ORDER BY id DESC LIMIT 1").fetchone()) == ("market", "ad")
    con.close()


def test_off_by_default(env, monkeypatch):
    c, cfg, said, _ = setup(env, monkeypatch)
    assert not cfg.forum_tags
    login(c, 1, "ann")
    assert "forumTags" not in c.get("/api/me", headers=tma(1)).json()
    said["word"] = "ok"
    assert c.post("/api/forum-posts", headers=tma(1), json={"body": "Hello everyone"}).json()["status"] == "live"
    assert [x["tag"] for x in c.get("/api/forum-posts/feed/page?order=new", headers=tma(1)).json()["posts"]] == [None]
