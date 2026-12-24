"""Public forum behavior is independent of the accounts behind masks."""
from __future__ import annotations

import pytest

from kbtu import logic, outbox
from kbtu.logic import fchannel_answers as answers, fchannel_hot as hot
from test_core import env  # noqa: F401
from test_forum_hot import T, comment, queued, tick, world


def masked_comment(con, pid, uid, at, status="live", msg=900):
    rid = con.execute("""INSERT INTO fchan_replies (post_id, body, status, why, tg_msg, created_at)
        VALUES (?, 'A masked comment', ?, 'moderator', ?, ?) RETURNING id""", (pid, status, msg, at)).fetchone()[0]
    con.execute("INSERT INTO fchan_signed (reply_id, user_id, anon, nick_a, nick_n) VALUES (?, ?, 1, 0, 1)", (rid, uid))
    return rid


@pytest.mark.parametrize("grow", [False, True])
def test_masked_comments_do_not_spend_public_heat_threshold(env, monkeypatch, grow):
    con, ids, clock = world(env, monkeypatch)
    monkeypatch.setattr(hot, "GROW", grow)
    monkeypatch.setattr(hot.secrets, "randbelow", lambda _: 1)
    for uid in ids[1:3]:
        comment(con, 1, uid, T)
    masked_comment(con, 1, ids[3], T)
    tick(con, clock)
    assert not queued(con, "fch_hot")


@pytest.mark.parametrize("grow", [False, True])
def test_anonymous_posts_do_not_enter_community_or_shared_milestone_notices(env, monkeypatch, grow):
    con, ids, clock = world(env, monkeypatch)
    monkeypatch.setattr(hot, "GROW", grow)
    monkeypatch.setattr(hot.secrets, "randbelow", lambda _: 1)
    con.execute("""UPDATE fchan_posts SET anon = 1, reactions = '{"like":5}' WHERE id = 1""")
    for uid in ids[1:4]:
        comment(con, 1, uid, T)
    tick(con, clock)
    assert not queued(con, "fch_hot") and not queued(con, "fch_reactions")
    for kind, ref in (("fch_hot", "fh:1"), ("fch_reactions", "fr:1")):
        message = {"id": 1, "kind": kind, "ref": ref, "payload": "{}", "user_id": ids[0], "lang": "en"}
        assert hot.hot_render(con, message) is None


def test_helper_round_and_shared_cap_use_public_sources(env, monkeypatch):
    con, ids, clock = world(env, monkeypatch)
    con.execute("UPDATE fchan_posts SET anon = 1, body = 'Can anyone help?', posted_at = ? WHERE id = 1", (T - answers.WAIT,))
    con.execute("INSERT INTO meta (key, value) VALUES ('fchcopy:40', '500')")
    con.execute("""INSERT INTO fchan_posts (id, user_id, body, status, tg_msg, created_at, posted_at)
        VALUES (2, ?, 'A past question?', 'live', 41, ?, ?)""", (ids[0], T, T))
    comment(con, 2, ids[1], T - 100)
    answers.set_enabled(con, True)
    answers.round_due(con)
    assert not queued(con, "fch_answer")

    con.execute("""INSERT INTO bot_outbox (user_id, kind, ref, send_after, sent_at)
        VALUES (?, 'fch_reactions', 'fr:1', ?, ?)""", (ids[0], T, T))
    assert not con.execute(f"SELECT {hot._CAPPED} FROM users u WHERE id = ?", (T - 86400, ids[0])).fetchone()[0]
    assert outbox._hold(con, {"id": -1, "user_id": ids[0], "kind": "penpal_invite"}, clock[0]) == 0


def test_masked_activity_does_not_raise_weekly_notice_allowance(env, monkeypatch):
    con, ids, clock = world(env, monkeypatch)
    monkeypatch.setattr(hot, "GROW", True)
    monkeypatch.setattr(hot.secrets, "randbelow", lambda _: 1)
    reader = ids[-1]
    masked_comment(con, 1, reader, T - 2 * 86400)
    for uid in ids[1:4]:
        comment(con, 1, uid, T)
    tick(con, clock)
    assert reader in queued(con, "fch_hot")
    clock[0] += 86400
    con.execute("UPDATE users SET seen_at = ?", (clock[0],))
    con.execute("""INSERT INTO fchan_posts (id, user_id, body, status, tg_msg, created_at, posted_at)
        VALUES (2, ?, 'A new post', 'live', 41, ?, ?)""", (ids[0], clock[0], clock[0]))
    for uid in ids[1:4]:
        comment(con, 2, uid, clock[0])
    tick(con, clock)
    assert queued(con, "fch_hot").count(reader) == 1


def test_anonymous_moderation_records_keep_their_own_lifetime(env, monkeypatch):
    con, ids, clock = world(env, monkeypatch)
    con.execute("UPDATE fchan_posts SET anon = 1 WHERE id = 1")
    for pid, status, why in ((2, "held", "lost"), (3, "hidden", "threat")):
        con.execute("""INSERT INTO fchan_posts (id, user_id, body, anon, status, why, created_at)
            VALUES (?, ?, 'A moderation record', 1, ?, ?, ?)""", (pid, ids[0], status, why, T))
    rid = masked_comment(con, 1, ids[0], T, "hidden", None)
    con.execute("""INSERT INTO reports (target, target_id, reason, created_at, body)
        VALUES ('fpost', 1, 'spam', ?, 'The reported version')""", (T,))
    logic.account.delete_me(con, logic.Viewer(ids[0], "user", True))
    ghost = int(con.execute("SELECT value FROM meta WHERE key = 'anon_ghost'").fetchone()[0])
    assert ghost != ids[0]
    assert con.execute("SELECT COUNT(*) FROM fchan_posts WHERE user_id = ?", (ghost,)).fetchone()[0] == 3
    assert con.execute("SELECT user_id FROM fchan_signed WHERE reply_id = ?", (rid,)).fetchone()[0] == ghost
    assert con.execute("SELECT body FROM reports WHERE target = 'fpost' AND target_id = 1").fetchone()[0] == "The reported version"
    con.execute("UPDATE fchan_posts SET status = 'hidden' WHERE id = 1")
    clock[0] += 31 * 86400
    logic.fchannel.sweep(con)
    assert not con.execute("SELECT 1 FROM fchan_posts").fetchone()
    assert not con.execute("SELECT 1 FROM fchan_replies WHERE id = ?", (rid,)).fetchone()
    assert con.execute("SELECT body FROM reports WHERE target = 'fpost' AND target_id = 1").fetchone()[0] is None


@pytest.mark.parametrize("original_author", [False, True])
def test_anonymous_text_uses_an_opaque_id_and_its_publication_time(env, monkeypatch, original_author):
    con, ids, clock = world(env, monkeypatch)
    forum = logic.fchannel
    con.execute("UPDATE fchan_posts SET anon = 1, nick_a = 0, nick_n = 0 WHERE id = 1")
    con.execute("INSERT INTO meta (key, value) VALUES ('fchcopy:40', '500')")
    by = logic.Viewer(ids[0] if original_author else ids[1], "user", True)
    reserve = forum.reply_reserve if original_author else forum.comment_reserve
    rid, _ = reserve(con, by, 1, {"body": "Here is a helpful detail.", "anon": True})
    assert (1 << 51) <= rid < (1 << 53)
    clock[0] += 300
    assert forum.reply_sending(con, rid)
    forum.reply_sent(con, rid, 880, published_at=clock[0])
    row, = forum.thread(con, logic.Viewer(ids[-1], "user", True), 1)
    assert row["at"] == clock[0] and not row["mine"]


def test_unpublished_anonymous_post_does_not_use_the_signed_sequence(env, monkeypatch):
    con, ids, _ = world(env, monkeypatch)
    v = logic.Viewer(ids[0], "user", True)
    forum = logic.fchannel
    first, _ = forum.reserve(con, v, {"body": "Where do the buses stop?"})
    masked, _ = forum.reserve(con, v, {"body": "A question about the library", "anon": True})
    second, _ = forum.reserve(con, v, {"body": "A query on class enrolment"})
    assert second == first + 1
    assert (1 << 51) <= masked < (1 << 53)


def test_erasing_an_unsent_masked_reply_does_not_reopen_the_answer_guarantee(env, monkeypatch):
    from kbtu.logic import fchannel_plus as plus

    con, ids, _ = world(env, monkeypatch)
    con.execute("UPDATE fchan_posts SET answer_guarantee = 1, posted_at = ? WHERE id = 1", (T - plus.WAIT,))
    rid = masked_comment(con, 1, ids[1], T, msg=None)
    assert plus.claim(con) is None
    logic.account.delete_me(con, logic.Viewer(ids[1], "user", True))
    assert not con.execute("SELECT 1 FROM fchan_replies WHERE id = ?", (rid,)).fetchone()
    assert plus.claim(con) is None
