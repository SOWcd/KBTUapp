"""The Android app's push (webpush.py): a session's Web Push subscription, its checks, its encryption, and the postman
sending through it instead of the bot (push.py)."""
import asyncio
import base64
import json
from dataclasses import replace

import httpx
import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from fastapi.testclient import TestClient

from kbtu import app as server, config, db, logic, outbox, push, webpush
from kbtu.logic import web_auth
from test_core import BOT, delete_now, env, login, tma  # noqa: F401
from test_web_auth import ORIGIN, WEB, WRITE, widget

VAPID = ec.generate_private_key(ec.SECP256R1())
PEM = VAPID.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                          serialization.NoEncryption()).decode()
PHONE = ec.generate_private_key(ec.SECP256R1())  # the browser's own key pair
AUTH = b"0123456789abcdef"
ENDPOINT = "https://fcm.googleapis.com/fcm/send/abc:DEF_123-xyz"


def b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def point(key) -> bytes:
    return key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def sub(endpoint: str = ENDPOINT, **keys) -> dict:
    return {"subscription": {"endpoint": endpoint, "keys": {"p256dh": b64(point(PHONE)), "auth": b64(AUTH), **keys}},
            "consent": webpush.CONSENT}


def decrypt(body: bytes) -> bytes:
    """What the browser does with an aes128gcm message (RFC 8291), from its own private key."""
    salt, rs, n = body[:16], int.from_bytes(body[16:20], "big"), body[20]
    theirs = body[21:21 + n]
    assert rs == 4096 and n == 65
    secret = PHONE.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), theirs))
    ikm = HKDF(hashes.SHA256(), 32, AUTH, b"WebPush: info\x00" + point(PHONE) + theirs).derive(secret)
    cek = HKDF(hashes.SHA256(), 16, salt, b"Content-Encoding: aes128gcm\x00").derive(ikm)
    nonce = HKDF(hashes.SHA256(), 12, salt, b"Content-Encoding: nonce\x00").derive(ikm)
    plain = AESGCM(cek).decrypt(nonce, body[21 + n:], None)
    assert plain.endswith(b"\x02")  # the last (and only) record
    return plain[:-1]


@pytest.fixture
def android(env):
    """A Telegram account signed in on the web (the TWA's session), the bot allowed to write, VAPID_KEY set."""
    _, cfg = env
    cfg = replace(cfg, vapid_key=PEM)
    c = TestClient(server.create(cfg), base_url=ORIGIN)
    assert c.post("/api/web/login", headers=WRITE, json=widget(716)).status_code == 204
    uid = c.get("/api/me", headers=WEB).json()["id"]
    with db.connect(cfg.db_path) as con:
        con.execute("UPDATE users SET can_dm = 1 WHERE id = ?", (uid,))
    return c, cfg, uid


def _rows(cfg) -> list:
    with db.connect(cfg.db_path) as con:
        return [tuple(r) for r in con.execute("SELECT token, provider, consent FROM push_devices")]


def test_vapid_key_from_env(monkeypatch):
    monkeypatch.setattr(config, "_dotenv", lambda: {})
    monkeypatch.setenv("BOT_TOKEN", BOT)
    monkeypatch.setenv("TOKEN_KEY", base64.b64encode(b"0" * 32).decode())
    monkeypatch.setenv("DB_MUST_EXIST", "0")
    monkeypatch.setenv("VAPID_KEY", PEM.replace("\n", "\\n"))
    assert webpush.public_key(config.load().vapid_key) == b64(point(VAPID))


def test_off_without_a_key(env):
    c, cfg = env
    web = TestClient(c.app, base_url=ORIGIN)
    assert web.post("/api/web/login", headers=WRITE, json=widget(717)).status_code == 204
    assert web.get("/api/me/webpush", headers=WEB).json() == {"key": "", "on": False}  # no failure the app counts
    assert web.post("/api/me/webpush", headers=WRITE, json=sub()).status_code == 404
    assert not webpush.on(cfg)


def test_a_subscription_for_this_session(android):
    c, cfg, _ = android
    got = c.get("/api/me/webpush", headers=WEB).json()
    assert got == {"key": b64(point(VAPID)), "on": False}  # the applicationServerKey to subscribe with
    assert c.post("/api/me/webpush", headers=WRITE, json={**sub(), "consent": "no"}).json()["message"] == "push_consent"
    assert c.post("/api/me/webpush", headers=WRITE, json=sub()).status_code == 204
    assert c.get("/api/me/webpush", headers=WEB).json()["on"] is True
    assert _rows(cfg) == [(f"{ENDPOINT} {b64(point(PHONE))} {b64(AUTH)}", "webpush", webpush.CONSENT)]
    assert c.get("/api/me", headers=WEB).json()["notify"] == {"via": "app", "app": True}
    # a new subscription of the same session replaces the old one: one phone, one row
    assert c.post("/api/me/webpush", headers=WRITE, json=sub(ENDPOINT + "2")).status_code == 204
    assert [r[0].split(" ")[0] for r in _rows(cfg)] == [ENDPOINT + "2"]
    # the switch off (DELETE /api/me/devices serves both apps)
    assert c.delete("/api/me/devices", headers=WRITE).status_code == 204
    assert _rows(cfg) == [] and c.get("/api/me/webpush", headers=WEB).json()["on"] is False
    # a Mini App is Telegram already: no session of ours to hang it on
    mini = TestClient(c.app, base_url=ORIGIN)
    assert mini.post("/api/me/webpush", headers=tma(716), json=sub()).status_code == 403


@pytest.mark.parametrize("endpoint", [
    "http://fcm.googleapis.com/fcm/send/x", "https://evil.example/fcm/send/x", "https://fcm.googleapis.com:8443/x",
    "https://u:p@fcm.googleapis.com/x", "https://fcm.googleapis.com.evil.example/x", "https://FCM.googleapis.com/x",
    "https://fcm.googleapis.com/a b", "https://fcm.googleapis.com/" + "x" * webpush.MAX_ENDPOINT, "javascript:alert(1)",
    "https://169.254.169.254/latest", 5])
def test_only_known_push_services(android, endpoint):
    c, cfg, _ = android
    assert c.post("/api/me/webpush", headers=WRITE, json=sub(endpoint)).status_code == 400
    assert _rows(cfg) == []


@pytest.mark.parametrize("keys", [{"p256dh": "AAAA" * 22}, {"auth": "c2hvcnQ"}, {"auth": "a b" * 8}, {"p256dh": 7},
                                  {"p256dh": b64(b"\x04" + b"\x01" * 64)}])
def test_keys_checked(android, keys):
    c, cfg, _ = android
    assert c.post("/api/me/webpush", headers=WRITE, json=sub(**keys)).status_code == 400
    assert c.post("/api/me/webpush", headers=WRITE, json={"consent": webpush.CONSENT}).status_code == 400


def test_an_iphone_home_screen_subscription(android):
    c, cfg, _ = android  # Safari's home-screen app (iOS 16.4+) subscribes at Apple's push service
    apple = "https://web.push.apple.com/QGa1b2c3-d4e5_F6"
    assert c.post("/api/me/webpush", headers=WRITE, json=sub(apple)).status_code == 204
    assert [r[0].split(" ")[0] for r in _rows(cfg)] == [apple]
    assert c.post("/api/me/webpush", headers=WRITE, json=sub("https://web.push.apple.com.evil.example/x")).status_code == 400


def test_sign_out_takes_the_subscription(android):
    c, cfg, _ = android
    assert c.post("/api/me/webpush", headers=WRITE, json=sub()).status_code == 204
    assert c.post("/api/web/logout", headers=WRITE).status_code == 204
    assert _rows(cfg) == []  # signed out: no more pushes to that phone


def test_browser_subscription_lasts_for_the_active_session(android):
    c, cfg, uid = android
    assert c.post("/api/me/webpush", headers=WRITE, json=sub()).status_code == 204
    with db.connect(cfg.db_path) as con:
        seen = con.execute("SELECT last_used_at FROM web_sessions WHERE user_id = ?", (uid,)).fetchone()[0]
        con.execute("UPDATE push_devices SET created_at = ?", (seen - push.STALE - 1,))
        assert push.live(con, uid, seen)
        assert not push.live(con, uid, seen + web_auth.IDLE)


def test_deletion_takes_the_subscription(android):
    c, cfg, _ = android
    login(TestClient(c.app, base_url=ORIGIN), 716, "wp")  # the same account, a confirmed student: it may delete itself
    assert c.post("/api/me/webpush", headers=WRITE, json=sub()).status_code == 204
    r = c.post("/api/me/delete", headers=WRITE, json={})
    assert r.status_code == 200, r.text
    delete_now(c, cfg, WRITE)
    assert _rows(cfg) == []


def test_encrypted_for_the_browser_alone():
    token = webpush.sub_token(sub())
    endpoint, dh, auth = token.split(" ")
    data = webpush.payload("<b>Hi</b> &amp; bye", "ev_5")
    assert json.loads(decrypt(webpush.encrypt(data, unb64(dh), unb64(auth)))) == {"title": "", "body": "Hi & bye", "start": "ev_5"}
    assert webpush.encrypt(data, unb64(dh), unb64(auth)) != webpush.encrypt(data, unb64(dh), unb64(auth))  # fresh keys
    long = webpush.payload("\u0436" * 5000, "")
    assert len(long) <= webpush.MAX_BODY and json.loads(long)["body"]


def _postman(cfg, telegram: list):
    def tg(request):
        if request.url.path.endswith("/sendMessage"):
            telegram.append(request)
        return httpx.Response(200, json={"ok": True, "result": {}})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(tg)) as http:
            await outbox.send_due(cfg, http)
    asyncio.run(go())


def _queue(cfg, uid: int, ref: str) -> None:
    with db.connect(cfg.db_path) as con:
        logic.notify(con, uid, "android_welcome", ref)  # due now: an old one the nightly cleanup takes (stats_day)


def _assert_vapid(request, key, domain):
    vapid = dict(p.strip().split("=", 1) for p in request.headers["authorization"].removeprefix("vapid ").split(","))
    assert vapid["k"] == b64(point(key))
    head, claims, sig = vapid["t"].split(".")
    data = json.loads(unb64(claims))
    assert data["aud"] == "https://fcm.googleapis.com" and data["sub"] == f"https://{domain}"
    raw = unb64(sig)
    key.public_key().verify(encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")),
                            f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))


def test_the_postman_pushes_instead_of_the_bot(android, monkeypatch):
    c, cfg, uid = android
    assert c.post("/api/me/webpush", headers=WRITE, json=sub()).status_code == 204
    seen, status = [], [201]

    def service(request):
        seen.append(request)
        return httpx.Response(status[0])
    monkeypatch.setattr(webpush, "_http", httpx.AsyncClient(transport=httpx.MockTransport(service)))
    telegram: list = []
    _queue(cfg, uid, "wp:1")
    _postman(cfg, telegram)
    assert len(seen) == 1 and not telegram  # one channel: the phone
    r = seen[0]
    assert str(r.url) == ENDPOINT and r.headers["content-encoding"] == "aes128gcm" and int(r.headers["ttl"]) > 0
    shown = json.loads(decrypt(r.content))  # the template's own title and words, readable by the phone alone
    assert shown["title"] and shown["body"] and shown["title"] not in shown["body"]
    _assert_vapid(r, VAPID, cfg.domain)
    # the service down: the bot this time, the subscription kept; gone: dropped, the bot from then on
    status[0] = 500
    _queue(cfg, uid, "wp:2")
    _postman(cfg, telegram)
    assert len(telegram) == 1 and len(_rows(cfg)) == 1
    status[0] = 410
    _queue(cfg, uid, "wp:3")
    _postman(cfg, telegram)
    assert len(telegram) == 2 and _rows(cfg) == []
    # made with another VAPID key (ours changed): the service says 403, and that subscription is no use to us either
    assert c.post("/api/me/webpush", headers=WRITE, json=sub()).status_code == 204
    status[0] = 403
    _queue(cfg, uid, "wp:4")
    _postman(cfg, telegram)
    assert len(telegram) == 3 and _rows(cfg) == []


def test_vapid_signature_tracks_key_and_domain(android, monkeypatch):
    _, cfg, _ = android
    new_key = ec.generate_private_key(ec.SECP256R1())
    new_pem = new_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                    serialization.NoEncryption()).decode()
    seen = []

    def service(request):
        seen.append(request)
        return httpx.Response(201)

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(service)) as http:
            monkeypatch.setattr(webpush, "_http", http)
            token = webpush.sub_token(sub())
            assert await webpush.send(cfg, token, "hi", "") == "ok"
            rotated = replace(cfg, vapid_key=new_pem)
            assert await webpush.send(rotated, token, "hi", "") == "ok"
            assert await webpush.send(replace(rotated, domain="app.example"), token, "hi", "") == "ok"
            assert await webpush.send(cfg, token, "hi", "", 1) == "ok"  # until a moment already past: now or never

    asyncio.run(go())
    assert [r.headers["ttl"] for r in seen] == [str(webpush.TTL)] * 3 + ["0"]
    _assert_vapid(seen[0], VAPID, cfg.domain)
    _assert_vapid(seen[1], new_key, cfg.domain)
    _assert_vapid(seen[2], new_key, "app.example")


def test_bad_vapid_config_preserves_telegram_and_opt_out(android, monkeypatch):
    c, cfg, uid = android
    assert c.post("/api/me/webpush", headers=WRITE, json=sub()).status_code == 204
    disabled = replace(cfg, vapid_key="nonsense")
    off = TestClient(server.create(disabled), base_url=ORIGIN, cookies=dict(c.cookies))
    assert off.get("/api/me/webpush", headers=WEB).json() == {"key": "", "on": False}
    assert off.post("/api/me/webpush", headers=WRITE, json=sub()).status_code == 404

    async def unexpected_send(*args):
        pytest.fail("Web Push attempted delivery while unavailable or opted out")

    monkeypatch.setattr(webpush, "send", unexpected_send)
    telegram = []
    _queue(cfg, uid, "wp:bad-config")
    _postman(disabled, telegram)
    assert len(telegram) == 1 and len(_rows(cfg)) == 1

    assert off.delete("/api/me/devices", headers=WRITE).status_code == 204
    assert _rows(cfg) == []
    _queue(cfg, uid, "wp:after-opt-out")
    _postman(cfg, telegram)
    assert len(telegram) == 2


def test_device_opt_out_while_another_push_is_in_flight(android, monkeypatch):
    first, cfg, uid = android
    second = TestClient(first.app, base_url=ORIGIN)
    assert second.post("/api/web/login", headers=WRITE, json=widget(716, first_name="Test Again")).status_code == 204
    devices = {ENDPOINT: first, ENDPOINT + "2": second}
    for endpoint, client in devices.items():
        assert client.post("/api/me/webpush", headers=WRITE, json=sub(endpoint)).status_code == 204

    sent = []

    async def send(cfg, token, text, start, until):
        endpoint = token.split(" ")[0]
        sent.append(endpoint)
        if len(sent) == 1:
            other = next(client for address, client in devices.items() if address != endpoint)
            result = await asyncio.to_thread(other.delete, "/api/me/devices", headers=WRITE)
            assert result.status_code == 204
        return "ok"

    monkeypatch.setattr(webpush, "send", send)
    telegram = []
    _queue(cfg, uid, "wp:opt-out")
    _postman(cfg, telegram)
    assert len(sent) == 1 and not telegram
    assert [r[0].split(" ")[0] for r in _rows(cfg)] == sent


def test_a_bad_key_is_down_never_a_crash(android):
    _, cfg, _ = android
    for key in ("nonsense", ec.generate_private_key(ec.SECP384R1()).private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode(),
            VAPID.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.BestAvailableEncryption(b"pass")).decode()):
        assert asyncio.run(webpush.send(replace(cfg, vapid_key=key), webpush.sub_token(sub()), "hi", "")) == "down"
