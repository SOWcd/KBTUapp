"""Forum channel branches the flow tests did not reach (#858): an edit's gates, a take-down, a newer edit or a deleted
account while the AI reads, a second moderator, a moderator on their own (anonymous) post, a help ask past its time,
a poll's bad votes, a comment's gates, a /report from outside the app. Each asserts what a student or moderator sees."""
from __future__ import annotations

import asyncio

import httpx
import pytest

from kbtu import ai, db, logic
from test_core import delete_now, env, login, tma  # noqa: F401  (env: the fixture)
from test_fchan_edit import _card, _live
from test_fchan_replies import clock, gate, note, world
from test_fchannel import CH, setup, tick
from test_fchannel_photos import TG, upload
from test_tgcomments import Telegram

F = logic.fchannel


def _mod(c, con, uid: int, name: str) -> None:
    login(c, uid, name)
    con.execute("UPDATE users SET role = 'moderator' WHERE tg_id = ?", (uid,))


def _during_look(monkeypatch, act) -> None:
    """The AI's next look at a post or an edit takes a while: act() (another request, a purge) runs meanwhile."""
    todo = [act]

    async def look(_cfg, _http, text, con=None, only=None, **kw):
        if todo:
            await asyncio.to_thread(todo.pop())
        return "ok"
    monkeypatch.setattr(ai, "screen_post", look)


def _edit(c, uid: int, pid: int, body: str, photos: list[int] | None = None):
    return c.post(f"/api/forum-posts/{pid}/edit", headers=tma(uid), json={"body": body} | ({"photos": photos} if photos else {}))


def _status(con, pid: int) -> tuple:
    return tuple(con.execute("SELECT status, body, edited_at FROM fchan_posts WHERE id = ?", (pid,)).fetchone())


# ---- edits

def test_edit_gates_say_what_is_wrong(env, monkeypatch):
    c, cfg, _, seen = setup(env, monkeypatch)
    login(c, 1, "ann"), login(c, 2, "bob")
    con = db.connect(cfg.db_path)
    t = clock(monkeypatch)
    tg = TG()
    ph = upload(c, 1)["id"]
    pid = _live(c, cfg, con, tg, 1, "Found a blue scarf near the gym", photos=[ph])
    t[0] += 700
    _live(c, cfg, con, tg, 1, "The second floor printer works again")
    t[0] += 700
    logic.fchannel.switch(con, "free", False)  # the old rules (fchannel_free.py)
    n = len(seen)
    for body, photos, why in [("Found a blue scarf near the gym " + "really " * 130, [ph], "long"),   # a caption: 900 at most
                              ("!!! ???", [ph], "short"),
                              ("Found a blue scarf near the gym, ask at the desk", [upload(c, 2)["id"]], "photos"),  # bob's upload
                              ("The second floor printer works again", [ph], "duplicate")]:          # my other post's words
        r = _edit(c, 1, pid, body, photos)
        assert r.status_code == 400 and r.json()["message"] == why, (why, r.text)
    assert len(seen) == n                                                                    # refused before the AI
    card = _card(c, 2, pid)
    assert card["body"] == "Found a blue scarf near the gym" and not card["edited"]
    con.close()


def test_a_moderator_never_releases_an_edit_of_their_own_post(env, monkeypatch):
    c, cfg, said, _ = setup(env, monkeypatch)
    con = db.connect(cfg.db_path)
    _mod(c, con, 4, "max"), _mod(c, con, 5, "zoe")
    t = clock(monkeypatch)
    tg = Telegram()
    pid = _live(c, cfg, con, tg, 4, "Club fair is on Thursday in the atrium")
    t[0] += 700
    # an edit held from before edits went on at once
    con.execute("INSERT INTO fchan_edits (id, post_id, body, status, why, created_at) VALUES (88, ?, 'Club fair moved to Friday in the atrium', 'held', 'ai', ?)",
                (pid, t[0]))
    eid = c.get("/api/forum-posts/mod", headers=tma(5)).json()["edits"][0]["edit"]["id"]
    url = f"/api/forum-edits/{eid}/mod"
    assert c.post(url, headers=tma(4), json={"ok": True}).status_code == 403                 # their own post: another moderator
    assert c.post(url, headers=tma(5), json={"ok": "yes"}).status_code == 400
    assert _card(c, 4, pid)["body"] == "Club fair is on Thursday in the atrium"
    assert c.post(url, headers=tma(5), json={"ok": True}).status_code == 204
    assert _card(c, 4, pid)["body"] == "Club fair moved to Friday in the atrium"
    con.close()


def test_a_take_down_while_the_ai_reads_an_edit_stands(env, monkeypatch):
    c, cfg, _, _ = setup(env, monkeypatch)
    login(c, 1, "ann")
    con = db.connect(cfg.db_path)
    _mod(c, con, 4, "max")
    t = clock(monkeypatch)
    tg = Telegram()
    pid = _live(c, cfg, con, tg, 1, "The gym is closed for repairs all week")
    t[0] += 700

    def take_down():
        assert c.post(f"/api/forum-posts/{pid}/mod", headers=tma(4), json={"ok": False}).status_code == 204
    _during_look(monkeypatch, take_down)
    r = _edit(c, 1, pid, "The gym is open again after the repairs")
    assert r.status_code == 200 and r.json()["state"] == "done"                              # on the post at once
    assert _status(con, pid)[0] == "hidden"                                                  # the look after never undoes a take-down
    assert con.execute("SELECT why FROM fchan_posts WHERE id = ?", (pid,)).fetchone()[0] == "moderator"
    con.close()


def test_a_newer_edit_while_the_ai_reads_the_first_wins(env, monkeypatch):
    """The look at words an edit has replaced since never touches the post, whatever it says."""
    c, cfg, _, _ = setup(env, monkeypatch)
    login(c, 1, "ann"), login(c, 2, "bob")
    con = db.connect(cfg.db_path)
    t = clock(monkeypatch)
    tg = Telegram()
    pid = _live(c, cfg, con, tg, 1, "The atrium cafe closes at four today")
    t[0] += 700

    async def look(_cfg, _http, text, con=None, only=None, **kw):
        if text.endswith("five today"):  # the first look hangs: the author writes again meanwhile
            assert (await asyncio.to_thread(_edit, c, 1, pid, "The atrium cafe closes at six today")).json()["state"] == "done"
            return "threat"
        return "ok"
    monkeypatch.setattr(ai, "screen_post", look)
    r = _edit(c, 1, pid, "The atrium cafe closes at five today")
    assert r.status_code == 200 and r.json()["state"] == "done"
    assert _status(con, pid)[:2] == ("live", "The atrium cafe closes at six today")              # the stale look hid nothing
    assert _card(c, 2, pid)["body"] == "The atrium cafe closes at six today"
    tick(cfg, tg, con)
    assert [e["text"].split("\n")[0] for e in tg.of("editMessageText")] == ["The atrium cafe closes at six today"]
    con.close()


def test_a_refused_photo_edit_while_the_ai_reads_the_next_drops_it(env, monkeypatch):
    """Telegram refuses the first edit's photo for good while the AI reads a second edit: the post leaves the channel for
    a moderator with its newest words, nothing left waiting."""
    c, cfg, _, _ = setup(env, monkeypatch)
    login(c, 1, "ann")
    con = db.connect(cfg.db_path)
    _mod(c, con, 4, "max")
    t = clock(monkeypatch)

    class No(TG):
        def __call__(self, request):
            if request.url.path.endswith("/editMessageMedia"):
                return httpx.Response(400, json={"ok": False, "error_code": 400, "description": "wrong file"})
            return super().__call__(request)
    tg = No()
    pid = _live(c, cfg, con, tg, 1, "Found this umbrella in the library", photos=[upload(c, 1)["id"]])
    t[0] += 700
    new = upload(c, 1)["id"]
    assert _edit(c, 1, pid, "Found this umbrella in the library", [new]).json()["state"] == "done"
    t[0] += 700

    def bot_round():
        own = db.connect(cfg.db_path)
        tick(cfg, tg, own)
        own.close()
    _during_look(monkeypatch, bot_round)
    r = _edit(c, 1, pid, "Found this umbrella in the library, room 301", [new])
    assert r.status_code == 200 and r.json()["state"] == "done"                              # on the post at once
    held = c.get("/api/forum-posts/mod", headers=tma(4)).json()
    assert [(p["why"], p["body"]) for p in held["held"] if p["id"] == pid] == [("tgno", "Found this umbrella in the library, room 301")]
    assert not held["edits"]
    con.close()


def test_an_account_deleted_while_the_ai_reads_its_edit(env, monkeypatch):
    c, cfg, _, _ = setup(env, monkeypatch)
    login(c, 1, "ann"), login(c, 2, "bob")
    con = db.connect(cfg.db_path)
    t = clock(monkeypatch)
    tg = Telegram()
    pid = _live(c, cfg, con, tg, 1, "Lost my student card near the canteen")
    t[0] += 700
    _during_look(monkeypatch, lambda: delete_now(c, cfg, tma(1)))
    assert _edit(c, 1, pid, "Lost my student card near the canteen, found it").status_code == 200  # on the post before the look
    card = _card(c, 2, pid)
    assert card["body"] == "Lost my student card near the canteen, found it" and card["edited"]   # the post stays, its name goes
    assert card["person"] is None or card["person"].get("name") != "Ann T"
    con.close()


def test_a_newer_edit_while_the_bot_edits_the_channel_goes_next_round(env, monkeypatch):
    c, cfg, _, _ = setup(env, monkeypatch)
    login(c, 1, "ann"), login(c, 2, "bob")
    con = db.connect(cfg.db_path)
    t = clock(monkeypatch)
    todo = []

    class Mid(Telegram):
        def __call__(self, request):
            if request.url.path.endswith("/editMessageText") and todo:
                todo.pop()()
            return super().__call__(request)
    tg = Mid()
    pid = _live(c, cfg, con, tg, 1, "Chess club meets at five in room 312")
    t[0] += 700
    assert _edit(c, 1, pid, "Chess club meets at six in room 312").json()["state"] == "done"

    def newer():
        t[0] += 700
        assert _edit(c, 1, pid, "Chess club meets at seven in room 312").json()["state"] == "done"
    todo.append(newer)
    tick(cfg, tg, con)
    assert con.execute("SELECT edit_sync FROM fchan_posts WHERE id = ?", (pid,)).fetchone()[0] is not None  # not marked done
    tick(cfg, tg, con)
    words = [e["text"].split("\n")[0] for e in tg.of("editMessageText")]
    assert words == ["Chess club meets at six in room 312", "Chess club meets at seven in room 312"]
    assert con.execute("SELECT edit_sync FROM fchan_posts WHERE id = ?", (pid,)).fetchone()[0] is None
    assert _card(c, 2, pid)["body"] == "Chess club meets at seven in room 312"
    con.close()


# ---- posts and moderation

def test_a_second_moderator_hears_who_decided(env, monkeypatch):
    c, cfg, _, _ = setup(env, monkeypatch, verdict="flag")
    login(c, 1, "ann")
    con = db.connect(cfg.db_path)
    _mod(c, con, 4, "max"), _mod(c, con, 5, "zoe")
    pid = c.post("/api/forum-posts", headers=tma(1), json={"body": "Is the library open on Sunday?"}).json()["id"]
    mod = lambda uid, ok, p=pid: c.post(f"/api/forum-posts/{p}/mod", headers=tma(uid), json={"ok": ok})  # noqa: E731
    assert mod(4, "yes").status_code == 400
    assert mod(4, True).status_code == 204
    r = mod(5, True)
    assert r.status_code == 409 and r.json()["message"] == "decided" and r.json()["by"].startswith("Max")
    assert mod(5, False, 987654321).status_code == 404
    con.close()


def test_a_take_down_while_the_ai_reads_a_new_post_stands(env, monkeypatch):
    c, cfg, _, _ = setup(env, monkeypatch)
    login(c, 1, "ann")
    con = db.connect(cfg.db_path)
    _mod(c, con, 4, "max")
    t = clock(monkeypatch)
    tg = Telegram()

    def take_down():  # the look hangs past CHECK_OVER: the post is in the moderator's queue, and out
        t[0] += 120
        pid = con.execute("SELECT id FROM fchan_posts").fetchone()[0]
        assert c.post(f"/api/forum-posts/{pid}/mod", headers=tma(4), json={"ok": False}).status_code == 204
    _during_look(monkeypatch, take_down)
    r = c.post("/api/forum-posts", headers=tma(1), json={"body": "Selling my old calculator, almost new"})
    assert r.status_code == 200 and r.json()["status"] == "live"                             # out first
    assert con.execute("SELECT status FROM fchan_posts WHERE id = ?", (r.json()["id"],)).fetchone()[0] == "hidden"  # the AI's yes doesn't undo it
    tick(cfg, tg, con)
    assert not [m for m in tg.of("sendMessage") if m["chat_id"] == CH]
    con.close()


def test_a_taken_down_help_ask_past_its_time(env, monkeypatch):
    c, cfg, _, _ = setup(env, monkeypatch)
    login(c, 1, "ann"), login(c, 2, "bob")
    con = db.connect(cfg.db_path)
    _mod(c, con, 4, "max")
    t = clock(monkeypatch)
    tg = Telegram()
    pid = _live(c, cfg, con, tg, 1, "Need two people to carry chairs to hall B")
    con.execute("UPDATE fchan_posts SET help_until = created_at + 3600 WHERE id = ?", (pid,))  # an ask from before the mode went: no new one is made
    assert c.put(f"/api/forum-posts/{pid}/coming", headers=tma(2), json={"coming": True}).json()["coming"] == 1
    assert c.post(f"/api/forum-posts/{pid}/mod", headers=tma(4), json={"ok": False}).status_code == 204
    t[0] += 3601
    F.expire_help(con)                                                                       # the bot's round
    assert not con.execute("SELECT 1 FROM fchan_coming").fetchone()                         # who came: forgotten
    assert _status(con, pid)[:2] == ("hidden", "Need two people to carry chairs to hall B")  # the take-down's record stays
    r = c.post(f"/api/forum-posts/{pid}/restore", headers=tma(4))
    assert r.status_code == 409 and r.json()["message"] == "expired"                        # restored, it would only vanish
    con.close()


def test_a_deleted_accounts_name_is_not_rewritten_on_a_post_taken_down(env, monkeypatch):
    c, cfg, _, _ = setup(env, monkeypatch)
    login(c, 1, "ann")
    con = db.connect(cfg.db_path)
    _mod(c, con, 4, "max")
    tg = Telegram()
    pid = _live(c, cfg, con, tg, 1, "Thanks to everyone who came to the game night")
    delete_now(c, cfg, tma(1))
    assert con.execute("SELECT 1 FROM meta WHERE key LIKE 'fch_resign:%'").fetchone()
    assert c.post(f"/api/forum-posts/{pid}/mod", headers=tma(4), json={"ok": False}).status_code == 204
    tick(cfg, tg, con)
    assert not tg.of("editMessageText")                                                     # it leaves the channel instead
    assert not con.execute("SELECT 1 FROM meta WHERE key LIKE 'fch_resign:%'").fetchone()
    con.close()


# ---- polls

def test_poll_shape_edit_and_bad_votes(env, monkeypatch):
    c, cfg, _, _ = setup(env, monkeypatch)
    login(c, 1, "ann"), login(c, 2, "bob")
    con = db.connect(cfg.db_path)
    _mod(c, con, 4, "max")
    t = clock(monkeypatch)
    tg = Telegram()
    poll = {"body": "Which day suits the club?", "poll": {"options": ["Monday", "Friday"], "days": 1}}
    ph = upload(c, 1)["id"]
    for extra in ({"photos": [ph]}, {"body": "Which day suits the club? " + "really " * 50}):
        r = c.post("/api/forum-posts", headers=tma(1), json=poll | extra)
        assert r.status_code == 400 and r.json()["message"] == "poll", extra                 # the question and its options alone
    assert c.post("/api/forum-posts", headers=tma(1), json=poll | {"body": "\U0001f600" * 300}).status_code == 200
    too_long = c.post("/api/forum-posts", headers=tma(1), json=poll | {"body": "\U0001f600" * 301})
    assert too_long.status_code == 400 and too_long.json()["message"] == "poll"
    pid = c.post("/api/forum-posts", headers=tma(1), json=poll).json()["id"]
    tick(cfg, tg, con)
    t[0] += 700
    r = _edit(c, 1, pid, "Which day suits the chess club?")
    assert r.status_code == 400 and r.json()["message"] == "poll"                            # the votes were given to these words
    vote = lambda choice, p=pid: c.put(f"/api/forum-posts/{p}/vote", headers=tma(2), json={"choice": choice})  # noqa: E731
    for bad in ("0", -1, 6, True, None, 1.0):
        assert vote(bad).status_code == 400, bad
    plain = _live(c, cfg, con, tg, 2, "Nothing to vote on in this one")
    assert vote(0, plain).status_code == 404 and vote(0, 987654321).status_code == 404
    assert vote(1).status_code == 200 and vote(0).status_code == 409                         # one vote, counted once
    assert con.execute("SELECT SUM(n) FROM fchan_tally WHERE post_id = ?", (pid,)).fetchone()[0] == 1
    con.close()


# ---- comments and replies

def test_comment_gates(env, monkeypatch):
    w = world(env, monkeypatch)
    t = clock(monkeypatch)
    post = lambda body, p=w.pid: w.c.post(f"/api/forum-posts/{p}/thread", headers=tma(2), json={"body": body})  # noqa: E731
    logic.fchannel.switch(w.con, "free", False)  # the old rules (fchannel_free.py)
    r = post("!!! ???")
    assert r.status_code == 400 and r.json()["message"] == "short"
    r = post("The soup was fine today", 987654321)
    assert r.status_code == 404 and r.json()["message"] == "post"
    assert w.c.get("/api/forum-posts/987654321/thread", headers=tma(2)).status_code == 404
    # a live post whose copy the bot hasn't seen in the group yet: nothing to answer under
    login(w.c, 3, "cat")
    t[0] += 700
    other = _live(w.c, w.cfg, w.con, w.tg, 3, "Anyone selling a used lab coat?")
    r = post("I have one, size M", other)
    assert r.status_code == 404 and r.json()["message"] == "copy"
    # no gap and no daily count (owner, Dec 23)
    for i in range(65):
        assert post(f"Comment number {i} about the soup").status_code == 200, i
    w.con.close()


def test_a_moderator_never_decides_comments_under_their_own_anonymous_post(env, monkeypatch):
    w = world(env, monkeypatch, word="ad")                                                   # a note for the moderators
    clock(monkeypatch)
    w.con.execute("UPDATE users SET role = 'moderator' WHERE id = ?", (w.ann["id"],))       # the anonymous post's author
    _mod(w.c, w.con, 3, "max"), _mod(w.c, w.con, 4, "zoe")
    rid = w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": "Ask the canteen about it"}).json()["id"]
    url = f"/api/forum-replies/{rid}/mod"
    assert w.c.post(url, headers=tma(1), json={"ok": True}).status_code == 403
    assert w.c.post(url, headers=tma(3), json={"ok": 1}).status_code == 400
    assert w.c.post(url, headers=tma(3), json={"ok": False}).status_code == 204
    r = w.c.post(url, headers=tma(4), json={"ok": True})
    assert r.status_code == 409 and r.json()["message"] == "decided" and r.json()["by"].startswith("Max")
    assert w.c.post("/api/forum-replies/987654321/mod", headers=tma(4), json={"ok": True}).status_code == 404
    w.con.close()


def test_a_report_on_a_deleted_reply_counts_nothing(env, monkeypatch):
    w = world(env, monkeypatch)
    clock(monkeypatch)
    r = w.c.post(f"/api/forum-posts/{w.pid}/replies", headers=tma(1), json={"body": "My anonymous answer"}).json()
    tick(w.cfg, w.tg, w.con)
    msg = w.con.execute("SELECT tg_msg FROM fchan_replies WHERE id = ?", (r["id"],)).fetchone()[0]
    assert w.c.delete(f"/api/forum-replies/{r['id']}", headers=tma(1)).status_code == 204  # its author takes it back
    gate(w.cfg, w.tg, w.con, note(70, 2, to=msg, bot=True, text="/report"))                 # bob reports it a moment later
    assert not w.con.execute("SELECT 1 FROM fchan_reply_reports").fetchone()
    assert not w.con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'tgc_report_ok'").fetchone()  # nobody told "counted"
    w.con.close()


def test_a_resent_comment_or_reply_is_not_posted_twice(env, monkeypatch):
    """A send repeated after its answer was lost on a bad network: refused as a duplicate (the first is in), so the group
    never gets the same words twice; new words, or the same ones much later, go as usual."""
    from kbtu.logic import fchannel_replies as R
    w = world(env, monkeypatch)
    t = clock(monkeypatch)
    logic.fchannel.switch(w.con, "free", False)  # the old rules (fchannel_free.py)
    post = lambda body: w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": body})  # noqa: E731
    assert post("Ask the canteen about it").status_code == 200
    t[0] += 11
    r = post("Ask the canteen about it")
    assert r.status_code == 400 and r.json()["message"] == "duplicate"
    assert post("And the library too").status_code == 200
    t[0] += R.RESENT + 1
    assert post("Ask the canteen about it").status_code == 200
    reply = lambda: w.c.post(f"/api/forum-posts/{w.pid}/replies", headers=tma(1), json={"body": "My anonymous answer"})  # noqa: E731
    assert reply().status_code == 200
    t[0] += 11
    r = reply()
    assert r.status_code == 400 and r.json()["message"] == "duplicate"
    assert w.con.execute("SELECT COUNT(*) FROM fchan_replies WHERE body = 'My anonymous answer'").fetchone()[0] == 1
    w.con.close()


def test_emoji_lengths_match_posts_captions_and_poll_options():
    from kbtu.logic.fchannel import _clean
    from kbtu.logic.fchannel_polls import _option
    from kbtu.logic.fchannel_post import with_head

    emoji = "\U0001f600"
    family = "\U0001f468\u200d\U0001f469\u200d\U0001f467\u200d\U0001f466"
    assert _clean(emoji * 1000, free=True) == emoji * 1000
    with pytest.raises(logic.ApiError):
        _clean(emoji * 1001, free=True)
    assert _option(family * 11, free=True) == family * 11
    with pytest.raises(logic.ApiError):
        _option(family * 12, free=True)
    assert with_head(None, emoji * 450, [1]) == emoji * 450
    with pytest.raises(logic.ApiError):
        with_head(None, emoji * 451, [1])
    head = "\U0001f4da Calculus"
    assert len(with_head(head, "x" * (998 - len(head)), [])) == 1000
    with pytest.raises(logic.ApiError):
        with_head(head, "x" * (999 - len(head)), [])
