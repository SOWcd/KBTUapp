"""Contribution thanks: live localized lines, quiet batching and one attempt across crashes and workers."""
import asyncio
import json
from dataclasses import replace
from unittest.mock import AsyncMock

import httpx
import pytest

from kbtu import admin, db, logic, outbox, push, texts
from kbtu.logic import credits
from test_core import BOT, env, login  # noqa: F401

TG = 7001901
DAY = 86400

REAL_QUIET = outbox.QUIET  # conftest turns quiet hours off for the other tests


@pytest.fixture
def thanks(env, monkeypatch):
    client, cfg = env
    uid = login(client, TG, "helper")["id"]
    con = db.connect(cfg.db_path)
    con.execute("UPDATE users SET can_dm = 1, lang = 'en' WHERE id = ?", (uid,))
    con.execute("DELETE FROM bot_outbox")
    t = [2_000_000_000 + 3 * 3600]  # daytime in Almaty
    monkeypatch.setattr(logic.core, "now", lambda: t[0])
    monkeypatch.setattr(outbox, "now", lambda: t[0])
    monkeypatch.setattr(outbox, "GAP", 0)
    monkeypatch.setattr(credits, "THANKS", True)
    yield con, uid, t, replace(cfg, enable_credit_thanks=True)
    con.close()


def add(con, word="line", kind="idea", who=TG, **kw):
    return credits.add(con, who, kind, f"ru {word}", f"kk {word}", f"en {word}", **kw)


def queued(con, kind=None):
    return con.execute("SELECT * FROM bot_outbox WHERE kind IN ('credit_recorded', 'credit_shipped') AND (? IS NULL OR kind = ?) ORDER BY id",
                       (kind, kind)).fetchall()


def due(con, kind):
    return next(m for m in outbox._due(con) if m["kind"] == kind)


def deliver(con, cfg, monkeypatch, response=None):
    send = (AsyncMock(side_effect=response) if isinstance(response, Exception) else
            AsyncMock(return_value=response or httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})))
    monkeypatch.setattr(outbox, "_send", send)

    async def run():
        async with httpx.AsyncClient() as http:
            await outbox._batch(cfg, http, con, outbox._due(con))

    asyncio.run(run())
    return send


@pytest.mark.parametrize("lang", ["ru", "kk", "en"])
def test_both_notices_all_kinds_localized_with_app_and_settings_buttons(thanks, monkeypatch, lang):
    con, _, t, cfg = thanks
    con.execute("UPDATE users SET lang = ?", (lang,))
    for kind in credits.KINDS:
        cid = add(con, "<fix> & polish", kind)
        t[0] += credits.GROUP
        sent = deliver(con, cfg, monkeypatch)
        assert sent.await_count == 1
        body = sent.call_args.args[2]
        expected, button = texts.bot_message(lang, f"credit_recorded_{kind}", line=f"{lang} <fix> & polish")
        assert body["text"] == expected and "&lt;fix&gt; &amp; polish" in body["text"]
        keys = body["reply_markup"]["inline_keyboard"]
        assert keys[0] == [{"text": button, "url": f"https://t.me/{cfg.bot_username}?startapp=people"}]
        assert len(keys) == 2 and body["chat_id"] == TG
        credits.ship(con, cid)
        t[0] += credits.GROUP
        sent = deliver(con, cfg, monkeypatch)
        assert sent.await_count == 1
        assert sent.call_args.args[2]["text"] == texts.bot_message(lang, "credit_shipped", line=f"{lang} <fix> & polish")[0]
        credits.ship(con, cid, "2026-12-31")  # a corrected date or repeated command is not a new shipment
        assert deliver(con, cfg, monkeypatch).await_count == 0
    assert len(queued(con)) == 6 and all(m["sent_at"] for m in queued(con))


@pytest.mark.parametrize("kind", credits.NOTICES)
def test_group_first_three_and_remainder_in_every_language(thanks, kind):
    con, _, t, _ = thanks
    ids = []
    for n in range(5):
        ids.append(add(con, f"line{n}", credits.KINDS[n % 3]))
        if kind == "credit_shipped":
            credits.ship(con, ids[-1])
        t[0] += 30
    assert len(queued(con, kind)) == 1
    assert json.loads(queued(con, kind)[0]["payload"])["ids"] == ids
    t[0] += credits.GROUP
    m = due(con, kind)
    for lang in ("ru", "kk", "en"):
        con.execute("UPDATE users SET lang = ?", (lang,))
        lines = "\n".join(f"\u2022 {lang} line{n}" for n in range(3))
        lines += "\n" + texts.bot_message(lang, "credit_more", n=2)[0]
        template = "credit_shipped_many" if kind == "credit_shipped" else "credit_recorded_many"
        assert outbox._render(con, m) == (*texts.bot_message(lang, template, line=lines), "people")
    assert "line3" not in outbox._render(con, m)[0]


def test_window_is_fixed_and_each_person_has_their_own_batch(thanks, env):
    con, _, t, _ = thanks
    other = login(env[0], TG + 1, "peer")["id"]
    con.execute("UPDATE users SET can_dm = 1 WHERE id = ?", (other,))
    first = add(con, "first")
    t[0] += credits.GROUP - 1
    second = add(con, "second")
    add(con, "peer", who=TG + 1)
    t[0] += 1
    third = add(con, "third")
    batches = queued(con, "credit_recorded")
    assert len(batches) == 3
    assert [json.loads(m["payload"])["ids"] for m in batches] == [[first, second], [third - 1], [third]]
    assert batches[0]["send_after"] == t[0]


def test_recorded_and_shipped_together_send_only_shipped(thanks, monkeypatch):
    con, _, t, cfg = thanks
    for kind in credits.KINDS:
        cid = add(con, kind, kind)
        credits.ship(con, cid)
        credits.ship(con, cid)
    t[0] += credits.GROUP
    sent = deliver(con, cfg, monkeypatch)
    assert sent.await_count == 1
    assert sent.call_args.args[2]["text"].startswith("\U0001f389")
    assert queued(con, "credit_recorded")[0]["error"] == "gone"
    assert queued(con, "credit_shipped")[0]["sent_at"] == t[0]


@pytest.mark.parametrize("kind", credits.NOTICES)
def test_deleted_or_edited_lines_read_again_at_send_slot(thanks, monkeypatch, kind):
    con, _, t, cfg = thanks
    first, second = add(con, "old"), add(con, "deleted")
    if kind == "credit_shipped":
        credits.ship(con, first)
        credits.ship(con, second)
    t[0] += credits.GROUP
    real = outbox._credit_attempt

    def change(con_, m, enabled=True):
        if m["kind"] == kind:
            credits.delete(con_, second)
            con_.execute("UPDATE credits SET en = 'new & safe' WHERE id = ?", (first,))
        return real(con_, m, enabled)

    monkeypatch.setattr(outbox, "_credit_attempt", change)
    sent = deliver(con, cfg, monkeypatch)
    assert sent.await_count == 1
    body = sent.call_args.args[2]["text"]
    assert "new &amp; safe" in body and "deleted" not in body and "old" not in body


def test_deleted_last_line_and_reused_id_cannot_leak_into_old_batch(thanks, monkeypatch):
    con, _, t, cfg = thanks
    old = add(con)
    t[0] += credits.GROUP
    m = due(con, "credit_recorded")
    assert outbox._take(con, m, False)
    credits.delete(con, old)
    assert add(con, "replacement", quiet=True) == old  # SQLite reuses the last credit id
    assert outbox._credit_attempt(con, m) is None
    assert deliver(con, cfg, monkeypatch).await_count == 0
    assert queued(con)[0]["error"] == "gone"


@pytest.mark.parametrize("change", [
    "UPDATE users SET can_dm = 0",
    "UPDATE users SET banned_at = 1",
    "UPDATE users SET delete_at = 1",
    "UPDATE users SET is_founder = 1",
    "UPDATE users SET n_broadcasts = 0",
    "UPDATE users SET tg_id = -1",
])
def test_eligibility_at_enqueue_and_final_send(thanks, monkeypatch, change):
    con, _, t, cfg = thanks
    cid = add(con)
    credits.ship(con, cid)
    t[0] += credits.GROUP
    m = due(con, "credit_shipped")
    assert outbox._take(con, m, False)
    con.execute(change)
    assert outbox._credit_attempt(con, m) is None
    second = add(con, "second")
    credits.ship(con, second)
    assert len(queued(con)) == 2
    assert deliver(con, cfg, monkeypatch).await_count == 0


def test_no_account_or_github_only_never_queues(thanks):
    con, _, _, _ = thanks
    for who in (TG + 99, "gh:example-contributor"):
        cid = add(con, who=who)
        credits.ship(con, cid)
    assert queued(con) == []


def test_switch_off_old_lines_and_no_replay(thanks, monkeypatch):
    con, _, t, cfg = thanks
    monkeypatch.setattr(credits, "THANKS", False)
    old = add(con, "old")
    shipped_off = add(con, "shipped off")
    credits.ship(con, shipped_off)
    assert queued(con) == []
    monkeypatch.setattr(credits, "THANKS", True)
    credits.ship(con, old)
    credits.ship(con, shipped_off)
    assert [m["kind"] for m in queued(con)] == ["credit_shipped"]
    t[0] += credits.GROUP
    assert deliver(con, cfg, monkeypatch).await_count == 1
    cid = add(con, "queued before off")
    credits.ship(con, cid)
    t[0] += credits.GROUP
    assert deliver(con, replace(cfg, enable_credit_thanks=False), monkeypatch).await_count == 0
    assert deliver(con, cfg, monkeypatch).await_count == 0  # turning on does not revive retired batches
    add(con, "render switch")
    t[0] += credits.GROUP
    m = due(con, "credit_recorded")
    monkeypatch.setattr(credits, "THANKS", False)
    assert outbox._render(con, m) is None


def test_quiet_cli_persists_while_switch_is_off(thanks, monkeypatch):
    con, _, _, cfg = thanks
    monkeypatch.setattr(admin.config, "load", lambda: replace(cfg, enable_credit_thanks=False))
    admin.main(["credit", "add", str(TG), "find", "ru silent", "kk silent", "en silent", "--quiet", "--gh", "example"])
    cid = con.execute("SELECT id FROM credits").fetchone()[0]
    monkeypatch.setattr(admin.config, "load", lambda: cfg)
    admin.main(["credit", "ship", str(cid)])
    assert queued(con) == []
    credits.delete(con, cid)
    assert not con.execute("SELECT 1 FROM meta WHERE key = ?", (f"credit_quiet:{cid}",)).fetchone()
    assert add(con, "audible") == cid
    assert len(queued(con)) == 1


@pytest.mark.parametrize("kind", credits.NOTICES)
def test_crash_expired_lease_and_stale_worker_are_once_only(thanks, kind):
    con, _, t, cfg = thanks
    cid = add(con)
    if kind == "credit_shipped":
        credits.ship(con, cid)
    t[0] += credits.GROUP
    m = due(con, kind)
    assert outbox._take(con, m, False)
    t[0] += outbox.LEASE + 1
    other = db.connect(cfg.db_path)
    try:
        newer = due(other, kind)
        assert outbox._take(other, newer, False)
        assert outbox._credit_attempt(con, m)
        assert outbox._credit_attempt(other, newer) is None
        outbox._release(con, m)
        state = queued(con, kind)[0]
        assert state["error"] == "attempted" and json.loads(state["payload"])["notice_at"] == t[0]
        t[0] += DAY
        assert not any(r["kind"] == kind for r in outbox._due(other))
        outbox._mark(con, m, True)
        assert outbox._credit_attempt(other, newer) is None
        assert queued(con, kind)[0]["sent_at"] == t[0]  # stale worker must not clear another's mark
        credits.ship(con, cid)
        credits.ship(con, cid)
        assert len(queued(con, "credit_shipped")) == 1
    finally:
        other.close()


@pytest.mark.parametrize("response", [httpx.Response(502, text="gateway down"), httpx.ReadTimeout("lost reply")])
def test_uncertain_network_reply_does_not_retry(thanks, monkeypatch, response):
    con, _, t, cfg = thanks
    cid = add(con)
    credits.ship(con, cid)
    t[0] += credits.GROUP
    sent = deliver(con, cfg, monkeypatch, response)
    assert sent.await_count == 1
    assert queued(con, "credit_shipped")[0]["error"] == "attempted"
    t[0] += DAY
    credits.ship(con, cid)
    assert deliver(con, cfg, monkeypatch).await_count == 0


def test_quiet_hours_broadcast_cooldown_and_telegram_only(thanks, monkeypatch):
    con, uid, t, cfg = thanks
    monkeypatch.setattr(outbox, "QUIET", REAL_QUIET)
    t[0] = logic.core.day_start(t[0]) + 23 * 3600
    cid = add(con)
    credits.ship(con, cid)
    t[0] += credits.GROUP
    shipped = due(con, "credit_shipped")
    assert outbox._held(con, shipped, t[0]) == logic.core.night(t[0]) > t[0]
    assert deliver(con, cfg, monkeypatch).await_count == 0
    t[0] = logic.core.day_start(t[0]) + DAY + 12 * 3600
    con.execute("INSERT INTO bot_outbox (user_id, kind, ref, send_after, sent_at) VALUES (?, 'app_broadcast', 'test', ?, ?)", (uid, t[0], t[0]))
    assert outbox._held(con, shipped, t[0]) == t[0] + outbox.AFTER_BROADCAST
    assert deliver(con, cfg, monkeypatch).await_count == 0
    t[0] += outbox.AFTER_BROADCAST
    monkeypatch.setattr(push, "on", lambda cfg: True)
    assert not outbox._pushes(cfg, dict(shipped) | {"pushable": 1}, "people")
    assert deliver(con, cfg, monkeypatch).await_count == 1


@pytest.mark.parametrize("first", ["credit_ask", "credit_shipped"])
def test_name_question_and_shipped_never_within_a_day_even_after_crash(thanks, first):
    con, uid, t, _ = thanks
    cid = add(con)
    credits.ship(con, cid)
    assert credits.ask(con) == 1
    t[0] += credits.GROUP
    ask, shipped = due(con, "credit_ask"), due(con, "credit_shipped")
    if first == "credit_ask":
        # The question was already in flight when the contribution was shipped.
        con.execute("UPDATE bot_outbox SET error = 'gone' WHERE kind = 'credit_shipped'")
        assert outbox._take(con, ask, False)
        t[0] += outbox.LEASE + 10
        assert outbox._credit_attempt(con, ask)
        con.execute("UPDATE bot_outbox SET error = NULL WHERE kind = 'credit_shipped'")
        second = shipped
    else:
        assert outbox._take(con, shipped, False)
        t[0] += outbox.LEASE + 10
        assert outbox._credit_attempt(con, shipped)
        second = ask
    assert outbox._held(con, second, t[0]) == t[0] + DAY
    assert outbox._credit_attempt(con, second) is None
    t[0] += DAY - 1
    assert outbox._held(con, second, t[0]) == t[0] + 1
    t[0] += 1
    assert outbox._held(con, second, t[0]) == 0
    assert outbox._credit_attempt(con, second)
    assert credits.ask(con) == 0  # the existing per-version question stays once-only


def test_pending_name_question_is_not_sent_right_after_shipment(thanks, monkeypatch):
    con, _, t, cfg = thanks
    cid = add(con)
    credits.ship(con, cid)
    credits.ask(con)
    t[0] += credits.GROUP
    assert deliver(con, cfg, monkeypatch).await_count == 1
    ask = con.execute("SELECT * FROM bot_outbox WHERE kind = 'credit_ask'").fetchone()
    assert ask["sent_at"] is None and ask["send_after"] >= t[0] + DAY


def test_switch_defaults_off_and_only_one_enables(monkeypatch):
    monkeypatch.setattr(admin.config, "_dotenv", lambda: {})
    monkeypatch.setenv("BOT_TOKEN", BOT)
    monkeypatch.setenv("TOKEN_KEY", "A" * 43 + "=")
    monkeypatch.setenv("DB_MUST_EXIST", "0")
    monkeypatch.delenv("ENABLE_CREDIT_THANKS", raising=False)
    assert not admin.config.load().enable_credit_thanks
    for value in ("", "0", "true", "1"):
        monkeypatch.setenv("ENABLE_CREDIT_THANKS", value)
        assert admin.config.load().enable_credit_thanks is (value == "1")
