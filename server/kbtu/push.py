"""Personal notifications on ONE channel per person, never both (owner, Nov 25). The postman (bot.send_due) renders
each queued message once; while the person has a live app token and keeps "Notifications: app" (users.notify_via,
the default), it goes as a push only. If no device takes it, the postman falls back to the bot. A provider's explicit
token rejection drops that token. Group things (/all, the channel's posts, replies in groups) never come here: they stay Telegram.

Providers are plain modules with on(cfg) and send(cfg, token, text, start, until) -> 'ok' | 'gone' | 'down' | 'maybe'
('down': no word about the token, e.g. the provider unreachable; 'maybe': its answer got lost, the phone may have it): apns.py for the iPhone app, webpush.py for the
Android app (any browser session of ours, in fact); push_devices.provider says whose a token is."""
from __future__ import annotations

import asyncio
from collections.abc import Callable

import anyio

from . import apns, webpush
from .config import Config
from .logic import web_auth
from .logic.core import now, one, rows

PROVIDERS = {"apns": apns, "webpush": webpush}
STALE = 60 * 86400  # the iPhone refreshes its token on each launch

# Only devices whose session still signs in, even before the nightly sweep drops expired sessions.
_FROM = "push_devices p JOIN web_sessions s ON s.digest = p.session AND s.user_id = p.user_id " \
        "JOIN users u ON u.id = s.user_id LEFT JOIN students st ON st.user_id = u.id"
# A browser registers only on opt-in. Its session's idle limit tracks activity without re-posting its keys.
_VALID = f"""p.dead_at IS NULL AND (p.provider = 'webpush' OR p.created_at > ?) AND s.last_used_at > ?
    AND s.created_at > ? - ({web_auth._AGE_LIMIT}) AND u.banned_at IS NULL AND u.tg_id > 0"""
# this user has a live token (format with the user's id column; bind *bounds(now)): the postman's and Settings' test
LIVE = f"EXISTS (SELECT 1 FROM {_FROM} WHERE p.user_id = {{}} AND {_VALID})"


def bounds(at: int) -> tuple[int, int, int]:
    return at - STALE, at - web_auth.IDLE, at


def reach(at: int) -> str:
    """SQL: a notice can get to the user `u`: the bot may write, or a live device takes it (the postman picks which).
    For a sweep's own readers; the times are written in, so the caller's parameters stay as they are. IN, never LIVE:
    LIVE's own `u` would hide the caller's."""
    valid = _VALID
    for n in bounds(at):
        valid = valid.replace("?", str(int(n)), 1)
    return f"(u.can_dm = 1 OR u.id IN (SELECT p.user_id FROM {_FROM} WHERE {valid}))"


def on(cfg: Config) -> bool:
    return any(p.on(cfg) for p in PROVIDERS.values())


def live(con, uid: int, at: int) -> list[tuple[str, str]]:
    """(token, provider) of each live device of this person."""
    return [(r[0], r[1]) for r in rows(con, f"SELECT p.token, p.provider FROM {_FROM} WHERE p.user_id = ? AND {_VALID}",
                                       uid, *bounds(at))]


def _gone(con, token: str, session: bytes, created_at: int) -> None:
    con.execute("DELETE FROM push_devices WHERE token = ? AND session = ? AND created_at = ?", (token, session, created_at))


async def deliver(cfg: Config, con, uid: int, text: str, start: str, at: int, lock: asyncio.Lock,
                  still: Callable[[], bool] | None = None, until: int = 0) -> str:
    """To each live device of this person: 'ok' when at least one took it, else 'maybe' when an answer got lost, else
    'down' when a provider could not be reached (both worth another try), else '' (the caller sends it to the bot).
    still: asked again before each device; False sends no more. until: a phone offline till then misses it."""
    sent = ""
    async with lock:
        devices = await anyio.to_thread.run_sync(live, con, uid, at)
    for token, provider in devices:
        p = PROVIDERS.get(provider)
        if p is None or not p.on(cfg) or provider == "apns" and start == "donate":  # nothing about donations on the iPhone: the bot's
            continue
        # Another device's send may have given this session time to opt out or sign out.
        async with lock:
            device = await anyio.to_thread.run_sync(one, con, f"""SELECT p.session, p.created_at FROM {_FROM}
                WHERE p.token = ? AND p.user_id = ? AND {_VALID}""", token, uid, *bounds(now()))
            if still and not await anyio.to_thread.run_sync(still):
                break
        if device is None:
            continue
        got = await p.send(cfg, token, text, start, until)
        if got == "gone":
            async with lock:
                await anyio.to_thread.run_sync(_gone, con, token, device["session"], device["created_at"])
        elif got == "ok" or sent != "ok" and (got == "maybe" or not sent):
            sent = got
    return sent
