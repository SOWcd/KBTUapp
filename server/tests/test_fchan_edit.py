"""Editing my own forum channel post (fchannel.edit, tgc.post_tick): the same gates as a new post, on it at once; the bot
edits the channel message in place (comments and hearts stay); the AI looks at the new words after, as at a new post;
no pace; nobody else edits it; a take-down drops an edit held from before; an anonymous post stays anonymous all the way."""
from __future__ import annotations

import json
import time

import httpx

from kbtu import db, logic
from test_core import env, login, set_clock, tma  # noqa: F401  (env: the fixture)
from test_fchannel import CH, setup, tick
from test_fchannel_photos import TG, mods, upload
from test_tgcomments import Telegram


def _live(c, cfg, con, tg, uid: int, body: str, **extra) -> int:
    p = c.post("/api/forum-posts", headers=tma(uid), json={"body": body, **extra}).json()
    assert p["status"] == "live", p
    tick(cfg, tg, con)
    return p["id"]


def _card(c, uid: int, pid: int) -> dict:
    return c.get(f"/api/forum-posts/feed/post/{pid}", headers=tma(uid)).json()


def test_edit_in_place_keeps_comments_and_hearts(env, monkeypatch):
    c, cfg, said, seen = setup(env, monkeypatch)
    login(c, 1, "ann"), login(c, 2, "bob")
    con = db.connect(cfg.db_path)
    tg = Telegram()
    pid = _live(c, cfg, con, tg, 1, "Lost a black umbrella in the library")
    msg = con.execute("SELECT tg_msg FROM fchan_posts WHERE id = ?", (pid,)).fetchone()[0]
    assert c.put(f"/api/forum-posts/{pid}/heart", headers=tma(2), json={"hearted": True}).status_code == 200
    con.execute("UPDATE fchan_posts SET comments = 3 WHERE id = ?", (pid,))
    # nobody else's, and not the same words, nor the rules a new post has
    logic.fchannel.switch(con, "free", False)  # the old rules (fchannel_free.py)
    assert c.post(f"/api/forum-posts/{pid}/edit", headers=tma(2), json={"body": "Hijacked words of someone else"}).status_code == 404
    assert c.post(f"/api/forum-posts/{pid}/edit", headers=tma(1), json={"body": "Lost a black umbrella in the library"}).json()["message"] == "same"
    assert c.post(f"/api/forum-posts/{pid}/edit", headers=tma(1), json={"body": "see kbtu.kz now"}).json()["message"] == "links"
    n = len(seen)
    r = c.post(f"/api/forum-posts/{pid}/edit", headers=tma(1), json={"body": "Lost a black umbrella in the library, room 301"})
    assert r.status_code == 200 and r.json()["state"] == "done", r.text
    assert seen[n:] == ["Lost a black umbrella in the library, room 301"]                     # the same AI look
    card = _card(c, 2, pid)
    assert card["body"].endswith("room 301") and card["edited"] and card["hearts"] == 1 and card["comments"] == 3
    assert "edit" not in card
    tick(cfg, tg, con)
    ed = tg.of("editMessageText")
    assert len(ed) == 1 and ed[0]["message_id"] == msg and ed[0]["chat_id"] == CH
    assert ed[0]["text"] == "Lost a black umbrella in the library, room 301\n\n<i>— Ann T</i>"
    assert not tg.of("sendMessage")[1:] and not tg.of("deleteMessage")                         # the same message, never anew
    assert tuple(con.execute("SELECT tg_msg, edit_sync FROM fchan_posts WHERE id = ?", (pid,)).fetchone()) == (msg, None)
    tick(cfg, tg, con)
    assert len(tg.of("editMessageText")) == 1                                                  # once
    con.close()


def test_an_edit_telegram_refuses_goes_to_a_moderator(env, monkeypatch):
    """The app would show the new words and the channel the old ones for good; a message deleted by hand is no refusal."""
    c, cfg, _, _ = setup(env, monkeypatch)
    login(c, 1, "ann")
    con = db.connect(cfg.db_path)
    for why, want, was, now in (("message can't be edited", ("held", "tgno"), "The fair starts at noon", "The fair starts at one"),
                                ("message to edit not found", ("live", None), "Lost a black umbrella", "Lost a black umbrella in the library")):
        pid = _live(c, cfg, con, Telegram(), 1, was)

        class Refusal(Telegram):
            def __call__(self, request):
                if request.url.path.endswith("/editMessageText"):
                    return httpx.Response(400, json={"ok": False, "error_code": 400, "description": why})
                return super().__call__(request)

        assert c.post(f"/api/forum-posts/{pid}/edit", headers=tma(1), json={"body": now}).status_code == 200
        tick(cfg, Refusal(), con)
        assert tuple(con.execute("SELECT status, why FROM fchan_posts WHERE id = ?", (pid,)).fetchone()) == want
        assert con.execute("SELECT edit_sync FROM fchan_posts WHERE id = ?", (pid,)).fetchone()[0] is None


def test_an_edit_waits_while_the_bot_has_no_rights(env, monkeypatch):
    c, cfg, _, _ = setup(env, monkeypatch)
    login(c, 1, "ann")
    con = db.connect(cfg.db_path)
    tg = Telegram()
    pid = _live(c, cfg, con, tg, 1, "The fair starts at noon")

    class Barred(Telegram):
        def __call__(self, request):
            if request.url.path.endswith("/editMessageText"):
                return httpx.Response(400, json={"ok": False, "error_code": 400, "description": "Bad Request: not enough rights to edit a message"})
            return super().__call__(request)

    assert c.post(f"/api/forum-posts/{pid}/edit", headers=tma(1), json={"body": "The fair starts at one"}).status_code == 200
    tick(cfg, Barred(), con)
    assert tuple(con.execute("SELECT status, edit_sync IS NOT NULL FROM fchan_posts WHERE id = ?", (pid,)).fetchone()) == ("live", 1)
    tick(cfg, tg, con)
    assert [b["text"].split("\n")[0] for b in tg.of("editMessageText")] == ["The fair starts at one"]


def test_an_edit_never_reaches_the_channel_after_a_take_down(env, monkeypatch):
    c, cfg, _, _ = setup(env, monkeypatch)
    login(c, 1, "ann"), login(c, 3, "mod")
    con = db.connect(cfg.db_path)
    con.execute("UPDATE users SET role = 'moderator' WHERE tg_id = 3")
    tg = Telegram()
    pid = _live(c, cfg, con, tg, 1, "The fair starts at noon")
    assert c.post(f"/api/forum-posts/{pid}/edit", headers=tma(1), json={"body": "Something a moderator takes down"}).status_code == 200
    assert c.post(f"/api/forum-posts/{pid}/mod", headers=tma(3), json={"ok": False}).status_code == 204
    tick(cfg, tg, con)
    assert not tg.of("editMessageText")
    assert c.post(f"/api/forum-posts/{pid}/restore", headers=tma(3)).status_code == 204  # inside the minute: the edit goes now
    tick(cfg, tg, con)
    assert [b["text"].split("\n")[0] for b in tg.of("editMessageText")] == ["Something a moderator takes down"]


def test_an_edit_goes_on_at_once_and_a_doubt_is_a_note(env, monkeypatch):
    c, cfg, said, _ = setup(env, monkeypatch)
    login(c, 1, "ann")
    con = db.connect(cfg.db_path)
    mods(c, con)
    tg = Telegram()
    pid = _live(c, cfg, con, tg, 1, "Selling nothing, just saying hello")
    # an ad: on the post at once, the channel message edited; the AI's doubt a note for the moderators
    said["word"] = "ad"
    r = c.post(f"/api/forum-posts/{pid}/edit", headers=tma(1), json={"body": "Buy my course, cheap and fast"})
    assert r.status_code == 200 and r.json()["state"] == "done"
    assert _card(c, 1, pid)["body"] == "Buy my course, cheap and fast" and _card(c, 1, pid)["edited"]
    tick(cfg, tg, con)
    assert [e["text"].split("\n")[0] for e in tg.of("editMessageText")] == ["Buy my course, cheap and fast"]
    q = c.get("/api/forum-posts/mod", headers=tma(4)).json()
    assert [(x["id"], x["note"]) for x in q["noted"]] == [(pid, "ad")] and q["edits"] == []
    # new words: the old note goes with the old words, the new look leaves its own
    said["word"] = "flag"
    assert c.post(f"/api/forum-posts/{pid}/edit", headers=tma(1), json={"body": "Dana from 3rd year never returns books"}).json()["state"] == "done"
    assert tuple(con.execute("SELECT status, note FROM fchan_posts WHERE id = ?", (pid,)).fetchone()) == ("live", "ai")
    said["word"] = "ok"
    assert c.post(f"/api/forum-posts/{pid}/edit", headers=tma(1), json={"body": "Selling nothing again, just hello"}).json()["state"] == "done"
    assert con.execute("SELECT note FROM fchan_posts WHERE id = ?", (pid,)).fetchone()[0] is None
    con.close()


def test_no_pace_on_edits_and_posts(env, monkeypatch):
    c, cfg, said, _ = setup(env, monkeypatch)
    login(c, 1, "ann")
    con = db.connect(cfg.db_path)
    tg = Telegram()
    pid = _live(c, cfg, con, tg, 1, "First words of a quiet morning")
    assert c.post(f"/api/forum-posts/{pid}/edit", headers=tma(1), json={"body": "Second words of a quiet morning"}).json()["state"] == "done"
    assert c.post(f"/api/forum-posts/{pid}/edit", headers=tma(1), json={"body": "Third words of a quiet morning"}).status_code == 200
    assert c.post("/api/forum-posts", headers=tma(1), json={"body": "Another post right away here"}).status_code == 200
    con.close()


def test_anonymous_edit_with_photos_goes_at_once_and_stays_anonymous(env, monkeypatch):
    c, cfg, said, _ = setup(env, monkeypatch)
    login(c, 1, "ann")
    con = db.connect(cfg.db_path)
    mods(c, con)
    tg = TG()
    a, b = upload(c, 1), upload(c, 1)
    p = c.post("/api/forum-posts", headers=tma(1), json={"body": "Guess where this is on campus", "anon": True, "photos": [a["id"], b["id"]]}).json()
    assert p["status"] == "live"                                                                # nobody's yes asked for the photos
    tick(cfg, tg, con)
    msgs = [r[0] for r in con.execute("SELECT msg FROM fchan_photos WHERE post_id = ? ORDER BY n", (p["id"],))]
    sign = json.loads(tg.of("sendMediaGroup")[0]["media"])[0]["caption"].rsplit("— ", 1)[1]
    mine = _card(c, 1, p["id"])
    assert [x["id"] for x in mine["photos"]] == [a["id"], b["id"]]                              # ids on my own card alone
    assert all("id" not in x for x in _card(c, 4, p["id"])["photos"])
    set_clock(monkeypatch, lambda: int(time.time()) + 700)
    new = upload(c, 1)
    # the album's size stays (one for one); someone else's upload never
    assert c.post(f"/api/forum-posts/{p['id']}/edit", headers=tma(1), json={"body": "Guess again", "photos": [a["id"]]}).json()["message"] == "photos"
    r = c.post(f"/api/forum-posts/{p['id']}/edit", headers=tma(1), json={"body": "Guess where this is, a hint: near the atrium", "photos": [a["id"], new["id"]]})
    assert r.status_code == 200 and r.json()["state"] == "done"
    row = con.execute("SELECT user_id, edit_id, post_id FROM fchan_photos WHERE id = ?", (new["id"],)).fetchone()
    assert row[0] is None and row[1] is None and row[2] == p["id"]                              # on the post, no user id on it
    assert "user_id" not in [d[1] for d in con.execute("PRAGMA table_info(fchan_edits)")]
    tick(cfg, tg, con)
    media = tg.of("editMessageMedia")
    assert [m["message_id"] for m in media] == [str(msgs[1])]                                   # only the changed slot
    cap = tg.of("editMessageCaption")
    assert len(cap) == 1 and cap[0]["message_id"] == msgs[0] and cap[0]["caption"].endswith("— " + sign)  # the same mask
    assert [r[0] for r in con.execute("SELECT id FROM fchan_photos WHERE post_id = ? ORDER BY n", (p["id"],))] == [a["id"], new["id"]]
    assert not con.execute("SELECT 1 FROM fchan_photos WHERE id = ?", (b["id"],)).fetchone()   # the replaced one gone
    con.close()


def test_take_down_drops_an_edit_held_from_before(env, monkeypatch):
    """An edit still waiting from before edits went on at once: in the queue as it was, and a take-down drops it."""
    c, cfg, said, _ = setup(env, monkeypatch)
    login(c, 1, "ann")
    con = db.connect(cfg.db_path)
    mods(c, con)
    tg = Telegram()
    pid = _live(c, cfg, con, tg, 1, "A calm post about the library")
    con.execute("INSERT INTO fchan_edits (id, post_id, body, status, why, created_at) VALUES (77, ?, 'Something the AI was unsure of', 'held', 'ai', ?)",
                (pid, int(time.time())))
    q = c.get("/api/forum-posts/mod", headers=tma(4)).json()["edits"]
    assert [(x["id"], x["edit"]["id"]) for x in q] == [(pid, 77)]
    assert c.post(f"/api/forum-posts/{pid}/mod", headers=tma(4), json={"ok": False}).status_code == 204
    assert not c.get("/api/forum-posts/mod", headers=tma(4)).json()["edits"]
    assert c.post("/api/forum-edits/77/mod", headers=tma(4), json={"ok": True}).status_code in (404, 409)
    assert tuple(con.execute("SELECT status, body FROM fchan_edits WHERE id = 77").fetchone()) == ("gone", "")
    con.close()


def test_photo_swap_on_a_reported_post_goes_and_reports_still_count(env, monkeypatch):
    """A new photo goes on at once, reported post or not; a keep from before an edit no longer shields the post from the
    reports' auto-hide."""
    c, cfg, said, _ = setup(env, monkeypatch)
    login(c, 1, "ann"), login(c, 2, "bob"), login(c, 3, "cat")
    con = db.connect(cfg.db_path)
    mods(c, con)
    tg = TG()
    ph = upload(c, 1)
    pid = _live(c, cfg, con, tg, 1, "Found this umbrella in the library", photos=[ph["id"]])
    assert c.post("/api/reports", headers=tma(2), json={"target": "fpost", "id": pid, "reason": "spam"}).status_code in (200, 204)
    con.execute("UPDATE reports SET status = 'dismissed', resolved_at = ? WHERE target = 'fpost' AND target_id = ?", (int(time.time()) - 5, pid))
    set_clock(monkeypatch, lambda: int(time.time()) + 700)
    new = upload(c, 1)
    r = c.post(f"/api/forum-posts/{pid}/edit", headers=tma(1), json={"body": "Found this umbrella in the library", "photos": [new["id"]]})
    assert r.status_code == 200 and r.json()["state"] == "done"
    # the keep was before this edit: two reports now take it out again
    for uid in (2, 3):
        c.post("/api/reports", headers=tma(uid), json={"target": "fpost", "id": pid, "reason": "spam"})
    assert con.execute("SELECT status FROM fchan_posts WHERE id = ?", (pid,)).fetchone()[0] == "hidden"
    con.close()


def test_word_swap_on_a_reported_post_and_the_reported_words_stay(env, monkeypatch):
    """Under a report an edit goes on at once too; the report keeps the words it was made on for the moderator, until
    its decision."""
    c, cfg, said, _ = setup(env, monkeypatch)
    login(c, 1, "ann"), login(c, 2, "bob")
    con = db.connect(cfg.db_path)
    mods(c, con)
    tg = Telegram()
    pid = _live(c, cfg, con, tg, 1, "Something rude about the dean office")
    assert c.post("/api/reports", headers=tma(2), json={"target": "fpost", "id": pid, "reason": "insult"}).status_code in (200, 204)
    reported = lambda: next(x for x in [item["data"] for item in c.get("/api/admin/inbox", headers=tma(4)).json()["items"] if item["kind"] == "report"] if x["target"] == "fpost")  # noqa: E731
    assert reported()["was"] is None                                                            # not edited yet
    set_clock(monkeypatch, lambda: int(time.time()) + 700)
    r = c.post(f"/api/forum-posts/{pid}/edit", headers=tma(1), json={"body": "A kind word about the library"})
    assert r.status_code == 200 and r.json()["state"] == "done"
    rep = reported()
    assert rep["text"] == "A kind word about the library" and rep["was"] == "Something rude about the dean office"
    assert c.post(f"/api/admin/reports/fpost/{pid}", headers=tma(4), json={"remove": False}).status_code == 204
    assert con.execute("SELECT body FROM reports WHERE target = 'fpost' AND target_id = ?", (pid,)).fetchone()[0] is None  # gone at the decision
    con.close()


def test_refused_photo_edit_goes_to_a_moderator(env, monkeypatch):
    """Telegram refuses an edited photo for good (400): the channel would keep a picture the post no longer has, so the
    post leaves the channel and waits as a refused send; a release sends it anew."""
    c, cfg, said, _ = setup(env, monkeypatch)
    login(c, 1, "ann")
    con = db.connect(cfg.db_path)
    mods(c, con)

    class No(TG):
        def __call__(self, request):
            if request.url.path.endswith("/editMessageMedia"):
                return httpx.Response(400, json={"ok": False, "error_code": 400, "description": "wrong file"})
            return super().__call__(request)
    tg = No()
    ph = upload(c, 1)
    pid = _live(c, cfg, con, tg, 1, "Found this umbrella in the library", photos=[ph["id"]])
    msgs = {con.execute("SELECT tg_msg FROM fchan_posts WHERE id = ?", (pid,)).fetchone()[0]} | {
        r[0] for r in con.execute("SELECT msg FROM fchan_photos WHERE post_id = ?", (pid,))}
    set_clock(monkeypatch, lambda: int(time.time()) + 700)
    new = upload(c, 1)
    r = c.post(f"/api/forum-posts/{pid}/edit", headers=tma(1), json={"body": "Found this umbrella in the library", "photos": [new["id"]]})
    assert r.status_code == 200 and r.json()["state"] == "done", r.text
    tick(cfg, tg, con)
    assert tuple(con.execute("SELECT status, why, tg_msg, edit_sync FROM fchan_posts WHERE id = ?", (pid,)).fetchone()) == ("held", "tgno", None, None)
    tick(cfg, tg, con)
    assert {d["message_id"] for d in tg.of("deleteMessage") if d["chat_id"] == CH} >= msgs          # out of the channel
    held = c.get("/api/forum-posts/mod", headers=tma(4)).json()["held"]
    assert [p["why"] for p in held if p["id"] == pid] == ["tgno"]
    assert c.post(f"/api/forum-posts/{pid}/mod", headers=tma(4), json={"ok": True}).status_code == 204
    tick(cfg, tg, con)
    assert con.execute("SELECT tg_msg FROM fchan_posts WHERE id = ?", (pid,)).fetchone()[0] not in (None, 0, *msgs)  # sent anew
    con.close()
