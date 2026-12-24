"""The explicit pen pal invitation: conservative targeting, shared daily cap and at-most-once delivery."""
import asyncio
import dataclasses

import httpx
import pytest

from kbtu import admin, config, db, outbox, texts
from kbtu.logic import core, fchannel_hot, notifications, penpal
from helpers import env, login, tma, uid_of  # noqa: F401
from test_penpal import T, clock

REAL_QUIET = outbox.QUIET


@pytest.fixture
def invite(env, monkeypatch):
    c, cfg = env
    cfg = dataclasses.replace(cfg, enable_penpal=True)
    monkeypatch.setattr(config, "load", lambda: cfg)
    monkeypatch.setattr(outbox, "now", lambda: core.now())
    monkeypatch.setattr(outbox, "QUIET", REAL_QUIET)
    clock(monkeypatch, T)
    con = db.connect(cfg.db_path)
    for tg in (10, 11):
        login(c, tg, f"s{tg}")
    con.execute("UPDATE users SET can_dm = 1, ask_pings = 1")
    con.execute("UPDATE users SET role = 'admin', is_founder = 1 WHERE tg_id = 11")
    con.execute("DELETE FROM bot_outbox")
    yield c, cfg, con
    con.close()


def queue(cfg, con, target="10"):
    admin._broadcast(con, "penpal_invite", f"https://t.me/{cfg.bot_username}?startapp=pp", target)


def batch(cfg, con, handler):
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            await outbox._batch(cfg, http, con, outbox._due(con))
    asyncio.run(go())


@pytest.mark.parametrize("col", sorted(({col for col, _ in notifications.CATEGORIES.values()} | {"n_door", "n_forum", "can_dm"}) - {"n_outside"}))
def test_every_off_switch_blocks_queue_and_delivery(invite, col):
    _, cfg, con = invite
    uid = uid_of(con, 10)
    con.execute(f"UPDATE users SET {col} = 0 WHERE id = ?", (uid,))
    queue(cfg, con)
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'penpal_invite'").fetchone()
    con.execute(f"UPDATE users SET {col} = 1 WHERE id = ?", (uid,))
    queue(cfg, con)
    m = outbox._due(con)[0]
    con.execute(f"UPDATE users SET {col} = 0 WHERE id = ?", (uid,))
    assert outbox._take(con, m, True) is None  # stale due-row must not bypass the new preference


def test_the_outside_switch_starts_off_and_blocks_nothing(invite):
    _, cfg, con = invite
    assert con.execute("SELECT n_outside FROM users WHERE id = ?", (uid_of(con, 10),)).fetchone()[0] == 0
    queue(cfg, con)
    assert con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'penpal_invite'").fetchone()


def test_never_joined_only_and_no_generic_bypass(invite, capsys):
    _, cfg, con = invite
    uid = uid_of(con, 10)
    queue(cfg, con, "--dry")
    assert "would queue 2" in capsys.readouterr().out
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'penpal_invite'").fetchone()
    con.execute("INSERT INTO penpal_people (user_id, consent, consent_at, joins) VALUES (?, ?, ?, 0)", (uid, penpal.CONSENT, T))
    queue(cfg, con)
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'penpal_invite'").fetchone()  # left queue still counts as joined
    with pytest.raises(SystemExit, match="configured bot"):
        admin._broadcast(con, "penpal_invite", "https://t.me/other?startapp=pp")
    with pytest.raises(SystemExit, match="platform"):
        admin._broadcast(con, "penpal_invite", f"https://t.me/{cfg.bot_username}?startapp=pp", platform="android")
    m = {"kind": "app_broadcast", "ref": "penpal_invite", "lang": "ru"}
    assert outbox._render(con, m) is None


@pytest.mark.parametrize("setup", [
    "UPDATE users SET banned_at = 1 WHERE tg_id = 10",
    "UPDATE users SET delete_at = 1 WHERE tg_id = 10",
    "UPDATE users SET birth_date = '2010-01-01' WHERE tg_id = 10",
    "UPDATE students SET manual = 1 WHERE user_id = (SELECT id FROM users WHERE tg_id = 10)",
    "UPDATE students SET student_id = 'staff10' WHERE user_id = (SELECT id FROM users WHERE tg_id = 10)",
    "DELETE FROM students WHERE user_id = (SELECT id FROM users WHERE tg_id = 10)",
    "INSERT INTO penpal_bans (user_id, at) SELECT id, 1 FROM users WHERE tg_id = 10",
])
def test_ineligible_students_never_invited(invite, setup):
    _, cfg, con = invite
    con.execute(setup)
    queue(cfg, con)
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'penpal_invite'").fetchone()


def test_quiet_hours_daily_cap_and_lifetime_mark(invite, monkeypatch):
    _, cfg, con = invite
    uid = uid_of(con, 10)
    night = T + 3 * 3600  # 23:30
    clock(monkeypatch, night)
    queue(cfg, con)
    m = outbox._due(con)[0]
    assert outbox._take(con, m, True) is None
    held = con.execute("SELECT send_after FROM bot_outbox WHERE id = ?", (m["id"],)).fetchone()[0]
    assert held == core.night(night)
    # Even an errored row is a lifetime mark; CLI retries/previews cannot replace it.
    con.execute("UPDATE bot_outbox SET error = 'lost' WHERE id = ?", (m["id"],))
    queue(cfg, con)
    assert con.execute("SELECT COUNT(*) FROM bot_outbox WHERE kind = 'penpal_invite'").fetchone()[0] == 1
    assert con.execute("SELECT error FROM bot_outbox WHERE id = ?", (m["id"],)).fetchone()[0] == "lost"
    assert con.execute(f"SELECT {fchannel_hot._CAPPED} FROM users u WHERE id = ?", (night - 86400, uid)).fetchone()[0]


@pytest.mark.parametrize("kind", ["fch_hot", "fch_reactions"])
def test_shared_daily_cap_both_directions(invite, kind):
    _, cfg, con = invite
    uid = uid_of(con, 10)
    con.execute("INSERT INTO bot_outbox (user_id, kind, ref, send_after, sent_at, payload) VALUES (?, ?, 'old', ?, ?, ?)", (uid, kind, T - 100, T - 100, '{"public":true}'))
    queue(cfg, con)
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'penpal_invite'").fetchone()
    con.execute("UPDATE bot_outbox SET send_after = ?, sent_at = ?", (T - 86401, T - 86401))
    queue(cfg, con)
    m = outbox._due(con)[0]
    outbox._mark(con, m, True)
    other = {"kind": kind, "id": m["id"] + 1, "user_id": uid}
    assert outbox._hold(con, other, T) == T + 86400
    assert con.execute(f"SELECT {fchannel_hot._CAPPED} FROM users u WHERE id = ?", (T - 86400, uid)).fetchone()[0]


@pytest.mark.parametrize("failure", [False, True])
def test_single_attempt_and_fixed_button(invite, monkeypatch, failure):
    _, cfg, con = invite
    queue(cfg, con)
    sent = []

    async def telegram(request):
        import json
        body = json.loads(request.content)
        sent.append(body)
        assert con.execute("SELECT error FROM bot_outbox WHERE kind = 'penpal_invite'").fetchone()[0] == "attempted"
        if failure:
            raise httpx.ReadTimeout("lost answer", request=request)
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})

    batch(cfg, con, telegram)
    assert len(sent) == 1
    assert sent[0]["reply_markup"]["inline_keyboard"][0][0]["url"] == f"https://t.me/{cfg.bot_username}?startapp=pp"
    clock(monkeypatch, T + 86400)
    queue(cfg, con)
    batch(cfg, con, telegram)
    assert len(sent) == 1


def test_worker_crash_after_attempt_never_retries(invite, monkeypatch):
    _, cfg, con = invite
    queue(cfg, con)

    async def crash(_):
        raise RuntimeError("worker died after Telegram may have accepted it")

    batch(cfg, con, crash)
    clock(monkeypatch, T + outbox.LEASE + 1)
    assert not outbox._due(con)
    queue(cfg, con)
    assert not outbox._due(con)


def test_feature_off_and_season_end_drop_queued_invites(invite, monkeypatch):
    _, cfg, con = invite
    queue(cfg, con)
    m = outbox._due(con)[0]
    assert outbox._take(con, m, True, enabled=False) is None
    assert con.execute("SELECT error FROM bot_outbox WHERE id = ?", (m["id"],)).fetchone()[0] == "gone"
    clock(monkeypatch, penpal.PAIR_UNTIL)
    queue(cfg, con, "11")
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE user_id = ?", (uid_of(con, 11),)).fetchone()


def test_translated_template_has_two_lines_and_button():
    for lang in texts.BOT:
        text, button = texts.broadcast_message(lang, "penpal_invite")
        assert text.startswith("\u2709") and len(text.splitlines()) == 2 and button


def test_shared_cap_reservation_does_not_depend_on_row_order(invite, monkeypatch):
    _, cfg, con = invite
    queue(cfg, con)
    first = outbox._due(con)[0]
    con.execute("INSERT INTO bot_outbox (user_id, kind, ref, send_after) VALUES (?, 'fch_hot', 'fh:1', ?)", (first["user_id"], T))
    later = outbox._due(con)[1]
    monkeypatch.setattr(outbox, "_render", lambda *_: ("template", "Open", "pp"))
    assert outbox._take(con, later, True)
    assert outbox._take(con, first, True) is None  # even though its id is lower
    assert con.execute("SELECT send_after FROM bot_outbox WHERE id = ?", (first["id"],)).fetchone()[0] == T + 86400


def test_final_send_gate_rechecks_mute_time_and_deferral(invite, monkeypatch):
    _, cfg, con = invite
    queue(cfg, con)
    m = outbox._due(con)[0]
    assert outbox._take(con, m, True)
    con.execute("UPDATE bot_outbox SET send_after = ? WHERE id = ?", (T + 86400, m["id"]))
    assert not outbox._invite_attempt(con, m)  # stale worker cannot send an invitation another worker deferred
    con.execute("UPDATE bot_outbox SET send_after = ? WHERE id = ?", (T, m["id"]))
    clock(monkeypatch, T + 3 * 3600)
    assert not outbox._invite_attempt(con, m)
    con.execute("UPDATE bot_outbox SET send_after = ? WHERE id = ?", (T, m["id"]))
    clock(monkeypatch, T)
    con.execute("UPDATE users SET n_remind = 0 WHERE id = ?", (m["user_id"],))
    assert not outbox._invite_attempt(con, m)
    assert con.execute("SELECT error FROM bot_outbox WHERE id = ?", (m["id"],)).fetchone()[0] == "gone"
