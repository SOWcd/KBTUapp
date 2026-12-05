"""An announcement forwarded to the bot (logic/fwdev.py, bot_dm._forward): a manager's draft, the creator's, an
outsider's suggestion to the club's President, which club when several, no event, each post once, the day's cap."""
from __future__ import annotations

import asyncio
import json

from kbtu import bot_dm, logic, outbox, texts
from kbtu.logic import fwdev
from test_autoev import TEXT, _form, _model, _setup
from test_core import env  # noqa: F401  (the fixture)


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
    calls = _model(monkeypatch, [_form()])
    msg = _msg(20)
    assert bot_dm.announcement(msg)
    body = _send(con, cfg, msg)
    e = con.execute("SELECT * FROM events").fetchone()
    assert (e["org_id"], e["status"], e["created_by"], e["title"], e["place"]) == (1, "draft", ids["pres"], "Open mic night", "305")
    assert body["text"] == _said(con, 20, "fwd_draft", "Open Mic") and _start(body) == f"ed_1_{e['id']}"
    assert "guitar" not in body["text"]  # never the sender's words
    assert "Today is " in calls[0][0]["content"] and '{"event": false}' in calls[0][0]["content"]
    # the same post again (a retry, a second forward): the same answer, no second model call, no second draft
    assert _send(con, cfg, _msg(20)) == body and len(calls) == 1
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
    out = logic.Viewer(ids["out"], "user", True)
    try:
        logic.organizing._draft_event(con, out, e["id"])
        raise AssertionError("an outsider edited the club's draft")
    except logic.ApiError:
        pass
    # the President's yes publishes it, and the sender hears
    logic.review_event(con, logic.Viewer(ids["pres"], "user", True), e["id"], True)
    assert con.execute("SELECT status FROM events WHERE id = ?", (e["id"],)).fetchone()[0] == "published"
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
    assert [r[0]["callback_data"] for r in body["reply_markup"]["inline_keyboard"]] == ["fw:2", "fw:1"]  # by name
    assert not con.execute("SELECT 1 FROM events").fetchone()
    assert _send(con, cfg, msg, 3)["text"] == _said(con, 20, "fwd_noclub")  # not one offered: nothing
    body = _send(con, cfg, msg, 2)
    e = con.execute("SELECT * FROM events").fetchone()
    assert (e["org_id"], e["created_by"]) == (2, ids["pres"]) and _start(body) == f"ed_2_{e['id']}"
    # an outsider's forward from no club's channel: nobody to send it to
    assert _send(con, cfg, _msg(40, 2, chat=-100777, name="somewhere"))["text"] == _said(con, 40, "fwd_noclub")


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
    _model(monkeypatch, [_form(title=long)])
    _send(con, cfg, _msg(20))
    e = con.execute("SELECT title, description FROM events").fetchone()
    assert len(e["title"]) <= 80 and e["title"].endswith("…") and long.startswith(e["title"][:-1])
    assert e["description"] == f"{long}\n\nSongs."
