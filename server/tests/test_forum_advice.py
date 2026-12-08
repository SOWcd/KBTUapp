"""The Forum's Advice: a post's topic, and its own order by reactions (logic/fchannel_feed.py)."""
from __future__ import annotations

from kbtu import db
from test_core import env, login, tma  # noqa: F401  (env: the fixture)
from test_fchannel import setup


def test_advice_topic_and_its_order_by_reactions(env, monkeypatch):
    c, cfg, _, _ = setup(env, monkeypatch)
    for i, name in [(1, "ann"), (2, "bob"), (3, "cat")]:
        login(c, i, name)
    con = db.connect(cfg.db_path)
    post = lambda who, body, **kw: c.post("/api/forum-posts", headers=tma(who), json={"body": body, "anon": True, **kw})  # noqa: E731
    assert post(1, "Some tip that is long enough", topic="gossip").status_code == 400     # only the known topics
    old = post(1, "Take the morning sections, they are calmer", topic="advice").json()["id"]
    new = post(2, "Library on the third floor is quiet after six", topic="advice").json()["id"]
    plain = post(3, "Who is going to the concert tonight").json()["id"]
    for msg, pid in enumerate((old, new, plain), start=50):
        con.execute("UPDATE fchan_posts SET tg_msg = ? WHERE id = ?", (msg, pid))
    feed = lambda order: [p["id"] for p in c.get(f"/api/forum-posts/feed/page?order={order}", headers=tma(3)).json()["posts"]]  # noqa: E731
    assert feed("advice") == [new, old]                                                   # no reactions yet: the newer first, no ordinary post
    for who in (2, 3):
        assert c.put(f"/api/forum-posts/{old}/react", headers=tma(who), json={"emoji": "❤️"}).status_code == 200
    assert feed("advice") == [old, new]                                                   # the most useful first
    assert set(feed("new")) == {old, new, plain}                                          # advice stays in the ordinary orders too
    card = c.get("/api/forum-posts/feed/page?order=advice", headers=tma(3)).json()["posts"][0]
    assert card["topic"] == "advice"
    con.close()
