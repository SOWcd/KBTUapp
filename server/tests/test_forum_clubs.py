"""A club's own voice in the Forum (logic/fchannel_club.py): who may write as a club, what the readers, the club's team
and the owner see of it, and that its writer shows nowhere else. Telegram and the AI are mocked."""
from __future__ import annotations

import json

from kbtu import db, logic
from helpers import delete_now, it_club, new_club
from test_core import env, login, tma  # noqa: F401  (env: the fixture)
from test_fchannel import setup, tick
from test_tgcomments import Telegram

F = logic.fchannel
PRES, HEAD, MEMBER, OTHER, MOD, OWNER = 1, 2, 3, 4, 5, 6


def club(env, monkeypatch):
    """IT Club (1): pres its President, head its Head, plain a member; other an outsider, mod a moderator, boss the owner."""
    c, cfg, said, _ = setup(env, monkeypatch)
    ids = {i: login(c, i, n)["id"] for i, n in ((PRES, "pres"), (HEAD, "head"), (MEMBER, "plain"), (OTHER, "other"), (MOD, "mod"), (OWNER, "boss"))}
    con = db.connect(cfg.db_path)
    it_club(con, ids[PRES], (ids[HEAD], "head"), (ids[MEMBER], "member"))
    con.execute("UPDATE users SET role = 'moderator' WHERE id = ?", (ids[MOD],))
    con.execute("UPDATE users SET role = 'admin', is_founder = 1 WHERE id = ?", (ids[OWNER],))
    F.club.set_enabled(con, True)
    return c, cfg, con, ids


def post(c, who, words="Our open stage is on Friday at six", **more):
    return c.post("/api/forum-posts", headers=tma(who), json={"body": words, "org": 1, **more})


def feed(c, who, pid):
    return next(p for p in c.get("/api/forum-posts/feed/page?order=new", headers=tma(who)).json()["posts"] if p["id"] == pid)


def test_who_may_write_as_a_club(env, monkeypatch):
    c, _, con, ids = club(env, monkeypatch)
    clubs = lambda who: [o["id"] for o in c.get("/api/me", headers=tma(who)).json().get("forumClubs", [])]  # noqa: E731
    assert [clubs(w) for w in (PRES, HEAD, MEMBER, OTHER, MOD, OWNER)] == [[1], [1], [], [], [], []]
    n = lambda: con.execute("SELECT COUNT(*) FROM fchan_posts").fetchone()[0]  # noqa: E731
    for who in (MEMBER, OTHER, MOD, OWNER):  # a staff role is no membership
        assert post(c, who).status_code == 403
    assert post(c, HEAD, anon=True).status_code == 400  # a club is never a mask
    for bad in ("1", True, [1]):
        assert post(c, HEAD, org=bad).status_code == 400
    assert post(c, HEAD, org=99).status_code == 403
    assert n() == 0
    pid = post(c, HEAD).json()["id"]
    con.execute("UPDATE fchan_posts SET tg_msg = 50 WHERE id = ?", (pid,))
    con.execute("INSERT INTO meta (key, value) VALUES ('fchcopy:50', '900')")
    # the right lost: no new ones, no new words in the old, which stay as they were
    con.execute("UPDATE org_members SET role = 'member' WHERE user_id = ?", (ids[HEAD],))
    assert post(c, HEAD, "Another one from the club today").status_code == 403
    assert c.post(f"/api/forum-posts/{pid}/thread", headers=tma(HEAD), json={"body": "See you there", "org": 1}).status_code == 403
    assert c.post(f"/api/forum-posts/{pid}/edit", headers=tma(HEAD), json={"body": "Changed after I left the team"}).status_code == 403
    assert feed(c, OTHER, pid)["org"]["name"] == "IT Club" and clubs(HEAD) == []
    # the switch off, or the club closed: the same
    F.club.set_enabled(con, False)
    assert post(c, PRES).status_code == 403 and clubs(PRES) == []
    F.club.set_enabled(con, True)
    con.execute("UPDATE orgs SET status = 'archived' WHERE id = 1")
    assert post(c, PRES).status_code == 403 and clubs(PRES) == []
    con.close()


def test_a_ban_does_not_tell_who_wrote(env, monkeypatch):
    c, _, con, ids = club(env, monkeypatch)
    pid = post(c, HEAD).json()["id"]
    con.execute("INSERT INTO fchan_posts (id, user_id, body, anon, status, tg_msg, created_at, posted_at) VALUES (90, ?, 'who sings?', 0, 'live', 500, 0, 0)", (ids[OTHER],))
    con.execute("INSERT INTO meta (key, value) VALUES ('fchcopy:500', '900')")
    con.execute("INSERT INTO fchan_replies (id, post_id, body, status, created_at, send_at) VALUES (70, 90, 'we do', 'live', 0, 0)")
    con.execute("INSERT INTO fchan_signed (reply_id, user_id, anon, org_id) VALUES (70, ?, 0, 1)", (ids[HEAD],))
    con.execute("UPDATE users SET banned_at = 1 WHERE id = ?", (ids[HEAD],))
    assert [p[0] for p in F.to_send(con)] == [pid] and [r[0] for r in F.replies_to_send(con)] == [70]
    assert pid in [p["id"] for p in c.get("/api/forum-posts/mod", headers=tma(MOD)).json()["live"]]
    con.close()


def test_nobody_takes_a_clubs_name_for_a_nick(env, monkeypatch):
    c, _, con, _ = club(env, monkeypatch)
    nick = lambda x: c.patch("/api/me", headers=tma(OTHER), json={"nick": x}).status_code  # noqa: E731
    assert nick("it club") == 400 and nick("Night owl") == 200
    con.close()


def test_readers_see_the_club_the_team_sees_who(env, monkeypatch):
    c, cfg, con, ids = club(env, monkeypatch)
    con.execute("INSERT INTO blocks (user_id, blocked_id, created_at) VALUES (?, ?, 0)", (ids[OTHER], ids[HEAD]))
    pid = post(c, HEAD).json()["id"]
    tg = Telegram()
    tick(cfg, tg, con)
    said = tg.of("sendMessage")[0]["text"]
    assert said.endswith("<i>— IT Club</i>") and "Head" not in said
    con.execute("UPDATE meta SET value = '900' WHERE key LIKE 'fchcopy:%'")
    # head answers by name and as the club; a block of head hides the first alone
    for i, (org, words) in enumerate(((None, "I will be there myself"), (1, "Doors open at half past five"))):
        con.execute("INSERT INTO fchan_replies (id, post_id, body, status, tg_msg, created_at, published_at) VALUES (?, ?, ?, 'live', ?, ?, ?)",
                    (70 + i, pid, words, 700 + i, logic.now(), logic.now()))
        con.execute("INSERT INTO fchan_signed (reply_id, user_id, anon, org_id) VALUES (?, ?, 0, ?)", (70 + i, ids[HEAD], org))
    for who in (PRES, HEAD, MEMBER, OTHER, MOD, OWNER):
        card = feed(c, who, pid)
        talk = {x["id"]: x for x in c.get(f"/api/forum-posts/{pid}/thread", headers=tma(who)).json()}
        assert card["sign"] == "IT Club" and card["org"]["id"] == 1 and card["person"] is None and not card["anon"]
        assert talk[71]["name"] == "IT Club" and talk[71]["org"]["id"] == 1 and talk[71]["person"] is None
        assert (70 in talk) == (who != OTHER)
        knows = who in (PRES, HEAD, OWNER)
        assert ("by" in card, "by" in talk[71]) == (knows, knows)
        assert not knows or card["by"]["id"] == talk[71]["by"]["id"] == ids[HEAD]
        if not knows:
            assert "Head" not in json.dumps([card, talk[71]])
    assert all("Head" not in json.dumps(x) for x in c.get("/api/forum-posts/mod", headers=tma(MOD)).json()["live"])
    con.close()


def test_moderators_see_who_wrote_a_named_reply_and_nobody_else(env, monkeypatch):
    """A named reply's card names its author (an unsigned one is the post author's), a club's the club; a mask, and an
    anonymous post's author, carry nothing to name them by."""
    c, _, con, ids = club(env, monkeypatch)
    for pid, who, anon, org in ((1, OTHER, 1, None), (2, HEAD, 0, None), (3, HEAD, 0, 1)):
        con.execute("INSERT INTO fchan_posts (id, user_id, body, anon, org_id, status, tg_msg, created_at, posted_at) VALUES (?, ?, 'who sings?', ?, ?, 'live', ?, 0, 0)",
                    (pid, ids[who], anon, org, 500 + pid))
    for rid, pid in ((71, 1), (72, 1), (73, 1), (74, 2), (75, 1), (76, 3)):
        con.execute("INSERT INTO fchan_replies (id, post_id, body, status, why, created_at) VALUES (?, ?, 'rude words', 'hidden', 'threat', 0)", (rid, pid))
    con.executemany("INSERT INTO fchan_signed (reply_id, user_id, anon, org_id) VALUES (?, ?, ?, ?)",
                    [(71, ids[HEAD], 0, None), (72, ids[HEAD], 1, None), (75, ids[HEAD], 0, 1)])
    for who in (MOD, OWNER):
        cards = {r["id"]: r for r in c.get("/api/forum-posts/mod", headers=tma(who)).json()["replies"]["held"]}
        assert [cards[i]["author"]["id"] for i in (71, 74)] == [ids[HEAD]] * 2
        for i in (72, 73):  # the founder too: a mask is lifted only by the audited reveal
            assert cards[i]["anon"] and not {"author", "org"} & cards[i].keys() and "Head" not in json.dumps(cards[i])
        for i in (75, 76):
            assert cards[i]["org"]["id"] == 1 and bool(cards[i]["author"]) == (who == OWNER)
    con.close()


def test_a_comment_as_the_club(env, monkeypatch):
    c, _, con, ids = club(env, monkeypatch)
    con.execute("INSERT INTO fchan_posts (id, user_id, body, anon, status, tg_msg, created_at, posted_at, nick_a, nick_n) VALUES (1, ?, 'who sings?', 1, 'live', 500, 0, 0, 3, 7)", (ids[OTHER],))
    con.execute("INSERT INTO fchan_posts (id, user_id, body, anon, status, tg_msg, created_at, posted_at, nick_a, nick_n) VALUES (2, ?, 'my own mask', 1, 'live', 501, 0, 0, 4, 8)", (ids[HEAD],))
    con.execute("INSERT INTO meta (key, value) VALUES ('fchcopy:500', '900'), ('fchcopy:501', '901')")
    say = lambda pid, **more: c.post(f"/api/forum-posts/{pid}/thread", headers=tma(HEAD), json={"body": "Come to our stage", "org": 1, **more})  # noqa: E731
    assert say(1, anon=True).status_code == 400
    assert say(2).status_code == 409  # under my own mask: the mask or my own name, never the club
    assert say(1).status_code < 300
    con.execute("UPDATE fchan_replies SET send_at = 0")
    assert [r[3] for r in F.replies_to_send(con)] == ["IT Club"]
    con.close()


def test_a_deleted_writer_leaves_the_club_its_words(env, monkeypatch):
    c, cfg, con, ids = club(env, monkeypatch)
    con.execute("INSERT INTO fchan_posts (id, user_id, body, anon, status, tg_msg, created_at, posted_at, sign, org_id) VALUES (1, ?, 'our stage', 0, 'live', 500, 1, 1, 'IT Club', 1)", (ids[HEAD],))
    con.execute("INSERT INTO fchan_replies (id, post_id, body, status, tg_msg, created_at) VALUES (1, 1, 'at six', 'live', 601, 1)")
    con.execute("INSERT INTO fchan_signed (reply_id, user_id, anon, org_id) VALUES (1, ?, 0, 1)", (ids[HEAD],))
    delete_now(c, cfg, tma(HEAD))
    ghost = int(con.execute("SELECT value FROM meta WHERE key = 'anon_ghost'").fetchone()[0])
    assert tuple(con.execute("SELECT user_id, sign, org_id FROM fchan_posts").fetchone()) == (ghost, "IT Club", 1)
    assert tuple(con.execute("SELECT user_id, org_id FROM fchan_signed").fetchone()) == (ghost, 1)
    assert not con.execute("SELECT 1 FROM meta WHERE key LIKE 'fch_resign:%' OR key LIKE 'tgcdel:%'").fetchone()
    con.close()


def test_the_team_is_that_clubs_alone(env, monkeypatch):
    c, _, con, ids = club(env, monkeypatch)
    new_club(con, "Chess Club", False, ids[OTHER])
    con.execute("INSERT INTO fchan_posts (id, user_id, body, anon, status, tg_msg, created_at, posted_at, sign, org_id) VALUES (1, ?, 'our stage', 0, 'live', 500, ?, ?, 'IT Club', 1)",
                (ids[HEAD], logic.now(), logic.now()))
    assert "by" not in feed(c, OTHER, 1) and feed(c, PRES, 1)["by"]["id"] == ids[HEAD]  # a President elsewhere is a reader here
    con.close()


def test_words_under_a_clubs_name_are_read_as_anonymous(env, monkeypatch):
    c, _, con, ids = club(env, monkeypatch)
    for pid, org in ((1, 1), (2, None)):  # as the club, and under head's own name
        con.execute("INSERT INTO fchan_posts (id, user_id, body, anon, status, tg_msg, created_at, posted_at, org_id, note) VALUES (?, ?, 'our stage', 0, 'live', ?, 0, 0, ?, 'check')", (pid, ids[HEAD], 500 + pid, org))
        con.execute("INSERT INTO fchan_replies (id, post_id, body, status, tg_msg, created_at, note) VALUES (?, ?, 'at six', 'live', ?, 0, 'check')", (70 + pid, pid, 600 + pid))
        con.execute("INSERT INTO fchan_signed (reply_id, user_id, anon, org_id) VALUES (?, ?, 0, ?)", (70 + pid, ids[HEAD], org))
        assert [F.to_look(con, "fchan_posts", pid, "our stage"), F.to_look(con, "fchan_replies", 70 + pid, "at six")] == [org == 1] * 2
        F.settle(con, pid, "our stage", "person")
        F.reply_settle(con, 70 + pid, "person")
    notes = lambda t: [r[0] for r in con.execute(f"SELECT note FROM {t} ORDER BY id")]  # noqa: E731
    assert notes("fchan_posts") == notes("fchan_replies") == [None, None]
    con.close()


def test_a_club_is_no_voice_under_its_own_post(env, monkeypatch):
    c, _, con, ids = club(env, monkeypatch)
    now = logic.now()
    con.execute("INSERT INTO fchan_posts (id, user_id, body, anon, status, tg_msg, created_at, posted_at, org_id) VALUES (1, ?, 'our stage', 0, 'live', 501, ?, ?, 1)", (ids[HEAD], now, now))
    con.execute("INSERT INTO fchan_replies (id, post_id, body, status, tg_msg, created_at) VALUES (71, 1, 'at six', 'live', 601, ?)", (now,))
    con.execute("INSERT INTO fchan_signed (reply_id, user_id, anon, org_id) VALUES (71, ?, 0, 1)", (ids[PRES],))
    voices = lambda: con.execute(f"SELECT {logic.fchannel_hot._VOICES} FROM fchan_posts p", {"since": now - 60}).fetchone()[0]  # noqa: E731
    assert voices() == 0
    con.execute("INSERT INTO fchan_comments (msg_id, post_id, user_id, at) VALUES (700, 1, ?, ?)", (ids[HEAD], now))
    assert voices() == 1  # its writer by name is a voice as anyone: left out, they would be named
    con.close()


def test_who_deletes_a_clubs_words(env, monkeypatch):
    c, _, con, ids = club(env, monkeypatch)
    now = logic.now()
    for pid in (1, 2):  # head's, as the club, each with head's answer as the club
        con.execute("INSERT INTO fchan_posts (id, user_id, body, anon, status, tg_msg, created_at, posted_at, sign, org_id) VALUES (?, ?, 'our stage', 0, 'live', ?, ?, ?, 'IT Club', 1)",
                    (pid, ids[HEAD], 500 + pid, now, now))
        con.execute("INSERT INTO fchan_replies (id, post_id, body, status, tg_msg, created_at, published_at) VALUES (?, ?, 'at six', 'live', ?, ?, ?)", (70 + pid, pid, 600 + pid, now, now))
        con.execute("INSERT INTO fchan_signed (reply_id, user_id, anon, org_id) VALUES (?, ?, 0, 1)", (70 + pid, ids[HEAD]))
    drop = lambda who, n: [c.delete(f"/api/{x}", headers=tma(who)).status_code for x in (f"forum-replies/{70 + n}", f"forum-posts/{n}")]  # noqa: E731
    ours = lambda who: ["ours" in feed(c, who, 1), "ours" in c.get("/api/forum-posts/1/thread", headers=tma(who)).json()[0]]  # noqa: E731
    assert drop(HEAD, 2) == [204, 204]                                  # the writer, with the right
    con.execute("UPDATE org_members SET role = 'member' WHERE user_id = ?", (ids[HEAD],))
    for who in (HEAD, MEMBER, OTHER, MOD, OWNER):                        # head has lost it; the rest never had it (a moderator's take-down is another road)
        assert drop(who, 1) == [404, 404] and ours(who) == [False, False]
    F.club.set_enabled(con, False)                                       # what is out stays the club's to take back
    assert ours(PRES) == [True, True] and drop(PRES, 1) == [204, 204]    # a teammate, who wrote neither
    assert [tuple(r) for r in con.execute("SELECT status, body FROM fchan_posts UNION ALL SELECT status, body FROM fchan_replies")] == [("gone", "")] * 4
    con.close()
