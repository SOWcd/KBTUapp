"""The Forum's daily question (logic/fchannel_question.py): one a day at 19:00 from the admin's queue, off until switched
on, signed as the app: no person in what the API returns, no notice to anyone."""
from __future__ import annotations

import json

import pytest

from kbtu import admin, db, logic, restore, texts
from test_core import env, login, set_clock, tma  # noqa: F401  (env: the fixture)
from test_fchannel import setup, tick
from test_tgcomments import Telegram

F = logic.fchannel
DAY = 86400
OPTIONS = ["Library", "At home", "In a cafe"]


@pytest.fixture
def w(env, monkeypatch):  # noqa: F811
    c, cfg, _, _ = setup(env, monkeypatch)
    ids = [login(c, i, f"s{i}")["id"] for i in range(1, 6)]
    con = db.connect(cfg.db_path)
    con.execute("UPDATE users SET can_dm = 1")
    t = [logic.core.at("2033-05-11", "19:05")]
    set_clock(monkeypatch, lambda: t[0])
    yield c, cfg, con, t, ids
    con.close()


def ask(con, n=1):
    return [F.question_add(con, f"Question number {i}?", OPTIONS) for i in range(n)]


def out(con):
    return [r[0] for r in con.execute("SELECT id FROM fchan_posts WHERE topic = 'team' AND why IS NOT 'queue' ORDER BY id")]


def test_once_a_day_in_its_hour_and_only_when_on(w):
    _, cfg, con, t, _ = w
    a, b, c_ = ask(con, 3)
    F.question_round(con)
    assert out(con) == []                    # off until switched on
    F.question_switch(con, True)
    t[0] -= 3600
    F.question_round(con)
    assert out(con) == []                    # 18:05
    t[0] += 3600
    F.question_round(con)
    F.question_round(con)
    assert out(con) == [a]
    F.sending(con, a)
    F.sent(con, a, 71)
    with db.connect(cfg.db_path) as again:   # a restart
        F.question_round(again)
    assert out(con) == [a]
    con.execute("UPDATE fchan_posts SET status = 'hidden', why = 'moderator' WHERE id = ?", (a,))
    F.question_round(con)
    assert out(con) == [a]                   # hidden: gone, no other in its place
    t[0] += DAY + 3600                       # the next day's hour missed: skipped, not caught up
    F.question_round(con)
    assert out(con) == [a]
    t[0] += DAY - 3600
    F.question_round(con)
    assert out(con) == [a, b]
    F.question_switch(con, False)
    t[0] += DAY
    F.sending(con, b)
    F.question_round(con)
    assert out(con) == [a, b] and F.question_drop(con, c_) and not F.question_drop(con, b)


def test_an_empty_queue_is_silence(w):
    _, _, con, _, _ = w
    F.question_switch(con, True)
    before = con.execute("SELECT COUNT(*) FROM bot_outbox").fetchone()[0]
    F.question_round(con)
    assert out(con) == [] and con.execute("SELECT COUNT(*) FROM bot_outbox").fetchone()[0] == before


def test_one_telegram_never_took_waits_for_its_next_day(w):
    _, _, con, t, _ = w
    a, b = ask(con, 2)
    F.question_switch(con, True)
    F.question_round(con)
    t[0] += DAY - 3 * 3600                   # past midnight, still unsent
    F.question_round(con)
    assert out(con) == [] and not F.to_send(con)
    t[0] += 3 * 3600
    F.question_round(con)
    assert out(con) == [a]
    # sent just past midnight instead: that is its day's one
    t[0] += DAY - 19 * 3600
    F.sending(con, a)
    F.sent(con, a, 71)
    t[0] += 19 * 3600
    F.question_round(con)
    assert out(con) == [a]


def test_a_restored_copy_turns_it_off_and_never_doubles_the_day(w):
    _, cfg, con, t, _ = w
    a, _ = ask(con, 2)
    F.question_switch(con, True)             # the copy was made before today's went out
    restore.settle(cfg, con)
    F.question_round(con)
    assert out(con) == []
    F.question_switch(con, True)
    F.question_round(con)
    assert out(con) == []                    # today's may be in the channel already
    t[0] += DAY
    F.question_round(con)
    assert out(con) == [a]


def test_a_moderator_never_makes_it_two(w):
    _, _, con, t, ids = w
    con.execute("UPDATE users SET role = 'moderator' WHERE id = ?", (ids[4],))
    v = logic.Viewer(ids[4], "moderator", True)
    a, b = ask(con, 2)
    F.question_switch(con, True)
    F.question_round(con)
    F.sending(con, a)
    F.sent(con, a, 71)
    F.mod_decide(con, v, a, False)
    F.mod_restore(con, v, a)                 # Undo inside the minute: its message stays
    assert con.execute("SELECT status, tg_msg FROM fchan_posts WHERE id = ?", (a,)).fetchone()[:] == ("live", 71)
    t[0] += DAY
    F.question_round(con)
    assert out(con) == [a, b]
    def refused(call):
        with pytest.raises(logic.ApiError) as e:
            call()
        assert e.value.message == "expired"
    refused(lambda: F.mod_republish(con, v, a))
    F.mod_decide(con, v, a, False)
    t[0] += 3600
    refused(lambda: F.mod_restore(con, v, a))
    con.execute("UPDATE fchan_posts SET status = 'held', why = 'lost', tg_msg = NULL WHERE id = ?", (a,))
    refused(lambda: F.mod_decide(con, v, a, True, True))


def test_nobody_wrote_it_and_nobody_is_told(w):
    c, cfg, con, t, ids = w
    con.execute("UPDATE users SET role = 'moderator' WHERE id = ?", (ids[4],))
    pid, waiting = ask(con, 2)
    ghost = con.execute("SELECT user_id FROM fchan_posts WHERE id = ?", (pid,)).fetchone()[0]
    mod = lambda: c.get("/api/forum-posts/mod", headers=tma(5)).json()  # noqa: E731
    assert mod()["held"] == [] and not con.execute(f"SELECT 1 FROM fchan_posts WHERE {F.WAITING}", (t[0],)).fetchone()
    assert c.post(f"/api/forum-posts/{waiting}/mod", headers=tma(5), json={"ok": True}).status_code != 204 and out(con) == []
    assert c.post("/api/forum-posts", headers=tma(1), json={"body": "Posing as the team", "topic": "team"}).status_code == 400
    F.question_switch(con, True)
    before = [r[0] for r in con.execute("SELECT id FROM bot_outbox")]
    F.question_round(con)
    tg = Telegram()
    tick(cfg, tg, con)
    assert tg.of("sendMessage")[0]["text"] == "Question number 0?\n\n" + "\n".join(F.OPTION_MARK + o for o in OPTIONS) + f"\n\n<i>— {texts.FCH_TEAM_SIGN}</i>"
    assert not con.execute("SELECT 1 FROM meta WHERE key LIKE 'fch_resign:%'").fetchone()
    # a talk under it that would make a student's post hot
    for i, uid in enumerate(ids[:4]):
        con.execute("INSERT INTO fchan_comments (msg_id, post_id, user_id, at) VALUES (?, ?, ?, ?)", (900 + i, pid, uid, t[0]))
        con.execute("INSERT INTO fchan_hearts (post_id, user_id) VALUES (?, ?)", (pid, uid))
    card = next(p for p in c.get("/api/forum-posts/feed/page", headers=tma(1)).json()["posts"] if p["id"] == pid)
    assert (card["person"], card["sign"], card["mine"], card["anon"], card["poll"]["options"]) == (None, "KBTU App", False, False, OPTIONS)
    shown = next(p for p in mod()["live"] if p["id"] == pid)
    assert shown["author"] is None and not shown["own"]
    assert c.put(f"/api/forum-posts/{pid}/vote", headers=tma(1), json={"choice": 0}).status_code == 200
    assert F.digest_counts(con) == {"posts": 0, "polls": 0}
    t[0] = logic.core.at("2033-05-11", "19:30")
    F.hot_round(con)
    assert [r[0] for r in con.execute("SELECT id FROM bot_outbox")] == before
    for uid in ids[:4]:                      # whoever leaves, the question stays
        logic.account.delete_me(con, logic.Viewer(uid, "user", True))
    p = con.execute("SELECT user_id, status, sign FROM fchan_posts WHERE id = ?", (pid,)).fetchone()
    assert tuple(p) == (ghost, "live", "KBTU App")
    assert all(map(F.anon_mark, ("KBTU App", "KBTU App Team", "KBT\u0423 App"))) and not F.anon_mark("Ann K")  # no Telegram name or nick may pass for it


def test_cli(w, monkeypatch, capsys):
    _, cfg, con, _, _ = w
    monkeypatch.setattr(admin.config, "load", lambda: cfg)
    admin.main(["question", "add", "Where do you study best?", *OPTIONS])
    pid = con.execute("SELECT id FROM fchan_posts WHERE topic = 'team'").fetchone()[0]
    assert json.loads(con.execute("SELECT options FROM fchan_polls WHERE post_id = ?", (pid,)).fetchone()[0]) == OPTIONS
    for bad in (["Where to?", "One"], ["Where to?", "Same", "same"], ["See kbtu.kz?", "Yes", "No"], ["x" * 301, "Yes", "No"]):
        with pytest.raises(SystemExit):
            admin.main(["question", "add", *bad])
    admin.main(["question", "on"])
    F.question_round(con)
    capsys.readouterr()
    admin.main(["question", "list"])
    said = capsys.readouterr().out
    assert said.startswith("on\n") and "2033-05-11 19:05 live, 0 votes, 0 comments  Where do you study best?" in said
    with pytest.raises(SystemExit):
        admin.main(["question", "drop", str(pid)])
    admin.main(["question", "add", "Another one for tomorrow?", "Yes", "No"])
    admin.main(["question", "drop", str(pid + 1)])
    assert out(con) == [pid]
    admin.main(["question", "off"])
    F.question_switch(con, False)
    assert not con.execute("SELECT 1 FROM meta WHERE key = ?", (F.QUESTION,)).fetchone()
