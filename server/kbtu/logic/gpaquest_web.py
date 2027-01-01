"""One-minute browser codes for the same GPA Quest pass and consent as the in-app handoff."""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets

from ..db import tx
from . import account, core, gpaquest, web_auth
from .core import ApiError, Viewer, one

ORIGIN = "https://gpaquest.web.app"
CODE_LIFE = 60
_STATE = re.compile(r"[A-Za-z0-9_-]{16,128}")
_DIGEST_TEXT = re.compile(r"[A-Za-z0-9_-]{42}[AEIMQUYcgkosw048]")
_VERIFIER = re.compile(r"[A-Za-z0-9._~-]{43,128}")


def valid_request(body: object) -> bool:
    return (isinstance(body, dict) and body.get("code_challenge_method") == "S256"
            and isinstance(state := body.get("state"), str) and bool(_STATE.fullmatch(state))
            and isinstance(challenge := body.get("code_challenge"), str) and bool(_DIGEST_TEXT.fullmatch(challenge)))


def name(cfg, con, uid: int) -> str:
    if not gpaquest.on(cfg, con, uid) or not account.accepted(con, uid):
        return ""
    r = one(con, """SELECT s.first_name, s.last_name FROM students s JOIN users u ON u.id = s.user_id
        WHERE u.id = ? AND s.manual = 0 AND u.tg_id != ? AND u.banned_at IS NULL AND u.delete_at IS NULL""",
            uid, web_auth.DEMO_TG_ID)
    return gpaquest.game_name(r["first_name"], r["last_name"]) if r else ""


def authorize(cfg, con, v: Viewer, token: str, body: dict) -> str:
    if not v.student or type(body.get("account")) is not int or body["account"] != v.id:
        raise ApiError("forbidden")  # before the writer lock
    if not name(cfg, con, v.id):
        raise ApiError("forbidden")  # a non-tester or an account that can never sign in: still before the lock
    with tx(con):
        session = web_auth.lookup(con, token, cfg.admins)
        shown = name(cfg, con, v.id)
        if session["id"] != v.id or not shown or body.get("name") != shown:
            raise ApiError("forbidden")
        core.need_current_student(con, v)
        if "consent" in body:
            gpaquest.agree(con, v, body["consent"])
        if gpaquest.yes(con, v.id) is not True:
            raise ApiError("forbidden")
        t = core.now()
        con.execute("DELETE FROM gpaquest_codes WHERE expires_at <= ?", (t,))
        if one(con, "SELECT COUNT(*) FROM gpaquest_codes WHERE user_id = ?", v.id)[0] >= gpaquest.A_MINUTE:
            raise ApiError("rate_limited")
        code = secrets.token_urlsafe(32)
        con.execute("INSERT INTO gpaquest_codes VALUES (?, ?, ?, ?, ?)",
                    (hashlib.sha256(code.encode()).digest(), v.id, session["session_digest"], body["code_challenge"], t + CODE_LIFE))
        return code


def exchange(cfg, con, body: object) -> str | None:
    if not isinstance(body, dict) or not isinstance(code := body.get("code"), str) or not _DIGEST_TEXT.fullmatch(code):
        return None
    digest = hashlib.sha256(code.encode()).digest()
    # A public miss should not acquire SQLite's writer lock. Only the delete gets to spend a real code.
    if not one(con, "SELECT 1 FROM gpaquest_codes WHERE digest = ?", digest):
        return None
    with tx(con):
        r = con.execute("DELETE FROM gpaquest_codes WHERE digest = ? RETURNING user_id, challenge, expires_at",
                        (digest,)).fetchone()
        if not r or r["expires_at"] <= core.now():
            return None
        # Even an absent or malformed verifier spends a recognized code. Keep the deletion on every refusal below.
        verifier = body.get("code_verifier")
        if (body.keys() != {"code", "code_verifier"} or not isinstance(verifier, str) or not _VERIFIER.fullmatch(verifier)
                or not hmac.compare_digest(r["challenge"], gpaquest._b64(hashlib.sha256(verifier.encode()).digest()))):
            return None
        uid = r["user_id"]
        if not name(cfg, con, uid):
            return None
        try:
            return gpaquest.issue(con, Viewer(uid, "user", True), cfg.token_key)
        except ApiError:
            return None
