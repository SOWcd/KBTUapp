"""Comments under events and news pass the Forum's check: every one shows at once, a rude one too, and the AI looks after. A
threat or someone's private data leaves, what else it doubts is a note for a moderator (logic/moderation.py, NOTED)."""
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from helpers import env, ev_row, it_club, login, tma  # noqa: F401
from kbtu import ai, app as server, db, logic, outbox

CLEAN, RUDE = "Where is the entrance?", "what the fuck is this"


@pytest.fixture
def club(env, monkeypatch):
    """An event of a club, four people, and an AI that says what `said` holds (None: no answer)."""
    _, cfg = env
    c = TestClient(server.create(replace(cfg, board="all")))
    said, asked = {"word": "ok"}, []

    async def screen(cfg, http, text, con=None, only=(), *, anon):
        assert anon is False  # always signed
        asked.append(text)
        return said["word"]
    monkeypatch.setattr(ai, "screen_reply", screen)
    for tg, name in ((20, "pres"), (21, "ali"), (22, "zhan"), (23, "mod")):
        login(c, tg, name)
    con = db.connect(cfg.db_path)
    con.execute("UPDATE users SET role = 'moderator' WHERE tg_id = 23")
    it_club(con, con.execute("SELECT id FROM users WHERE tg_id = 20").fetchone()[0])
    ev_row(con, 1, title="Talk", start=logic.now() + 86400, tint="#2C50BF", seats=5)
    con.execute("DELETE FROM bot_outbox")
    yield c, con, said, asked
    con.close()


def say(c, tg, body):
    return c.post("/api/events/1/comments", headers=tma(tg), json={"body": body}).json()["items"]


def seen(c, tg):
    return [(x["body"], x.get("held")) for x in c.get("/api/events/1/comments", headers=tma(tg)).json()["items"]]


def pings(con):
    return [r[0] for r in con.execute("SELECT kind FROM bot_outbox WHERE kind LIKE 'comment_%'")]


def queue(c):
    return [(x["data"]["text"], x["data"]["note"], x["hidden"]) for x in c.get("/api/admin/inbox", headers=tma(23)).json()["items"] if x["kind"] == "report"]


def later(con):
    con.execute("UPDATE comments SET created_at = created_at - 120")  # past CHECK_OVER


def test_every_one_is_in_the_answer_and_for_everyone(club):
    c, con, said, asked = club
    said["word"] = None  # even with no AI at all
    assert "held" not in say(c, 21, CLEAN)[-1] and "held" not in say(c, 21, RUDE)[-1]
    assert len(say(c, 21, RUDE)) == 2  # sent again: the same one
    assert seen(c, 22) == seen(c, 20) == [(CLEAN, None), (RUDE, None)] and pings(con) == ["comment_question"] and asked == [CLEAN, RUDE]
    assert c.get("/api/events/1", headers=tma(22)).json()["comments"] == 2
    assert queue(c) == []
    later(con)
    assert queue(c) == [(CLEAN, "check", False), (RUDE, "check", False)]  # nobody looked: a moderator may
    assert c.get("/api/me", headers=tma(23)).json()["counters"]["inbox"] == 2


@pytest.mark.parametrize("word,note", [("ok", None), ("person", None), ("sexual", "person"), ("flag", "ai"), ("ad", "ad")])
def test_what_stays_up_and_what_a_moderator_hears(club, word, note):
    c, con, said, _ = club
    said["word"] = word
    say(c, 21, RUDE)
    assert seen(c, 22) == [(RUDE, None)] and queue(c) == ([(RUDE, note, False)] if note else [])
    if note:
        assert c.post("/api/admin/reports/comment/1", headers=tma(21), json={"remove": False}).status_code == 403
        assert c.post("/api/admin/reports/comment/1", headers=tma(23), json={"remove": False}).status_code == 204
        assert seen(c, 22) == [(RUDE, None)] and queue(c) == []
    assert c.post("/api/admin/reports/comment/1", headers=tma(23), json={"remove": False}).status_code == 409  # decided
    logic.moderation.comment_settle(con, 1, "threat")  # a late answer never goes over the decision
    assert seen(c, 22) == [(RUDE, None)]


def test_harm_leaves_and_can_come_back(club):
    c, con, said, _ = club
    said["word"] = "threat"
    say(c, 21, "I know where you live")
    assert seen(c, 22) == [] and seen(c, 21) == [("I know where you live", "threat")]
    assert queue(c) == [("I know where you live", "threat", True)]
    assert c.post("/api/admin/reports/comment/1", headers=tma(23), json={"remove": True}).status_code == 204
    assert seen(c, 21) == [] and queue(c) == []
    assert c.post("/api/admin/taken-down/comment/1/restore", headers=tma(23)).status_code == 204
    assert seen(c, 22) == [("I know where you live", None)]


def test_my_hidden_one_i_delete(club):
    c, con, said, _ = club
    said["word"] = "threat"
    cid = say(c, 21, "I know where you live")[-1]["id"]
    assert c.delete(f"/api/comments/{cid}", headers=tma(22)).status_code == 404  # to anyone else it isn't there
    assert c.delete(f"/api/comments/{cid}", headers=tma(21)).status_code == 204
    assert seen(c, 21) == [] and queue(c) == []


def test_a_report_made_before_the_ai_hid_it_stays_with_the_moderator(club):
    c, con, said, _ = club
    said["word"] = None
    cid = say(c, 21, "I know where you live")[-1]["id"]
    assert c.post("/api/reports", headers=tma(22), json={"target": "comment", "id": cid, "reason": "danger", "note": "scary"}).status_code in (200, 204)
    logic.moderation.comment_settle(con, cid, "threat")
    logic.moderation.close_gone(con)  # not gone by itself: a decision waits
    row = next(x for x in c.get("/api/admin/inbox", headers=tma(23)).json()["items"] if x["kind"] == "report")
    assert (row["hidden"], row["data"]["count"], row["data"]["note"], row["data"]["notes"][0]["note"]) == (True, 1, "threat", "scary")
    assert c.get("/api/me", headers=tma(23)).json()["counters"]["inbox"] == 1
    assert c.post(f"/api/admin/reports/comment/{cid}", headers=tma(23), json={"remove": True}).status_code == 204
    assert queue(c) == [] and con.execute("SELECT status FROM reports").fetchone()[0] == "actioned"


def test_the_one_answered_hears_once_and_of_what_is_up(club):
    c, con, said, _ = club
    said["word"] = None
    first = say(c, 21, CLEAN)[-1]["id"]
    reply = c.post("/api/events/1/comments", headers=tma(22), json={"body": "I will find you", "replyTo": first}).json()["items"][-1]["id"]
    due = lambda: con.execute("SELECT b.*, u.lang FROM bot_outbox b JOIN users u ON u.id = b.user_id WHERE kind = 'comment_reply'").fetchall()  # noqa: E731
    assert len(due()) == 1 and outbox._render(con, due()[0])
    logic.moderation.comment_settle(con, reply, "threat")
    assert outbox._render(con, due()[0]) is None  # hidden before the bot got to it
    con.execute("UPDATE comments SET created_at = created_at - 3600 WHERE id = ?", (reply,))
    con.execute("UPDATE bot_outbox SET ref = 'cr:event:1:' || (SELECT created_at / 3600 FROM comments WHERE id = ?) WHERE kind = 'comment_reply'", (reply,))
    assert c.post(f"/api/admin/reports/comment/{reply}", headers=tma(23), json={"remove": False}).status_code == 204  # let in an hour later
    assert len(due()) == 1 and outbox._render(con, due()[0])
    a, b = (con.execute("SELECT user_id FROM comments WHERE id = ?", (i,)).fetchone()[0] for i in (first, reply))
    con.execute("INSERT INTO blocks (user_id, blocked_id, created_at) VALUES (?, ?, 0)", (a, b))
    assert outbox._render(con, due()[0]) is None  # nor from someone they blocked
    con.execute("DELETE FROM blocks")
    con.execute("INSERT INTO posts (id, org_id, audience, title, body, comments_on, created_at) VALUES (1, 1, 'public', 'T', 'B', 1, 0)")
    for kind in ("event", "post"):
        if kind == "post":
            con.execute("UPDATE comments SET event_id = NULL, post_id = 1 WHERE id IN (?, ?)", (first, reply))
            con.execute("UPDATE bot_outbox SET ref = replace(ref, 'cr:event:', 'cr:post:')")
        assert outbox._render(con, due()[0])
        con.execute("UPDATE orgs SET status = 'hidden' WHERE id = 1")
        assert outbox._render(con, due()[0]) is None  # its club hidden: the button would open nothing
        con.execute("UPDATE orgs SET status = 'active' WHERE id = 1")


def test_no_answer_from_the_ai_buries_no_hidden_one(club):
    c, con, said, _ = club
    said["word"] = "threat"
    uid = con.execute("SELECT id FROM users WHERE tg_id = 22").fetchone()[0]
    con.executemany("INSERT INTO comments (event_id, user_id, body, created_at, note) VALUES (1, ?, ?, ?, 'check')", [(uid, f"q {i}", logic.now() - 500) for i in range(120)])
    say(c, 21, "I know where you live")
    assert ("I know where you live", "threat", True) in queue(c)


def test_what_waited_over_a_rude_word_shows(club):
    c, con, _, _ = club
    uid = con.execute("SELECT id FROM users WHERE tg_id = 21").fetchone()[0]
    con.executemany("INSERT INTO comments (event_id, user_id, body, created_at, note, deleted_at) VALUES (1, ?, ?, ?, ?, 5)",
                    [(uid, note, logic.now() - 500, note) for note in ("check", "person", "ai", "threat")])
    con.execute("INSERT INTO comment_reads (event_id, user_id, last_id) VALUES (1, 1, 4)")
    con.executescript(dict(db.MIGRATIONS)[352])
    assert con.execute("SELECT last_id FROM comment_reads").fetchone()[0] == 0  # nobody has read them yet
    assert seen(c, 22) == [("check", None), ("person", None), ("ai", None)]
    assert sorted(queue(c)) == [("ai", "ai", False), ("check", "check", False), ("threat", "threat", True)]
