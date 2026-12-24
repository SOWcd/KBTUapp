"""Anonymity hardening: nothing others can watch tells an anonymous author or a mask from anybody else. Each test
fails on the code before it: who got a forum notice, the hot count, the day's allowance, an invitation to answer, a
moderator's queue at the author's deletion, a comment's id and time, a post's id."""
from __future__ import annotations

from kbtu import logic, outbox
from kbtu.logic import fchannel_answers as answers, fchannel_hot as hot, fchannel_replies
from test_core import env  # noqa: F401  (env: the fixture)
from test_forum_hot import T, comment, queued, tick, world

REAL_QUIET = outbox.QUIET  # conftest turns quiet hours off; _hold's allowance lives behind them
F = logic.fchannel


def masked(con, pid, uid, at, nick=1, status="live", why=None, msg=900):
    """A comment under a mask: its nick in this thread, the account only in fchan_signed."""
    rid = con.execute("""INSERT INTO fchan_replies (post_id, body, status, why, tg_msg, created_at)
        VALUES (?, 'A masked comment', ?, ?, ?, ?) RETURNING id""", (pid, status, why, msg, at)).fetchone()[0]
    con.execute("INSERT INTO fchan_signed (reply_id, user_id, anon, nick_a, nick_n) VALUES (?, ?, 1, 0, ?)", (rid, uid, nick))
    return rid


def test_hot_counts_an_anonymous_author_and_a_mask_as_voices(env, monkeypatch):
    con, ids, t = world(env, monkeypatch)
    a, b, c_, d, e, f, g = ids
    con.execute("UPDATE fchan_posts SET anon = 1 WHERE id = 1")
    comment(con, 1, a, T)      # the anonymous author under their own Telegram name: a voice as any other
    comment(con, 1, b, T)
    masked(con, 1, b, T)       # b's mask: its own voice, never folded into b's account
    tick(con, t)
    assert queued(con, "fch_hot") == [c_, d, e, f, g]


def test_an_anonymous_author_and_a_masked_commenter_are_readers_like_anyone(env, monkeypatch):
    con, ids, t = world(env, monkeypatch)
    a, b, c_, d, e, f, g = ids
    con.execute("UPDATE fchan_posts SET anon = 1 WHERE id = 1")
    for who in (c_, d, e):
        comment(con, 1, who, T)
    masked(con, 1, b, T)
    tick(con, t)
    assert queued(con, "fch_hot") == [a, b, f, g]
    for uid in (a, b):
        row = dict(con.execute("SELECT * FROM bot_outbox WHERE kind = 'fch_hot' AND user_id = ?", (uid,)).fetchone())
        assert outbox._render(con, {**row, "lang": "en", "tg_id": 1}) is not None   # and still at delivery


def test_an_anonymous_posts_reactions_notice_holds_back_no_other(env, monkeypatch):
    monkeypatch.setattr(outbox, "QUIET", REAL_QUIET)
    con, ids, t = world(env, monkeypatch)
    a, b, c_, d, e, f, g = ids
    con.execute("""UPDATE fchan_posts SET anon = 1, reactions = '{"x": 5}' WHERE id = 1""")
    tick(con, t)
    assert queued(con, "fch_reactions") == [a]
    con.execute("UPDATE bot_outbox SET sent_at = ? WHERE kind = 'fch_reactions'", (t[0],))
    # a's signed post 2 hits 5 too: that notice waits, only a hears of it either way
    con.execute("""INSERT INTO fchan_posts (id, user_id, body, status, tg_msg, created_at, posted_at, reactions)
        VALUES (2, ?, 'A signed one', 'live', 41, ?, ?, '{"x": 5}')""", (a, T, T))
    # b's post 3 goes hot within the day: a gets it as anybody who missed it does, and at once
    con.execute("INSERT INTO fchan_posts (id, user_id, body, status, tg_msg, created_at, posted_at) VALUES (3, ?, 'Hot', 'live', 42, ?, ?)",
                (b, T, T))
    for who in (c_, d, e):
        comment(con, 3, who, t[0])
    tick(con, t)
    assert queued(con, "fch_hot") == [a, f, g]
    row = dict(con.execute("SELECT * FROM bot_outbox WHERE kind = 'fch_hot' AND user_id = ?", (a,)).fetchone())
    assert outbox._hold(con, row, t[0]) == 0
    assert outbox._hold(con, {"id": -1, "user_id": a, "kind": "fch_reactions"}, t[0]) > t[0]   # its own kind waits
    con.execute("""UPDATE fchan_posts SET reactions = '{"x": 10}' WHERE id = 1""")             # and twice 5 the same day:
    tick(con, t)
    assert con.execute("SELECT sent_at FROM bot_outbox WHERE ref = 'fr:1'").fetchone()[0] is not None  # tomorrow
    # a signed post's reactions notice spends the day as before: b's fch_reactions holds b's other notices
    con.execute("""INSERT INTO bot_outbox (user_id, kind, ref, payload, send_after, sent_at)
        VALUES (?, 'fch_reactions', 'fr:3', '{"n": 5}', ?, ?)""", (b, t[0], t[0]))
    assert outbox._hold(con, {"id": -1, "user_id": b, "kind": "fch_hot"}, t[0]) > t[0]


def test_an_anonymous_questions_author_may_be_invited_to_answer(env, monkeypatch):
    con, ids, t = world(env, monkeypatch)
    a, b, c_ = ids[:3]
    con.execute("UPDATE fchan_posts SET anon = 1, body = 'Can anyone help?', posted_at = ? WHERE id = 1", (T - answers.WAIT,))
    con.execute("INSERT INTO meta (key, value) VALUES ('fchcopy:40', '500')")
    con.execute("INSERT INTO fchan_posts (id, user_id, body, status, tg_msg, created_at, posted_at) VALUES (2, ?, 'Who knows?', 'live', 41, ?, ?)",
                (b, T, T))
    comment(con, 2, a, T - 100)   # a answers publicly: a helper, ranked by that alone
    comment(con, 2, c_, T - 200)
    # and an anonymous post of a's heard its reactions today: no hold on a either
    con.execute("""INSERT INTO bot_outbox (user_id, kind, ref, payload, send_after, sent_at)
        VALUES (?, 'fch_reactions', 'fr:9', '{"n": 5, "anon": 1}', ?, ?)""", (a, T, T))
    answers.set_enabled(con, True)
    answers.round_due(con)
    got = {r["user_id"]: dict(r) for r in con.execute("SELECT * FROM bot_outbox WHERE kind = ?", (answers.KIND,))}
    assert set(got) == {a, c_}
    tg = con.execute("SELECT tg_id FROM users WHERE id = ?", (a,)).fetchone()[0]
    assert answers.render(con, got[a] | {"tg_id": tg, "lang": "en"})[2] == "fp_1"


def test_masked_comments_do_not_make_a_regular(env, monkeypatch):
    con, ids, _ = world(env, monkeypatch)
    g = ids[-1]
    masked(con, 1, g, T - 2 * 86400)
    span = (T - hot.FRESH - hot.REGULAR, T - hot.FRESH) * 2

    def regular():
        return con.execute(f"SELECT {hot._REGULAR} FROM users u WHERE u.id = ?", (*span, g)).fetchone()[0]
    assert regular() == 0
    con.execute("UPDATE fchan_signed SET anon = 0, nick_a = NULL, nick_n = NULL")
    assert regular() == 1


def test_an_anonymous_authors_deletion_changes_nothing_moderators_see(env, monkeypatch):
    con, ids, t = world(env, monkeypatch)
    a, b = ids[:2]
    con.execute("UPDATE fchan_posts SET anon = 1, status = 'hidden', why = 'threat' WHERE id = 1")
    con.execute("INSERT INTO fchan_posts (id, user_id, body, status, tg_msg, created_at, posted_at) VALUES (3, ?, 'Signed', 'live', 42, ?, ?)",
                (b, T, T))
    rid = masked(con, 3, a, T - 7200, status="hidden", why="threat", msg=None)
    con.execute("UPDATE fchan_replies SET published_at = ? WHERE id = ?", (T - 7200, rid))  # it was out before
    con.execute("UPDATE users SET role = 'moderator' WHERE id = ?", (b,))
    mod = logic.Viewer(b, "moderator", True)

    def seen():
        q = F.mod_queue(con, mod)
        return q["held"], q["replies"]["held"]
    before = seen()
    assert len(before[0]) == 1 and len(before[1]) == 1
    logic.account.delete_me(con, logic.Viewer(a, "user", True))
    assert seen() == before
    t[0] += 31 * 86400   # and they leave on their own schedule: a take-down's 30 days
    F.sweep(con)
    assert seen() == ([], [])


def test_words_taken_down_before_they_went_out_go_with_the_account(env, monkeypatch):
    """Never published, then hidden: an anonymous post, its author's reply and a mask leave with the account, so no
    moderator's Restore can publish them; what stays is what was out."""
    con, ids, t = world(env, monkeypatch)
    a, b = ids[:2]
    con.execute("UPDATE fchan_posts SET anon = 1 WHERE id = 1")
    con.execute("INSERT INTO fchan_posts (id, user_id, body, anon, status, why, created_at) VALUES (2, ?, 'Never out', 1, 'hidden', 'moderator', ?)", (a, T))
    con.execute("INSERT INTO fchan_posts (id, user_id, body, status, tg_msg, created_at, posted_at) VALUES (3, ?, 'Signed', 'live', 42, ?, ?)", (b, T, T))
    con.execute("INSERT INTO fchan_replies (post_id, body, status, why, created_at) VALUES (1, 'Never out', 'hidden', 'moderator', ?)", (T,))
    masked(con, 3, a, T, status="hidden", why="moderator", msg=None)
    logic.account.delete_me(con, logic.Viewer(a, "user", True))
    assert [r[0] for r in con.execute("SELECT id FROM fchan_posts WHERE status != 'gone' ORDER BY id")] == [1, 3]
    assert not con.execute("SELECT 1 FROM fchan_replies").fetchone()


def test_a_masked_comment_shows_an_opaque_id_and_when_it_went_out(env, monkeypatch):
    con, ids, t = world(env, monkeypatch)
    con.execute("UPDATE fchan_posts SET anon = 1, nick_a = 0, nick_n = 0 WHERE id = 1")
    con.execute("INSERT INTO meta (key, value) VALUES ('fchcopy:40', '500')")
    for author, reserve in ((ids[0], F.reply_reserve), (ids[1], F.comment_reserve)):
        rid, _ = reserve(con, logic.Viewer(author, "user", True), 1, {"body": f"A helpful detail from {author}", "anon": True})
        assert rid >= fchannel_replies.OPAQUE_REPLY   # never its place in the write queue
        t[0] += 3600                                  # held up for an hour (a moderator, a lost send)
        assert F.reply_sending(con, rid)
        F.reply_sent(con, rid, 880 + author)
        row = next(r for r in F.thread(con, logic.Viewer(ids[-1], "user", True), 1) if r["id"] == rid)
        assert row["at"] == t[0]                      # when the group got it, never when it was written


def test_an_anonymous_posts_id_is_opaque(env, monkeypatch):
    con, ids, _ = world(env, monkeypatch)
    v = logic.Viewer(ids[0], "user", True)
    first, _ = F.reserve(con, v, {"body": "Where do the buses stop?"})
    hidden, _ = F.reserve(con, v, {"body": "A question about the library", "anon": True})
    second, _ = F.reserve(con, v, {"body": "A query on class enrolment"})
    assert second == first + 1 and hidden >= logic.fchannel_post.OPAQUE_POST
