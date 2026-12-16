"""A signed comment written in the app under a channel post (logic/fchannel.py comment_*, thread): the same AI look,
bot and moderators as an anonymous author's reply, signed with the commenter's short name, shown in the app's thread."""
from __future__ import annotations

import asyncio

import httpx

from test_core import env, login, tma  # noqa: F401  (env: the fixture)
from kbtu import tgc
from test_fchan_replies import clock, gate, group_sends, note, tick, world  # noqa: F401


def app_only(r) -> list[dict]:
    """The thread without the Telegram comments (world's Bob wrote 60 there)."""
    return [c for c in r.json() if not c["tg"]]


def test_signed_comment_flow(env, monkeypatch):
    w = world(env, monkeypatch)
    clock(monkeypatch)
    r = w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": "The soup was fine today"}).json()
    assert r.get("state") == "soon", r
    row = w.con.execute("SELECT s.user_id, r.comment_msg FROM fchan_replies r JOIN fchan_signed s ON s.reply_id = r.id WHERE r.id = ?", (r["id"],)).fetchone()
    assert row[0] is not None and row[1] is None                                    # signed: names its commenter, answers the thread
    tick(w.cfg, w.tg, w.con)
    s = group_sends(w.tg)
    assert len(s) == 1 and s[0]["reply_parameters"] == {"message_id": 55} and s[0]["text"].startswith("The soup was fine today\n\n<i>— ")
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
    assert post("Right after, too soon").status_code == 429                         # REPLY_GAP
    t[0] += 61
    for bad in ("see kbtu.kz", "ask @someone", "x"):
        assert post(bad).status_code == 400
    assert post("My own anonymous post", tma(1)).status_code == 409                 # its author answers as the mask


def test_signed_comment_held_and_deleted(env, monkeypatch):
    w = world(env, monkeypatch, word="person")
    clock(monkeypatch)
    r = w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": "Ask the teacher about it"}).json()
    assert r.get("state") == "held", r
    assert app_only(w.c.get(f"/api/forum-posts/{w.pid}/thread", headers=tma(1))) == []  # held: only its author sees it
    assert app_only(w.c.get(f"/api/forum-posts/{w.pid}/thread", headers=tma(2)))[0]["state"] == "held"
    assert w.c.delete(f"/api/forum-replies/{r['id']}", headers=tma(1)).status_code == 404  # not the post's author's to delete
    assert w.c.delete(f"/api/forum-replies/{r['id']}", headers=tma(2)).status_code == 204
    assert app_only(w.c.get(f"/api/forum-posts/{w.pid}/thread", headers=tma(2))) == []


def test_anon_author_answers_a_signed_comment(env, monkeypatch):
    """The bot's message is never in fchan_comments: the anonymous author still answers it by its link, and it counts
    toward their day's replies as a comment from Telegram does."""
    from kbtu.logic import fchannel as F
    w = world(env, monkeypatch)
    t = clock(monkeypatch)
    p = w.con.execute("SELECT * FROM fchan_posts WHERE id = ?", (w.pid,)).fetchone()
    cap = F.reply_cap(w.con, p)
    r = w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": "The soup was fine today"}).json()
    tick(w.cfg, w.tg, w.con)
    msg = w.con.execute("SELECT tg_msg FROM fchan_replies WHERE id = ?", (r["id"],)).fetchone()[0]
    assert msg and F.reply_cap(w.con, p) == cap + 1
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
    """A held anonymous comment reaches the moderators as an anonymous post does: its nick, the hour, never whose."""
    import json
    w = world(env, monkeypatch, word="person")
    clock(monkeypatch)
    mod = login(w.c, 3, "mod")
    w.con.execute("UPDATE users SET role = 'moderator' WHERE id = ?", (mod["id"],))
    r = w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": "Ask the teacher about the soup", "anon": True}).json()
    assert r["state"] == "held"
    held = [x for x in w.c.get("/api/forum-posts/mod", headers=tma(3)).json()["replies"]["held"] if x["id"] == r["id"]]
    assert len(held) == 1 and held[0]["anon"] is True and held[0]["nick"] and held[0]["at"] % 3600 == 0
    assert "bob" not in json.dumps(held).lower()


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
    """An anonymous commenter's signature is marked as a comment, never the post author's bare "🎭 nick"; a Telegram
    user writing that mark is posing (tgc.posing)."""
    from kbtu import texts
    w = world(env, monkeypatch)
    clock(monkeypatch)
    w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(2), json={"body": "The soup was cold again", "anon": True})
    tick(w.cfg, w.tg, w.con)
    a, n = w.con.execute("SELECT nick_a, nick_n FROM fchan_signed").fetchone()
    mark = texts.FCH_COMMENT_NICK.format(nick=texts.nick(a, n))
    sent = group_sends(w.tg)[-1]["text"]
    assert mark in sent and texts.FCH_REPLY_NICK.format(nick=texts.nick(a, n)) + "<" not in sent
    assert tgc.posing({"first_name": "Bob"}, "hi\n" + mark) and tgc.posing({"first_name": mark})
