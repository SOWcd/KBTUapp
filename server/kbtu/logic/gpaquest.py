"""Sign in with KBTU App to GPA Quest, an outside study game opened in a frame (web screens/afisha/GpaQuest.svelte).

Behind ENABLE_GPAQUEST_SIGNIN on top of ENABLE_GPAQUEST and GPAQUEST_TESTERS: off, or not a tester, its routes are 404.
The frame asks, we answer with a pass: a JWT (ES256) the game checks with our public key, valid 120 s, its jti new each
time, and in it only a number made for this game alone (sub, random, never our user id) and "First L." from the KBTU
directory's name. Asked inside the feature: its own yes (CONSENT), kept with its version; taken back in Settings, the
yes and the number go together (a later yes makes a new game account), in a restored backup too (the deletion journal). The pass is never logged or stored.

The key is derived from TOKEN_KEY (HKDF-SHA256, its own versioned label), so no new secret exists anywhere; only the
public half is ever printed (admin gpaquest key)."""
from __future__ import annotations

import base64
import json
import secrets
import time

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from . import account, core
from ..db import tx
from .core import ApiError, Viewer, need_student, one, per_minute, rows

CONSENT = "gq2"   # the sheet's words (web: gq.signin*); reworded: a new version, everyone is asked again
LIFE = 120        # a pass's seconds
A_MINUTE = 6      # passes per person per minute: the game asks again at times (before deleting its account), never in a loop
_LABEL = b"kbtu-gpaquest-pass-v1"  # a new label is a new key: the game must get the new public one first
_N = int("FFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551", 16)  # P-256's order
_asks: dict[int, list[float]] = {}
# ponytail: the minute is counted per worker process; with several workers it is that many times wider, still bounded


def key(token_key: bytes) -> ec.EllipticCurvePrivateKey:
    """P-256 from the app's secret: 48 bytes of HKDF (bias under 2^-128) reduced into [1, n-1]."""
    okm = HKDF(algorithm=hashes.SHA256(), length=48, salt=None, info=_LABEL).derive(token_key)
    return ec.derive_private_key(int.from_bytes(okm, "big") % (_N - 1) + 1, ec.SECP256R1())


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def public_jwk(token_key: bytes) -> dict:
    """The public key alone, as the game wants it."""
    n = key(token_key).public_key().public_numbers()
    return {"kty": "EC", "crv": "P-256", "x": _b64(n.x.to_bytes(32, "big")), "y": _b64(n.y.to_bytes(32, "big"))}


def on(cfg, con, uid: int) -> bool:
    """The switch, for this person: all three switches, and their Telegram id among the testers."""
    if not (cfg.enable_gpaquest and cfg.enable_gpaquest_signin and cfg.gpaquest_testers):
        return False
    r = one(con, "SELECT tg_id FROM users WHERE id = ?", uid)
    return bool(r) and r[0] in cfg.gpaquest_testers


def yes(con, uid: int) -> bool | None:
    """True: my yes to today's words; False: a yes to older words (asked again, still taken back in Settings); None: none."""
    r = one(con, "SELECT version FROM gpaquest_people WHERE user_id = ?", uid)
    return None if not r else r[0] == CONSENT


def agree(con, v: Viewer, consent: object) -> None:
    """The sheet's Sign in: the yes and the number made once (a yes again keeps the number). A confirmed student on the
    policy in force, not on its way out (a yes could give no pass); a request that waited past the account's erasure writes nothing."""
    need_student(v)
    if consent != CONSENT:
        raise ApiError("bad_input")
    if not account.accepted(con, v.id):
        raise ApiError("forbidden", "consent")
    with tx(con):
        core.need_current_student(con, v)
        if one(con, "SELECT 1 FROM users WHERE id = ? AND delete_at IS NOT NULL", v.id):
            raise ApiError("conflict", "deleting")
        con.execute("""INSERT INTO gpaquest_people (user_id, sub, version, at) VALUES (?, ?, ?, ?)
            ON CONFLICT (user_id) DO UPDATE SET version = excluded.version, at = excluded.at""",
                    (v.id, secrets.token_urlsafe(24), CONSENT, core.now()))


def withdraw(con, v: Viewer) -> None:
    """The yes taken back, whatever is switched on: the number goes with it, and stays gone in a restored copy (replay)."""
    with tx(con):
        forget(con, v.id)


def forget(con, uid: int) -> None:
    """The yes and the number gone, in the deletion journal too. Called in the caller's transaction, also before its
    student row goes or changes its ID: the triggers on students delete the same row, but cannot write the journal."""
    from .account.journal import gone_log
    if r := one(con, "SELECT sub FROM gpaquest_people WHERE user_id = ?", uid):
        gone_log(con, [_gone_id(r["sub"])])
        con.execute("DELETE FROM gpaquest_people WHERE user_id = ?", (uid,))


def _gone_id(sub: str) -> str:
    return f"gq:{sub}"


def game_name(first: str | None, last: str | None) -> str:
    """Like "Aigerim S." from the KBTU directory's name: the first name whole, the surname's first letter and a dot; a
    one-word name alone. Never a nickname (the sheet promises the name), Telegram's name, mail or numbers."""
    first = " ".join((first or "").split())[:40]
    initial = next((c for c in (last or "") if c.isalpha()), "")
    return f"{first} {initial.upper()}." if first and initial else first


def issue(con, v: Viewer, token_key: bytes) -> str:
    """A new pass for me alone, after my yes: everything in it comes from the database, nothing from the request."""
    need_student(v)
    per_minute(_asks, v.id, A_MINUTE, time.monotonic())
    r = one(con, """SELECT g.sub, s.first_name, s.last_name FROM gpaquest_people g
        JOIN students s ON s.user_id = g.user_id AND s.manual = 0
        JOIN users u ON u.id = g.user_id AND u.banned_at IS NULL AND u.delete_at IS NULL
        WHERE g.user_id = ? AND g.version = ?""", v.id, CONSENT)
    if not r:
        raise ApiError("forbidden", "gq_consent")
    name = game_name(r["first_name"], r["last_name"])
    if not name:
        raise ApiError("not_found", "name")  # no name to give: the game opens as a guest
    t = core.now()
    enc = lambda d: _b64(json.dumps(d, ensure_ascii=False, separators=(",", ":")).encode())  # noqa: E731
    body = enc({"alg": "ES256", "typ": "JWT"}) + "." + enc(
        {"iss": "kbtuapp", "aud": "gpaquest", "sub": r["sub"], "name": name, "iat": t, "exp": t + LIFE, "jti": secrets.token_urlsafe(18)})
    rr, ss = decode_dss_signature(key(token_key).sign(body.encode(), ec.ECDSA(hashes.SHA256())))
    return body + "." + _b64(rr.to_bytes(32, "big") + ss.to_bytes(32, "big"))


def export_account(con, uid: int) -> dict:
    """What is kept for the game about a person: the yes, when, and the number; and its notices to them."""
    from .gpaquest_notices import export_account as notices
    r = one(con, "SELECT sub, version, at FROM gpaquest_people WHERE user_id = ?", uid)
    return {"gpaquest": dict(r) if r else None, **notices(con, uid)}


def restored(con) -> None:
    """A backup cannot prove that a yes still stands: everyone is asked again. The number stays (a new one would be a new,
    empty game account), but not one taken back since the copy (replay, before this)."""
    with tx(con):
        con.execute("DELETE FROM gpaquest_codes")
        con.execute("UPDATE gpaquest_people SET version = ''")


def replay(con, erased) -> None:
    """erased(name): the journal has it (account/replay.py)."""
    for r in rows(con, "SELECT user_id, sub FROM gpaquest_people"):
        if erased(_gone_id(r["sub"])):
            con.execute("DELETE FROM gpaquest_people WHERE user_id = ?", (r["user_id"],))
