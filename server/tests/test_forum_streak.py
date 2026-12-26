"""The Forum's flame (logic/fchannel_streak.py): days in a row under one's own name. Masked words move no number on any
screen, their writer's own included; off by default; the medal comes and goes with its switch."""
from __future__ import annotations

import pytest

from kbtu import logic
from kbtu.logic import daily, fchannel_replies, fchannel_streak as streak, medals_levels, profiles
from helpers import it_club
from test_core import env  # noqa: F401  (env: the fixture)
from test_forum_anonymity import masked
from test_forum_hot import T, comment, world as hot_world

F = logic.fchannel
DAY = 86400


@pytest.mark.parametrize("days, today, want", [
    ({1, 2, 3}, 3, (3, 3)),
    ({1, 2, 3}, 4, (3, 3)),              # today breaks nothing until it is over
    ({1, 2, 3}, 5, (3, 3)),              # one missed day
    ({1, 2, 3}, 6, (3, 0)),              # two in a row
    ({1, 2, 4, 5}, 5, (4, 4)),           # the missed day adds nothing
    ({1, 2, 4, 6, 7}, 7, (3, 2)),        # two within seven days: from the start again
    ({1, 2, 4, 5, 6, 7, 8, 9, 11}, 11, (9, 9)),  # days 3 and 10 are seven apart
    (set(), 5, (0, 0)),
])
def test_run(days, today, want):
    assert streak._run(days, today) == want


def world(env, monkeypatch):
    con, ids, t = hot_world(env, monkeypatch)
    con.execute("UPDATE students SET consent_version = ?", (logic.CONSENT,))
    return con, ids, t


def viewer(uid, student=True):
    return logic.Viewer(uid, "user", student)


def seen(con, who, uid):
    """Every flame of uid's that `who` can meet: post 1's card, its comments, the profile."""
    v = viewer(who)
    card = F.feed_post(con, v, 1)
    talk = [c for c in fchannel_replies.thread(con, v, 1) if c["person"] and c["person"]["id"] == uid]
    return card.get("flame") if card["person"] and card["person"]["id"] == uid else None, {c.get("flame") for c in talk}, profiles.person(con, v, uid).get("flame")


def signed(con, uid, at, msg):
    rid = con.execute("INSERT INTO fchan_replies (post_id, body, status, tg_msg, created_at) VALUES (1, 'A signed one', 'live', ?, ?) RETURNING id", (msg, at)).fetchone()[0]
    con.execute("INSERT INTO fchan_signed (reply_id, user_id, anon) VALUES (?, ?, 0)", (rid, uid))
    return rid


def test_flame_everywhere_the_same_and_off_by_default(env, monkeypatch):
    con, (a, b, *_), t = world(env, monkeypatch)
    comment(con, 1, a, T - DAY)                           # Telegram, then the app, then post 1 itself
    rid = signed(con, a, T - 2 * DAY, 701)
    con.execute("UPDATE fchan_comments SET body = 'Hi there'")
    assert seen(con, b, a) == (None, {None}, None)        # off
    streak.switch(con, "flame")
    assert seen(con, b, a) == seen(con, a, a) == (3, {3}, 3)
    assert "flame" not in F.feed_post(con, viewer(b, student=False), 1)   # a guest sees none
    assert seen(con, a, b)[2] is None                     # who never wrote has none
    con.execute("UPDATE fchan_replies SET status = 'hidden' WHERE id = ?", (rid,))
    assert seen(con, b, a) == (2, {2}, 2)                 # only what is still up
    con.execute("UPDATE fchan_comments SET gone = 1")
    assert seen(con, b, a)[0] is None                     # one day is not a row
    streak.switch(con, None)
    assert seen(con, b, a)[2] is None


def test_masked_words_move_nothing_on_any_screen(env, monkeypatch):
    con, (a, b, c_, *_), t = world(env, monkeypatch)
    streak.switch(con, "medal")
    comment(con, 1, a, T - DAY)
    signed(con, b, T - 3 * DAY, 702)
    signed(con, b, T - 4 * DAY, 703)
    con.execute("UPDATE fchan_comments SET body = 'Hi there'")
    before = {(who, uid): seen(con, who, uid) for who in (a, b, c_) for uid in (a, b)}
    assert before[c_, a] == (2, {2}, 2) and before[c_, b][2] is None   # b missed two days: out
    # masks on every day around: an anonymous post, a masked comment, an answer of the anonymous author's
    for i in range(6):
        for uid in (a, b):
            con.execute("""INSERT INTO fchan_posts (user_id, body, anon, status, tg_msg, created_at, posted_at)
                VALUES (?, 'A secret', 1, 'live', ?, ?, ?)""", (uid, 800 + 10 * i + uid, T - i * DAY, T - i * DAY))
            masked(con, 1, uid, T - i * DAY, nick=uid, msg=900 + 10 * i + uid)
        con.execute("INSERT INTO fchan_replies (post_id, body, status, tg_msg, created_at) VALUES (1, 'The mask answers', 'live', ?, ?)", (1000 + i, T - i * DAY))
    assert {k: seen(con, *k) for k in before} == before
    talk = fchannel_replies.thread(con, viewer(a), 1)
    assert [c for c in talk if c["anon"]] and not any("flame" in c for c in talk if c["anon"])   # none on a mask, mine too
    assert streak.longest(con, a) == 2
    con.execute("UPDATE fchan_posts SET anon = 1 WHERE id = 1")
    assert "flame" not in F.feed_post(con, viewer(a), 1) and "flame" not in F.feed_post(con, viewer(c_), 1)


def test_a_clubs_words_are_nobodys_days(env, monkeypatch):
    con, (a, b, *_), t = world(env, monkeypatch)
    it_club(con, a)
    streak.switch(con, "medal")
    signed(con, a, T, 701)                                # a by name in the same thread as the club
    comment(con, 1, a, T - DAY)
    con.execute("UPDATE fchan_comments SET body = 'Hi there'")
    for i in range(2, 6):
        con.execute("INSERT INTO fchan_posts (user_id, body, anon, status, tg_msg, created_at, posted_at, sign, org_id) VALUES (?, 'Our stage', 0, 'live', ?, ?, ?, 'IT Club', 1)",
                    (a, 800 + i, T - i * DAY, T - i * DAY))
        con.execute("UPDATE fchan_signed SET org_id = 1 WHERE reply_id = ?", (signed(con, a, T - i * DAY, 710 + i),))
    assert seen(con, b, a) == (2, {2}, 2) and streak.longest(con, a) == 2
    talk = [x for x in fchannel_replies.thread(con, viewer(b), 1) if x.get("org")]
    assert len(talk) == 4 and not any("flame" in x for x in talk)
    club = con.execute("SELECT id FROM fchan_posts WHERE org_id = 1").fetchone()[0]
    assert "flame" not in F.feed_post(con, viewer(b), club)


def test_medal_comes_and_goes_with_its_switch(env, monkeypatch):
    con, (a, b, *_), t = world(env, monkeypatch)
    for i in range(1, 7):
        signed(con, a, T - i * DAY, 710 + i)
    medal = lambda who=a: next((x for x in medals_levels.achievements(con, a, own=who == a) if x["code"] == "forum"), None)  # noqa: E731
    stored = lambda: [tuple(r) for r in con.execute("SELECT user_id, level FROM achievement_levels WHERE code = 'forum'")]  # noqa: E731
    streak.switch(con, "flame")
    profiles.unlocked(con, viewer(a))
    assert medal() is None and stored() == []             # the flame alone brings no medal
    con.execute("UPDATE fchan_replies SET status = 'hidden' WHERE tg_msg > 712")
    streak.switch(con, "medal")
    assert stored() == [(a, 1)]                           # everyone's from history, at the switch
    con.execute("UPDATE fchan_replies SET status = 'live'")
    profiles.unlocked(con, viewer(a))
    assert stored() == [(a, 1)]                           # opening the app moves nothing others can watch
    t[0] = (T + 5 * 3600) // DAY * DAY + DAY - 5 * 3600 + 600  # after midnight: the nightly job
    daily.stats_day(con)
    assert {"code": "forum", "level": 2} in profiles.unlocked(con, viewer(a))
    assert (medal()["count"], medal()["level"]) == (medal(b)["count"], medal(b)["level"]) == (7, 2) and stored() == [(a, 2)]
    con.execute("UPDATE fchan_replies SET status = 'gone'")
    assert medal()["level"] == 2                          # an earned level stays
    streak.switch(con, "flame")
    assert medal() is None and stored() == []


def test_who_and_what_is_left_out(env, monkeypatch):
    con, (a, b, *_), t = world(env, monkeypatch)
    streak.switch(con, "flame")
    comment(con, 1, a, T - DAY)
    con.execute("UPDATE fchan_comments SET body = 'Hi there'")
    flame = lambda: streak.flames(con, viewer(b), [a]).get(a)  # noqa: E731
    assert flame() == 2
    for off, back in (("UPDATE fchan_comments SET photo_hidden = 1", "UPDATE fchan_comments SET photo_hidden = 0"),
                      ("UPDATE fchan_posts SET topic = 'team'", "UPDATE fchan_posts SET topic = NULL"),
                      ("UPDATE fchan_posts SET status = 'hidden'", "UPDATE fchan_posts SET status = 'live'"),
                      ("UPDATE users SET created_at = 0", f"UPDATE users SET created_at = {T}"),
                      ("UPDATE students SET consent_version = 'old'", f"UPDATE students SET consent_version = '{logic.CONSENT}'")):
        con.execute(off)
        assert flame() is None, off
        con.execute(back)
        assert flame() == 2, back
    con.execute("INSERT INTO blocks (user_id, blocked_id, created_at) VALUES (?, ?, ?)", (a, b, T))
    assert "flame" not in profiles.person(con, viewer(b), a)
