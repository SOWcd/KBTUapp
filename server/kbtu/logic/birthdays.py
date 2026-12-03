"""Optional full birth dates: private to their owner, with quiet notes to current friends."""
from __future__ import annotations

import re
import time
from datetime import date

from .. import texts
from ..db import tx
from . import core
from .core import ApiError, one, rows
from .seats import notify


def validate(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ApiError("bad_input", "birthDate")
    try:
        born = date.fromisoformat(value)
    except ValueError:
        raise ApiError("bad_input", "birthDate") from None
    today = date(*time.gmtime(core.now() + core.TZ)[:3])
    age = today.year - born.year - ((today.month, today.day) < (born.month, born.day))
    if not 14 <= age <= 100:
        raise ApiError("bad_input", "birthDate")
    return value


def round_due(con) -> None:
    """Hourly catches opt-ins during the day; the outbox deduplicates each friend/person/day across restarts."""
    t = core.now()
    hour = str(t // 3600)
    if one(con, "SELECT 1 FROM meta WHERE key = 'birthdays_hour' AND value = ?", hour):
        return
    with tx(con):
        if not core._once(con, "birthdays_hour", hour):
            return
        for p in rows(con, """SELECT u.id FROM users u JOIN students s ON s.user_id = u.id
                WHERE u.birthday_notify = 1 AND u.birth_date IS NOT NULL AND u.birth_date_consent_at IS NOT NULL
                  AND substr(u.birth_date, 6) = ? AND u.banned_at IS NULL AND u.delete_at IS NULL AND s.manual = 0""",
                time.strftime("%m-%d", time.gmtime(t + core.TZ))):
            for f in rows(con, """SELECT u.id FROM friendships f JOIN users u ON u.id = CASE WHEN f.a = ? THEN f.b ELSE f.a END
                    JOIN students s ON s.user_id = u.id WHERE (f.a = ? OR f.b = ?) AND s.manual = 0
                    AND u.can_dm = 1 AND u.n_friends = 1 AND u.tg_id > 0 AND u.banned_at IS NULL AND u.delete_at IS NULL""",
                    p["id"], p["id"], p["id"]):
                notify(con, f["id"], "birthday", f"bd:{p['id']}:{core.day_of(t)}")


def render(con, m):
    """Recheck consent, the day and friendship at delivery: a queued note grants no lasting access."""
    _, who, day = m["ref"].split(":")
    uid, recipient = int(who), m["user_id"]
    if int(day) != core.day_of(core.now()):
        return None
    p = one(con, core.PERSON + """ WHERE u.id = ? AND u.birthday_notify = 1 AND u.birth_date_consent_at IS NOT NULL
        AND u.banned_at IS NULL AND u.delete_at IS NULL AND s.manual = 0""", uid)
    if not p or not core.birthday_today(p["birth_date"]) or not one(con, """SELECT 1 FROM friendships f
            JOIN users u ON u.id = ? JOIN students s ON s.user_id = u.id
            WHERE f.a = ? AND f.b = ? AND s.manual = 0 AND u.banned_at IS NULL AND u.delete_at IS NULL
              AND u.can_dm = 1 AND u.n_friends = 1 AND u.tg_id = ? AND u.tg_id > 0""",
            recipient, min(uid, recipient), max(uid, recipient), m["tg_id"]):
        return None
    return (*texts.bot_message(m["lang"], "birthday", name=core.shown_name(p)), f"u_{uid}")
