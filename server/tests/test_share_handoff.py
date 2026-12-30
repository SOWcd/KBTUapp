"""Sharing outside the Mini App (a browser, the phone apps): /api/share with handoff holds the server's own card for the
bot (core.share_hold) and answers with the bot's start link; /start sh_<secret> sends that card once, with a button
that offers it in inline mode to the account that opened it alone; an hour, then gone. A right goes only to its maker."""
from __future__ import annotations

import asyncio

import httpx
import pytest

from kbtu import bot, bot_inline, bot_dm, logic, texts
from kbtu.logic.seats import ev_ref
from test_afisha import OFF, _event, _setup
from test_core import env, login, set_clock, tma  # noqa: F401  (env is a fixture)


def _start(con, cfg, tg, arg, lang="en"):
    return bot_dm._welcome(con, cfg, {"chat": {"id": tg, "type": "private"}, "date": logic.now(), "text": f"/start {arg}",
                                   "from": {"id": tg, "language_code": lang}})


def _inline(con, cfg, tg, query):
    return bot_inline.inline_answer(cfg, con, {"id": "q", "from": {"id": tg, "language_code": "en"}, "query": query})


def test_share_handoff(env, con, monkeypatch):
    c, cfg = env
    ali = login(c, 61, "ali")
    con.execute("INSERT INTO achievement_grants (user_id, code, created_at) VALUES (?, 'bugs', 0)", (ali["id"],))
    A = tma(61, "Ali")

    r = c.post("/api/share", headers=A, json={"kind": "aw", "code": "bugs", "handoff": True}).json()
    assert set(r) == {"open"} and r["open"].startswith(f"https://t.me/{cfg.bot_username}?start=sh_")
    secret = r["open"].split("start=sh_")[1]
    assert len(secret) == 22 and len("sh_" + secret) <= 64  # Telegram's start parameter: 64 characters at most
    held = con.execute("SELECT value FROM meta WHERE key = ?", (f"share:{secret}",)).fetchone()
    assert held and '"tg": 61' in held[0]

    # another account's inline query, before any start: nothing
    assert _inline(con, cfg, 62, "sh_" + secret)["results"] == []

    # the maker: the card as it will look, one button into Telegram's chat picker carrying the secret
    out = _start(con, cfg, 61, "sh_" + secret)
    assert "\U0001f3c5" in out["text"] and "photo" not in out
    [[button]] = out["reply_markup"]["inline_keyboard"]
    # in the app's language the maker uses (Russian here), over Telegram's
    assert button["text"] == texts.SHARE_SEND["ru"] and button["switch_inline_query_chosen_chat"]["query"] == "sh_" + secret
    assert "url" not in button  # not the card's own button: the giver never claims it by mistake
    # once: the same start again is refused
    assert _start(con, cfg, 61, "sh_" + secret)["text"].startswith("⏳")

    # the Share button's inline query: exactly the card the Mini App would have sent, for the maker alone, never cached
    body = _inline(con, cfg, 61, "sh_" + secret)
    [card] = body["results"]
    assert card["type"] == "article" and card["reply_markup"]["inline_keyboard"][0][0]["url"].endswith(f"startapp=aw_bugs_{ev_ref(ali['id'])}")
    assert body["cache_time"] == 0 and body["is_personal"]
    assert _inline(con, cfg, 61, "sh_" + "x" * 22)["results"] == []          # a made-up secret
    assert _inline(con, cfg, 61, "sh_../" + secret)["results"] == []          # not a secret's shape

    # an event: its photo card, sent as a photo
    _, _, off = _setup(c, cfg)
    ev = _event(c, off, OFF, "Hack night")
    r = c.post("/api/share", headers=A, json={"kind": "ev", "id": ev, "handoff": True}).json()
    out = _start(con, cfg, 61, r["open"].split("start=")[1])
    assert out["photo"].startswith("https://") and "Hack night" in out["caption"]
    assert out["reply_markup"]["inline_keyboard"][0][0]["switch_inline_query_chosen_chat"]["query"].startswith("sh_")

    # an hour later: gone, and the sweep removes it
    later = logic.now() + logic.core.SHARE_TTL + 1
    set_clock(monkeypatch, lambda: later)
    assert _inline(con, cfg, 61, "sh_" + secret)["results"] == []
    logic.ms_sweep(con)
    assert not con.execute("SELECT 1 FROM meta WHERE key = ?", (f"share:{secret}",)).fetchone()

    # a cap an hour: each card may mint a link
    monkeypatch.setattr(logic.core, "SHARE_AN_HOUR", 2)
    for _ in range(2):
        assert c.post("/api/share", headers=A, json={"kind": "aw", "code": "bugs", "handoff": True}).status_code == 200
    assert c.post("/api/share", headers=A, json={"kind": "aw", "code": "bugs", "handoff": True}).json()["error"] == "rate_limited"

    # the Mini App's own way is unchanged: no handoff, no held card
    n = con.execute("SELECT COUNT(*) FROM meta WHERE key >= 'share:' AND key < 'share;'").fetchone()[0]
    assert c.post("/api/share", headers=A, json={"kind": "aw", "code": "bugs", "link": True}).json()["link"] == f"https://t.me/{cfg.bot_username}?startapp=aw_bugs_{ev_ref(ali['id'])}"
    assert con.execute("SELECT COUNT(*) FROM meta WHERE key >= 'share:' AND key < 'share;'").fetchone()[0] == n

    # deleting the account takes the held cards with it
    logic.account.delete_me(con, logic.Viewer(ali["id"], "user", True))
    assert not con.execute("SELECT 1 FROM meta WHERE key >= 'share:' AND key < 'share;'").fetchone()


@pytest.mark.parametrize("mode", ["link", "handoff", "prepared"])
def test_share_preparation_stays_off_the_event_loop(env, monkeypatch, mode):
    c, cfg = env
    con, _, org = _setup(c, cfg)
    calls = []

    def off_loop(name, fn):
        def call(*args, **kwargs):
            with pytest.raises(RuntimeError, match="no running event loop"):
                asyncio.get_running_loop()
            calls.append(name)
            return fn(*args, **kwargs)
        return call

    monkeypatch.setattr(logic, "invite", off_loop("invite", logic.invite))
    monkeypatch.setattr(logic, "share_hold", off_loop("hold", logic.share_hold))
    monkeypatch.setattr(logic.core, "rate_attempt", off_loop("rate", logic.core.rate_attempt))

    async def telegram(_cfg, _http, method, body):
        assert method == "savePreparedInlineMessage" and body["user_id"] == OFF
        return httpx.Response(200, json={"ok": True, "result": {"id": "prepared"}})

    monkeypatch.setattr(bot, "_tg", telegram)
    r = c.post("/api/share", headers=tma(OFF), json={"kind": "join", "id": org, mode: True})
    assert r.status_code == 200
    assert set(r.json()) == ({"link", "text"} if mode == "link" else {"open"} if mode == "handoff" else {"id"})
    assert "invite" in calls and "rate" in calls
    assert ("hold" in calls) == (mode == "handoff")
    assert con.execute("SELECT COUNT(*) FROM org_invites WHERE org_id = ?", (org,)).fetchone()[0] == 1
    con.close()


def test_share_from_another_telegram_account(env, con):
    """Telegram on the phone may be open on another account than the app's (the friend invite, Dec 30): a card anyone may
    pass on goes to whoever opens it first, a card that mints a right waits for its maker."""
    c, cfg = env
    ali = login(c, 61, "ali")
    r = c.post("/api/share", headers=tma(61, "Ali"), json={"kind": "rf", "id": "0", "handoff": True}).json()
    start = r["open"].split("start=")[1]
    out = _start(con, cfg, 62, start)
    [[button]] = out["reply_markup"]["inline_keyboard"]
    assert button["switch_inline_query_chosen_chat"]["query"] == start
    [card] = _inline(con, cfg, 62, start)["results"]  # the button works on the account that opened it
    assert card["id"].startswith("rf-")
    assert _inline(con, cfg, 61, start)["results"] == []
    assert _start(con, cfg, 61, start)["text"].startswith("⏳")  # once

    for kind in ("join", "gl", "pres", "recap"):
        held = "sh_" + logic.share_hold(con, ali["id"], 61, {"id": f"{kind}-1-1", "type": "article", "input_message_content": {
            "message_text": "a right", "link_preview_options": {"is_disabled": True}}})
        out = _start(con, cfg, 62, held)
        assert out["text"].startswith("⏳") and "sh_" not in str(out) and "a right" not in str(out)
        assert _inline(con, cfg, 62, held)["results"] == []
        if kind != "recap":  # off by default
            assert _start(con, cfg, 61, held)["text"] == "a right"  # its maker still gets it
            assert _start(con, cfg, 62, held)["text"].startswith("⏳")  # used: says nothing more
