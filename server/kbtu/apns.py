"""The iPhone app's push provider (push.py picks the channel): Apple's APNs. Its words are the same server template
the bot sends (texts/), never a user's.

HTTP/2 with a provider token: an ES256 JWT over the .p8 key (APNS_KEY), made again every 50 minutes (Apple refuses one
older than an hour and throttles one remade too often). TestFlight and App Store builds both use production APNs."""
from __future__ import annotations

import base64
import html
import json
import logging
import re
import time

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

from .config import Config

log = logging.getLogger("kbtu.apns")

HOST = "https://api.push.apple.com"
UNSENT = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout, ValueError)  # the request never left; ValueError: a key that doesn't load
GONE = {"BadDeviceToken", "Unregistered", "DeviceTokenNotForTopic"}
_jwt: tuple[str, float] = ("", 0.0)
_http: httpx.AsyncClient | None = None


def on(cfg: Config) -> bool:
    return bool(cfg.ios_bundle and cfg.apns_key_id and cfg.apns_team_id and cfg.apns_key)


def b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def p256(pem: str) -> ec.EllipticCurvePrivateKey:
    """A P-256 private key from its PEM text (ValueError when it isn't one)."""
    key = serialization.load_pem_private_key(pem.encode(), None)
    if not isinstance(key, ec.EllipticCurvePrivateKey) or key.curve.name != "secp256r1":
        raise ValueError("not a P-256 key")
    return key


def es256(pem: str, head: dict, claims: dict) -> str:
    """A JWT signed with this P-256 key (also webpush.py's VAPID token)."""
    signed = f"{b64(json.dumps({'alg': 'ES256', **head}).encode())}.{b64(json.dumps(claims).encode())}"
    r, s = decode_dss_signature(p256(pem).sign(signed.encode(), ec.ECDSA(hashes.SHA256())))
    return f"{signed}.{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"


def _bearer(cfg: Config) -> str:
    global _jwt
    if time.time() - _jwt[1] < 3000:
        return _jwt[0]
    _jwt = (es256(cfg.apns_key, {"kid": cfg.apns_key_id}, {"iss": cfg.apns_team_id, "iat": int(time.time())}), time.time())
    return _jwt[0]


def plain(text: str) -> str:
    """The bot's HTML as a notification's words: its tags off, its entities back."""
    return html.unescape(re.sub(r"<[^>]+>", "", text)).strip()[:1500]


def words(text: str) -> tuple[str, str]:
    """A notification's (title, body): the template's own (texts.push), else no title and the bot's words."""
    title, body = getattr(text, "push", None) or ("", plain(text))
    return title, body[:1500]


async def send(cfg: Config, token: str, text: str, start: str, until: int = 0) -> str:
    """'ok'; 'gone' (Apple says the token is dead); 'down' (any other failure: keep the token); 'maybe' (its answer
    got lost: the phone may have it)."""
    global _http
    if _http is None:
        _http = httpx.AsyncClient(http2=True, timeout=15)
    title, said = words(text)
    body = {"aps": {"alert": {"title": title, "body": said} if title else {"body": said}, "sound": "default"}, **({"start": start} if start else {})}
    try:
        r = await _http.post(f"{HOST}/3/device/{token}", json=body, headers={
            "authorization": f"bearer {_bearer(cfg)}", "apns-topic": cfg.ios_bundle, "apns-push-type": "alert",
            **({"apns-expiration": str(until)} if until else {})})
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("apns: %s", type(exc).__name__)
        return "down" if isinstance(exc, UNSENT) else "maybe"
    if r.status_code == 200:
        return "ok"
    if r.status_code == 410:
        return "gone"
    try:
        body = r.json()
    except ValueError:
        body = None
    reason = str(body.get("reason", "")) if isinstance(body, dict) else ""
    if reason in GONE:
        return "gone"
    log.warning("apns: %s %s", r.status_code, reason[:60])  # never the token
    return "down"  # topic, payload, throttle, credentials or service: none says the device token is dead

