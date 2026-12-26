"""Resource limits at the API and bot entry points, with synthetic accounts and no external services."""
from __future__ import annotations

import asyncio
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import httpx
import pytest

from helpers import env, ev_row, it_club, login, set_clock, tma  # noqa: F401 (env is a fixture)
from kbtu import bot, bot_dm, bot_groups, db, logic, outbox, bot_ears
from kbtu.routes import certs, studio, uploads


@pytest.fixture
def club(env):
    client, cfg = env
    president = login(client, 80, "pres")
    vice = login(client, 81, "vice")
    guest = login(client, 82, "guest")
    with closing(db.connect(cfg.db_path)) as con:
        it_club(con, president["id"], (vice["id"], "vice"))
        ev_row(con)
        con.execute("INSERT INTO ako_programs (org_id, key, kind, info) VALUES (1, 'test', 'short', '{}')")
        yield client, cfg, con, president["id"], guest["id"]


def test_shared_counter_is_atomic_and_recovers(club, monkeypatch):
    _, cfg, con, uid, other = club
    now = int(time.time())
    set_clock(monkeypatch, lambda: now)

    def reserve():
        with closing(db.connect(cfg.db_path)) as worker:
            try:
                logic.core.rate_attempt(worker, uid, "test", 1)
            except logic.ApiError as exc:
                return exc.code
            return "ok"

    with ThreadPoolExecutor(2) as workers:
        calls = [workers.submit(reserve) for _ in range(2)]
        assert sorted(call.result() for call in calls) == ["ok", "rate_limited"]
    logic.core.rate_attempt(con, other, "test", 1)
    now += 600
    assert reserve() == "ok"


@pytest.mark.parametrize(("module", "verb", "url", "kind"), [
    (studio, "PUT", "/api/events/1/doc", "document"),
    (certs, "POST", "/api/orgs/1/certs/templates", "cert_template"),
    (certs, "POST", "/api/orgs/1/certs/runs", "cert_csv"),
])
def test_upload_budget_checked_before_body(club, monkeypatch, module, verb, url, kind):
    client, _, con, uid, _ = club
    reads = []

    async def read(request, most):
        reads.append(request.url.path)
        raise logic.ApiError("bad_input")

    monkeypatch.setattr(module, "read_upload", read)
    if kind == "cert_csv":
        for _ in range(11):
            logic.core.rate_attempt(con, uid, kind, 12)
    else:
        monkeypatch.setitem(logic.core.UPLOAD_LIMIT, kind, 1)
    assert client.request(verb, url, headers=tma(82), content=b"file").status_code == 403
    assert client.request(verb, url, headers=tma(80), content=b"file").status_code == 400
    blocked = client.request(verb, url, headers=tma(80), content=b"file")
    assert blocked.status_code == 429 and blocked.json()["error"] == "rate_limited"
    assert client.request(verb, url, headers=tma(81), content=b"file").status_code == 400
    assert len(reads) == 2
    if kind == "cert_csv":  # a dry run spends no slot and needs none
        assert client.request(verb, f"{url}?dry=true", headers=tma(80), content=b"file").status_code == 400


def test_server_import_skips_the_draft_cap(club):
    _, _, con, uid, _ = club
    for _ in range(20):
        logic.core.rate_attempt(con, uid, "event_draft", 20)
    con.execute("UPDATE users SET role = 'admin' WHERE id = ?", (uid,))
    v = logic.Viewer(uid, "admin", True, staff_org=1)
    start = int(time.time()) + 86400
    body = {"title": "Session", "startsAt": start, "endsAt": start + 3600, "place": "Hall", "description": "Test", "emoji": "sparkles_3d", "color": "#2F5BEA", "seats": None}
    with pytest.raises(logic.ApiError, match="rate_limited"):
        logic.evlife.staff_create_event(con, v, 1, body)
    assert logic.evlife.staff_create_event(con, v, 1, body, "server")["id"]


def test_video_retry_returns_offset_without_reading_the_piece(club, monkeypatch):
    client, _, _, _, _ = club
    h = tma(80)
    vid = client.post("/api/videos", headers=h, json={"size": 16}).json()["id"]
    url = f"/api/videos/{vid}?at=0"
    assert client.put(url, headers=h, content=b"video").json() == {"at": 5}

    async def read(*args):
        pytest.fail("a stale offset streamed the video piece")

    monkeypatch.setattr(uploads, "read_upload", read)
    assert client.put(url, headers=h, content=b"video").json() == {"at": 5}


def test_video_completion_does_not_return_processing_quota(club, monkeypatch):
    client, _, con, _, _ = club
    monkeypatch.setitem(logic.core.UPLOAD_LIMIT, "video", 1)
    h = tma(80)
    first = client.post("/api/videos", headers=h, json={"size": 16})
    assert first.status_code == 200
    con.execute("UPDATE videos SET status = 'failed' WHERE id = ?", (first.json()["id"],))
    assert client.post("/api/videos", headers=h, json={"size": 16}).status_code == 429
    assert client.post("/api/videos", headers=tma(81), json={"size": 16}).status_code == 200


def test_deleted_event_updates_still_count_for_every_organizer(club, monkeypatch):
    client, _, con, _, guest = club
    now = int(time.time())
    set_clock(monkeypatch, lambda: now)
    con.execute("UPDATE events SET starts_at = ? WHERE id = 1", (now + 2 * 86400,))
    logic.notify(con, guest, "event_update", "upd:99")  # a pre-upgrade deletion left this reference behind
    h = tma(80)
    assert client.post("/api/events/1/registration", headers=tma(82), json={}).status_code == 200
    for i in range(logic.evextras.UPDATES_A_DAY):
        update = client.post("/api/events/1/updates", headers=h, json={"body": f"Update {i}"})
        assert update.status_code == 200
        uid = update.json()[0]["id"]
        assert uid > 99
        assert client.delete(f"/api/events/1/updates/{uid}", headers=h).status_code == 204
        assert outbox._render(con, {"kind": "event_update", "ref": f"upd:{uid}", "lang": "en", "user_id": guest}) is None
    denied = client.post("/api/events/1/updates", headers=tma(81), json={"body": "Another update"})
    assert denied.status_code == 429
    assert client.get("/api/events/1", headers=h).json()["updates"] == []
    assert all(row["author_id"] is None and not row["body"].strip() for row in con.execute("SELECT author_id, body FROM event_updates"))
    assert outbox._render(con, {"kind": "event_update", "ref": "upd:99", "lang": "en", "user_id": guest}) is None
    now += 86400
    assert client.post("/api/events/1/updates", headers=tma(81), json={"body": "Tomorrow's update"}).status_code == 200


def test_guest_preview_quota_commits_while_the_list_rolls_back(club):
    client, _, con, uid, _ = club
    for _ in range(39):
        logic.core.rate_attempt(con, uid, "guest_list_preview", 40)
    url, h = "/api/events/1/guest-list", tma(80)
    rows = [["Test Guest", "", "", "", ""]]
    assert client.post(url, headers=h, json={"rows": rows}).status_code == 200
    assert con.execute("SELECT COUNT(*) FROM event_guests").fetchone()[0] == 0
    assert client.post(url, headers=h, json={"rows": rows}).status_code == 429
    assert client.post(url, headers=h, json={"rows": rows, "save": True}).status_code == 200


def test_registration_limit_retains_safe_retry_and_cancellation(club):
    client, _, con, _, uid = club
    ev_row(con, id=2)
    h = tma(82)
    url = "/api/events/1/registration"
    assert client.post(url, headers=h, json={}).status_code == 200
    for _ in range(15):
        logic.core.rate_attempt(con, uid, "event_registration", 16)
    assert client.post(url, headers=h, json={}).status_code == 200
    assert client.post("/api/events/2/registration", headers=h, json={}).status_code == 429
    assert client.delete(url, headers=h).status_code == 200
    assert con.execute("SELECT status FROM registrations WHERE user_id = ?", (uid,)).fetchone()[0] == "cancelled"


@pytest.mark.parametrize(("action", "cap", "url", "body", "expected"), [
    ("prepared_share", 60, "/api/share", {"kind": "ev", "id": 1}, "savePreparedInlineMessage"),
    ("telegram_file", 30, "/api/orgs/1/members/export", {}, "sendDocument"),
])
def test_telegram_api_calls_stop_when_the_budget_is_used(club, monkeypatch, action, cap, url, body, expected):
    client, _, con, uid, _ = club
    methods = []

    async def telegram(_cfg, _http, method, data, files=None):
        methods.append(method)
        return httpx.Response(200, json={"ok": True, "result": {"id": "test"}})

    monkeypatch.setattr(bot, "_tg", telegram)
    for _ in range(cap - 1):
        logic.core.rate_attempt(con, uid, action, cap)
    first = client.post(url, headers=tma(80), json=body)
    assert first.status_code in (200, 204)
    assert client.post(url, headers=tma(80), json=body).status_code == 429
    assert methods == [expected]
    if expected == "sendDocument":
        assert con.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'members_export'").fetchone()[0] == 1


def test_report_burst_stops_before_a_snapshot_or_notice(club):
    _, _, con, _, uid = club
    for _ in range(19):
        logic.core.forum_report_attempt(con, uid)
    accepted, _ = logic.tgcomments.report(con, 82, -1, 10, 80, "Test comment", None)
    assert accepted == "ok"
    with pytest.raises(logic.ApiError, match="rate_limited"):
        logic.tgcomments.report(con, 82, -1, 11, 81, "Another comment", None)
    assert con.execute("SELECT COUNT(*) FROM tgc_comments").fetchone()[0] == 1
    assert con.execute("SELECT COUNT(*) FROM bot_outbox WHERE kind = 'tgc_report_ok'").fetchone()[0] == 1


def test_bot_group_commands_share_a_sender_budget_across_chats(club, monkeypatch):
    _, cfg, con, _, _ = club
    sent = []

    async def send(_cfg, _http, body):
        sent.append(body["chat_id"])

    monkeypatch.setitem(bot.BOT_PER_MINUTE, "group_hello", 1)
    monkeypatch.setattr(bot_groups, "_send", send)

    async def go():
        for chat, sender in ((-1, 80), (-2, 80), (-2, 81)):
            await bot_groups._group(cfg, None, con, {"chat": {"id": chat}, "from": {"id": sender},
                "date": int(time.time()), "text": f"/start@{cfg.bot_username}"})

    asyncio.run(go())
    assert sent == [-1, -2]


def test_private_command_flood_leaves_receipts_and_support_available(club, monkeypatch):
    _, cfg, _, _, _ = club
    calls, incoming = [], []
    monkeypatch.setitem(bot.BOT_PER_MINUTE, "private", 1)
    monkeypatch.setattr(bot, "_stop", None)
    monkeypatch.setattr(bot_ears, "_replay", None)

    async def take(_cfg, _http, _con, msg, **kwargs):
        calls.append(("receipt", msg["chat"]["id"]))

    monkeypatch.setattr(bot_dm, "_receipt", take)
    for i, fields in enumerate(({"text": "/start"}, {"text": "/chat"}, {"text": "/paysupport"},
                                {"photo": [{"file_id": "test", "file_size": 10}]})):
        incoming.append({"update_id": i, "message": {"message_id": i, "date": int(time.time()),
            "chat": {"id": 82, "type": "private"}, "from": {"id": 82}, **fields}})

    def telegram(request):
        method = request.url.path.rsplit("/", 1)[-1]
        if method == "getUpdates":
            return httpx.Response(200, json={"ok": True, "result": incoming})
        calls.append((method, None))
        return httpx.Response(200, json={"ok": True})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(telegram)) as http:
            return await bot_ears.hear(cfg, http, 0)

    assert asyncio.run(go()) == 4
    assert calls == [("sendMessage", None), ("sendMessage", None), ("receipt", 82)]


def test_forwarded_announcements_skip_the_private_minute_cap(club, monkeypatch):
    _, cfg, _, _, _ = club
    taken, sent = [], []
    monkeypatch.setitem(bot.BOT_PER_MINUTE, "private", 1)
    monkeypatch.setattr(bot, "_stop", None)
    monkeypatch.setattr(bot_ears, "_replay", None)
    monkeypatch.setattr(bot_dm, "announcement", lambda msg: bool(msg.get("forward_origin")))

    async def forward(_cfg, _http, _con, msg, pick=None):
        taken.append(msg["message_id"])

    monkeypatch.setattr(bot_dm, "_forward", forward)
    post = {"forward_origin": {"type": "channel", "chat": {"id": -100}, "message_id": 1, "date": 1}, "text": "post"}
    incoming = [{"update_id": i, "message": {"message_id": i, "date": int(time.time()),
        "chat": {"id": 80, "type": "private"}, "from": {"id": 80}, **fields}}
        for i, fields in enumerate([post] * 5 + [{"text": "/start"}, {"text": "/chat"}])]

    def telegram(request):
        method = request.url.path.rsplit("/", 1)[-1]
        if method == "getUpdates":
            return httpx.Response(200, json={"ok": True, "result": incoming})
        sent.append(method)
        return httpx.Response(200, json={"ok": True})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(telegram)) as http:
            return await bot_ears.hear(cfg, http, 0)

    assert asyncio.run(go()) == 7
    assert taken == [0, 1, 2, 3, 4]  # every post of the batch reaches the forward
    assert sent == ["sendMessage"]   # the cap still holds for typed commands


def test_receipt_selection_survives_callback_quota(club, monkeypatch):
    _, cfg, con, _, _ = club
    calls = []

    async def take(_cfg, _http, _con, msg, eid, again):
        calls.append((msg["chat"]["id"], eid, again))

    monkeypatch.setattr(bot_dm, "_receipt", take)
    monkeypatch.setitem(bot.BOT_PER_MINUTE, "callback", 1)
    assert bot._bot_room("callback", 82)
    original = {"chat": {"id": 82, "type": "private"}, "from": {"id": 82},
                "photo": [{"file_id": "test", "file_size": 10}]}
    tap = {"id": "tap", "from": {"id": 82}, "data": "rc:1", "message": {"reply_to_message": original}}
    asyncio.run(bot_dm._tapped(cfg, None, con, tap, True))
    assert calls == [(82, 1, True)]
