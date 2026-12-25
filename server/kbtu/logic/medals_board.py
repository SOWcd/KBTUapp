"""The streak board and the medal ranking (medals.py holds the streaks they rank)."""
from __future__ import annotations

import threading
import time

from .core import rows
from .medals import ACHIEVEMENTS, _CHECKS, _runs, streaks
from .medals_levels import CREDITED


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
    codes = [code for code, _, needs, _ in ACHIEVEMENTS if (len(needs) > 1 or code == "honor") and code != "activist"
             and not (code == "sponsor" and core.in_ios())]  # money given counts nowhere in the iPhone app (App Store 3.1.1)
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

# the other domains', imported last: they import this one too, and each needs the other's names only
# when a function runs
from . import core, credits, donations  # noqa: E402
