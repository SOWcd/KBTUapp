"""Small, optional invitations to answer: bounded audience, caps, final send gates and no duplicate attempts."""
import asyncio
import dataclasses
import json

import httpx
import pytest

from kbtu import db, outbox, texts
from kbtu.logic import core, fchannel_answers as answers, fchannel_hot, notifications
from test_core import env, login, set_clock  # noqa: F401
from test_forum_hot import T, comment

REAL_QUIET = outbox.QUIET


@pytest.fixture
def world(env, monkeypatch):
    client, cfg = env
    con = db.connect(cfg.db_path)
    ids = [login(client, i, f"s{i}")["id"] for i in range(1, 12)]
    t = [T]
    set_clock(monkeypatch, lambda: t[0])
    monkeypatch.setattr(outbox, "now", lambda: t[0])
    monkeypatch.setattr(outbox, "QUIET", REAL_QUIET)
    con.execute("UPDATE users SET can_dm = 1, seen_at = ?", (T,))
    con.execute("DELETE FROM bot_outbox")
    for pid in (1, 2, 3, 4, 90):
        con.execute("""INSERT INTO fchan_posts (id, user_id, body, anon, status, tg_msg, created_at, posted_at)
            VALUES (?, ?, 'Can someone explain this?', 1, 'live', ?, ?, ?)""", (pid, ids[0], pid + 100, T - answers.WAIT, T - answers.WAIT))
        con.execute("INSERT INTO meta (key, value) VALUES (?, ?)", (f"fchcopy:{pid + 100}", "0"))
    for uid in ids[1:]:
        comment(con, 90, uid, T - 100)
    yield con, ids, t, dataclasses.replace(cfg, enable_forum=True, forum_channel=-100, tgc_chat=-200)
    con.close()


def queued(con):
    return list(con.execute("SELECT * FROM bot_outbox WHERE kind = ? ORDER BY id", (answers.KIND,)))


def first(con):
    return next(m for m in outbox._due(con) if m["kind"] == answers.KIND)


def start(con):
    answers.set_enabled(con, True)
    answers.round_due(con)


@pytest.mark.parametrize("age, expected", [(2 * 3600 - 1, 0), (2 * 3600, 6)])
def test_plain_invitations_start_at_two_hours(world, age, expected):
    con, _, _, _ = world
    con.execute("UPDATE fchan_posts SET posted_at = ? WHERE id != 90", (T - age,))
    start(con)
    assert len(queued(con)) == expected
    assert answers.WAIT == 2 * 3600 and answers.PLUS_WAIT == 3 * 3600


def test_default_off_and_kill_switch_cancel_pending_even_after_reenable(world):
    con, _, _, _ = world
    answers.round_due(con)
    assert not queued(con)
    start(con)
    m = first(con)
    assert outbox._render(con, m)
    answers.set_enabled(con, False)
    assert outbox._render(con, m) is None
    assert not outbox._invite_attempt(con, m)
    answers.set_enabled(con, True)
    assert not outbox._invite_attempt(con, m)
    assert all(r["error"] == "disabled" for r in queued(con))


def test_a_plain_invitation_keeps_its_rules_when_plus_is_on(world):
    """FORUM_PLUS on with the plain switch on too: an invitation queued without `plus` is still judged by the plain rules."""
    con, _, _, _ = world
    start(con)
    m = first(con)
    assert answers.render(con, m, plus=True) == answers.render(con, m) is not None


def test_three_per_post_six_per_day_one_per_person_and_restart(world):
    con, ids, t, cfg = world
    start(con)
    rs = queued(con)
    assert len(rs) == answers.DAILY == 6
    assert len({r["user_id"] for r in rs}) == 6 and ids[0] not in {r["user_id"] for r in rs}
    assert [r["ref"] for r in rs] == ["fa:1"] * 3 + ["fa:2"] * 3
    # A new connection (another worker or restart) cannot refresh either budget.
    other = db.connect(cfg.db_path)
    try:
        t[0] += 300
        answers.round_due(other)
    finally:
        other.close()
    assert len(queued(con)) == 6
    t[0] = T + 86401
    answers.round_due(con)
    rs = queued(con)
    assert len(rs) == 12
    assert sum(r["ref"] == "fa:1" for r in rs) == 3
    assert sum(r["ref"] == "fa:2" for r in rs) == 3


def test_invitations_that_reached_nobody_free_their_places(world):
    con, _, t, _ = world
    start(con)
    con.execute("UPDATE bot_outbox SET error = 'gone', payload = json_set(payload, '$.notice_at', ?)", (T,))
    assert answers.delivery_room(con, 0)
    t[0] += 300
    answers.round_due(con)
    fresh = [r for r in queued(con) if r["error"] is None]
    assert fresh and len({(r["user_id"], r["ref"]) for r in queued(con)}) == len(queued(con))  # nobody twice for one question


@pytest.mark.parametrize("kind", ["fch_hot", "fch_reactions", "penpal_invite"])
def test_shared_allowance_in_both_directions(world, kind):
    con, ids, _, _ = world
    con.execute("INSERT INTO bot_outbox (user_id, kind, ref, send_after, sent_at) VALUES (?, ?, 'old', ?, ?)",
                (ids[1], kind, T - 100, T - 100))
    start(con)
    assert ids[1] not in {r["user_id"] for r in queued(con)}
    m = first(con)
    assert outbox._take(con, m, True)
    other = {"id": m["id"] + 100, "user_id": m["user_id"], "kind": kind, "ref": "fr:0"}
    assert outbox._hold(con, other, T) == T + 86400
    assert con.execute(f"SELECT {fchannel_hot._CAPPED} FROM users u WHERE u.id = ?", (T - 86400, m["user_id"])).fetchone()[0]


def test_delivery_reservations_serialize_and_recheck_daily_cap_at_send_slot(world):
    con, _, t, cfg = world
    start(con)
    m = first(con)
    assert outbox._take(con, m, True)
    con.execute("INSERT INTO bot_outbox (user_id, kind, ref, send_after) VALUES (?, 'fch_hot', 'fh:90', ?)", (m["user_id"], T))
    other = next(r for r in outbox._due(con) if r["kind"] == "fch_hot")
    second = db.connect(cfg.db_path)
    try:
        assert outbox._take(second, other, True) is None
        assert second.execute("SELECT send_after FROM bot_outbox WHERE id = ?", (other["id"],)).fetchone()[0] == T + 86400
    finally:
        second.close()
    # A competing notice that reached the person while this one waited also blocks the final send slot.
    con.execute("UPDATE bot_outbox SET sent_at = ? WHERE id = ?", (T, other["id"]))
    assert not outbox._invite_attempt(con, m)
    t[0] += 86400
    due = next(r for r in outbox._due(con) if r["id"] == m["id"])
    assert outbox._take(con, due, True)
    assert outbox._invite_attempt(con, due)


@pytest.mark.parametrize("change", [
    "UPDATE users SET n_forum_hot = 0 WHERE id = ?",
    "UPDATE users SET can_dm = 0 WHERE id = ?",
    "UPDATE users SET banned_at = 1 WHERE id = ?",
    "UPDATE users SET delete_at = 1 WHERE id = ?",
    "UPDATE users SET seen_at = 1 WHERE id = ?",
    "UPDATE users SET tg_id = 888 WHERE id = ?",
    "UPDATE students SET manual = 1 WHERE user_id = ?",
    "DELETE FROM students WHERE user_id = ?",
])
def test_preference_and_identity_rechecked_at_delivery(world, change):
    con, _, _, _ = world
    start(con)
    m = first(con)
    assert outbox._take(con, m, True)
    con.execute(change, (m["user_id"],))
    assert outbox._render(con, m) is None
    assert not outbox._invite_attempt(con, m)


def test_muted_students_not_queued_and_shared_mute_button(world):
    con, ids, _, _ = world
    for uid in ids[1:4]:
        notifications.set_preference(con, uid, "nForumHot", False)
    start(con)
    assert not ({r["user_id"] for r in queued(con)} & set(ids[:4]))
    assert notifications.CATEGORY_OF[answers.KIND] == "nForumHot"


@pytest.mark.parametrize("change", [
    "UPDATE fchan_posts SET comments = 2 WHERE id = 1",
    "UPDATE fchan_posts SET status = 'hidden' WHERE id = 1",
    "UPDATE fchan_posts SET tg_msg = NULL WHERE id = 1",
    "UPDATE fchan_posts SET help_until = 1 WHERE id = 1",
    "UPDATE fchan_posts SET body = 'Thanks everyone' WHERE id = 1",
    "DELETE FROM meta WHERE key = 'fchcopy:101'",
    "INSERT INTO fchan_replies (id, post_id, body, status, created_at) VALUES (10, 1, 'Checking this answer', 'held', 1)",
    "INSERT INTO fchan_replies (id, post_id, body, status, created_at) VALUES (10, 1, 'Sending this answer', 'live', 1)",
])
def test_answered_removed_or_changed_questions_drop_before_sending(world, change):
    con, _, _, _ = world
    start(con)
    m = first(con)
    assert m["ref"] == "fa:1" and outbox._take(con, m, True)
    con.execute(change)
    assert outbox._render(con, m) is None
    assert not outbox._invite_attempt(con, m)


def test_real_comment_rows_block_even_with_stale_count(world):
    con, ids, _, _ = world
    comment(con, 1, ids[2], T)
    comment(con, 1, ids[3], T)
    start(con)
    assert all(r["ref"] != "fa:1" for r in queued(con))


def test_no_invitation_without_discussion_copy(world):
    con, _, _, _ = world
    con.execute("DELETE FROM meta WHERE key LIKE 'fchcopy:%'")
    start(con)
    assert not queued(con)


def test_second_reply_after_queue_cancels_invitation(world):
    con, ids, _, _ = world
    start(con)
    m = first(con)
    assert outbox._take(con, m, True)
    comment(con, 1, ids[2], T)
    assert answers.render(con, m)
    comment(con, 1, ids[3], T)
    assert not outbox._invite_attempt(con, m)


def test_wait_age_poll_and_expired_help_gates(world):
    con, _, _, _ = world
    con.execute("UPDATE fchan_posts SET posted_at = ? WHERE id = 1", (T - answers.WAIT + 1,))
    con.execute("UPDATE fchan_posts SET posted_at = ? WHERE id = 2", (T - answers.AGE,))
    con.execute("INSERT INTO fchan_polls (post_id, options, days) VALUES (3, '[\"Yes\",\"No\"]', 1)")
    con.execute("UPDATE fchan_posts SET help_until = ? WHERE id = 4", (T,))
    start(con)
    assert not queued(con)


def test_only_public_participants_same_topic_not_school_or_masked_history(world):
    con, ids, _, _ = world
    con.execute("DELETE FROM fchan_comments")
    comment(con, 90, ids[1], T - 100)
    con.execute("UPDATE fchan_posts SET topic = 'advice' WHERE id = 90")
    con.execute("UPDATE fchan_posts SET topic = 'advice' WHERE id = 1")
    # An anonymous app comment cannot make someone a candidate, even on the right topic.
    con.execute("INSERT INTO fchan_replies (id, post_id, body, status, tg_msg, created_at) VALUES (20, 90, 'A masked answer', 'live', 888, ?)", (T - 50,))
    con.execute("INSERT INTO fchan_signed (reply_id, user_id, anon, nick_a, nick_n) VALUES (20, ?, 1, 0, 0)", (ids[2],))
    con.execute("INSERT INTO fchan_replies (id, post_id, body, status, tg_msg, created_at) VALUES (21, 90, 'A signed answer', 'live', 889, ?)", (T - 50,))
    con.execute("INSERT INTO fchan_signed (reply_id, user_id, anon) VALUES (21, ?, 0)", (ids[3],))
    start(con)
    assert [(r["ref"], r["user_id"]) for r in queued(con)] == [("fa:1", ids[3]), ("fa:1", ids[1])]
    m = first(con)
    for lang in ("ru", "kk", "en"):
        text, button, dest = outbox._render(con, dict(m) | {"lang": lang})
        assert (text, button) == texts.bot_message(lang, answers.KIND)
        assert dest == "fp_1" and "explain" not in text and "s1" not in text
    assert m["payload"] == "{}"


def test_quiet_hours_broadcast_cooldown_and_global_delivery_cap(world):
    con, _, t, _ = world
    t[0] = core.day_start(T) + 23 * 3600
    start(con)
    assert not queued(con)
    t[0] = T
    answers.round_due(con)
    m = first(con)
    con.execute("INSERT INTO bot_outbox (user_id, kind, ref, sent_at, send_after) VALUES (?, 'app_broadcast', 'old', ?, ?)",
                (m["user_id"], T - 100, T - 100))
    assert outbox._take(con, m, True) is None
    assert con.execute("SELECT send_after FROM bot_outbox WHERE id = ?", (m["id"],)).fetchone()[0] == T - 100 + outbox.AFTER_BROADCAST
    con.execute("DELETE FROM bot_outbox WHERE kind = 'app_broadcast'")
    con.execute("UPDATE bot_outbox SET send_after = ? WHERE id = ?", (T, m["id"]))
    # Delayed invitations still count their actual delivery reservations, not their original queue date.
    for i in range(answers.DAILY):
        con.execute("INSERT INTO bot_outbox (user_id, kind, ref, send_after, payload) VALUES (?, ?, ?, ?, ?)",
                    (m["user_id"], answers.KIND, f"old:{i}", T - 90000, json.dumps({"notice_at": T - 100})))
    assert not answers.delivery_room(con, m["id"])
    assert not outbox._invite_attempt(con, m)


@pytest.mark.parametrize("failure", [False, True])
def test_transport_at_most_once_and_off_button(world, failure):
    con, _, t, cfg = world
    start(con)
    m = first(con)
    sent = []

    async def telegram(request):
        body = json.loads(request.content)
        sent.append(body)
        assert con.execute("SELECT error FROM bot_outbox WHERE id = ?", (m["id"],)).fetchone()[0] == "attempted"
        if failure:
            raise httpx.ReadTimeout("lost response", request=request)
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})

    async def batch():
        async with httpx.AsyncClient(transport=httpx.MockTransport(telegram)) as http:
            await outbox._batch(cfg, http, con, [m])

    asyncio.run(batch())
    assert len(sent) == 1
    keys = sent[0]["reply_markup"]["inline_keyboard"]
    assert keys[0][0]["url"].endswith("?startapp=fp_1") and len(keys) == 2
    t[0] += 86400
    asyncio.run(batch())
    assert len(sent) == 1


def test_forum_off_and_missing_channel_block_queued_messages(world):
    con, _, _, _ = world
    start(con)
    m = first(con)
    assert outbox._take(con, m, True, enabled=False) is None
    assert con.execute("SELECT error FROM bot_outbox WHERE id = ?", (m["id"],)).fetchone()[0] == "gone"
    m = first(con)
    assert outbox._take(con, m, False) is None


def test_templates_are_short_and_open_with_an_emoji():
    for lang in ("ru", "kk", "en"):
        text, button = texts.bot_message(lang, answers.KIND)
        assert text.startswith("\U0001f4ac") and text.count("\n") <= 1 and button
