"""Plans found in a club's own group (logic/groupev.py): the free filter, plan -> draft (a meeting for the club's own),
chatter -> nothing, the same plan twice -> one draft, the daily cap, an unlinked group -> nothing, the nightly sweep."""
from __future__ import annotations

import asyncio
import dataclasses
import json
import time

import pytest
from fastapi.testclient import TestClient

from kbtu import ai, app as server, bot_groups, db, llm, logic, outbox, texts
from kbtu.logic import autoev, groupev
from test_core import env, login, tma  # noqa: F401  (env: the fixture)

CHAT, OTHER = -1001777, -1001888  # the club's linked group; a group no org holds
PLAN = "Teambuilding tomorrow at 18:00 in room 305, I'll order pizza for everyone"


@pytest.fixture(autouse=True)
def _clock(monkeypatch):
    now = logic.core.at("2026-12-06", "00:21")
    monkeypatch.setattr(time, "time", lambda: now)  # model dates, daily caps and assertions share one day


def _setup(env):
    """Club 1 with its own group linked (its chat card); President 20, member 30, outsider 40."""
    _, cfg = env
    c = TestClient(server.create(cfg))
    ids = {k: login(c, uid, k)["id"] for uid, k in ((20, "pres"), (30, "mem"), (40, "out"))}
    con = db.connect(cfg.db_path)
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, official, created_at) VALUES (1, 'mic', 'club', 'Open Mic', 'OM', 'laptop_3d', 1, 0)")
    con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (1, ?, 'president', 0), (1, ?, 'member', 0)", (ids["pres"], ids["mem"]))
    con.execute("INSERT INTO chats (title, kind, url, created_at, status, org_id, tg_chat_id) VALUES ('Open Mic chat', 'group', 'https://t.me/+mic', 0, 'org', 1, ?)", (CHAT,))
    return c, cfg, con, ids


def _day(days: int) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime((logic.core.day_of(logic.now()) + days) * 86400))


def _form(title="Teambuilding", day=1, start="18:00", **kw) -> str:
    return json.dumps({"title": title, "date": _day(day), "start": start, "end": None, "place": "305", "description": "Pizza.",
                       "price": None, "emoji": "party_popper_3d", "color": "violet", "lang": None, "tr": None, **kw})


def _model(monkeypatch, answers: list):
    """The AI chain faked: each call takes the next answer; the calls kept. Only the EU endpoint is ever asked."""
    calls = []
    monkeypatch.setattr(llm, "available", lambda cfg: True)

    async def chat(cfg, http, msgs, **kw):
        calls.append(msgs)
        assert kw["check"] is autoev.answered and kw["only"] == ai.EU_ONLY
        a = answers.pop(0)
        assert kw["check"](a)
        return a, "fake"
    monkeypatch.setattr(llm, "chat", chat)
    return calls


def _look(con, cfg, text: str, mid: int = 5):
    return asyncio.run(groupev.propose(con, cfg, None, 1, CHAT, mid, text, logic.now()))


@pytest.mark.parametrize("text, ok", [
    (PLAN, True),
    ("Meeting on Friday 19:00, everyone come please", True),
    ("tomorrow?", False),                                  # too few words
    ("Thanks everyone, that was a lovely evening together", False),  # no day or time
])
def test_worth(text, ok):
    assert groupev.worth(text) is ok


def test_plan_to_a_meeting_draft(env, monkeypatch):
    c, cfg, con, ids = _setup(env)
    calls = _model(monkeypatch, [_form(members=True)])
    eid = _look(con, cfg, PLAN)
    assert eid and len(calls) == 1
    assert '{"event": false}' in calls[0][0]["content"] and calls[0][1]["content"] == PLAN  # the text alone, no author
    e = con.execute("SELECT * FROM events WHERE id = ?", (eid,)).fetchone()
    assert (e["status"], e["org_id"], e["title"], e["meeting"], e["visibility"], e["created_by"]) == ("draft", 1, "Teambuilding", 1, "members", None)
    assert e["starts_at"] == logic.core.at(_day(1), "18:00")
    # the President hears it once, a button into Studio; Studio's leaders see it on top with the message's link
    m = con.execute("SELECT * FROM bot_outbox WHERE kind = 'group_event'").fetchall()
    assert [(r["user_id"], r["ref"]) for r in m] == [(ids["pres"], f"ge:{eid}")]
    assert outbox._render(con, {**dict(m[0]), "lang": "en"}) == (*texts.bot_message("en", "group_event", org="Open Mic"), "st_1")
    studio = c.get("/api/orgs/1/events", headers=tma(20)).json()
    assert [(x["id"], x.get("fromPost")) for x in studio] == [(eid, "https://t.me/c/1777/5")]
    # never published by itself, never seen outside the club
    assert c.get(f"/api/events/{eid}", headers=tma(40)).status_code == 404


def test_public_plan_is_an_event_draft(env, monkeypatch):
    _, cfg, con, _ = _setup(env)
    _model(monkeypatch, [_form(title="Open mic night", members=False)])
    e = con.execute("SELECT * FROM events WHERE id = ?", (_look(con, cfg, PLAN),)).fetchone()
    assert (e["status"], e["meeting"], e["visibility"]) == ("draft", 0, "public")


def test_chatter_and_the_past_make_nothing(env, monkeypatch):
    _, cfg, con, _ = _setup(env)
    calls = _model(monkeypatch, ['{"event": false}', _form(day=-2)])
    assert _look(con, cfg, PLAN) is None and _look(con, cfg, PLAN) is None
    assert _look(con, cfg, "Thanks everyone, that was a lovely evening together") is None  # no cue: no model at all
    assert len(calls) == 2 and not con.execute("SELECT 1 FROM events").fetchone()
    assert not con.execute("SELECT 1 FROM bot_outbox WHERE kind = 'group_event'").fetchone()


def test_the_same_plan_twice_is_one_draft(env, monkeypatch):
    _, cfg, con, _ = _setup(env)
    _model(monkeypatch, [_form(), _form(title="Team evening", description="Bring board games.")])
    eid = _look(con, cfg, PLAN)
    assert _look(con, cfg, "Reminder: tomorrow at 18:00 in 305, bring board games please", 6) == eid
    assert con.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 1
    e = con.execute("SELECT * FROM events WHERE id = ?", (eid,)).fetchone()
    assert e["description"] == "Pizza.\n\nBring board games." and e["updated_at"] <= e["created_at"] + 1  # still untouched
    assert con.execute("SELECT COUNT(*) FROM bot_outbox WHERE kind = 'group_event'").fetchone()[0] == 1
    # a person saved it: a third message changes nothing, and makes no second draft
    con.execute("UPDATE events SET updated_at = updated_at + 100 WHERE id = ?", (eid,))
    _model(monkeypatch, [_form(description="Changed.")])
    assert _look(con, cfg, PLAN, 7) is None
    assert con.execute("SELECT description FROM events WHERE id = ?", (eid,)).fetchone()[0] == "Pizza.\n\nBring board games."


def test_daily_cap(env, monkeypatch):
    _, cfg, con, _ = _setup(env)
    calls = _model(monkeypatch, ['{"event": false}'] * groupev.DAY_MAX)
    for n in range(groupev.DAY_MAX + 3):
        assert _look(con, cfg, PLAN, n) is None
    assert len(calls) == groupev.DAY_MAX


def test_unlinked_group_sends_nothing(env, monkeypatch):
    _, cfg, con, _ = _setup(env)
    spawned = []
    monkeypatch.setattr(bot_groups.tgc, "spawn", lambda coro, chain=None: (spawned.append(chain), coro.close()))
    msg = lambda chat: {"chat": {"id": chat, "type": "supergroup"}, "message_id": 9, "date": int(time.time()),  # noqa: E731
                        "from": {"id": 20}, "text": PLAN}
    bot_groups._plan(cfg, None, con, msg(OTHER))
    assert groupev.org_of(con, OTHER) is None and spawned == []
    bot_groups._plan(cfg, None, con, {**msg(CHAT), "from": {"id": 5, "is_bot": True}})  # a bot's: never
    bot_groups._plan(cfg, None, con, {**msg(CHAT), "is_automatic_forward": True, "sender_chat": {"id": -1002}})  # the channel's post: autoev's
    assert spawned == []
    bot_groups._plan(cfg, None, con, msg(CHAT))
    assert spawned == ["plan:1"]


def test_sweep_drops_unsaved_past_drafts(env, monkeypatch):
    _, cfg, con, _ = _setup(env)
    _model(monkeypatch, [_form(), _form(start="20:00", title="Rehearsal")])
    gone, kept = _look(con, cfg, PLAN), _look(con, cfg, PLAN, 6)
    con.execute("UPDATE events SET starts_at = ? WHERE id IN (?, ?)", (logic.now() - 3600, gone, kept))
    con.execute("UPDATE events SET updated_at = updated_at + 100 WHERE id = ?", (kept,))  # a person saved this one
    groupev.sweep(con)
    assert [r[0] for r in con.execute("SELECT id FROM events")] == [kept]
    assert not con.execute("SELECT 1 FROM group_events WHERE event_id = ?", (gone,)).fetchone()
