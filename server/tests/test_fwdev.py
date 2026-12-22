"""An announcement forwarded to the bot (logic/fwdev.py, bot_dm._forward): a manager's draft, the creator's, an
outsider's suggestion to the club's President, which club when several, no event, each post once, the day's cap."""
from __future__ import annotations

import asyncio
import dataclasses
import json

import httpx

from kbtu import ai, bot, bot_ears, bot_dm, llm, logic, outbox, texts
from kbtu.logic import fwdev
from test_autoev import TEXT, _day, _form, _look, _model, _post, _setup
from test_core import env, tma  # noqa: F401  (env: the fixture)


def _msg(tg: int, n: int = 1, text: str = TEXT, chat: int = -100500, name: str = "mic_news") -> dict:
    t = logic.now()
    return {"message_id": 100 + n, "date": t, "chat": {"id": tg, "type": "private"}, "from": {"id": tg}, "text": text,
            "forward_origin": {"type": "channel", "chat": {"id": chat, "username": name, "type": "channel"}, "message_id": n, "date": t}}


def _send(con, cfg, msg: dict, pick: int | None = None) -> dict:
    return asyncio.run(bot_dm._forward(cfg, None, con, msg, pick))


def _said(con, tg: int, kind: str, org: str = "") -> str:
    lang = con.execute("SELECT lang FROM users WHERE tg_id = ?", (tg,)).fetchone()[0]
    return texts.bot_message(lang, kind, org=org)[0]


def _start(body: dict) -> str:
    return body["reply_markup"]["inline_keyboard"][0][0]["url"].split("startapp=")[1]


def test_manager_gets_the_clubs_draft(env, monkeypatch):
    c, cfg, con, ids = _setup(env)
    con.execute("INSERT INTO org_flags (org_id, auto_publish) VALUES (1, 1)")
    calls = _model(monkeypatch, [_form(end="20:30")])
    # Short forwarding captions that give date, time and room go through the DM announcement handler.
    msg = _msg(20, text="Open mic tomorrow, 19:00-20:30, hall 305")
    msg["caption"] = msg.pop("text")
    msg["photo"] = [{"file_id": "test-poster"}]
    assert bot_dm.announcement(msg)
    sent = []

    def telegram(request):
        if request.url.path.endswith("/getUpdates"):
            return httpx.Response(200, json={"ok": True, "result": [{"update_id": 7, "message": msg}]})
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"ok": True, "result": {}})

    async def hear():
        async with httpx.AsyncClient(transport=httpx.MockTransport(telegram)) as http:
            await bot_ears.hear(cfg, http, 0)

    asyncio.run(hear())
    [body] = sent
    e = con.execute("SELECT * FROM events").fetchone()
    assert (e["org_id"], e["status"], e["created_by"], e["title"], e["place"]) == (1, "draft", ids["pres"], "Open mic night", "305")
    assert (e["starts_at"], e["ends_at"]) == (logic.core.at(_day(1), "19:00"), logic.core.at(_day(1), "20:30"))
    assert (e["description"], e["emoji"], e["color"]) == ("Songs.", "microphone_3d", "#7C4DFF")
    assert body["text"] == _said(con, 20, "fwd_draft", "Open Mic") and _start(body) == f"ed_1_{e['id']}"
    assert "hall 305" not in body["text"]  # never the sender's words
    assert "Today is " in calls[0][0]["content"] and '{"event": false}' in calls[0][0]["content"]
    assert c.get(f"/api/events/{e['id']}", headers=tma(20)).json()["status"] == "draft"
    # the same post again (a retry, a second forward): the same answer, no second model call, no second draft
    assert bot.styled(_send(con, cfg, msg)) == body and len(calls) == 1  # body: as sent, painted by bot._tg
    assert con.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 1
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'fwd_suggest'").fetchone()


def test_creator_gets_a_draft_of_the_club_it_came_from(env, monkeypatch):
    c, cfg, con, ids = _setup(env)
    _model(monkeypatch, [_form()])
    con.execute("UPDATE users SET is_founder = 1, role = 'admin' WHERE tg_id = 60")
    body = _send(con, cfg, _msg(60))
    e = con.execute("SELECT * FROM events").fetchone()
    assert (e["org_id"], e["status"], e["created_by"]) == (1, "draft", ids["boss"])
    assert body["text"] == _said(con, 60, "fwd_draft", "Open Mic") and _start(body) == f"ed_1_{e['id']}"
    assert not con.execute("SELECT 1 FROM event_reviews").fetchone()


def test_outsider_suggests_and_hears_the_yes(env, monkeypatch):
    c, cfg, con, ids = _setup(env)
    _model(monkeypatch, [_form()])
    body = _send(con, cfg, _msg(40))
    e = con.execute("SELECT * FROM events").fetchone()
    assert (e["org_id"], e["status"], e["created_by"]) == (1, "draft", ids["out"])
    assert body["text"] == _said(con, 40, "fwd_suggested", "Open Mic") and _start(body) == "cl_1"
    assert con.execute("SELECT asked_at FROM event_reviews WHERE event_id = ?", (e["id"],)).fetchone()[0]
    # the President hears once a day, a button into Studio; the outsider can't edit it
    m = con.execute("SELECT * FROM bot_outbox WHERE kind = 'fwd_suggest'").fetchall()
    assert [(r["user_id"], r["ref"]) for r in m] == [(ids["pres"], f"fs:1:{logic.now() // 86400}")]
    assert outbox._render(con, {**dict(m[0]), "lang": "en"}) == (*texts.bot_message("en", "fwd_suggest", org="Open Mic"), "st_1")
    route = f"/api/events/{e['id']}"
    assert c.get(route, headers=tma(40)).status_code == 404
    assert c.post(route + "/publish", headers=tma(40)).status_code == 403
    assert c.post(route + "/review", headers=tma(40), json={"ok": True}).status_code == 403
    assert c.get("/api/orgs/1/events", headers=tma(20)).json()[0]["review"]["askedAt"]
    # the President's yes publishes it, and the sender hears
    assert c.post(route + "/review", headers=tma(20), json={"ok": True}).json()["status"] == "published"
    a = con.execute("SELECT * FROM bot_outbox WHERE kind = 'event_approved'").fetchone()
    assert a["user_id"] == ids["out"]


def test_several_clubs_ask_which(env, monkeypatch):
    c, cfg, con, ids = _setup(env)
    _model(monkeypatch, [_form()])
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, official, created_at) VALUES (2, 'chess', 'club', 'Chess', 'CH', 'laptop_3d', 1, 0)")
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (2, ?, 'president', 0)", (ids["pres"],))
    msg = _msg(20, chat=-100777, name="somewhere")  # not a club's channel
    body = _send(con, cfg, msg)
    assert body["text"] == _said(con, 20, "fwd_pick") and body["reply_parameters"] == {"message_id": msg["message_id"]}
    assert [r[0]["callback_data"] for r in body["reply_markup"]["inline_keyboard"]] == ["fw:2", "fw:1", "fo:0"]  # by name, then any other
    assert not con.execute("SELECT 1 FROM events").fetchone()
    assert _send(con, cfg, msg, 3)["text"] == _said(con, 20, "fwd_noclub")  # not one offered: nothing
    body = _send(con, cfg, msg, 2)
    e = con.execute("SELECT * FROM events").fetchone()
    assert (e["org_id"], e["created_by"]) == (2, ids["pres"]) and _start(body) == f"ed_2_{e['id']}"
    # an outsider's forward from no club's channel: any organisation, by its name
    body = _send(con, cfg, _msg(40, 2, chat=-100777, name="somewhere"))
    assert [r[0]["callback_data"] for r in body["reply_markup"]["inline_keyboard"]] == ["fo:0"]


def test_another_organisation_by_its_name(env, monkeypatch):
    c, cfg, con, ids = _setup(env)
    _model(monkeypatch, [_form(), _form()])
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, abbr, created_at) VALUES (2, 'youth', 'office', 'Youth Policy', 'YP', 'laptop_3d', 'DMP', 0)")
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, status, created_at) VALUES (3, 'dmpold', 'club', 'DMP old', 'DO', 'laptop_3d', 'hidden', 0)")
    con.execute("UPDATE users SET is_founder = 1, role = 'admin' WHERE tg_id = 60")
    sent = []

    def telegram(request):
        sent.append((request.url.path.rsplit("/", 1)[1], json.loads(request.content)))
        return httpx.Response(200, json={"ok": True, "result": {}})

    async def tap(data, orig, tg):
        async with httpx.AsyncClient(transport=httpx.MockTransport(telegram)) as http:
            await bot_dm._tapped(cfg, http, con, {"id": "1", "from": {"id": tg}, "data": data, "message": {
                "message_id": 900, "chat": orig["chat"], "reply_to_message": orig}})

    msg = _msg(60, 5, chat=-100777, name="somewhere")
    asyncio.run(tap("fo:0", msg, 40))  # someone else's tap: nothing
    assert [m for m, _ in sent] == ["answerCallbackQuery"]
    asyncio.run(tap("fo:0", msg, 60))
    method, ask = sent[-1]
    assert method == "sendMessage" and ask["reply_markup"] == {"force_reply": True} and f"?fwd={msg['message_id']}\"" in ask["text"]

    def typed(text, **asked):
        return {"message_id": 950, "date": logic.now(), "chat": msg["chat"], "from": msg["from"], "text": text, "reply_to_message": {
            "from": {"id": 1, "is_bot": True}, "entities": [{"type": "text_link", "url": f"https://x.kz/?fwd={msg['message_id']}"}], **asked}}

    assert bot_dm.fwd_asked(typed("x", entities=[])) is None and bot_dm.fwd_asked(typed("/start")) is None
    said = typed("\u0434\u043c\u043f")  # "dmp" in Cyrillic
    assert bot_dm.fwd_asked(said) == msg["message_id"]
    found = bot_dm._fwd_find(con, said, msg["message_id"])
    assert [r[0]["callback_data"] for r in found["reply_markup"]["inline_keyboard"]] == ["fw:2", "fo:0"]  # never the hidden one
    assert found["reply_parameters"] == {"message_id": msg["message_id"]}
    assert bot_dm._fwd_find(con, typed("zzzzzzzz"), 1)["text"] == _said(con, 60, "fwd_notfound")
    assert _send(con, cfg, msg, 3)["text"] == _said(con, 60, "fwd_noclub")  # a hidden org: never
    # an outsider: with nobody there to approve, nothing is made; then the President is asked and nothing is published
    theirs = {**msg, "chat": {"id": 40, "type": "private"}, "from": {"id": 40}}
    assert _send(con, cfg, theirs, 2)["text"] == _said(con, 40, "fwd_nobody", "Youth Policy")
    assert not con.execute("SELECT 1 FROM events").fetchone()
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (2, ?, 'president', 0)", (ids["pres"],))
    assert _send(con, cfg, theirs, 2)["text"] == _said(con, 40, "fwd_suggested", "Youth Policy")
    assert [tuple(r) for r in con.execute("SELECT org_id, status FROM events")] == [(2, "draft")]
    assert [r["user_id"] for r in con.execute("SELECT user_id FROM bot_outbox WHERE kind = 'fwd_suggest'")] == [ids["pres"]]
    con.execute("DELETE FROM events")
    con.execute("DELETE FROM fwd_events")
    # the creator: a draft there, his to publish
    body = _send(con, cfg, msg, 2)
    e = con.execute("SELECT * FROM events").fetchone()
    assert (e["org_id"], e["status"], e["created_by"]) == (2, "draft", ids["boss"]) and _start(body) == f"ed_2_{e['id']}"


def test_not_an_announcement(env, monkeypatch):
    c, cfg, con, ids = _setup(env)
    calls = _model(monkeypatch, [json.dumps({"event": False})])
    assert not bot_dm.announcement(_msg(20, text="Open mic 21.11 19:00"))  # too short: not this path at all
    assert not bot_dm.announcement({**_msg(20), "forward_origin": None})  # typed, not forwarded
    body = _send(con, cfg, _msg(20))
    assert body["text"] == _said(con, 20, "fwd_not") and len(calls) == 1
    assert not con.execute("SELECT 1 FROM events").fetchone()
    assert _send(con, cfg, _msg(20))["text"] == body["text"] and len(calls) == 1  # looked at once


def test_a_days_cap_before_the_model(env, monkeypatch):
    c, cfg, con, ids = _setup(env)
    monkeypatch.setattr(fwdev, "FWD_MAX", 2)
    calls = _model(monkeypatch, [_form(), _form(title="Poetry evening", day=2)])
    assert _send(con, cfg, _msg(40, 1))["text"] == _said(con, 40, "fwd_suggested", "Open Mic")
    assert _send(con, cfg, _msg(40, 2, TEXT + " again"))["text"] == _said(con, 40, "fwd_suggested", "Open Mic")
    assert _send(con, cfg, _msg(40, 3, TEXT + " and more"))["text"] == _said(con, 40, "fwd_limit")
    assert len(calls) == 2
    # one message to the President for the day, however many came
    assert con.execute("SELECT COUNT(*) FROM bot_outbox WHERE kind = 'fwd_suggest'").fetchone()[0] == 1
    # someone who never signed in with KBTU: asked to, no model call
    assert _send(con, cfg, _msg(999, 4))["text"].startswith("\U0001f44b") and len(calls) == 2


def test_a_long_title_is_shortened_and_kept_whole_in_the_description(env, monkeypatch):
    c, cfg, con, ids = _setup(env)
    long = "Open mic night with the guitar club, the jazz band, poets from three faculties and a surprise guest from Almaty"
    _model(monkeypatch, [_form(title=long.replace(", ", ",\n  ", 1), lang="en",
                               tr={"ru": {"title": long, "description": "Music."}, "kk": {"title": "Open mic", "description": "Songs."}})])
    _send(con, cfg, _msg(20))
    e = con.execute("SELECT title, description, i18n FROM events").fetchone()
    assert len(e["title"]) <= 80 and e["title"].endswith("…") and long.startswith(e["title"][:-1])
    assert e["description"] == f"{long}\n\nSongs."
    assert json.loads(e["i18n"])["ru"] == {"title": e["title"], "description": f"{long}\n\nMusic."}


def test_forward_identity_and_deduplication_are_scoped_to_the_club(env, monkeypatch):
    _, cfg, con, ids = _setup(env)
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, official, created_at) VALUES (2, 'chess', 'club', 'Chess', 'CH', 'laptop_3d', 1, 0)")
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (2, ?, 'president', 0)", (ids["out"],))
    con.execute("UPDATE chats SET main = 0 WHERE org_id = 1")
    con.execute("""INSERT INTO chats (title, kind, url, created_at, status, org_id, main)
        VALUES ('Chess', 'channel', 'https://t.me/old_name', 0, 'org', 2, 1)""")
    calls = _model(monkeypatch, [_form(), _form()])
    first = _send(con, cfg, _msg(20, name="old_name"))
    assert _start(first).startswith("ed_1_")  # the exact chat id beats the stale username
    con.execute("UPDATE chats SET tg_chat_id = -100500 WHERE org_id = 2")
    con.execute("DELETE FROM chats WHERE org_id = 1")
    second = _send(con, cfg, _msg(40, name="old_name"))
    assert _start(second).startswith("ed_2_")
    assert len(calls) == 2


def test_a_legacy_forward_and_a_mirrored_post_reuse_the_existing_draft(env, monkeypatch):
    _, cfg, con, ids = _setup(env)
    calls = _model(monkeypatch, [_form()])
    pid = _post(con, 1, TEXT)
    eid = _look(con, cfg, pid, TEXT)
    assert _start(_send(con, cfg, _msg(20, name="renamed"))) == f"ed_1_{eid}"
    con.execute("INSERT INTO fwd_events (key, org_id, user_id, event_id, at) VALUES ('c-100500:2', 1, ?, ?, ?)",
                (ids["pres"], eid, logic.now()))
    assert _start(_send(con, cfg, _msg(20, 2))) == f"ed_1_{eid}"
    assert len(calls) == 1


def test_private_forward_redacts_contacts_and_rechecks_club_rights(env, monkeypatch):
    _, cfg, con, ids = _setup(env)
    cfg = dataclasses.replace(cfg, forum=True)
    con.execute("UPDATE users SET policy_version = ? WHERE id = ?", (logic.account.CONSENT, ids["pres"]))
    msg = _msg(20, text=TEXT + "\nKaspi +7 700 000 00 00 Test Payee", chat=-100777, name="")
    calls = []
    monkeypatch.setattr(llm, "available", lambda cfg: True)

    async def chat(cfg, http, messages, **kw):
        assert kw["only"] == ai.EU_ONLY and kw["log_response"] is False
        assert messages[1]["content"] == TEXT
        if not calls:
            con.execute("DELETE FROM org_members WHERE org_id = 1 AND user_id = ?", (ids["pres"],))
        calls.append(messages)
        return _form(description="Songs.\nPayee: Test Payee"), "fake"

    monkeypatch.setattr(llm, "chat", chat)
    assert _send(con, cfg, msg, 1)["text"] == _said(con, 20, "fwd_nobody", "Open Mic")
    assert not con.execute("SELECT 1 FROM events").fetchone()
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (1, ?, 'president', 0)", (ids["pres"],))
    assert _start(_send(con, cfg, msg, 1)).startswith("ed_1_")
    assert con.execute("SELECT description FROM events").fetchone()[0] == "Songs."
