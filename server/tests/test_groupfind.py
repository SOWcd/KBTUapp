"""Announcements found in group chats (logic/groupfind.py): which groups are read, the same one in many groups is one
draft, whose it is, Admin's queue and switch, never published, nothing of the sender kept."""
from __future__ import annotations

import asyncio
import dataclasses
import datetime
import time
from types import SimpleNamespace as NS

import pytest
from telethon.tl.types import Channel, ChatPhotoEmpty, PeerUser

from kbtu import ai, bot_groups, llm, logic, userbot
from kbtu.logic import autoev, groupfind
from test_autoev import _form, _setup
from test_core import env, tma  # noqa: F401  (env: the fixture)

PUBLIC, PUBLIC2, CLOSED = -1002001, -1002002, -1002003
TEXT = "35 years. Thousands of events. One library! Join the big birthday of our university library on December 15 at 18:00, hall 1."


@pytest.fixture(autouse=True)
def _clock(monkeypatch):
    now = logic.core.at("2026-12-11", "12:00")
    monkeypatch.setattr(time, "time", lambda: now)
    groupfind._seen.clear()
    groupfind._chat.clear()


def _chat(cid=PUBLIC, name="kbtu_talk"):
    return {"id": cid, "type": "supergroup", "title": f"Group {cid}", **({"username": name} if name else {})}


def _msg(chat=None, text=TEXT, uid=777, **kw):
    return {"chat": chat or _chat(), "message_id": 9, "date": int(time.time()), "from": {"id": uid}, "text": text, **kw}


def _go(con, cfg, monkeypatch, msg):
    """The bot hears the message; what it spawned runs to its end."""
    jobs = []
    monkeypatch.setattr(bot_groups.tgc, "spawn", lambda coro, chain=None: jobs.append(coro))
    bot_groups._plan(cfg, None, con, msg)
    for j in jobs:
        asyncio.run(j)
    return len(jobs)


def _model(monkeypatch, *answers):
    calls, left = [], list(answers)
    monkeypatch.setattr(llm, "available", lambda cfg: True)

    async def chat(cfg, http, msgs, **kw):
        calls.append(msgs)
        assert kw["only"] == ai.EU_ONLY and kw["log_response"] is False
        return left.pop(0), "fake"
    monkeypatch.setattr(llm, "chat", chat)
    return calls


def _library(**kw):
    return _form(**{"title": "Library birthday", "date": "2026-12-15", "start": "18:00", "end": None, "place": "hall 1", **kw})


def _cards(c):
    return [x["data"] for x in c.get("/api/admin/inbox", headers=tma(60)).json()["items"] if x["kind"] == "autoev"]


def test_one_announcement_in_many_groups_waits_for_the_admin(env, monkeypatch):
    c, cfg, con, _ = _setup(env)
    calls = _model(monkeypatch, _library(), _library(), '{"event": false}')
    assert _go(con, cfg, monkeypatch, _msg()) == 1
    assert _go(con, cfg, monkeypatch, _msg(_chat(PUBLIC2, "kbtu_two"))) == 0  # the very same words: no second call
    assert _go(con, cfg, monkeypatch, _msg(_chat(PUBLIC2, "kbtu_two"), TEXT + " Come!")) == 1  # nearly: one candidate all the same
    assert _go(con, cfg, monkeypatch, _msg(text="Selling my calculus textbook, tomorrow at 18:00 near the canteen, write me please")) == 1
    assert len(calls) == 3 and "777" not in str(calls)
    [card] = _cards(c)
    assert (card["title"], card["org"], card["url"]) == ("Library birthday", None, "https://t.me/kbtu_talk/9")
    assert not con.execute("SELECT 1 FROM events").fetchone()
    assert {r[0]: r[1] for r in con.execute("SELECT key, n FROM usage_days WHERE key GLOB 'grp.*'")} == {"grp.look": 3, "grp.draft": 1}
    for t in ("group_reads", "group_found"):  # no sender
        assert "777" not in str([tuple(r) for r in con.execute(f"SELECT * FROM {t}")])
    # a moderator neither sees nor decides it, a President neither
    assert not [x for x in c.get("/api/admin/inbox", headers=tma(61)).json()["items"] if x["kind"] == "autoev"]
    for uid in (61, 20):
        assert c.post(f"/api/admin/found/{card['id']}/org", json={"orgId": 1}, headers=tma(uid)).status_code == 403
        assert c.put(f"/api/admin/found/{card['id']}", json={"dropped": True}, headers=tma(uid)).status_code == 403
    # dismissed, undone, then given to a club: its draft in Studio and the queue, published by nobody
    for dropped, n in ((True, 0), (False, 1)):
        assert c.put(f"/api/admin/found/{card['id']}", json={"dropped": dropped}, headers=tma(60)).status_code == 204
        assert len(_cards(c)) == n
    assert [r[0] for r in con.execute("SELECT action FROM audit_log WHERE target = ? ORDER BY id", (f"found:{card['id']}",))] == ["found_drop", "found_back"]
    eid = c.post(f"/api/admin/found/{card['id']}/org", json={"orgId": 1}, headers=tma(60)).json()["event"]
    assert con.execute("SELECT status FROM events WHERE id = ?", (eid,)).fetchone()[0] == "draft"
    assert [(x["id"], x["org"]["id"]) for x in _cards(c)] == [(eid, 1)]
    assert [(x["id"], x.get("fromPost")) for x in c.get("/api/orgs/1/events", headers=tma(20)).json()] == [(eid, "https://t.me/kbtu_talk/9")]
    assert c.post(f"/api/admin/found/{card['id']}/org", json={"orgId": 1}, headers=tma(60)).status_code == 404


def test_whose_it_is(env, monkeypatch):
    _, cfg, con, _ = _setup(env)
    assert groupfind.org_in(con, _msg(uid=20), TEXT) == 1  # its President wrote it
    assert groupfind.org_in(con, _msg(uid=30), TEXT) is None and groupfind.org_in(con, _msg(), TEXT) is None
    assert groupfind.org_in(con, _msg(uid=20, forward_origin={"type": "user"}), TEXT) is None  # someone else's words
    assert groupfind.org_in(con, _msg(forward_origin={"type": "channel", "chat": {"id": -100500}}), TEXT) == 1
    assert groupfind.org_in(con, _msg(), "Come to Open Mic tonight") == 1 and groupfind.org_in(con, _msg(), "all at t.me/mic_news") == 1
    assert groupfind.org_in(con, _msg(), "an open mic somewhere") is None
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, official, created_at) VALUES (2, 'deb', 'club', 'Debate Club', 'DC', 'laptop_3d', 1, 0)")
    assert groupfind.org_in(con, _msg(uid=20), "Debate Club invites you") == 2  # its words, not who passed them on
    assert groupfind.org_in(con, _msg(uid=20), "Debate Club and Open Mic invite you") is None  # two: the admin says
    con.execute("UPDATE orgs SET name = '\u0414\u0435\u0431\u0430\u0442\u043d\u044b\u0439 \u043a\u043b\u0443\u0431' WHERE id = 2")  # sentence case, as Russian names are
    assert groupfind.org_in(con, _msg(uid=20), "\u0414\u0435\u0431\u0430\u0442\u043d\u044b\u0439 \u043a\u043b\u0443\u0431 \u0437\u043e\u0432\u0451\u0442") == 2
    con.execute("UPDATE orgs SET name = 'Enactus' WHERE id = 2")  # one word: perhaps theirs, the admin says
    assert groupfind.org_in(con, _msg(uid=20), "Enactus invites you") is None and groupfind.org_in(con, _msg(uid=20), TEXT) == 1
    # a mirrored channel's own post is autoev's
    assert _go(con, cfg, monkeypatch, _msg(forward_origin={"type": "channel", "chat": {"id": -100500}})) == 0
    _model(monkeypatch, _library())
    _go(con, cfg, monkeypatch, _msg(uid=20))
    e = con.execute("SELECT * FROM events").fetchone()
    assert (e["status"], e["org_id"], e["created_by"]) == ("draft", 1, None)
    groupfind.stand_aside(con, e["id"])  # the channel posts it itself: the group's draft makes way
    assert not con.execute("SELECT 1 FROM events").fetchone()
    con.execute("DELETE FROM group_found")
    groupfind._seen.clear()
    _model(monkeypatch, _library())
    _go(con, cfg, monkeypatch, _msg(uid=20))
    con.execute("UPDATE events SET created_at = 0, updated_at = 0")
    con.execute("DELETE FROM org_members")
    monkeypatch.setattr(autoev, "SELF_PUBLISH", True)
    assert autoev.publish_due(con) == 0  # a group's find never goes out by itself, not even for a club nobody leads
    assert con.execute("SELECT status FROM events").fetchone()[0] == "draft"


def test_which_groups(env, monkeypatch):
    c, cfg, con, _ = _setup(env)
    calls = _model(monkeypatch)
    assert _go(con, cfg, monkeypatch, _msg(_chat(CLOSED, None))) == 0  # a closed group the app doesn't list
    assert not calls
    assert c.get("/api/admin/groups", headers=tma(61)).status_code == 403
    assert c.put(f"/api/admin/groups/{CLOSED}", json={"on": True}, headers=tma(61)).status_code == 403
    assert c.put("/api/admin/groups/-5", json={"on": True}, headers=tma(60)).status_code == 404
    assert c.get("/api/admin/groups", headers=tma(60)).json() == [{"id": CLOSED, "title": f"Group {CLOSED}", "name": "", "on": False}]
    # in the directory: read; switched off: not, also once it turned supergroup or our bot left
    con.execute("INSERT INTO chats (title, kind, url, created_at, status, tg_chat_id) VALUES ('Course', 'group', 'https://t.me/+x', 0, 'live', ?)", (CLOSED,))
    assert groupfind.reads(con, CLOSED, "", True) and groupfind.reads(con, CLOSED, "", False)
    for on in (True, False):
        assert c.put(f"/api/admin/groups/{CLOSED}", json={"on": on}, headers=tma(60)).status_code == 204
        assert groupfind.reads(con, CLOSED, "", True) is on
    groupfind.moved(con, CLOSED, -1002999)
    assert groupfind.off(con, -1002999)
    logic.bot_left(con, -1002999)
    assert groupfind.off(con, -1002999)
    # never: an event's chat, the forum's group; a public one only the userbot is in, not unless listed
    con.execute("INSERT INTO events (org_id, title, chat_id, created_at, updated_at) VALUES (1, 'x', ?, 0, 0)", (PUBLIC2,))
    assert not groupfind.reads(con, PUBLIC2, "kbtu_two", True)
    assert _go(con, dataclasses.replace(cfg, tgc_chat=PUBLIC), monkeypatch, _msg()) == 0
    assert not groupfind.reads(con, PUBLIC, "kbtu_talk", False)
    assert groupfind.reads(con, PUBLIC, "kbtu_talk", True)


def test_a_clubs_own_group_switched_off(env, monkeypatch):
    c, cfg, con, _ = _setup(env)
    con.execute("INSERT INTO chats (title, kind, url, created_at, status, org_id, tg_chat_id) VALUES ('Mic chat', 'group', 'https://t.me/+mic', 0, 'org', 1, ?)", (CLOSED,))
    assert c.put(f"/api/admin/groups/{CLOSED}", json={"on": False}, headers=tma(60)).status_code == 204
    assert _go(con, cfg, monkeypatch, _msg(_chat(CLOSED, None))) == 0


def test_caps_and_sweep(env, monkeypatch):
    _, cfg, con, _ = _setup(env)
    chat = _chat()
    assert [groupfind.wants(con, chat, f"{TEXT} {n}", True) for n in range(groupfind.CHAT_MAX + 1)] == [True] * groupfind.CHAT_MAX + [False]
    monkeypatch.setattr(groupfind, "DAY_MAX", 1)
    calls = _model(monkeypatch, _library())
    for n in range(2):
        asyncio.run(groupfind.propose(con, cfg, None, None, None, f"{TEXT} {n}", logic.now()))
    assert len(calls) == 1
    groupfind.sweep(con)
    assert con.execute("SELECT COUNT(*) FROM group_found").fetchone()[0] == 1
    con.execute("UPDATE group_found SET starts_at = ?", (logic.now() - 1,))
    groupfind.sweep(con)
    assert not con.execute("SELECT 1 FROM group_found").fetchone()


def test_the_userbot_reads_only_listed_groups(env, monkeypatch):
    _, cfg, con, _ = _setup(env)
    calls = _model(monkeypatch, _library())

    def message(cid, name):
        ent = Channel(id=cid, title="Course", photo=ChatPhotoEmpty(), date=None, megagroup=True, username=name)

        async def get_chat():
            return ent
        return NS(id=9, message=TEXT, action=None, sender=None, from_id=PeerUser(777), fwd_from=None, get_chat=get_chat,
                  date=datetime.datetime.fromtimestamp(time.time(), datetime.UTC))

    async def hear(*a):
        w = userbot.Mirror(cfg, None, con)
        await w.heard(message(*a))
        await asyncio.gather(*w.looks)
        if w.http:
            await w.http.aclose()
    asyncio.run(hear(3001, None))  # a closed one of its own: not even listed
    assert not calls and not con.execute("SELECT 1 FROM group_reads").fetchone()
    asyncio.run(hear(3002, "almaty_rent"))  # a public one the app doesn't list
    assert not calls and not con.execute("SELECT 1 FROM group_reads").fetchone()
    con.execute("INSERT INTO chats (title, kind, url, created_at, status) VALUES ('Course', 'group', 'https://t.me/KBTU_course', 0, 'live')")
    asyncio.run(hear(3003, "kbtu_course"))
    assert len(calls) == 1 and con.execute("SELECT link FROM group_found").fetchone()[0] == "https://t.me/kbtu_course/9"
