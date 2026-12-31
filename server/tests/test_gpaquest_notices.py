"""GPA Quest's notices (logic/gpaquest_notices.py): the game's server signs an event (ES256, its own key: we hold the public
JWK), we queue our own template for the person behind its number and the postman sends it, everything checked again at
the send slot. 204 whoever it names, 400 a bad claim, 401 a bad signature or an expired event; one notice per jti."""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
from dataclasses import replace
from types import SimpleNamespace

import httpx
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from fastapi.testclient import TestClient

from helpers import delete_now, env, set_clock, tma  # noqa: F401  (env is a fixture)
from kbtu import app, logic, outbox, outbox_chores
from kbtu.logic import daily, gpaquest, gpaquest_notices
from test_gpaquest import YES, login

H = 3600
QUIET = outbox.QUIET  # conftest turns the quiet hours off for the other tests
GAME = ec.derive_private_key(12345678901234567890, ec.SECP256R1())  # the game's key, made up
OTHER = ec.derive_private_key(98765432109876543210, ec.SECP256R1())
ALI, BEK = 7, 8


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def jwk(k: ec.EllipticCurvePrivateKey) -> str:
    n = k.public_key().public_numbers()
    return json.dumps({"kty": "EC", "crv": "P-256", "x": _b64(n.x.to_bytes(32, "big")), "y": _b64(n.y.to_bytes(32, "big"))})


def sign(claims: dict, key=GAME, alg="ES256") -> str:
    enc = lambda d: _b64(json.dumps(d).encode())  # noqa: E731
    body = enc({"alg": alg, "typ": "JWT"}) + "." + enc(claims)
    r, s = decode_dss_signature(key.sign(body.encode(), ec.ECDSA(hashes.SHA256())))
    return body + "." + _b64(r.to_bytes(32, "big") + s.to_bytes(32, "big"))


@pytest.fixture
def w(env, con, monkeypatch):
    """Ali and Bek, both testers who said yes to the sign-in; the notices switched on with the game's key. It is noon."""
    c, cfg = env
    w = SimpleNamespace(con=con, t=logic.core.day_start(int(time.time())) + 12 * H, sent=[])
    set_clock(monkeypatch, lambda: w.t)
    monkeypatch.setattr(outbox, "now", lambda: w.t)
    monkeypatch.setattr(gpaquest_notices, "now", lambda: w.t)
    monkeypatch.setattr(outbox, "GAP", 0)
    monkeypatch.setattr(outbox_chores, "_chores", lambda *_: None)
    monkeypatch.setattr(gpaquest_notices, "_hits", {})
    w.cfg = replace(cfg, enable_gpaquest=True, enable_gpaquest_signin=True, enable_gpaquest_notices=True,
                    gpaquest_testers=frozenset({ALI, BEK}), gpaquest_event_key=jwk(GAME))
    w.c = TestClient(app.create(w.cfg))  # sets gpaquest_notices.KEY and TESTERS
    w.id = {tg: login(w.c, tg, name)["id"] for tg, name in ((ALI, "ali"), (BEK, "bek"))}
    for tg in (ALI, BEK):
        assert w.c.post("/api/gpaquest/consent", headers=tma(tg), json=YES).status_code == 204
    con.execute("UPDATE users SET can_dm = 1, lang = 'en'")
    con.execute("DELETE FROM bot_outbox")
    w.sub = {tg: con.execute("SELECT sub FROM gpaquest_people WHERE user_id = ?", (w.id[tg],)).fetchone()[0] for tg in (ALI, BEK)}
    w.n = 0

    def claims(who=ALI, **more):
        w.n += 1
        return {"iss": "gpaquest", "aud": "kbtuapp", "iat": w.t, "exp": w.t + 300, "jti": f"event-{w.n:04d}", "sub": w.sub[who],
                "kind": "duel", "from": "Aigerim", **more}

    def event(token=None, code=204, **more):
        r = w.c.post("/api/gpaquest/event", json={"event": token if token is not None else sign(claims(**more))})
        assert r.status_code == code, r.text
        return r

    def telegram(request):
        body = json.loads(request.content)
        if request.url.path.endswith("/sendMessage"):
            w.sent.append(body)
        return httpx.Response(200, json={"ok": True, "result": {"message_id": len(w.sent), "chat": {"id": body.get("chat_id"), "type": "private"}}})

    def go(at=None):
        """The postman's round now: what each chat heard."""
        w.t = at or w.t
        w.sent.clear()

        async def run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(telegram)) as http:
                await outbox.send_due(w.cfg, http)
        asyncio.run(run())
        return [(m["chat_id"], m["text"]) for m in w.sent]

    w.claims, w.event, w.go = claims, event, go
    w.queued = lambda: con.execute("SELECT COUNT(*) FROM bot_outbox WHERE kind LIKE 'gq_%'").fetchone()[0]
    return w


def test_off_or_no_key_the_route_is_404(env):
    c, cfg = env
    assert c.post("/api/gpaquest/event", json={"event": "x"}).status_code == 404  # off by default
    on = replace(cfg, enable_gpaquest=True, enable_gpaquest_signin=True, gpaquest_testers=frozenset({ALI}), enable_gpaquest_notices=True)
    assert TestClient(app.create(on)).post("/api/gpaquest/event", json={"event": "x"}).status_code == 404  # no key
    bad = TestClient(app.create(replace(on, gpaquest_event_key='{"kty":"EC","crv":"P-256","x":"AA","y":"AA"}')))
    assert bad.post("/api/gpaquest/event", json={"event": "x"}).status_code == 404  # not a key at all
    private = json.loads(jwk(GAME)) | {"d": "AA"}
    assert TestClient(app.create(replace(on, gpaquest_event_key=json.dumps(private)))).post("/api/gpaquest/event", json={"event": "x"}).status_code == 404
    signin_off = TestClient(app.create(replace(on, enable_gpaquest_signin=False, gpaquest_event_key=jwk(GAME))))
    assert signin_off.post("/api/gpaquest/event", json={"event": "x"}).status_code == 404  # on top of the sign-in's switch
    assert gpaquest_notices.TESTERS == frozenset()


def test_a_duel_reaches_the_person_with_our_words_and_a_button_into_the_game(w, caplog):
    caplog.set_level(logging.DEBUG)
    w.event(go="friends")
    assert w.go() == [(ALI, "⚔️ <b>Aigerim</b> challenges you to a duel in GPA Quest.")]
    button = w.sent[0]["reply_markup"]["inline_keyboard"][0][0]
    assert button["text"] == "Open the game" and button["url"].endswith("?startapp=gqo_friends")
    assert w.go() == []  # once
    for secret in (w.sub[ALI], "Aigerim", "eyJ"):
        assert secret not in caplog.text  # never the JWT, the number or the name


@pytest.mark.parametrize("kind,text", [("clan", "🛡 There's news in your GPA Quest clan — take a look."),
                                       ("friend", "👋 <b>Aigerim</b> wants to be friends in GPA Quest."),
                                       ("streak", "🔥 Your shared streak in GPA Quest is waiting — drop in today.")])
def test_each_kind_has_its_own_words(w, kind, text):
    w.event(kind=kind)
    assert w.go() == [(ALI, text)]
    assert w.sent[0]["reply_markup"]["inline_keyboard"][0][0]["url"].endswith("?startapp=gqo")  # no go: the game's start


def test_a_bad_signature_is_401(w):
    w.event(sign(w.claims(), key=OTHER), 401)
    t = sign(w.claims())
    w.event(t[:-4] + ("AAAA" if not t.endswith("AAAA") else "BBBB"), 401)
    w.event(sign(w.claims(), alg="none"), 401)
    head, body, _ = sign(w.claims()).split(".")
    w.event(f"{head}.{body}.", 401)
    w.event("not-a-jwt", 400)
    w.event(123, 400)
    assert w.queued() == 0


def test_expired_is_401_and_a_long_life_is_400(w):
    w.event(code=401, iat=w.t - 400, exp=w.t - 1)
    w.event(code=401, iat=w.t - 300, exp=w.t)
    w.event(code=400, exp=w.t + 301)  # at most iat + 300
    w.event(code=400, iat=w.t + 120, exp=w.t + 200)  # from the future
    w.event(code=400, iat=str(w.t))
    assert w.queued() == 0


@pytest.mark.parametrize("bad", [{"aud": "gpaquest"}, {"aud": ["kbtuapp"]}, {"iss": "someone"}, {"kind": "chat"}, {"jti": "short"},
                                 {"jti": "x" * 65}, {"jti": "has space!"}, {"sub": ""}, {"sub": 5}, {"go": "Friends"}, {"go": "a/b"},
                                 {"go": ""}, {"from": "x" * 25}, {"from": 5}])
def test_a_wrong_claim_is_400(w, bad):
    w.event(code=400, **bad)
    assert w.queued() == 0


def test_a_repeated_jti_is_one_notice(w):
    c = w.claims()
    for _ in range(3):
        w.event(sign(c))
    w.event(sign({**c, "kind": "friend", "exp": c["exp"] - 1}))  # the same jti, another kind: still the one
    assert w.queued() == 1
    assert len(w.go()) == 1
    w.event(sign({**c, "exp": c["exp"] - 2}))  # a retry after it went
    assert w.go() == []


def test_an_unknown_number_is_204_and_nothing(w):
    w.event(sub="someone-else-entirely")
    assert w.queued() == 0


def test_no_yes_today_no_tester_banned_or_leaving_is_204_and_nothing(w, monkeypatch):
    w.con.execute("UPDATE gpaquest_people SET version = 'gq0' WHERE user_id = ?", (w.id[ALI],))
    w.event()
    w.con.execute("UPDATE gpaquest_people SET version = ? WHERE user_id = ?", (gpaquest.CONSENT, w.id[ALI]))
    w.con.execute("UPDATE users SET banned_at = 1 WHERE id = ?", (w.id[BEK],))
    w.event(who=BEK)
    w.con.execute("UPDATE users SET banned_at = NULL, delete_at = ? WHERE id = ?", (w.t + 7 * 86400, w.id[BEK]))
    w.event(who=BEK)
    assert w.queued() == 0
    monkeypatch.setattr(gpaquest_notices, "TESTERS", frozenset({BEK}))  # Ali no longer a tester
    w.event()
    assert w.queued() == 0


def test_consent_withdrawn_between_arrival_and_sending(w):
    w.event()
    w.event(who=BEK)
    assert w.queued() == 2
    assert w.c.delete("/api/gpaquest/consent", headers=tma(ALI)).status_code == 204
    assert w.con.execute("SELECT COUNT(*) FROM bot_outbox WHERE user_id = ?", (w.id[ALI],)).fetchone()[0] == 0  # the name with it
    assert [chat for chat, _ in w.go()] == [BEK]


def test_a_yes_to_older_words_or_an_account_leaving_stops_a_queued_one(w):
    w.event()
    w.event(who=BEK)
    gpaquest.restored(w.con)  # a restored backup: everyone is asked again
    w.con.execute("UPDATE gpaquest_people SET version = ? WHERE user_id = ?", (gpaquest.CONSENT, w.id[BEK]))
    w.con.execute("UPDATE users SET delete_at = ? WHERE id = ?", (w.t + 86400, w.id[BEK]))
    assert w.go() == []
    assert {r[0] for r in w.con.execute("SELECT error FROM bot_outbox WHERE kind LIKE 'gq_%'")} == {"gone"}
    daily._forget_old(w.con)  # the night's sweep: Ali's yes is to older words, so his record goes; Bek's stays
    assert {r[0] for r in w.con.execute("SELECT user_id FROM bot_outbox WHERE kind LIKE 'gq_%'")} == {w.id[BEK]}


def test_the_switches_turned_off_off_completely_or_one_kind(w):
    w.c.patch("/api/me", headers=tma(BEK), json={"nGqDuel": False})
    w.event()
    w.event(who=BEK)                 # duels off for Bek: nothing kept
    w.event(who=BEK, kind="friend")  # his friends' still come
    assert w.queued() == 2
    assert [chat for chat, _ in w.go()] == [ALI, BEK]
    w.event()
    assert w.c.patch("/api/me", headers=tma(ALI), json={"nGpaQuest": False}).status_code == 200  # after it arrived: checked at the slot
    w.event()  # and nothing more is kept
    assert w.go() == []
    me = w.c.get("/api/me", headers=tma(ALI)).json()
    assert me["gqNotices"] is True and me["settings"]["nGpaQuest"] is False and me["settings"]["nGqDuel"] is True  # the four keep their positions
    w.c.patch("/api/me", headers=tma(ALI), json={"nGpaQuest": True, "nGqClan": False})
    w.event(kind="clan")
    w.event(kind="duel")
    assert [text.split()[0] for _, text in w.go()] == ["⚔️"]  # the clan's off, the duel's not


def test_never_at_night(w, monkeypatch):
    monkeypatch.setattr(outbox, "QUIET", QUIET)
    w.t += 11 * H + 1800  # 23:30
    w.event()
    assert w.go() == []
    assert w.go(w.t + 8 * H) == []  # 07:30
    assert [chat for chat, _ in w.go(w.t + 2 * H)] == [ALI]  # 09:30


@pytest.mark.parametrize("name,shown", [
    ("<b>x&", "&lt;b&gt;x&amp;"),                    # escaped
    ("Ai\u202egerim\u0007", "Aigerim"),              # control and direction characters out
    ("  Aigerim \n S. ", "Aigerim S."),              # one line
    ("t.me/spam", "A player"), ("@spam", "A player"), ("https://x.y", "A player"), ("evil.kz", "A player"), ("tg://x", "A player"), ("\u200b\u200b", "A player")])
def test_a_hostile_from_is_plain_or_no_name(w, name, shown):
    w.event(**{"from": name})
    assert w.go() == [(ALI, f"⚔️ <b>{shown}</b> challenges you to a duel in GPA Quest.")]


def test_without_from_a_player(w):
    c = w.claims()
    del c["from"]
    w.event(sign(c))
    assert w.go() == [(ALI, "⚔️ <b>A player</b> challenges you to a duel in GPA Quest.")]


def test_the_route_is_bounded(w, monkeypatch):
    monkeypatch.setattr(gpaquest_notices, "A_MINUTE", 3)
    for _ in range(3):
        w.event()
    w.event(code=429)


def test_twenty_a_day_to_one_person(w):
    for _ in range(21):
        w.event()  # the game still hears 204
    assert w.queued() == 20
    w.event(who=BEK)
    assert w.queued() == 21  # another person's day is their own
    w.t += 86401
    w.event()
    assert w.queued() == 22


def test_export_and_deletion_cover_it(w):
    w.event(go="friends")
    w.go()
    out = gpaquest.export_account(w.con, w.id[ALI])
    assert out["gpaquestNotices"] == [{"kind": "duel", "sent": w.t, "from": "Aigerim", "go": "friends"}]
    w.event(who=BEK)
    delete_now(w.c, w.cfg, tma(BEK))
    assert w.con.execute("SELECT COUNT(*) FROM bot_outbox WHERE user_id = ?", (w.id[BEK],)).fetchone()[0] == 0


def test_texts_in_three_languages_with_a_push_each():
    from kbtu import texts
    for lang in ("ru", "kk", "en"):
        for k in gpaquest_notices.OUTBOX:
            text, button = texts.bot_message(lang, k, who="Aigerim")
            assert text[0] in "⚔🛡👋🔥" and button and text.push[0] and text.push[1]
