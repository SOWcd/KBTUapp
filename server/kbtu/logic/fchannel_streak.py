"""The Forum's flame: how many days in a row someone wrote there under their own name (fchannel.py is the map).

The one number everyone sees, the writer too. Words under a mask are left out of it on every screen, the writer's own
included: a flame that grew or held on a day with nothing signed would name whoever wrote the masked words, and an own
number that differs from the public one would do it to anybody who looks over a shoulder."""
from __future__ import annotations

import json
from typing import Iterable

from ..db import tx
from .core import TZ, Viewer, one

SWITCH = "forum_streak"  # meta: absent (off, the default), 'flame', or 'medal' (the flame and its medal)
MODES = ("flame", "medal")
SHOWN_FROM = 2           # one day is not a row
SPARE = 7                # one missed day in this many breaks nothing
MEDAL = "forum"
MEDAL_DAYS = (3, 7, 14, 30)  # the longest row's days, a level each

# students who agreed to the policy in force (as the commenters' faces, _faces); created_at 0: the deleted accounts' stand-in
_IDS = """IN (SELECT u.id FROM users u JOIN students s ON s.user_id = u.id WHERE u.created_at > 0 AND u.banned_at IS NULL
        AND s.manual = 0 AND s.consent_version = :consent AND u.id IN (SELECT value FROM json_each(:ids)))"""
# What still stands under someone's own name: their posts, their comments from the app, their comments from Telegram.
# An anonymous author's answers have no row in fchan_signed and private ones live in fchan_private: neither is read;
# what they wrote as their club (org_id) is the club's
# Unary + keeps the planner on the requested writers, not every live row (STRICT columns, same values).
_DAYS = f"""SELECT user_id, (COALESCE(posted_at, created_at) + {TZ}) / 86400 AS day FROM fchan_posts
        WHERE user_id {_IDS} AND anon = 0 AND org_id IS NULL AND +status = 'live' AND tg_msg > 0 AND topic IS NOT 'team'
    UNION SELECT s.user_id, (COALESCE(r.published_at, r.created_at) + {TZ}) / 86400 FROM fchan_signed s
        JOIN fchan_replies r ON r.id = s.reply_id JOIN fchan_posts p ON p.id = r.post_id
        WHERE s.user_id {_IDS} AND s.anon = 0 AND s.org_id IS NULL AND +r.status = 'live' AND r.tg_msg > 0 AND +p.status = 'live'
    UNION SELECT c.user_id, (c.at + {TZ}) / 86400 FROM fchan_comments c JOIN fchan_posts p ON p.id = c.post_id
        WHERE c.user_id {_IDS} AND +c.gone = 0 AND c.photo_hidden = 0 AND +p.status = 'live'"""


def mode(con) -> str | None:
    r = one(con, "SELECT value FROM meta WHERE key = ?", SWITCH)
    return r[0] if r and r[0] in MODES else None


def switch(con, to: str | None) -> None:
    """Without the medal its recorded levels go too (the ranking and the rarity count them); what is still up
    brings them back when it is on again."""
    with tx(con):
        if to:
            con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (SWITCH, to))
        else:
            con.execute("DELETE FROM meta WHERE key = ?", (SWITCH,))
        if to != "medal":
            con.execute("DELETE FROM achievement_levels WHERE code = ?", (MEDAL,))
        record_medals(con)


def _run(days: set[int], today: int) -> tuple[int, int]:
    """(longest, current) row of days written. A missed day adds nothing; it breaks the row only within SPARE days of
    the missed one before it. Today breaks nothing until it is over."""
    best = run = 0
    missed = None
    for d in range(min(days, default=today + 1), today + 1):
        if d in days:
            run += 1
        elif run and d < today:
            if missed is not None and d - missed < SPARE:
                run, missed = 0, None
            else:
                missed = d
        best = max(best, run)
    return best, run


def _runs(con, ids: Iterable[int]) -> dict[int, tuple[int, int]]:
    # ponytail: counted from the rows on every read (each table has its index by user); keep a day table if a page's
    # authors ever have years behind them
    from .account import CONSENT  # here: account imports medals, which imports this module
    days: dict[int, set[int]] = {}
    for uid, day in con.execute(_DAYS, {"ids": json.dumps(list(ids)), "consent": CONSENT}):
        days.setdefault(uid, set()).add(day)
    today = core.day_of(core.now())
    return {uid: _run(d, today) for uid, d in days.items()}


def writers(con, ids: Iterable[int]) -> set[int]:
    """Those of `ids` with anything standing in the Forum under their own name (_DAYS: nothing masked, no reaction)."""
    from .account import CONSENT  # here: account imports medals, which imports this module
    return {r[0] for r in con.execute(f"SELECT DISTINCT user_id FROM ({_DAYS})", {"ids": json.dumps(list(ids)), "consent": CONSENT})}


def flames(con, v: Viewer, ids: Iterable[int]) -> dict[int, int]:
    """Days in a row by person, from SHOWN_FROM on, for students alone. The caller passes only people it names."""
    ids = set(ids)
    if not ids or not v.student or not mode(con):
        return {}
    return {uid: run for uid, (_, run) in _runs(con, ids).items() if run >= SHOWN_FROM}


def longest(con, uid: int) -> int:
    """The medal's count; 0 while it is off."""
    return _runs(con, [uid]).get(uid, (0, 0))[0] if mode(con) == "medal" else 0


def record_medals(con) -> None:
    """Everyone's levels at once: as the medal is switched on and nightly (daily.stats_day), in the caller's transaction.
    Never as someone opens the app: the ranking and the rarity would then tell others that moment, and a masked post
    right after it whose it is. Only raises: an earned level stays."""
    if mode(con) != "medal":
        return
    have = dict(con.execute("SELECT user_id, level FROM achievement_levels WHERE code = ?", (MEDAL,)).fetchall())
    for uid, (best, _) in _runs(con, [r[0] for r in con.execute("SELECT user_id FROM students")]).items():
        level = sum(n <= best for n in MEDAL_DAYS)
        if level > have.get(uid, 0):
            con.execute("""INSERT INTO achievement_levels (user_id, code, level, reached_at) VALUES (?, ?, ?, ?)
                ON CONFLICT (user_id, code) DO UPDATE SET level = excluded.level, reached_at = excluded.reached_at""", (uid, MEDAL, level, core.now()))


from . import core  # noqa: E402
