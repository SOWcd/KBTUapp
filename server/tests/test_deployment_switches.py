"""Deployment switches for the KBTU-specific server areas."""
from __future__ import annotations

import asyncio
import base64
import json
from dataclasses import replace
from pathlib import Path
from unittest.mock import AsyncMock, Mock

from fastapi.testclient import TestClient

from helpers import BOT, env, login, tma  # noqa: F401  (env is a fixture)
from kbtu import app, bot_dm, config, logic, outbox, outbox_chores


SWITCHES = ("enable_timetable", "enable_campus_map", "enable_kri", "enable_forum", "enable_kbtu_signin")


def test_config_defaults_and_env_overrides(monkeypatch):
    monkeypatch.setattr(config, "_dotenv", lambda: {})
    monkeypatch.setenv("BOT_TOKEN", BOT)
    monkeypatch.setenv("TOKEN_KEY", base64.b64encode(b"0" * 32).decode())
    monkeypatch.setenv("FORUM", "founder")
    monkeypatch.setenv("FORUM_CHANNEL", "-1001")
    monkeypatch.setenv("FORUM_GROUP", "-1002")
    for name in SWITCHES:
        monkeypatch.delenv(name.upper(), raising=False)
    cfg = config.load()
    assert all(getattr(cfg, name) for name in SWITCHES)
    assert (cfg.forum_founder, cfg.forum_channel, cfg.tgc_chat, cfg.forum_group) == (True, -1001, -1002, -1002)
    for name in SWITCHES:
        with monkeypatch.context() as m:
            m.setenv(name.upper(), "0")
            off = config.load()
            assert [key for key in SWITCHES if not getattr(off, key)] == [name]
            if name == "enable_forum":
                assert not (off.forum or off.forum_founder or off.forum_channel or off.tgc_chat or off.forum_group or off.subjects_file)


def test_forum_group_default_and_legacy_env(monkeypatch):
    monkeypatch.setattr(config, "_dotenv", lambda: {})
    monkeypatch.setenv("BOT_TOKEN", BOT)
    monkeypatch.setenv("TOKEN_KEY", base64.b64encode(b"0" * 32).decode())
    monkeypatch.delenv("ENABLE_FORUM", raising=False)
    monkeypatch.delenv("FORUM_GROUP", raising=False)
    monkeypatch.delenv("TG_COMMENTS_CHAT", raising=False)
    cfg = config.load()
    assert cfg.forum_group == cfg.tgc_chat == 0
    assert replace(cfg, forum_group=-1002).forum_group == -1002
    assert replace(cfg, forum_group=-1002, enable_forum=False).forum_group == 0
    monkeypatch.setenv("TG_COMMENTS_CHAT", "-1003")
    cfg = config.load()
    assert cfg.forum_group == cfg.tgc_chat == -1003
    monkeypatch.setenv("FORUM_GROUP", "-1002")
    cfg = config.load()
    assert cfg.forum_group == cfg.tgc_chat == -1002


def test_disabled_routes_return_404_before_auth_and_body_parsing(env, monkeypatch):
    c, cfg = env
    login(c, 1, "ann")
    cfg = replace(cfg, board="all", forum=True, forum_channel=-1001, tgc_chat=-1002, enable_penpal=True, enable_chess_tournaments=True, enable_mc_smp=True, enable_mutual_names=True)
    on = TestClient(app.create(cfg))
    headers = tma(1)
    assert on.get("/api/me/schedule", headers=headers).status_code == 200
    assert on.get("/api/map/graph", headers=headers).status_code == 200
    assert on.delete("/api/assistant/google", headers=headers).status_code == 200
    assert on.get("/api/forum-posts/revealed", headers=headers).status_code == 200
    assert on.post("/api/ms/start", headers=headers).status_code == 200
    assert on.get("/ms.html").status_code == 200
    assert on.get("/api/chess/tournaments", headers=headers).status_code != 404  # on: the route answers (students only)
    assert "off" not in on.get("/api/me", headers=headers).json()  # nothing switched off: the answer as it always was

    index = Mock(side_effect=AssertionError("disabled KRI opened the document index"))
    monkeypatch.setattr(app.docs, "Index", index)
    off = TestClient(app.create(replace(cfg, docs="fts", enable_chess_tournaments=False, enable_mc_smp=False, **dict.fromkeys(SWITCHES, False))))
    # the app hides these areas' tabs and rows by this list
    assert off.get("/api/me", headers=headers).json()["off"] == ["timetable", "map", "assistant", "forum", "portal", "chessTournaments", "mc"]
    for method, path in (
        ("GET", "/api/me/schedule"), ("DELETE", "/api/me/schedule"),
        ("GET", "/api/map/graph"), ("GET", "/api/map/rooms"), ("GET", "/api/map/flaws/mine"),
        ("POST", "/api/map/flaws/1/done"),
        ("POST", "/api/assistant"), ("POST", "/api/assistant/google"), ("DELETE", "/api/assistant/google"),
        ("POST", "/api/assistant/vote"), ("POST", "/api/assistant/stream"),
        ("GET", "/api/forum/me"), ("POST", "/api/forum-posts"), ("GET", "/api/forum-posts/feed/page"),
        ("POST", "/api/forum-edits/1/mod"), ("DELETE", "/api/forum-replies/1"), ("GET", "/api/subjects"),
        ("POST", "/api/me/tg-comment"),
        ("POST", "/api/ms/start"), ("GET", "/api/ms/verifier"), ("POST", "/api/ms/finish"),
        ("POST", "/api/ms/release"), ("POST", "/api/ms/claim"), ("POST", "/api/kbtu/manual"),
        ("GET", "/ms/go"), ("GET", "/ms.html"),
        ("GET", "/api/chess/tournaments"), ("POST", "/api/chess/tournaments/start"), ("GET", "/api/mc"), ("PUT", "/api/mc"),
    ):
        r = off.request(method, path, headers={"Content-Type": "application/json"}, content="{")
        assert r.status_code == 404, (method, path, r.text)
    index.assert_not_called()

    assert off.post("/api/share", headers=headers, json={"kind": "fp", "id": 1}).status_code == 404
    assert off.post("/api/reports", headers=headers, json={"target": "fpost", "id": 1}).status_code == 404
    assert off.get("/api/me", headers=headers).json()["consentNow"] == logic.CONSENT
    assert off.post("/api/roster/seen", headers=headers).status_code == 204
    assert off.get("/api/web/telegram", params={"state": "s" * 32}).status_code == 200


def test_disabled_timetable_import_skips_the_student_lookup(env, monkeypatch):
    _, cfg = env
    lookup = Mock(side_effect=AssertionError("disabled timetable looked up the sender"))
    monkeypatch.setattr(bot_dm, "_student", lookup)
    assert asyncio.run(bot_dm._schedule(replace(cfg, enable_timetable=False), None, None, {"chat": {"type": "private", "id": 1}})) is None
    lookup.assert_not_called()


def test_timetable_import_does_not_sync_identity_when_signin_is_off(env, con, monkeypatch):
    c, cfg = env
    me = login(c, 1, "ann")
    sync = Mock(side_effect=AssertionError("disabled sign-in synced the portal identity"))
    monkeypatch.setattr(bot_dm, "_page_sid", sync)
    page = (Path(__file__).parent / "fixtures" / "portal_week.html").read_bytes()
    http = Mock(get=AsyncMock(side_effect=[
        Mock(json=lambda: {"result": {"file_path": "week.html"}}), Mock(content=page),
    ]))
    msg = {"chat": {"type": "private", "id": 1}, "document": {"file_name": "week.html", "file_id": "week"}}
    assert asyncio.run(bot_dm._schedule(replace(cfg, enable_kbtu_signin=False), http, con, msg))
    assert any(lesson["subject"] == "Imaginary Algebra" for lesson in logic.schedule(con, logic.Viewer(me["id"], "user", True)))
    sync.assert_not_called()


def test_kri_omits_disabled_schedule_and_map(env, con):
    c, _ = env
    me = login(c, 1, "ann")
    statements = []
    con.set_trace_callback(statements.append)
    msgs, allowed = logic.assistant.prompt(con, logic.Viewer(me["id"], "user", True), {"q": "Where is my class?"}, "en",
                                           timetable=False, campus_map=False)
    assert not any("schedule_classes" in sql or "campus_places" in sql for sql in statements)
    assert "The timetable is unavailable." in msgs[1]["content"]
    reply = json.dumps({"text": "Here.", "actions": [{"type": "timetable"}, {"type": "map"}]})
    assert logic.assistant.answer(reply, allowed)["actions"] == []


def test_disabled_forum_skips_channel_and_contact_jobs(env, monkeypatch):
    _, cfg = env
    tick, posts, offers = AsyncMock(), AsyncMock(), AsyncMock()
    monkeypatch.setattr(outbox_chores.tgc, "tick", tick)
    monkeypatch.setattr(outbox_chores.tgc, "post_tick", posts)
    monkeypatch.setattr(outbox_chores, "_withdrawn_offers", offers)
    monkeypatch.setattr(outbox_chores, "_chores", Mock())
    monkeypatch.setattr(outbox_chores, "offsite_round", Mock())
    monkeypatch.setattr(outbox_chores, "post_channel", AsyncMock())
    monkeypatch.setattr(outbox_chores, "_userpics", AsyncMock())
    monkeypatch.setattr(logic, "_once", lambda *args: False)
    cfg = replace(cfg, forum_channel=-1001, tgc_chat=-1002)
    asyncio.run(outbox.send_due(cfg, None))
    for job in (tick, posts, offers):
        job.assert_awaited_once()
    asyncio.run(outbox.send_due(replace(cfg, enable_forum=False), None))
    for job in (tick, posts, offers):
        job.assert_awaited_once()


def test_disabled_forum_ignores_the_elective_card_tap(env, con, monkeypatch):
    c, cfg = env
    me = login(c, 1, "ann")
    tg = AsyncMock()
    monkeypatch.setattr(bot_dm, "_tg", tg)
    tg_id = con.execute("SELECT tg_id FROM users WHERE id = ?", (me["id"],)).fetchone()[0]
    cq = {"id": "q", "from": {"id": tg_id}, "data": "an:y", "message": {"message_id": 5, "chat": {"id": tg_id, "type": "private"}}}
    asyncio.run(bot_dm._tapped(replace(cfg, enable_forum=False), None, con, cq))
    assert con.execute("SELECT announce_ok FROM users WHERE id = ?", (me["id"],)).fetchone()[0] is None
    assert [call.args[2] for call in tg.await_args_list] == ["answerCallbackQuery"]
    asyncio.run(bot_dm._tapped(cfg, None, con, cq))
    assert con.execute("SELECT announce_ok FROM users WHERE id = ?", (me["id"],)).fetchone()[0] == 1
