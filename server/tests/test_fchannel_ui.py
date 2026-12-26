"""The forum UI rework's server side (Nov 10, Codex's ranked list): the feed's time is when the post went out, never when
it was written; what the faces by a count may tell; why the AI hid my post survives a reload (to me alone); no
pace."""
from __future__ import annotations

import pytest

from kbtu import db, logic
from test_core import delete_now, env, login, set_clock, tma  # noqa: F401  (env: the fixture)
from test_fchannel import setup, tick
from test_fchannel_photos import TG, upload


def test_public_time_and_faces_on_anonymous(env, monkeypatch):
    c, cfg, said, _ = setup(env, monkeypatch, verdict="flag")
    login(c, 1, "ann"), login(c, 2, "bob"), login(c, 4, "mod")
    con = db.connect(cfg.db_path)
    con.execute("UPDATE users SET role = 'moderator' WHERE tg_id = 4")
    p = c.post("/api/forum-posts", headers=tma(1), json={"body": "A quiet confession here", "anon": True}).json()
    con.execute("UPDATE fchan_posts SET created_at = 1000 WHERE id = ?", (p["id"],))       # written long ago, held since
    assert c.post(f"/api/forum-posts/{p['id']}/mod", headers=tma(4), json={"ok": True}).status_code == 204
    tick(cfg, TG(), con)
    row = next(x for x in c.get("/api/forum-posts/feed/page?order=new", headers=tma(2)).json()["posts"] if x["id"] == p["id"])
    out = con.execute("SELECT posted_at FROM fchan_posts WHERE id = ?", (p["id"],)).fetchone()[0]
    assert out > 1000 and row["at"] == out                                                        # when it went out
    # its author, commenting there from Telegram, stands as anyone does: left out, their absence would tell
    con.execute("UPDATE fchan_posts SET comments = 1 WHERE id = ?", (p["id"],))
    con.execute("INSERT INTO fchan_comments (msg_id, post_id, user_id, at) VALUES (5, ?, 1, ?)", (p["id"], logic.now()))
    con.execute("UPDATE students SET consent_version = ?", (logic.CONSENT,))
    row = next(x for x in c.get("/api/forum-posts/feed/page?order=new", headers=tma(4)).json()["posts"] if x["id"] == p["id"])
    assert row["comments"] == 1 and [f["name"] for f in row["faces"]] == ["A"]
    con.close()


@pytest.mark.parametrize("anon", [0, 1])
def test_faces_by_the_count_tell_nothing_of_a_mask(env, monkeypatch, anon):
    """One mask per nick, a blank one, the same for every reader; the same person's signed comments are a face apart. What
    happens to an account (a ban, a block, a consent) moves its face alone, never its mask. Private answers, the author's
    own mask, hidden and unsent comments are in nobody's stack."""
    c, cfg, _, _ = setup(env, monkeypatch)
    ann, bob, cat, dan = (login(c, i, n)["id"] for i, n in enumerate(("ann", "bob", "cat", "dan"), 1))
    monkeypatch.setattr(logic.fchannel, "FACES", 10)
    con = db.connect(cfg.db_path)
    con.execute("UPDATE students SET consent_version = ?", (logic.CONSENT,))
    con.execute("""INSERT INTO fchan_posts (id, user_id, body, anon, status, tg_msg, comments, created_at, posted_at, nick_a, nick_n)
        VALUES (900, ?, 'Who is in the library?', ?, 'live', 900, 5, 0, 0, 0, 0)""", (ann, anon))

    def say(msg: int, who: int | None, nick: tuple = (None, None), status: str = "live", sent: bool = True) -> None:
        con.execute("INSERT INTO fchan_replies (id, post_id, body, status, tg_msg, created_at) VALUES (?, 900, 'Me too', ?, ?, 0)", (msg, status, msg if sent else None))
        if who:
            con.execute("INSERT INTO fchan_signed (reply_id, user_id, anon, nick_a, nick_n) VALUES (?, ?, ?, ?, ?)", (msg, who, int(nick[0] is not None), *nick))

    def stack(tg: int) -> list[dict]:
        return next(x for x in c.get("/api/forum-posts/feed/page?order=new", headers=tma(tg)).json()["posts"] if x["id"] == 900)["faces"]
    mask, face = {"avatar": None, "name": "", "birthdayToday": False}, {"avatar": None, "name": "B", "birthdayToday": False}
    say(10, bob)
    say(11, bob, (1, 2))
    say(12, cat, (3, 4))
    say(13, bob, (1, 2))
    assert all(stack(tg) == [mask, mask, face] for tg in (1, 2, 3, 4))      # the author's, the masked ones' own and a stranger's screen
    assert stack(9) == []                                                   # a guest: the number alone
    monkeypatch.setattr(logic.fchannel, "FACES", 2)
    assert stack(4) == [mask, mask]
    monkeypatch.setattr(logic.fchannel, "FACES", 10)
    # not in it: private answers (to their two people either), the author's own mask, a hidden and an unsent comment
    con.execute("""INSERT INTO fchan_private (id, post_id, user_id, body, anon, nick_a, nick_n, created_at, consent)
        VALUES (1, 900, ?, 'For you alone', 0, NULL, NULL, 0, 'fpa1'), (2, 900, ?, 'For you alone', 1, 5, 6, 0, 'fpa1')""", (cat, cat))
    say(14, None)
    say(15, cat, status="hidden")
    say(16, cat, sent=False)
    assert all(stack(tg) == [mask, mask, face] for tg in (1, 2, 3, 4))
    # bob banned, his consent gone, blocked by dan: his face goes, both masks stay
    for off, on in (("UPDATE users SET banned_at = 1 WHERE id = ?", "UPDATE users SET banned_at = NULL WHERE id = ?"),
                    ("UPDATE students SET consent_version = 'old' WHERE user_id = ?", f"UPDATE students SET consent_version = '{logic.CONSENT}' WHERE user_id = ?")):
        con.execute(off, (bob,))
        assert stack(4) == [mask, mask]
        con.execute(on, (bob,))
    con.execute("INSERT INTO blocks (user_id, blocked_id, created_at) VALUES (?, ?, 0)", (dan, bob))
    assert stack(4) == [mask, mask] and stack(3) == [mask, mask, face]
    # a mask taken down leaves the face where it was, and the other way round
    con.execute("UPDATE fchan_replies SET status = 'hidden' WHERE id IN (11, 13)")
    assert stack(3) == [mask, face]
    con.execute("UPDATE fchan_replies SET status = 'live' WHERE id IN (11, 13)")
    con.execute("UPDATE fchan_replies SET status = 'hidden' WHERE id = 10")
    assert stack(3) == [mask, mask]
    # a Telegram comment a moderator is to look at again (photo_hidden) shows no face, as it shows no words
    con.execute("INSERT INTO fchan_comments (msg_id, post_id, user_id, at, body) VALUES (20, 900, ?, ?, 'Look')", (dan, logic.now()))
    assert [f["name"] for f in stack(3)] == ["D", "", ""]
    con.execute("UPDATE fchan_comments SET photo_hidden = 1 WHERE msg_id = 20")
    assert stack(3) == [mask, mask]
    con.close()


def test_held_why_kept_and_no_pace(env, monkeypatch):
    c, cfg, said, _ = setup(env, monkeypatch, verdict="private")
    login(c, 1, "ann"), login(c, 2, "bob")
    con = db.connect(cfg.db_path)
    said["why"] = {"quote": "", "reason": "It tells where one teacher lives.", "fix": "Say what happened, not where."}
    p = c.post("/api/forum-posts", headers=tma(1), json={"body": "Our physics teacher lives in the second dorm"}).json()
    # hidden by the AI, its reason kept: a reload brings it back, to me alone
    mine = next(x for x in c.get("/api/forum-posts/feed/page?order=new", headers=tma(1)).json()["posts"] if x["id"] == p["id"])
    assert mine["review"] == {"kind": "private", "explain": said["why"]}
    assert all("review" not in x for x in c.get("/api/forum-posts/feed/page?order=new", headers=tma(2)).json()["posts"])
    # an anonymous one with photos: out as any, nothing waits
    ph = upload(c, 2)
    said["word"] = "ok"
    q = c.post("/api/forum-posts", headers=tma(2), json={"body": "Look at the new hall here", "anon": True, "photos": [ph["id"]]}).json()
    assert q["status"] == "live" and "review" not in next(x for x in c.get("/api/forum-posts/feed/page?order=new", headers=tma(2)).json()["posts"] if x["id"] == q["id"])
    # no pace (owner, Dec 23)
    for body in ("Second post of the evening", "Third thoughts about lunch", "Fourth: who has a charger?"):
        assert c.post("/api/forum-posts", headers=tma(1), json={"body": body}).status_code == 200
    assert c.get("/api/forum-posts/revealed", headers=tma(1)).json()["next"] is None
    con.close()


@pytest.mark.parametrize("anon", [False, True])
def test_hearts_are_private_and_erased(env, monkeypatch, anon):
    c, cfg, _, _ = setup(env, monkeypatch)
    a, b, guest, staff = tma(1), tma(2), tma(3), tma(4)
    login(c, 1, "ann")
    bob = login(c, 2, "bob")
    moderator = login(c, 4, "moderator")
    pid = c.post("/api/forum-posts", headers=a, json={"body": "Studying in the library", "anon": anon}).json()["id"]
    url = f"/api/forum-posts/{pid}/heart"

    def heart(headers, picked):
        return c.put(url, headers=headers, json={"hearted": picked})

    def card(headers):
        return c.get("/api/forum-posts/feed/page?order=new", headers=headers).json()["posts"][0]

    con = db.connect(cfg.db_path)
    assert heart(b, True).status_code == 404  # approved, still waiting for the bot
    con.execute("""UPDATE fchan_posts SET tg_msg = 50, reactions = '{"x":7}' WHERE id = ?""", (pid,))
    con.execute("UPDATE users SET role = 'moderator' WHERE id = ?", (moderator["id"],))
    outbox = con.execute("SELECT COUNT(*) FROM bot_outbox").fetchone()[0]
    assert heart(guest, True).status_code == 401
    assert heart(b, "false").status_code == 400
    viewers = (a, b, guest, staff)
    before = [card(viewer) for viewer in viewers]
    for _ in range(2):
        assert heart(b, True).json() == {"hearts": 1, "hearted": True}
    for viewer, original in zip(viewers, before):
        assert original["reactions"] == [{"emoji": "x", "n": 7}]
        assert card(viewer) == original | {"hearts": 1, "hearted": viewer == b, "picks": [{"emoji": "❤️", "n": 1}],
                                           "pick": "❤️" if viewer == b else None}
    assert heart(a, True).json() == {"hearts": 2, "hearted": True}
    for _ in range(2):
        assert heart(a, False).json() == {"hearts": 1, "hearted": False}
    con.execute("UPDATE fchan_posts SET status = 'hidden' WHERE id = ?", (pid,))
    assert heart(b, False).status_code == 404
    con.execute("UPDATE fchan_posts SET status = 'live' WHERE id = ?", (pid,))
    assert c.put("/api/forum-posts/visit", headers=b, json={"msg": 50}).status_code == 204
    assert con.execute("SELECT COUNT(*) FROM bot_outbox").fetchone()[0] == outbox
    delete_now(c, cfg, b)
    assert con.execute("SELECT forum_seen_msg FROM users WHERE id = ?", (bob["id"],)).fetchone()[0] == 0
    assert card(a)["hearts"] == 0
    assert heart(a, True).status_code == 200
    assert c.delete(f"/api/forum-posts/{pid}", headers=a).status_code == 204
    assert not con.execute("SELECT 1 FROM fchan_hearts").fetchone()
    con.close()


def test_visit_uses_publication_order_and_only_advances_for_me(env, monkeypatch):
    c, cfg, _, _ = setup(env, monkeypatch)
    a, b = tma(1), tma(2)
    uid = login(c, 1, "ann")["id"]
    con = db.connect(cfg.db_path)
    con.executemany("""INSERT INTO fchan_posts (user_id, body, anon, status, tg_msg, created_at)
        VALUES (?, 'A synthetic post', 0, ?, ?, 1)""", [(uid, "held", None), (uid, "live", 80), (uid, "hidden", 90)])
    url = "/api/forum-posts/visit"
    def visit(headers):
        return c.get(url, headers=headers).json()
    def seen(msg):
        return c.put(url, headers=b, json={"msg": msg}).status_code
    c.get("/api/forum-posts/feed/page?order=new", headers=b)  # a prefetch is not a visit
    assert visit(b) == {"latest": 80, "seen": 0}
    assert seen(90) == 404 and seen(True) == 400
    assert seen(80) == 204
    con.execute("UPDATE fchan_posts SET status = 'live', tg_msg = 100 WHERE status = 'held'")
    assert visit(b) == {"latest": 100, "seen": 80}
    assert seen(100) == seen(80) == 204  # an older tab finishes later
    assert visit(b)["seen"] == 100 and visit(a)["seen"] == 0
    con.close()
