"""The Forum without barriers (logic/fchannel_free.py, `admin forum`): what the old rules refused goes out at once in a post
and a comment, the AI's doubt messages nobody, the four guarded things act as before
under a switch each, and `free off` brings the old rules back. Telegram and the AI are mocked."""
from __future__ import annotations

import pytest

from kbtu import admin, ai, config, logic
from test_core import env, login, tma  # noqa: F401  (env: the fixture)
from test_fchan_replies import clock, group_sends, world
from test_fchannel import tick
from test_forum_open import words_say
from test_forum_plus import T, plus, world as plus_world  # noqa: F401  (a fixture)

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
    assert state(w, "fchan_posts", pid) == ("live", "ad")        # the moderators' queue alone
    F.switch(w.con, "threat", False)                                                # counts only while the rest is free
    assert state(w, "fchan_posts", post(w, "I will break your legs").json()["id"])[0] == "hidden"
    F.switch(w.con, "free", True)
    assert post(w, "see kbtu.kz").status_code == 200


@pytest.mark.parametrize("harm", ["threat", "private", "sexual"])
def test_the_guarded_three_hide_as_before_each_by_its_switch(env, monkeypatch, harm):
    w = world(env, monkeypatch, word=harm)
    clock(monkeypatch)
    founder(w)
    words_say(monkeypatch, {"The first words": harm, "The second words": harm})
    p, r = post(w, "The first words", anon=True).json()["id"], comment(w, "The first words", anon=True).json()["id"]
    assert state(w, "fchan_posts", p)[0] == "hidden" and state(w, "fchan_replies", r)[0] == "hidden"
    for other in free.GUARDS:
        F.switch(w.con, other, other != harm)
    p, r = post(w, "The second words", anon=True).json()["id"], comment(w, "The second words", anon=True).json()["id"]
    assert state(w, "fchan_posts", p) == ("live", harm) and state(w, "fchan_replies", r) == ("live", harm)


@pytest.mark.parametrize("on", [True, False])
def test_the_help_path_has_its_switch(plus_world, on):  # noqa: F811
    _, _, con, _, now = plus_world
    con.execute("UPDATE fchan_posts SET body = 'I am thinking about suicide' WHERE id = 1")
    F.switch(con, "help", on)
    now[0] = T + plus.WAIT
    got = plus.claim(con)
    assert got is None if on else got["id"] == 1


@pytest.mark.parametrize("verdict,note", [("person", None), ("flag", "ai"), ("ad", "ad")])
def test_a_doubt_messages_nobody_and_rude_words_leave_no_note(env, monkeypatch, verdict, note):
    w = world(env, monkeypatch)
    clock(monkeypatch)
    founder(w)

    async def look(_cfg, _http, text, con=None, **kw):
        return verdict
    monkeypatch.setattr(ai, "screen_post", look)
    monkeypatch.setattr(ai, "screen_reply", look)
    p, r = post(w, RUDE, anon=True).json()["id"], comment(w, RUDE, anon=True).json()["id"]
    assert state(w, "fchan_posts", p) == ("live", note) and state(w, "fchan_replies", r) == ("live", note)
    assert not w.con.execute("SELECT 1 FROM bot_outbox WHERE user_id = (SELECT id FROM users WHERE is_founder = 1)").fetchone()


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
