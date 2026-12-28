"""Levels reached and celebrated, the award catalog, my achievements with their rarity (medals.py counts them)."""
from __future__ import annotations

import json
import sqlite3
import threading
import time

from ..db import tx

from .core import one, rows
from .medals import ACHIEVEMENTS, ACTIVIST_EVENTS, ACTIVIST_POSTS, _counts, _unlock_activist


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

GRANTABLE = ("bugs", "dmp", "creator_laugh", "creator_found", "init26", "init26f", "init26p", "supporter", "club_founder")  # the manual ones; "First 500" is given at verification
ADDS_UP = ("bugs", "dmp")  # one grant is +1, not "held": Bug hunter per bug, Attendance per meeting (a day, _grant)
CREATOR_ONLY = ("creator_laugh", "creator_found", "supporter")
QUIET = ("activist", "ideas", "coder", "streak", "forum")  # no bot card: the app's unlock moment only
CREDITED = ("ideas", "coder")  # counted from People of the app's lines: to others only with that list's yes (credits.named) or showcased
PRIVATE = ("supporter", "sponsor")  # who gave money: no bot card, no rarity, in no admin list but the creator's, on a profile only if showcased
ONE_BY_ONE = ("supporter", "club_founder")  # never by a card scan, a link, a shown QR or a check-in session: Fuel is for Stars, a founder names the club
# art being redone; delete the tuple to bring them back. Out of the catalogs only (Admin -> Awards' rows, the
# locked medal on a profile): a holder keeps it on the shelf, Admin's person page still gives both, Stars still give Fuel
CATALOG_HIDDEN = ("supporter", "club_founder", "sponsor")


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
        if code in PRIVATE and core.in_ios():
            continue  # a medal for money given: nowhere in the iPhone app (App Store 3.1.1)
        if code == "activist" and not own:
            # A public upgrade after the 24-hour wait could identify the writer of an anonymous post.
            continue
        if code == fchannel_streak.MEDAL and fchannel_streak.mode(con) != "medal":
            continue
        have = lambda level: sum(n for (c, lv), n in at_level.items() if c == code and lv >= level) / total  # noqa: E731
        count = (reached[code]["level"] if code in reached else 0) if code == "sponsor" else mine[code]
        if code in CREDITED and not credited and code not in shown:
            count = 0  # to others as to anyone without it: a "no" to being named leaves nothing tying the lines to me
        level = sum(n <= count for n in needs)
        if code in ("streak", fchannel_streak.MEDAL) and code in reached and reached[code]["level"] > level:
            # an earned flame stays: the live count drops when a past week's public event is published or unpublished, a post deleted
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
_RARITY_LOCK = threading.Lock()


def _rarity(con) -> tuple[int, dict, dict]:
    """How many students reached each level, out of how many, and each badge's share (any of its variants). Global and
    slow to move: a minute stale is fine, and else it is a GROUP BY over every level on every profile view."""
    with _RARITY_LOCK:  # one count at a time: the others wait for its answer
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
from . import core, credits, donations, fchannel_streak  # noqa: E402
from .evextras import _ask_rating  # noqa: E402
from .seats import notify  # noqa: E402
