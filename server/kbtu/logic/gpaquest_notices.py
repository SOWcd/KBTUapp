"""GPA Quest's notices: the game's server tells us of an event (POST /api/gpaquest/event, a JWT it signs with its own ES256
key, ours holds its public JWK alone), and we notify the person through the outbox like any other notice. A browser frame
of another site may not ask for notifications or push (WebKit and Chrome refuse a cross-origin frame), hence this way.

Behind ENABLE_GPAQUEST_NOTICES and GPAQUEST_EVENT_KEY on top of the sign-in's switches and testers (logic/gpaquest.on):
off, the route is 404 and queued notices go nowhere (TESTERS empty). Only to a person whose yes to today's sign-in words
stands, not banned, not leaving, with Settings' main switch (nGpaQuest) and that kind's switch on: checked on arrival and
again at the send slot (render), so a yes taken back, an account deleted or a switch turned off stops queued ones too.
Every text is ours, picked by `kind`; the other player's in-game name (`from`) is the one thing of the game's shown, as
plain text: one line, no control characters, no link or @handle (else no name at all), escaped by the template.
The JWT, `sub` and `from` are never logged. A retry carries the same jti: (user, ref) is the repeat guard."""
from __future__ import annotations

import base64
import json
import re
import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

from .. import texts
from ..db import tx
from .core import ApiError, now, one, per_minute, rows
from .core_people import _AD, _one_line
from .gpaquest import CONSENT

KINDS = {"duel": "n_gq_duel", "clan": "n_gq_clan", "friend": "n_gq_friend", "streak": "n_gq_streak"}  # the game's kind: its Settings column
OUTBOX = tuple(f"gq_{k}" for k in KINDS)  # migration 376's trigger names the same four
LIFE = 300           # exp at most this far after iat
SKEW = 60            # an iat this far ahead of our clock is still taken
A_MINUTE = 600       # signed events a minute for the whole route: a game gone wrong cannot flood us
A_DAY = 20           # to one person in 24 hours (owner, Dec 31): a game gone wrong must not make them block the bot
TOKEN_BYTES = 4096   # a JWT longer than this is not the game's
TESTERS: frozenset[int] = frozenset()  # set at start-up (app.py): who may get them now; empty, the switches are off
KEY: ec.EllipticCurvePublicKey | None = None  # the game's, set with TESTERS
_JTI = re.compile(r"[A-Za-z0-9_-]{8,64}")
_SUB = re.compile(r"[A-Za-z0-9_-]{1,64}")
_GO = re.compile(r"[a-z0-9-]{1,64}")
_LINKISH = re.compile(r"[/:\\]|\w\.[a-z]{2,}", re.I)  # Telegram links a bare evil.kz or tg://x by itself: no such name
_hits: dict[int, list[float]] = {}
# ponytail: the minute is counted per worker process; with several workers it is that many times wider, still bounded


def public_key(jwk: str) -> ec.EllipticCurvePublicKey | None:
    """The game's public JWK (P-256) from the env; None when it is missing or not one."""
    try:
        k = json.loads(jwk)
        if k.get("kty") != "EC" or k.get("crv") != "P-256" or "d" in k:  # a private key in the env is refused, never used
            return None
        x, y = (int.from_bytes(_unb64(k[c]), "big") for c in ("x", "y"))
        return ec.EllipticCurvePublicNumbers(x, y, ec.SECP256R1()).public_key()
    except (ValueError, TypeError, KeyError, AttributeError):
        return None


def _unb64(s: str) -> bytes:
    if not isinstance(s, str) or not re.fullmatch(r"[A-Za-z0-9_-]*", s):
        raise ValueError("b64")
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _int(v: object) -> bool:
    return type(v) is int


def claims(token: object, key: ec.EllipticCurvePublicKey, t: int) -> dict:
    """The event's checked claims. ApiError unauthorized (401): not signed by the game, or expired; bad_input (400): any
    claim wrong."""
    if not isinstance(token, str) or len(token) > TOKEN_BYTES or token.count(".") != 2:
        raise ApiError("bad_input")
    head, body, sig = token.split(".")
    try:
        header, raw = json.loads(_unb64(head)), _unb64(sig)
    except ValueError:
        raise ApiError("unauthorized") from None
    if not isinstance(header, dict) or header.get("alg") != "ES256" or len(raw) != 64:
        raise ApiError("unauthorized")  # alg pinned: never "none", never a key the token names
    try:
        key.verify(encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")),
                   f"{head}.{body}".encode(), ec.ECDSA(hashes.SHA256()))
    except InvalidSignature:
        raise ApiError("unauthorized") from None
    try:
        c = json.loads(_unb64(body))
    except ValueError:
        raise ApiError("bad_input") from None
    if not isinstance(c, dict) or not (_int(c.get("iat")) and _int(c.get("exp"))):
        raise ApiError("bad_input")
    if c["exp"] <= t:
        raise ApiError("unauthorized")
    if c.get("iss") != "gpaquest" or c.get("aud") != "kbtuapp" or c["iat"] > t + SKEW or not c["iat"] < c["exp"] <= c["iat"] + LIFE \
            or not (isinstance(c.get("jti"), str) and _JTI.fullmatch(c["jti"])) or not (isinstance(c.get("sub"), str) and _SUB.fullmatch(c["sub"])) \
            or c.get("kind") not in KINDS or "from" in c and not (isinstance(c["from"], str) and len(c["from"]) <= 24) \
            or "go" in c and not (isinstance(c["go"], str) and _GO.fullmatch(c["go"])):
        raise ApiError("bad_input")
    return c


def player(name: object) -> str | None:
    """The other player's in-game name as we may show it: one line, nothing invisible, 1-24 characters; one with a link
    or an @handle, or posing as an anonymous author's mark, is no name at all."""
    from .fchannel import anon_mark
    s = _one_line(name) if isinstance(name, str) else ""
    return s if 1 <= len(s) <= 24 and not _AD.search(s) and not _LINKISH.search(s) and not anon_mark(s) else None


_WHO = f"""SELECT u.id, u.tg_id FROM gpaquest_people g
    JOIN students s ON s.user_id = g.user_id AND s.manual = 0
    JOIN users u ON u.id = g.user_id AND u.banned_at IS NULL AND u.delete_at IS NULL AND u.n_gpaquest = 1
    WHERE g.version = '{CONSENT}' AND u.{{col}} = 1"""


def receive(con, token: object, key: ec.EllipticCurvePublicKey) -> None:
    """One event, checked and queued (or nothing at all for a number we don't know, a yes gone, a switch off: the game
    hears 204 either way, and so learns nothing about the person)."""
    c = claims(token, key, now())
    per_minute(_hits, 0, A_MINUTE, time.monotonic())  # signed ones alone count: a stranger's junk cannot use up the game's minute
    kind = f"gq_{c['kind']}"
    payload = json.dumps({k: v for k, v in (("from", player(c.get("from"))), ("go", c.get("go"))) if v}, ensure_ascii=False)
    # ponytail: a known person costs an INSERT more than an unknown one, so the game could time the 204; it learns no more
    # than its own player list holds, and only while it signs; equal work both ways if that ever matters
    with tx(con):
        u = one(con, _WHO.format(col=KINDS[c["kind"]]) + " AND g.sub = ?", c["sub"])
        if not u or u["tg_id"] not in TESTERS:
            return
        ref = f"gq:{c['jti']}"
        con.execute(f"""INSERT OR IGNORE INTO bot_outbox (user_id, kind, ref, payload, send_after) SELECT ?, ?, ?, ?, ?
            WHERE NOT EXISTS (SELECT 1 FROM bot_outbox WHERE user_id = ? AND ref = ? AND kind IN {OUTBOX})
            AND (SELECT COUNT(*) FROM bot_outbox WHERE user_id = ? AND kind IN {OUTBOX} AND send_after > ?) < {A_DAY}""",
                    (u["id"], kind, ref, payload, now(), u["id"], ref, u["id"], now() - 86400))


def allowed(con, m) -> bool:
    """At the send slot: everything receive() asked, asked again."""
    kind = m["kind"].removeprefix("gq_")
    u = one(con, _WHO.format(col=KINDS[kind]) + " AND g.user_id = ?", m["user_id"]) if kind in KINDS else None
    return bool(u) and u["tg_id"] in TESTERS


def render(con, m) -> tuple[str, str | None, str] | None:
    """Our template for the kind, the name in it if there is one; its button opens GPA Quest (startapp gqo, gqo_<go>)."""
    if not allowed(con, m):
        return None
    p = json.loads(m["payload"] or "{}")
    name, go = player(p.get("from")), p.get("go")
    who = name or texts.pick(texts.GQ_SOMEONE, m["lang"])
    return (*texts.bot_message(m["lang"], m["kind"], who=who), f"gqo_{go}" if isinstance(go, str) and _GO.fullmatch(go) else "gqo")


def export_account(con, uid: int) -> dict:
    """What is kept of the game's notices to me: the kind, when it went, the name and the screen it carried (those two gone
    30 days after: logic/daily.py)."""
    return {"gpaquestNotices": [{"kind": r["kind"].removeprefix("gq_"), "sent": r["sent_at"],
                                 **{k: v for k, v in json.loads(r["payload"] or "{}").items() if k in ("from", "go")}}
                                for r in rows(con, f"SELECT kind, payload, sent_at FROM bot_outbox WHERE user_id = ? AND kind IN {OUTBOX} ORDER BY id", uid)]}
