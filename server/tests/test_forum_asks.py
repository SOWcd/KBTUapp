"""Requests reach readers by public facts alone; queued invitations stop after two comments from others."""
import asyncio
import json

import httpx
import pytest

from kbtu import db, outbox, push, texts
from kbtu.logic import fchannel_answers as A, fchannel_asks as Q, fchannel_notices as N
from kbtu.texts.channels import FORUM_REQUEST
from helpers import it_club, push_only
from test_core import env  # noqa: F401
from test_forum_answers import world, start, first, queued  # noqa: F401
from test_forum_anonymity import masked
from test_forum_hot import T, comment
from test_forum_notices import smart, post, hot, run, postman_clock  # noqa: F401


# Invented examples: (language, words, intended request, word-list match).
# The misses and quoted/reported imperatives document the short list's limits, not an intent classifier.
SAMPLES = [
    ('ru', '\u041f\u043e\u0441\u043e\u0432\u0435\u0442\u0443\u0439\u0442\u0435 \u043f\u0440\u0435\u043f\u043e\u0434\u0430\u0432\u0430\u0442\u0435\u043b\u044f \u043f\u043e \u043c\u0430\u0442\u0435\u043c\u0430\u0442\u0438\u043a\u0435', True, True),
    ('ru', '\u041f\u041e\u0420\u0415\u041a\u041e\u041c\u0415\u041d\u0414\u0423\u0419\u0422\u0415 \u043a\u043d\u0438\u0433\u0443', True, True),
    ('ru', '\u041f\u043e\u0434\u0441\u043a\u0430\u0436\u0438, \u0433\u0434\u0435 \u0430\u0443\u0434\u0438\u0442\u043e\u0440\u0438\u044f', True, True),
    ('ru', '\u041a\u0442\u043e \u0437\u043d\u0430\u0435\u0442 \u0440\u0430\u0441\u043f\u0438\u0441\u0430\u043d\u0438\u0435', True, True),
    ('ru', '\u041d\u0443\u0436\u043d\u0430 \u043f\u043e\u043c\u043e\u0449\u044c \u0441 \u0437\u0430\u0434\u0430\u0447\u0435\u0439', True, True),
    ('ru', '\u0421\u0434\u0435\u043b\u0430\u0439\u0442\u0435 \u0442\u0438\u0440 \u043b\u0438\u0441\u0442 \u043f\u0440\u0435\u043f\u043e\u0434\u0430\u0432\u0430\u0442\u0435\u043b\u0435\u0439', True, True),
    ('kk', '\u041a\u0435\u04a3\u0435\u0441 \u0431\u0435\u0440\u0456\u04a3\u0456\u0437, \u049b\u0430\u0439 \u043a\u0443\u0440\u0441\u0442\u044b \u0442\u0430\u04a3\u0434\u0430\u0439\u044b\u043d', True, True),
    ('kk', '\u04b0\u0421\u042b\u041d\u042b\u04a2\u042b\u0417 \u0436\u0430\u049b\u0441\u044b \u043a\u0456\u0442\u0430\u043f', True, True),
    ('kk', '\u0410\u0439\u0442\u044b\u04a3\u044b\u0437\u0448\u044b, \u043a\u0456\u0442\u0430\u043f\u0445\u0430\u043d\u0430 \u049b\u0430\u0439\u0434\u0430', True, True),
    ('kk', '\u041a\u0456\u043c \u0431\u0456\u043b\u0435\u0434\u0456 \u043a\u0435\u0441\u0442\u0435\u043d\u0456', True, True),
    ('kk', '\u0411\u0456\u043b\u0435\u0442\u0456\u043d\u0434\u0435\u0440 \u0431\u0430\u0440 \u043c\u0430 \u043e\u0441\u044b \u043f\u04d9\u043d\u0434\u0456', True, True),
    ('kk', '\u041a\u04e9\u043c\u0435\u043a \u043a\u0435\u0440\u0435\u043a \u0435\u0441\u0435\u043f\u043a\u0435', True, True),
    ('en', 'Please advise on electives', True, True),
    ('en', 'RECOMMEND a teacher', True, True),
    ('en', 'Tell me where the library is', True, True),
    ('en', 'Who knows the timetable', True, True),
    ('en', 'I need help with calculus', True, True),
    ('en', 'Make a tier list of courses', True, True),
    ('ru', '\u041f\u0440\u0435\u043f\u043e\u0434\u0430\u0432\u0430\u0442\u0435\u043b\u044c \u043f\u043e\u0441\u043e\u0432\u0435\u0442\u043e\u0432\u0430\u043b \u043a\u043d\u0438\u0433\u0443', False, False),
    ('ru', '\u0420\u0435\u043a\u043e\u043c\u0435\u043d\u0434\u0430\u0446\u0438\u0438 \u0443\u0436\u0435 \u043e\u043f\u0443\u0431\u043b\u0438\u043a\u043e\u0432\u0430\u043d\u044b', False, False),
    ('ru', '\u041f\u043e\u0434\u0441\u043a\u0430\u0437\u043a\u0438 \u043f\u043e\u043c\u043e\u0433\u043b\u0438 \u0440\u0435\u0448\u0438\u0442\u044c \u0437\u0430\u0434\u0430\u0447\u0443', False, False),
    ('kk', '\u041a\u04e9\u043c\u0435\u043a\u0448\u0456\u043b\u0435\u0440 \u0431\u04af\u0433\u0456\u043d \u043a\u0435\u043b\u0434\u0456', False, False),
    ('kk', '\u04b0\u0441\u044b\u043d\u044b\u0441\u0442\u0430\u0440 \u049b\u0430\u0431\u044b\u043b\u0434\u0430\u043d\u0434\u044b', False, False),
    ('kk', '\u041a\u0435\u04a3\u0435\u0441\u0442\u0435\u0440 \u043f\u0430\u0439\u0434\u0430\u043b\u044b \u0431\u043e\u043b\u0434\u044b', False, False),
    ('en', 'The adviser arrived early', False, False),
    ('en', 'The recommended book was useful', False, False),
    ('en', 'The recommender system is ready', False, False),
    ('ru', '\u0418\u0449\u0443 \u043d\u0430\u043f\u0430\u0440\u043d\u0438\u043a\u0430 \u0434\u043b\u044f \u043f\u0440\u043e\u0435\u043a\u0442\u0430', True, False),
    ('ru', '\u0411\u0443\u0434\u0443 \u0431\u043b\u0430\u0433\u043e\u0434\u0430\u0440\u0435\u043d \u0437\u0430 \u0441\u043f\u0438\u0441\u043e\u043a \u043a\u0443\u0440\u0441\u043e\u0432', True, False),
    ('kk', '\u041c\u0430\u0493\u0430\u043d \u0441\u0435\u0440\u0456\u043a\u0442\u0435\u0441 \u049b\u0430\u0436\u0435\u0442', True, False),
    ('kk', '\u041e\u0441\u044b \u043f\u04d9\u043d \u0442\u0443\u0440\u0430\u043b\u044b \u043f\u0456\u043a\u0456\u0440\u043b\u0435\u0440 \u043a\u04af\u0442\u0435\u043c\u0456\u043d', True, False),
    ('en', 'Looking for a study partner', True, False),
    ('en', 'Any tips on electives', True, False),
    ('ru', '\u041d\u0430 \u043f\u043b\u0430\u043a\u0430\u0442\u0435 \u043d\u0430\u043f\u0438\u0441\u0430\u043d\u043e \xab\u043f\u043e\u0434\u0441\u043a\u0430\u0436\u0438\u0442\u0435\xbb', False, True),
    ('kk', '\u0422\u0430\u049b\u0442\u0430\u0434\u0430 \xab\u043a\u04e9\u043c\u0435\u043a \u043a\u0435\u0440\u0435\u043a\xbb \u0434\u0435\u043f \u0436\u0430\u0437\u044b\u043b\u0493\u0430\u043d', False, True),
    ('en', 'I recommend this book to everyone', False, True),
]


@pytest.mark.parametrize("lang, body, intent, expected", SAMPLES)
def test_invented_word_list_sample(lang, body, intent, expected):
    assert bool(FORUM_REQUEST.search(body)) is expected


def focus(con):
    con.execute("DELETE FROM fchan_posts WHERE id IN (2, 3, 4)")
    con.execute("UPDATE fchan_posts SET posted_at = ? WHERE id = 90", (T - 10 * 86400,))
    Q.prepare(con)


def eligible(con):
    answer = con.execute(f"SELECT 1 FROM fchan_posts p WHERE p.id = 1 AND {A._QUESTION}", A._times(T, False)).fetchone()
    pick = next((r for r in con.execute(N._POSTS, {"t": T, "since": T - 21600}) if r["id"] == 1), None)
    return bool(answer), bool(pick and pick["ask"])


@pytest.mark.parametrize("body, expected", [("Recommend a teacher", True), ("The recommended teacher arrived", False)])
def test_both_invitation_paths_use_the_same_request_rule(world, body, expected):
    con, _, _, _ = world
    focus(con)
    con.execute("UPDATE fchan_posts SET body = ? WHERE id = 1", (body,))
    assert eligible(con) == (expected, expected)
    start(con)
    assert bool(queued(con)) is expected


@pytest.mark.parametrize("voice", ["telegram", "signed", "mask", "club", "bare_mask"])
@pytest.mark.parametrize("actor", ["team", "author", "reader"])
def test_only_public_signature_decides_answer_count(world, voice, actor):
    con, ids, _, _ = world
    focus(con)
    con.execute("UPDATE fchan_posts SET anon = 0 WHERE id = 1")
    uid = ids[{"team": 1, "author": 0, "reader": 2}[actor]]
    con.execute("UPDATE users SET is_founder = 1 WHERE id = ?", (ids[1],))
    it_club(con, uid)
    for i in range(2):
        if voice == "telegram":
            comment(con, 1, uid, T)
        else:
            rid = masked(con, 1, uid, T, nick=i, msg=2000 + i)
            if voice == "bare_mask":
                con.execute("DELETE FROM fchan_signed WHERE reply_id = ?", (rid,))
            elif voice in ("signed", "club"):
                con.execute("UPDATE fchan_signed SET anon = 0, org_id = ? WHERE reply_id = ?", (1 if voice == "club" else None, rid))
        con.execute("UPDATE fchan_posts SET comments = comments + 1 WHERE id = 1")
        still = i == 0 or voice in ("telegram", "signed") and actor in ("team", "author")
        assert eligible(con) == (still, still)


def test_anonymous_authors_signed_answer_counts_as_any_readers(world):
    con, ids, _, _ = world
    focus(con)
    comment(con, 1, ids[0], T)
    comment(con, 1, ids[0], T)
    assert eligible(con) == (False, False)


def test_an_authors_own_words_through_the_bot_are_no_answer(world):
    con, ids, _, _ = world
    focus(con)
    for i in range(3):
        rid = masked(con, 1, ids[0], T, nick=i, msg=2000 + i)
        con.execute("DELETE FROM fchan_signed WHERE reply_id = ?", (rid,))
    assert eligible(con) == (True, True)


@pytest.mark.parametrize("topic", ["team", "mc"])
def test_our_own_posts_invite_nobody(world, topic):
    con, _, _, _ = world
    focus(con)
    con.execute("UPDATE fchan_posts SET topic = ? WHERE id = 1", (topic,))
    assert eligible(con) == (False, False)


def test_team_discount_without_a_discussion_copy_for_picks(world):
    con, ids, _, _ = world
    focus(con)
    con.execute("DELETE FROM meta WHERE key = 'fchcopy:101'")
    con.execute("UPDATE users SET role = 'admin' WHERE id = ?", (ids[1],))
    comment(con, 1, ids[1], T)
    comment(con, 1, ids[1], T)
    assert eligible(con) == (False, True)  # answer invitations still need the discussion copy


@pytest.mark.parametrize("change", [
    "UPDATE fchan_posts SET topic = 'psych' WHERE id = 1",
    "UPDATE fchan_posts SET topic = 'sensitive' WHERE id = 1",
    "UPDATE fchan_posts SET sensitive = 1 WHERE id = 1",
    "UPDATE fchan_posts SET body = 'Need help, I want to die' WHERE id = 1",
    "UPDATE fchan_posts SET help_until = 1 WHERE id = 1",
    "INSERT INTO fchan_polls (post_id, options, days) VALUES (1, '[\"A\",\"B\"]', 1)",
    "INSERT INTO fchan_private (post_id, user_id, body, anon, created_at, consent) SELECT 1, user_id, 'Private answer', 1, 1, 'fpa1' FROM fchan_posts WHERE id = 1",
    "INSERT INTO fchan_guarantee (post_id, started_at, finished_at) VALUES (1, 1, 2)",
    "INSERT INTO fchan_guarantee (post_id, started_at, body) VALUES (1, 1, 'A fallback')",
    "INSERT INTO fchan_replies (post_id, body, status, created_at) VALUES (1, 'Still checking', 'held', 1)",
])
def test_exclusions_hold_at_queue_and_delivery(world, change):
    con, ids, t, _ = world
    focus(con)
    con.execute("UPDATE users SET seen_at = ?", (T - 86400,))
    N.set_enabled(con, True)
    start(con)
    m = first(con)
    con.execute("INSERT INTO bot_outbox (user_id, kind, ref, payload, send_after) VALUES (?, 'fch_pick', 'fh:1', ?, ?)",
                (ids[-1], json.dumps({"words": "ask1", "at": T}), T))
    pick = next(m for m in outbox._due(con) if m["kind"] == "fch_pick")
    assert A.render(con, m) and N.render(con, pick)
    con.execute(change)
    assert eligible(con) == (False, False)
    assert A.render(con, m) is None and N.render(con, pick) is None
    assert not outbox._invite_attempt(con, m)
    con.execute("DELETE FROM bot_outbox")
    t[0] += 300
    A.round_due(con)
    assert not queued(con)
    assert not [p for p in N._posts(con, t[0]) if p["shape"] == "ask"]


def test_matching_uses_tag_then_topic_and_deduplicates_by_latest_public_answer(world):
    con, ids, _, _ = world
    focus(con)
    con.execute("DELETE FROM fchan_comments")
    con.execute("UPDATE fchan_posts SET tag = 'study' WHERE id IN (1, 90)")
    comment(con, 90, ids[2], T - 10)
    post(con, 91, ids[0], T - 10 * 86400, body="Who knows electives?", tag="study", topic="sj:1")
    comment(con, 91, ids[1], T - 5)
    comment(con, 90, ids[1], T - 20)  # older duplicate must not demote the newest helper
    post(con, 92, ids[0], T - 10 * 86400, body="Who knows events?", tag="events")
    comment(con, 92, ids[3], T - 1)
    start(con)
    assert [r["user_id"] for r in queued(con)] == [ids[1], ids[2]]


@pytest.mark.parametrize("words", ["ask1", "ask2", "answer"])
@pytest.mark.parametrize("lang", ["ru", "kk", "en"])
def test_old_text_only_without_any_comments(world, words, lang):
    con, ids, _, _ = world
    focus(con)
    con.execute("UPDATE fchan_posts SET tag = 'study' WHERE id = 1")
    con.execute("UPDATE users SET seen_at = ?", (T - 86400,))
    A.set_enabled(con, True)
    N.set_enabled(con, True)
    key = "fch_answer" if words == "answer" else f"fch_pick_{words}"
    m = {"id": 9999, "user_id": ids[-1], "tg_id": len(ids), "lang": lang,
         "ref": "fa:1" if words == "answer" else "fh:1", "payload": json.dumps({"words": words, "at": T})}
    render = A.render if words == "answer" else N.render
    topic = texts.FCH_TOPICS[lang]["study"]
    assert render(con, m)[:2] == texts.bot_message(lang, key, topic=topic)
    con.execute("UPDATE users SET role = 'admin' WHERE id = ?", (ids[1],))
    comment(con, 1, ids[1], T)
    assert render(con, m)[:2] == texts.bot_message(lang, key + "_more", topic=topic)
    assert "teacher" not in render(con, m)[0]


def test_empty_ask_beats_equal_newer_talk_and_reaches_floor_alone(env, monkeypatch):
    con, ids, _ = smart(env, monkeypatch)
    post(con, 1, ids[0], T - 3 * 3600, body="Recommend a teacher")
    hot(con, 2, ids, T - 2 * 3600)
    ps = N._posts(con, T)
    assert {p["points"] for p in ps} == {N.FLOOR}
    assert N._best(con, ids[-1], ps, T)[0]["id"] == 1


def test_forty_ask_reservations_survive_another_round_and_connection(env, monkeypatch):
    con, ids, t = smart(env, monkeypatch, 48)
    post(con, 1, ids[0], T - 3 * 3600, anon=1, body="Need help with calculus")
    log = run(con, t, 1)
    assert len(log) == N.ASK_READERS == 40
    other = db.connect(env[1].db_path)
    try:
        run(other, t, .5)
        assert other.execute("SELECT COUNT(*) FROM bot_outbox WHERE kind = 'fch_pick'").fetchone()[0] == 40
        # An excess reservation (including old queues) may not deliver.
        uid = next(u for u in ids if u not in {r[1] for r in log})
        mid = other.execute("INSERT INTO bot_outbox (user_id, kind, ref, payload, send_after) VALUES (?, 'fch_pick', 'fh:1', ?, ?) RETURNING id",
                            (uid, json.dumps({"words": "ask1", "at": t[0]}), t[0])).fetchone()[0]
        m = next(m for m in outbox._due(other) if m["id"] == mid)
        assert N.render(other, m) is None
    finally:
        other.close()


@pytest.mark.parametrize("kind", ["fch_answer", "fch_pick"])
@pytest.mark.parametrize("count", [1, 2])
def test_answers_arriving_at_final_telegram_slot_cancel_stale_text(world, monkeypatch, kind, count):
    con, ids, _, cfg = world
    focus(con)
    con.execute("UPDATE users SET seen_at = ?", (T - 86400,))
    if kind == "fch_answer":
        start(con)
        m = first(con)
    else:
        N.set_enabled(con, True)
        con.execute("INSERT INTO bot_outbox (user_id, kind, ref, payload, send_after) VALUES (?, 'fch_pick', 'fh:1', ?, ?)",
                    (ids[-1], json.dumps({"words": "ask1", "at": T}), T))
        m = next(m for m in outbox._due(con) if m["kind"] == kind)
    take = outbox._take
    reached = []

    def take_then_answer(*args):
        result = take(*args)
        assert result
        for _ in range(count):
            comment(con, 1, ids[0], T)
        return result

    monkeypatch.setattr(outbox, "_take", take_then_answer)

    async def telegram(request):
        reached.append(request)
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})

    async def batch():
        async with httpx.AsyncClient(transport=httpx.MockTransport(telegram)) as http:
            await outbox._batch(cfg, http, con, [m])

    asyncio.run(batch())
    assert not reached
    assert con.execute("SELECT error FROM bot_outbox WHERE id = ?", (m["id"],)).fetchone()[0] == "gone"


@pytest.mark.parametrize("kind", ["fch_answer", "fch_pick"])
def test_swapping_anonymous_author_changes_no_recipients_or_slots(world, monkeypatch, kind):
    con, ids, _, _ = world
    focus(con)
    comment(con, 90, ids[0], T - 50)  # the author is publicly eligible as any reader
    con.execute("UPDATE users SET seen_at = ?", (T - 86400,))
    A.set_enabled(con, True)
    N.set_enabled(con, True)
    monkeypatch.setattr(N, "_slot", lambda uid, seen, t: T)
    results = []
    for uid in (ids[0], ids[-1]):
        con.execute("SAVEPOINT scene")
        con.execute("UPDATE fchan_posts SET user_id = ? WHERE id = 1", (uid,))
        A.round_due(con) if kind == "fch_answer" else N.queue(con, T)
        results.append([tuple(r) for r in con.execute("SELECT user_id, ref, send_after, payload FROM bot_outbox WHERE kind = ? ORDER BY user_id", (kind,))])
        con.execute("ROLLBACK TO scene")
        con.execute("RELEASE scene")
    assert results[0] == results[1] and results[0]
    assert ids[0] in {r[0] for r in results[0]}


@pytest.mark.parametrize("count", [1, 2])
def test_pick_rechecks_before_push_provider(world, monkeypatch, count):
    con, ids, _, cfg = world
    focus(con)
    me = ids[-1]
    con.execute("UPDATE users SET seen_at = ?", (T - 86400,))
    push_only(con, me, T)
    monkeypatch.setattr(push, "on", lambda cfg: True)
    N.set_enabled(con, True)
    con.execute("INSERT INTO bot_outbox (user_id, kind, ref, payload, send_after) VALUES (?, 'fch_pick', 'fh:1', ?, ?)",
                (me, json.dumps({"words": "ask1", "at": T}), T))
    m = next(m for m in outbox._due(con) if m["kind"] == "fch_pick")
    checked, sent = [], []

    async def deliver(cfg, con, uid, text, start, at, lock, still, until):
        assert still()
        for _ in range(count):
            comment(con, 1, ids[0], T)
        checked.append(still())
        return ""

    async def telegram(request):
        sent.append(request)
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})

    monkeypatch.setattr(push, "deliver", deliver)

    async def batch():
        async with httpx.AsyncClient(transport=httpx.MockTransport(telegram)) as http:
            await outbox._batch(cfg, http, con, [m])

    asyncio.run(batch())
    assert checked == [False] and not sent
