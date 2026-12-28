"""The iPhone app: Sign in with Apple, linked sign-ins, push tokens, and one channel per person: push or the bot
(logic/apple.py, apns.py, push.py)."""
import asyncio
import base64
import hashlib
import json
import secrets
import time
from contextlib import closing
from dataclasses import replace

import httpx
import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from fastapi.testclient import TestClient

from kbtu import apns, app as server, db, logic, outbox, push
from kbtu.logic import apple, web_auth
from test_core import delete_now, env, login, tma  # noqa: F401
from test_web_auth import ORIGIN, WEB, WRITE, bot_notice, bot_finish, bot_start, widget
from test_core import set_clock


BUNDLE = "kz.sow.kbtu"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)
DEVICE = "ab" * 32


def b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def id_token(nonce: str, sub: str = "001234.abc.0001", key=KEY, **over) -> str:
    now = logic.now()
    claims = {"iss": apple.ISSUER, "aud": BUNDLE, "sub": sub, "iat": now, "exp": now + 600,
              "nonce": hashlib.sha256(nonce.encode()).hexdigest(), "nonce_supported": True, **over}
    head = b64(json.dumps({"alg": "RS256", "kid": "k1"}).encode())
    body = b64(json.dumps(claims).encode())
    sig = key.sign(f"{head}.{body}".encode(), padding.PKCS1v15(), hashes.SHA256())
    return f"{head}.{body}.{b64(sig)}"


def proof(sub: str = "001234.abc.0001", **over) -> dict:
    nonce = secrets.token_hex(16)
    return {"token": id_token(nonce, sub, **over), "nonce": nonce, "consent": apple.CONSENT}


@pytest.fixture
def phone(env, monkeypatch):
    """The iPhone app's web view: the browser session, with IOS_BUNDLE_ID set and Apple's key known."""
    _, cfg = env
    cfg = replace(cfg, ios_bundle=BUNDLE)
    monkeypatch.setattr(apple, "_load_keys", lambda kid: KEY.public_key() if kid == "k1" else None)
    return TestClient(server.create(cfg), base_url=ORIGIN), cfg


def apple_in(c, body=None):
    return c.post("/api/web/apple", headers=WRITE, json=body or proof())


def test_apple_makes_an_account_once(phone):
    c, cfg = phone
    assert apple_in(c).status_code == 204
    me = c.get("/api/me", headers=WEB).json()
    assert me["logins"] == {"telegram": False, "apple": True}
    saved = c.patch("/api/me", headers=WRITE, json={"theme": "dark"}).json()
    assert saved["settings"]["theme"] == "dark" and saved["logins"] == me["logins"]
    with db.connect(cfg.db_path) as con:
        tg, dm = con.execute("SELECT tg_id, can_dm FROM users WHERE id = ?", (me["id"],)).fetchone()
        assert apple.SYNTH < tg < 2**53 and dm == 0  # no Telegram behind it: the bot never writes
    other = TestClient(c.app, base_url=ORIGIN)
    assert apple_in(other).status_code == 204
    assert other.get("/api/me", headers=WEB).json()["id"] == me["id"]  # the same Apple ID: the same account


def test_apple_token_refused(phone, env):
    c, cfg = phone
    spent = proof()
    assert apple_in(c, spent).status_code == 204
    assert apple_in(TestClient(c.app, base_url=ORIGIN), spent).json()["message"] == "web_login"  # one tap, one sign-in
    now = logic.now()
    for bad in (proof(aud="kz.other"), proof(iss="https://evil"), proof(exp=now - 1), proof(iat=now - apple.FRESH - 5),
                proof(key=OTHER), {**proof(), "nonce": secrets.token_hex(16)}, {**proof(), "consent": "no"},
                {**proof(), "token": "a.b"}, {**proof(), "nonce": "short"}):
        r = TestClient(c.app, base_url=ORIGIN).post("/api/web/apple", headers=WRITE, json=bad)
        assert r.status_code == 403, bad
    assert c.post("/api/web/apple", headers=WEB, json=proof()).json()["message"] == "csrf"  # no Origin: refused
    off, _ = env
    assert TestClient(off.app, base_url=ORIGIN).post("/api/web/apple", headers=WRITE, json=proof()).status_code == 404


def test_telegram_ids_never_in_the_apple_range(phone):
    c, _ = phone
    assert c.get("/api/me", headers=tma(apple.SYNTH + 5)).status_code == 403


def test_link_telegram_to_an_apple_account(phone):
    c, cfg = phone
    assert apple_in(c).status_code == 204
    uid = c.get("/api/me", headers=WEB).json()["id"]
    assert c.post("/api/me/devices", headers=WRITE, json={"token": DEVICE, "consent": apple.CONSENT}).status_code == 204
    state = secrets.token_hex(16)
    url = c.get(f"/api/me/logins/telegram?state={state}", headers=WEB).json()["url"]
    assert "oauth.telegram.org/auth" in url and f"state%3D{state}" in url  # back to the tab that started it, marked
    for bad in ("", "short", "x" * 40 + "&evil=1"):  # the mark is the tab's own nonce, nothing else rides on the URL
        assert c.get("/api/me/logins/telegram", params={"state": bad}, headers=WEB).status_code == 400
    login(c, 816, "own")  # 816 is a student of its own already: never merged
    assert c.post("/api/me/logins/telegram", headers=WRITE, json=widget(816)).json()["message"] == "telegram_taken"
    old = c.cookies[web_auth.COOKIE]
    assert c.post("/api/me/logins/telegram", headers=WRITE, json=widget(815)).status_code == 204
    assert c.cookies[web_auth.COOKIE] != old  # a new session: the tg_id change ended the old one
    me = c.get("/api/me", headers=WEB).json()
    assert me["id"] == uid and me["logins"] == {"telegram": True, "apple": True}
    assert c.get("/api/me", headers=tma(815)).json()["id"] == uid  # the Mini App now opens the same account
    with db.connect(cfg.db_path) as con:
        assert push.live(con, uid, logic.now()) == [(DEVICE, "apns")]  # the iPhone's push carried to the new session
    assert c.post("/api/me/logins/telegram", headers=WRITE, json=widget(817)).json()["message"] == "telegram_linked"


def test_link_telegram_through_the_app_sign_in_sheet(phone):
    c, cfg = phone
    assert apple_in(c).status_code == 204
    state = secrets.token_hex(16)
    url = c.get("/api/me/logins/telegram", params={"state": state, "ios": 1}, headers=WEB).json()["url"]
    back = httpx.URL(url).params["return_to"]
    assert url.startswith("https://oauth.telegram.org/auth?") and back == f"https://{cfg.domain}/tg-back?state={state}"
    r = c.get("/tg-back", params={"state": "x\"'><script>"})
    assert r.status_code == 200 and "x\"'><script>" not in r.text  # nothing from the request is written into the page
    assert "location.replace('kbtuapp://tglink'+location.search+location.hash)" in r.text  # one fixed scheme
    csp = r.headers["content-security-policy"]
    assert "script-src 'sha256-" in csp and "unsafe-inline" not in csp and r.headers["cache-control"] == "no-store"


def test_sign_in_with_telegram_through_the_app_sign_in_sheet(phone):
    c, cfg = phone
    state = secrets.token_hex(16)
    url = c.get("/api/web/telegram", params={"state": state}, headers=WEB).json()["url"]  # signed out: the entrance
    assert httpx.URL(url).params["return_to"] == f"https://{cfg.domain}/tg-back?state={state}"
    assert c.get("/api/web/telegram", params={"state": "short"}, headers=WEB).status_code == 400
    assert c.post("/api/web/login", headers=WRITE, json=widget(818)).status_code == 204  # the proof signs in as the widget's


def test_link_and_unlink_apple_on_a_telegram_account(phone):
    c, cfg = phone
    assert c.post("/api/web/login", headers=WRITE, json=widget(715)).status_code == 204
    uid = c.get("/api/me", headers=WEB).json()["id"]
    assert c.post("/api/me/logins/apple", headers=WRITE, json=proof("sub.715")).status_code == 204
    fresh = TestClient(c.app, base_url=ORIGIN)
    assert apple_in(fresh, proof("sub.715")).status_code == 204
    assert fresh.get("/api/me", headers=WEB).json()["id"] == uid
    stranger = TestClient(c.app, base_url=ORIGIN)
    assert apple_in(stranger, proof("sub.other")).status_code == 204  # an Apple-made account
    assert stranger.delete("/api/me/logins/apple", headers=WRITE).json()["message"] == "last_login"  # its only way in
    assert c.post("/api/me/logins/apple", headers=WRITE, json=proof("sub.other")).json()["message"] == "apple_taken"
    assert fresh.post("/api/me/devices", headers=WRITE, json={"token": DEVICE, "consent": apple.CONSENT}).status_code == 204
    assert c.delete("/api/me/logins/apple", headers=WRITE).status_code == 204
    assert c.get("/api/me", headers=WEB).json()["logins"] == {"telegram": True, "apple": False}
    # the session Apple opened ends with the unlink (it may be a thief's), its push token with it; mine stays
    assert fresh.get("/api/me", headers=WEB).status_code == 401
    with db.connect(cfg.db_path) as con:
        assert not con.execute("SELECT 1 FROM push_devices").fetchone()
    assert stranger.get("/api/me", headers=WEB).status_code == 200  # another account's sessions untouched


def test_sign_out_and_deletion_take_the_apple_data(phone):
    c, cfg = phone
    assert apple_in(c).status_code == 204
    assert c.post("/api/me/devices", headers=WRITE, json={"token": "XYZ", "consent": apple.CONSENT}).status_code == 400
    assert c.post("/api/me/devices", headers=WRITE, json={"token": DEVICE}).status_code == 403  # no consent
    assert c.post("/api/me/devices", headers=WRITE, json={"token": DEVICE, "consent": apple.CONSENT}).status_code == 204
    assert c.post("/api/web/logout", headers=WRITE).status_code == 204
    with db.connect(cfg.db_path) as con:
        assert not con.execute("SELECT 1 FROM push_devices").fetchone()  # signed out: no more pushes to that phone
    assert apple_in(c).status_code == 204
    assert c.post("/api/me/devices", headers=WRITE, json={"token": DEVICE, "consent": apple.CONSENT}).status_code == 204
    # an Apple account sees its week to change its mind, and can keep itself
    at = c.post("/api/me/delete", headers=WRITE, json={}).json()["deleteAt"]
    assert at and c.get("/api/me", headers=WEB).json()["deleteAt"] == at
    assert c.post("/api/me/keep", headers=WRITE).json()["deleteAt"] is None
    delete_now(c, cfg, WRITE)
    with db.connect(cfg.db_path) as con:
        assert not con.execute("SELECT 1 FROM identities").fetchone() and not con.execute("SELECT 1 FROM push_devices").fetchone()


def _tokens(cfg) -> list:
    with db.connect(cfg.db_path) as con:
        return sorted(r[0] for r in con.execute("SELECT token FROM push_devices"))


def test_push_tokens_bounded_and_withdrawn(phone):
    c, cfg = phone
    assert apple_in(c, proof("sub.many")).status_code == 204
    reg = lambda cl, tok: cl.post("/api/me/devices", headers=WRITE, json={"token": tok, "consent": apple.CONSENT})  # noqa: E731
    for i in range(20):  # one session is one phone: its last token only
        assert reg(c, f"{i:02x}" * 32).status_code == 204
    assert _tokens(cfg) == ["13" * 32]
    phones = [TestClient(c.app, base_url=ORIGIN) for _ in range(apple.DEVICES + 2)]
    for i, p in enumerate(phones):
        assert apple_in(p, proof("sub.many")).status_code == 204 and reg(p, f"{0x40 + i:02x}" * 32).status_code == 204
    assert len(_tokens(cfg)) == apple.DEVICES  # an account's phones: the longest unseen pushed out
    # notifications turned off in iOS Settings: this phone's token goes, the others stay
    last = f"{0x40 + len(phones) - 1:02x}" * 32
    assert last in _tokens(cfg)  # the newest phone is never the one pushed out
    assert phones[-1].delete("/api/me/devices", headers=WRITE).status_code == 204
    assert last not in _tokens(cfg) and len(_tokens(cfg)) == apple.DEVICES - 1


def test_push_stops_when_the_session_expires(phone):
    c, cfg = phone
    assert apple_in(c).status_code == 204
    uid = c.get("/api/me", headers=WEB).json()["id"]
    assert c.post("/api/me/devices", headers=WRITE, json={"token": DEVICE, "consent": apple.CONSENT}).status_code == 204
    with db.connect(cfg.db_path) as con:
        assert push.live(con, uid, logic.now()) == [(DEVICE, "apns")]
        # the session's 90 days are up, the token was seen a minute ago, and the night's sweep hasn't run
        con.execute("UPDATE web_sessions SET created_at = ?", (logic.now() - web_auth.MAX_AGE - 60,))
        assert push.live(con, uid, logic.now()) == []
        assert not con.execute(f"SELECT {push.LIVE.format('?')}", (uid, *push.bounds(logic.now()))).fetchone()[0]
        con.execute("UPDATE web_sessions SET created_at = ?, last_used_at = ?", (logic.now(), logic.now() - web_auth.IDLE - 1))
        assert push.live(con, uid, logic.now()) == []  # idle too long: the same


def _postman(cfg, telegram: list):
    def tg(request):
        if request.url.path.endswith("/sendMessage"):
            telegram.append(request)
        return httpx.Response(200, json={"ok": True, "result": {}})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(tg)) as http:
            await outbox.send_due(cfg, http)
    asyncio.run(go())


def _queue(cfg, uid: int, ref: str, kind: str = "android_welcome") -> None:
    with db.connect(cfg.db_path) as con:
        # due now, not in 1970: 00:00-03:00 Almaty the postman's nightly cleanup (stats_day) takes an old android_welcome
        con.execute("INSERT INTO bot_outbox (user_id, kind, ref, send_after) VALUES (?, ?, ?, ?)", (uid, kind, ref, logic.now()))


def _sent(cfg, ref: str) -> tuple:
    with db.connect(cfg.db_path) as con:
        return tuple(con.execute("SELECT sent_at IS NOT NULL, error FROM bot_outbox WHERE ref = ?", (ref,)).fetchone())


def _dead(cfg) -> list:
    with db.connect(cfg.db_path) as con:
        return [r[0] is not None for r in con.execute("SELECT dead_at FROM push_devices")]


def test_push_instead_of_a_second_telegram_message(phone, monkeypatch):
    c, cfg = phone
    cfg = replace(cfg, apns_key_id="K", apns_team_id="T", apns_key="pem")
    assert apple_in(c).status_code == 204
    uid = c.get("/api/me", headers=WEB).json()["id"]
    assert c.post("/api/me/devices", headers=WRITE, json={"token": DEVICE, "consent": apple.CONSENT}).status_code == 204
    pushed, telegram = [], []

    async def fake_send(cfg_, token, text, start, until):
        pushed.append((token, start))
        return "ok"
    monkeypatch.setattr(apns, "send", fake_send)
    _queue(cfg, uid, "bo:1")
    _queue(cfg, uid, "bo:2")
    _postman(cfg, telegram)
    assert pushed == [(DEVICE, ""), (DEVICE, "")] and not telegram  # one notice per message, on the phone
    assert _sent(cfg, "bo:1") == (1, None) and _sent(cfg, "bo:2") == (1, None)
    # without a phone and without Telegram: nowhere to go, said why
    with db.connect(cfg.db_path) as con:
        con.execute("DELETE FROM push_devices")
    _queue(cfg, uid, "bo:3")
    _postman(cfg, telegram)
    assert _sent(cfg, "bo:3") == (0, "no_dm")
    assert apns.plain("<b>Hi</b> &amp; bye") == "Hi & bye"


@pytest.fixture
def both(phone, monkeypatch):
    """A Telegram account the bot may write to, with the iPhone app's live token and APNs on; got: what APNs answers."""
    c, cfg = phone
    cfg = replace(cfg, apns_key_id="K", apns_team_id="T", apns_key="pem")
    assert c.post("/api/web/login", headers=WRITE, json=widget(715)).status_code == 204
    uid = c.get("/api/me", headers=WEB).json()["id"]
    with db.connect(cfg.db_path) as con:
        con.execute("UPDATE users SET can_dm = 1 WHERE id = ?", (uid,))
    assert c.post("/api/me/devices", headers=WRITE, json={"token": DEVICE, "consent": apple.CONSENT}).status_code == 204
    pushed, got = [], ["ok"]

    async def fake_send(cfg_, token, text, start, until):
        pushed.append(token)
        return got[0]
    monkeypatch.setattr(apns, "send", fake_send)
    return c, cfg, uid, pushed, got


def test_one_channel_push_while_the_token_is_live(both):
    c, cfg, uid, pushed, _ = both
    assert c.get("/api/me", headers=WEB).json()["notify"] == {"via": "app", "app": True}
    telegram: list = []
    _queue(cfg, uid, "bo:1")
    _postman(cfg, telegram)
    assert pushed == [DEVICE] and not telegram and _sent(cfg, "bo:1") == (1, None)  # the app by default, never both


def test_a_joined_phone_hears_nothing_once_the_account_has_rights(both):
    """A KBTU password joined this phone, the account became staff since: the notice goes to Telegram, the phone is out"""
    c, cfg, uid, pushed, _ = both
    with db.connect(cfg.db_path) as con:
        con.execute("INSERT INTO meta (key, value) VALUES (?, '1')", (f"ms_joined:{uid}",))
        con.execute("INSERT INTO staff_ok (user_id, granted_at) VALUES (?, 0)", (uid,))
    telegram: list = []
    _queue(cfg, uid, "bo:1")
    _postman(cfg, telegram)
    assert not pushed and len(telegram) == 1 and c.get("/api/me", headers=WEB).status_code == 401


def test_an_invalid_token_goes_to_the_bot_and_can_be_registered_again(both):
    c, cfg, uid, pushed, got = both
    got[0] = "gone"
    telegram: list = []
    _queue(cfg, uid, "bo:1")
    _postman(cfg, telegram)
    assert pushed == [DEVICE] and len(telegram) == 1 and _sent(cfg, "bo:1") == (1, None)  # the same round, by the bot
    assert _dead(cfg) == []
    assert c.get("/api/me", headers=WEB).json()["notify"]["app"] is False
    _queue(cfg, uid, "bo:2")
    _postman(cfg, telegram)
    assert pushed == [DEVICE] and len(telegram) == 2  # a dead token is not tried again: the bot alone
    # the app's next launch registers the token again: live, the app again
    assert c.post("/api/me/devices", headers=WRITE, json={"token": DEVICE, "consent": apple.CONSENT}).status_code == 204
    assert _dead(cfg) == [False]
    got[0] = "ok"
    _queue(cfg, uid, "bo:3")
    _postman(cfg, telegram)
    assert pushed == [DEVICE, DEVICE] and len(telegram) == 2


def test_a_gone_token_is_dropped_and_apple_down_keeps_it(both):
    c, cfg, uid, pushed, got = both
    telegram: list = []
    got[0] = "down"  # no word about the token (Apple unreachable, our key): the bot this time, the token kept
    _queue(cfg, uid, "bo:1")
    _postman(cfg, telegram)
    assert len(telegram) == 1 and _dead(cfg) == [False]
    got[0] = "gone"
    _queue(cfg, uid, "bo:2")
    _postman(cfg, telegram)
    assert len(telegram) == 2 and _dead(cfg) == []


def test_a_stale_token_counts_for_nothing(both):
    c, cfg, uid, pushed, _ = both
    with db.connect(cfg.db_path) as con:
        con.execute("UPDATE push_devices SET created_at = ?", (logic.now() - push.STALE - 1,))
    assert c.get("/api/me", headers=WEB).json()["notify"]["app"] is False
    telegram: list = []
    _queue(cfg, uid, "bo:1")
    _postman(cfg, telegram)
    assert not pushed and len(telegram) == 1


def test_telegram_picked_in_settings(both):
    c, cfg, uid, pushed, _ = both
    assert c.patch("/api/me", headers=WRITE, json={"notifyVia": "sms"}).status_code == 400
    assert c.patch("/api/me", headers=WRITE, json={"notifyVia": "telegram"}).status_code == 200
    assert c.get("/api/me", headers=WEB).json()["notify"] == {"via": "telegram", "app": True}
    telegram: list = []
    _queue(cfg, uid, "bo:1")
    _postman(cfg, telegram)
    assert not pushed and len(telegram) == 1  # Telegram alone, the live token unused
    # the bot can't write any more (blocked): the app is the one channel left
    with db.connect(cfg.db_path) as con:
        con.execute("UPDATE users SET can_dm = 0 WHERE id = ?", (uid,))
    _queue(cfg, uid, "bo:2")
    _postman(cfg, telegram)
    assert pushed == [DEVICE] and len(telegram) == 1 and _sent(cfg, "bo:2") == (1, None)
    assert c.patch("/api/me", headers=WRITE, json={"notifyVia": "app"}).status_code == 200


def test_a_blocked_bot_leaves_switchable_notices_to_the_app(both, monkeypatch):
    """A reminder (a Settings switch's kind) still reaches the phone after the bot was blocked; the switch still stops it."""
    _, cfg, uid, pushed, _ = both
    monkeypatch.setattr(outbox, "_render", lambda con, m, plus=False: ("\u23f0 x", "Open", "tk_1"))
    with db.connect(cfg.db_path) as con:
        con.execute("UPDATE users SET can_dm = 0 WHERE id = ?", (uid,))
    telegram: list = []
    _queue(cfg, uid, "ev:1", "remind_2h")
    _postman(cfg, telegram)
    assert pushed == [DEVICE] and not telegram and _sent(cfg, "ev:1") == (1, None)
    with db.connect(cfg.db_path) as con:
        con.execute("UPDATE users SET n_remind = 0 WHERE id = ?", (uid,))
    _queue(cfg, uid, "ev:2", "remind_2h")
    _postman(cfg, telegram)
    assert pushed == [DEVICE] and _sent(cfg, "ev:2") == (0, "gone")


def test_apple_down_keeps_an_app_only_message_for_another_try(both):
    """No bot to fall back on: a provider that is down for a moment is tried again, not given up; after about an hour it is."""
    _, cfg, uid, pushed, got = both
    got[0] = "down"
    with db.connect(cfg.db_path) as con:
        con.execute("UPDATE users SET can_dm = 0 WHERE id = ?", (uid,))
    telegram: list = []
    _queue(cfg, uid, "bo:1")
    _postman(cfg, telegram)
    assert pushed == [DEVICE] and not telegram and _sent(cfg, "bo:1") == (0, None)  # still queued, after its lease
    with db.connect(cfg.db_path) as con:
        con.execute("UPDATE bot_outbox SET send_after = 0, payload = json_set(payload, '$.push_tries', ?) WHERE ref = 'bo:1'",
                    (outbox.PUSH_TRIES - 1,))
    _postman(cfg, telegram)
    assert _sent(cfg, "bo:1") == (0, "no_dm") and not telegram


def test_group_things_and_forum_comments_stay_telegram(both):
    _, cfg, _, _, _ = both
    m = {"pushable": 1, "kind": "fch_comments"}
    assert not outbox._pushes(cfg, m, "") and not outbox._pushes(cfg, {**m, "kind": "tgc_reply"}, "")
    assert not outbox._pushes(cfg, {**m, "kind": "credit_ask"}, "") and outbox._pushes(cfg, {**m, "kind": "backup_ok"}, "")
    assert not outbox._pushes(cfg, {"pushable": 1, "kind": "backup_ok"}, [[{"text": "x", "start": "y"}]])  # a keyboard
    assert push.on(cfg) and not push.on(replace(cfg, apns_key=""))


def test_a_linked_apple_shows_in_telegram_and_can_be_undone(phone):
    c, _ = phone
    assert c.post("/api/web/login", headers=WRITE, json=widget(715)).status_code == 204
    assert c.post("/api/me/logins/apple", headers=WRITE, json=proof("sub.thief")).status_code == 204  # a borrowed session
    assert "logins" not in c.get("/api/me", headers=tma(716)).json()  # nothing linked: the Mini App shows no sign-ins
    assert c.get("/api/me", headers=tma(715)).json()["logins"] == {"telegram": True, "apple": True}  # the owner sees it
    assert c.delete("/api/me/logins/apple", headers=tma(715)).status_code == 204  # and undoes it there
    fresh = TestClient(c.app, base_url=ORIGIN)
    assert apple_in(fresh, proof("sub.thief")).status_code == 204
    assert fresh.get("/api/me", headers=WEB).json()["logins"] == {"telegram": False, "apple": True}  # a new, empty account


def test_a_deeply_nested_token_is_refused_not_a_crash(phone):
    c, _ = phone
    deep = b64(b"[" * 3000 + b"]" * 3000)
    body = {**proof(), "token": f"{deep}.{deep}.{b64(b'x')}"}
    assert apple_in(TestClient(c.app, base_url=ORIGIN), body).status_code == 403


APNS_SEND = apns.send


def test_slow_pushes_leave_other_pushes_and_telegram_free(both, monkeypatch):
    c, cfg, uid, _, _ = both
    other = "cd" * 32
    c2 = type(c)(c.app, base_url=str(c.base_url))
    assert c2.post("/api/web/login", headers=WRITE, json=widget(716)).status_code == 204
    uid2 = c2.get("/api/me", headers=WEB).json()["id"]
    assert c2.post("/api/me/devices", headers=WRITE, json={"token": other, "consent": apple.CONSENT}).status_code == 204
    with closing(db.connect(cfg.db_path)) as con:
        con.execute("UPDATE users SET can_dm = 1 WHERE id = ?", (uid2,))
        uid3 = con.execute("INSERT INTO users (tg_id, lang, can_dm, created_at, seen_at) VALUES (717, 'en', 1, 0, 0)").lastrowid
    for user, ref in ((uid, "first"), (uid, "next"), (uid2, "other"), (uid3, "telegram")):
        _queue(cfg, user, ref)
    async def go():
        release, telegram_done = asyncio.Event(), asyncio.Event()
        started = {token: asyncio.Event() for token in (DEVICE, other)}
        active, pushed, sent = set(), [], []

        async def send(cfg, token, text, start, until):
            assert token not in active, "one person's messages must stay in order"
            active.add(token)
            pushed.append(token)
            started[token].set()
            try:
                await release.wait()
                if token == other:
                    return "gone"
                return "down" if pushed.count(token) == 1 else "ok"
            finally:
                active.remove(token)

        async def telegram(request):
            chat = json.loads(request.content)["chat_id"]
            sent.append((chat, time.monotonic()))
            if chat == 717:
                telegram_done.set()
            return httpx.Response(200, json={"ok": True, "result": {}})

        monkeypatch.setattr(apns, "send", send)
        with closing(db.connect(cfg.db_path)) as con:
            async with httpx.AsyncClient(transport=httpx.MockTransport(telegram)) as http:
                task = asyncio.create_task(outbox._batch(cfg, http, con, outbox._due(con)))
                try:
                    await asyncio.wait_for(asyncio.gather(*(e.wait() for e in started.values()), telegram_done.wait()), 2)
                    assert pushed == [DEVICE, other]
                finally:
                    release.set()
                    await task
        assert pushed == [DEVICE, other, DEVICE]
        assert sent[0][0] == 717 and sorted(chat for chat, _ in sent[1:]) == [715, 716]
        assert sent[2][1] - sent[1][1] >= outbox.GAP - 0.005  # simultaneous APNs failures still use Telegram's pace

    asyncio.run(go())
    assert all(_sent(cfg, ref) == (1, None) for ref in ("first", "next", "other", "telegram"))
    assert _dead(cfg) == [False]  # only the rejected token was removed


@pytest.mark.parametrize("status,reason,gone", [(400, "BadTopic", False), (400, "TopicDisallowed", False),
    (400, "MissingTopic", False), (413, "PayloadTooLarge", False), (429, "TooManyRequests", False),
    (403, "InvalidProviderToken", False), (503, "ServiceUnavailable", False), (502, None, False),
    (400, "BadDeviceToken", True), (400, "DeviceTokenNotForTopic", True), (410, "Unregistered", True), (410, "", True)])
def test_apns_only_token_errors_retire_devices(both, monkeypatch, status, reason, gone):
    _, cfg, uid, _, _ = both
    _queue(cfg, uid, "apns-error")
    monkeypatch.setattr(apns, "send", APNS_SEND)
    monkeypatch.setattr(apns, "_bearer", lambda _: "test")
    telegram = []

    async def go():
        response = httpx.Response(status, json={"reason": reason} if reason is not None else [])
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: response)) as apple_http:
            monkeypatch.setattr(apns, "_http", apple_http)

            def tg(request):
                telegram.append(json.loads(request.content)["chat_id"])
                return httpx.Response(200, json={"ok": True, "result": {}})

            with closing(db.connect(cfg.db_path)) as con:
                async with httpx.AsyncClient(transport=httpx.MockTransport(tg)) as http:
                    await outbox._batch(cfg, http, con, outbox._due(con))

    asyncio.run(go())
    assert telegram == [715] and _sent(cfg, "apns-error") == (1, None)
    assert _dead(cfg) == ([] if gone else [False])


@pytest.mark.parametrize("age", [0, 599, 600])
def test_bot_session_cannot_link_apple_for_ten_minutes(phone, monkeypatch, age):
    c, cfg = phone
    start = logic.now()
    set_clock(monkeypatch, lambda: start)
    nonce = bot_start(c)
    bot_notice(cfg, nonce)
    assert bot_finish(c, nonce).status_code == 204
    set_clock(monkeypatch, lambda: start + age)
    with db.connect(cfg.db_path) as con:
        web_auth.forget(con, logic.now())
    bot_start(c)  # Replacing the attempt cannot erase the current session's bot origin.
    body = proof("sub.bot")
    response = c.post("/api/me/logins/apple", headers=WRITE, json=body)
    assert response.status_code == (204 if age == 600 else 403)
    with db.connect(cfg.db_path) as con:
        assert bool(con.execute("SELECT 1 FROM identities WHERE provider = 'apple'").fetchone()) == (age == 600)
    if age < 600:
        # A fresh Telegram proof is still allowed; the rejected web attempt did not spend Apple's proof.
        assert c.post("/api/me/logins/apple", headers=tma(715), json=body).status_code == 204


def test_bot_revocation_between_authentication_and_apple_link_is_final(phone, monkeypatch):
    c, cfg = phone
    start = logic.now()
    set_clock(monkeypatch, lambda: start)
    nonce = bot_start(c)
    bot_notice(cfg, nonce)
    assert bot_finish(c, nonce).status_code == 204
    set_clock(monkeypatch, lambda: start + 600)
    subject = apple.subject

    def revoke_then_verify(*args):
        # The route's viewer dependency has accepted the session, but the write has not started.
        with db.connect(cfg.db_path) as con:
            user = con.execute("SELECT id FROM users WHERE tg_id = 715").fetchone()
            web_auth.revoke_all(con, user["id"])
        return subject(*args)

    monkeypatch.setattr(apple, "subject", revoke_then_verify)
    assert c.post("/api/me/logins/apple", headers=WRITE, json=proof("sub.race")).status_code == 401
    with db.connect(cfg.db_path) as con:
        assert not con.execute("SELECT 1 FROM identities WHERE provider = 'apple'").fetchone()


def test_sign_out_everywhere_takes_off_what_a_bot_session_linked(phone, monkeypatch):
    """A browser the bot signed in links its own Apple ID (after the ten minutes), then, signed in with it, unlinks and
    links it again from that Apple session: the account's Telegram hears of each link, and "Sign out of all browsers"
    ends the sessions, that Apple ID and the calendar link, so nothing comes back."""
    c, cfg = phone
    start = logic.now()
    set_clock(monkeypatch, lambda: start)
    nonce = bot_start(c)
    bot_notice(cfg, nonce)
    assert bot_finish(c, nonce).status_code == 204
    set_clock(monkeypatch, lambda: start + web_auth.BOT_LINK_DELAY)
    assert c.post("/api/me/logins/apple", headers=WRITE, json=proof("sub.thief")).status_code == 204
    thief = TestClient(c.app, base_url=ORIGIN)
    assert apple_in(thief, proof("sub.thief")).status_code == 204
    uid = thief.get("/api/me", headers=WEB).json()["id"]
    assert thief.delete("/api/me/logins/apple", headers=WRITE).status_code == 204
    set_clock(monkeypatch, lambda: start + web_auth.BOT_LINK_DELAY + 1)
    assert thief.post("/api/me/logins/apple", headers=WRITE, json=proof("sub.thief")).status_code == 204  # not a bot session now
    with db.connect(cfg.db_path) as con:
        told = con.execute("SELECT * FROM bot_outbox WHERE user_id = ? AND kind = 'apple_linked'", (uid,)).fetchall()
        assert len(told) == 2 and outbox._render(con, {**dict(told[0]), "lang": "en"})[0].startswith("\U0001f34f")
        con.execute("UPDATE users SET cal_token = 'leaked' WHERE id = ?", (uid,))
    mini = TestClient(c.app, base_url=ORIGIN)  # the owner, in Telegram
    assert mini.post("/api/web/logout-all", headers={**WRITE, **tma(715)}).status_code == 204
    assert thief.get("/api/me", headers=WEB).status_code == 401
    with db.connect(cfg.db_path) as con:
        assert not con.execute("SELECT 1 FROM identities WHERE user_id = ?", (uid,)).fetchone()
        assert con.execute("SELECT cal_token FROM users WHERE id = ?", (uid,)).fetchone()[0] is None
    again = TestClient(c.app, base_url=ORIGIN)
    assert apple_in(again, proof("sub.thief")).status_code == 204
    assert again.get("/api/me", headers=WEB).json()["id"] != uid  # the thief's Apple ID reaches only an empty account of its own


def test_sign_out_everywhere_keeps_the_apple_id_an_account_was_made_with(phone, monkeypatch):
    c, cfg = phone
    start = logic.now()
    set_clock(monkeypatch, lambda: start)
    assert apple_in(c, proof("sub.maker")).status_code == 204  # an Apple-made account
    uid = c.get("/api/me", headers=WEB).json()["id"]
    set_clock(monkeypatch, lambda: start + 60)
    assert c.post("/api/web/logout-all", headers=WRITE).status_code == 204
    fresh = TestClient(c.app, base_url=ORIGIN)
    assert apple_in(fresh, proof("sub.maker")).status_code == 204
    assert fresh.get("/api/me", headers=WEB).json()["id"] == uid  # its only way in stays


def test_deletion_in_the_app_ends_sign_in_with_apple_at_apple(phone, monkeypatch):
    c, cfg = phone
    pem = ec.generate_private_key(ec.SECP256R1()).private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                               serialization.NoEncryption()).decode()
    cfg = replace(cfg, apns_key_id="K", apns_team_id="T", apns_key=pem)
    c = TestClient(server.create(cfg), base_url=ORIGIN)
    calls = []

    def post(url, data, timeout):
        calls.append((url, data))
        return httpx.Response(200, json={"refresh_token": "fresh"} if url.endswith("/token") else None, request=httpx.Request("POST", url))
    monkeypatch.setattr(apple.httpx, "post", post)
    assert apple_in(c).status_code == 204
    assert c.post("/api/me/delete", headers=WRITE, json={"appleCode": "one-time"}).json()["deleteAt"]
    (token, t), (revoke, r) = calls
    assert token == "https://appleid.apple.com/auth/token" and t["code"] == "one-time" and t["client_id"] == BUNDLE
    assert revoke == "https://appleid.apple.com/auth/revoke" and (r["token"], r["token_type_hint"]) == ("fresh", "refresh_token")
    claims = json.loads(apple._b64(r["client_secret"].split(".")[1]))
    assert (claims["iss"], claims["sub"], claims["aud"]) == ("T", BUNDLE, "https://appleid.apple.com")
    # Apple down: the deletion stands all the same
    monkeypatch.setattr(apple.httpx, "post", lambda *a, **k: (_ for _ in ()).throw(httpx.ConnectError("down")))
    assert c.post("/api/me/delete", headers=WRITE, json={"appleCode": "again"}).status_code == 200


def test_any_guest_deletes_their_account_in_the_iphone_app(env):
    c, _ = env
    guest = tma(77, "Guest")
    c.get("/api/me", headers=guest)
    assert c.post("/api/me/delete", headers=guest, json={}).status_code == 401  # elsewhere as before
    assert c.post("/api/me/delete", headers={**guest, "User-Agent": "Mozilla/5.0 KBTUApp/3"}, json={}).json()["deleteAt"]


IOS = {"User-Agent": "Mozilla/5.0 (iPhone) KBTUApp/3"}


def test_a_guest_in_the_iphone_app_blocks_and_reports(phone):
    """App Store 1.2: with no KBTU, in the iPhone app alone; what hides by itself still counts students alone"""
    c, cfg = phone
    assert apple_in(c).status_code == 204
    uid = c.get("/api/me", headers=WEB).json()["id"]
    bob = login(c, 902, "bob")["id"]
    for path, body in (("/api/blocks", {"user": bob}), ("/api/reports", {"target": "user", "id": bob, "reason": "insult"})):
        assert c.post(path, headers=WRITE, json=body).status_code == 401  # elsewhere: the KBTU sign-in first
        assert c.post(path, headers={**WRITE, **IOS}, json=body).status_code == 204
    with db.connect(cfg.db_path) as con:
        assert con.execute("SELECT blocked_id FROM blocks WHERE user_id = ?", (uid,)).fetchone()[0] == bob
        assert con.execute("SELECT target_id FROM reports WHERE reporter_id = ?", (uid,)).fetchone()[0] == bob
        # a post with photos goes by itself at PHOTO_HIDE_AT people's reports: guests are no such people
        con.execute("INSERT INTO fchan_posts (id, user_id, body, anon, status, tg_msg, created_at) VALUES (7, ?, 'Look here', 0, 'live', 70, 0)", (bob,))
        con.execute("INSERT INTO fchan_photos (post_id, n, path, width, height, created_at) VALUES (7, 0, 'x', 1, 1, 0)")
        for tg in range(3):
            guest = con.execute("INSERT INTO users (tg_id, created_at, seen_at) VALUES (?, 0, 0)", (9000 + tg,)).lastrowid
            con.execute("INSERT INTO reports (reporter_id, target, target_id, reason, created_at) VALUES (?, 'fpost', 7, 'spam', 0)", (guest,))
        logic.fchannel.reported(con, 7)
        assert con.execute("SELECT status FROM fchan_posts WHERE id = 7").fetchone()[0] == "live"
    assert c.post("/api/blocks", headers={**WRITE, **IOS}, json={"user": bob, "on": False}).status_code == 204


def test_the_terms_once_before_a_first_post(phone, monkeypatch):
    c, cfg = phone
    assert apple_in(c).status_code == 204
    me = c.get("/api/me", headers=WEB).json()
    assert "terms" not in me and c.get("/api/me", headers={**WEB, **IOS}).json()["terms"] is True
    login(c, 902, "bob")
    with db.connect(cfg.db_path) as con:  # verified since: the Terms still come before the first post
        con.execute("UPDATE students SET user_id = ? WHERE user_id = (SELECT id FROM users WHERE tg_id = 902)", (me["id"],))
        with pytest.raises(logic.ApiError) as no:
            token = logic.core.CALLER.set({"ios": True})
            try:
                logic.fchannel.reserve(con, logic.Viewer(me["id"], "user", True), {"body": "Where is the library?"})
            finally:
                logic.core.CALLER.reset(token)
        assert no.value.message == "terms"
        con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (1, 'it', 'club', 'IT', 'IT', 'laptop_3d', 0)")
        con.execute("INSERT INTO posts (id, org_id, author_id, title, body, created_at) VALUES (1, 1, ?, 'News', 'Body', 0)", (me["id"],))
    say = lambda: c.post("/api/posts/1/comments", headers={**WRITE, **IOS}, json={"body": "Where is it?"})  # noqa: E731
    assert say().json()["message"] == "terms"
    assert c.post("/api/me/terms", headers={**WRITE, **IOS}, json={"version": "old"}).status_code == 400
    assert c.post("/api/me/terms", headers={**WRITE, **IOS}, json={"version": me["consentNow"]}).status_code == 204
    assert say().status_code == 200
    assert "terms" not in c.get("/api/me", headers={**WEB, **IOS}).json()
    with db.connect(cfg.db_path) as con:
        version, at = con.execute("SELECT value FROM meta WHERE key = ?", (f"terms:{me['id']}",)).fetchone()[0].split()
        assert version == me["consentNow"] and abs(int(at) - logic.now()) < 60
        # an account Telegram made, with Apple linked later: never asked (its own sign-up said it)
        con.execute("UPDATE identities SET created_at = created_at + 5")
        con.execute("DELETE FROM meta WHERE key LIKE 'terms:%'")
    assert "terms" not in c.get("/api/me", headers={**WEB, **IOS}).json()


def test_no_donations_in_the_iphone_app(phone):
    """App Store 3.1.1: no number, no list of supporters, no medal for money; everywhere else as before"""
    _, cfg = phone
    c = TestClient(server.create(replace(cfg, donate_phone="+77001234567")), base_url=ORIGIN)
    ann = login(c, 901, "ann")["id"]
    with db.connect(cfg.db_path) as con:
        con.execute("INSERT INTO achievement_levels (user_id, code, level, seen, reached_at) VALUES (?, 'sponsor', 1, 0, 1)", (ann,))
    for head, here in ((tma(901, "ann"), True), ({**tma(901, "ann"), **IOS}, False)):
        me = c.get("/api/me", headers=head).json()
        assert ("donate" in me) is here and any(x["code"] == "sponsor" for x in me["unlocked"]) is here
        codes = {a["code"] for a in c.get(f"/api/users/{ann}", headers=head).json()["awards"]["achievements"]}
        assert ("sponsor" in codes) is here and "regular" in codes


def test_a_guest_reports_a_forum_comment_in_the_iphone_app(phone):
    """Through the route, whose gate is the readers': it asked for a student before the logic could say yes"""
    _, cfg = phone
    c = TestClient(server.create(replace(cfg, forum_channel=True)), base_url=ORIGIN)
    assert apple_in(c).status_code == 204
    uid, bob = c.get("/api/me", headers=WEB).json()["id"], login(c, 902, "bob")["id"]
    with db.connect(cfg.db_path) as con:
        con.execute("INSERT INTO fchan_posts (id, user_id, body, anon, status, tg_msg, created_at) VALUES (7, ?, 'Look here', 0, 'live', 70, 0)", (bob,))
        con.execute("INSERT INTO fchan_replies (id, post_id, body, status, tg_msg, created_at) VALUES (5, 7, 'Rude words', 'live', 71, 0)")
        con.execute("INSERT INTO fchan_signed (reply_id, user_id) VALUES (5, ?)", (bob,))
    assert c.post("/api/forum-replies/5/report", headers=WRITE).status_code == 401
    assert c.post("/api/forum-replies/5/report", headers={**WRITE, **IOS}).status_code == 204
    with db.connect(cfg.db_path) as con:
        assert [r[0] for r in con.execute("SELECT user_id FROM fchan_reply_reports WHERE reply_id = 5")] == [uid]


def test_the_terms_come_before_anything_others_read(phone, monkeypatch):
    c, cfg = phone
    assert apple_in(c).status_code == 204
    uid = c.get("/api/me", headers=WEB).json()["id"]
    login(c, 902, "bob")
    monkeypatch.setattr(logic.gallery, "on", lambda v: True)
    v, L = logic.Viewer(uid, "user", True), logic
    with db.connect(cfg.db_path) as con:
        con.execute("UPDATE students SET user_id = ? WHERE user_id = (SELECT id FROM users WHERE tg_id = 902)", (uid,))
        writes = (lambda: L.fchannel_edits.edit(con, v, 1, {"body": "New words here"}), lambda: L.newsfeed.create_post(con, v, 1, {}), lambda: L.newsfeed.update_post(con, v, 1, {}),
                  lambda: L.forum.create_ask(con, v, {}, None), lambda: L.subjects.join(con, v, "", {"id": "x"}, "A note", None), lambda: L.gallery.check(con, v),
                  lambda: L.evextras.rate_event(con, v, 1, 5, "Loud"), lambda: L.evextras.add_album_photo(con, v, 1, {}), lambda: L.evextras.post_update(con, v, 1, "Come at six"),
                  lambda: L.penpal.write(con, v, {"text": "Hi"}), lambda: L.santa.write(con, v, 1, {"text": "Hi"}))
        token = logic.core.CALLER.set({"ios": True})
        try:
            for i, write in enumerate(writes):
                with pytest.raises(logic.ApiError) as no:
                    write()
                assert no.value.message == "terms", i
            with pytest.raises(logic.ApiError) as no:  # a score alone is nobody's words
                L.evextras.rate_event(con, v, 1, 5, "")
            assert no.value.message != "terms"
        finally:
            logic.core.CALLER.reset(token)


def test_the_ranking_counts_no_money_in_the_iphone_app(phone):
    c, cfg = phone
    ann = login(c, 901, "ann")["id"]
    with db.connect(cfg.db_path) as con:
        con.execute("INSERT INTO sponsor_consents (user_id, version, show, at) VALUES (?, 'sp1', 1, 0)", (ann,))
        con.executemany("INSERT INTO achievement_levels (user_id, code, level, seen, reached_at) VALUES (?, ?, ?, 9, 1)", [(ann, "sponsor", 3), (ann, "regular", 1)])
    levels = lambda **ua: [r["levels"] for r in c.get("/api/awards/ranking", headers={**tma(901, "ann"), **ua}).json()]  # noqa: E731
    assert (levels(), levels(**IOS)) == ([4], [1])


def test_a_typed_in_student_hides_no_photo(phone):
    """Reports of accounts no one confirmed wait for a moderator, as a guest's do"""
    c, cfg = phone
    ids = [login(c, 910 + i, f"s{i}")["id"] for i in range(3)]
    with db.connect(cfg.db_path) as con:
        con.execute("INSERT INTO files (id, sha256, kind, mime, bytes, path, owner_id, created_at) VALUES (1, 'x', 'event_photo', 'image/webp', 1, 'x', ?, 0)", (ids[0],))
        con.executemany("INSERT INTO reports (reporter_id, target, target_id, reason, created_at) VALUES (?, 'photo', 1, 'spam', 0)", [(i,) for i in ids])
        shown = lambda: con.execute(f"SELECT COUNT(*) FROM files f WHERE {logic.evextras.PHOTO_SHOWN}", (0,)).fetchone()[0]  # noqa: E731
        assert shown() == 0
        con.execute("UPDATE students SET manual = 1 WHERE user_id = ?", (ids[0],))
        assert shown() == 1
