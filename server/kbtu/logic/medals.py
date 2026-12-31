"""Achievements: check-ins counted, streaks, the activist's two bars, levels reached and celebrated, the catalog of
awards and badges, my achievements with their rarity (profiles.py is the map). The streak board lives in
medals_board.py, levels and the catalog in medals_levels.py; their names stay importable from here."""
from __future__ import annotations

import calendar
import time
from collections import Counter

from ..db import maybe

from . import fchannel_streak
from .core import TZ, SEASON_MONTHS, one, rows


# ---------------------------------------------------------------- people and awards

def attended(con, uid: int) -> list[int]:
    """Check-in times at published events, oldest first (achievements are computed from these)."""
    return [r[0] for r in rows(con, """SELECT r.checked_in_at FROM registrations r JOIN events e ON e.id = r.event_id
        WHERE r.user_id = ? AND r.checked_in_at IS NOT NULL AND e.status = 'published' ORDER BY r.checked_in_at""", uid)]


def _season_start(ts: int) -> int:
    t = time.gmtime(ts + TZ)
    y, m = t.tm_year, max((x for x in SEASON_MONTHS if x <= t.tm_mon), default=None)
    if m is None:
        y, m = y - 1, SEASON_MONTHS[-1]
    return calendar.timegm((y, m, 1, 0, 0, 0)) - TZ


def _week(t: int) -> int:
    return (t + TZ + 3 * 86400) // (7 * 86400)  # Almaty weeks, from Monday


def _streak(mine: set[int], busy: set[int], this_week: int) -> tuple[int, int]:
    """Weeks in a row with a check-in: the longest run (the medal's: an earned level never goes away) and the
    current one. A week without a public event neither breaks nor adds (nothing to go to is no reason to
    lose it), and this week breaks nothing until it's over."""
    # ponytail: holidays and the session pause it only when they have no events; read the academic calendar if one bites
    best = run = 0
    for w in range(min(mine, default=this_week + 1), this_week + 1):
        if w in mine:
            run += 1
        elif w in busy and w < this_week:
            run = 0
        best = max(best, run)
    return best, run


ACTIVIST_POSTS = (1, 3, 8, 15)
ACTIVIST_EVENTS = (2, 6, 15, 30)
PATRON_THRESHOLDS = (1, 5_000, 20_000, 50_000)


def _activist_posts(con, uid: int) -> int:
    """Mature public channel posts, at most one per Almaty publication day."""
    # Unary + drives from this user, not every published post; status is STRICT TEXT.
    return one(con, f"""SELECT COUNT(DISTINCT (posted_at + {TZ}) / 86400) FROM fchan_posts
        WHERE user_id = ? AND org_id IS NULL AND +status = 'live' AND tg_msg > 0 AND posted_at <= ?""", uid, core.now() - 86400)[0]


def _activist_count(posts: int, events: int) -> int:
    """The highest post threshold for which both bars are full, for the shared level machinery."""
    return max((p for p, e in zip(ACTIVIST_POSTS, ACTIVIST_EVENTS) if posts >= p and events >= e), default=0)


def _activist_level(con, uid: int) -> int:
    posts = _activist_posts(con, uid)
    count = _activist_count(posts, len(attended(con, uid))) if posts else 0
    return sum(n <= count for n in ACTIVIST_POSTS)


def _unlock_activist(con, uid: int, have: int, level: int) -> int | None:
    """The time threshold can pass between check-ins. Record it when the owner returns."""
    if level <= have:
        return None

    def record():
        current = _activist_level(con, uid)
        at = core.now()
        if current > have:
            saved = con.execute("""INSERT INTO achievement_levels (user_id, code, level, reached_at) VALUES (?, 'activist', ?, ?)
                ON CONFLICT (user_id, code) DO UPDATE SET level = excluded.level, reached_at = excluded.reached_at
                WHERE excluded.level > achievement_levels.level""", (uid, current, at))
            if current == level and saved.rowcount:
                return at
        return None

    return maybe(con, record)


ACHIEVEMENTS = [  # code, emoji, needs, secret
    ("regular", "trophy_3d", (5, 15, 30, 50), False),
    ("streak", "fire_3d", (2, 4, 8, 16), False),  # weeks in a row with a check-in (_streak): the drawn medal (st), the flame on profiles
    ("first_in", "high_voltage_3d", (1, 3, 10), False), ("soul", "raising_hands_3d_default", (3, 10, 25, 50), False),
    ("team", "cloud_with_lightning_and_rain_3d", (3, 10, 25, 50), False),  # "Teambuilding thunder": a club's own events, meetings too
    ("season", "sparkles_3d", (3, 7, 12, 20), False),
    ("activist", "microphone_3d", ACTIVIST_POSTS, False),
    ("first50", "medal_first500", (1,), False),  # the drawn First 500 medal
    ("creator_laugh", "face_with_tears_of_joy_3d", (1,), True), ("creator_found", "waving_hand_3d_default", (1,), True),
    ("bugs", "lady_beetle_3d", (1, 5, 10, 25), False),  # a bug, literally (no emoji twice)
    ("ideas", "light_bulb_3d", (1, 3, 7, 15), False),  # my shipped idea lines in People of the app (credits, kind idea)
    ("coder", "laptop_3d", (1, 3, 7, 15), False),  # "Vibe coder": my shipped code lines there (kind code); finds stay Bug hunter's grants
    ("referral", "megaphone_3d", (1, 3, 5, 10, 15, 25, 50, 75, 100), False),  # students brought by my invite link who signed in with KBTU
    ("init26", "medal_init26_2", (1,), False),  # volunteered at the 2026 freshmen's initiation (given to a check-in session's people)
    ("init26f", "medal_init26f_2", (1,), False),  # was at the 2026 initiation as a freshman (the freshmen list's mark, at sign-in: account.ms_link)
    ("init26p", "medal_init26p_2", (1,), False),  # performed on stage at the 2026 initiation (Admin → Badges)
    ("anthem", "headphone_3d", (1,), False),  # listened to KBTU's anthem start to finish without skipping (the anthem sheet: anthem_heard)
    ("sunday", "locked_3d", (1,), False),  # inside KBTU on a Sunday, when it is shut (sunday.py)
    ("supporter", "fire_3d", (1,), False),  # "Fuel": a new Stars gift (stars.paid), or the creator by hand; others see it only on the showcase
    ("sponsor", "blue_heart_3d", tuple(range(1, len(PATRON_THRESHOLDS) + 1)), False),  # profiles carry tiers only
    (fchannel_streak.MEDAL, "speech_balloon_3d", fchannel_streak.MEDAL_DAYS, False),  # days in a row in the Forum, signed words only; shown and counted only with its switch
    ("club_founder", "rocket_3d", (1,), False),  # founded a club (official or at the Ascent's top): by hand in Admin, the club on the grant's note
]
# Couch critic: the forum channel's posts I commented under, each once (critic()). Off until the
# privacy policy says the bot's record of my comments (its section on forum channel posts) also counts toward my award:
# CRITIC_ON = True then, with the policy's new consent version. A level is raised by the comment itself (fchannel.commented).
CRITIC = ("critic", "couch_and_lamp_3d", (1, 5, 25, 100, 250, 500, 1000), False)
CRITIC_ON = False
if CRITIC_ON:
    ACHIEVEMENTS.append(CRITIC)
# "Attendance required" (DMP's general meetings, one level a meeting, by the QR its giver shows): hidden
# (not needed yet, the name reads as an order); DMP_ON = True brings it back everywhere (profile, Admin, the auto grant)
DMP = ("dmp", "spiral_calendar_3d", (1, 3, 5, 10), False)
DMP_ON = False
if DMP_ON:
    ACHIEVEMENTS.insert(ACHIEVEMENTS.index(next(a for a in ACHIEVEMENTS if a[0] == "referral")), DMP)


def critic(con, uid: int) -> int:
    """Forum channel posts I commented under, several comments under one counting once. Only my own comments as the bot
    saw them come from my Telegram account (fchan_comments.user_id); one a moderator took down (gone) doesn't count; an
    anonymous author's replies go out as the bot, on no one's row (fchan_replies), so they never count or say who."""
    return one(con, "SELECT COUNT(DISTINCT post_id) FROM fchan_comments WHERE user_id = ? AND gone = 0", uid)[0]


def _counts(con, uid: int, *, with_activist: bool = True) -> dict[str, int]:
    times = attended(con, uid)
    grants = dict(rows(con, "SELECT code, COUNT(*) FROM achievement_grants WHERE user_id = ? GROUP BY code", uid))
    first_in = one(con, """SELECT COUNT(*) FROM registrations r WHERE r.user_id = ? AND r.checked_in_at IS NOT NULL AND r.checked_in_at =
        (SELECT MIN(x.checked_in_at) FROM registrations x WHERE x.event_id = r.event_id AND x.checked_in_at IS NOT NULL)""", uid)[0]
    soul = one(con, "SELECT COUNT(*) FROM registrations WHERE invited_by = ? AND checked_in_at IS NOT NULL AND checked_in_by IS NOT ?", uid, uid)[0]  # not by my own door scan
    referral = brought(con, uid)
    team = one(con, """SELECT COUNT(*) FROM registrations r JOIN events e ON e.id = r.event_id
        WHERE r.user_id = ? AND r.checked_in_at IS NOT NULL AND e.status = 'published' AND e.visibility = 'members'""", uid)[0]
    posts = _activist_posts(con, uid) if with_activist else 0
    # shipped People of the app lines by my Telegram id: a GitHub-only line is nobody's here
    made = dict(rows(con, """SELECT c.kind, COUNT(*) FROM credits c JOIN users u ON u.tg_id = c.tg_id AND u.tg_id > 0
        WHERE u.id = ? AND c.shipped_on IS NOT NULL GROUP BY c.kind""", uid))
    seasons = Counter(map(_season_start, times))  # the best semester counts
    counts = {
        "regular": len(times), "activist_posts": posts, "activist": _activist_count(posts, len(times)), "first_in": first_in, "soul": soul, "team": team,
        "season": max(seasons.values(), default=0), "first50": grants.get("first50", 0),
        "creator_laugh": grants.get("creator_laugh", 0), "creator_found": grants.get("creator_found", 0), "bugs": grants.get("bugs", 0), "dmp": grants.get("dmp", 0), "referral": referral,
        "init26": grants.get("init26", 0), "init26f": grants.get("init26f", 0), "init26p": grants.get("init26p", 0), "anthem": grants.get("anthem", 0), "sunday": grants.get("sunday", 0),
        "supporter": grants.get("supporter", 0), "club_founder": grants.get("club_founder", 0),
        "forum": fchannel_streak.longest(con, uid), "critic": critic(con, uid) if CRITIC_ON else 0, "ideas": made.get("idea", 0), "coder": made.get("code", 0),
    }
    counts["streak"], counts["streak_now"] = _streak({_week(t) for t in times}, _busy(con, times[0]) if times else set(), _week(core.now()))
    return counts


def _busy(con, since: int) -> set[int]:
    """The weeks with a public event from `since`'s week on: only those can break a streak that started there."""
    return {_week(r[0]) for r in rows(con, """SELECT e.starts_at FROM events e JOIN orgs o ON o.id = e.org_id
        WHERE e.status = 'published' AND e.starts_at >= ? AND e.hidden_at IS NULL AND o.status != 'hidden'
        AND e.visibility = 'public' AND e.guest_host IS NULL""", _week(since) * 7 * 86400 - 3 * 86400 - TZ)}


def _runs(con, checks) -> dict[int, tuple[int, int]]:
    """(record, current weeks in a row) per person, from rows of (user, check-in time, the streak level they keep): one
    more read for everyone, the busy weeks. The record is the medal's: an earned level never goes away."""
    weeks: dict[int, set[int]] = {}
    kept: dict[int, int] = {}
    first = None
    for uid, at, level in checks:
        weeks.setdefault(uid, set()).add(_week(at))
        kept[uid] = level or 0
        first = at if first is None else min(first, at)
    if first is None:
        return {}
    busy, now, needs = _busy(con, first), _week(core.now()), next(a[2] for a in ACHIEVEMENTS if a[0] == "streak")
    out = {}
    for uid, w in weeks.items():
        best, run = _streak(w, busy, now)
        out[uid] = (max(best, needs[min(kept[uid], len(needs)) - 1] if kept[uid] else 0), run)
    return out


_CHECKS = """SELECT r.user_id, r.checked_in_at, a.level FROM registrations r JOIN events e ON e.id = r.event_id
    LEFT JOIN achievement_levels a ON a.user_id = r.user_id AND a.code = 'streak'"""


def streaks(con, uids: list[int]) -> dict[int, tuple[int, int]]:
    """(record, current weeks in a row) for a list of people (the Friends page): two reads for the whole list, never two a person."""
    checks: list = []
    for i in range(0, len(uids), 500):  # under SQLite's bound-parameter cap
        part = uids[i:i + 500]
        checks += rows(con, f"""{_CHECKS} WHERE r.user_id IN ({','.join('?' * len(part))}) AND r.checked_in_at IS NOT NULL
            AND e.status = 'published'""", *part)
    return _runs(con, checks)

# the other domains', imported last: they import this one too, and each needs the other's names only
# when a function runs
from . import core  # noqa: E402
from .medals_levels import (ADDS_UP, BADGE_OF, BADGES, CATALOG_HIDDEN, CHECKIN_CODES, CREATOR_ONLY, CREDITED, GRANTABLE,  # noqa: E402,F401
    ONE_BY_ONE, PRIVATE, QUIET, _RARITY, _came, _celebrate, _fold, _levels, _rarity, _uncame, achievements, brought, sync_levels)
from .medals_board import BOARD_TOP, BOARD_TTL, board, board_changed, medal_ranking  # noqa: E402,F401
