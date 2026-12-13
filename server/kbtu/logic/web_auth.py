"""Opaque browser sessions and single-use Telegram Login proofs."""
from __future__ import annotations

import hashlib
import hmac
import json
import random
import re
import secrets
import threading

from .. import auth, db
from . import core
from .core import ApiError, one
from .daily import day_of, visit

COOKIE = "__Host-kb-session"
BOT_COOKIE = "__Host-kb-login"
BOT_AGE = 300
BOT_LIMIT = 100  # per IP in five minutes, spent attempts too: the whole campus is one IP
POLL_PER_MINUTE = 120  # two open tabs poll 80 a minute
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


def bot_start(con, cookie: str, ip: str, key: bytes, t: int) -> tuple[str, str, int]:
    nonce, binding, pick = secrets.token_hex(16), secrets.token_hex(32), 10 + secrets.randbelow(90)
    digest = _bot_digest(nonce)
    who = hmac.digest(key, f"web-login:{ip}".encode(), "sha256")
    with db.tx(con):
        forget(con, t)
        if one(con, "SELECT COUNT(*) FROM web_bot_logins WHERE ip = ? AND created_at > ?", who, t - BOT_AGE)[0] >= BOT_LIMIT:
            raise ApiError("rate_limited", "web_login")
        con.execute("UPDATE web_bot_logins SET browser = NULL, tg_id = NULL, profile = NULL, approval = NULL WHERE browser = ?",
                    (_digest(cookie),))
        con.execute("INSERT INTO web_bot_logins (digest, browser, ip, created_at, pick) VALUES (?, ?, ?, ?, ?)",
                    (digest, _digest(binding), who, t, pick))
    return nonce, binding, pick


def bot_offer(con, nonce: str, tg: dict, key: bytes, t: int) -> tuple[str, list[int]] | None:
    """Opening a link only pins its first Telegram account. Granting the browser takes tapping the number it shows:
    a forwarded link's victim can't see it, and a wrong tap ends the attempt."""
    uid = tg.get("id")
    digest = _bot_digest(nonce)
    if type(uid) is not int or not 0 < uid < DEMO_TG_ID or tg.get("is_bot") or digest is None:
        return None
    profile = {k: tg[k] for k in ("first_name", "last_name", "username", "language_code") if isinstance(tg.get(k), str)}
    with db.tx(con):
        if one(con, "SELECT 1 FROM users WHERE tg_id = ? AND banned_at IS NOT NULL", uid):
            return None
        attempt = one(con, "SELECT browser, pick FROM web_bot_logins WHERE digest = ? AND browser IS NOT NULL", digest)
        if attempt is None:
            return None
        approval = hmac.digest(key, b"web-login-approve:" + digest + attempt["browser"] + str(uid).encode(), "sha256")[:16]
        if not con.execute("""UPDATE web_bot_logins SET tg_id = ?, profile = ?, approval = ?
            WHERE digest = ? AND created_at > ? AND browser IS NOT NULL AND confirmed = 0 AND (tg_id IS NULL OR tg_id = ?)""",
                           (uid, json.dumps(profile), _bot_digest(approval.hex()), digest, t - BOT_AGE, uid)).rowcount:
            return None
    # The same three numbers each time the link is opened, so reopening reveals nothing about the right one.
    rng = random.Random(approval)
    options = rng.sample([n for n in range(10, 100) if n != attempt["pick"]], 2) + [attempt["pick"]]
    rng.shuffle(options)
    return approval.hex(), options


def bot_confirm(con, data: str, tg: dict, t: int) -> str:
    """A tap on one of the bot's numbers (`<approval>:<number>`): the bot's reply kind."""
    uid = tg.get("id")
    m = re.fullmatch(r"([0-9a-f]{32}):(\d{2})", data)
    if type(uid) is not int or not 0 < uid < DEMO_TG_ID or tg.get("is_bot") or m is None:
        return "web_login_gone"
    with db.tx(con):
        row = one(con, """SELECT digest, pick FROM web_bot_logins
            WHERE approval = ? AND tg_id = ? AND created_at > ? AND browser IS NOT NULL AND confirmed = 0
              AND NOT EXISTS (SELECT 1 FROM users WHERE tg_id = ? AND banned_at IS NOT NULL)""",
                  _bot_digest(m[1]), uid, t - BOT_AGE, uid)
        if row is None:
            return "web_login_gone"
        if row["pick"] != int(m[2]):
            con.execute("UPDATE web_bot_logins SET browser = NULL, tg_id = NULL, profile = NULL, approval = NULL WHERE digest = ?",
                        (row["digest"],))
            return "web_login_wrong"
        con.execute("UPDATE web_bot_logins SET confirmed = 1 WHERE digest = ?", (row["digest"],))
        return "web_login_done"


def _bot_row(con, nonce: object, cookie: str, t: int):
    row = one(con, "SELECT * FROM web_bot_logins WHERE digest = ? AND browser = ? AND created_at > ?",
              _bot_digest(nonce), _digest(cookie), t - BOT_AGE)
    if row is None:
        raise ApiError("forbidden", "web_login")
    return row


def bot_waiting(con, nonce: object, cookie: str, t: int) -> bool:
    """The browser's poll, in a read snapshot: the write lock is taken only once the bot's tap confirmed it."""
    with db.tx(con, write=False):
        return not _bot_row(con, nonce, cookie, t)["confirmed"]


_poll_lock = threading.Lock()
_poll_minute = -1
_poll_browsers: dict[str, int] = {}


def poll_throttle(cookie: str) -> None:
    """The page polls every 1.5 s (40 a minute); a browser polling faster is refused."""
    # shortcut: per worker, in memory; cleared when it grows past 50k browsers in a minute. Move to a shared limiter if workers multiply.
    global _poll_minute
    with _poll_lock:
        minute = core.now() // 60
        if minute != _poll_minute or len(_poll_browsers) > 50_000:
            _poll_browsers.clear()
            _poll_minute = minute
        n = _poll_browsers.get(cookie, 0)
        if n >= POLL_PER_MINUTE:
            raise ApiError("rate_limited", "web_login")
        _poll_browsers[cookie] = n + 1


def bot_consume(con, nonce: object, cookie: str, t: int) -> dict | None:
    """Inside the session-issuing transaction. None means still waiting; invalid and spent attempts are refused."""
    row = _bot_row(con, nonce, cookie, t)
    if not row["confirmed"]:
        return None
    con.execute("UPDATE web_bot_logins SET browser = NULL, tg_id = NULL, profile = NULL, approval = NULL WHERE digest = ?", (row["digest"],))
    # Telegram messages have no photo URL; keep the one verified by an earlier sign-in.
    photo = one(con, "SELECT tg_photo_url FROM users WHERE tg_id = ?", row["tg_id"])
    return {**json.loads(row["profile"]), "id": row["tg_id"], "allows_write_to_pm": True,
            "photo_url": photo[0] if photo else None}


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
    con.execute("DELETE FROM web_bot_logins WHERE created_at <= ?", (t - BOT_AGE,))
    con.execute("DELETE FROM web_sessions WHERE last_used_at <= ?", (t - IDLE,))
    con.execute(f"""DELETE FROM web_sessions WHERE digest IN (
        SELECT s.digest FROM {_SESSION_USER} WHERE s.created_at <= ? - ({_AGE_LIMIT})
    )""", (t,))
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
    promote = u["tg_id"] in admins and u["role"] != "admin"
    seen = t - u["seen_at"] > seen_every or day_of(t) != day_of(u["seen_at"])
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
