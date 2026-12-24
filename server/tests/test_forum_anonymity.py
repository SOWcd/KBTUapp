"""Public forum behavior is independent of the accounts behind masks."""
from __future__ import annotations

import pytest

from kbtu import logic, outbox
from kbtu.logic import fchannel_answers as answers, fchannel_hot as hot
from test_core import env  # noqa: F401
from test_forum_hot import T, comment, queued, tick, world


def masked_comment(con, pid, uid, at, status="live", msg=900):
    rid = con.execute("""INSERT INTO fchan_replies (post_id, body, status, why, tg_msg, created_at, published_at)
        VALUES (?, 'A masked comment', ?, 'moderator', ?, ?, ?) RETURNING id""",
        (pid, status, msg, at, at if msg and msg > 0 else None)).fetchone()[0]
    con.execute("INSERT INTO fchan_signed (reply_id, user_id, anon, nick_a, nick_n) VALUES (?, ?, 1, 0, 1)", (rid, uid))
    return rid


@pytest.mark.parametrize("grow", [False, True])
def test_hot_threshold_counts_each_visible_voice_once(env, monkeypatch, grow):
    con, ids, clock = world(env, monkeypatch)
    monkeypatch.setattr(hot, "GROW", grow)
    monkeypatch.setattr(hot.secrets, "randbelow", lambda _: 1)
    con.execute("UPDATE fchan_posts SET anon = 1 WHERE id = 1")
    comment(con, 1, ids[0], T)
    masked_comment(con, 1, ids[0], T)
    masked_comment(con, 1, ids[0], T, msg=901)
    tick(con, clock)
    assert not queued(con, "fch_hot")
    comment(con, 1, ids[1], T)
    tick(con, clock)
    assert queued(con, "fch_hot") == (ids if grow else ids[2:])


def test_anonymous_author_and_masked_commenter_use_same_hot_delivery_rule(env, monkeypatch):
    con, ids, clock = world(env, monkeypatch)
    con.execute("UPDATE fchan_posts SET anon = 1 WHERE id = 1")
    for uid in ids[2:5]:
        comment(con, 1, uid, T)
    masked_comment(con, 1, ids[1], T)
    con.execute("UPDATE users SET n_forum_hot = 0 WHERE id = ?", (ids[-1],))
    tick(con, clock)
    assert queued(con, "fch_hot") == [ids[0], ids[1], ids[5]]
    con.execute("UPDATE users SET n_forum_hot = 0 WHERE id = ?", (ids[0],))
    row = con.execute("SELECT * FROM bot_outbox WHERE kind = 'fch_hot' AND user_id = ?", (ids[0],)).fetchone()
    assert hot.hot_render(con, dict(row) | {"lang": "en"}) is None


@pytest.mark.parametrize("grow", [False, True])
@pytest.mark.parametrize("reader_is_author", [False, True])
def test_anonymous_reaction_milestones_use_the_reader_allowance(env, monkeypatch, grow, reader_is_author):
    from kbtu import texts

    con, ids, clock = world(env, monkeypatch)
    reader = ids[0] if reader_is_author else ids[1]
    monkeypatch.setattr(hot, "GROW", grow)
    monkeypatch.setattr(hot.secrets, "randbelow", lambda _: 1)
    con.execute("UPDATE users SET n_forum_hot = (id = ?)", (reader,))
    con.execute("""UPDATE fchan_posts SET anon = 1, reactions = '{"like":5}' WHERE id = 1""")
    tick(con, clock)
    row, = con.execute("SELECT * FROM bot_outbox WHERE kind = 'fch_reactions'")
    assert row["user_id"] == reader
    assert hot.hot_render(con, dict(row) | {"lang": "en"}) == (*texts.bot_message("en", "fch_hot"), "fp_1")
    con.execute("UPDATE bot_outbox SET sent_at = send_after WHERE id = ?", (row["id"],))
    assert outbox._hold(con, {"id": -1, "user_id": reader, "kind": "penpal_invite"}, clock[0]) == clock[0] + 86400
    for uid in ids[2:5]:
        comment(con, 1, uid, clock[0])
    tick(con, clock)
    assert not queued(con, "fch_hot")
    con.execute("""UPDATE fchan_posts SET reactions = '{"like":10}' WHERE id = 1""")
    clock[0] += 86400
    con.execute("UPDATE users SET seen_at = ?", (clock[0],))
    tick(con, clock)
    assert con.execute("SELECT sent_at FROM bot_outbox WHERE id = ?", (row["id"],)).fetchone()[0] is None


@pytest.mark.parametrize("plus", [False, True])
def test_anonymous_author_can_receive_helper_invitation_even_with_legacy_reaction_notice(env, monkeypatch, plus):
    con, ids, clock = world(env, monkeypatch)
    con.execute("""UPDATE fchan_posts SET anon = 1, body = 'Can anyone help?', posted_at = ?, answer_guarantee = 1
        WHERE id = 1""", (T - answers.WAIT,))
    con.execute("INSERT INTO meta (key, value) VALUES ('fchcopy:40', '500')")
    con.execute("""INSERT INTO fchan_posts (id, user_id, body, status, tg_msg, created_at, posted_at)
        VALUES (2, ?, 'A past question?', 'live', 41, ?, ?)""", (ids[0], T, T))
    comment(con, 2, ids[0], T - 100)
    answers.set_enabled(con, True)
    con.execute("""INSERT INTO bot_outbox (user_id, kind, ref, send_after, sent_at)
        VALUES (?, 'fch_reactions', 'fr:1', ?, ?)""", (ids[0], T, T))
    assert not con.execute(f"SELECT {hot._CAPPED} FROM users u WHERE id = ?", (T - 86400, ids[0])).fetchone()[0]
    assert outbox._hold(con, {"id": -1, "user_id": ids[0], "kind": "penpal_invite"}, clock[0]) == 0
    answers.round_due(con, plus=plus)
    row, = con.execute("SELECT * FROM bot_outbox WHERE kind = 'fch_answer'")
    assert row["user_id"] == ids[0] and row["ref"] == "fa:1"
    assert answers.render(con, dict(row) | {"tg_id": 1, "lang": "en"}, plus=plus)[2] == "fp_1"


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


def test_legacy_anonymous_publication_hour_is_pageable_without_write_seconds(env, monkeypatch):
    con, ids, _ = world(env, monkeypatch)
    con.execute("UPDATE fchan_posts SET anon = 1, nick_a = 0, nick_n = 0, posted_at = NULL WHERE id = 1")
    hour = T - T % 3600
    con.executemany("""INSERT INTO fchan_replies (post_id, body, status, tg_msg, created_at)
        VALUES (1, 'A previously published reply', 'live', ?, ?)""",
        [(800, hour - 1)] + [(900 + i, hour + i + 1) for i in range(101)])
    v = logic.Viewer(ids[1], "user", True)
    assert logic.fchannel.feed_cards(con, v, [1])[0]["at"] == hour
    page = logic.fchannel.thread(con, v, 1)
    assert len(page) == 101 and {r["at"] for r in page} == {hour}
    assert [r["at"] for r in logic.fchannel.thread(con, v, 1, before=hour)] == [hour - 3600]


@pytest.mark.parametrize("succeeded", [False, True])
def test_erasing_an_anonymous_account_during_telegram_publication(env, monkeypatch, succeeded):
    con, ids, clock = world(env, monkeypatch)
    forum = logic.fchannel
    con.execute("UPDATE fchan_posts SET anon = 1, tg_msg = 0, posted_at = NULL WHERE id = 1")
    rid = masked_comment(con, 1, ids[0], T, msg=0)
    logic.account.delete_me(con, logic.Viewer(ids[0], "user", True))
    if succeeded:
        forum.sent(con, 1, 40)
        forum.reply_sent(con, rid, 900, published_at=clock[0])
        assert con.execute("SELECT tg_msg FROM fchan_posts WHERE id = 1").fetchone()[0] == 40
        assert con.execute("SELECT tg_msg FROM fchan_replies WHERE id = ?", (rid,)).fetchone()[0] == 900
    else:
        forum.reply_unsend(con, rid)
        forum.unsend(con, 1)
        assert not con.execute("SELECT 1 FROM fchan_posts WHERE id = 1").fetchone()
        assert not con.execute("SELECT 1 FROM fchan_replies WHERE id = ?", (rid,)).fetchone()


def test_erasing_an_unsent_masked_reply_does_not_reopen_the_answer_guarantee(env, monkeypatch):
    from kbtu.logic import fchannel_plus as plus

    con, ids, _ = world(env, monkeypatch)
    con.execute("UPDATE fchan_posts SET answer_guarantee = 1, posted_at = ? WHERE id = 1", (T - plus.WAIT,))
    rid = masked_comment(con, 1, ids[1], T, msg=None)
    assert plus.claim(con) is None
    logic.account.delete_me(con, logic.Viewer(ids[1], "user", True))
    assert not con.execute("SELECT 1 FROM fchan_replies WHERE id = ?", (rid,)).fetchone()
    assert plus.claim(con) is None
