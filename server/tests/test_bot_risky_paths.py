"""Bot callback boundaries: recipient, repeated tap, stale button and blocked account. Synthetic data only."""
import asyncio
from collections import OrderedDict
import json
from unittest.mock import AsyncMock, Mock

import httpx
import pytest

from kbtu import bot, bot_ears, bot_dm, logic, receipt, texts
from kbtu.logic import notifications
from helpers import env, ev_row, login, _paid, tma, uid_of  # noqa: F401 (env is a fixture)


@pytest.fixture(autouse=True)
def _memory(monkeypatch):
    monkeypatch.setattr(bot, "_stop", None)
    monkeypatch.setattr(bot, "_stop_by", float("inf"))
    monkeypatch.setattr(bot_ears, "_replay", None)
    monkeypatch.setattr(bot_dm, "_feedback_edits", OrderedDict())


class Telegram:
    """Only Bot API traffic is accepted; file bytes stand in for the receipt parser's input."""

    def __init__(self):
        self.calls, self.downloads, self.updates = [], [], []
        self.edit_status = 200

    def __call__(self, request):
        assert request.url.host == "api.telegram.org"
        method = request.url.path.rsplit("/", 1)[-1]
        if method == "getUpdates":
            offset = int(request.url.params["offset"])
            return httpx.Response(200, json={"ok": True, "result": [u for u in self.updates if u["update_id"] >= offset]})
        if request.method == "GET":
            self.downloads.append(str(request.url))
            if method == "getFile":
                assert request.url.params["file_id"] == "synthetic-receipt"
                return httpx.Response(200, json={"ok": True, "result": {"file_path": "receipts/test.pdf"}})
            assert request.url.path.endswith("/receipts/test.pdf")
            return httpx.Response(200, content=b"synthetic receipt")
        self.calls.append((method, json.loads(request.content)))
        status = self.edit_status if method == "editMessageText" else 200
        return httpx.Response(status, json={"ok": status == 200, "result": {"message_id": 900}})


def _message(who=10, mid=40, **fields):
    return {"message_id": mid, "date": logic.now(), "chat": {"id": who, "type": "private"},
            "from": {"id": who, "language_code": "en"}, **fields}


def _callback(data, message, who=10, qid="tap"):
    return {"id": qid, "from": {"id": who}, "data": data, "message": message}


def _tap(cfg, con, telegram, *queries):
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(telegram)) as http:
            for query in queries:
                await bot_dm._tapped(cfg, http, con, query)
    asyncio.run(go())


def _hear(cfg, telegram):
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(telegram)) as http:
            return await bot_ears.hear(cfg, http, 0)
    return asyncio.run(go())


def _snapshot(con, *tables):
    return {table: [tuple(row) for row in con.execute(f"SELECT * FROM {table} ORDER BY 1")] for table in tables}


@pytest.fixture
def paid(env, con, monkeypatch):
    c, cfg = env
    setup, eid = _paid(c, cfg, seats=1)
    setup.close()
    other = ev_row(con, 20003, price=2000, pay_to_name="Test Payee", pay_phone="87070000000")
    for event in (eid, other):
        assert c.post(f"/api/events/{event}/registration", headers=tma(10), json={}).json()["my"]["status"] == "hold"
    saved = {"sha256": "synthetic-receipt", "path": "test/receipt.webp", "bytes": 1, "width": 1, "height": 1}
    take = Mock(return_value=(saved, None))
    monkeypatch.setattr(receipt, "take", take)
    original = _message(document={"file_id": "synthetic-receipt", "mime_type": "application/pdf", "file_size": 1})
    prompt = _message(mid=41, reply_to_message=original)
    return cfg, eid, other, prompt, take


def test_receipt_pick_from_another_person_never_reads_the_file(paid, con):
    cfg, eid, _, prompt, take = paid
    telegram = Telegram()
    before = _snapshot(con, "registrations", "receipts", "files", "bot_outbox")

    _tap(cfg, con, telegram, _callback(f"rc:{eid}", prompt, who=11))

    assert telegram.calls == [("answerCallbackQuery", {"callback_query_id": "tap"})]
    assert telegram.downloads == []
    take.assert_not_called()
    assert _snapshot(con, *before) == before
    # The identical button still works for the person who supplied the receipt.
    _tap(cfg, con, telegram, _callback(f"rc:{eid}", prompt, qid="owner"))
    take.assert_called_once()
    assert tuple(con.execute("""SELECT r.event_id, r.user_id, c.via FROM receipts c
        JOIN registrations r ON r.id = c.registration_id""").fetchone()) == (eid, uid_of(con, 10), "bot")


def test_forward_pick_from_another_person_never_processes_the_announcement(env, con, monkeypatch):
    _, cfg = env
    original = _message(text="Open mic tomorrow, 19:00-20:30, hall 305", forward_origin={"type": "channel"})
    assert bot_dm.announcement(original)
    prompt = _message(mid=41, reply_to_message=original)
    take = AsyncMock(return_value=("not", {}))
    monkeypatch.setattr(logic.fwdev, "take", take)
    telegram = Telegram()

    _tap(cfg, con, telegram, _callback("fw:1", prompt, who=11))

    assert telegram.calls == [("answerCallbackQuery", {"callback_query_id": "tap"})]
    take.assert_not_awaited()
    _tap(cfg, con, telegram, _callback("fw:1", prompt, qid="owner"))
    take.assert_awaited_once()
    args = take.await_args.args
    assert args[0] is con and args[3:] == (10, original, 1)
    assert telegram.calls[-1][0] == "editMessageText"
    assert (telegram.calls[-1][1]["chat_id"], telegram.calls[-1][1]["message_id"]) == (10, 41)


def test_receipt_double_tap_cannot_pay_a_second_hold(paid, con):
    cfg, eid, other, prompt, take = paid
    telegram = Telegram()
    query = _callback(f"rc:{eid}", prompt)
    _tap(cfg, con, telegram, query)
    before = _snapshot(con, "registrations", "receipts", "files", "receipt_replaced", "bot_outbox")

    _tap(cfg, con, telegram, {**query, "id": "second-tap"})

    take.assert_called_once()
    assert len(telegram.downloads) == 2  # getFile and its download, once in all
    assert _snapshot(con, *before) == before
    assert [tuple(r) for r in con.execute("SELECT event_id, status FROM registrations ORDER BY event_id")] == [(eid, "going"), (other, "hold")]
    assert con.execute("SELECT COUNT(*) FROM receipts").fetchone()[0] == 1
    assert [m for m, _ in telegram.calls] == ["answerCallbackQuery", "editMessageText"] * 2
    assert telegram.calls[-1][1]["text"] == texts.bot_message("ru", "receipt_none")[0]


def test_expired_receipt_button_releases_the_seat_without_reading_the_file(paid, env, con):
    cfg, eid, other, prompt, take = paid
    c, _ = env
    assert c.post(f"/api/events/{eid}/registration", headers=tma(11), json={}).json()["my"]["status"] == "waitlist"
    con.execute("UPDATE registrations SET hold_until = ? WHERE event_id = ? AND user_id = ?", (logic.now() - 1, eid, uid_of(con, 10)))
    telegram = Telegram()

    _tap(cfg, con, telegram, _callback(f"rc:{eid}", prompt))

    take.assert_not_called()
    assert telegram.downloads == []
    assert not con.execute("SELECT 1 FROM receipts UNION ALL SELECT 1 FROM files WHERE kind = 'receipt'").fetchone()
    assert tuple(con.execute("SELECT status, cancel_reason FROM registrations WHERE event_id = ? AND user_id = ?", (eid, uid_of(con, 10))).fetchone()) == ("cancelled", "hold_expired")
    assert con.execute("SELECT status FROM registrations WHERE event_id = ? AND user_id = ?", (eid, uid_of(con, 11))).fetchone()[0] == "hold"
    assert con.execute("SELECT status FROM registrations WHERE event_id = ?", (other,)).fetchone()[0] == "hold"
    assert [m for m, _ in telegram.calls] == ["answerCallbackQuery", "editMessageText"]
    body = telegram.calls[-1][1]
    assert body["text"] == texts.bot_message("ru", "receipt_late", title="Gala")[0]
    assert body["reply_markup"]["inline_keyboard"][0][0]["url"].endswith(f"startapp=ev_{eid}")


@pytest.mark.parametrize("closed", ["cancelled", "ended"])
def test_receipt_skips_holds_on_closed_events(paid, con, closed):
    cfg, eid, other, prompt, take = paid
    if closed == "cancelled":
        con.execute("UPDATE events SET status = 'cancelled' WHERE id = ?", (eid,))
    else:
        con.execute("UPDATE events SET starts_at = ?, ends_at = ? WHERE id = ?", (logic.now() - 3600, logic.now() - 1, eid))
    telegram = Telegram()
    telegram.updates = [{"update_id": 1, "message": prompt["reply_to_message"]}]
    assert _hear(cfg, telegram) == 2
    take.assert_called_once()
    assert [tuple(r) for r in con.execute("""SELECT r.event_id, c.via FROM receipts c
        JOIN registrations r ON r.id = c.registration_id""")] == [(other, "bot")]


@pytest.fixture
def offer(env, con):
    c, cfg = env
    recipient = logic.Viewer(login(c, 10, "ann")["id"], "user", True)
    sender = logic.Viewer(login(c, 11, "ben")["id"], "user", True)
    ask = logic.create_ask(con, recipient, {"kind": "help", "title": "A test request"}, True)
    logic.contact(con, sender, aid=ask["id"])
    cid, token = con.execute("SELECT id, token FROM contacts").fetchone()
    return cfg, recipient, sender, _callback(f"ct:{cid}:{token}:y", _message())


@pytest.mark.parametrize("first", ["y", "n"])
def test_contact_double_tap_keeps_the_first_decision_and_notifies_once(offer, con, first):
    cfg, recipient, sender, query = offer
    telegram = Telegram()
    data = query["data"][:-1]
    _tap(cfg, con, telegram, {**query, "data": data + first})
    before = _snapshot(con, "contacts", "bot_outbox")

    _tap(cfg, con, telegram, {**query, "id": "repeat", "data": data + first},
         {**query, "id": "opposite", "data": data + ("n" if first == "y" else "y")})

    assert _snapshot(con, *before) == before
    assert con.execute("SELECT status FROM contacts").fetchone()[0] == ("accepted" if first == "y" else "declined")
    assert sorted(r[0] for r in con.execute("SELECT user_id FROM bot_outbox WHERE kind = 'contact_ok'")) == (sorted([recipient.id, sender.id]) if first == "y" else [])
    assert [m for m, _ in telegram.calls] == ["answerCallbackQuery", "editMessageText"] * 3
    assert telegram.calls[-1][1]["text"] == texts.bot_message("ru", "contact_gone")[0]


@pytest.mark.parametrize("blocker", ["sender", "recipient"])
def test_contact_button_after_a_block_cannot_reveal_contact_details(offer, con, blocker):
    cfg, recipient, sender, query = offer
    who, other = (sender, recipient) if blocker == "sender" else (recipient, sender)
    logic.block(con, who, other.id)
    before = _snapshot(con, "contacts", "blocks", "bot_outbox")
    telegram = Telegram()

    _tap(cfg, con, telegram, query)

    assert _snapshot(con, *before) == before
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'contact_ok'").fetchone()
    assert logic.contacts(con, sender) == logic.contacts(con, recipient) == []
    assert telegram.calls == [
        ("answerCallbackQuery", {"callback_query_id": "tap"}),
        ("editMessageText", {"chat_id": 10, "message_id": 40, "parse_mode": "HTML",
                             "text": texts.bot_message("ru", "contact_gone")[0], "reply_markup": {"inline_keyboard": []}}),
    ]


@pytest.fixture
def feedback(env, con):
    c, cfg = env
    uid = login(c, 10, "ann")["id"]
    buttons = bot_dm._feedback_buttons(cfg, 10, "ru", "nBroadcasts")
    card = bot.styled(_message(text="A test notice", reply_markup={"inline_keyboard": [
        [{"text": "Open", "url": "https://example.test/"}], buttons]}))
    return cfg, uid, card, _callback(buttons[0]["callback_data"], card)


def test_stale_feedback_undo_cannot_override_a_later_settings_choice(feedback, con):
    cfg, uid, card, query = feedback
    telegram = Telegram()
    _tap(cfg, con, telegram, query)
    muted = {**card, **telegram.calls[-1][1]}
    undo = muted["reply_markup"]["inline_keyboard"][-1][0]["callback_data"]
    # Settings changed twice after this button was sent; its earlier Undo has expired.
    for on in (True, False):
        notifications.set_preference(con, uid, "nBroadcasts", on)
    before = _snapshot(con, "users", "notification_days")

    _tap(cfg, con, telegram, _callback(undo, muted, qid="old-undo"))

    assert _snapshot(con, *before) == before
    assert con.execute("SELECT n_broadcasts FROM users WHERE id = ?", (uid,)).fetchone()[0] == 0
    body = telegram.calls[-1][1]
    assert body["text"].endswith(texts.bot_message("ru", "feedback_disabled")[0])
    assert body["reply_markup"]["inline_keyboard"] == card["reply_markup"]["inline_keyboard"][:1]


def test_feedback_retry_after_failed_telegram_edit_counts_the_mute_once(feedback, con, monkeypatch):
    cfg, uid, _, query = feedback
    telegram = Telegram()
    telegram.edit_status = 403  # Telegram refuses the edit; the database change has already committed.
    _tap(cfg, con, telegram, query)
    assert not bot_dm._feedback_edits
    assert con.execute("SELECT n_broadcasts FROM users WHERE id = ?", (uid,)).fetchone()[0] == 0
    before = _snapshot(con, "users", "notification_days")
    telegram.edit_status = 200
    monkeypatch.setattr(bot_dm, "_feedback_edits", OrderedDict())  # another process handles the queued tap

    _tap(cfg, con, telegram, {**query, "id": "retry"})

    assert _snapshot(con, *before) == before
    assert con.execute("SELECT turned_off FROM notification_days WHERE category = 'nBroadcasts'").fetchone()[0] == 1
    assert [m for m, _ in telegram.calls] == ["answerCallbackQuery", "editMessageText"] * 2
    assert telegram.calls[-1][1]["reply_markup"]["inline_keyboard"][-1][0]["callback_data"].startswith("nf:undo:")
    assert bot_dm._feedback_edits


@pytest.mark.parametrize("kind", ["contact", "broadcast", "inline"])
def test_banned_user_updates_are_inert_and_do_not_stop_the_next_chat(offer, con, kind):
    cfg, recipient, _, query = offer
    con.execute("UPDATE users SET banned_at = 1 WHERE id = ?", (recipient.id,))
    if kind == "inline":
        update = {"inline_query": {"id": "inline", "from": {"id": 10}, "query": ""}}
    else:
        update = {"callback_query": query if kind == "contact" else {**query, "data": "bv:0:test_notice"}}
    before = _snapshot(con, "contacts", "broadcast_votes", "bot_outbox")
    telegram = Telegram()
    telegram.updates = [{"update_id": 10, **update}, {"update_id": 11, "message": _message(11, text="/start")}]

    assert _hear(cfg, telegram) == 12

    assert _snapshot(con, *before) == before
    assert con.execute("SELECT n_broadcasts FROM users WHERE id = ?", (recipient.id,)).fetchone()[0] == 1
    assert [m for m, _ in telegram.calls] == ["sendMessage"]
    assert telegram.calls[0][1]["chat_id"] == 11
    state = json.loads(con.execute("SELECT value FROM meta WHERE key = 'bot_offset'").fetchone()[0])
    assert state["next"] == 12 and not state.get("busy")


def test_guarded_join_declines_a_banned_user_before_the_dispatcher_skips_them(env, con):
    c, cfg = env
    for who, name in ((10, "ann"), (11, "ben")):
        login(c, who, name)
    con.execute("UPDATE users SET banned_at = 1 WHERE tg_id = 10")
    con.execute("""INSERT INTO chats (title, kind, url, tg_chat_id, status, created_at)
        VALUES ('Test group', 'group', 'https://t.me/test_group', -100, 'org', 0)""")
    telegram = Telegram()
    telegram.updates = [{"update_id": who, "chat_join_request": {
        "query_id": f"join-{who}", "chat": {"id": -100, "type": "supergroup"}, "from": {"id": who}}} for who in (10, 11)]

    assert _hear(cfg, telegram) == 12

    assert telegram.calls == [
        ("answerChatJoinRequestQuery", {"chat_join_request_query_id": "join-10", "result": "decline"}),
        ("answerChatJoinRequestQuery", {"chat_join_request_query_id": "join-11", "result": "approve"}),
    ]


@pytest.mark.parametrize("enabled", [False, True])
def test_one_hold_picture_requires_a_choice_only_when_enabled(paid, con, enabled):
    from dataclasses import replace

    cfg, eid, other, prompt, take = paid
    cfg = replace(cfg, timetable_photo=enabled, timetable_photo_model="test-reader", munito_keys=("test",))
    con.execute("DELETE FROM registrations WHERE event_id = ?", (other,))
    original = {**prompt["reply_to_message"], "photo": [{"file_id": "synthetic-receipt", "file_size": 1}]}
    original.pop("document")
    telegram = Telegram()

    async def send():
        async with httpx.AsyncClient(transport=httpx.MockTransport(telegram)) as http:
            return await bot_dm._receipt(cfg, http, con, original)

    answer = asyncio.run(send())
    if enabled:
        take.assert_not_called()
        assert telegram.downloads == [] and con.execute("SELECT COUNT(*) FROM receipts").fetchone()[0] == 0
        choices = [b["callback_data"] for row in answer["reply_markup"]["inline_keyboard"] for b in row]
        assert choices == ["tp:" + logic.timetable_photo.PHOTO_YES, f"rc:{eid}"]
        _tap(cfg, con, telegram, _callback(f"rc:{eid}", {**prompt, "reply_to_message": original}))
    take.assert_called_once()
    assert con.execute("SELECT COUNT(*) FROM receipts").fetchone()[0] == 1
