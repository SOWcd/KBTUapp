"""Day-two notices reuse smart eligibility and delivery, with a permanent one-attempt key and no user words."""
import asyncio
import json
from dataclasses import replace
from unittest.mock import AsyncMock

import httpx
import pytest

from kbtu import admin, db, logic, outbox, push, texts
from kbtu.logic import fchannel_notices as smart, newcomer_notices as N, stats
from helpers import ev_row, it_club, push_only
from test_core import env  # noqa: F401
from test_forum_hot import T, world

DAY, HOUR = 86400, 3600


@pytest.fixture
def newcomer(env, monkeypatch):
    con, ids, t = world(env, monkeypatch, 3)
    monkeypatch.setattr(outbox, "now", lambda: t[0])
    con.execute("DELETE FROM bot_outbox")
    con.execute("UPDATE users SET created_at = ?, seen_at = ?, n_forum_hot = 0", (T - DAY, T - DAY + HOUR))  # a first session of an hour
    me = ids[-1]
    con.execute("UPDATE users SET n_forum_hot = 1 WHERE id = ?", (me,))
    con.execute("UPDATE meta SET value = ? WHERE key = ?", (str(T - 2 * DAY), N.SINCE))
    smart.set_enabled(con, True)
    con.execute("UPDATE forum_notice_state SET control = 0")
    N.set_enabled(con, True)
    it_club(con, ids[0], official=1)
    ev_row(con, start=T + DAY, title="Words that must never leave the app")
    yield con, me, t, env[1]
    con.close()


def queued(con):
    return con.execute("SELECT * FROM bot_outbox WHERE kind = ? AND ref = ''", (N.KIND,)).fetchall()


def queue(con, t):
    with db.tx(con):
        smart.queue(con, t[0])


def due(con):
    return next(m for m in outbox._due(con) if m["kind"] == N.KIND)


def test_day_two_once_with_translated_truth_and_an_app_button(newcomer):
    con, me, t, _ = newcomer
    logic.fchannel.hot_round(con)
    queue(con, t)
    assert [r["user_id"] for r in queued(con)] == [me]
    m = due(con)
    for lang in ("ru", "kk", "en"):
        msg = N.render(con, dict(m) | {"lang": lang})
        assert msg == (*texts.bot_message(lang, N.KIND, n=1), "newcomer_day2")
        assert "Words that" not in msg[0]
    msg = outbox._take(con, m, True)
    assert msg and outbox._newcomer_attempt(con, m, msg[0])
    assert not outbox._newcomer_attempt(con, m, msg[0])  # an overlapping worker loses
    outbox._pushed(con, m)
    queue(con, t)
    assert len(queued(con)) == 1 and outbox._due(con) == []
    assert con.execute("SELECT n FROM usage_days WHERE key = 'newcomer.sent'").fetchone()[0] == 1
    assert con.execute("SELECT sent FROM notification_days WHERE category = 'nForumHot'").fetchone()[0] == 1
    assert "from.newcomer" in stats.KEYS and "newcomer.sent" not in stats.KEYS
    assert "newcomer.sent" in stats.TAPS


@pytest.mark.parametrize("change", [
    "UPDATE users SET can_dm = 0",
    "UPDATE users SET banned_at = 1",
    "UPDATE users SET delete_at = 1",
    "UPDATE users SET n_forum_hot = 0",
    "UPDATE users SET n_new_events = 0",
    "UPDATE students SET manual = 1",
    "DELETE FROM students",
    "UPDATE forum_notice_state SET control = 1",
    "UPDATE forum_notice_state SET unopened = 4",
    "UPDATE users SET seen_at = created_at + 86400",
    "UPDATE users SET created_at = created_at + 1, seen_at = seen_at + 1",
    "UPDATE users SET created_at = created_at - 86400, seen_at = seen_at - 86400",
    "UPDATE meta SET value = '9999999999' WHERE key = 'newcomer_notices_since'",
    "DELETE FROM meta WHERE key = 'newcomer_notices_since'",
])
def test_never_to_ineligible_accounts(newcomer, change):
    con, _, t, _ = newcomer
    con.execute(change)
    queue(con, t)
    assert queued(con) == []


@pytest.mark.parametrize("switch", [N.FLAG, smart.FLAG])
def test_either_switch_off_stops_new_and_queued_notices(newcomer, switch):
    con, _, t, _ = newcomer
    setter = N.set_enabled if switch == N.FLAG else smart.set_enabled
    setter(con, False)
    queue(con, t)
    assert queued(con) == []
    setter(con, True)
    queue(con, t)
    assert len(queued(con)) == 1
    setter(con, False)
    assert outbox._due(con) == []
    setter(con, True)
    queue(con, t)
    assert len(queued(con)) == 1  # on again never resurrects the old queue


@pytest.mark.parametrize("hour", [0, 8, 18, 19, 20, 23])
def test_quiet_hours(newcomer, hour):
    con, _, t, _ = newcomer
    t[0] = logic.core.day_start(T) + hour * HOUR
    con.execute("UPDATE users SET created_at = ?, seen_at = ?", (t[0] - DAY, t[0] - DAY))
    queue(con, t)
    assert queued(con) == []


@pytest.mark.parametrize("change", [
    "UPDATE events SET status = 'draft'",
    "UPDATE events SET status = 'cancelled'",
    "UPDATE events SET hidden_at = 1",
    "UPDATE events SET ended_at = 1",
    "UPDATE events SET starts_at = starts_at + 604800",
    "UPDATE events SET starts_at = 1",
    "UPDATE events SET visibility = 'members'",
    "UPDATE events SET school = 'unmatched-school'",
    "UPDATE orgs SET status = 'hidden'",
    "UPDATE orgs SET official = 0",
    "DELETE FROM events",
])
def test_nothing_useful_means_no_notice(newcomer, change):
    con, _, t, _ = newcomer
    con.execute(change)
    queue(con, t)
    assert queued(con) == []


def test_hidden_first_year_events_do_not_count(newcomer):
    con, me, t, _ = newcomer
    con.execute("UPDATE users SET hide_first_year = 1 WHERE id = ?", (me,))
    con.execute("UPDATE events SET first_year = 1")
    queue(con, t)
    assert queued(con) == []


@pytest.mark.parametrize("kind", ["fch_pick", "fch_answer", "penpal_invite", "app_broadcast"])
def test_existing_daily_allowance_and_broadcast_rest(newcomer, kind):
    con, me, t, _ = newcomer
    con.execute("INSERT INTO bot_outbox (user_id, kind, ref, send_after, sent_at) VALUES (?, ?, 'test', ?, ?)", (me, kind, T - 60, T - 60))
    queue(con, t)
    assert queued(con) == []


@pytest.mark.parametrize("change", [
    "UPDATE users SET seen_at = created_at + 86400",
    "UPDATE users SET banned_at = 1",
    "UPDATE users SET delete_at = 1",
    "UPDATE users SET n_forum_hot = 0",
    "UPDATE users SET n_new_events = 0",
    "UPDATE users SET can_dm = 0",
    "UPDATE events SET status = 'cancelled'",
    "UPDATE meta SET value = 'off' WHERE key = 'newcomer_notices'",
])
def test_send_slot_rechecks_after_render(newcomer, change):
    con, _, t, _ = newcomer
    queue(con, t)
    m = due(con)
    msg = outbox._take(con, m, True)
    assert msg
    con.execute(change)
    assert not outbox._newcomer_attempt(con, m, msg[0])


def test_count_and_daytime_rechecked_at_send_slot(newcomer):
    con, _, t, _ = newcomer
    queue(con, t)
    m = due(con)
    msg = outbox._take(con, m, True)
    ev_row(con, id=2, start=T + 2 * DAY)
    assert not outbox._newcomer_attempt(con, m, msg[0])  # the already rendered count is now stale
    t[0] = logic.core.day_start(T) + 18 * HOUR
    assert N.render(con, m) is None


def test_push_only_reachable_and_no_telegram_permission_required(newcomer):
    con, me, t, _ = newcomer
    push_only(con, me, t[0])
    queue(con, t)
    m = due(con)
    assert m["pushable"] and not m["can_dm"]
    assert outbox._take(con, m, True, pushable=True)


@pytest.mark.parametrize("result", ["ok", "maybe", "down"])
def test_push_acknowledgment_or_uncertainty_never_retries_or_falls_back(newcomer, monkeypatch, result):
    con, me, t, cfg = newcomer
    push_only(con, me, t[0])
    con.execute("UPDATE users SET can_dm = 1 WHERE id = ?", (me,))
    monkeypatch.setattr(push, "on", lambda cfg: True)
    delivered = AsyncMock(return_value=result)
    monkeypatch.setattr(push, "deliver", delivered)
    telegram = AsyncMock(return_value=httpx.Response(200, json={"ok": True, "result": {"message_id": 1}}))
    monkeypatch.setattr(outbox, "_send", telegram)
    queue(con, t)

    async def run():
        async with httpx.AsyncClient() as http:
            await outbox._batch(replace(cfg, forum_channel="-1001"), http, con, outbox._due(con))
    asyncio.run(run())
    assert delivered.await_count == 1 and telegram.await_count == 0
    assert bool(queued(con)[0]["sent_at"]) == (result == "ok")
    t[0] += 120
    queue(con, t)
    asyncio.run(run())
    assert delivered.await_count == 1 and telegram.await_count == 0


def test_crash_consumes_the_notice_and_caps_other_smart_notices(newcomer):
    con, me, t, _ = newcomer
    queue(con, t)
    m = due(con)
    msg = outbox._take(con, m, True)
    assert outbox._newcomer_attempt(con, m, msg[0])
    outbox._release(con, m)  # an error or 429 cannot rearm it
    t[0] += 120
    queue(con, t)
    assert outbox._due(con) == [] and len(queued(con)) == 1
    assert not smart._readers(con, t[0], newcomers=True)
    assert queued(con)[0]["error"] == "attempted"


def test_preview_names_one_person_without_enabling_or_consuming_real_notice(newcomer, monkeypatch, capsys):
    con, me, t, cfg = newcomer
    monkeypatch.setattr(admin.config, "load", lambda: cfg)
    N.set_enabled(con, False)
    con.execute("UPDATE users SET tg_username = 'preview_student' WHERE id = ?", (me,))
    cutoff = con.execute("SELECT value FROM meta WHERE key = ?", (N.SINCE,)).fetchone()[0]
    admin.main(["newcomer-notices", "@preview_student"])
    assert "queued 1 preview" in capsys.readouterr().out
    ms = con.execute("SELECT * FROM bot_outbox WHERE kind = ?", (N.KIND,)).fetchall()
    assert len(ms) == 1 and ms[0]["user_id"] == me and N.is_preview(ms[0])
    assert not N.enabled(con) and queued(con) == []
    m = due(con)
    assert N.render(con, m)[2] == "newcomer_preview"
    outbox._pushed(con, m)
    assert not con.execute("SELECT 1 FROM usage_days WHERE key = 'newcomer.sent'").fetchone()
    admin.main(["newcomer-notices", "on"])
    assert N.enabled(con)
    assert con.execute("SELECT value FROM meta WHERE key = ?", (N.SINCE,)).fetchone()[0] == cutoff
    admin.main(["newcomer-notices", "off"])
    assert not N.enabled(con)


def test_preview_goes_at_night_and_past_a_muted_switch(newcomer):
    con, me, t, _ = newcomer
    t[0] = logic.core.day_start(t[0]) + 2 * HOUR
    con.execute("UPDATE events SET starts_at = ?", (t[0] + DAY,))
    con.execute("UPDATE users SET n_forum_hot = 0 WHERE id = ?", (me,))
    assert N.preview(con, me)
    con.execute("UPDATE bot_outbox SET send_after = ? WHERE kind = ?", (t[0], N.KIND))
    m = due(con)
    msg = outbox._take(con, m, True)
    assert msg and outbox._newcomer_attempt(con, m, msg[0])


def test_preview_without_a_true_event_sends_nothing(newcomer):
    con, me, _, _ = newcomer
    con.execute("DELETE FROM events")
    assert not N.preview(con, me)
    assert con.execute("SELECT COUNT(*) FROM bot_outbox WHERE kind = ?", (N.KIND,)).fetchone()[0] == 0
