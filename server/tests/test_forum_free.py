"""The Forum without barriers (logic/fchannel_free.py, `admin forum`): what the old rules refused goes out at once in a post
and a comment, the AI's doubt is one message to the founder with Open and Remove, the four guarded things act as before
under a switch each, and `free off` brings the old rules back. Telegram and the AI are mocked."""
from __future__ import annotations

import json

import pytest

from kbtu import admin, ai, config, logic, outbox, texts
from test_core import env, login, tma  # noqa: F401  (env: the fixture)
from test_fchan_replies import clock, group_sends, world
from test_fchannel import tick
from test_forum_open import words_say
from test_forum_plus import T, plus, world as plus_world  # noqa: F401  (a fixture)
from test_tgcomments import hear, postman

F, free = logic.fchannel, logic.fchannel_free
RUDE = "\u0421\u0443\u043a\u0430 \u0410\u043c\u0438\u0440 \u0445\u0430\u043d"
REFUSED = ["see kbtu.kz", "write @someone", "call me +7 701 123 45 67", RUDE, "x", "!!!", "I saw it all\n\u2014 Dana S"]


def post(w, body: str, uid: int = 1, **extra):
    return w.c.post("/api/forum-posts", headers=tma(uid), json={"body": body, **extra})


def comment(w, body: str, uid: int = 2, **extra):
    return w.c.post(f"/api/forum-posts/{w.pid}/thread", headers=tma(uid), json={"body": body, **extra})


def founder(w, uid: int = 9) -> int:
    me = login(w.c, uid, "boss")["id"]
    w.con.execute("UPDATE users SET role = 'admin', is_founder = 1, can_dm = 1 WHERE id = ?", (me,))
    w.con.execute("DELETE FROM bot_outbox")
    return me


def flags(w) -> list[tuple]:
    return [(r[0], json.loads(r[1])["items"]) for r in w.con.execute("SELECT user_id, payload FROM bot_outbox WHERE kind = 'fch_flag' ORDER BY id")]


def told(w, t, monkeypatch) -> list[dict]:
    """The founder's messages, once their time has come."""
    monkeypatch.setattr(outbox, "now", lambda: t[0])
    w.tg.calls.clear()
    t[0] += free.GROUP + 1
    postman(w.cfg, w.tg)
    return [b for b in w.tg.of("sendMessage") if b["chat_id"] == 9]


def tap(w, uid: int, data: str, sent: dict) -> None:
    message = {"message_id": 500, "date": logic.now(), "chat": {"id": uid, "type": "private"}, "text": sent["text"], "reply_markup": sent["reply_markup"]}
    w.tg.calls.clear()
    hear(w.cfg, w.tg, {"callback_query": {"id": "q", "from": {"id": uid}, "data": data, "message": message}})


def state(w, table: str, rid: int) -> tuple:
    return tuple(w.con.execute(f"SELECT status, note FROM {table} WHERE id = ?", (rid,)).fetchone())


@pytest.mark.parametrize("anon", [False, True])
def test_what_was_refused_goes_out_at_once(env, monkeypatch, anon):
    w = world(env, monkeypatch)
    t = clock(monkeypatch)
    w.tg.calls.clear()
    for body in REFUSED:
        r = post(w, body, anon=anon)
        assert r.status_code == 200 and r.json()["status"] == "live", (body, r.text)
        r = comment(w, body, anon=anon)
        assert r.status_code == 200 and r.json()["state"] == "soon", (body, r.text)
        tick(w.cfg, w.tg, w.con)
    assert len(w.tg.of("sendMessage")) >= 2 * len(REFUSED)
    assert [b["text"].split("\n")[0].rstrip("\u2063") for b in group_sends(w.tg)] == [b.split("\n")[0] for b in REFUSED]
    # the same words go out again; only the app's own retry of a send whose answer was lost is the one already in
    t[0] += 100
    for r in (post(w, "see kbtu.kz", anon=anon, again=True), comment(w, "see kbtu.kz", anon=anon, again=True)):
        assert r.status_code == 400 and r.json()["message"] == "duplicate"
    assert post(w, "see kbtu.kz", anon=anon).status_code == 200 and comment(w, "see kbtu.kz", anon=anon).status_code == 200
    # an edit and a poll's option too
    pid = w.con.execute("SELECT id FROM fchan_posts WHERE body = 'see kbtu.kz' AND tg_msg > 0").fetchone()[0]
    assert w.c.post(f"/api/forum-posts/{pid}/edit", headers=tma(1), json={"body": "see t.me/x"}).status_code == 200
    assert post(w, "Where do we meet?", anon=anon, poll={"options": ["kbtu.kz", "@someone"], "days": 1}).status_code == 200


def test_the_switch_brings_the_old_rules_back(env, monkeypatch):
    w = world(env, monkeypatch, word="ad")
    clock(monkeypatch)
    founder(w)
    F.switch(w.con, "free", False)
    for body, why in ((REFUSED[0], "links"), (REFUSED[1], "links"), (REFUSED[2], "links"), ("!!!", "short"), (REFUSED[6], "signature")):
        for r in (post(w, body), comment(w, body)):
            assert r.status_code == 400 and r.json()["message"] == why, (body, r.text)
    words_say(monkeypatch, {"Essays for money, write me": "ad", "I will break your legs": "threat"})
    pid = post(w, "Essays for money, write me").json()["id"]
    assert state(w, "fchan_posts", pid) == ("live", "ad") and flags(w) == []        # the moderators' queue alone, as before
    F.switch(w.con, "threat", False)                                                # counts only while the rest is free
    assert state(w, "fchan_posts", post(w, "I will break your legs").json()["id"])[0] == "hidden"
    F.switch(w.con, "free", True)
    assert post(w, "see kbtu.kz").status_code == 200


@pytest.mark.parametrize("harm", ["threat", "private", "sexual"])
def test_the_guarded_three_hide_as_before_each_by_its_switch(env, monkeypatch, harm):
    w = world(env, monkeypatch, word=harm)
    clock(monkeypatch)
    boss = founder(w)
    words_say(monkeypatch, {"The first words": harm, "The second words": harm})
    p, r = post(w, "The first words", anon=True).json()["id"], comment(w, "The first words", anon=True).json()["id"]
    assert state(w, "fchan_posts", p)[0] == "hidden" and state(w, "fchan_replies", r)[0] == "hidden"
    assert flags(w) == []                                                           # nothing of it is up
    for other in free.GUARDS:
        F.switch(w.con, other, other != harm)
    p, r = post(w, "The second words", anon=True).json()["id"], comment(w, "The second words", anon=True).json()["id"]
    assert state(w, "fchan_posts", p) == ("live", harm) and state(w, "fchan_replies", r) == ("live", harm)
    assert flags(w) == [(boss, [["p", p], ["r", r]])]


@pytest.mark.parametrize("on", [True, False])
def test_the_help_path_has_its_switch(plus_world, on):  # noqa: F811
    _, _, con, _, now = plus_world
    con.execute("UPDATE fchan_posts SET body = 'I am thinking about suicide' WHERE id = 1")
    F.switch(con, "help", on)
    now[0] = T + plus.WAIT
    got = plus.claim(con)
    assert got is None if on else got["id"] == 1


def test_the_founder_gets_one_message_and_removes_from_it(env, monkeypatch):
    w = world(env, monkeypatch, word="ai")
    t = clock(monkeypatch)
    boss = founder(w)
    words_say(monkeypatch, {"Essays for money, write me": "ad"})

    async def look(_cfg, _http, text, con=None, **kw):
        return "flag"
    monkeypatch.setattr(ai, "screen_reply", look)
    p, r = post(w, "Essays for money, write me").json()["id"], comment(w, "They are all liars").json()["id"]
    assert flags(w) == [(boss, [["p", p], ["r", r]])]
    assert not w.con.execute("SELECT 1 FROM bot_outbox WHERE user_id IN (?, ?) AND kind LIKE 'fch_h%'", (w.ann["id"], w.bob["id"])).fetchone()
    [sent] = told(w, t, monkeypatch)
    why = texts.FORUM_FLAG["ru"]["why"]
    assert why["ad"] in sent["text"] and why["ai"] in sent["text"] and "Essays" not in sent["text"] and "liars" not in sent["text"]
    keys = sent["reply_markup"]["inline_keyboard"]
    assert [row[0]["url"].rsplit("=", 1)[1] for row in keys] == [f"fp_{p}", f"fp_{w.pid}"]
    assert [row[1]["callback_data"] for row in keys] == [f"fx:p:{p}", f"fx:r:{r}"]
    assert told(w, t, monkeypatch) == []                                                         # once

    tap(w, 2, f"fx:p:{p}", sent)                                                    # not the founder
    assert state(w, "fchan_posts", p)[0] == "live" and not w.tg.of("editMessageText")
    tap(w, 9, f"fx:p:{p}", sent)
    assert state(w, "fchan_posts", p)[0] == "hidden" and state(w, "fchan_replies", r)[0] == "live"
    [new] = w.tg.of("editMessageText")
    assert new["text"].endswith(f"1. {texts.FORUM_FLAG['ru']['removed']}") and [[b["text"] for b in row] for row in new["reply_markup"]["inline_keyboard"]] == [[b["text"] for b in row] for row in keys[1:]]
    assert w.c.post(f"/api/forum-posts/{p}/restore", headers=tma(9)).status_code == 204  # undone in Admin
    assert state(w, "fchan_posts", p)[0] == "live"
    assert w.c.delete(f"/api/forum-replies/{r}", headers=tma(2)).status_code == 204  # its author was first
    tap(w, 9, f"fx:r:{r}", sent)
    assert texts.FORUM_FLAG["ru"]["gone"] in w.tg.of("editMessageText")[0]["text"]


def test_no_message_about_a_text_gone_or_fine_by_now_and_many_are_counted(env, monkeypatch):
    w = world(env, monkeypatch)
    t = clock(monkeypatch)
    founder(w)
    words_say(monkeypatch, {f"Essays for money {i}": "ad" for i in range(13)})
    first = post(w, "Essays for money 0").json()["id"]
    assert w.c.delete(f"/api/forum-posts/{first}", headers=tma(1)).status_code == 204
    kept = post(w, "Essays for money 0").json()["id"]
    assert w.c.post(f"/api/forum-posts/{kept}/mod", headers=tma(9), json={"ok": True}).status_code == 204  # a moderator let it be
    assert told(w, t, monkeypatch) == []
    for i in range(1, 13):
        assert post(w, f"Essays for money {i}").status_code == 200
    [sent] = told(w, t, monkeypatch)
    assert len(sent["reply_markup"]["inline_keyboard"]) == free.SHOWN + 1
    assert texts.FORUM_FLAG["ru"]["more"].format(n=2) in sent["text"]


def test_the_admin_command(env, monkeypatch, capsys):
    w = world(env, monkeypatch)
    monkeypatch.setattr(config, "load", lambda: w.cfg)
    admin.main(["forum"])
    assert capsys.readouterr().out.split() == ["free:", "on", "threat:", "on", "private:", "on", "sexual:", "on", "help:", "on"]
    admin.main(["forum", "free", "off"])
    assert not F.on(w.con, "free") and "free: off" in capsys.readouterr().out
    admin.main(["forum", "free", "on"])
    assert F.on(w.con, "free")
    with pytest.raises(SystemExit):
        admin.main(["forum", "words", "off"])
