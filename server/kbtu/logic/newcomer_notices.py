"""One day-two Afisha notice inside the smart notices' queue, preferences, holdout and limits.
Only an approval switch enables it; the migration fixes the earliest account creation time.
The outbox's permanent (user, kind, ref) key remembers the one attempt, including failed sends.
"""
from __future__ import annotations

import uuid

from .. import texts
from ..db import tx
from . import core, fchannel_notices as smart
from .core import one, rows
from .seats import notify, on_afisha, on_afisha_args, visible_events

FLAG, SINCE, KIND = "newcomer_notices", "newcomer_notices_since", "newcomer_day2"
DAY, HOUR = 86400, 3600


def enabled(con) -> bool:
    return smart.enabled(con) and one(con, "SELECT 1 FROM meta WHERE key = ? AND value = 'on'", FLAG) is not None


def set_enabled(con, on: bool) -> None:
    with tx(con):
        con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (FLAG, "on" if on else "off"))
        if not on:
            con.execute("UPDATE bot_outbox SET error = 'disabled' WHERE kind = ? AND ref = '' AND sent_at IS NULL AND error IS NULL", (KIND,))


def daytime(t: int) -> bool:
    return not smart._resting(t) and (t + core.TZ) % DAY < 18 * HOUR


def event_count(con, uid: int, t: int) -> int:
    """Only future published events this student can actually see on their Afisha; no titles leave the app."""
    u = one(con, """SELECT u.role, u.hide_first_year FROM users u JOIN students s ON s.user_id = u.id
        WHERE u.id = ? AND s.manual = 0""", uid)
    if not u:
        return 0
    v = core.Viewer(uid, u["role"], True)
    found = rows(con, f"""SELECT * FROM events e WHERE e.starts_at > ? AND e.starts_at <= ?
        AND e.status = 'published' AND e.hidden_at IS NULL AND e.ended_at IS NULL AND {on_afisha()}
        AND (? = 0 OR e.first_year = 0 OR e.id IN
            (SELECT event_id FROM registrations WHERE user_id = ? AND status != 'cancelled'))""",
        t, t + 7 * DAY, *on_afisha_args(v), u["hide_first_year"], uid)
    return len(visible_events(con, v, found))


def _fresh(con, uid: int, t: int, row: int = 0) -> bool:
    # Conservatively require no recorded visit after account creation, even on the same day.
    # seen_at is the existing activity clock; no new session or person tracking is introduced.
    return one(con, """SELECT 1 FROM users u WHERE u.id = ? AND u.n_new_events = 1
        AND u.created_at >= (SELECT CAST(value AS INTEGER) FROM meta WHERE key = ?)
        AND u.created_at > ? AND u.created_at <= ? AND u.seen_at <= u.created_at
        AND NOT EXISTS (SELECT 1 FROM visits v WHERE v.user_id = u.id AND v.day > (u.created_at + ?) / 86400)
        AND NOT EXISTS (SELECT 1 FROM bot_outbox b WHERE b.user_id = u.id AND b.kind = ? AND b.ref = '' AND b.id != ?)""",
        uid, SINCE, t - 2 * DAY, t - DAY, core.TZ, KIND, row) is not None


def queue(con, t: int) -> None:
    """Called inside the smart round's transaction, before its ordinary picks spend today's allowance."""
    if not enabled(con) or not daytime(t):
        return
    for u in smart._readers(con, t, newcomers=True):
        if _fresh(con, u["id"], t) and event_count(con, u["id"], t):
            con.execute("INSERT OR IGNORE INTO bot_outbox (user_id, kind, ref, send_after) VALUES (?, ?, '', ?)", (u["id"], KIND, t))


def is_preview(m) -> bool:
    return m["ref"].startswith("preview:")


def render(con, m) -> tuple[str, str, str] | None:
    t, uid = core.now(), m["user_id"]
    if is_preview(m):
        # Preview has no age/holdout gate and never enables the round or spends a real newcomer's one notice.
        if not one(con, "SELECT 1 FROM users WHERE id = ? AND banned_at IS NULL AND delete_at IS NULL", uid):
            return None
    elif not enabled(con) or not daytime(t) or not _fresh(con, uid, t, m["id"]) \
            or not smart._readers(con, t, (m["id"], uid)):
        return None
    n = event_count(con, uid, t)
    if not n:
        return None
    return (*texts.bot_message(m["lang"], KIND, n=n), "newcomer_preview" if is_preview(m) else "newcomer_day2")


def preview(con, uid: int) -> bool:
    """The admin names exactly one account. No invented events if that person's Afisha is empty."""
    with tx(con):
        if not event_count(con, uid, core.now()):
            return False
        notify(con, uid, KIND, "preview:" + uuid.uuid4().hex)
    return True
