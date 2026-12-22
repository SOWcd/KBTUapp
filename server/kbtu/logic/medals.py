"""Achievements: check-ins counted, streaks, the activist's two bars, levels reached and celebrated, the catalog of
awards and badges, my achievements with their rarity (profiles.py is the map)."""
from __future__ import annotations

import calendar
import json
import sqlite3
import threading
import time
from collections import Counter

from ..db import maybe, tx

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
    return one(con, f"""SELECT COUNT(DISTINCT (posted_at + {TZ}) / 86400) FROM fchan_posts
        WHERE user_id = ? AND status = 'live' AND tg_msg > 0 AND posted_at <= ?""", uid, core.now() - 86400)[0]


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
    ("honor", "puzzle_piece_3d", (1,), False),
    ("sponsor", "blue_heart_3d", tuple(range(1, len(PATRON_THRESHOLDS) + 1)), False),  # profiles carry tiers only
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
        "supporter": grants.get("supporter", 0), "club_founder": grants.get("club_founder", 0), "honor": grants.get("honor", 0),
        "critic": critic(con, uid) if CRITIC_ON else 0, "ideas": made.get("idea", 0), "coder": made.get("code", 0),
    }
    counts["streak"], counts["streak_now"] = _streak({_week(t) for t in times}, _busy(con, times[0]) if times else set(), _week(core.now()))
    return counts


def _busy(con, since: int) -> set[int]:
    """The weeks with a public event from `since`'s week on: only those can break a streak that started there."""
    return {_week(r[0]) for r in rows(con, """SELECT starts_at FROM events WHERE status = 'published' AND starts_at >= ?
        AND visibility = 'public' AND guest_host IS NULL""", _week(since) * 7 * 86400 - 3 * 86400 - TZ)}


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


# ---------------------------------------------------------------- the streak board

BOARD_TOP = 50
BOARD_TTL = 180  # seconds a ranking is kept: a check-in moves it within three minutes
# who the board may show: a student who left "Show me in the leaderboard" on, not banned, not leaving
_BOARD_OK = "s.user_id IS NOT NULL AND u.banned_at IS NULL AND u.delete_at IS NULL AND u.show_board = 1"
_Order = list[tuple[int, int, int]]  # (user, run, record), the first place first
_board: tuple[float, _Order, dict[int, int]] | None = None  # built at, the order, each one's place
_board_lock = threading.Lock()


def board_changed() -> None:
    """This worker's ranking is counted again on the next read."""
    global _board
    with _board_lock:
        _board = None


def _places(order: _Order) -> dict[int, int]:
    """Equals (the same run and record) share a place: 1, 1, 3."""
    place: dict[int, int] = {}
    for i, (uid, run, best) in enumerate(order):
        place[uid] = place[order[i - 1][0]] if i and order[i - 1][1:] == (run, best) else i + 1
    return place


def _ranked(con) -> tuple[_Order, dict[int, int]]:
    """Everyone the board may show with a run alive, the longest first, then the longer record, equals by account age.
    One read of every check-in, kept BOARD_TTL for all viewers; one build at a time."""
    global _board
    with _board_lock:
        b = _board
        if b is None or time.monotonic() - b[0] > BOARD_TTL:
            runs = _runs(con, rows(con, f"""{_CHECKS} JOIN users u ON u.id = r.user_id JOIN students s ON s.user_id = u.id
                WHERE r.checked_in_at IS NOT NULL AND e.status = 'published' AND {_BOARD_OK}"""))
            order = [(uid, -run, -best) for run, best, uid in sorted((-run, -best, uid) for uid, (best, run) in runs.items() if run)]
            b = _board = (time.monotonic(), order, _places(order))
        return b[1], b[2]


def board(con, v) -> dict:
    """The app-wide streak board: the first BOARD_TOP and my own place. Who may be shown is read now, not kept: a person
    who hid, was banned or is leaving since the ranking was counted is never returned, on any worker; the ranking is
    counted again without them, and with me when I am missing from it with a run alive (the switch turned on, a
    check-in just now). Names and photos are today's. A block either way: the two are not on each other's board at all."""
    core.need_student(v)
    apart = {r[0] for r in rows(con, "SELECT blocked_id FROM blocks WHERE user_id = ? UNION SELECT user_id FROM blocks WHERE blocked_id = ?", v.id, v.id)}
    for again in (True, False):
        order, place = _ranked(con)
        if apart:
            order = [x for x in order if x[0] not in apart]
            place = _places(order)
        top = order[:BOARD_TOP]
        ids = [x[0] for x in top] + [v.id]
        shown = {p["id"]: p for p in rows(con, core.PERSON + f" WHERE u.id IN ({','.join('?' * len(ids))}) AND {_BOARD_OK}", *ids)}
        stale = any(x[0] not in shown for x in top) or (v.id in shown and v.id not in place and streaks(con, [v.id]).get(v.id, (0, 0))[1] > 0)
        if not again or not stale:
            break
        board_changed()
    return {"top": [{"person": core.person_ref(shown[uid]), "now": run, "best": best, "place": place[uid]} for uid, run, best in top if uid in shown],
            "me": {"place": place[v.id]} if v.id in shown and v.id in place else None, "total": len(order)}


def medal_ranking(con, v) -> list[dict]:
    """Rank by recorded earned levels of public medals, using the last included reach to break a tie."""
    core.need_student(v)
    # Honor is a one-level medal in Awards. Activist levels can identify anonymous writers.
    codes = [code for code, _, needs, _ in ACHIEVEMENTS if (len(needs) > 1 or code == "honor") and code != "activist"]
    # each one's sum first, then their row: joining people (and the sponsor consent) per level row was 4x slower
    ranked = rows(con, f"""SELECT {core.PERSON_COLS}, t.score FROM (
            SELECT l.user_id, SUM(l.level) AS score, MAX(l.reached_at) AS last FROM achievement_levels l
            WHERE l.level > 0 AND l.code IN ({','.join('?' * len(codes))})
              AND (l.code != 'sponsor' OR EXISTS (SELECT 1 FROM users u {donations.PUBLIC_JOIN} WHERE u.id = l.user_id AND {donations.PUBLIC_NAME}))
              AND (l.code NOT IN ({','.join('?' * len(CREDITED))}) OR {credits.NAMED_SQL.format(uid='l.user_id')})
            GROUP BY l.user_id) t
        JOIN users u ON u.id = t.user_id JOIN students s ON s.user_id = u.id
        WHERE {_BOARD_OK} AND s.manual = 0 AND NOT {core.staff_sql()}
          AND u.id NOT IN (SELECT blocked_id FROM blocks WHERE user_id = ? UNION SELECT user_id FROM blocks WHERE blocked_id = ?)
        ORDER BY t.score DESC, t.last, u.id LIMIT ?""", *codes, *CREDITED, v.id, v.id, BOARD_TOP)
    return [{"person": core.person_ref(r), "levels": r["score"]} for r in ranked]


def brought(con, uid: int) -> int:
    """Students my invite link brought: only those who finished the KBTU sign-in count (a Telegram account alone is free)."""
    return one(con, """SELECT COUNT(*) FROM users u JOIN students s ON s.user_id = u.id AND s.manual = 0
        WHERE u.referred_by = ?""", uid)[0]


def _levels(con, uid: int) -> dict[str, int]:
    c = _counts(con, uid)
    return {code: sum(1 for n in needs if c[code] >= n) for code, _, needs, _ in ACHIEVEMENTS if code != "sponsor"}


def _came(con, e: sqlite3.Row, uid: int, write) -> None:
    """A check-in and what follows it: the rating ask, and every achievement level it brings — to the one who came and to
    the friend who invited them ("Life of the party"): the date it was reached, the bot's message, the unlock moment."""
    inviter = one(con, "SELECT invited_by FROM registrations WHERE event_id = ? AND user_id = ?", e["id"], uid)["invited_by"]
    people = [p for p in dict.fromkeys((uid, inviter)) if p]
    before = {p: _levels(con, p) for p in people}
    write()
    _ask_rating(con, uid, e)
    for p in people:
        _celebrate(con, p, before[p])


def _uncame(con, eid: int, uid: int, write) -> None:
    """A check-in taken back (`write` takes it): each level falls by what this one check-in counted, to the one marked
    and to their inviter (a level earned from events since unpublished stays earned); a card not yet sent goes with its
    level (the outbox checks it), and so does the rating ask not yet sent. Only the levels counted from check-ins:
    Streak and Activist are never lowered, the rest aren't theirs."""
    inviter = one(con, "SELECT invited_by FROM registrations WHERE event_id = ? AND user_id = ?", eid, uid)["invited_by"]
    people = [p for p in dict.fromkeys((uid, inviter)) if p]
    before = {p: _levels(con, p) for p in people}
    write()
    con.execute("DELETE FROM bot_outbox WHERE user_id = ? AND kind = 'rate' AND ref = ? AND sent_at IS NULL", (uid, f"rate:{eid}"))
    for p in people:
        for code, level in _levels(con, p).items():
            if code in CHECKIN_CODES and level < before[p][code]:
                con.execute("UPDATE achievement_levels SET level = MAX(0, level - ?), seen = MIN(seen, MAX(0, level - ?)) WHERE user_id = ? AND code = ?",
                            (before[p][code] - level, before[p][code] - level, p, code))
        con.execute(f"DELETE FROM achievement_levels WHERE user_id = ? AND level = 0 AND code IN ({','.join('?' * len(CHECKIN_CODES))})", (p, *CHECKIN_CODES))


CHECKIN_CODES = ("regular", "first_in", "soul", "team", "season")  # the levels a check-in (mine, or my invitee's) counts toward


def _celebrate(con, uid: int, before: dict[str, int], after: int | None = None) -> None:
    """Every level above `before` gets its date, the bot's card (once; at `after`) and the app's unlock moment."""
    for code, level in _levels(con, uid).items():
        if level > before[code]:
            con.execute("""INSERT INTO achievement_levels (user_id, code, level, reached_at) VALUES (?, ?, ?, ?)
                ON CONFLICT (user_id, code) DO UPDATE SET level = excluded.level, reached_at = excluded.reached_at
                WHERE excluded.code NOT IN ('activist', 'streak') OR excluded.level > achievement_levels.level""", (uid, code, level, core.now()))
            if code not in PRIVATE and code not in QUIET:  # these unlocks are shown in the app only
                notify(con, uid, "achievement", f"ach:{code}:{level}", after=after)


def sync_levels(con) -> None:
    """Levels already reached, recorded once the achievements change (a new one, a new level): counts never stop at the
    top, so a level added later is reached by whoever already did it. At start, under the migration
    lock (db.init), only when the list differs from the last run. No bot message. A new achievement's levels get the
    app's unlock moment; new levels of one that was there already come quietly (else "Recruiter" going from 4 levels to
    9 is a burst of moments for what was done weeks ago): a stored level is a place in the list, so it moves to the level
    of the same need first."""
    now = {code: list(needs) for code, _, needs, _ in ACHIEVEMENTS}
    now["activist"] = [list(pair) for pair in zip(ACTIVIST_POSTS, ACTIVIST_EVENTS)]
    mark = json.dumps(list(now.items()))
    last, filled = (one(con, "SELECT value FROM meta WHERE key = ?", k) for k in ("achievements", "achievements_filled"))
    if last and last[0] == mark and filled and filled[0] == mark:
        return
    was = {code: needs for code, needs in json.loads(last[0])} if last else {}
    def to(code, level):
        if level <= 0:
            return 0
        old = was[code][level - 1]
        if code == "activist":
            posts, events = old if isinstance(old, list) else (old, ACTIVIST_EVENTS[level - 1])
            return sum(p <= posts and e <= events for p, e in now[code])
        return sum(need <= old for need in now[code])

    put = lambda key: con.execute("INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value", (key, mark))  # noqa: E731
    if not last or last[0] != mark:
        with tx(con):  # the re-tier moves stored levels once: done with its mark in one transaction, never twice
            for code in (was.keys() & now.keys()) - {"sponsor"}:
                if list(was[code]) != list(now[code]):
                    for r in rows(con, "SELECT user_id, level, seen FROM achievement_levels WHERE code = ?", code):
                        con.execute("UPDATE achievement_levels SET level = ?, seen = ? WHERE user_id = ? AND code = ?",
                                    (to(code, min(r["level"], len(was[code]))), to(code, min(r["seen"], len(was[code]))), r["user_id"], code))
            put("achievements")
    # Patron follows the ledger, including donors without a student row.
    if not filled or dict(json.loads(filled[0])).get("sponsor") != now["sponsor"]:
        with tx(con):
            for r in rows(con, "SELECT DISTINCT user_id FROM donations WHERE status = 'confirmed'"):
                donations.sync_medal(con, r[0], quiet=True)
    # the fill only raises levels (safe to repeat): ~300 students a commit, so one write lock isn't held over all of them
    # (3.2 s at 5k). Stopped midway, the next start finishes it, quietly (`was` is the new list by then).
    students = [r[0] for r in rows(con, "SELECT user_id FROM students")]
    for i in range(0, len(students), 300):
        with tx(con):
            for uid in students[i:i + 300]:
                have = dict(rows(con, "SELECT code, level FROM achievement_levels WHERE user_id = ?", uid))
                for code, level in _levels(con, uid).items():
                    if level > have.get(code, 0):
                        seen = level if code in was else 0
                        con.execute("""INSERT INTO achievement_levels (user_id, code, level, reached_at, seen) VALUES (?, ?, ?, ?, ?)
                            ON CONFLICT (user_id, code) DO UPDATE SET level = excluded.level, reached_at = excluded.reached_at, seen = MAX(seen, excluded.seen)""",
                                    (uid, code, level, core.now(), seen))
    put("achievements_filled")


# A badge with variants: one award on the profile and in the count, the medal of my variant; each variant
# is its own grant code underneath (levels, the bot's card, take-back stay per variant). The highest variant first.
BADGES = {"init26": ("init26p", "init26", "init26f")}  # performer, volunteer, guest (first-year)
BADGE_OF = {c: b for b, vs in BADGES.items() for c in vs}

GRANTABLE = ("bugs", "dmp", "creator_laugh", "creator_found", "init26", "init26f", "init26p", "supporter", "club_founder", "honor")  # the manual ones; "First 500" is given at verification
ADDS_UP = ("bugs", "dmp")  # one grant is +1, not "held": Bug hunter per bug, Attendance per meeting (a day, _grant)
CREATOR_ONLY = ("creator_laugh", "creator_found", "supporter", "honor")
QUIET = ("activist", "ideas", "coder", "streak")  # no bot card: the app's unlock moment only
CREDITED = ("ideas", "coder")  # counted from People of the app's lines: to others only with that list's yes (credits.named) or showcased
PRIVATE = ("supporter", "sponsor")  # who gave money: no bot card, no rarity, in no admin list but the creator's, on a profile only if showcased
ONE_BY_ONE = ("supporter", "club_founder", "honor")  # never by a card scan, a link, a shown QR or a check-in session: Fuel is for Stars, a founder names the club
# art being redone; delete the tuple to bring them back. Out of the catalogs only (Admin -> Awards' rows, the
# locked medal on a profile): a holder keeps it on the shelf, Admin's person page still gives both, Stars still give Fuel
CATALOG_HIDDEN = ("supporter", "club_founder", "honor", "sponsor")  # Honor is awarded from the person and shown once earned


def achievements(con, uid: int, *, own: bool = True) -> list[dict]:
    """Mine, each level with its rarity: the share of students who have reached it. Rarity comes from the levels everyone
    reached (achievement_levels: an earned level stays), one query; counting every student's check-ins for every
    profile view is thousands of queries once a few hundred students sign in."""
    mine = _counts(con, uid, with_activist=own)
    total, at_level, badges = _rarity(con)
    out = []
    reached = {r["code"]: r for r in rows(con, "SELECT code, level, reached_at FROM achievement_levels WHERE user_id = ?", uid)}
    # CREDITED to others: with People of the app's yes, or each medal I put on my showcase myself
    credited = own or credits.named(con, uid)
    shown = set((one(con, "SELECT showcase FROM users WHERE id = ?", uid) or [""])[0].split(","))
    for code, emoji, needs, secret in ACHIEVEMENTS:
        if code == "sponsor" and not own and (code not in reached or not donations.public(con, uid)):
            continue
        if code == "activist" and not own:
            # A public upgrade after the 24-hour wait could identify the writer of an anonymous post.
            continue
        have = lambda level: sum(n for (c, lv), n in at_level.items() if c == code and lv >= level) / total  # noqa: E731
        count = (reached[code]["level"] if code in reached else 0) if code == "sponsor" else mine[code]
        if code in CREDITED and not credited and code not in shown:
            count = 0  # to others as to anyone without it: a "no" to being named leaves nothing tying the lines to me
        level = sum(n <= count for n in needs)
        if code == "streak" and code in reached and reached[code]["level"] > level:
            # an earned flame stays: the live count drops when a past week's public event is published or unpublished
            level = min(reached[code]["level"], len(needs))
            count = max(count, needs[level - 1])
        item = {"code": code, "emoji": emoji, "secret": secret, "count": count, "level": level,
                "levels": [{"need": n, "reached": i < level, "rarity": have(i + 1)} for i, n in enumerate(needs)], "rarity": have(1),
                "at": reached[code]["reached_at"] if code in reached else None,
                **({"now": mine["streak_now"]} if code == "streak" else {})}
        if code in PRIVATE:
            item["at"] = None  # no payment timestamp on a medal (Fuel's grant is the Stars payment's second)
        if code == "activist":
            stored = reached.get(code)
            item["at"] = stored["reached_at"] if stored and stored["level"] == level else _unlock_activist(con, uid, stored["level"] if stored else 0, level)
            item["parts"] = {"posts": mine["activist_posts"], "events": mine["regular"]}
            for step, events in zip(item["levels"], ACTIVIST_EVENTS):
                step["events"] = events
        out.append(item)
    return _fold(out, badges)


_RARITY: list = [0.0, None]  # (until, what _rarity read): the same for every profile view, so read once a minute per worker


def _rarity(con) -> tuple[int, dict, dict]:
    """How many students reached each level, out of how many, and each badge's share (any of its variants). Global and
    slow to move: a minute stale is fine, and else it is a GROUP BY over every level on every profile view."""
    if _RARITY[0] > time.monotonic():
        return _RARITY[1]
    # out of students only: staff take no card and no "First 500", counted, they make it "95%"
    total = max(1, one(con, f"SELECT COUNT(*) FROM students s WHERE NOT {core.staff_sql()}")[0])
    at_level = {(r[0], r[1]): r[2] for r in rows(con, f"""SELECT l.code, l.level, COUNT(*) FROM achievement_levels l
        JOIN students s ON s.user_id = l.user_id WHERE NOT {core.staff_sql()} GROUP BY l.code, l.level""") if r[0] not in PRIVATE}
    badges = {b: one(con, f"""SELECT COUNT(DISTINCT l.user_id) FROM achievement_levels l JOIN students s ON s.user_id = l.user_id
        WHERE NOT {core.staff_sql()} AND l.code IN ({','.join('?' * len(vs))})""", *vs)[0] / total for b, vs in BADGES.items()}
    _RARITY[:] = [time.monotonic() + 60, (total, at_level, badges)]
    return _RARITY[1]


def _fold(out: list[dict], badges: dict[str, float]) -> list[dict]:
    """A badge's variants as one entry at the badge's place: mine is the highest I have (`variant`), its medal shown;
    `variants` all of them, held or not, for the detail view. How rare: students with any of them."""
    by = {a["code"]: a for a in out}
    for b, vs in BADGES.items():
        held = [by[c] for c in vs if by[c]["level"]]
        top = held[0] if held else by[vs[-1]]
        rarity = badges[b]
        by[b] = {**top, "code": b, "count": len(held), "level": 1 if held else 0, "rarity": rarity, "variant": held[0]["code"] if held else None,
                 "levels": [{"need": 1, "reached": bool(held), "rarity": rarity}], "at": min((a["at"] for a in held if a["at"]), default=None),
                 "variants": [{"code": c, "emoji": by[c]["emoji"], "have": bool(by[c]["level"]), "rarity": by[c]["rarity"]} for c in vs]}
    return [by[a["code"]] for a in out if a["code"] not in BADGE_OF or a["code"] in BADGES]

# the other domains', imported last: they import this one too, and each needs the other's names only
# when a function runs
from . import core, credits, donations  # noqa: E402
from .evextras import _ask_rating  # noqa: E402
from .seats import notify  # noqa: E402
