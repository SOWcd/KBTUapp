"""A signed comment written in the app under a channel post (logic/fchannel.py comment_*, thread): out at once, the same
AI look after, bot and moderators as an anonymous author's reply, signed with the commenter's short name, shown in the app's thread."""
from __future__ import annotations

import asyncio

import httpx

from test_core import env, login, tma  # noqa: F401  (env: the fixture)
from kbtu import logic, tgc
from test_fchan_replies import clock, gate, group_sends, note, tick, world  # noqa: F401


def app_only(r) -> list[dict]:
    """The thread without the Telegram comments (world's Bob wrote 60 there)."""
    return [c for c in r.json() if not c["tg"]]


def test_thread_pages_can_reach_and_delete_a_quoted_comment_in_the_same_second(env, monkeypatch):
    w = world(env, monkeypatch)
    now = clock(monkeypatch)[0]
    w.con.execute("DELETE FROM fchan_comments WHERE post_id = ?", (w.pid,))
    w.con.executemany("""INSERT INTO fchan_replies (id, post_id, body, status, tg_msg, created_at, published_at)
        VALUES (?, ?, 'App comment', 'live', ?, ?, ?)""", [(i, w.pid, 1000 + i, now, now) for i in range(1, 104)])
    w.con.executemany("INSERT INTO fchan_signed (reply_id, user_id) VALUES (?, ?)", [(i, w.bob["id"]) for i in range(1, 104)])
    w.con.executemany("""INSERT INTO fchan_comments (msg_id, post_id, user_id, at, body, reply_to)
        VALUES (?, ?, ?, ?, 'Telegram comment', 1001)""", [(msg, w.pid, w.ann["id"], now) for msg in (2001, 2002)])
    path = f"/api/forum-posts/{w.pid}/thread"
    newest = w.c.get(path, params={"cursor": ""}, headers=tma(2)).json()
    assert len(newest["items"]) == 100 and newest["items"][-1]["to"]["id"] == 1
    assert newest["items"][0]["id"] == 6
    assert w.c.delete("/api/forum-replies/6", headers=tma(2)).status_code == 204  # deleting the boundary leaves the cursor valid
    older = w.c.get(path, params={"cursor": newest["cursor"]}, headers=tma(2)).json()
    assert [c["id"] for c in older["items"]] == [1, 2, 3, 4, 5] and older["cursor"] is None
    assert w.c.delete("/api/forum-replies/1", headers=tma(2)).status_code == 204
    assert w.c.get(path, params={"cursor": newest["cursor"]}, headers=tma(2)).json()["items"][0]["id"] == 2
    w.con.close()


def test_signed_comment_flow(env, monkeypatch):
    w = world(env, monkeypatch)
    clock(monkeypatch)
    r = w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": "The soup was fine today"}).json()
    assert r.get("state") == "soon", r
    row = w.con.execute("SELECT s.user_id, r.comment_msg FROM fchan_replies r JOIN fchan_signed s ON s.reply_id = r.id WHERE r.id = ?", (r["id"],)).fetchone()
    assert row[0] is not None and row[1] is None                                    # signed: names its commenter, answers the thread
    tick(w.cfg, w.tg, w.con)
    s = group_sends(w.tg)
    assert len(s) == 1 and s[0]["reply_parameters"] == {"message_id": 55} and s[0]["text"].startswith("<b>") and s[0]["text"].endswith("</b>\nThe soup was fine today")
    assert "\U0001f3ad" not in s[0]["text"]                                         # not the anonymous author's mark
    mine = app_only(w.c.get(f"/api/forum-posts/{w.pid}/thread", headers=tma(2)))
    assert [(c["body"], c["mine"], c["anon"], c["state"]) for c in mine] == [("The soup was fine today", True, False, "sent")]
    other = app_only(w.c.get(f"/api/forum-posts/{w.pid}/thread", headers=tma(1)))   # the post's author sees it, not as theirs
    bob = w.con.execute("SELECT id FROM users WHERE tg_id = 2").fetchone()[0]
    assert other[0]["mine"] is False and other[0]["name"] == "Bob T" and (other[0]["person"]["id"], other[0]["person"]["name"]) == (bob, "Bob T")
    assert w.con.execute("SELECT comments FROM fchan_posts WHERE id = ?", (w.pid,)).fetchone()[0] >= 1


def test_signed_comment_rules(env, monkeypatch):
    w = world(env, monkeypatch)
    t = clock(monkeypatch)
    post = lambda body, h=tma(2): w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=h, json={"body": body})  # noqa: E731
    assert post("The soup was fine today").status_code == 200
    assert post("Right after, at once").status_code == 200                          # no gap (owner, Dec 23)
    t[0] += 61
    logic.fchannel.switch(w.con, "free", False)  # the old rules (fchannel_free.py)
    for bad in ("see kbtu.kz", "ask @someone", "x"):
        assert post(bad).status_code == 400
    assert post("My own anonymous post", tma(1)).status_code == 200                 # its author may sign there
    mask = w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(1), json={"body": "Masked under my own post", "anon": True})
    assert mask.status_code == 409                                                  # a mask there is the post's own (replies)


def test_edit_only_my_live_app_comment(env, monkeypatch):
    w = world(env, monkeypatch)
    clock(monkeypatch)
    r = w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": "Soup at noon"}).json()
    url = f"/api/forum-replies/{r['id']}/edit"
    change = {"body": "Soup at one"}
    # The parent post's owner and a moderator get the same answer as for a missing comment.
    login(w.c, 3, "mod")
    w.con.execute("UPDATE users SET role = 'moderator' WHERE tg_id = 3")
    missing = w.c.post("/api/forum-replies/60/edit", headers=tma(2), json=change)  # Bob's Telegram comment
    assert missing.status_code == 404
    for uid in (1, 3):
        refused = w.c.post(url, headers=tma(uid), json=change)
        assert refused.status_code == 404 and refused.json() == missing.json()
    assert w.c.post(url, headers=tma(2), json=change).json() == {"body": "Soup at one", "edited": True}
    w.con.execute("UPDATE fchan_replies SET status = 'hidden' WHERE id = ?", (r["id"],))
    assert w.c.post(url, headers=tma(2), json=change).status_code == 404
    assert w.c.delete(f"/api/forum-replies/{r['id']}", headers=tma(2)).status_code == 204
    assert w.c.post(url, headers=tma(2), json=change).status_code == 404


def test_edit_masked_comment_and_its_telegram_copy(env, monkeypatch, caplog):
    w = world(env, monkeypatch)
    now = clock(monkeypatch)
    path = f"/api/forum-posts/{w.pid}/thread"
    rid = w.c.post(path, headers=tma(2), json={"body": "They close early", "anon": True}).json()["id"]
    tick(w.cfg, w.tg, w.con)
    mid = w.con.execute("SELECT tg_msg FROM fchan_replies WHERE id = ?", (rid,)).fetchone()[0]
    signature = group_sends(w.tg)[-1]["text"].split("\n")[0]
    response = w.c.post(f"/api/forum-posts/{w.pid}/replies", headers=tma(1),
                        json={"body": "Thanks for checking", "to": {"id": rid, "tg": False}})
    assert response.status_code == 200
    tick(w.cfg, w.tg, w.con)

    def read(uid):
        return {c["id"]: c for c in app_only(w.c.get(path, headers=tma(uid)))}

    before = read(1)[rid]
    audit = w.con.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]
    now[0] += 121
    url = f"/api/forum-replies/{rid}/edit"
    edited = w.c.post(url, headers=tma(2), json={"body": "Open until seven", "anon": False})
    assert edited.status_code == 200 and edited.json() == {"body": "Open until seven", "edited": True}
    other = read(1)
    assert other[rid] == before | {"body": "Open until seven", "edited": True}
    assert other[rid]["anon"] and other[rid]["name"] is None and other[rid]["person"] is None and not other[rid]["mine"]
    assert other[response.json()["id"]]["to"]["body"] == "Open until seven"
    assert w.con.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0] == audit

    w.tg.say["editMessageText"] = (500, "Bot error containing account detail")
    tick(w.cfg, w.tg, w.con)
    assert "account detail" not in caplog.text and "tgc editMessageText: 500" in caplog.text
    assert read(1)[rid]["body"] == "Open until seven"
    del w.tg.say["editMessageText"]
    now[0] += 61
    tick(w.cfg, w.tg, w.con)
    edits = [m for m in w.tg.of("editMessageText") if m["message_id"] == mid]
    assert len(edits) == 2 and edits[0] == edits[1]
    assert edits[-1]["chat_id"] == group_sends(w.tg)[0]["chat_id"]
    assert edits[-1]["text"] == f"{signature}\nOpen until seven"
    assert w.con.execute("SELECT tg_msg, edit_sync FROM fchan_replies WHERE id = ?", (rid,)).fetchone()[:] == (mid, None)


def test_rejected_comment_edit_keeps_live_words(env, monkeypatch):
    w = world(env, monkeypatch)
    clock(monkeypatch)
    path = f"/api/forum-posts/{w.pid}/thread"
    rid = w.c.post(path, headers=tma(2), json={"body": "Original comment"}).json()["id"]
    tick(w.cfg, w.tg, w.con)
    before = app_only(w.c.get(path, headers=tma(1)))
    w.rsaid["word"] = "private"
    url = f"/api/forum-replies/{rid}/edit"
    rejected = w.c.post(url, headers=tma(2), json={"body": "Rejected words"})
    assert rejected.status_code == 400 and rejected.json()["message"] == "edit_refused"
    tick(w.cfg, w.tg, w.con)
    assert app_only(w.c.get(path, headers=tma(1))) == before
    assert not w.tg.of("editMessageText")
    w.rsaid["word"] = None  # no answer from the AI never holds the words: saved, a moderator may read them
    assert w.c.post(url, headers=tma(2), json={"body": "Screening unavailable"}).status_code == 200
    assert tuple(w.con.execute("SELECT body, note FROM fchan_replies WHERE id = ?", (rid,)).fetchone()) == ("Screening unavailable", "check")


def test_edit_comment_caption_keeps_the_photo(env, monkeypatch):
    w = world(env, monkeypatch)
    clock(monkeypatch)
    path = f"/api/forum-posts/{w.pid}/thread"
    rid = w.c.post(path, headers=tma(2), json={"body": "Original caption"}).json()["id"]
    tick(w.cfg, w.tg, w.con)
    mid = w.con.execute("SELECT tg_msg FROM fchan_replies WHERE id = ?", (rid,)).fetchone()[0]
    photo = "aa/" + "a" * 64
    w.con.execute("""INSERT INTO fchan_comment_photos (path, reply_id, width, height, msg, created_at)
        VALUES (?, ?, 800, 600, ?, 0)""", (photo, rid, mid))
    url = f"/api/forum-replies/{rid}/edit"
    assert w.c.post(url, headers=tma(2), json={"body": "x" * 901}).status_code == 400
    assert w.c.post(url, headers=tma(2), json={"body": ""}).status_code == 200
    tick(w.cfg, w.tg, w.con)
    assert w.tg.of("editMessageCaption")[-1]["message_id"] == mid
    assert w.tg.of("editMessageCaption")[-1]["caption"] == group_sends(w.tg)[0]["text"].split("\n")[0]
    edited = app_only(w.c.get(path, headers=tma(1)))[0]
    assert edited["edited"] and edited["body"] == "" and len(edited["photos"]) == 1


def _edited_after_report(env, monkeypatch, photo: bool = False):
    """Bob's comment reported by one student, with a moderator (3) about to look at it."""
    w = world(env, monkeypatch)
    clock(monkeypatch)
    login(w.c, 3, "mod")
    login(w.c, 4, "reporter")
    w.con.execute("UPDATE users SET role = 'moderator' WHERE tg_id = 3")
    rid = w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": "Harmless words"}).json()["id"]
    tick(w.cfg, w.tg, w.con)
    if photo:
        w.con.execute("""INSERT INTO fchan_comment_photos (path, reply_id, width, height, msg, created_at)
            SELECT ?, id, 800, 600, tg_msg, 0 FROM fchan_replies WHERE id = ?""", ("aa/" + "a" * 64, rid))
    assert w.c.post(f"/api/forum-replies/{rid}/report", headers=tma(4)).status_code == 204
    return w, rid


def test_a_stale_keep_never_approves_edited_words(env, monkeypatch):
    w, rid = _edited_after_report(env, monkeypatch)
    w.rsaid["word"] = "flag"  # the AI only notes it: the words go live and wait for a moderator
    assert w.c.post(f"/api/forum-replies/{rid}/edit", headers=tma(2), json={"body": "An insult"}).status_code == 200

    def left():
        return w.con.execute("SELECT note, (SELECT COUNT(*) FROM fchan_reply_reports WHERE reply_id = r.id) FROM fchan_replies r WHERE id = ?", (rid,)).fetchone()[:]
    before = left()
    assert before == ("ai", 1)
    url = f"/api/forum-replies/{rid}/mod"
    stale = w.c.post(url, headers=tma(3), json={"ok": True, "seen": "Harmless words"})
    assert stale.status_code == 409 and stale.json()["message"] == "edited"
    assert left() == before
    assert w.c.post(url, headers=tma(3), json={"ok": True, "seen": "An insult"}).status_code == 204
    assert left() == (None, 0)


def test_a_keep_protects_a_photo_comment_until_its_edit(env, monkeypatch):
    w, rid = _edited_after_report(env, monkeypatch, photo=True)

    def keep(words):
        assert w.c.post(f"/api/forum-replies/{rid}/mod", headers=tma(3), json={"ok": True, "seen": words}).status_code == 204

    def reported():
        for uid in (1, 4):
            assert w.c.post(f"/api/forum-replies/{rid}/report", headers=tma(uid)).status_code == 204
        return w.con.execute("SELECT status FROM fchan_replies WHERE id = ?", (rid,)).fetchone()[0]

    def edit(words):
        assert w.c.post(f"/api/forum-replies/{rid}/edit", headers=tma(2), json={"body": words}).status_code == 200
    keep("Harmless words")
    assert reported() == "live"
    edit("Second caption")
    keep("Second caption")      # the new words were read too: protected again
    assert reported() == "live"
    edit("Third caption")
    w.con.execute("DELETE FROM fchan_reply_reports WHERE reply_id = ?", (rid,))
    assert reported() == "hidden"


def test_signed_comment_hidden_and_deleted(env, monkeypatch):
    w = world(env, monkeypatch, word="private")
    clock(monkeypatch)
    r = w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": "Ask the teacher about it"}).json()
    assert r.get("state") == "soon", r                                               # out at once, then hidden by the look
    assert app_only(w.c.get(f"/api/forum-posts/{w.pid}/thread", headers=tma(1))) == []  # hidden: only its author sees it
    assert app_only(w.c.get(f"/api/forum-posts/{w.pid}/thread", headers=tma(2)))[0]["why"] == "private"
    assert w.c.delete(f"/api/forum-replies/{r['id']}", headers=tma(1)).status_code == 404  # not the post's author's to delete
    assert w.c.delete(f"/api/forum-replies/{r['id']}", headers=tma(2)).status_code == 204
    assert app_only(w.c.get(f"/api/forum-posts/{w.pid}/thread", headers=tma(2))) == []


def test_anon_author_answers_a_signed_comment(env, monkeypatch):
    """The bot's message is never in fchan_comments: the anonymous author still answers it by its link."""
    w = world(env, monkeypatch)
    t = clock(monkeypatch)
    r = w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": "The soup was fine today"}).json()
    tick(w.cfg, w.tg, w.con)
    msg = w.con.execute("SELECT tg_msg FROM fchan_replies WHERE id = ?", (r["id"],)).fetchone()[0]
    assert msg
    t[0] += 61
    a = w.c.post(f"/api/forum-posts/{w.pid}/replies", headers=tma(1), json={"body": "Glad you liked it", "link": f"https://t.me/KBTUappForum/{w.mid}?comment={msg}"})
    assert a.status_code == 200 and a.json()["comment"] == msg, a.text


def test_anonymous_comment_never_says_whose(env, monkeypatch):
    """Anyone's anonymous comment: its own nick (not the post's), the bot signs with it; no answer carries the account."""
    from kbtu import texts
    w = world(env, monkeypatch)
    t = clock(monkeypatch)
    login(w.c, 3, "cat")
    r = w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": "The soup was cold again", "anon": True})
    assert r.status_code == 200 and r.json()["state"] == "soon", r.text
    t[0] += 61
    again = w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": "And the tea was too", "anon": True}).json()
    tick(w.cfg, w.tg, w.con)
    a, n, pa, pn = w.con.execute("""SELECT s.nick_a, s.nick_n, p.nick_a, p.nick_n FROM fchan_signed s JOIN fchan_replies r ON r.id = s.reply_id
        JOIN fchan_posts p ON p.id = r.post_id WHERE r.id = ?""", (r.json()["id"],)).fetchone()
    assert (a, n) != (pa, pn)                                                       # never the post author's mask
    sends = group_sends(w.tg)
    assert len(sends) == 2 and all(texts.nick(a, n) in s["text"] for s in sends)    # one voice in the thread
    assert all("bob" not in s["text"].lower() for s in sends)
    seen = app_only(w.c.get(f"/api/forum-posts/{w.pid}/thread", headers=tma(3)))
    assert [(c["anon"], c["nick"], c["name"], c["person"], c["mine"]) for c in seen] == [(True, [a, n], None, None, False)] * 2  # faceless
    assert "2" not in {str(v) for c in seen for k, v in c.items() if k not in ("id", "at", "body", "nick")}
    mine = app_only(w.c.get(f"/api/forum-posts/{w.pid}/thread", headers=tma(2)))
    assert [c["mine"] for c in mine] == [True, True]                                # mine: to me alone, deletable
    assert w.c.delete(f"/api/forum-replies/{again['id']}", headers=tma(2)).status_code == 204


def test_telegram_comments_in_the_thread(env, monkeypatch):
    """A comment written in the group shows in the app with its author as the app shows them (name, photo); a stranger's
    never reaches the thread; an edit follows; one taken down by reports leaves."""
    w = world(env, monkeypatch)
    clock(monkeypatch)
    w.con.execute("UPDATE users SET tg_photo_url = 'https://t.me/i/userpic/320/bob.jpg' WHERE tg_id = 2")
    gate(w.cfg, w.tg, w.con, note(61, 2, text="Is the canteen open late?", first_name="bobby", last_name="b."))
    gate(w.cfg, w.tg, w.con, note(63, 4242, text="Not in the app", first_name="Stranger"))  # tgc.gate deletes it
    tgs = [c for c in w.c.get(f"/api/forum-posts/{w.pid}/thread", headers=tma(1)).json() if c["tg"]]
    assert [(c["id"], c["body"], c["name"], c["anon"], c["mine"]) for c in tgs][-1] == (61, "Is the canteen open late?", "Bob T", False, False)
    bob = w.con.execute("SELECT id FROM users WHERE tg_id = 2").fetchone()[0]
    assert (tgs[-1]["person"]["id"], tgs[-1]["person"]["name"], tgs[-1]["person"]["avatar"]) == (bob, "Bob T", "https://t.me/i/userpic/320/bob.jpg")
    assert all(c["id"] != 63 for c in w.c.get(f"/api/forum-posts/{w.pid}/thread", headers=tma(1)).json())
    edit = note(61, 2, text="Is the canteen open late on Friday?")
    edit["edited_message"] = edit.pop("message")
    gate(w.cfg, w.tg, w.con, edit)
    assert [c["body"] for c in w.c.get(f"/api/forum-posts/{w.pid}/thread", headers=tma(1)).json() if c["id"] == 61] == ["Is the canteen open late on Friday?"]
    w.con.execute("UPDATE fchan_comments SET gone = 1 WHERE msg_id = 61")
    assert all(c["id"] != 61 for c in w.c.get(f"/api/forum-posts/{w.pid}/thread", headers=tma(1)).json())


def test_report_from_the_thread(env, monkeypatch):
    """Report in the app: an app comment as a /report on the bot's message; a Telegram one as a /report on it."""
    w = world(env, monkeypatch)
    clock(monkeypatch)
    login(w.c, 3, "cat")
    r = w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": "The soup was cold again", "anon": True}).json()
    tick(w.cfg, w.tg, w.con)
    assert w.c.post(f"/api/forum-replies/{r['id']}/report", headers=tma(3)).status_code == 204
    assert w.con.execute("SELECT COUNT(*) FROM fchan_reply_reports WHERE reply_id = ?", (r["id"],)).fetchone()[0] == 1
    assert w.c.post("/api/forum-replies/999999/report", headers=tma(3)).status_code == 404
    assert w.c.post(f"/api/forum-posts/{w.pid}/tg/60/report", headers=tma(3)).status_code == 204
    assert w.con.execute("SELECT COUNT(*) FROM tgc_reports").fetchone()[0] == 1
    assert w.c.post(f"/api/forum-posts/{w.pid}/tg/12345/report", headers=tma(3)).status_code == 404


def test_anonymous_comment_in_the_mod_queue(env, monkeypatch):
    """An anonymous comment the AI hid reaches the moderators as an anonymous post does: its nick, the hour, never whose."""
    import json
    w = world(env, monkeypatch, word="threat")
    clock(monkeypatch)
    mod = login(w.c, 3, "mod")
    w.con.execute("UPDATE users SET role = 'moderator' WHERE id = ?", (mod["id"],))
    r = w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": "Ask the teacher about the soup", "anon": True}).json()
    assert r["state"] == "soon"
    held = [x for x in w.c.get("/api/forum-posts/mod", headers=tma(3)).json()["replies"]["held"] if x["id"] == r["id"]]
    assert len(held) == 1 and held[0]["anon"] is True and held[0]["nick"] and held[0]["at"] % 3600 == 0
    assert "bob" not in json.dumps(held).lower()
    # a moderator agrees before its author is back: they still read why, nobody else sees it
    assert w.c.post(f"/api/forum-replies/{r['id']}/mod", headers=tma(3), json={"ok": False}).status_code == 204
    seen = lambda tg: {x["id"]: x.get("why") for x in w.c.get(f"/api/forum-posts/{w.pid}/thread", headers=tma(tg)).json() if not x["tg"]}  # noqa: E731
    assert seen(2).get(r["id"]) == "threat" and r["id"] not in seen(1)


def test_telegram_comments_only_to_students_deleted_by_their_author_and_forgotten(env, monkeypatch):
    """Telegram names and words reach verified students alone; my own Telegram comment deletes from the app (gone, and
    the bot deletes it in the group); the words leave the app after TG_KEEP days."""
    from kbtu.logic import daily, fchannel as F
    w = world(env, monkeypatch)
    t = clock(monkeypatch)
    tg = lambda h: [c for c in w.c.get(f"/api/forum-posts/{w.pid}/thread", headers=h).json() if c["tg"]]  # noqa: E731
    assert [c["id"] for c in tg(tma(1))] == [60]
    stranger = w.c.get(f"/api/forum-posts/{w.pid}/thread", headers=tma(9))
    assert stranger.status_code != 200 or not [c for c in stranger.json() if c["tg"]]  # not a student: none of Telegram's
    assert w.c.delete(f"/api/forum-posts/{w.pid}/tg/60", headers=tma(1)).status_code == 404  # not mine
    n = w.con.execute("SELECT comments FROM fchan_posts WHERE id = ?", (w.pid,)).fetchone()[0]
    assert w.c.delete(f"/api/forum-posts/{w.pid}/tg/60", headers=tma(2)).status_code == 204
    assert tg(tma(1)) == [] and tuple(w.con.execute("SELECT gone, body FROM fchan_comments WHERE msg_id = 60").fetchone()) == (1, None)
    assert w.con.execute("SELECT comments FROM fchan_posts WHERE id = ?", (w.pid,)).fetchone()[0] == n - 1
    assert w.c.delete(f"/api/forum-posts/{w.pid}/tg/60", headers=tma(2)).status_code == 404  # once
    async def bot_round():
        async with httpx.AsyncClient(transport=httpx.MockTransport(w.tg)) as http:
            await tgc.tick(w.cfg, http, w.con)
    asyncio.run(bot_round())
    assert any(60 in b.get("message_ids", []) for b in w.tg.of("deleteMessages"))  # out of the discussion group
    gate(w.cfg, w.tg, w.con, note(62, 2, text="Still here a month on?"))
    assert [c["id"] for c in tg(tma(1))] == [62]
    t[0] += F.TG_KEEP * 86400 + 1
    F.tg_words_forget(w.con)
    assert tg(tma(1)) == [] and tuple(w.con.execute("SELECT gone, body, name FROM fchan_comments WHERE msg_id = 62").fetchone()) == (0, None, None)
    assert F.tg_words_forget in daily.stats_day.__code__.co_names or "tg_words_forget" in daily.stats_day.__code__.co_names


def test_anonymous_comment_mark_is_not_the_authors(env, monkeypatch):
    """An anonymous commenter's signature is its own bare masked nick, never the post author's (texts.FCH_REPLY_NICK); a Telegram
    user writing that mark is posing (tgc.posing)."""
    from kbtu import texts
    w = world(env, monkeypatch)
    clock(monkeypatch)
    w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": "The soup was cold again", "anon": True})
    tick(w.cfg, w.tg, w.con)
    a, n = w.con.execute("SELECT nick_a, nick_n FROM fchan_signed").fetchone()
    mark = texts.FCH_COMMENT_NICK.format(nick=texts.nick(a, n))
    sent = group_sends(w.tg)[-1]["text"]
    assert sent.startswith(f"<b>{mark}</b>\n") and texts.FCH_REPLY_NICK.format(nick=texts.nick(a, n)) not in sent
    assert tgc.posing({"first_name": "Bob"}, "hi\n" + mark) and tgc.posing({"first_name": mark})


def _fa(w, uid: int) -> list:
    return [tuple(r) for r in w.con.execute("SELECT ref FROM bot_outbox WHERE user_id = ? AND kind = 'fch_comments' AND ref LIKE 'fa:%'", (uid,))]


def test_reply_to_a_comment(env, monkeypatch):
    """Reply in the sheet: the bot answers that comment's message in the group, the thread quotes it, its author hears
    from the bot (a template, never who); a reply to my own comment tells nobody."""
    from kbtu import outbox, texts
    w = world(env, monkeypatch)
    t = clock(monkeypatch)
    cat = login(w.c, 3, "cat")
    w.con.execute("UPDATE users SET can_dm = 1")
    post = lambda h, body, **kw: w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=h, json={"body": body, **kw})  # noqa: E731
    first = post(tma(2), "The soup was fine today").json()
    tick(w.cfg, w.tg, w.con)
    m1 = w.con.execute("SELECT tg_msg FROM fchan_replies WHERE id = ?", (first["id"],)).fetchone()[0]
    assert post(tma(3), "Which soup?", to={"id": 999999}).status_code == 404               # not a comment of this thread
    assert post(tma(3), "Which soup?", to={"id": "1"}).status_code == 400
    r = post(tma(3), "Which soup was it?", to={"id": first["id"], "tg": False})
    assert r.status_code == 200 and r.json()["state"] == "soon", r.text
    w.tg.calls.clear()
    tick(w.cfg, w.tg, w.con)
    s = group_sends(w.tg)
    assert len(s) == 1 and s[0]["reply_parameters"] == {"message_id": m1}                    # a real reply in the discussion
    reply, = [c for c in app_only(w.c.get(f"/api/forum-posts/{w.pid}/thread", headers=tma(1))) if c["id"] == r.json()["id"]]
    assert reply["to"] == {"id": first["id"], "tg": False, "body": "The soup was fine today", "mine": False, "anon": False, "nick": None, "name": "Bob T"}
    # with a nickname the quote says it, as the comment itself does
    w.con.execute("UPDATE users SET nick = 'Night Owl' WHERE id = ?", (w.bob["id"],))
    reply, = [c for c in app_only(w.c.get(f"/api/forum-posts/{w.pid}/thread", headers=tma(1))) if c["id"] == r.json()["id"]]
    assert reply["to"]["name"] == "Night Owl"
    w.con.execute("UPDATE users SET nick = NULL WHERE id = ?", (w.bob["id"],))
    assert _fa(w, w.bob["id"]) == [(f"fa:{w.pid}",)] and not _fa(w, cat["id"])
    m, = [m for m in outbox._due(w.con) if m["user_id"] == w.bob["id"] and m["ref"].startswith("fa:")]
    assert outbox._take(w.con, m, True) == (*texts.bot_message("ru", "fch_comment_reply"), f"fp_{w.pid}")
    # my own comment answered by me: nobody told
    t[0] += 61
    mine = post(tma(3), "Me again, on my own words", to={"id": r.json()["id"]}).json()
    tick(w.cfg, w.tg, w.con)
    assert w.con.execute("SELECT tg_msg > 0 FROM fchan_replies WHERE id = ?", (mine["id"],)).fetchone()[0] and not _fa(w, cat["id"])
    # a Telegram comment answered: Telegram tells its author itself, the thread still quotes it (to students)
    t[0] += 61
    tgr = post(tma(3), "Same question here", to={"id": 60, "tg": True}).json()
    assert w.con.execute("SELECT comment_msg FROM fchan_replies WHERE id = ?", (tgr["id"],)).fetchone()[0] == 60
    tick(w.cfg, w.tg, w.con)
    q, = [c["to"] for c in app_only(w.c.get(f"/api/forum-posts/{w.pid}/thread", headers=tma(1))) if c["id"] == tgr["id"]]
    assert (q["id"], q["tg"], q["name"]) == (60, True, "Bob T")
    w.con.execute("UPDATE users SET nick = 'Night Owl' WHERE id = ?", (w.bob["id"],))      # a nickname, on a Telegram comment too
    q, = [c["to"] for c in app_only(w.c.get(f"/api/forum-posts/{w.pid}/thread", headers=tma(1))) if c["id"] == tgr["id"]]
    assert q["name"] == "Night Owl"


def test_reply_to_an_anonymous_comment_never_says_whose(env, monkeypatch):
    """An anonymous comment answered: the quote is its mask, its author is told (to them alone), the answer says nothing
    of them; an anonymous reply tells its target nothing of who wrote it either."""
    import json
    w = world(env, monkeypatch)
    t = clock(monkeypatch)
    cat = login(w.c, 3, "cat")
    w.con.execute("UPDATE users SET can_dm = 1")
    w.con.execute("UPDATE users SET nick = 'Night Owl' WHERE id = ?", (w.bob["id"],))
    anon = w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": "The soup was cold again", "anon": True}).json()
    tick(w.cfg, w.tg, w.con)
    t[0] += 61
    r = w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(3), json={"body": "Cold for me too", "anon": True, "to": {"id": anon["id"]}})
    assert r.status_code == 200, r.text
    assert "2" not in {str(v) for k, v in r.json().items() if k not in ("id", "at")}
    tick(w.cfg, w.tg, w.con)
    seen = app_only(w.c.get(f"/api/forum-posts/{w.pid}/thread", headers=tma(3)))
    q = [c["to"] for c in seen if c["id"] == r.json()["id"]][0]
    assert (q["anon"], q["name"], q["mine"]) == (True, None, False) and q["nick"] and "person" not in q
    assert "bob" not in json.dumps(seen).lower() and "Night Owl" not in json.dumps(seen)
    assert _fa(w, w.bob["id"]) and not _fa(w, cat["id"])
    note_row = w.con.execute("SELECT payload FROM bot_outbox WHERE user_id = ? AND ref LIKE 'fa:%'", (w.bob["id"],)).fetchone()[0]
    assert note_row == "{}"                                                                  # nothing of who answered


def test_telegram_reply_to_an_app_comment(env, monkeypatch):
    """Answered in Telegram, a comment the bot sent from the app: its signer hears it (Telegram tells nobody, the bot
    wrote it), the post's author gets no "your anonymous reply" note for it, and the app quotes what it answers."""
    w = world(env, monkeypatch)
    clock(monkeypatch)
    login(w.c, 3, "cat")
    w.con.execute("UPDATE users SET can_dm = 1")
    first = w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": "The soup was fine today"}).json()
    tick(w.cfg, w.tg, w.con)
    m1 = w.con.execute("SELECT tg_msg FROM fchan_replies WHERE id = ?", (first["id"],)).fetchone()[0]
    w.con.execute("DELETE FROM bot_outbox")
    gate(w.cfg, w.tg, w.con, note(81, 3, to=m1, bot=True, text="Which one?"))
    assert w.con.execute("SELECT reply_to FROM fchan_comments WHERE msg_id = 81").fetchone()[0] == m1
    assert _fa(w, w.bob["id"])
    assert not w.con.execute("SELECT 1 FROM bot_outbox WHERE user_id = ? AND payload LIKE '%answer%'", (w.ann["id"],)).fetchone()
    q, = [c["to"] for c in w.c.get(f"/api/forum-posts/{w.pid}/thread", headers=tma(1)).json() if c["tg"] and c["id"] == 81]
    assert (q["id"], q["tg"], q["body"]) == (first["id"], False, "The soup was fine today")
    gate(w.cfg, w.tg, w.con, note(82, 3, text="Under the post itself"))
    assert w.con.execute("SELECT reply_to FROM fchan_comments WHERE msg_id = 82").fetchone()[0] is None


def test_reply_whose_comment_left(env, monkeypatch):
    """The answered comment gone before the bot sends: a signed reply goes under the post instead; the thread marks a
    reply whose comment left; the anonymous author answers in the sheet by the same pointer."""
    from kbtu.logic import fchannel as F
    w = world(env, monkeypatch)
    t = clock(monkeypatch)
    login(w.c, 3, "cat")
    r = w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(3), json={"body": "Same question here", "to": {"id": 60, "tg": True}}).json()
    assert F.reply_sending(w.con, r["id"])
    F.reply_missing(w.con, r["id"])
    row = w.con.execute("SELECT status, comment_msg, tg_msg FROM fchan_replies WHERE id = ?", (r["id"],)).fetchone()
    assert tuple(row) == ("live", None, None)                                               # queued again, under the post
    w.con.execute("UPDATE fchan_comments SET gone = 1 WHERE msg_id = 60")
    t[0] += 61
    a = w.c.post(f"/api/forum-posts/{w.pid}/replies", headers=tma(1), json={"body": "Glad you asked", "to": {"id": 60, "tg": True}})
    assert a.status_code == 404                                                              # gone: nothing to answer
    gate(w.cfg, w.tg, w.con, note(61, 2, text="Still open?"))
    a = w.c.post(f"/api/forum-posts/{w.pid}/replies", headers=tma(1), json={"body": "Yes, till ten", "to": {"id": 61, "tg": True}})
    assert a.status_code == 200 and a.json()["comment"] == 61, a.text
    own, = [c for c in w.c.get(f"/api/forum-posts/{w.pid}/thread", headers=tma(1)).json() if c["id"] == a.json()["id"] and not c["tg"]]
    assert (own["mine"], own["anon"], own["to"]["id"]) == (True, True, 61)                  # the post's author: theirs, as the mask
    assert not [c for c in w.c.get(f"/api/forum-posts/{w.pid}/thread", headers=tma(2)).json() if c["id"] == a.json()["id"] and not c["tg"]]  # not sent yet
    w.con.execute("INSERT INTO fchan_replies (id, post_id, comment_msg, body, status, tg_msg, created_at) VALUES (424242, ?, 60, 'An old reply', 'live', 9090, ?)", (w.pid, t[0]))
    old, = [c for c in w.c.get(f"/api/forum-posts/{w.pid}/thread", headers=tma(2)).json() if c["id"] == 424242 and not c["tg"]]
    assert old["to"] == {"gone": True}


def test_what_a_blocked_person_signed_is_left_out(env, monkeypatch):
    """Everywhere (Telegram, the browser, both apps): their signed comments and posts go; an anonymous one never does (one that
    vanished with the block would tell whose it is)."""
    w = world(env, monkeypatch)
    t = clock(monkeypatch)
    login(w.c, 3, "cat")
    bob = w.con.execute("SELECT id FROM users WHERE tg_id = 2").fetchone()[0]
    w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": "The soup was fine today"})
    t[0] += 61
    w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": "The tea was too cold", "anon": True})
    tick(w.cfg, w.tg, w.con)
    w.con.execute("""INSERT INTO fchan_posts (id, user_id, body, anon, status, tg_msg, created_at, posted_at)
        VALUES (901, ?, 'Signed by Bob', 0, 'live', 9001, ?, ?), (902, ?, 'Nobody knows', 1, 'live', 9002, ?, ?)""", (bob, t[0], t[0], bob, t[0], t[0]))

    def seen(h):
        thread = w.c.get(f"/api/forum-posts/{w.pid}/thread", headers=h).json()
        feed = w.c.get("/api/forum-posts/feed/page", headers=h).json()["posts"]
        faces = sum(len(p["faces"]) for p in feed)
        return {c["body"] for c in thread if not c["tg"]}, any(c["tg"] for c in thread), {p["id"] for p in feed} & {901, 902}, faces
    everything = ({"The soup was fine today", "The tea was too cold"}, True, {901, 902})
    # a signed post Bob commented on in Telegram: his face is on its row, once he agreed to the policy
    w.con.execute("UPDATE users SET policy_version = ? WHERE id = ?", (logic.account.CONSENT, bob))
    w.con.execute("""INSERT INTO fchan_posts (id, user_id, body, anon, status, tg_msg, created_at, posted_at, comments)
        SELECT 903, id, 'Signed by Cat', 0, 'live', 9003, ?, ?, 1 FROM users WHERE tg_id = 3""", (t[0], t[0]))
    w.con.execute("INSERT INTO fchan_comments (msg_id, post_id, user_id, at, body, name) VALUES (9900, 903, ?, ?, 'Hi', 'B')", (bob, t[0]))
    before = seen(tma(3))
    assert before[:3] == everything
    assert w.c.post("/api/blocks", headers=tma(3), json={"user": bob}).status_code == 204
    after = seen(tma(3))
    assert after[:3] == ({"The tea was too cold"}, False, {902}) and after[3] < before[3]  # nor their face on a post
    assert seen(tma(2)) == before  # the blocked one is told nothing
    assert w.c.post("/api/blocks", headers=tma(3), json={"user": bob, "on": False}).status_code == 204
    assert seen(tma(3)) == before
    w.con.execute("UPDATE fchan_comments SET at = at - 31 * 86400 WHERE msg_id = 9900")  # past the 30 days its words had
    assert seen(tma(3))[3] < before[3]


def test_missing_discussion_root_holds_comments_without_starving_other_posts(env, monkeypatch):
    w = world(env, monkeypatch)
    clock(monkeypatch)
    ids = [w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": f"Answer number {i}"}).json()["id"] for i in range(5)]
    other = w.c.post("/api/forum-posts", headers=tma(2), json={"body": "A different discussion"}).json()["id"]
    w.con.execute("UPDATE fchan_posts SET tg_msg = 9000 WHERE id = ?", (other,))
    w.con.execute("INSERT INTO meta (key, value) VALUES ('fchcopy:9000', '9100')")
    later = w.c.post(f"/api/forum-posts/{other}/thread", headers=tma(2), json={"body": "An unrelated answer"}).json()["id"]
    w.con.execute("UPDATE fchan_replies SET send_at = send_at - 1 WHERE id != ?", (later,))
    w.tg.say["sendMessage"] = (400, "Bad Request: message to be replied not found")
    tick(w.cfg, w.tg, w.con)
    assert [tuple(r) for r in w.con.execute("SELECT status, why FROM fchan_replies WHERE id IN (?, ?, ?, ?, ?)", ids)] == [("held", "tgno")] * 5
    before = len(group_sends(w.tg))
    del w.tg.say["sendMessage"]
    tick(w.cfg, w.tg, w.con)
    assert [m["reply_parameters"] for m in group_sends(w.tg)[before:]] == [{"message_id": 9100}]
    assert w.con.execute("SELECT tg_msg FROM fchan_replies WHERE id = ?", (later,)).fetchone()[0] > 0


def test_the_authors_signed_comment_under_their_anonymous_post_is_a_strangers_to_everyone_else(env, monkeypatch):
    """Ann signs under her own anonymous post, Cat under it too: to Bob, in the group and in everyone's notices the two
    differ only in their words and names; the same words as Ann's mask a moment ago are refused either way round."""
    import json
    from kbtu import texts
    w = world(env, monkeypatch)
    t = clock(monkeypatch)
    cat = login(w.c, 3, "cat")
    w.con.execute("UPDATE users SET can_dm = 1")
    path = f"/api/forum-posts/{w.pid}/thread"
    mine = w.c.post(path, headers=tma(1), json={"body": "Signed by the author"})
    assert mine.status_code == 200 and mine.json()["state"] == "soon", mine.text
    theirs = w.c.post(path, headers=tma(3), json={"body": "Signed by a reader"}).json()
    tick(w.cfg, w.tg, w.con)
    # the group: each under its short name alone, nothing of the post's mark or nick
    nick = texts.nick(*w.con.execute("SELECT nick_a, nick_n FROM fchan_posts WHERE id = ?", (w.pid,)).fetchone())
    sends = {m["text"].split("\n", 1)[1]: m for m in group_sends(w.tg)}
    for body in ("Signed by the author", "Signed by a reader"):
        m = sends[body]
        assert m["reply_parameters"] == {"message_id": 55} and "\U0001f3ad" not in m["text"] and nick not in m["text"]
        assert m["text"].count("\n") == 1 and m["text"].startswith("<b>") and "\u00b7" not in m["text"]  # never the author's mark
    # Bob's thread: the same fields, the same kinds of values
    seen = {x["id"]: x for x in app_only(w.c.get(path, headers=tma(2)))}
    ann, cats = seen[mine.json()["id"]], seen[theirs["id"]]
    same = lambda x: {k: v for k, v in x.items() if k not in ("id", "body", "at", "name", "person")}  # noqa: E731
    assert same(ann) == same(cats) and ann["anon"] is False and ann["mine"] is False and ann["nick"] is None
    assert set(ann["person"]) == set(cats["person"]) and ann["person"]["id"] == w.ann["id"]
    assert str(nick) not in json.dumps(seen[mine.json()["id"]])
    # Bob answers both: each signer hears it alike, Bob and Cat hear nothing of Ann's own comment
    before = {r[0] for r in w.con.execute("SELECT user_id FROM bot_outbox WHERE kind = 'fch_comments' AND user_id != ?", (w.ann["id"],))}
    assert before == set()
    for x, body in ((mine.json()["id"], "Answer to the author"), (theirs["id"], "Answer to the reader")):
        assert w.c.post(path, headers=tma(2), json={"body": body, "to": {"id": x, "tg": False}}).status_code == 200
        tick(w.cfg, w.tg, w.con)
    assert _fa(w, w.ann["id"]) == _fa(w, cat["id"]) == [(f"fa:{w.pid}",)] and not _fa(w, w.bob["id"])
    q = {x["id"]: x["to"] for x in app_only(w.c.get(path, headers=tma(2))) if x.get("to")}
    to_ann, to_cat = (next(v for v in q.values() if v["id"] == x) for x in (mine.json()["id"], theirs["id"]))
    assert {k: v for k, v in to_ann.items() if k not in ("id", "body", "name")} == {k: v for k, v in to_cat.items() if k not in ("id", "body", "name")}
    assert to_ann["anon"] is False and to_ann["nick"] is None
    # the same words as the mask, then signed (or the other way): refused, the two would be one person
    t[0] += 61
    assert w.c.post(f"/api/forum-posts/{w.pid}/replies", headers=tma(1), json={"body": "Same words both ways"}).status_code == 200
    again = w.c.post(path, headers=tma(1), json={"body": "Same words both ways"})
    assert again.status_code == 400 and again.json()["message"] == "twice"          # not a resend: the app gives the words back
    t[0] += 61
    assert w.c.post(path, headers=tma(1), json={"body": "Signed first this time"}).status_code == 200
    back = w.c.post(f"/api/forum-posts/{w.pid}/replies", headers=tma(1), json={"body": "Signed first this time"})
    assert back.status_code == 400 and back.json()["message"] == "twice"
    # nor by an edit: my signed words made into my mask's
    signed = w.c.post(path, headers=tma(1), json={"body": "Something else entirely"}).json()["id"]
    tick(w.cfg, w.tg, w.con)
    t[0] += 121
    edit = w.c.post(f"/api/forum-replies/{signed}/edit", headers=tma(1), json={"body": "Same words both ways"})
    assert edit.status_code == 400 and edit.json()["message"] == "twice"
    assert w.c.post(path, headers=tma(2), json={"body": "Same words both ways"}).status_code == 200  # another person: free to
