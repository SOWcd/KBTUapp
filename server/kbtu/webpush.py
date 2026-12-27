"""The Android app's and the iPhone home-screen web app's push provider (push.py picks the channel): the standard Web Push the TWA's browser gives a page
(VAPID, RFC 8292; the message encrypted for the browser alone, aes128gcm, RFC 8291), so the push service (Google's FCM
for Chrome) carries words it can't read. Its words are the same server template the bot sends (texts/), never a user's.

A subscription is stored as one push_devices token, "<endpoint> <p256dh> <auth>" (sub_token checks each part), so
push.py and the device rows treat it like an iPhone's token. Only known push services' hosts are accepted: the server
posts to the endpoint, and a made-up one must never point it at anything else."""
from __future__ import annotations

import base64
import json
import logging
import os
import re
import time
from functools import lru_cache
from urllib.parse import urlsplit

import httpx
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .apns import UNSENT, b64, es256, p256, words
from .config import Config
from .logic.core import ApiError

log = logging.getLogger("kbtu.webpush")

CONSENT = "push1"  # the policy's app notifications: asked at the notifications switch, before the browser's own prompt
# Chrome and the browsers built on it (FCM), Firefox (Mozilla's autopush), Safari's home-screen app on iOS 16.4+ (Apple)
HOSTS = {"fcm.googleapis.com", "updates.push.services.mozilla.com", "web.push.apple.com"}
MAX_ENDPOINT = 1024
KEY = re.compile(r"[A-Za-z0-9_-]{16,128}=*")  # a subscription key in base64url, as the browser gives it
TTL = 86400          # a phone offline longer than a day misses it (the bot doesn't send it again: one channel)
MAX_BODY = 3000      # bytes of the JSON a notification carries: the services take 4096 with the encryption's own bytes
VAPID_WINDOW = 3000  # refresh the signed token within the hour
_http: httpx.AsyncClient | None = None


def on(cfg: Config) -> bool:
    return bool(public_key(cfg.vapid_key))


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


@lru_cache(maxsize=4)
def public_key(pem: str) -> str:
    """The base64url key for pushManager.subscribe, or an empty string when Web Push is unavailable."""
    if not pem:
        return ""
    try:
        return b64(p256(pem).public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))
    except (ValueError, TypeError, UnsupportedAlgorithm) as exc:
        log.warning("webpush: invalid VAPID_KEY (%s)", type(exc).__name__)
        return ""


def sub_token(body: dict) -> str:
    """A PushSubscription's JSON (subscription.toJSON(): endpoint and keys.p256dh, keys.auth) as one device token."""
    sub = body.get("subscription")
    keys = sub.get("keys") if isinstance(sub, dict) else None
    endpoint = sub.get("endpoint") if isinstance(sub, dict) else None
    dh, auth = (keys.get("p256dh"), keys.get("auth")) if isinstance(keys, dict) else (None, None)
    if not (isinstance(endpoint, str) and isinstance(dh, str) and isinstance(auth, str)) or len(endpoint) > MAX_ENDPOINT:
        raise ApiError("bad_input")
    try:
        url = urlsplit(endpoint)
        ok = url.scheme == "https" and url.hostname in HOSTS and url.port is None and not url.username \
            and url.netloc == url.hostname and endpoint.isascii() and endpoint.isprintable() and " " not in endpoint \
            and bool(KEY.fullmatch(dh)) and bool(KEY.fullmatch(auth)) and len(_unb64(auth)) == 16
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), _unb64(dh))  # a point on the curve, or ValueError
    except (ValueError, TypeError):
        ok = False
    if not ok:
        raise ApiError("bad_input")
    return f"{endpoint} {dh.rstrip('=')} {auth.rstrip('=')}"


def encrypt(plaintext: bytes, dh: bytes, auth: bytes, salt: bytes | None = None,
            mine: ec.EllipticCurvePrivateKey | None = None) -> bytes:
    """RFC 8291's aes128gcm body for one browser: a fresh key pair and salt per message, one record."""
    mine = mine or ec.generate_private_key(ec.SECP256R1())
    salt = salt or os.urandom(16)
    theirs = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), dh)
    pub = mine.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    ikm = HKDF(hashes.SHA256(), 32, auth, b"WebPush: info\x00" + dh + pub).derive(mine.exchange(ec.ECDH(), theirs))
    cek = HKDF(hashes.SHA256(), 16, salt, b"Content-Encoding: aes128gcm\x00").derive(ikm)
    nonce = HKDF(hashes.SHA256(), 12, salt, b"Content-Encoding: nonce\x00").derive(ikm)
    return salt + (4096).to_bytes(4, "big") + bytes([len(pub)]) + pub + AESGCM(cek).encrypt(nonce, plaintext + b"\x02", None)


@lru_cache(maxsize=8)
def _vapid(pem: str, origin: str, subject: str, window: int) -> str:
    return es256(pem, {"typ": "JWT"}, {"aud": origin, "exp": window * VAPID_WINDOW + 12 * 3600, "sub": subject})


def payload(text: str, start: str) -> bytes:
    """What the service worker gets: {"title", "body", "start"} (start: the app's deep link, as the bot's button would
    open; no title: the worker shows the app's name)."""
    title, body = words(text)
    while len(data := json.dumps({"title": title, "body": body, "start": start}, ensure_ascii=False).encode()) > MAX_BODY and body:
        body = body[:len(body) * 3 // 4]
    return data


async def send(cfg: Config, token: str, text: str, start: str, until: int = 0) -> str:
    """'ok'; 'gone' (the push service says the subscription ended); 'down' (any other failure: keep it); 'maybe'
    (its answer got lost: the phone may have it)."""
    global _http
    if not (key := public_key(cfg.vapid_key)):
        return "down"
    try:
        endpoint, dh, auth = token.split(" ")
        url = urlsplit(endpoint)
        body = encrypt(payload(text, start), _unb64(dh), _unb64(auth))
        jwt = _vapid(cfg.vapid_key, f"https://{url.netloc}", f"https://{cfg.domain}", int(time.time()) // VAPID_WINDOW)
        headers = {"authorization": f"vapid t={jwt}, k={key}",
                   "content-encoding": "aes128gcm", "content-type": "application/octet-stream", "ttl": str(max(0, until - int(time.time())) if until else TTL)}
    except (ValueError, TypeError, UnsupportedAlgorithm) as exc:
        log.warning("webpush: %s", type(exc).__name__)
        return "down"
    if _http is None:
        _http = httpx.AsyncClient(timeout=15)  # never follows a redirect: the endpoint's host was checked, nothing else
    try:
        r = await _http.post(endpoint, content=body, headers=headers)
    except httpx.HTTPError as exc:
        log.warning("webpush: %s", type(exc).__name__)
        return "down" if isinstance(exc, UNSENT) else "maybe"
    if r.status_code in (200, 201, 202):
        return "ok"
    if r.status_code in (403, 404, 410):
        # unsubscribed, the app uninstalled, or (403) made for another VAPID key than ours: never usable by us again.
        # The app's next launch subscribes again
        return "gone"
    log.warning("webpush: %s", r.status_code)  # never the endpoint: it identifies the phone
    return "down"  # the payload, our token's clock, a throttle or the service: none says the subscription ended
