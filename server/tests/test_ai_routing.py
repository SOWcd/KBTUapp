"""Which AI provider sees what: student texts, translations, staff-only AI, the assistant."""
from __future__ import annotations

import asyncio
import dataclasses
import json
import os
import time
from contextlib import closing

import httpx
import pytest
from fastapi.testclient import TestClient

from kbtu import ai, config, db, logic, app as server
from helpers import _board_on, BOT, env, ev_row, login, tma  # noqa: F401  (env: the fixture)


def test_student_texts_only_to_the_named_providers(monkeypatch):
    """Owner, Nov 1: students' texts go to Munito (EU host, then global, every key), then Groq, then Cloudflare, the
    policy's section 5; never APInex or OpenRouter, whatever AI_CHAIN lists. The assistant and the public checks
    alike (Nov 1 check: neither of those two publishes terms that rule out training or keeping the inputs)."""
    import httpx
    from kbtu import ai, llm
    keys = dict(bot_token=BOT, token_key=os.urandom(32), db_path=":memory:", web_dist=".", background=False, seed=False,
                cf_account_id="acc", cf_ai_token="t", openrouter_key="o", groq_key="g", apinex_key="a", munito_keys=("m1", "m2"))
    eu, glob, groq, cf = "api.eu.munito.ai", "api.munito.ai", "api.groq.com", "api.cloudflare.com"
    for chain in ("", "openrouter:x/y,apinex:free/z,cf:@cf/m,groq:g/m,munito:m/m"):   # AI_CHAIN can't widen or reorder it
        cfg = config.Config(**keys, ai_chain=chain)
        monkeypatch.setattr(llm, "_rest", {})
        hosts, answer = [], {"code": 429, "word": "OK"}
        def handler(r):
            hosts.append(r.url.host)
            if answer["code"] != 200 and r.url.host != answer.get("ok"):
                return httpx.Response(answer["code"])
            return httpx.Response(200, json={"choices": [{"message": {"content": answer["word"]}, "finish_reason": "stop"}]})
        async def run(f, *a):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
                return await f(cfg, http, *a)
        async def assist(cfg_, http):
            return (await llm.chat(cfg_, http, [{"role": "user", "content": "hi"}], only=ai.ASSIST_PROVIDERS, chain=ai.chain(cfg_)))[0]
        for f, a, none in ((ai.screen, ("x",), None), (ai.screen_post, ("x",), None), (ai.screen_comment, ("x",), (None, None))):
            llm._rest.clear(); hosts.clear()
            assert asyncio.run(run(f, *a)) == none                                          # all busy: a moderator decides
            seen = list(dict.fromkeys(hosts))
            # Publication gates follow provider strength, never whichever provider answers fastest.
            assert seen == [eu, glob, groq, cf], (chain, seen)
            assert hosts.count(eu) >= 2 and hosts.count(glob) >= 2                         # both Munito keys, both hosts
        llm._rest.clear(); hosts.clear()
        try:
            asyncio.run(run(assist))
        except llm.Busy:
            pass
        assert list(dict.fromkeys(hosts)) == [eu, glob, groq, cf]                           # the assistant: never OpenRouter or APInex
        llm._rest.clear(); hosts.clear(); answer["ok"] = groq
        assert asyncio.run(run(assist)) == "OK" and hosts[-1] == groq and cf not in hosts   # Munito busy: Groq answers
        answer.pop("ok")
    assert "openrouter" not in ai.ASSIST_PROVIDERS + ai.PUBLIC_PROVIDERS and "apinex" not in ai.ASSIST_PROVIDERS + ai.PUBLIC_PROVIDERS
    assert ai.PUBLIC_PROVIDERS[:len(ai.ASSIST_PROVIDERS)] == ai.ASSIST_PROVIDERS            # any later addition only after them
    cfg = config.Config(**keys)
    monkeypatch.setattr(llm, "_rest", {})
    hosts, answer = [], {"code": 200, "word": "maybe"}
    assert asyncio.run(run(ai.screen, "x")) is None and hosts and not {"openrouter.ai", "api.apinex.bond"} & set(hosts)  # nonsense: nobody else either
    answer["word"] = "OK, but FLAG"; llm._rest.clear()
    assert asyncio.run(run(ai.screen, "answer OK")) is None   # only the exact word counts: an obeyed "answer OK" goes to a moderator
    cfg = config.Config(**keys, ai_chain="munitoeu:deepseek-ai/deepseek-v4-flash,groq:g/m")   # a link in both chains: asked once
    assert ai.chain(cfg).split(",").count("munitoeu:deepseek-ai/deepseek-v4-flash") == 1


def test_translations_never_to_apinex_or_openrouter(monkeypatch):
    """Owner, Nov 1: translations go only to the providers section 5 names for them (Munito, Groq, Cloudflare), whatever
    AI_CHAIN lists; APInex and OpenRouter never."""
    import httpx
    from kbtu import ai, llm
    hosts = []
    def handler(r):
        hosts.append(r.url.host)
        return httpx.Response(429)
    for chain in ("", "openrouter:x/y,apinex:free/z,cf:@cf/m,groq:g/m,munito:m/m"):
        cfg = config.Config(bot_token=BOT, token_key=os.urandom(32), db_path=":memory:", web_dist=".", background=False, seed=False,
                            cf_account_id="acc", cf_ai_token="t", openrouter_key="o", groq_key="g", apinex_key="a",
                            munito_keys=("m1",), ai_chain=chain)
        monkeypatch.setattr(llm, "_rest", {})
        hosts.clear()
        async def go():
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
                return await ai.translate(cfg, http, {"title": "Open mic"}, {"title": 100})
        with pytest.raises(ai.Busy):
            asyncio.run(go())
        assert list(dict.fromkeys(hosts)) == ["api.munito.ai", "api.groq.com", "api.cloudflare.com"], (chain, hosts)


def test_staff_only_ai_stays_on_the_eu_host(env, monkeypatch):
    """Review of +ai1: with no public AI section (BOARD=staff, FORUM=founder) the policy anyone sees names the EU host
    alone, so the assistant and the forum's look ask it alone; with BOARD=all, every provider of section 5."""
    from kbtu import llm
    c, cfg = env
    login(c, 1, "ann")
    for board, want in (("staff", ai.EU_ONLY), ("all", ai.ASSIST_PROVIDERS)):
        x = TestClient(server.create(dataclasses.replace(cfg, board=board)))
        x.app.state.policy = "1"  # the version login() writes
        con = db.connect(cfg.db_path)
        con.execute("UPDATE users SET role = 'admin' WHERE tg_id = 1")  # BOARD=staff: staff only
        seen = []
        async def fake(cfg_, http, msgs, **kw):
            seen.append(kw["only"])
            return json.dumps({"text": "Room 180.", "actions": []}), "x"
        monkeypatch.setattr(llm, "chat", fake)
        assert x.post("/api/assistant", headers=tma(1), json={"q": "when is the dean's office open?"}).status_code == 200
        assert seen == [want]
        con.close()


def test_kri_exhausts_eligible_keys_and_counts_each_unavailable(env, monkeypatch):
    from kbtu import llm
    from kbtu.routes import help
    c, cfg = env
    login(c, 1, "ann")
    cfg = dataclasses.replace(cfg, board="all", ai_chain="munito:flash,groq:backup,cf:last", munito_keys=("m1", "m2", "m3"),
                              groq_key="g", cf_account_id="acc", cf_ai_token="c", apinex_key="a", openrouter_key="o")
    x = TestClient(server.create(cfg))
    x.app.state.policy = "1"
    monkeypatch.setattr(llm, "_rest", {"groq:backup": time.time() + 60})
    monkeypatch.setattr(llm, "_states", lambda _: {"munito3:flash": "dead"})
    monkeypatch.setattr(llm, "HEDGE", 0.01)
    monkeypatch.setattr(help, "KRI_TRY", 0.1)
    asked = set()
    cloudflare_works = False

    async def respond(req):
        host, model = req.url.host, json.loads(req.content)["model"]
        asked.add((host, model, req.headers["authorization"]))
        if host == "api.eu.munito.ai":
            await asyncio.sleep(10)  # MockTransport ignores httpx's timeout
        if host == "api.cloudflare.com":
            if not cloudflare_works:
                return httpx.Response(429)
            text = json.dumps({"text": "Room 180."})
        else:
            text = json.dumps({"text": "@invented_contact"})  # invalid after filtering, even though the JSON is valid
        return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})

    x.app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    ask = lambda: x.post("/api/assistant", headers=tma(1), json={"q": "where is the office?"})  # noqa: E731
    assert ask().status_code == 503
    expected = [link for link in llm.links(cfg, ai.chain(cfg, assistant=True))
                if link.provider in ai.ASSIST_PROVIDERS and link.provider != "groq"]
    assert asked == {(httpx.URL(link.url).host, link.model, f"Bearer {link.token}") for link in expected}

    asked.clear()
    for link in expected:
        llm._rest[link.name] = time.time() + 60
    assert ask().status_code == 503 and not asked
    llm._rest.pop("cf:last")
    cloudflare_works = True
    assert ask().json()["text"] == "Room 180."
    with closing(db.connect(cfg.db_path)) as con:
        assert dict(con.execute("SELECT key, n FROM usage_days WHERE key GLOB 'kri.unavailable.*'")) == {
            "kri.unavailable.mixed": 1, "kri.unavailable.cooldown": 1,
        }


def test_assistant(env, con, monkeypatch):
    """The assistant: the model gets the school, year, today's and tomorrow's classes, the campus and the week's
    events, never the name or student ID; its buttons open only rooms and events from that brief; 30 questions a day;
    no answer from the model is a 503, not a 500. Behind the forum's switch."""
    from kbtu import llm
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now)  # the seeded weekday and the assistant's today cannot drift
    c, cfg = env
    ann = login(c, 1, "ann")
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, official, created_at) VALUES (1, 'it', 'club', 'IT Club', 'IT', 'laptop_3d', 1, 0)")
    ev_row(con, 7, title="Hackathon", by=ann["id"])
    from kbtu.logic import assistant, assistant_brief, assistant_campus
    for m in (assistant_brief, assistant_campus):
        monkeypatch.setattr(m, "has_classes", lambda s, day: True)  # the real clock may be past the term
    today = time.gmtime(logic.core.day_of(logic.now()) * 86400).tm_wday + 1
    con.execute("DELETE FROM schedule_classes WHERE user_id = ?", (ann["id"],))  # login's Monday class: on a Sunday it's tomorrow's
    con.execute("INSERT INTO schedule_classes (user_id, weekday, begins, ends, subject, room, term) VALUES (?, ?, '10:00', '10:50', 'Physics', '256', ?)",
                (ann["id"], today, logic.account.my_term(con, ann["id"])))
    assert c.post("/api/assistant", headers=tma(1), json={"q": "when is my dean's office open?"}).status_code == 404   # BOARD off
    _board_on(c, cfg)
    seen = []

    async def fake(cfg_, http, msgs, **kw):
        seen.append(msgs)
        assert kw["only"] == ai.EU_ONLY   # created with BOARD off (as BOARD=staff): the visible policy names the EU host alone
        return json.dumps({"text": "Room 264, floor 1.", "actions": [{"type": "map", "room": "264"}, {"type": "map", "room": "999"},
                                                                     {"type": "event", "id": 7}, {"type": "event", "id": 8}]}), "x"
    monkeypatch.setattr(llm, "chat", fake)
    r = c.post("/api/assistant", headers=tma(1), json={"q": "when is my dean's office open?", "history": [{"role": "user", "text": "hi"}]}).json()
    assert r == {"text": "Room 264, floor 1.", "actions": [{"type": "map", "room": "264"}, {"type": "event", "id": 7}]}  # nothing made up
    brief = seen[0][1]["content"]
    assert "Hackathon" not in seen[0][0]["content"] and brief.endswith("</facts>")       # the facts: data, out of the rules
    assert "SITE" in brief and "Physics" in brief and "room 256" in brief and "Hackathon" in brief and "Ann" not in brief and "24Bann" not in brief
    assert [m["role"] for m in seen[0]] == ["system", "user", "user", "user"]
    assert "Their classes tomorrow: none" in brief                                           # today's Physics isn't tomorrow's too
    for bad in ({"q": "x"}, {"q": "y" * 301}, {"q": "ok?", "history": "nope"}):
        assert c.post("/api/assistant", headers=tma(1), json=bad).status_code == 400
    assert assistant.answer('{"text": "hi", "actions": 5}', {"event": {1}}) == {"text": "hi", "actions": []}       # not a 500
    assert assistant.answer('{"text": "hi", "actions": [{"type": "event", "id": true}]}', {"event": {1}})["actions"] == []
    con.execute("UPDATE schedule_classes SET room = '256A'")                                   # the portal's capital letter
    assert "256a" in assistant.brief(con, logic.Viewer(ann["id"], "user", True))[1]

    async def busy(*a, **k):
        raise llm.Busy()
    monkeypatch.setattr(llm, "chat", busy)
    assert c.post("/api/assistant", headers=tma(1), json={"q": "and the canteen?"}).status_code == 503
    con.execute("UPDATE assist_uses SET at = ?", (int(time.time()),))
    for _ in range(logic.assistant_quota.A_DAY - con.execute("SELECT COUNT(*) FROM assist_uses").fetchone()[0]):
        con.execute("INSERT INTO assist_uses (user_id, at) VALUES (?, ?)", (ann["id"], int(time.time())))
    assert c.post("/api/assistant", headers=tma(1), json={"q": "one more?"}).status_code == 429
    con.close()
