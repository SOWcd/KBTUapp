"""The app's own channel and group (logic/appchats.py): joins and leaves heard from the bot become /api/me's two flags,
a stranger is never kept, the daily look is claimed once, Telegram's answers, and deletion."""
from __future__ import annotations

import asyncio

import pytest

from kbtu import db
from kbtu.logic import appchats
from test_core import delete_now, env, ev_row, it_club, login, tma  # noqa: F401  (env is a fixture)

A, STRANGER = 1, 77


def _upd(name: str, tg: int, status: str) -> dict:
    return {"chat": {"id": -100123, "username": name}, "new_chat_member": {"user": {"id": tg}, "status": status}}


def test_joins_and_leaves_drive_the_flags(env, con):
    c, cfg = env
    uid = login(c, A, "ali")["id"]
    me = lambda: c.get("/api/me", headers=tma(A)).json()  # noqa: E731
    assert (me()["inChannel"], me()["inGroup"], me()["inForum"]) == (False, False, False)
    assert appchats.heard(con, _upd("KBTUappForum", A, "member")) and me()["inForum"]
    assert appchats.heard(con, _upd("kbtuappnews", A, "member"))  # Telegram's name in any case
    assert appchats.heard(con, _upd("KBTUappTop", A, "administrator"))
    assert (me()["inChannel"], me()["inGroup"]) == (True, True)
    assert appchats.heard(con, _upd("KBTUappNews", A, "left"))  # left: the row is back
    assert (me()["inChannel"], me()["inGroup"]) == (False, True)
    assert appchats.heard(con, _upd("KBTUappTop", A, "restricted")) and not me()["inGroup"]  # restricted, not a member
    # another chat is not ours; a stranger in ours is not kept
    assert not appchats.heard(con, _upd("SomeClub", A, "member"))
    assert appchats.heard(con, _upd("KBTUappNews", STRANGER, "member"))
    assert con.execute("SELECT COUNT(*) FROM app_chats").fetchone()[0] == 1
    delete_now(c, cfg, tma(A))
    assert con.execute("SELECT COUNT(*) FROM app_chats WHERE user_id = ?", (uid,)).fetchone()[0] == 0


def test_the_daily_look(env, con):
    c, cfg = env
    uid = login(c, A, "ali")["id"]
    assert not appchats.looked(con, uid, 1000)  # /api/me asks this before it takes the write lock
    with db.tx(con):
        assert appchats.due(con, uid, 1000) == A
    assert appchats.looked(con, uid, 1000 + appchats.DAY - 1) and not appchats.looked(con, uid, 1000 + appchats.DAY)
    with db.tx(con):
        assert appchats.due(con, uid, 1000 + appchats.DAY - 1) is None  # claimed: once a day
        assert appchats.due(con, uid, 1000 + appchats.DAY) == A
    answers = {"@KBTUappNews": {"ok": True, "result": {"status": "member"}},
               "@KBTUappTop": {"ok": False, "error_code": 400, "description": "Bad Request: user not found"}, "@KBTUappForum": None}

    async def call(method, params):
        assert method == "getChatMember" and params["user_id"] == A
        return answers[params["chat_id"]]
    got = asyncio.run(appchats.look(call, A))
    assert got == {"channel": True}
    appchats.save(con, uid, got)
    assert appchats.mine(con, uid) == {"inChannel": True, "inGroup": False, "inForum": False}
    # the network or the bot's rights: that chat is left as it was
    answers["@KBTUappNews"] = None
    answers["@KBTUappTop"] = {"ok": False, "error_code": 400, "description": "Bad Request: chat not found"}
    assert asyncio.run(appchats.look(call, A)) == {}


def test_a_broadcasts_opens_ask_telegram_one_person_a_second(env, con):
    """Everyone opens the app at once: the looks don't eat the bot's calls the broadcast itself needs."""
    c, cfg = env
    ali, bob = login(c, A, "ali")["id"], login(c, 2, "bob")["id"]
    with db.tx(con):
        assert appchats.due(con, ali, 1000) == A
        assert appchats.looked(con, bob, 1000) and appchats.due(con, bob, 1000) is None  # this second is taken
        assert appchats.due(con, bob, 1001) == 2                                         # his next open asks


def test_the_asks_to_come_in(env, con):
    """Off by default; then only a chat Telegram said I am not in, never on the first day, the channel twice at most a
    week apart, the group once and for the active, a "no" for good, one ask a day; the counts name nobody."""
    c, cfg = env
    uid = login(c, A, "ali")["id"]
    join = lambda: c.get("/api/me", headers=tma(A)).json().get("join")  # noqa: E731
    say = lambda kind, what: c.post("/api/me/join", json={"kind": kind, "what": what}, headers=tma(A))  # noqa: E731
    n = lambda key: (con.execute("SELECT SUM(n) FROM usage_days WHERE key = ?", (key,)).fetchone()[0] or 0)  # noqa: E731
    back = lambda days: con.execute("UPDATE join_asks SET at = at - ? WHERE user_id = ?", (days * appchats.DAY, uid))  # noqa: E731
    appchats.save(con, uid, {"channel": False, "group": False})
    con.execute("UPDATE users SET created_at = created_at - 2 * 86400 WHERE id = ?", (uid,))
    assert join() is None and say("channel", "show").status_code == 204 and not n("join.channel.a.show")  # the switch is off
    con.execute("INSERT INTO meta (key, value) VALUES (?, 'a')", (appchats.SWITCH,))
    assert join() == {"look": "a", "ask": "channel"}  # the Forum's channel: Telegram has not answered, so not asked
    con.execute("UPDATE users SET created_at = ? WHERE id = ?", (appchats.core.now(), uid))
    assert join() is None  # the first day
    con.execute("UPDATE users SET created_at = created_at - 2 * 86400 WHERE id = ?", (uid,))
    say("channel", "no")  # nothing was drawn: not an answer
    say("channel", "show"), say("channel", "go"), say("channel", "go")
    assert (n("join.channel.a.show"), n("join.channel.a.go"), n("join.channel.a.no")) == (1, 1, 0)
    assert join() is None  # today's ask is spent
    back(6)
    assert join() is None  # the channel's second: a week after
    back(1)
    assert join() == {"look": "a", "ask": "channel"}
    say("channel", "show"), say("channel", "no")
    back(30)
    assert join() is None  # a no; and the group is for the active
    day = appchats.core.day_of(appchats.core.now())
    con.executemany("INSERT OR IGNORE INTO visits (day, user_id) VALUES (?, ?)", [(day - i, uid) for i in range(4)])
    con.execute("INSERT INTO fchan_posts (user_id, body, status, created_at) VALUES (?, 'made up', 'live', ?)", (uid, appchats.core.now()))
    assert join() == {"look": "a", "ask": "group"}
    say("group", "show")
    back(30)
    assert join() is None  # once
    appchats.save(con, uid, {"forum": False})
    assert join() == {"look": "a", "forum": True}
    con.execute("INSERT INTO meta (key, value) VALUES (?, 'on')", (appchats.NOTICE,))
    assert join() == {"look": "a", "forum": True, "notice": True}
    say("forum", "show"), say("forum", "push")
    back(30)
    assert join() is None
    # came in after the ask: counted once; one who was never asked is not
    appchats.heard(con, _upd("KBTUappNews", A, "member")), appchats.heard(con, _upd("KBTUappNews", A, "left")), appchats.heard(con, _upd("KBTUappNews", A, "member"))
    assert n("join.channel.a.in") == 1 and "channel a: show 2, go 1, no 1, push 0, in 1" in appchats.counts(con)
    delete_now(c, cfg, tma(A))
    assert con.execute("SELECT COUNT(*) FROM join_asks").fetchone()[0] == 0


@pytest.fixture
def signup(env, con):
    c, _ = env
    uid = login(c, A, "ali")["id"]
    it_club(con, login(c, 2, "pres")["id"])
    ev_row(con)
    con.execute("UPDATE users SET created_at = created_at - 2 * 86400 WHERE id = ?", (uid,))
    return c, uid


def _draw(c, **body):
    response = c.post("/api/me/join/show", headers=tma(A), json=body)
    assert response.status_code == 200
    return response.json()


@pytest.mark.parametrize(("membership", "expected"), [
    ({"channel": False, "group": False}, ["channel", "group"]),
    ({"channel": True, "group": False}, ["group"]),
    ({"channel": False, "group": True}, ["channel"]),
    ({"channel": True, "group": True}, []),
    ({"channel": False}, ["channel"]),
    ({"channel": True}, []),
    ({}, []),
])
def test_signup_offer_claims_known_nonmembers_once(signup, con, membership, expected):
    c, uid = signup
    appchats.save(con, uid, membership)
    con.execute("INSERT INTO meta VALUES (?, 'on')", (appchats.OFFER,))
    assert c.get("/api/me", headers=tma(A)).json()["joinOffer"] is True
    assert _draw(c, event=1) == []
    r = c.post("/api/events/1/registration", headers=tma(A), json={})
    assert r.json()["my"]["status"] == "going"
    assert _draw(c, event=1) == expected
    assert _draw(c, event=1) == []  # another device, before either answers
    if expected:
        assert "post-signup offer (on): shown 0" in appchats.counts(con)
        for _ in range(2):
            assert c.post("/api/me/join", headers=tma(A), json={"what": "show", "offer": True}).status_code == 204
        assert c.post("/api/me/join", headers=tma(A), json={"what": "no", "offer": True}).status_code == 204
        assert "post-signup offer (on): shown 1, taps 0, no 1, joined 0" in appchats.counts(con)
        assert _draw(c, event=1) == []
        con.execute("UPDATE join_asks SET offer_at = offer_at - ?", (2 * appchats.DAY,))
        ev_row(con, id=2)
        assert c.post("/api/events/2/registration", headers=tma(A), json={}).json()["my"]["status"] == "going"
        assert _draw(c, event=2) == []


def test_offer_and_older_asks_share_the_day_and_keep_their_counts(signup, con):
    c, uid = signup
    appchats.save(con, uid, {"channel": False, "group": False, "forum": False})
    con.executemany("INSERT INTO meta VALUES (?, ?)", [(appchats.OFFER, "on"), (appchats.SWITCH, "a")])
    assert c.post("/api/events/1/registration", headers=tma(A), json={}).json()["my"]["status"] == "going"
    assert _draw(c, kind="channel") == ["channel"]
    assert _draw(c, event=1) == []
    assert c.post("/api/me/join", headers=tma(A), json={"kind": "channel", "what": "no"}).status_code == 204
    con.execute("UPDATE join_asks SET at = at - ?", (8 * appchats.DAY,))
    assert _draw(c, event=1) == ["group"]  # the channel's earlier no still stands
    assert _draw(c, kind="forum") == []  # a stale /api/me offering the Forum loses to the draw
    for _ in range(2):
        assert c.post("/api/me/join", headers=tma(A), json={"kind": "group", "what": "go", "offer": True}).status_code == 204
        appchats.save(con, uid, {"group": True})
    appchats.save(con, uid, {"group": False})
    assert "post-signup offer (on): shown 1, taps 1, no 0, joined 1" in appchats.counts(con)
    assert "channel a: show 1, go 0, no 1, push 0, in 0" in appchats.counts(con)
    con.execute("UPDATE join_asks SET offer_at = offer_at - ?", (2 * appchats.DAY,))
    ev_row(con, id=2)
    assert c.post("/api/events/2/registration", headers=tma(A), json={}).json()["my"]["status"] == "going"
    assert _draw(c, event=2) == []  # joined and left, still never another offer
    assert _draw(c, kind="forum") == ["forum"]  # the Forum still has its normal turn on a later day


def test_signup_offer_ignores_disabled_failed_queued_and_held_signups(signup, con):
    c, uid = signup
    appchats.save(con, uid, {"channel": False, "group": False})
    go = lambda eid: c.post(f"/api/events/{eid}/registration", headers=tma(A), json={})  # noqa: E731
    assert go(1).json()["my"]["status"] == "going"
    assert "joinOffer" not in c.get("/api/me", headers=tma(A)).json()
    assert _draw(c, event=1) == []
    con.execute("INSERT INTO meta VALUES (?, 'on')", (appchats.OFFER,))
    assert go(404).status_code == 404
    assert _draw(c, event=404) == []
    ev_row(con, id=2, seats=1)
    bob = login(c, 3, "bob")
    assert bob["id"] != uid
    assert c.post("/api/events/2/registration", headers=tma(3), json={}).json()["my"]["status"] == "going"
    assert go(2).json()["my"]["status"] == "waitlist"
    assert _draw(c, event=2) == []
    ev_row(con, id=3, price=1000, pay_to_name="Club", pay_phone="+77000000000")
    assert go(3).json()["my"]["status"] == "hold"
    assert _draw(c, event=3) == []
    assert con.execute("SELECT COUNT(*) FROM join_asks").fetchone()[0] == 0
    now = appchats.core.now()
    con.execute("INSERT INTO files (id, sha256, kind, mime, bytes, path, created_at) VALUES (1, 'qa', 'receipt', 'image/webp', 1, 'qa', ?)", (now,))
    con.execute("""INSERT INTO receipts (registration_id, file_id, via, flags, created_at)
        SELECT id, 1, 'app', 'unreadable', ? FROM registrations WHERE event_id = 3 AND user_id = ?""", (now, uid))
    con.execute("UPDATE registrations SET status = 'going', hold_until = NULL WHERE event_id = 3 AND user_id = ?", (uid,))
    assert _draw(c, event=3) == []  # the person still sees the receipt warning
    con.execute("UPDATE receipts SET reviewed_at = ?", (now,))
    assert _draw(c, event=3) == ["channel", "group"]


def test_offer_ignores_unconfirmed_and_rebound_telegram_membership(signup, con):
    c, uid = signup
    con.execute("INSERT INTO meta VALUES (?, 'on')", (appchats.OFFER,))
    con.execute("INSERT INTO app_chats (user_id, known) VALUES (?, 3)", (uid,))  # old builds recorded some errors as nonmembers
    assert c.post("/api/events/1/registration", headers=tma(A), json={}).json()["my"]["status"] == "going"
    assert _draw(c, event=1) == []
    appchats.save(con, uid, {"channel": False}, A)
    con.execute("UPDATE users SET tg_id = ? WHERE id = ?", (STRANGER, uid))
    appchats.save(con, uid, {"channel": False}, A)  # an old Telegram lookup returned after the move
    assert appchats.draw_offer(con, uid, 1) == []
