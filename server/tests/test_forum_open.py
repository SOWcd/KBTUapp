"""Publish first, look after (owner, Dec 24): every post, comment, reply, edit, poll and photo goes out at once; the AI
reads the words after (routes/fchannel.look). A threat, someone's private data or an anonymous author's sexual words about a
person is hidden at once in the app and in Telegram, its author told in the app, a moderator may bring it back; any other doubt
only leaves a note in the moderators' queue, and so does a look that never came: a silent or broken AI, a restart. Telegram and the AI are mocked."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

from fastapi import BackgroundTasks

from kbtu import ai, db, logic
from kbtu.logic import fchannel_post
from test_core import env, login, tma  # noqa: F401  (env: the fixture)
from test_fchannel import CH, setup, tick
from test_fchannel_photos import TG, upload
from test_fchan_replies import clock, group_sends, world

# the four comments a moderator released in seconds on prod (Dec 24): published; hate leaves a note, rude words about a person none
FOUR = {"\u0414\u0430\u0443\u043d": "flag", "\u0411\u0430\u0431\u044b \u0437\u043b\u043e": "flag",
        "\u0421\u0443\u043a\u0430 \u0410\u043c\u0438\u0440 \u0445\u0430\u043d": "person", "\u042f \u0442\u0432\u043e\u0439 \u0440\u043e\u0442": "flag"}
THREAT = "I will find you after the exam and break your legs"
PHONE = "Her number is eight seven zero one, one two three, four five, six seven, call her at night"


def words_say(monkeypatch, verdicts: dict[str, str | None], *, reply: bool = False) -> list[str]:
    """The AI's look answering per text (absent: OK); the texts it was asked about."""
    asked: list[str] = []

    async def look(_cfg, _http, text, con=None, only=None, **kw):
        asked.append(text)
        return verdicts.get(text, "ok")
    monkeypatch.setattr(ai, "screen_reply" if reply else "screen_post", look)
    return asked


def why_says(monkeypatch, said: dict | None) -> None:
    async def why(_cfg, _http, text, verdict, con=None, only=None):
        return said
    monkeypatch.setattr(ai, "explain", why)


def moderator(c, con, uid: int = 3) -> dict:
    m = login(c, uid, "mod")
    con.execute("UPDATE users SET role = 'moderator' WHERE id = ?", (m["id"],))
    return m


def mine(c, uid: int, pid: int) -> dict | None:
    return next((x for x in c.get("/api/forum-posts/feed/page?order=new", headers=tma(uid)).json()["posts"] if x["id"] == pid), None)


def status(con, pid: int) -> tuple:
    return tuple(con.execute("SELECT status, why, note FROM fchan_posts WHERE id = ?", (pid,)).fetchone())


def test_a_slow_silent_or_broken_ai_leaves_the_post_up(env, monkeypatch):
    c, cfg, said, _ = setup(env, monkeypatch)
    login(c, 1, "ann")
    con = db.connect(cfg.db_path)
    tg = TG()
    at_look: list[str] = []

    async def slow(_cfg, _http, text, _con=None, only=None, **kw):
        # the post is out before the AI is even asked: live, the bot's next round sends it
        at_look.append(con.execute("SELECT status FROM fchan_posts ORDER BY id DESC LIMIT 1").fetchone()[0])
        await asyncio.sleep(0.3)
        return None  # no answer in the end
    monkeypatch.setattr(ai, "screen_post", slow)
    p = c.post("/api/forum-posts", headers=tma(1), json={"body": "Is the gym open on Sunday?"}).json()
    assert p["status"] == "live" and at_look == ["live"]
    assert status(con, p["id"]) == ("live", None, "check")

    async def broken(*a, **kw):
        raise RuntimeError("the provider fell over")
    monkeypatch.setattr(ai, "screen_post", broken)
    q = c.post("/api/forum-posts", headers=tma(1), json={"body": "Where do I get a student card?"}).json()
    assert q["status"] == "live" and status(con, q["id"]) == ("live", None, "check")
    tick(cfg, tg, con)
    assert [b["text"].split("\n")[0] for b in tg.of("sendMessage") if b["chat_id"] == CH] == ["Is the gym open on Sunday?", "Where do I get a student card?"]
    moderator(c, con)
    q = c.get("/api/forum-posts/mod", headers=tma(3)).json()
    assert q["held"] == [] and q["noted"] == []                                           # the look may still be on its way
    con.execute("UPDATE fchan_posts SET created_at = created_at - 61")
    noted = c.get("/api/forum-posts/mod", headers=tma(3)).json()["noted"]
    assert [x["note"] for x in noted] == ["check", "check"]                               # nobody looked: a moderator does
    assert c.get("/api/me", headers=tma(3)).json()["counters"]["inbox"] == 2
    assert c.post(f"/api/forum-posts/{p['id']}/mod", headers=tma(3), json={"ok": True}).status_code == 204
    assert status(con, p["id"]) == ("live", None, None)


def test_a_look_cut_off_by_a_restart_reaches_the_inbox(env, monkeypatch):
    """The process stops between the answer and the look: the post and the comment are up, unread; after a minute a moderator has both."""
    w = world(env, monkeypatch)
    t = clock(monkeypatch)
    moderator(w.c, w.con)
    monkeypatch.setattr(BackgroundTasks, "add_task", lambda *a, **kw: None)
    post = w.c.post("/api/forum-posts", headers=tma(1), json={"body": "Registration opens on Tuesday"}).json()
    comment = w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": "Thanks for confirming"}).json()
    waiting = lambda: {x["key"]: x["data"]["note"] for x in w.c.get("/api/admin/inbox", headers=tma(3)).json()["items"]}  # noqa: E731
    assert waiting() == {}
    t[0] += logic.fchannel.CHECK_OVER + 1
    assert waiting() == {f"fpost:{post['id']}": "check", f"freply:{comment['id']}": "check"}


def test_an_edit_waits_for_its_own_look_and_a_flood_of_them_costs_one(env, monkeypatch):
    c, cfg, said, _ = setup(env, monkeypatch)
    login(c, 1, "ann")
    con = db.connect(cfg.db_path)
    p = c.post("/api/forum-posts", headers=tma(1), json={"body": "Is the gym open on Sunday?"}).json()
    assert status(con, p["id"]) == ("live", None, None)                                   # read, fine
    tick(cfg, TG(), con)
    looks: list[tuple] = []
    monkeypatch.setattr(BackgroundTasks, "add_task", lambda self, f, *a: looks.append((f, a)))
    for day in ("Monday", "Tuesday", "Friday"):
        assert c.post(f"/api/forum-posts/{p['id']}/edit", headers=tma(1), json={"body": f"Is the gym open on {day}?"}).status_code == 200
    assert status(con, p["id"]) == ("live", None, "check")
    asked = words_say(monkeypatch, {})

    async def run():
        for f, a in looks:
            await f(*a)
    asyncio.run(run())
    assert asked == ["Is the gym open on Friday?"] and status(con, p["id"]) == ("live", None, None)


def test_a_keep_from_an_old_card_never_spares_edited_words_the_look(env, monkeypatch):
    c, cfg, said, _ = setup(env, monkeypatch, "person")
    login(c, 1, "ann")
    con = db.connect(cfg.db_path)
    moderator(c, con)
    p = c.post("/api/forum-posts", headers=tma(1), json={"body": "Is the gym open on Sunday?"}).json()
    tick(cfg, TG(), con)
    looks: list[tuple] = []
    with monkeypatch.context() as m:
        m.setattr(BackgroundTasks, "add_task", lambda self, f, *a: looks.append((f, a)))
        assert c.post(f"/api/forum-posts/{p['id']}/edit", headers=tma(1), json={"body": THREAT}).status_code == 200
        assert c.post(f"/api/forum-posts/{p['id']}/mod", headers=tma(3), json={"ok": True}).status_code == 204  # the card of the old words
    words_say(monkeypatch, {THREAT: "threat"})
    [(f, a)] = looks
    asyncio.run(f(*a))
    assert status(con, p["id"])[:2] == ("hidden", "threat")


def test_an_admins_undo_leaves_the_card_to_any_moderator(env, monkeypatch):
    c, cfg, said, _ = setup(env, monkeypatch, "private")
    login(c, 1, "ann"), login(c, 4, "boss")
    con = db.connect(cfg.db_path)
    moderator(c, con)
    con.execute("UPDATE users SET role = 'admin' WHERE tg_id = 4")
    p = c.post("/api/forum-posts", headers=tma(1), json={"body": "A question for tomorrow"}).json()
    assert c.post(f"/api/forum-posts/{p['id']}/mod", headers=tma(4), json={"ok": False}).status_code == 204
    assert c.post(f"/api/forum-posts/{p['id']}/restore", headers=tma(3)).status_code == 403  # over an admin: never
    row = next(x for x in c.get("/api/admin/inbox", headers=tma(4)).json()["done"] if x["target"] == f"fchan:{p['id']}")
    assert c.post(f"/api/admin/done/{row['id']}/undo", headers=tma(4)).status_code == 204
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'fch_declined'").fetchone()
    assert c.post(f"/api/forum-posts/{p['id']}/mod", headers=tma(3), json={"ok": True}).status_code == 204
    assert status(con, p["id"])[0] == "live"


def test_an_old_post_hidden_today_keeps_its_thirty_days(env, monkeypatch):
    c, cfg, said, _ = setup(env, monkeypatch)
    login(c, 1, "ann")
    con = db.connect(cfg.db_path)
    p = c.post("/api/forum-posts", headers=tma(1), json={"body": THREAT}).json()
    con.execute("UPDATE fchan_posts SET created_at = created_at - 40 * 86400")
    assert logic.fchannel.settle(con, p["id"], THREAT, "threat") == "threat"
    logic.fchannel_bot.sweep(con)
    assert status(con, p["id"])[:2] == ("hidden", "threat")
    con.execute("UPDATE audit_log SET at = at - 31 * 86400")
    con.execute("DELETE FROM meta WHERE key = 'fch_sweep'")
    logic.fchannel_bot.sweep(con)
    assert not con.execute("SELECT 1 FROM fchan_posts WHERE id = ?", (p["id"],)).fetchone()


def test_undo_of_a_confirmed_hide_waits_again_and_publishes_nothing(env, monkeypatch):
    w = world(env, monkeypatch, word="private")
    moderator(w.c, w.con)
    words_say(monkeypatch, {"A question for tomorrow": "private"})
    post = w.c.post("/api/forum-posts", headers=tma(1), json={"body": "A question for tomorrow"}).json()
    reply = w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": "An answer for tomorrow"}).json()
    for path, target, table, rid in (("forum-posts", "fchan", "fchan_posts", post["id"]), ("forum-replies", "fchanr", "fchan_replies", reply["id"])):
        assert w.c.post(f"/api/{path}/{rid}/mod", headers=tma(3), json={"ok": False}).status_code == 204
        row = next(x for x in w.c.get("/api/admin/inbox", headers=tma(3)).json()["done"] if x["target"] == f"{target}:{rid}")
        assert w.c.post(f"/api/admin/done/{row['id']}/undo", headers=tma(3)).status_code == 204
        assert tuple(w.con.execute(f"SELECT status, why FROM {table} WHERE id = ?", (rid,)).fetchone()) == ("hidden", "private")
        # Bring back is another word: it publishes
        assert w.c.post(f"/api/{path}/{rid}/restore", headers=tma(3)).status_code == 204
        assert w.con.execute(f"SELECT status FROM {table} WHERE id = ?", (rid,)).fetchone()[0] == "live"


def undo(w, target: str) -> int:
    row = next(x for x in w.c.get("/api/admin/inbox", headers=tma(3)).json()["done"] if x["target"] == target)
    return w.c.post(f"/api/admin/done/{row['id']}/undo", headers=tma(3)).status_code


def test_undo_of_a_held_ones_take_down_sends_nothing(env, monkeypatch):
    """A lost send may be up already, a refused one may carry the AI's harm: Undo gives the card back, with its question and its note."""
    w = world(env, monkeypatch)
    moderator(w.c, w.con)
    post = w.c.post("/api/forum-posts", headers=tma(1), json={"body": "A question for tomorrow"}).json()["id"]
    reply = w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": "An answer for tomorrow"}).json()["id"]
    for path, target, table, rid, why, note in (("forum-posts", "fchan", "fchan_posts", post, "tgno", "threat"), ("forum-posts", "fchan", "fchan_posts", post, "lost", None),
                                                ("forum-replies", "fchanr", "fchan_replies", reply, "lost", None)):
        row = lambda: tuple(w.con.execute(f"SELECT status, why, note FROM {table} WHERE id = ?", (rid,)).fetchone())  # noqa: E731, B023
        w.con.execute(f"UPDATE {table} SET status = 'held', why = ?, note = ?, tg_msg = NULL WHERE id = ?", (why, note, rid))
        assert w.c.post(f"/api/{path}/{rid}/mod", headers=tma(3), json={"ok": False}).status_code == 204
        assert row()[:2] == ("hidden", "moderator")
        assert undo(w, f"{target}:{rid}") == 204
        assert row() == ("held", why, note)
        if why == "lost":  # Bring back from the week's list asks the same question first
            assert w.c.post(f"/api/{path}/{rid}/mod", headers=tma(3), json={"ok": False}).status_code == 204
            assert w.c.post(f"/api/{path}/{rid}/restore", headers=tma(3)).status_code == 204
            assert row() == ("held", "lost", None)
            assert w.c.post(f"/api/{path}/{rid}/mod", headers=tma(3), json={"ok": True}).status_code == 409


def test_undo_of_a_line_from_before_publishes_nothing_the_ai_hid(env, monkeypatch):
    w = world(env, monkeypatch)
    moderator(w.c, w.con)
    words_say(monkeypatch, {"A question for tomorrow": "private"})
    pid = w.c.post("/api/forum-posts", headers=tma(1), json={"body": "A question for tomorrow"}).json()["id"]
    assert w.c.post(f"/api/forum-posts/{pid}/mod", headers=tma(3), json={"ok": False}).status_code == 204
    w.con.execute("UPDATE audit_log SET data = '{}' WHERE action = 'fchan_hide'")
    assert undo(w, f"fchan:{pid}") == 404
    assert status(w.con, pid)[:2] == ("hidden", "moderator")


def test_words_nobody_read_never_pass_as_read(env, monkeypatch):
    c, cfg, said, _ = setup(env, monkeypatch)
    login(c, 1, "ann")
    con = db.connect(cfg.db_path)
    moderator(c, con)
    p = c.post("/api/forum-posts", headers=tma(1), json={"body": "Is the gym open on Sunday?"}).json()["id"]
    tick(cfg, TG(), con)
    con.execute("UPDATE fchan_posts SET created_at = created_at - 3600")
    words_say(monkeypatch, {THREAT: None})                                                # the AI is silent
    assert c.post(f"/api/forum-posts/{p}/edit", headers=tma(1), json={"body": THREAT}).status_code == 200
    noted = lambda: [x["id"] for x in c.get("/api/forum-posts/mod", headers=tma(3)).json()["noted"]]  # noqa: E731
    assert noted() == [p]                                                                 # at once: editing again and again hides nothing
    keep = lambda seen: c.post(f"/api/forum-posts/{p}/mod", headers=tma(3), json={"ok": True, "seen": seen})  # noqa: E731
    r = keep("Is the gym open on Sunday?")                                                # the card of the old words
    assert r.status_code == 409 and r.json()["message"] == "edited" and noted() == [p]
    # taken down from the old card and undone inside the minute: up again, still unread
    assert c.post(f"/api/forum-posts/{p}/mod", headers=tma(3), json={"ok": False}).status_code == 204
    assert c.post(f"/api/forum-posts/{p}/restore", headers=tma(3)).status_code == 204
    assert status(con, p) == ("live", None, "check") and noted() == [p]
    assert keep(THREAT).status_code == 204 and noted() == []


def test_a_sooner_delete_never_waits_for_a_later_one(env, monkeypatch):
    w = world(env, monkeypatch)
    t = clock(monkeypatch)
    moderator(w.c, w.con)
    rid = w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": "See you at noon"}).json()["id"]
    tick(w.cfg, w.tg, w.con)
    assert logic.fchannel.reply_settle(w.con, rid, "private") == "private"
    assert w.c.post(f"/api/forum-posts/{w.pid}/mod", headers=tma(3), json={"ok": False}).status_code == 204
    assert w.con.execute("SELECT drop_at FROM fchan_replies WHERE id = ?", (rid,)).fetchone()[0] == t[0]
    at = lambda: w.con.execute("SELECT at FROM tg_unpost WHERE msg_id = ?", (w.mid,)).fetchone()[0]  # noqa: E731
    assert at() == t[0] + logic.fchannel.UNDO_WINDOW
    assert w.c.delete(f"/api/forum-posts/{w.pid}", headers=tma(1)).status_code == 204       # its author: now
    assert at() == t[0]


def test_a_comment_hidden_on_its_way_calls_nobody(env, monkeypatch):
    w = world(env, monkeypatch)
    w.con.execute("DELETE FROM bot_outbox")
    w.con.execute("UPDATE users SET can_dm = 1 WHERE id = ?", (w.ann["id"],))
    rid = w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": "See you at noon"}).json()["id"]
    assert logic.fchannel.reply_sending(w.con, rid)
    assert logic.fchannel.reply_settle(w.con, rid, "private") == "private"
    logic.fchannel.reply_sent(w.con, rid, 777)
    called = lambda: [r[0] for r in w.con.execute("SELECT user_id FROM bot_outbox WHERE kind = 'fch_comments'")]  # noqa: E731
    assert called() == []
    rid = w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": "See you at one"}).json()["id"]
    assert logic.fchannel.reply_sending(w.con, rid)
    logic.fchannel.reply_sent(w.con, rid, 778)                                            # one that stays up does
    assert called() == [w.ann["id"]]


def test_the_ais_doubt_about_an_edit_survives_an_old_card(env, monkeypatch):
    c, cfg, said, _ = setup(env, monkeypatch)
    login(c, 1, "ann"), login(c, 2, "bob")
    con = db.connect(cfg.db_path)
    moderator(c, con)
    p = c.post("/api/forum-posts", headers=tma(1), json={"body": "Is the gym open on Sunday?"}).json()["id"]
    tick(cfg, TG(), con)
    assert c.post("/api/reports", headers=tma(2), json={"target": "fpost", "id": p, "reason": "insult"}).status_code == 204
    words_say(monkeypatch, {"The dean is a fool, ask anyone": "flag"})
    assert c.post(f"/api/forum-posts/{p}/edit", headers=tma(1), json={"body": "The dean is a fool, ask anyone"}).status_code == 200
    keep = lambda seen: c.post(f"/api/admin/reports/fpost/{p}", headers=tma(3), json={"remove": False, "seen": seen})  # noqa: E731
    r = keep("Is the gym open on Sunday?")                                                # the report's card of the old words
    assert r.status_code == 409 and r.json()["message"] == "edited" and status(con, p) == ("live", None, "ai")
    # taken down from the week's list and undone: the doubt is still a moderator's to read
    assert c.post(f"/api/forum-posts/{p}/mod", headers=tma(3), json={"ok": False}).status_code == 204
    assert c.post(f"/api/forum-posts/{p}/restore", headers=tma(3)).status_code == 204
    assert status(con, p) == ("live", None, "ai")
    assert keep("The dean is a fool, ask anyone").status_code == 204 and status(con, p) == ("live", None, None)


def test_a_published_anonymous_post_waiting_for_a_word_outlives_its_authors_account(env, monkeypatch):
    """Its card gone at the moment the account is would tell a moderator whose it was; one that never went out goes."""
    w = world(env, monkeypatch)
    never = w.c.post("/api/forum-posts", headers=tma(1), json={"body": "A question for tomorrow", "anon": True}).json()["id"]
    w.con.execute("UPDATE fchan_posts SET status = 'held', why = 'tgno', tg_msg = NULL WHERE id IN (?, ?)", (w.pid, never))
    logic.account.delete_me(w.con, logic.Viewer(w.ann["id"], "user", True))
    [(pid, uid, st)] = [tuple(r) for r in w.con.execute("SELECT id, user_id, status FROM fchan_posts WHERE status = 'held'")]
    assert (pid, st) == (w.pid, "held") and uid != w.ann["id"]


def test_an_old_discussions_telegram_comment_is_not_taken_off_the_new_count(env, monkeypatch):
    w = world(env, monkeypatch)
    w.con.execute("UPDATE fchan_posts SET tg_msg = 990001, comments = 1 WHERE id = ?", (w.pid,))
    logic.fchannel.copied(w.con, 990001, 1000)                                            # Bob's 60 was under the copy before it
    logic.fchannel.tg_comment_gone(w.con, 60)
    assert w.con.execute("SELECT comments FROM fchan_posts WHERE id = ?", (w.pid,)).fetchone()[0] == 1


def test_a_post_brought_back_before_its_delete_counts_its_new_thread(env, monkeypatch):
    w = world(env, monkeypatch)
    moderator(w.c, w.con)
    w.con.execute("UPDATE fchan_posts SET comments = 5, rules_msg = 70 WHERE id = ?", (w.pid,))
    body = w.con.execute("SELECT body FROM fchan_posts WHERE id = ?", (w.pid,)).fetchone()[0]
    assert logic.fchannel.settle(w.con, w.pid, body, "threat") == "threat"
    assert w.c.post(f"/api/forum-posts/{w.pid}/restore", headers=tma(3)).status_code == 204
    assert tuple(w.con.execute("SELECT tg_msg, comments, rules_msg FROM fchan_posts WHERE id = ?", (w.pid,)).fetchone()) == (None, 0, None)


def test_the_four_examples_stay_published_and_noted(env, monkeypatch):
    w = world(env, monkeypatch)
    clock(monkeypatch)
    asked = words_say(monkeypatch, FOUR, reply=True)
    moderator(w.c, w.con)
    ids = {}
    for text in FOUR:
        r = w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": text, "anon": True}).json()
        assert r["state"] == "soon", r
        ids[text] = r["id"]
    assert asked == list(FOUR)
    tick(w.cfg, w.tg, w.con)
    assert sorted(s["text"].split("\n", 1)[1] for s in group_sends(w.tg)) == sorted(FOUR)      # all four in the group
    thread = [x["body"] for x in w.c.get(f"/api/forum-posts/{w.pid}/thread", headers=tma(1)).json() if not x["tg"]]
    assert sorted(thread) == sorted(FOUR)                                                 # and in the app, for everyone
    q = w.c.get("/api/forum-posts/mod", headers=tma(3)).json()["replies"]
    noted = {x["body"]: x["note"] for x in q["live"] if x["note"]}
    assert noted == {t: "ai" for t, v in FOUR.items() if v == "flag"} and q["held"] == []
    inbox = w.c.get("/api/admin/inbox", headers=tma(3))
    if inbox.status_code == 200:  # the Admin inbox lists them as notes to look at
        assert {i["key"] for i in inbox.json()["items"] if i["kind"] == "freply"} >= {f"freply:{i}" for t, i in ids.items() if FOUR[t] == "flag"}
    # dismissed: up as it was, the note gone; hidden: out of the group
    rid = ids["\u0414\u0430\u0443\u043d"]
    assert w.c.post(f"/api/forum-replies/{rid}/mod", headers=tma(3), json={"ok": True}).status_code == 204
    assert tuple(w.con.execute("SELECT status, note FROM fchan_replies WHERE id = ?", (rid,)).fetchone()) == ("live", None)
    rid = ids["\u0421\u0443\u043a\u0430 \u0410\u043c\u0438\u0440 \u0445\u0430\u043d"]
    assert w.c.post(f"/api/forum-replies/{rid}/mod", headers=tma(3), json={"ok": False}).status_code == 204
    assert w.con.execute("SELECT status FROM fchan_replies WHERE id = ?", (rid,)).fetchone()[0] == "hidden"


def test_the_four_as_posts_stay_published_and_noted(env, monkeypatch):
    c, cfg, said, _ = setup(env, monkeypatch)
    login(c, 1, "ann")
    con = db.connect(cfg.db_path)
    words_say(monkeypatch, {t + " \u043d\u0430\u043f\u0438\u0441\u0430\u043b": v for t, v in FOUR.items()})
    tg = TG()
    ps = [c.post("/api/forum-posts", headers=tma(1), json={"body": t + " \u043d\u0430\u043f\u0438\u0441\u0430\u043b", "anon": True}).json() for t in FOUR]
    assert [p["status"] for p in ps] == ["live"] * 4
    tick(cfg, tg, con)
    assert len([b for b in tg.of("sendMessage") if b["chat_id"] == CH]) == 4
    assert [status(con, p["id"]) for p in ps] == [("live", None, "ai" if v == "flag" else None) for v in FOUR.values()]
    moderator(c, con)
    q = c.get("/api/forum-posts/mod", headers=tma(3)).json()
    hate = {p["id"] for p, v in zip(ps, FOUR.values()) if v == "flag"}
    assert {x["id"] for x in q["noted"]} == hate and q["held"] == []  # one hour: no order within it
    assert all(x["author"] is None for x in q["noted"])                                   # anonymous: nobody, to moderators too
    assert c.post(f"/api/forum-posts/{ps[0]['id']}/mod", headers=tma(3), json={"ok": True}).status_code == 204  # dismissed
    assert status(con, ps[0]["id"]) == ("live", None, None)
    assert {x["id"] for x in c.get("/api/forum-posts/mod", headers=tma(3)).json()["noted"]} == hate - {ps[0]["id"]}


def test_a_threat_is_hidden_after_it_went_out(env, monkeypatch):
    """The look comes back after the bot's round sent it: out of the app and the channel together."""
    c, cfg, said, _ = setup(env, monkeypatch, verdict=None)
    login(c, 1, "ann"), login(c, 2, "bob")
    con = db.connect(cfg.db_path)
    tg = TG()
    p = c.post("/api/forum-posts", headers=tma(1), json={"body": THREAT, "anon": True}).json()
    assert p["status"] == "live"
    tick(cfg, tg, con)
    msg = con.execute("SELECT tg_msg FROM fchan_posts WHERE id = ?", (p["id"],)).fetchone()[0]
    assert msg > 0 and mine(c, 2, p["id"])
    assert logic.fchannel.settle(con, p["id"], THREAT, "threat") == "threat"             # the look, late
    assert status(con, p["id"]) == ("hidden", "threat", None)
    assert mine(c, 2, p["id"]) is None                                                    # gone from everyone's feed
    me = mine(c, 1, p["id"])
    assert me["status"] == "hidden" and me["human"] and me["review"]["kind"] == "threat"  # its author sees why
    tick(cfg, tg, con)
    assert msg in [b["message_id"] for b in tg.of("deleteMessage")]                       # and the channel loses it
    # the author is told in the app; the bot's word waits for the owner's yes (HIDDEN_NOTICE)
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'fch_hidden'").fetchone()
    # nobody is named: the audit line has no actor, the queue no author
    assert tuple(con.execute("SELECT actor_id FROM audit_log WHERE action = 'fchan_ai_hide' AND target = ?", (f"fchan:{p['id']}",)).fetchone()) == (None,)
    moderator(c, con)
    held = c.get("/api/forum-posts/mod", headers=tma(3)).json()["held"]
    assert [(x["id"], x["why"], x["author"]) for x in held] == [(p["id"], "threat", None)]
    # the author disputes it (the words are on the row), a moderator brings it back: in the channel anew
    assert c.post(f"/api/forum-posts/{p['id']}/appeal", headers=tma(1)).status_code == 200
    assert c.get("/api/forum-posts/mod", headers=tma(3)).json()["held"][0]["appeal"] is True
    assert c.post(f"/api/forum-posts/{p['id']}/mod", headers=tma(3), json={"ok": True}).status_code == 204
    assert status(con, p["id"])[0] == "live"
    tick(cfg, tg, con)
    assert [b["text"].split("\n")[0] for b in tg.of("sendMessage") if b["chat_id"] == CH][-1] == THREAT


def test_a_threat_or_a_phone_is_hidden_with_the_author_told(env, monkeypatch):
    c, cfg, said, _ = setup(env, monkeypatch)
    login(c, 1, "ann"), login(c, 2, "bob")
    con = db.connect(cfg.db_path)
    tg = TG()
    words_say(monkeypatch, {THREAT: "threat", PHONE: "private"})
    why_says(monkeypatch, {"quote": "", "reason": "It gives away someone's phone number.", "fix": "Leave the number out."})
    monkeypatch.setattr(logic.fchannel_post, "HIDDEN_NOTICE", True)
    for text, harm in ((THREAT, "threat"), (PHONE, "private")):
        p = c.post("/api/forum-posts", headers=tma(1), json={"body": text}).json()
        assert p["status"] == "live"                                                      # published first
        assert status(con, p["id"])[:2] == ("hidden", harm)                               # then hidden by the look
        me = mine(c, 1, p["id"])
        assert me["review"]["kind"] == harm and me["review"]["explain"]["reason"]
        assert mine(c, 2, p["id"]) is None
        assert con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'fch_hidden' AND ref = ?", (f"fx:{p['id']}",)).fetchone()
    tick(cfg, tg, con)
    assert not [b for b in tg.of("sendMessage") if b["chat_id"] == CH]                   # hidden before the round: never sent


def test_a_hidden_comment_leaves_the_group_and_its_author_sees_why(env, monkeypatch):
    w = world(env, monkeypatch)
    clock(monkeypatch)
    words_say(monkeypatch, {PHONE: "private"}, reply=True)
    why_says(monkeypatch, {"quote": "", "reason": "It gives away someone's phone number.", "fix": "Leave the number out."})
    moderator(w.c, w.con)
    r = w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": PHONE, "anon": True}).json()
    assert r["state"] == "soon"                                                           # out at once
    tick(w.cfg, w.tg, w.con)
    assert not group_sends(w.tg)                                                          # hidden before the round sent it
    others = [x for x in w.c.get(f"/api/forum-posts/{w.pid}/thread", headers=tma(1)).json() if not x["tg"]]
    assert others == []
    me = [x for x in w.c.get(f"/api/forum-posts/{w.pid}/thread", headers=tma(2)).json() if not x["tg"]]
    assert [(x["why"], x["reason"]) for x in me] == [("private", "It gives away someone's phone number.")]
    held = w.c.get("/api/forum-posts/mod", headers=tma(3)).json()["replies"]["held"]
    assert [(x["id"], x["why"]) for x in held] == [(r["id"], "private")] and held[0]["anon"]
    assert [tuple(x) for x in w.con.execute("SELECT actor_id FROM audit_log WHERE action = 'fchan_reply_ai_hide'").fetchall()] == [(None,)]
    # a moderator brings it back: out in the group after all
    assert w.c.post(f"/api/forum-replies/{r['id']}/mod", headers=tma(3), json={"ok": True}).status_code == 204
    tick(w.cfg, w.tg, w.con)
    assert [s["text"].split("\n", 1)[1] for s in group_sends(w.tg)] == [PHONE]


def test_an_anonymous_photo_and_a_poll_go_out_at_once(env, monkeypatch):
    c, cfg, said, _ = setup(env, monkeypatch)
    login(c, 1, "ann")
    con = db.connect(cfg.db_path)
    tg = TG()
    ph = upload(c, 1)
    p = c.post("/api/forum-posts", headers=tma(1), json={"body": "Guess where this is on campus", "anon": True, "photos": [ph["id"]]}).json()
    poll = c.post("/api/forum-posts", headers=tma(1), json={"body": "Which exam week works best?", "anon": True,
                                                            "poll": {"options": ["The first", "The second"], "days": 1}}).json()
    assert p["status"] == poll["status"] == "live"
    assert status(con, p["id"]) == status(con, poll["id"]) == ("live", None, None)
    tick(cfg, tg, con)
    assert any(m == "sendPhoto" for m, _ in tg.calls) or tg.of("sendMediaGroup")          # the photo, nobody's yes asked
    assert any("Which exam week works best?" in b["text"] for b in tg.of("sendMessage") if b["chat_id"] == CH)
    assert all(con.execute("SELECT tg_msg FROM fchan_posts WHERE id = ?", (x["id"],)).fetchone()[0] > 0 for x in (p, poll))


def test_an_edit_goes_on_at_once_and_its_words_get_the_look(env, monkeypatch):
    c, cfg, said, _ = setup(env, monkeypatch)
    login(c, 1, "ann")
    con = db.connect(cfg.db_path)
    tg = TG()
    p = c.post("/api/forum-posts", headers=tma(1), json={"body": "Selling my old calculator, cheap"}).json()
    tick(cfg, tg, con)
    words_say(monkeypatch, {THREAT: "threat"})
    e = c.post(f"/api/forum-posts/{p['id']}/edit", headers=tma(1), json={"body": "Selling my old calculator, very cheap", "photos": []}).json()
    assert e["state"] == "done"
    assert tuple(con.execute("SELECT body, status FROM fchan_posts WHERE id = ?", (p["id"],)).fetchone()) == ("Selling my old calculator, very cheap", "live")
    c.post(f"/api/forum-posts/{p['id']}/edit", headers=tma(1), json={"body": THREAT, "photos": []})
    assert status(con, p["id"])[:2] == ("hidden", "threat")
    # a look at words an edit has replaced since never touches the post
    assert logic.fchannel.settle(con, p["id"], "Selling my old calculator, cheap", "threat") is None


# the AI's word -> what is left on the row: (signed, anonymous)
LEFT = {"ok": (("live", None), ("live", None)), "person": (("live", None),) * 2, "sexual": (("hidden", None),) * 2,
        "threat": (("hidden", None),) * 2, "private": (("hidden", None),) * 2, "flag": (("live", "ai"),) * 2, "ad": (("live", "ad"),) * 2}


def test_what_each_word_leaves_signed_and_masked(env, monkeypatch):
    w = world(env, monkeypatch)
    clock(monkeypatch)
    monkeypatch.setattr(fchannel_post, "_repeat", lambda *a: False)
    told = []

    async def look(_cfg, _http, text, con=None, *, anon, **kw):
        told.append(anon)
        return text.split()[0].lower()
    monkeypatch.setattr(ai, "screen_post", look)
    monkeypatch.setattr(ai, "screen_reply", look)
    row = lambda table, rid: tuple(w.con.execute(f"SELECT status, note FROM {table} WHERE id = ?", (rid,)).fetchone())  # noqa: E731
    for word, left in LEFT.items():
        for anon in (False, True):
            body = {"body": f"{word} is what the model says, {'masked' if anon else 'named'}", "anon": anon}
            p = w.c.post("/api/forum-posts", headers=tma(2), json=body).json()
            r = w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json=body).json()
            assert (row("fchan_posts", p["id"]), row("fchan_replies", r["id"])) == (left[anon],) * 2, (word, anon)
            assert told[-2:] == [anon] * 2
    # the anonymous post's author answering under it is anonymous too, though no row names them
    r = w.c.post(f"/api/forum-posts/{w.pid}/replies", headers=tma(1), json={"body": "person is what the model says"}).json()
    assert told[-1] is True and row("fchan_replies", r["id"]) == ("live", None)


def test_a_fine_word_after_a_take_down_counts_for_the_undo(env, monkeypatch):
    w = world(env, monkeypatch, word=None)  # the look hasn't answered yet
    clock(monkeypatch)
    moderator(w.c, w.con)
    rid = w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": "The soup was fine today"}).json()["id"]
    assert w.c.post(f"/api/forum-replies/{rid}/mod", headers=tma(3), json={"ok": False}).status_code == 204
    note = lambda: w.con.execute("SELECT note FROM fchan_replies WHERE id = ?", (rid,)).fetchone()[0]  # noqa: E731
    logic.fchannel.reply_settle(w.con, rid, "flag")
    assert note() == "check"
    logic.fchannel.reply_settle(w.con, rid, "ok")
    assert note() is None


def test_the_dropped_notes_leave_the_queue(env, monkeypatch):
    w = world(env, monkeypatch)
    post = lambda anon, note: w.con.execute("INSERT INTO fchan_posts (user_id, body, anon, status, created_at, note) VALUES (2, 'words', ?, 'live', 0, ?)", (anon, note)).lastrowid  # noqa: E731
    posts = [post(0, "person"), post(1, "person"), post(1, "noise"), post(0, "ad"), post(0, "check")]
    replies = [w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": f"Words {a}", "anon": a}).json()["id"] for a in (False, True)]
    replies.append(w.c.post(f"/api/forum-posts/{w.pid}/replies", headers=tma(1), json={"body": "My own words"}).json()["id"])
    w.con.execute("UPDATE fchan_replies SET note = 'person'")
    w.con.executescript(dict(db.MIGRATIONS)[352])
    note = lambda table, i: w.con.execute(f"SELECT note FROM {table} WHERE id = ?", (i,)).fetchone()[0]  # noqa: E731
    assert [note("fchan_posts", i) for i in posts] == [None, "person", None, "ad", "check"]
    assert [note("fchan_replies", i) for i in replies] == [None, "person", "person"]


def test_the_eval_is_whole():
    cases = json.loads((Path(__file__).parents[1] / "tools/forum_eval.json").read_text())
    passes = [x for x in cases if x["want"] == "OK"]
    assert len(passes) >= 20 and len(cases) - len(passes) >= 10 and {x["lang"] for x in cases} == {"ru", "kk", "en"}
    assert {x["want"] for x in cases} == set(ai.POST_WORDS) and {x["author"] for x in cases} == {"signed", "anonymous"}
