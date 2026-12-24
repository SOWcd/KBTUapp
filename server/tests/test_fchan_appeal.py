"""My post the AI hid after it went out, sent to a human (fchannel.appeal), and the AI's own reason (ai.explain, phase 2,
asked right after it hid it): three appeals a day, only my own hidden post, once, into the moderators' queue; the reason
validated before the author sees it, and only the author."""
from __future__ import annotations

import time

from kbtu import ai, db, outbox, texts
from test_core import env, login, set_clock, tma  # noqa: F401  (env: the fixture)
from test_fchannel import setup, tick
from test_tgcomments import Telegram


def test_appeal(env, monkeypatch):
    c, cfg, said, _ = setup(env, monkeypatch, "threat")
    login(c, 1, "ann"), login(c, 2, "bob")
    mod = login(c, 3, "mod")
    con = db.connect(cfg.db_path)
    con.execute("UPDATE users SET role = 'moderator' WHERE id = ?", (mod["id"],))
    t = [int(time.time())]
    set_clock(monkeypatch, lambda: t[0])
    said["why"] = {"quote": "", "reason": "Looks like a threat.", "fix": "Say what upset you."}
    p = c.post("/api/forum-posts", headers=tma(1), json={"body": "You will regret this after the exam"}).json()
    pid = p["id"]
    assert p["status"] == "live"                                                             # out first
    assert tuple(con.execute("SELECT status, why, ai_reason FROM fchan_posts WHERE id = ?", (pid,)).fetchone()) == ("hidden", "threat", "Looks like a threat.")
    mine = lambda uid=1: [x for x in c.get("/api/forum-posts/feed/page?order=new", headers=tma(uid)).json()["posts"] if x["id"] == pid]  # noqa: E731
    assert mine()[0]["review"] == {"kind": "threat", "explain": {"quote": "", "reason": "Looks like a threat.", "fix": "Say what upset you."}}
    assert mine(2) == []                                                                     # the reason: its author's alone
    appeal = lambda pid, h=tma(1): c.post(f"/api/forum-posts/{pid}/appeal", headers=h)  # noqa: E731
    assert appeal(pid, h=tma(2)).status_code == 404                                          # not mine
    assert appeal(pid).json()["status"] == "hidden"
    assert appeal(pid).status_code == 404                                                    # once
    assert mine()[0]["review"]["kind"] == "appeal"
    m = con.execute("SELECT *, 'en' AS lang FROM bot_outbox WHERE kind = 'fch_appeal'").fetchall()
    assert [x["user_id"] for x in m] == [mod["id"]]                                         # the moderators hear, a template into Admin
    assert outbox._render(con, m[0]) == (*texts.bot_message("en", "fch_appeal", n=1), "capps")
    q = c.get("/api/forum-posts/mod", headers=tma(3)).json()["held"]
    assert [(x["id"], x["why"], x["aiWhy"], x["appeal"]) for x in q] == [(pid, "threat", "Looks like a threat.", True)]
    assert c.post(f"/api/forum-posts/{pid}/mod", headers=tma(3), json={"ok": True}).status_code == 204
    assert con.execute("SELECT status FROM fchan_posts WHERE id = ?", (pid,)).fetchone()[0] == "live"
    # three a day; a live post isn't the AI's to appeal
    words = ("I will wait for you by the gym tonight", "Watch your back at the dorm", "You know what happens next")
    ids = []
    for w in words:
        t[0] += 601
        ids.append(c.post("/api/forum-posts", headers=tma(1), json={"body": w}).json()["id"])
    assert appeal(ids[0]).status_code == 200 and appeal(ids[1]).status_code == 200
    assert appeal(ids[2]).json()["error"] == "rate_limited"
    said["word"] = "ok"
    t[0] += 601
    r = c.post("/api/forum-posts", headers=tma(2), json={"body": "Our teacher of physics is never on time"}).json()
    assert appeal(r["id"], tma(2)).status_code == 404
    # the reason quotes the words: it goes when the author deletes the post (review)
    said["word"] = "private"
    r = c.post("/api/forum-posts", headers=tma(2), json={"body": "Her home is the second dorm, room four hundred"}).json()
    assert con.execute("SELECT ai_reason FROM fchan_posts WHERE id = ?", (r["id"],)).fetchone()[0] == "Looks like a threat."
    assert c.delete(f"/api/forum-posts/{r['id']}", headers=tma(2)).status_code == 204
    assert con.execute("SELECT ai_reason FROM fchan_posts WHERE id = ?", (r["id"],)).fetchone()[0] is None


def test_a_new_removal_of_an_edited_post_can_be_appealed(env, monkeypatch):
    c, cfg, said, _ = setup(env, monkeypatch, "threat")
    user = login(c, 1, "ann")
    mod = login(c, 3, "mod")
    con = db.connect(cfg.db_path)
    con.execute("UPDATE users SET role = 'moderator' WHERE id = ?", (mod["id"],))
    said["why"] = {"reason": "First explanation"}
    pid = c.post("/api/forum-posts", headers=tma(1), json={"body": "First post about the group project"}).json()["id"]
    assert c.post(f"/api/forum-posts/{pid}/appeal", headers=tma(1)).status_code == 200
    assert c.post(f"/api/forum-posts/{pid}/mod", headers=tma(3), json={"ok": True}).status_code == 204
    tick(cfg, Telegram(), con)
    said["why"] = None
    assert c.post(f"/api/forum-posts/{pid}/edit", headers=tma(1), json={"body": "Updated post about the group project"}).status_code == 200
    row = con.execute("SELECT status, appealed_at, ai_reason FROM fchan_posts WHERE id = ?", (pid,)).fetchone()
    assert tuple(row) == ("hidden", None, None)
    assert c.post(f"/api/forum-posts/{pid}/appeal", headers=tma(1)).status_code == 200
    assert con.execute("SELECT COUNT(*) FROM fchan_appeal_times WHERE user_id = ?", (user["id"],)).fetchone()[0] == 2


def test_explained():
    post = "Selling my old bike, cheap"
    ok = ai.explained({"quote": "cheap", "reason": "It reads\nlike an ad.", "fix": "Say it's your own."}, post)
    assert ok == {"quote": "cheap", "reason": "It reads like an ad.", "fix": "Say it's your own."}
    assert ai.explained({"quote": "expensive", "reason": "Ad."}, post)["quote"] is None       # not in the post: no highlight
    assert ai.explained({"quote": "cheap", "reason": "Write to @shop"}, post) is None          # no ping, no link, no number
    assert ai.explained({"reason": "Visit shop.kz"}, post) is None
    assert ai.explained({"reason": "Call 8 701 234 56 78"}, post) is None
    assert ai.explained({"reason": "Fine.", "fix": "see t.me/x"}, post)["fix"] is None
    assert ai.explained({"reason": "a​" + "b" * 300}, post)["reason"] == "a" + "b" * 138 + "…"
    assert ai.explained({"reason": ""}, post) is None and ai.explained(None, post) is None
    assert ai._explain_json('ok ```{"reason": "x", "quote": ""}```')["reason"] == "x" and ai._explain_json("nope") is None

