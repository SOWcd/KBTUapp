"""The bot and Settings share notification switches, and Admin gets only aggregate counts."""
from __future__ import annotations

import asyncio
import dataclasses
import json

import httpx
import pytest

from kbtu import admin_messages, bot, bot_dm, logic, outbox, outbox_chores, texts
from kbtu.logic import notifications
from test_core import env, login, tma  # noqa: F401  (env: the fixture)


def test_feedback_from_delivery_to_admin(env, con, monkeypatch):
    c, cfg = env
    uid = login(c, 10, "ann")["id"]
    admin = login(c, 11, "ben")["id"]
    con.execute("UPDATE users SET can_dm = 1, lang = 'kk' WHERE id = ?", (uid,))
    con.execute("UPDATE users SET role = 'admin' WHERE id = ?", (admin,))
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (1, 'it', 'club', 'IT Club', 'IT', 'laptop_3d', 0)")
    sent_at = logic.now()
    con.execute("""INSERT INTO events (id, org_id, status, title, place, starts_at, ends_at, emoji, color, created_at, updated_at)
        VALUES (5, 1, 'published', 'Demo', '305', ?, ?, 'laptop_3d', '#3B6BFF', 0, 0)""", (sent_at + 86400, sent_at + 90000))  # an end: a queued rating ask isn't deferred
    con.execute("INSERT INTO registrations (event_id, user_id, status, ticket_code, created_at, updated_at) VALUES (5, ?, 'going', 'T-DEMO', 0, 0)", (uid,))
    monkeypatch.setattr(outbox_chores, "_chores", lambda *_: None)

    messages, edits = [], []
    def telegram(request):
        method = request.url.path.rsplit("/", 1)[-1]
        body = json.loads(request.content)
        if method == "sendMessage":
            msg = {**body, "chat": {"type": "private", "id": 10}, "message_id": len(messages) + 1, "date": sent_at}
            messages.append(msg)
            return httpx.Response(200, json={"ok": True, "result": msg})
        if method.startswith("editMessage"):
            edits.append((method, body))
        return httpx.Response(200, json={"ok": True})

    async def send():
        async with httpx.AsyncClient(transport=httpx.MockTransport(telegram)) as http:
            await outbox.send_due(cfg, http)

    def tap(message, data, who=10):
        async def go():
            async with httpx.AsyncClient(transport=httpx.MockTransport(telegram)) as http:
                await bot_dm._tapped(cfg, http, con, {"id": "tap", "from": {"id": who}, "message": message, "data": data})
        asyncio.run(go())

    key = "nBroadcasts"
    settings = lambda: c.get("/api/me", headers=tma(10)).json()["settings"]  # noqa: E731
    con.execute("INSERT INTO posts (id, org_id, title, created_at) VALUES (1, 1, 'News', ?)", (sent_at,))
    logic.notify(con, uid, "broadcast", "post:1")
    asyncio.run(send())
    card, = messages
    app, feedback = card["reply_markup"]["inline_keyboard"]
    assert app[0]["url"].endswith("startapp=news")
    off, = feedback  # an announcement: only "Don't send these", no "Useful" (Nov 23)
    assert off["text"] == texts.bot_message("kk", "feedback_off")[0]
    off = off["callback_data"]
    assert len(off) <= 64

    tap(card, off, who=11)
    assert not edits and settings()[key]
    tap(card, off)
    tap(card, off)
    assert len(edits) == 1 and not settings()[key] and settings()["nRemind"]
    _, muted = edits[-1]
    status, undo_label = texts.bot_message("kk", "feedback_disabled")
    assert muted["text"].endswith(status)
    assert muted["reply_markup"]["inline_keyboard"][0] == app
    undo, = muted["reply_markup"]["inline_keyboard"][1]
    assert undo["text"] == undo_label

    # Optional reminders and rating asks get the off row; door and seat alerts remain required.
    logic.notify(con, uid, "remind_2h", f"event:5:{sent_at + 86400}")
    logic.notify(con, uid, "rate", "rate:5")
    logic.notify(con, uid, "door_open", "event:5")
    logic.notify(con, uid, "seat_free", "event:5")
    asyncio.run(send())
    assert len(messages) == 5
    assert [len(m["reply_markup"]["inline_keyboard"]) for m in messages[1:]] == [2, 2, 1, 1]

    tap({**card, **muted}, undo["callback_data"])
    assert settings()[key]
    assert edits[-1][1]["text"].endswith(texts.bot_message("kk", "feedback_enabled")[0])
    # A restart can replay older callbacks with their original keyboards; an old card's "Useful" does nothing.
    bot_dm._feedback_edits.clear()
    count = len(edits)
    tap(card, off.replace("nf:off:", "nf:useful:"))
    assert len(edits) == count
    tap(card, off)
    assert settings()[key]
    assert tuple(logic.one(con, "SELECT sent, turned_off FROM notification_days WHERE category = ?", key)) == (1, 1)
    assert c.get("/api/admin/stats", headers=tma(10)).status_code == 403
    result = c.get("/api/admin/stats", headers=tma(11)).json()["notificationCounts"]
    assert next(r for r in result if r["category"] == key) == {"category": key, "sent": 1, "turnedOff": 1}

    assert c.patch("/api/me", headers=tma(10), json={key: False}).status_code == 200
    con.execute("INSERT INTO posts (id, org_id, title, created_at) VALUES (2, 1, 'More', ?)", (sent_at,))
    logic.notify(con, uid, "broadcast", "post:2")
    asyncio.run(send())
    assert len(messages) == 5
    assert logic.one(con, "SELECT error FROM bot_outbox WHERE kind = 'broadcast' ORDER BY id DESC")[0] == "gone"
    con.close()


@pytest.mark.parametrize("kind", ["fch_hot", "fch_reactions"])
def test_forum_activity_muted_in_one_tap(env, con, monkeypatch, kind):
    c, cfg = env
    cfg = dataclasses.replace(cfg, forum_channel=-100555)
    author, reader = login(c, 10, "ann")["id"], login(c, 11, "ben")["id"]
    t = logic.now()
    uid, tg_id, ref = (reader, 11, "fh:1") if kind == "fch_hot" else (author, 10, "fr:1")
    con.execute("UPDATE users SET can_dm = 1 WHERE id = ?", (uid,))
    con.execute("INSERT INTO fchan_posts (id, user_id, body, status, tg_msg, created_at, posted_at) VALUES (1, ?, 'Post', 'live', 40, ?, ?)", (author, t, t))
    for i in range(3):  # hot: three commenters in the hour
        who = login(c, 20 + i, f"w{i}")["id"]
        con.execute("INSERT INTO fchan_comments (msg_id, post_id, user_id, at) VALUES (?, 1, ?, ?)", (100 + i, who, t))
    con.execute("UPDATE fchan_posts SET reactions = ?", (json.dumps({"\U0001f44d": 5}),))
    con.execute("INSERT INTO bot_outbox (user_id, kind, ref, payload, send_after) VALUES (?, ?, ?, ?, ?)", (uid, kind, ref, json.dumps({"n": 5}), t))
    monkeypatch.setattr(outbox_chores, "_chores", lambda *_: None)
    calls = []

    def telegram(request):
        calls.append((request.url.path.rsplit("/", 1)[-1], json.loads(request.content)))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(telegram)) as http:
            await outbox.send_due(cfg, http)
            sent = next(b for m, b in calls if m == "sendMessage" and b["chat_id"] == tg_id)
            card = {**sent, "chat": {"type": "private", "id": tg_id}, "message_id": 1, "date": t}
            opens, (off,) = sent["reply_markup"]["inline_keyboard"]
            assert opens[0]["url"].endswith("startapp=fp_1")
            await bot_dm._tapped(cfg, http, con, {"id": "tap", "from": {"id": tg_id}, "message": card, "data": off["callback_data"]})
    asyncio.run(go())
    lang = logic.one(con, "SELECT lang FROM users WHERE id = ?", uid)[0]
    assert next(b for m, b in calls if m == "editMessageText")["text"].endswith(texts.bot_message(lang, "feedback_disabled")[0])
    assert not c.get("/api/me", headers=tma(tg_id)).json()["settings"]["nForumHot"]
    assert logic.one(con, "SELECT turned_off FROM notification_days WHERE category = 'nForumHot'")[0] == 1
    con.close()


def test_preference_undo_respects_subsequent_settings_changes(env, con):
    c, cfg = env
    login(c, 10, "ann")
    key, now = "nBroadcasts", logic.now()
    # A callback can precede the database acknowledgement of the Telegram send.
    assert notifications.switch_from_chat(con, 10, key, False, "first", now) == ("ru", False, True)
    notifications.delivered(con, key, now)
    for on in (True, False):
        assert c.patch("/api/me", headers=tma(10), json={key: on}).json()["settings"][key] == on
    assert notifications.switch_from_chat(con, 10, key, True, "first", now) == ("ru", False, False)
    assert not c.get("/api/me", headers=tma(10)).json()["settings"][key]
    assert tuple(logic.one(con, "SELECT sent, turned_off FROM notification_days")) == (1, 1)
    assert not any(r["sent"] for r in notifications.summary(con, now + 30 * 86400))
    assert not list(con.execute("PRAGMA foreign_key_list(notification_days)"))
    con.close()


@pytest.mark.parametrize("lang", ["ru", "kk", "en"])
@pytest.mark.parametrize("key", notifications.CATEGORIES)
def test_every_optional_kind_uses_its_settings_switch(env, con, monkeypatch, lang, key):
    """Exercise the shared delivery keyboard and callback, after each feature's eligibility/render step."""
    c, cfg = env
    cfg = dataclasses.replace(cfg, enable_penpal=True, forum_channel=-100555)
    uid = login(c, 10, "ann")["id"]
    con.execute("UPDATE users SET can_dm = 1, lang = ? WHERE id = ?", (lang, uid))
    assert c.patch("/api/me", headers=tma(10), json={key: True}).status_code == 200
    before = c.get("/api/me", headers=tma(10)).json()["settings"]
    app = [{"text": "Open", "url": f"https://t.me/{cfg.bot_username}?startapp=me"}]
    actions = [{"text": "Yes", "callback_data": "ee:1:y"}, {"text": "Still on", "callback_data": "ee:1:n"}]
    monkeypatch.setattr(outbox, "_take", lambda *_: ("Template", None, [app, actions]))
    monkeypatch.setattr(outbox.chess, "invitation_sender", lambda *_: "Friend")
    monkeypatch.setattr(outbox.chess, "game_notice_allowed", lambda *_: True)
    monkeypatch.setattr(outbox.gpaquest_notices, "allowed", lambda *_: True)  # the game's yes, a tester (test_gpaquest_notices.py)
    messages, edits = [], []
    sent_at = logic.now()

    def telegram(request):
        method = request.url.path.rsplit("/", 1)[-1]
        body = json.loads(request.content)
        if method == "sendMessage":
            messages.append({**body, "chat": {"type": "private", "id": 10},
                             "message_id": len(messages) + 1, "date": sent_at})
        elif method == "editMessageText":
            edits.append(body)
        return httpx.Response(200, json={"ok": True})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(telegram)) as http:
            async def send(body, _):
                return await outbox._send(cfg, http, body)

            async def tap(card, data):
                await bot_dm._tapped(cfg, http, con, {"id": "tap", "from": {"id": 10}, "message": card, "data": data})

            for kind in notifications.CATEGORIES[key][1]:
                if kind == "app_broadcast":  # its existing off vote also works on photo captions
                    continue
                logic.notify(con, uid, kind, "test:1")
                m = next(dict(row) for row in outbox._due(con) if row["kind"] == kind)

                async def deliver():
                    await outbox._deliver(cfg, http, con, m, asyncio.Lock(), asyncio.Event(), send, asyncio.Lock(), None)

                await deliver()
                card = messages[-1]
                *links, (off,) = card["reply_markup"]["inline_keyboard"]
                assert links == bot.paint([app, actions]), kind
                assert off["text"] == texts.bot_message(lang, "feedback_off")[0]
                assert off["callback_data"].startswith(f"nf:off:{key}:")
                assert len(off["callback_data"].encode()) <= 64
                await tap(card, off["callback_data"])
                assert c.get("/api/me", headers=tma(10)).json()["settings"] == {**before, key: False}
                muted = edits[-1]
                assert muted["text"].endswith(texts.bot_message(lang, "feedback_disabled")[0])
                assert muted["reply_markup"]["inline_keyboard"][:-1] == links
                count = len(messages)
                await deliver()
                assert len(messages) == count, kind  # an already rendered card cannot bypass the switch
                undo = muted["reply_markup"]["inline_keyboard"][-1][0]
                assert undo["text"] == texts.bot_message(lang, "feedback_disabled")[1]
                await tap({**card, **muted}, undo["callback_data"])
                assert c.get("/api/me", headers=tma(10)).json()["settings"] == before
                assert edits[-1]["text"].endswith(texts.bot_message(lang, "feedback_enabled")[0])
                await deliver()
                assert len(messages) == count + 1, kind

    asyncio.run(go())


def test_required_notifications_never_offer_a_mute(env, con, monkeypatch):
    c, cfg = env
    uid = login(c, 10, "ann")["id"]
    con.execute("UPDATE users SET can_dm = 1 WHERE id = ?", (uid,))
    assert c.patch("/api/me", headers=tma(10), json={key: False for key in notifications.CATEGORIES}).status_code == 200
    # Real queue eligibility and delivery, with only the domain-specific template rendering stubbed.
    monkeypatch.setattr(outbox, "_render", lambda *_: ("Required notice", "Open", "me"))
    required = ("going_ok", "seat_free", "door_open", "event_cancelled", "event_changed", "receipt_rejected",
                "donation_confirmed", "donation_rejected", "web_login", "account_moved", "sid_check", "delete_soon",
                "penpal_reported", "santa_reported", "event_reported")
    for kind in required:
        assert kind not in notifications.CATEGORY_OF
        logic.notify(con, uid, kind, "test:1")
    messages = []

    def telegram(request):
        messages.append(json.loads(request.content))
        return httpx.Response(200, json={"ok": True})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(telegram)) as http:
            await outbox._batch(cfg, http, con, outbox._due(con))

    asyncio.run(go())
    assert len(messages) == len(required)
    assert all(len(m["reply_markup"]["inline_keyboard"]) == 1 for m in messages)
    assert not any("nf:" in json.dumps(m) for m in messages)


@pytest.mark.parametrize("lang", ["ru", "kk", "en"])
def test_broadcast_off_stops_queued_sends_and_invalidates_old_undo(env, con, monkeypatch, lang):
    c, cfg = env
    uid = login(c, 10, "ann")["id"]
    con.execute("UPDATE users SET can_dm = 1, lang = ?, role = 'admin', is_founder = 1 WHERE id = ?", (lang, uid))
    monkeypatch.setattr(outbox_chores, "_chores", lambda *_: None)
    messages = []
    url = f"https://t.me/{cfg.bot_username}?startapp=me"

    def telegram(request):
        if request.url.path.endswith("/sendMessage"):
            messages.append({**json.loads(request.content), "chat": {"type": "private", "id": 10},
                             "message_id": len(messages) + 1, "date": logic.now()})
        return httpx.Response(200, json={"ok": True})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(telegram)) as http:
            logic.notify(con, uid, "app_broadcast", "app_home", json.dumps({"url": url}))
            await outbox.send_due(cfg, http)
            card, = messages
            off = card["reply_markup"]["inline_keyboard"][-1][-1]
            assert off["text"] == texts.bot_message(lang, "vote_0")[0]
            # A second announcement is already queued when another card turns broadcasts off.
            logic.notify(con, uid, "app_broadcast", "play_live", json.dumps({"url": url}))
            assert notifications.switch_from_chat(con, 10, "nBroadcasts", False, "old-card", logic.now()) == (lang, False, True)
            await bot_dm._tapped(cfg, http, con, {"id": "tap", "from": {"id": 10}, "message": card, "data": off["callback_data"]})
            assert notifications.switch_from_chat(con, 10, "nBroadcasts", True, "old-card", logic.now()) == (lang, False, False)
            assert not c.get("/api/me", headers=tma(10)).json()["settings"]["nBroadcasts"]
            await outbox.send_due(cfg, http)
            assert len(messages) == 1
            assert logic.one(con, "SELECT error FROM bot_outbox WHERE kind = 'app_broadcast' AND ref = 'play_live'")[0] == "gone"
            # An explicitly requested owner preview still works, without enabling the preference.
            admin_messages._broadcast(con, "app_home", url, "10")
            await outbox.send_due(cfg, http)
            assert len(messages) == 2
            assert not c.get("/api/me", headers=tma(10)).json()["settings"]["nBroadcasts"]

    asyncio.run(go())


@pytest.mark.parametrize("payload", ["{", "[]", "null"])
def test_malformed_broadcast_preview_is_retired(env, con, payload):
    c, _ = env
    uid = login(c, 10, "ann")["id"]
    con.execute("UPDATE users SET can_dm = 1 WHERE id = ?", (uid,))
    logic.notify(con, uid, "app_broadcast", "app_home", payload)
    m = next(row for row in outbox._due(con) if row["kind"] == "app_broadcast")
    assert outbox._take(con, m, True) is None
    assert logic.one(con, "SELECT error FROM bot_outbox WHERE id = ?", m["id"])[0].startswith("render:")
