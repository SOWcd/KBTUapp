"""Private answers, anonymity, shared invitation limits and the durable answer guarantee. No live AI or Telegram."""
import asyncio
import dataclasses
import json

import pytest
from fastapi.testclient import TestClient

from kbtu import ai, app, db, llm, outbox, texts
from kbtu.logic import core, daily, fchannel, fchannel_answers as answers, fchannel_plus as plus
from test_core import delete_now, env, login, set_clock, tma  # noqa: F401
from test_forum_hot import T, comment


@pytest.fixture
def world(env, monkeypatch):
    _, cfg = env
    cfg = dataclasses.replace(cfg, forum_channel=-100444, tgc_chat=-100777, forum_plus=True)
    client = TestClient(app.create(cfg))
    client.app.state.policy = "1"
    ids = [login(client, i, f"sample{i}")["id"] for i in range(1, 10)]
    con = db.connect(cfg.db_path)
    clock = [T]
    set_clock(monkeypatch, lambda: clock[0])
    monkeypatch.setattr(outbox, "now", lambda: clock[0])
    con.execute("UPDATE users SET can_dm = 1, seen_at = ?", (T,))
    con.execute("DELETE FROM bot_outbox")
    for pid in (1, 90):
        con.execute("""INSERT INTO fchan_posts (id, user_id, body, anon, nick_a, nick_n, status, tg_msg, created_at, posted_at, topic, answer_guarantee)
            VALUES (?, ?, 'How can I prepare for the next class?', 1, 0, 0, 'live', ?, ?, ?, 'advice', 1)""", (pid, ids[0], pid + 100, T, T))
        con.execute("INSERT INTO meta (key, value) VALUES (?, ?)", (f"fchcopy:{pid + 100}", str(pid + 1000)))
    for uid in ids[1:]:
        comment(con, 90, uid, T - 100)
    yield client, cfg, con, ids, clock
    con.close()


def send(client, uid=2, anon=True, pid=1, consent="fpa1"):
    return client.post(f"/api/forum-posts/{pid}/private", headers=tma(uid),
                       json={"body": "Start with the worked examples from your last class", "anon": anon, "consent": consent})


def thread(client, uid):
    result = client.get("/api/forum-posts/1/thread", headers=tma(uid))
    assert result.status_code == 200
    assert "no-store" in result.headers["cache-control"]
    return result.json()


def test_private_visibility_author_writer_only_even_for_staff_and_founder(world):
    client, _, con, ids, _ = world
    con.execute("UPDATE users SET role = 'admin', is_founder = 1 WHERE id = ?", (ids[3],))
    assert send(client, consent=None).status_code == 403
    result = send(client)
    assert result.status_code == 200 and result.json()["state"] == "sent"
    assert "no-store" in result.headers["cache-control"]
    for uid in (1, 2):
        visible = thread(client, uid)
        assert len(visible) == 1 and visible[0]["private"]
        assert visible[0]["person"] is None and visible[0]["name"] is None and visible[0]["anon"]
        assert "user_id" not in visible[0] and "who" not in visible[0]
        assert visible[0]["mine"] is (uid == 2)
    assert thread(client, 3) == thread(client, 4) == []
    post = client.get("/api/forum-posts/feed/post/1", headers=tma(3)).json()
    assert post["comments"] == 0 and not post["faces"]
    assert not fchannel.replies_to_send(con)
    queue = client.get("/api/forum-posts/mod", headers=tma(4)).json()
    assert result.json()["body"] not in json.dumps(queue)
    notes = list(con.execute("SELECT * FROM bot_outbox WHERE kind = 'fch_comments'"))
    assert len(notes) == 1 and notes[0]["user_id"] == ids[0] and notes[0]["payload"] == "{}"


def test_mixed_named_and_anonymous_same_writer_never_attaches_identity_to_mask(world):
    client, _, _, _, clock = world
    assert send(client, anon=False).status_code == 200
    clock[0] += 10
    assert send(client, anon=True).status_code == 200
    for uid in (1, 2):
        named, masked = thread(client, uid)
        assert named["person"] and named["name"]
        assert masked["person"] is None and masked["name"] is None and masked["nick"]


def test_masks_are_distinct_stable_and_separate_from_public_thread_mask(world):
    client, _, con, ids, clock = world
    assert send(client, 2).status_code == 200
    assert send(client, 3).status_code == 200
    first, second = thread(client, 2)[0], thread(client, 3)[0]
    assert first["nick"] != second["nick"] and first["nick"] != [0, 0] and second["nick"] != [0, 0]
    p = core.one(con, "SELECT * FROM fchan_posts WHERE id = 1")
    assert list(fchannel._comment_nick(con, p, ids[1])) != first["nick"]
    clock[0] += 10
    assert send(client, 2).status_code == 200
    assert thread(client, 1)[-1]["nick"] == first["nick"]


def test_only_writer_can_delete_private_answer_and_it_never_becomes_public(world):
    client, _, con, _, _ = world
    rid = send(client).json()["id"]
    for uid in (1, 3):
        assert client.delete(f"/api/forum-posts/private/{rid}", headers=tma(uid)).status_code == 404
    assert client.delete(f"/api/forum-posts/private/{rid}", headers=tma(2)).status_code == 204
    assert thread(client, 1) == thread(client, 2) == []
    assert con.execute("SELECT body, deleted FROM fchan_private WHERE id = ?", (rid,)).fetchone()[:] == ("", 1)
    assert send(client).status_code == 200  # no pace (owner, Dec 23)


@pytest.mark.parametrize("uid", [1, 2])
def test_either_account_deletion_erases_private_words(world, uid):
    client, cfg, con, _, clock = world
    assert send(client).status_code == 200
    delete_now(client, cfg, tma(uid))
    if uid == 1:  # an anonymous post's: in the night's sweep, never at the deletion's moment (its writer would see it)
        assert con.execute("SELECT COUNT(*) FROM fchan_private").fetchone()[0] == 1
        assert send(client).status_code == 200    # the same answer as ever, and nothing delivered
        assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'fch_comments'").fetchone()
        clock[0] = core.day_start(T) + 86400 + 1800
        daily.stats_day(con)
    assert not con.execute("SELECT 1 FROM fchan_private").fetchone()


def test_an_anonymous_authors_leaving_changes_nothing_for_the_others(world):
    """Anonymity hardening: a private answer to an anonymous post whose author is leaving gets the same answer as
    ever and stays the writer's; its author is delivered nothing, and the post stays open to the fallback."""
    from kbtu.logic.account.deletion import DELETE_WAIT
    client, _, con, ids, clock = world
    assert send(client).status_code == 200                  # before the author asked to leave
    con.execute("DELETE FROM bot_outbox")
    clock[0] += 60
    con.execute("UPDATE users SET delete_at = ? WHERE id = ?", (clock[0] + DELETE_WAIT, ids[0]))
    r = send(client, uid=3)
    assert r.status_code == 200 and r.json()["state"] == "sent"
    assert [c["private"] for c in thread(client, 3)] == [True]
    assert [c["mine"] for c in thread(client, 1)] == [False]     # the one from before alone
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'fch_comments'").fetchone()
    assert client.post("/api/me/keep", headers=tma(1)).status_code == 200      # staying after all: both, and a notice
    assert len(thread(client, 1)) == 2
    assert [r[0] for r in con.execute("SELECT user_id FROM bot_outbox WHERE kind = 'fch_comments'")] == [ids[0]]
    con.execute("""INSERT INTO fchan_posts (id, user_id, body, anon, status, tg_msg, created_at, posted_at, answer_guarantee)
        VALUES (3, ?, 'Where is the library?', 1, 'live', 103, ?, ?, 1)""", (ids[0], T, T))
    clock[0] = T + plus.WAIT
    assert plus.claim(con)["id"] == 3           # another one, unanswered: the fallback as for anyone's
    con.execute("UPDATE fchan_posts SET anon = 0 WHERE id = 90")
    con.execute("UPDATE users SET delete_at = ? WHERE id = ?", (clock[0] + DELETE_WAIT, ids[0]))
    assert send(client, pid=90).status_code == 404   # a signed post as before: its author is known to be leaving


def test_post_deletion_hides_private_answer_immediately(world):
    client, _, con, _, _ = world
    assert send(client).status_code == 200
    assert client.delete("/api/forum-posts/1", headers=tma(1)).status_code == 204
    assert client.get("/api/forum-posts/1/thread", headers=tma(2)).status_code == 404
    assert con.execute("SELECT body, deleted FROM fchan_private").fetchone()[:] == ("", 1)
    con.execute("DELETE FROM fchan_posts WHERE id = 1")
    assert not con.execute("SELECT 1 FROM fchan_private").fetchone()


def test_flag_default_off_and_off_api_cannot_write_or_read_private_rows(world):
    client, cfg, con, _, clock = world
    assert send(client).status_code == 200
    off = TestClient(app.create(dataclasses.replace(cfg, forum_plus=False)))
    off.app.state.policy = "1"
    assert "forumPlus" not in off.get("/api/me", headers=tma(2)).json()
    assert send(off).status_code == 404
    assert thread(off, 1) == []
    assert off.put("/api/forum-posts/1/sensitive", headers=tma(1), json={"sensitive": True}).status_code == 404
    con.execute("DELETE FROM fchan_private")
    clock[0] = T + plus.WAIT
    asyncio.run(plus.tick(dataclasses.replace(cfg, forum_plus=False), None, con))
    assert not con.execute("SELECT 1 FROM fchan_guarantee").fetchone()
    from kbtu.config import Config
    assert Config.__dataclass_fields__["forum_plus"].default is False


@pytest.mark.parametrize("age, expected", [(3 * 3600 - 1, 0), (3 * 3600, 5)])
def test_three_hour_invitation_boundary_and_five_recipient_cap(world, age, expected):
    _, _, con, ids, clock = world
    clock[0] = T + age
    assert not answers.enabled(con)  # FORUM_PLUS is the only flag needed
    answers.round_due(con, plus=True)
    notes = list(con.execute("SELECT * FROM bot_outbox WHERE kind = 'fch_answer'"))
    assert len(notes) == expected
    assert len({n["user_id"] for n in notes}) == expected and ids[0] not in {n["user_id"] for n in notes}
    assert all(n["ref"] == "fa:1" for n in notes)
    clock[0] += 300
    answers.round_due(con, plus=True)
    assert con.execute("SELECT COUNT(*) FROM bot_outbox WHERE kind = 'fch_answer'").fetchone()[0] <= 5


def test_existing_daily_budget_and_helper_preferences_are_reused(world):
    _, _, con, ids, clock = world
    clock[0] = T + 3 * 3600
    con.execute("UPDATE users SET n_forum_hot = 0 WHERE id = ?", (ids[1],))
    con.execute("INSERT INTO bot_outbox (user_id, kind, ref, send_after) VALUES (?, 'penpal_invite', 'old', ?)", (ids[2], clock[0] - 1))
    for i in range(5):
        con.execute("INSERT INTO bot_outbox (user_id, kind, ref, send_after) VALUES (?, 'fch_answer', ?, ?)", (ids[0], f"old:{i}", clock[0] - 1))
    answers.round_due(con, plus=True)
    notes = list(con.execute("SELECT * FROM bot_outbox WHERE kind = 'fch_answer' AND ref = 'fa:1'"))
    assert len(notes) == 1 and notes[0]["user_id"] not in ids[:3]
    assert con.execute("SELECT COUNT(*) FROM bot_outbox WHERE kind = 'fch_answer'").fetchone()[0] == answers.DAILY


def test_guarantee_does_not_backfill_posts_from_before_rollout(world):
    client, _, con, _, clock = world
    con.execute("UPDATE fchan_posts SET answer_guarantee = 0")
    clock[0] = T + answers.PLUS_WAIT
    answers.round_due(con, plus=True)
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'fch_answer'").fetchone()
    clock[0] = T + plus.WAIT
    assert plus.claim(con) is None
    assert send(client).status_code == 200


def test_private_history_never_selects_helpers_and_private_answer_stops_guarantee(world):
    client, _, con, _, clock = world
    con.execute("DELETE FROM fchan_comments")
    assert send(client, pid=90, anon=False).status_code == 200
    clock[0] = T + 3 * 3600
    answers.round_due(con, plus=True)
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'fch_answer'").fetchone()
    assert send(client).status_code == 200
    clock[0] = T + plus.WAIT
    assert plus.claim(con) is None


def test_sensitive_is_author_only_and_cancels_already_queued_invites(world):
    client, _, con, _, clock = world
    clock[0] = T + 3 * 3600
    answers.round_due(con, plus=True)
    message = next(m for m in outbox._due(con) if m["kind"] == 'fch_answer')
    assert outbox._take(con, message, True, plus=True)
    assert outbox._render(con, message, False) is None  # queued trial cannot escape a disabled flag
    assert client.put("/api/forum-posts/1/sensitive", headers=tma(2), json={"sensitive": True}).status_code == 404
    assert client.put("/api/forum-posts/1/sensitive", headers=tma(1), json={"sensitive": True}).status_code == 204
    assert outbox._render(con, message, True) is None
    assert not outbox._invite_attempt(con, message, True)
    assert client.get("/api/forum-posts/feed/post/1", headers=tma(1)).json()["sensitive"] is True
    assert 'sensitive' not in client.get("/api/forum-posts/feed/post/1", headers=tma(2)).json()
    for uid in (1, 2):  # the row asks nobody to answer, and looks the same to its author
        assert client.get("/api/forum-posts/feed/post/1", headers=tma(uid)).json()["quiet"] is True
    clock[0] = T + plus.WAIT
    assert plus.claim(con) is None


@pytest.mark.parametrize("field, value", [("sensitive", 1), ("topic", "psych"), ("topic", "sensitive")])
def test_sensitive_or_psych_never_gets_either_step(world, field, value):
    _, _, con, _, clock = world
    con.execute(f"UPDATE fchan_posts SET {field} = ? WHERE id = 1", (value,))
    clock[0] = T + answers.PLUS_WAIT
    answers.round_due(con, plus=True)
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'fch_answer'").fetchone()
    clock[0] = T + plus.WAIT
    assert plus.claim(con) is None


def test_six_hour_boundary_race_and_one_answer_even_after_restart(world):
    client, cfg, con, _, clock = world
    clock[0] = T + plus.WAIT - 1
    assert plus.claim(con) is None
    clock[0] += 1
    claim = plus.claim(con)
    assert claim and claim['id'] == 1
    second = db.connect(cfg.db_path)
    try:
        assert plus.claim(second) is None
        assert plus.finish(second, claim, 'Start by reviewing the worked examples in the course materials.')
        assert not plus.finish(con, claim, 'A duplicate answer must never appear.')
        clock[0] += 86400
        assert plus.claim(second) is None
    finally:
        second.close()
    visible = thread(client, 3)
    assert len(visible) == 1 and visible[0]['assistant'] and visible[0]['person'] is None
    assert not fchannel.replies_to_send(con)  # generated text also stays in the app


@pytest.mark.parametrize('change', ['private', 'public', 'sensitive', 'edit', 'gone'])
def test_recheck_after_generation_discards_answer_if_post_changed(world, change):
    client, _, con, ids, clock = world
    clock[0] = T + plus.WAIT
    claim = plus.claim(con)
    if change == 'private':
        assert send(client).status_code == 200
    elif change == 'public':
        comment(con, 1, ids[1], clock[0])
    elif change == 'sensitive':
        assert client.put('/api/forum-posts/1/sensitive', headers=tma(1), json={'sensitive': True}).status_code == 204
    else:
        con.execute("UPDATE fchan_posts SET body = 'Changed question' WHERE id = 1" if change == 'edit' else "UPDATE fchan_posts SET status = 'gone' WHERE id = 1")
    assert not plus.finish(con, claim, 'This answer is no longer relevant.')
    assert con.execute('SELECT body FROM fchan_guarantee WHERE post_id = 1').fetchone()[0] is None


def test_expired_lease_recovers_once_and_discards_the_late_result(world):
    _, _, con, _, clock = world
    clock[0] = T + plus.WAIT
    first = plus.claim(con)
    clock[0] += plus.LEASE
    second = plus.claim(con)
    assert second and second['lease'] != first['lease']
    assert not plus.finish(con, first, 'The original worker finished too late.')
    assert plus.finish(con, second, 'Check the course materials for a worked example.')


@pytest.mark.parametrize('result', ['accepted', 'provider_error', 'person', 'skip'])
def test_worker_checks_ai_output_and_falls_back_in_the_posts_language(world, monkeypatch, result):
    client, cfg, con, _, clock = world
    clock[0] = T + plus.WAIT
    seen = []
    draft = 'Start with the reading list and review the worked examples from your last class.'

    async def chat(_cfg, _http, messages, **kwargs):
        seen.append(messages)
        assert kwargs['log_response'] is False and kwargs['only'] == ('munitoeu',)
        assert messages[-1] == {'role': 'user', 'content': 'How can I prepare for the next class?'}
        if result == 'provider_error':
            raise llm.Busy()
        return ('SKIP' if result == 'skip' else draft), 'test'

    async def screen(_cfg, _http, text, **kwargs):
        assert text == draft and kwargs['only'] == ai.EU_ONLY
        return 'person' if result == 'person' else 'ok'

    monkeypatch.setattr(llm, 'chat', chat)
    monkeypatch.setattr(ai, 'screen_reply', screen)
    asyncio.run(plus.tick(cfg, None, con))
    asyncio.run(plus.tick(cfg, None, con))
    assert len(seen) == 1
    visible = thread(client, 3)
    if result == 'skip':
        assert visible == []
    else:
        answer, = visible
        assert answer['assistant']
        assert answer['body'] == (draft if result == 'accepted' else texts.FORUM_PLUS_FALLBACK['en'])


def test_distress_rows_do_not_starve_newer_questions(world, monkeypatch):
    _, _, con, ids, clock = world
    from kbtu.logic import assistant
    monkeypatch.setattr(assistant, 'distress', lambda body: body == 'Skip sensitive content')
    for pid in range(100, 120):
        con.execute("""INSERT INTO fchan_posts (id, user_id, body, anon, status, tg_msg, created_at, posted_at, answer_guarantee)
            VALUES (?, ?, 'Skip sensitive content', 1, 'live', ?, ?, ?, 1)""", (pid, ids[0], pid + 1000, T - 1, T - 1))
        con.execute("INSERT INTO meta (key, value) VALUES (?, ?)", (f'fchcopy:{pid + 1000}', str(pid + 2000)))
    clock[0] = T + plus.WAIT
    assert plus.claim(con) is None
    assert plus.claim(con)['id'] == 1


def test_a_blocked_persons_answers_go_nowhere_and_tell_nothing(world):
    client, _, con, ids, clock = world
    assert send(client, 2).status_code == 200 and send(client, 3, anon=False).status_code == 200
    con.execute("DELETE FROM bot_outbox")
    for uid in (ids[1], ids[2]):
        con.execute("INSERT INTO blocks (user_id, blocked_id, created_at) VALUES (?, ?, ?)", (ids[0], uid, T + 10))
    clock[0] = T + 20
    late = send(client, 2, anon=False)
    assert late.status_code == 200 and late.json()["state"] == "sent"  # a refusal would tell whose anonymous post it is
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'fch_comments'").fetchone()
    clock[0] = T + 30
    author = [r["id"] for r in thread(client, 1) if r.get("private")]
    # the anonymous one stays, before a block or after it (going with the block, it would name its writer); no signed one shows
    assert len(author) == 1 and late.json()["id"] in [r["id"] for r in thread(client, 2) if r.get("private")]
    masked = send(client, 2).json()["id"]
    assert con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'fch_comments'").fetchone()
    clock[0] = T + 40
    assert masked in [r["id"] for r in thread(client, 1) if r.get("private")]


def test_private_answers_have_a_cap(world):
    client, *_ = world
    assert [send(client, 2).status_code for _ in range(11)] == [200] * 10 + [429]
