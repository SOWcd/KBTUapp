"""Accepted into a club: the bot's second button into the club's own chat, and the one-person link made at its tap."""
from __future__ import annotations

import asyncio
import json
import time

import httpx
import pytest

from kbtu import bot_groups, casting, logic, outbox, outbox_chores, texts
from helpers import env, it_club, login, tma  # noqa: F401  (env: the fixture)

CHAT, PRES, ALI = -1007, 20, 21


class Telegram:
    """Our bot's rights in the group as `rights` says; keeps every call."""

    def __init__(self, rights: dict | None = None):
        self.rights = {"status": "administrator", "can_invite_users": True} if rights is None else rights
        self.calls: list[tuple[str, dict]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        method, body = request.url.path.rsplit("/", 1)[1], json.loads(request.content)
        self.calls.append((method, body))
        if method == "createChatInviteLink" and not self.rights.get("can_invite_users"):
            return httpx.Response(400, json={"ok": False, "error_code": 400, "description": "Bad Request: not enough rights"})
        result = self.rights if method == "getChatMember" else {"invite_link": "https://t.me/+one"} if method == "createChatInviteLink" else {"message_id": 1}
        return httpx.Response(200, json={"ok": True, "result": result})

    def named(self, method: str) -> list[dict]:
        return [b for m, b in self.calls if m == method]


@pytest.fixture
def club(env, con, monkeypatch):
    """Club 1 with its President; Ali has applied. The app's own Telegram calls go to `tg`."""
    c, cfg = env
    monkeypatch.setattr(outbox_chores, "_chores", lambda *_: None)
    pres, ali = login(c, PRES, "pres"), login(c, ALI, "ali")
    it_club(con, pres["id"])
    con.execute("UPDATE users SET can_dm = 1, lang = 'en'")
    c.post("/api/orgs/1/join-requests", headers=tma(ALI, "Ali"))
    return c, cfg, con, ali["id"]


def _link(con, how: str | None) -> None:
    """The club's group with our bot in it: its main one by Studio's label or the sync, or a loose one (None)."""
    cid = con.execute("INSERT INTO chats (title, kind, url, tg_chat_id, status, org_id, created_at) VALUES ('IT', 'group', 'https://t.me/+secret', ?, 'org', 1, 0)", (CHAT,)).lastrowid
    if how == "place":
        con.execute("INSERT INTO chat_place (chat_id, org_id, place, at) VALUES (?, 1, 'main', 0)", (cid,))
    elif how == "sync":
        con.execute("INSERT INTO chat_sync (chat_id, org_id, kind, created_at) VALUES (?, 1, 'main', 0)", (CHAT,))


def _accept(c, con) -> None:
    rid = con.execute("SELECT id FROM join_requests").fetchone()[0]
    assert c.post(f"/api/join-requests/{rid}/accept", headers=tma(PRES, "Pres")).status_code == 204


def _told(cfg, tg: Telegram) -> tuple[str, list[list[tuple[str, str]]]]:
    """The postman's round: Ali's message, its text and buttons as (words, start parameter)."""
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(tg)) as http:
            await outbox.send_due(cfg, http)
    asyncio.run(go())
    [m] = [b for b in tg.named("sendMessage") if b["chat_id"] == ALI and "Welcome to the team" in b["text"]]
    assert "t.me/+" not in json.dumps(m)  # never a way into the group in the message itself
    return m["text"], [[(b["text"], b["url"].rsplit("startapp=", 1)[1]) for b in row] for row in m["reply_markup"]["inline_keyboard"]]


OPEN = (texts.bot_message("en", "join_yes", org="")[1], "cl_1")
JOIN = (texts.CLUB_CHAT["en"], "cj_1")


@pytest.mark.parametrize("how", ["place", "sync"])
def test_accepted_with_the_clubs_main_group(club, how):
    c, cfg, con, _ = club
    _link(con, how)
    _accept(c, con)
    text, keys = _told(cfg, Telegram())
    assert keys == [[OPEN, JOIN]] and text == texts.bot_message("en", "join_yes", org="IT Club")[0]


@pytest.mark.parametrize("why", ["no group", "a loose group", "no right to invite", "removed before it went"])
def test_the_message_stays_as_it_was(club, why):
    c, cfg, con, ali = club
    if why != "no group":
        _link(con, None if why == "a loose group" else "place")
    _accept(c, con)
    if why == "removed before it went":
        logic.set_role(con, None, ali, 1, "none", "test")
    tg = Telegram({"status": "administrator", "can_invite_users": False} if why == "no right to invite" else None)
    assert _told(cfg, tg)[1] == [[OPEN]]
    assert c.get("/api/orgs/1", headers=tma(ALI, "Ali")).json()["clubChat"] is False  # the page agrees


def test_a_round_takes_people_the_same_way_unless_it_has_its_own_link(club):
    c, cfg, con, ali = club
    _link(con, "place")
    boss = logic.Viewer(con.execute("SELECT id FROM users WHERE tg_id = ?", (PRES,)).fetchone()[0], "user", True)
    for link, row in ((None, [(texts.bot_message("en", "round_yes", org="")[1], "cl_1"), JOIN]),
                      ("https://t.me/newcomers", [(texts.bot_message("en", "round_yes_group", org="")[1], "cl_1")])):
        rid = casting.open_round(con, boss, 1, {"title": "Fall", "closesAt": int(time.time()) + 86400, "departments": [], "groupLink": link})["id"]
        casting.apply(con, logic.Viewer(ali, "user", True), rid, {"departments": [], "answers": {}})
        casting.decide(con, boss, con.execute("SELECT id FROM round_apps WHERE round_id = ?", (rid,)).fetchone()[0], {"stage": "yes"})
        casting.send(con, boss, rid)
        assert _told(cfg, Telegram())[1] == [row]
        logic.set_role(con, None, ali, 1, "none", "test")


def _tap(c, monkeypatch, tg: Telegram, who: int = ALI):
    real = bot_groups._tg

    async def fake(cfg, _http, method, body, files=None):
        async with httpx.AsyncClient(transport=httpx.MockTransport(tg)) as http:
            return await real(cfg, http, method, body, files)
    with monkeypatch.context() as m:
        m.setattr(bot_groups, "_tg", fake)
        return c.post("/api/orgs/1/chat-link", headers=tma(who))


def test_the_tap_makes_a_link_for_one(club, monkeypatch):
    c, cfg, con, ali = club
    _link(con, "place")
    _accept(c, con)
    page = lambda: c.get("/api/orgs/1", headers=tma(ALI, "Ali")).json()["clubChat"]  # noqa: E731
    assert page() is True
    tg = Telegram()
    assert _tap(c, monkeypatch, tg).json() == {"url": "https://t.me/+one"}
    [made] = tg.named("createChatInviteLink")
    assert made["chat_id"] == CHAT and made["member_limit"] == 1 and 0 < made["expire_date"] - time.time() <= 601
    con.execute("INSERT INTO chat_seen (chat_id, tg_id, org_id, seen_at) VALUES (?, ?, 1, 0)", (CHAT, ALI))
    assert page() is False  # in the chat already: the page stops offering it


@pytest.mark.parametrize("why", ["removed", "banned in the club", "banned in the app", "never in it"])
def test_no_link_for_someone_out_of_the_club(club, monkeypatch, why):
    c, cfg, con, ali = club
    _link(con, "place")
    if why != "never in it":
        _accept(c, con)
    if why == "removed":
        logic.set_role(con, None, ali, 1, "none", "test")
    elif why == "banned in the club":
        con.execute("INSERT INTO org_bans (org_id, user_id, created_at) VALUES (1, ?, 0)", (ali,))
    elif why == "banned in the app":
        con.execute("UPDATE users SET banned_at = 1 WHERE id = ?", (ali,))
    tg = Telegram()
    assert _tap(c, monkeypatch, tg).status_code in (401, 403) and not tg.calls


def test_a_bot_that_may_not_invite_takes_the_button_away_until_it_may(club, monkeypatch):
    c, cfg, con, _ = club
    _link(con, "place")
    _accept(c, con)
    page = lambda: c.get("/api/orgs/1", headers=tma(ALI, "Ali")).json()["clubChat"]  # noqa: E731
    assert _tap(c, monkeypatch, Telegram({"status": "administrator"})).status_code == 503 and page() is False
    logic.chattree.invites(con, CHAT, {"status": "administrator", "can_invite_users": True})  # Telegram's my_chat_member
    assert page() is True
