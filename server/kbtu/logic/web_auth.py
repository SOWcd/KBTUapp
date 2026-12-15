"""Opaque browser sessions and single-use Telegram Login proofs."""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets

from .. import auth, db
from . import core
from .core import ApiError, one
from .daily import day_of, visit

COOKIE = "__Host-kb-session"
BOT_COOKIE = "__Host-kb-login"
BOT_AGE = 120
BOT_RETRY = 60
BOT_LINK_DELAY = 600
BOT_WINDOW = 300
BOT_LIMIT = 100  # per IP in five minutes, spent attempts too: the whole campus is one IP
IDLE = 60 * 86400
MAX_AGE = 90 * 86400
STAFF_MAX_AGE = 14 * 86400

_SESSION_USER = "web_sessions s JOIN users u ON u.id = s.user_id LEFT JOIN students st ON st.user_id = u.id"
_AGE_LIMIT = f"""CASE WHEN u.role IN ('moderator', 'admin') OR u.is_founder OR {core.staff_sql('st')}
                 THEN {STAFF_MAX_AGE} ELSE {MAX_AGE} END"""


# Google Play's reviewer (android/README.md): one made-up account signed in by PLAY_DEMO's link (admin play-demo).
# Never a student or staff, the bot never writes to it, and it reads the catalogue alone (DEMO_READS, app.viewer):
# no route that shows a person or writes. Telegram ids have at most 52 significant bits, so no real one is this
DEMO_TG_ID = 2**52
DEMO_READS = frozenset({"/api/me", "/api/me/schedule", "/api/friends", "/api/events", "/api/events/past", "/api/events/{eid}",
                        "/api/events/{eid}/ics", "/api/orgs", "/api/orgs/{oid}", "/api/posts", "/api/castings",
                        "/api/posts/{pid}/video", "/api/map/graph", "/api/map/rooms"})


def demo_user(con, t: int) -> int:
    """The demo account's id, made on first use: a made-up name, English, every notification off."""
    con.execute("""INSERT OR IGNORE INTO users (tg_id, tg_first_name, tg_last_name, lang, role, can_dm, n_remind, n_new_events,
        n_friends, show_going, created_at, seen_at) VALUES (?, 'Demo', 'Reviewer', 'en', 'user', 0, 0, 0, 0, 0, ?, ?)""", (DEMO_TG_ID, t, t))
    u = one(con, "SELECT id, role, is_founder, banned_at FROM users WHERE tg_id = ?", DEMO_TG_ID)
    # someone made it more than nobody (a role, a ban, a student row): no sign-in until that's undone by hand
    if u["role"] != "user" or u["is_founder"] or u["banned_at"] or one(con, "SELECT 1 FROM students WHERE user_id = ?", u["id"]):
        raise ApiError("forbidden", "demo")
    return u["id"]


def _digest(token: str) -> bytes | None:
    if re.fullmatch(r"[0-9a-f]{64}", token):
        return hashlib.sha256(bytes.fromhex(token)).digest()
    return None


def consume(con, data: dict, t: int) -> None:
    # A proof must stay spent even if its session is signed out or the account erased.
    proof = hashlib.sha256(bytes.fromhex(data["hash"])).digest()
    if not con.execute("INSERT OR IGNORE INTO web_login_used VALUES (?, ?)",
                       (proof, data["auth_date"] + auth.WIDGET_MAX_AGE)).rowcount:
        raise ApiError("forbidden", "web_login")
    forget(con, t)


def _bot_digest(nonce: object) -> bytes | None:
    return hashlib.sha256(bytes.fromhex(nonce)).digest() if isinstance(nonce, str) and re.fullmatch(r"[0-9a-f]{32}", nonce) else None


def bot_device(agent: str) -> str:
    """Only coarse, fixed labels reach the bot; never persist or echo a raw User-Agent."""
    device = next((name for marker, name in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"),
                  ("Windows", "Windows"), ("Macintosh", "Mac"), ("Linux", "Linux")) if marker in agent), "Device")
    browser = next((name for markers, name in ((("Edg/", "EdgiOS/", "EdgA/"), "Edge"),
                   (("OPR/", "OPiOS/"), "Opera"), (("Firefox/", "FxiOS/"), "Firefox"),
                   (("Chrome/", "CriOS/"), "Chrome"), (("Safari/",), "Safari"))
                   if any(marker in agent for marker in markers)), "Browser")
    return f"{device}, {browser}"


def bot_start(con, cookie: str, agent: str, ip: str, key: bytes, t: int) -> tuple[str, str]:
    nonce, binding = secrets.token_hex(16), secrets.token_hex(32)
    digest = _bot_digest(nonce)
    who = hmac.digest(key, f"web-login:{ip}".encode(), "sha256")
    with db.tx(con):
        forget(con, t)
        if one(con, "SELECT COUNT(*) FROM web_bot_logins WHERE ip = ? AND created_at > ?", who, t - BOT_WINDOW)[0] >= BOT_LIMIT:
            raise ApiError("rate_limited", "web_login")
        bot_cancel(con, cookie)
        con.execute("INSERT INTO web_bot_logins (digest, browser, ip, created_at, device) VALUES (?, ?, ?, ?, ?)",
                    (digest, _digest(binding), who, t, bot_device(agent)))
    return nonce, binding


def bot_cancel(con, cookie: str) -> None:
    """Replacing a pending login also ends any session the bot issued for it."""
    binding = _digest(cookie)
    con.execute("DELETE FROM web_sessions WHERE digest IN (SELECT session FROM web_bot_logins WHERE browser = ? AND collected_at IS NULL)", (binding,))
    con.execute("UPDATE web_bot_logins SET browser = NULL WHERE browser = ?", (binding,))


def _bot_session(row, key: bytes) -> str:
    # Reproduce the opaque session only while its browser binding exists; never store the bearer token.
    return hmac.digest(key, b"web-login-session:" + row["digest"] + row["browser"], "sha256").hex()


def bot_sign_in(con, nonce: str, tg: dict, key: bytes, admins: frozenset[int], t: int) -> tuple[str, str] | None:
    """A private /start spends the nonce and signs in immediately; only its bound browser can collect the session."""
    from ..app import _upsert
    from . import guests

    uid, digest = tg.get("id"), _bot_digest(nonce)
    if type(uid) is not int or not 0 < uid < DEMO_TG_ID or tg.get("is_bot") or digest is None:
        return None
    with db.tx(con):
        if one(con, "SELECT 1 FROM users WHERE tg_id = ? AND banned_at IS NOT NULL", uid):
            return None
        row = one(con, "SELECT * FROM web_bot_logins WHERE digest = ? AND created_at > ?", digest, t - BOT_AGE)
        if row is None:
            return None
        undo = hmac.digest(key, b"web-login-revoke:" + digest + str(uid).encode(), "sha256")[:16].hex()
        if row["tg_id"] is not None:
            # A retry recovers the same notice; it cannot issue another session or change the account.
            return (undo, row["device"]) if row["tg_id"] == uid and row["session"] is not None else None
        if row["browser"] is None:
            return None
        # Telegram messages have no photo URL; retain the previously verified photo.
        photo = one(con, "SELECT tg_photo_url FROM users WHERE tg_id = ?", uid)
        v = _upsert(con, {**tg, "allows_write_to_pm": True, "photo_url": photo[0] if photo else None}, admins)
        guests.claim_username(con, v.id)
        token = _bot_session(row, key)
        con.execute("INSERT INTO web_sessions VALUES (?, ?, ?, ?)", (_digest(token), v.id, t, t))
        con.execute("UPDATE web_bot_logins SET tg_id = ?, session = ?, revocation = ? WHERE digest = ?",
                    (uid, _digest(token), _bot_digest(undo), digest))
        core.log_action(con, v.id, "web_sign_in", f"user:{v.id}", '{"provider": "bot"}')
        return undo, row["device"]


def bot_delivered(con, undo: str, uid: int) -> None:
    """No usable browser session until Telegram accepts its notice and private revocation button."""
    con.execute("UPDATE web_bot_logins SET notified = 1 WHERE revocation = ? AND tg_id = ? AND session IS NOT NULL",
                (_bot_digest(undo), uid))


def bot_revoke(con, undo: str, tg: dict) -> bool:
    """The account's private button ends all its web sessions, including other forwarded attempts."""
    uid = tg.get("id")
    if type(uid) is not int or not 0 < uid < DEMO_TG_ID or tg.get("is_bot"):
        return False
    with db.tx(con):
        row = one(con, "SELECT digest, session FROM web_bot_logins WHERE revocation = ? AND tg_id = ?", _bot_digest(undo), uid)
        if row is None:
            return False
        user = one(con, "SELECT id FROM users WHERE tg_id = ?", uid)
        if user is not None:
            revoke_all(con, user["id"])
        con.execute("UPDATE web_bot_logins SET browser = NULL, revocation = NULL WHERE digest = ?", (row["digest"],))
        return True


def bot_consume(con, nonce: object, cookie: str, old_token: str, key: bytes, t: int) -> str | None:
    """Inside a transaction: retry a lost response for 60 seconds with the same browser cookie and session."""
    row = one(con, """SELECT * FROM web_bot_logins WHERE digest = ? AND browser = ? AND
              ((collected_at IS NULL AND created_at > ?) OR collected_at > ?)""",
              _bot_digest(nonce), _digest(cookie), t - BOT_AGE, t - BOT_RETRY)
    if row is None:
        raise ApiError("forbidden", "web_login")
    if row["tg_id"] is None:
        return None
    if row["session"] is None or not one(con, "SELECT 1 FROM web_sessions WHERE digest = ?", row["session"]):
        raise ApiError("forbidden", "web_login")
    if not row["notified"]:
        return None
    token = _bot_session(row, key)
    con.execute("UPDATE web_bot_logins SET collected_at = COALESCE(collected_at, ?) WHERE digest = ?", (t, row["digest"]))
    if old_token != token:
        revoke(con, old_token)
    return token


def issue(con, uid: int, old_token: str, t: int) -> str:
    revoke(con, old_token)
    token = secrets.token_hex(32)
    con.execute("INSERT INTO web_sessions VALUES (?, ?, ?, ?)", (_digest(token), uid, t, t))
    return token


def revoke(con, token: str) -> None:
    if digest := _digest(token):
        con.execute("DELETE FROM web_sessions WHERE digest = ?", (digest,))


def revoke_all(con, uid: int) -> None:
    con.execute("DELETE FROM web_sessions WHERE user_id = ?", (uid,))


def revoke_demo(con) -> None:
    """Every demo session, whatever its row says now (a role, a ban, a student row): demo_user's checks are for signing in"""
    con.execute("DELETE FROM web_sessions WHERE user_id IN (SELECT id FROM users WHERE tg_id = ?)", (DEMO_TG_ID,))


def forget(con, t: int) -> None:
    # Uncollected sessions expire with their nonce. Collected sessions keep their undo button until sign-out.
    con.execute("""DELETE FROM web_sessions WHERE digest IN (
        SELECT session FROM web_bot_logins WHERE browser IS NOT NULL AND collected_at IS NULL AND created_at <= ?)""", (t - BOT_AGE,))
    con.execute("UPDATE web_bot_logins SET browser = NULL WHERE browser IS NOT NULL AND collected_at <= ?", (t - BOT_RETRY,))
    con.execute("DELETE FROM web_sessions WHERE last_used_at <= ?", (t - IDLE,))
    con.execute(f"""DELETE FROM web_sessions WHERE digest IN (
        SELECT s.digest FROM {_SESSION_USER} WHERE s.created_at <= ? - ({_AGE_LIMIT})
    )""", (t,))
    con.execute("DELETE FROM web_bot_logins WHERE created_at <= ? AND session IS NULL", (t - BOT_WINDOW,))
    con.execute("UPDATE web_bot_logins SET ip = x'', device = '' WHERE created_at <= ? AND length(ip) > 0", (t - BOT_WINDOW,))
    con.execute("DELETE FROM web_login_used WHERE expires_at <= ?", (t,))


def lookup(con, token: str, admins: frozenset[int]):
    digest = _digest(token)
    t = core.now()
    u = one(con, f"""SELECT u.*, s.last_used_at, s.created_at AS session_created_at, ({_AGE_LIMIT}) AS session_max_age
        FROM {_SESSION_USER} WHERE s.digest = ? AND s.last_used_at > ? AND u.banned_at IS NULL AND u.tg_id > 0""",
            digest, t - IDLE) if digest else None
    if u is None:
        raise ApiError("unauthorized", "web_session")
    # An environment admin may still have the old role in the database until touch() runs.
    max_age = STAFF_MAX_AGE if u["tg_id"] in admins else u["session_max_age"]
    if u["session_created_at"] <= t - max_age:
        # A rejected session should stay expired if the account's role changes again.
        db.maybe(con, revoke, con, token)
        raise ApiError("unauthorized", "web_session")
    return u


def touch(con, token: str, u, admins: frozenset[int], seen_every: int) -> bool:
    t = core.now()
    promote = u["tg_id"] != DEMO_TG_ID and u["tg_id"] in admins and u["role"] != "admin"
    seen = u["tg_id"] != DEMO_TG_ID and (t - u["seen_at"] > seen_every or day_of(t) != day_of(u["seen_at"]))
    if t <= u["last_used_at"] and not (seen or promote):
        return False

    def update() -> bool:
        digest = _digest(token)
        changed = con.execute("""UPDATE web_sessions SET last_used_at = ?
            WHERE digest = ? AND last_used_at < ?""", (t, digest, t)).rowcount
        if seen or promote:
            if con.execute("""UPDATE users SET seen_at = ?, role = CASE WHEN ? THEN 'admin' ELSE role END
                WHERE id = ? AND seen_at = ? AND banned_at IS NULL
                AND EXISTS (SELECT 1 FROM web_sessions WHERE digest = ? AND user_id = users.id)""",
                           (t, int(promote), u["id"], u["seen_at"], digest)).rowcount:
                visit(con, u["id"], t)
        return bool(changed)

    return bool(db.maybe(con, update))
