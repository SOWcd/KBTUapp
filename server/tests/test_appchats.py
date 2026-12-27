"""The app's own channel and group (logic/appchats.py): joins and leaves heard from the bot become /api/me's two flags,
a stranger is never kept, the daily look is claimed once, Telegram's answers, and deletion."""
from __future__ import annotations

import asyncio

from kbtu import db
from kbtu.logic import appchats
from test_core import delete_now, env, login, tma  # noqa: F401  (env is a fixture)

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
    assert got == {"channel": True, "group": False}
    appchats.save(con, uid, got)
    assert appchats.mine(con, uid) == {"inChannel": True, "inGroup": False, "inForum": False}
    # the network or the bot's rights: that chat is left as it was
    answers["@KBTUappNews"] = None
    answers["@KBTUappTop"] = {"ok": False, "error_code": 400, "description": "Bad Request: member list is inaccessible"}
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
