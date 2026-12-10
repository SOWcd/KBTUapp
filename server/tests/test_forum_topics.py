"""A forum post's topic: only the known ones; "advice" (older app copies) is an ordinary post now (logic/fchannel_post.py)."""
from __future__ import annotations

from test_core import env, login, tma  # noqa: F401  (env: the fixture)
from test_fchannel import setup


def test_only_known_topics(env, monkeypatch):
    c, _, _, _ = setup(env, monkeypatch)
    login(c, 1, "ann")
    post = lambda body, topic: c.post("/api/forum-posts", headers=tma(1), json={"body": body, "anon": True, "topic": topic})  # noqa: E731
    assert post("Some tip that is long enough", "gossip").status_code == 400
    assert post("Take the morning sections, they are calmer", "advice").status_code == 200
