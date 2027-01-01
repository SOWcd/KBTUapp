"""Smart Forum notices (logic/fchannel_notices.py): off nothing changes; on, one post worth joining at a person's own
hour, within the limits; a mask's own notices come 1 to 3 minutes late, a name's at once, and whoever is behind a mask changes no
notice, reader, time or omission but the mask's own."""
from __future__ import annotations

import dataclasses
import json

import pytest

from kbtu import admin, logic, outbox, texts
from kbtu.logic import fchannel_notices as N, notifications
from helpers import it_club, tma
from test_core import env  # noqa: F401  (env: the fixture)
from test_forum_anonymity import REAL_QUIET, masked
from test_forum_hot import T, comment, queued, world

F = logic.fchannel
DAY, HOUR = 86400, 3600


@pytest.fixture(autouse=True)
def postman_clock(monkeypatch):
    monkeypatch.setattr(outbox, "now", lambda: logic.core.now())


def post(con, pid, uid, at, anon=0, body="Some words", **cols):
    con.execute("INSERT INTO fchan_posts (id, user_id, body, anon, status, tg_msg, created_at, posted_at) VALUES (?, ?, ?, ?, 'live', ?, ?, ?)",
                (pid, uid, body, anon, 40 + pid, at, at))
    for k, v in cols.items():
        con.execute(f"UPDATE fchan_posts SET {k} = ? WHERE id = ?", (v, pid))


def smart(env, monkeypatch, n=7):
    """The switch on, everyone last seen yesterday at 11:33, the clock at 11:00."""
    con, ids, t = world(env, monkeypatch, n)
    con.execute("DELETE FROM fchan_posts")
    con.execute("UPDATE users SET seen_at = ?, lang = 'ru'", (T - DAY,))
    N.set_enabled(con, True)
    t[0] = T - 33 * 60
    return con, ids, t


def hot(con, pid, by, at, anon=0, **cols):
    """Three voices in six hours: exactly FLOOR."""
    post(con, pid, by[0], at, anon, **cols)
    for uid in by[1:4]:
        comment(con, pid, uid, at + 60)


def run(con, t, hours, log=None, step=300):
    """The bot's rounds and its postman; whom it reached, when, with what."""
    log = [] if log is None else log
    for _ in range(int(hours * 3600 / step)):
        t[0] += step
        F.hot_round(con)
        for m in outbox._due(con):
            if msg := outbox._take(con, m, True):
                outbox._pushed(con, m)
                log.append((t[0], m["user_id"], m["kind"], m["ref"], msg[0], msg[2]))
    return log


def test_off_by_default_the_hot_post_goes_as_before(env, monkeypatch):
    con, ids, t = world(env, monkeypatch)
    for uid in ids[1:4]:
        comment(con, 1, uid, T)
    log = run(con, t, 2)
    assert {(u, k) for _, u, k, *_ in log} == {(u, "fch_hot") for u in ids[4:]}
    assert not con.execute("SELECT 1 FROM forum_notice_state").fetchone()


def test_one_post_at_the_persons_hour_with_the_topic_alone(env, monkeypatch):
    con, ids, t = smart(env, monkeypatch)
    hot(con, 1, ids, T - 2 * HOUR, body="A secret post", tag="study")
    log = run(con, t, 3)
    assert sorted(u for _, u, *_ in log) == ids[4:]                      # neither its author nor who commented
    for at, uid, kind, ref, text, start in log:
        assert (kind, ref, start) == ("fch_pick", "fh:1", "fh_1_a")
        assert N._slot(uid, T - DAY, at) <= at < N._slot(uid, T - DAY, at) + N.OPEN
        assert 11.25 * HOUR <= (at + logic.core.TZ) % DAY < 12.25 * HOUR
        assert text == texts.bot_message("ru", "fch_pick_talk1", topic=texts.FCH_TOPICS["ru"]["study"])[0]
    assert run(con, t, 6) == []                                          # once


def test_below_the_floor_nothing_goes_and_each_shape_has_its_words(env, monkeypatch):
    con, ids, t = smart(env, monkeypatch)
    a = ids[0]
    post(con, 1, a, T - HOUR)                                            # nobody said a word
    post(con, 2, a, T - HOUR)
    con.execute("INSERT INTO fchan_polls (post_id, options, days, closes_at) VALUES (2, '[\"A\", \"B\"]', 1, ?)", (T + DAY,))
    post(con, 3, a, T - 3 * HOUR, body="Where is it?")
    assert {p["id"]: (p["shape"], p["points"]) for p in N._posts(con, T)} == {2: ("poll", 2), 3: ("ask", N.FLOOR)}
    assert N._best(con, ids[1], N._posts(con, T), T)[1] == "ask1"
    con.execute("UPDATE fchan_posts SET reactions = '{\"x\": 3}' WHERE id = 2")
    assert N._best(con, ids[1], N._posts(con, T), T)[1] == "ask1"
    con.execute("UPDATE fchan_posts SET reactions = '{\"x\": 8}' WHERE id = 2")
    assert N._best(con, ids[1], N._posts(con, T), T)[1] == "poll1"
    con.execute("INSERT INTO fchan_voted (post_id, user_id) VALUES (2, ?)", (ids[1],))
    assert N._best(con, ids[1], N._posts(con, T), T)[1] == "ask1"
    con.execute("INSERT INTO fchan_hearts (post_id, user_id) VALUES (3, ?)", (ids[1],))
    assert N._best(con, ids[1], N._posts(con, T), T) is None             # voted there, reacted here
    con.execute("UPDATE users SET forum_seen_msg = 43 WHERE id = ?", (ids[2],))
    assert N._best(con, ids[2], N._posts(con, T), T) is None             # saw them all
    con.execute("UPDATE fchan_posts SET sensitive = 1")
    assert N._posts(con, T) == []


def test_hours_moved_out_of_the_night_and_the_evening():
    day = logic.core.day_start(T)
    for hour, slot in ((0, 9), (8, 9), (9, 9), (14, 14), (17, 17), (18, 20), (19, 20), (20, 20), (22, 22), (23, 22)):
        at = N._slot(7, day - DAY + hour * HOUR + 60, T)
        assert day + slot * HOUR + 900 <= at <= day + slot * HOUR + 2700, hour
    assert [N._resting(day + int(h * HOUR)) for h in (8.9, 9, 18.4, 18.5, 19.9, 20, 22.9, 23)] == [True, False, False, True, True, False, False, True]
    assert len({N._slot(u, day - DAY, T) for u in range(40)}) > 20       # not everyone at once


def test_weekly_limit_two_unopened_and_silence_until_the_forum_is_opened(env, monkeypatch):
    con, ids, t = smart(env, monkeypatch)
    me = ids[-1]
    con.execute("UPDATE users SET n_forum_hot = 0 WHERE id != ?", (me,))
    got = []
    for d in range(30):
        base = T - 33 * 60 + d * DAY
        hot(con, d + 1, ids, base - 2 * HOUR)
        con.execute("INSERT INTO fchan_polls (post_id, options, days, closes_at) VALUES (?, '[\"A\", \"B\"]', 1, ?)", (d + 1, base + DAY)) if d % 2 else None
        con.execute("UPDATE users SET seen_at = ? WHERE id = ?", (base - DAY + 1980, me))
        t[0] = base
        got += [d] * len(run(con, t, 2))
        if d == 20:
            F.mark_seen(con, logic.Viewer(me, "user", True), 40 + d + 1)
    # two unopened, then one a week, four: silence; the Forum opened on day 20: again from the start
    # (a day may slip: two picks are 24 hours apart)
    assert got[0] == 0 and got[1] in (1, 2) and all(b - a in (7, 8, 9) for a, b in zip(got[1:3], got[2:4])) and got[4] in (21, 22), got


def test_three_a_week_and_a_phrasing_rests(env, monkeypatch):
    con, ids, t = smart(env, monkeypatch)
    me = ids[-1]
    hot(con, 1, ids, T - 2 * HOUR)
    for n, words in enumerate(("talk1", "ask1", "poll1")):
        con.execute("INSERT INTO bot_outbox (user_id, kind, ref, payload, send_after, sent_at) VALUES (?, 'fch_pick', ?, ?, ?, ?)",
                    (me, f"fh:{90 + n}", json.dumps({"words": words}), T - (2 + n) * DAY, T - (2 + n) * DAY))
        assert (me in [u["id"] for u in N._readers(con, T)]) == (n < 2)
    assert N._best(con, me, N._posts(con, T), T)[1] == "talk2"
    con.execute("UPDATE bot_outbox SET payload = '{\"words\": \"talk2\"}' WHERE ref = 'fh:91'")
    assert N._best(con, me, N._posts(con, T), T) is None                 # both said this week


@pytest.mark.parametrize("why", ["broadcast", "busy", "long_gone", "muted", "leaving"])
def test_who_is_left_alone(env, monkeypatch, why):
    con, ids, t = smart(env, monkeypatch)
    me = ids[-1]
    hot(con, 1, ids, T - 2 * HOUR)

    def told(kind, ref):
        con.execute("INSERT INTO bot_outbox (user_id, kind, ref, send_after, sent_at) VALUES (?, ?, ?, ?, ?)", (me, kind, ref, T - 2 * HOUR, T - 2 * HOUR))
    if why == "broadcast":
        told("app_broadcast", "x")
    elif why == "busy":
        told("new_event", "event:1")
        assert me in [u["id"] for u in N._readers(con, T)]               # one other is fine
        told("friend_new", "x:1")
    elif why == "leaving":
        con.execute("UPDATE users SET delete_at = ? WHERE id = ?", (T + DAY, me))
    elif why == "muted":
        notifications.set_preference(con, me, "nForumHot", False)
    else:
        con.execute("UPDATE users SET seen_at = ? WHERE id = ?", (T - 15 * DAY, me))
    assert sorted({u for _, u, *_ in run(con, t, 3)}) == ids[4:-1]


def test_not_within_hours_of_the_visit_itself(env, monkeypatch):
    con, ids, t = smart(env, monkeypatch)
    me, day = ids[-1], logic.core.day_start(T)
    con.execute("UPDATE users SET seen_at = ? WHERE id = ?", (day + 18 * HOUR + 600, me))
    hot(con, 1, ids, day + 17 * HOUR)
    t[0] = day + 20 * HOUR
    assert run(con, t, 1.5) == []                                        # their slot is 20:15-20:45 and they were here at 18:10
    monkeypatch.setattr(N, "AWAY", (0, N.AWAY[1]))
    t[0] = day + 20 * HOUR + 60
    assert [u for _, u, *_ in run(con, t, 1.5)] == [me]


def test_checked_again_when_it_is_written(env, monkeypatch):
    con, ids, t = smart(env, monkeypatch)
    me = ids[-1]
    hot(con, 1, ids, T - 2 * HOUR)
    con.execute("INSERT INTO bot_outbox (user_id, kind, ref, payload, send_after) VALUES (?, 'fch_pick', 'fh:1', ?, ?)",
                (me, json.dumps({"words": "talk1", "at": T}), T))
    row = dict(con.execute("SELECT * FROM bot_outbox").fetchone()) | {"lang": "en", "tg_id": 7}
    t[0] = T + 300
    assert outbox._render(con, row)[2] == "fh_1_a"
    for sql, back in (("UPDATE users SET seen_at = seen_at + 86400", "UPDATE users SET seen_at = seen_at - 86400"),
                      ("UPDATE users SET forum_seen_msg = 41", "UPDATE users SET forum_seen_msg = 0"),
                      ("UPDATE fchan_posts SET status = 'hidden'", "UPDATE fchan_posts SET status = 'live'"),
                      ("UPDATE fchan_comments SET gone = 1", "UPDATE fchan_comments SET gone = 0")):
        con.execute(sql)
        assert outbox._render(con, row) is None, sql
        con.execute(back)
    assert outbox._render(con, row)
    t[0] = T + 2 * N.OPEN + 1                                            # held too long
    assert outbox._render(con, row) is None
    t[0] = T + 600
    N.set_enabled(con, False)
    assert outbox._render(con, row) is None
    assert con.execute("SELECT error FROM bot_outbox").fetchone()[0] == "disabled"


def scene(con, ids, t, masks):
    """A day under masks: masks[0] wrote post 2 and comments twice, masks[1] once. a wrote post 1 and speaks openly on
    post 3 too, b never says a word openly, so the two differ in everything but their masks."""
    for sql in ("DELETE FROM fchan_posts", "DELETE FROM fchan_comments", "DELETE FROM bot_outbox", "DELETE FROM usage_days", "DELETE FROM notification_days",
                "DELETE FROM meta WHERE key LIKE 'fch%'", "UPDATE forum_notice_state SET unopened = 0", "UPDATE users SET forum_seen_msg = 0"):
        con.execute(sql)
    a, b, c_, d, e, f, g = ids
    t[0] = T - 33 * 60
    post(con, 1, a, T - 3 * HOUR, reactions='{"x": 9}')
    post(con, 2, masks[0], T - 4 * HOUR, anon=1, reactions='{"x": 9}', nick_a=1, nick_n=1)
    post(con, 3, c_, T - 2 * HOUR)
    for n, uid in enumerate((a, c_, d)):
        con.execute("INSERT INTO fchan_comments (msg_id, post_id, user_id, at) VALUES (?, 3, ?, ?)", (500 + n, uid, T - HOUR))
    for kind, ref in (("fch_posted", "fp:2"), ("fch_reactions", "fr:2"), ("fch_comments", "fc:2")):  # a moderator's yes, and what an older image queued
        con.execute("INSERT INTO bot_outbox (user_id, kind, ref, payload, send_after) VALUES (?, ?, ?, '{\"n\": 5, \"anon\": 1}', ?)", (masks[0], kind, ref, t[0]))
    log = []

    def reply(pid, uid, nick=None, to=None, msg=[900]):  # noqa: B006  (a running message id)
        """A comment from the app, published by the bot; nick: under that mask."""
        msg[0] += 1
        rid = masked(con, pid, uid, t[0], nick or 1, msg=0)
        if nick is None:
            con.execute("UPDATE fchan_signed SET anon = 0, nick_a = NULL, nick_n = NULL WHERE reply_id = ?", (rid,))
        con.execute("UPDATE fchan_replies SET comment_msg = ? WHERE id = ?", (to, rid))
        F.reply_sent(con, rid, msg[0])
        run(con, t, .25, log, 30)  # finer than the wait
        return msg[0]
    one = reply(1, masks[0], 1)          # under a's own post, perhaps by a
    two = reply(1, masks[1], 2)
    three = reply(2, masks[0], 1)        # under the anonymous post, perhaps by its author
    open_ = reply(3, a)
    reply(1, d, to=one)                  # answers to both masks, to the anonymous post and to a's open words
    reply(1, d, to=two)
    reply(2, d, to=three)
    four = reply(3, masks[1], 1, to=open_)
    reply(3, d, to=four)
    reply(2, e)
    run(con, t, 30, log)
    return log, N.report(con), N.dry(con)


def split(log):
    """What names get, and what the masks get without whose they are."""
    mine = [x for x in log if x[3] in ("fp:2", "fr:2", "fc:2") or x[3].startswith("fm:")]
    return [x for x in log if x not in mine], mine


def test_swapping_the_accounts_behind_two_masks_moves_their_own_notices_alone(env, monkeypatch):
    con, ids, t = smart(env, monkeypatch)
    monkeypatch.setattr(outbox, "QUIET", REAL_QUIET)
    monkeypatch.setattr(N.secrets, "randbelow", lambda n: 200)             # the same draw for everyone: what is left is who
    a, b, *_ = ids

    def day(*masks):
        log, *said = scene(con, ids, t, masks)
        return *split(log), said
    names, masks, said = day(a, b)
    assert {k for _, _, k, *_ in names} == {"fch_pick", "fch_comments", "fch_reactions"}    # something did go
    assert (a, "fch_comments", "fc:1") in {(u, k, r) for _, u, k, r, *_ in names}           # a signed author hears of masks too
    assert {(u, r) for _, u, _, r, *_ in masks} >= {(b, "fm:3"), (a, "fc:2"), (a, "fr:2"), (a, "fp:2")}
    swapped = day(b, a)
    for notes in (masks, swapped[1]):    # a's own post: an answer to a's mask there is the post's one note, never a second light
        assert [(u, r) for _, u, _, r, *_ in notes if r in ("fm:1", "fm:2")] == [(b, "fm:1")]
    masks, theirs = ([x for x in notes if x[3] != "fm:1"] for notes in (masks, swapped[1]))
    assert swapped[0] == names and swapped[2] == said
    assert [(at, {a: b, b: a}[u], *x) for at, u, *x in theirs] == masks                  # the same minutes, words and order
    N.set_enabled(con, False)            # the same day without the switch does tell them apart: the scene is a real test
    assert day(a, b)[0] != day(b, a)[0]


def test_a_masks_wait_is_drawn_anew_and_a_name_hears_at_once(env, monkeypatch):
    con, ids, t = smart(env, monkeypatch)
    drawn = [N.wait(con, "fm:1") for _ in range(300)]
    assert 60 <= min(drawn) and max(drawn) <= 180 and len(set(drawn)) > 60
    a, b, c_ = ids[:3]
    post(con, 1, a, T, anon=1)
    post(con, 2, b, T)
    draws = iter(range(100, 600, 50))
    monkeypatch.setattr(N.secrets, "randbelow", lambda n: next(draws))

    def due(ref):
        return con.execute("SELECT user_id, send_after - ? FROM bot_outbox WHERE ref = ?", (t[0], ref)).fetchall()[0][:]
    F._comment_note(con, 1, c_, False)
    F._comment_note(con, 2, c_, False)
    assert (due("fc:1"), due("fc:2")) == ((a, 160), (b, 0))
    F._comment_note(con, 1, c_, False)                                   # within the wait: the same notice, at its time
    assert due("fc:1") == (a, 160)
    masked(con, 2, a, T, 1, msg=901)
    name = masked(con, 2, a, T, 1, msg=902)
    con.execute("UPDATE fchan_signed SET anon = 0, nick_a = NULL, nick_n = NULL WHERE reply_id = ?", (name,))
    from kbtu.logic.fchannel_replies import answered
    assert answered(con, 2, 901, c_) is None and answered(con, 2, 902, c_) == a   # the mask's beside the name's
    assert due("fa:2") == (a, 0) and due("fm:2")[0] == a and due("fm:2")[1] > 160
    assert answered(con, 2, 901, a) is None                              # their own answer to their own mask: nothing
    masked(con, 2, b, T, 2, msg=903)
    assert answered(con, 2, 903, c_) is None                             # the post's author under a mask: its fc: says it already
    assert con.execute("SELECT COUNT(*) FROM bot_outbox WHERE ref = 'fm:2'").fetchone()[0] == 1
    rid = con.execute("INSERT INTO fchan_replies (post_id, body, status, tg_msg, created_at) VALUES (1, 'An answer', 'live', 0, ?) RETURNING id", (T,)).fetchone()[0]
    F.reply_missing(con, rid)                                            # no name ever gets that one: in the app alone
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'fch_reply_gone'").fetchone()
    for _, _, _, _, text, _ in run(con, t, .5):
        assert "\u0430\u043d\u043e\u043d\u0438\u043c" not in text.lower()   # "anonym": no word a name's phone never shows
    con.execute("UPDATE fchan_posts SET posted_at = ?", (t[0],))
    t[0] += 2 * DAY
    F.sweep(con)
    assert [r[0] for r in con.execute("SELECT ref FROM bot_outbox WHERE kind = 'fch_comments' ORDER BY ref")] == ["fa:2", "fc:1", "fc:2"]
    N.set_enabled(con, False)
    assert N.wait(con, "fm:1") == 0


def test_every_answer_after_a_told_one_is_told_at_night_too(env, monkeypatch):
    con, ids, t = smart(env, monkeypatch)
    monkeypatch.setattr(outbox, "QUIET", REAL_QUIET)
    a, b, c_ = ids[:3]
    t[0] = logic.core.day_start(T) + 23 * HOUR
    post(con, 1, a, t[0])
    post(con, 2, b, t[0], anon=1)
    for _ in range(3):
        F._comment_note(con, 1, c_, False)
        F._comment_note(con, 2, c_, False)
        F._reply_note(con, 1, c_)
        assert sorted((u, r) for _, u, _, r, *_ in run(con, t, .1)) == [(a, "fc:1"), (b, "fc:2"), (c_, "fa:1")]


def test_whoever_writes_as_a_club_hears_late_as_a_mask_does(env, monkeypatch):
    con, ids, t = smart(env, monkeypatch)
    it_club(con, ids[0])
    a, b, c_ = ids[:3]
    post(con, 1, a, T, org_id=1)
    post(con, 2, b, T)
    con.execute("INSERT INTO fchan_replies (id, post_id, body, status, tg_msg, created_at) VALUES (70, 2, 'at six', 'live', 700, ?)", (T,))
    con.execute("INSERT INTO fchan_signed (reply_id, user_id, anon, org_id) VALUES (70, ?, 0, 1)", (a,))
    assert all(N.wait(con, ref) >= 60 for ref in ("fc:1", "fp:1", "fd:1", "fx:1", "fr:1", "fy:70"))
    from kbtu.logic.fchannel_replies import answered
    assert answered(con, 2, 700, c_) is None
    ref, late = con.execute("SELECT ref, send_after - ? FROM bot_outbox WHERE user_id = ?", (t[0], a)).fetchone()
    assert ref == "fm:2" and late >= 60


def test_answers_already_read_bring_no_notice(env, monkeypatch):
    con, ids, t = smart(env, monkeypatch)
    a, b, c_ = ids[:3]
    post(con, 1, a, T)
    waits = lambda: sorted(r[0] for r in con.execute("SELECT ref FROM bot_outbox WHERE sent_at IS NULL AND error IS NULL"))  # noqa: E731
    F._comment_note(con, 1, c_, False)
    for ref in ("fa", "fm"):                                             # a comment of theirs answered there: under the name, under a mask
        F._reply_note(con, 1, a, ref)
        F._reply_note(con, 1, b, ref)
    F.read(con, a, 2)                                                    # another post: nothing changes
    assert waits() == ["fa:1", "fa:1", "fc:1", "fm:1", "fm:1"]
    F.read(con, a, 1)
    assert waits() == ["fa:1", "fm:1"]                                   # the other person's stay
    assert {u for _, u, *_ in run(con, t, .5)} == {b}
    F._comment_note(con, 1, c_, False)
    F.read(con, a, 1)
    F._comment_note(con, 1, c_, False)                                   # one more answer the second after the reading: told
    assert [(u, r) for _, u, _, r, *_ in run(con, t, .5)] == [(a, "fc:1")]


def test_opening_the_post_is_reading_its_answers(env, monkeypatch):
    c = env[0]
    con, ids, t = smart(env, monkeypatch)
    c.app.state.cfg = dataclasses.replace(c.app.state.cfg, forum_channel=-100123)
    post(con, 1, ids[0], T)
    F._comment_note(con, 1, ids[1], False)
    row = lambda: tuple(con.execute("SELECT error, send_after FROM bot_outbox WHERE ref = 'fc:1'").fetchone())  # noqa: E731
    queued = row()
    assert c.get("/api/forum-posts/1/thread?before=5", headers=tma(1)).status_code == 200    # older answers: not the new one
    con.execute("BEGIN IMMEDIATE")                                       # somebody writes: the post opens all the same
    assert c.get("/api/forum-posts/1/thread", headers=tma(1)).status_code == 200
    con.execute("ROLLBACK")
    assert row() == queued
    assert c.get("/api/forum-posts/1/thread", headers=tma(1)).status_code == 200
    assert row() == ("gone", 0)                                          # and no hour of the reading


def test_a_moderators_word_and_a_night_are_late_for_a_mask_alone(env, monkeypatch):
    con, ids, t = smart(env, monkeypatch)
    monkeypatch.setattr(outbox, "QUIET", REAL_QUIET)
    monkeypatch.setattr(logic.fchannel_post, "HIDDEN_NOTICE", True)
    monkeypatch.setattr(N.secrets, "randbelow", lambda n: 200)
    a, mod = ids[0], ids[1]
    for pid, anon in ((1, 1), (2, 0)):
        post(con, pid, a, T, anon=anon)
        con.execute("INSERT INTO audit_log (actor_id, action, target, at) VALUES (?, 'fchan_release', ?, ?)", (mod, f"fchan:{pid}", T))
        con.execute("UPDATE fchan_posts SET tg_msg = 0 WHERE id = ?", (pid,))
        F.sent(con, pid, 40 + pid)
        logic.fchannel_post.tell_hidden(con, a, f"fx:{pid}")
        post(con, pid + 2, a, T, anon=anon, status="held", why="tgno", tg_msg=None)
        logic.fchannel_mod.mod_decide(con, logic.Viewer(mod, "admin", True), pid + 2, False)
    got = dict(con.execute("SELECT ref, send_after - ? FROM bot_outbox", (t[0],)).fetchall())
    assert got == {"fp:1": 260, "fp:2": 0, "fx:1": 260, "fx:2": 0, "fd:3": 260 + F.UNDO_WINDOW, "fd:4": F.UNDO_WINDOW}
    night = logic.core.day_start(T) + 23 * HOUR + 60                     # reactions wait for the morning, a mask's not at its first minute
    held = lambda pid, more: outbox._hold(con, {"id": 0, "user_id": a, "kind": "fch_reactions", "ref": f"fr:{pid}", "payload": json.dumps({"n": 5} | more)}, night)  # noqa: E731
    assert held(1, {"anon": 1}) == held(2, {}) + 260 == logic.core.day_start(T) + DAY + 9 * HOUR + 260


def test_a_mask_deleted_takes_its_note_along(env, monkeypatch):
    con, ids, t = smart(env, monkeypatch)
    a, b, c_ = ids[:3]
    post(con, 1, b, T)
    one, two = masked(con, 1, a, T, 1, msg=901), masked(con, 1, a, T, 1, msg=902)
    logic.fchannel_replies.answered(con, 1, 901, c_)
    for rid, left in ((one, 1), (two, 0)):                               # the other mask comment keeps it
        F.reply_delete(con, logic.Viewer(a, "user", True), rid)
        assert con.execute("SELECT COUNT(*) FROM bot_outbox WHERE ref = 'fm:1'").fetchone()[0] == left


def test_an_anonymous_posts_reactions_have_their_own_allowance(env, monkeypatch):
    con, ids, t = smart(env, monkeypatch)
    monkeypatch.setattr(outbox, "QUIET", REAL_QUIET)
    a = ids[0]
    for pid, anon in ((1, 1), (2, 1), (3, 0)):
        post(con, pid, a, T - HOUR, anon=anon, reactions='{"x": 5}')
    assert sorted(r for _, _, _, r, *_ in run(con, t, .5)) == ["fr:1", "fr:2", "fr:3"]   # none waits for another
    con.execute("UPDATE fchan_posts SET reactions = '{\"x\": 10}'")
    assert run(con, t, 6) == []                                          # a post's once a day
    t[0] += 18 * HOUR
    assert sorted(r for _, _, _, r, *_ in run(con, t, 1)) == ["fr:1", "fr:2", "fr:3"]


def test_the_switch_itself_sends_nothing_at_once(env, monkeypatch):
    con, ids, t = world(env, monkeypatch)
    a = ids[0]
    post(con, 2, a, T, anon=1, reactions='{"x": 9}')
    for kind, ref in (("fch_hot", "fh:1"), ("fch_comments", "fa:1"), ("fch_comments", "fc:2"), ("fch_posted", "fp:2")):
        con.execute("INSERT INTO bot_outbox (user_id, kind, ref, send_after) VALUES (?, ?, ?, ?)", (a, kind, ref, T))
    con.execute("INSERT INTO bot_outbox (user_id, kind, ref, send_after) VALUES (?, 'fch_declined', 'fd:9', ?)", (a, t[0] + 9 * HOUR))
    N.set_enabled(con, True)
    late = dict(con.execute("SELECT ref, send_after - ? FROM bot_outbox WHERE kind != 'fch_hot'", (t[0],)).fetchall())
    assert set(late) == {"fc:2", "fp:2", "fd:9"} and all(60 <= s - 9 * HOUR * (r == "fd:9") <= 180 for r, s in late.items())
    assert sorted(r for _, _, _, r, *_ in run(con, t, .5)) == ["fc:2", "fp:2", "fr:2"]   # the hot post and the row that hides a mask: dropped
    assert con.execute("SELECT COUNT(*) FROM forum_notice_state").fetchone()[0] == len(ids)
    N.set_enabled(con, False)
    assert run(con, t, 1) == []


def test_the_cli_counts_and_names_nobody(env, monkeypatch, capsys):
    con, ids, t = smart(env, monkeypatch, 12)
    hot(con, 1, ids, T - 2 * HOUR, body="A secret post", tag="study")
    post(con, 2, ids[0], T - 3 * HOUR, body="Where is it?", reactions='{"x": 9}', tag="campus")
    con.execute("UPDATE users SET seen_at = ? WHERE id = ?", (T - HOUR, ids[-2]))
    monkeypatch.setattr(admin.config, "load", lambda: env[1])
    admin.main(["forum-notices", "dry"])
    assert capsys.readouterr().out.strip() == "would go today: 10 (poll 0, ask 10, talk 0); nothing good enough for 1; posts to pick from 2"
    assert queued(con, "fch_pick") == []                                 # a dry run writes nothing
    con.execute("INSERT INTO visits (day, user_id) SELECT ?, id FROM users UNION ALL SELECT ?, id FROM users",
                (logic.core.day_of(T) - 1, logic.core.day_of(T) - 2))
    admin.main(["forum-notices", "stats"])
    said = capsys.readouterr().out
    assert "1 week(s) back: 12 students, back on 2+ days 12 (100.0%), wrote 0" in said
    assert "secret" not in said and "s1" not in said


def test_a_clubs_post_calls_as_any_and_is_nobodys_own(env, monkeypatch):
    con, ids, t = smart(env, monkeypatch)
    it_club(con, ids[0])
    con.execute("INSERT INTO blocks (user_id, blocked_id, created_at) VALUES (?, ?, 0)", (ids[-1], ids[0]))
    hot(con, 1, ids, T - 2 * HOUR, org_id=1)
    assert sorted(u for _, u, kind, *_ in run(con, t, 3) if kind == "fch_pick") == [ids[0], *ids[4:]]  # neither its writer nor a block reveals the club actor
    post(con, 2, ids[0], T - DAY, org_id=1)
    con.execute("INSERT INTO fchan_replies (id, post_id, body, status, tg_msg, created_at) VALUES (70, 2, 'at six', 'live', 700, ?)", (T - DAY,))
    con.execute("INSERT INTO fchan_signed (reply_id, user_id, anon, org_id) VALUES (70, ?, 0, 1)", (ids[0],))
    wrote = lambda: N.report(con).splitlines()[1].split("wrote ")[1].split(" ")[0]  # noqa: E731
    assert wrote() == "0"
    con.execute("UPDATE fchan_posts SET org_id = NULL WHERE id = 2")
    assert wrote() == "1"
