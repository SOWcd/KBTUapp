"""The assistant's day (logic/assistant.py): each student's 100 AI uses and the server's 1000 (questions and event
fills together), reserved before a model is asked, and a per-worker cap in memory for a client's bursts."""
from __future__ import annotations

import json
import logging
import sqlite3
from contextlib import suppress
from threading import Lock

from ..db import maybe
from .core import ApiError, Viewer, now, one

A_DAY = 100
GLOBAL_A_DAY = 1000       # all students and event fills together, per UTC day; keys may be billed
_SPEND_LOCK = Lock()
log = logging.getLogger("kbtu.assistant")
_HITS: dict[tuple, list[int]] = {}


def _burst(key: tuple, most: int, window: int) -> bool:
    """A per-worker cap in memory (nothing stored): at most `most` in `window` seconds for this key."""
    if len(_HITS) > 10000:
        _HITS.clear()  # ponytail: forgets everyone at once; a worker this busy wants a real limiter
    t = now()
    h = [x for x in _HITS.get(key, ()) if x > t - window]
    ok = len(h) < most
    _HITS[key] = h + [t] if ok else h
    return ok


def _spend(con, v: Viewer) -> None:
    """One of the day's AI uses (the questions and the event fills together), counted before the model is asked."""
    def allowance(t: int) -> int:
        day = t // 86400
        if one(con, "SELECT COUNT(*) FROM assist_uses WHERE user_id = ? AND at > ?", v.id, t - 86400)[0] >= A_DAY:
            raise ApiError("rate_limited", "assistant")
        row = one(con, "SELECT value FROM meta WHERE key = 'assist_calls'")
        try:
            use = json.loads(row[0]) if row else {"day": day, "n": 0}
        except (ValueError, TypeError, RecursionError):
            use = None
        if isinstance(use, dict) and type(use.get("day")) is int and type(use.get("n")) is int \
                and 0 <= use["day"] <= day and use["n"] >= 0:
            n = use["n"] if use["day"] == day else 0
        else:
            # Repair an unusable counter from today's surviving reservations.
            log.warning("assistant quota counter malformed")
            n = one(con, "SELECT COUNT(*) FROM assist_uses WHERE at >= ?", day * 86400)[0]
        if n >= GLOBAL_A_DAY:
            raise ApiError("rate_limited", "assistant")
        return n

    def reserve() -> bool:
        t = now()
        n = allowance(t)
        con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('assist_calls', ?)",
                    (json.dumps({"day": t // 86400, "n": n + 1}),))
        con.execute("INSERT INTO assist_uses (user_id, at) VALUES (?, ?)", (v.id, t))
        return True

    try:
        if maybe(con, reserve):  # a short wait; both allowances are reserved atomically across workers
            return
    except sqlite3.Error:
        if con.in_transaction:  # a failed COMMIT may leave the transaction open
            with suppress(sqlite3.Error):
                con.rollback()
    log.warning("assistant quota reservation not saved")
    with suppress(sqlite3.Error):
        allowance(now())  # a busy writer can still leave the caps readable in WAL
    # Keep short database stalls from stopping KRI while bounding unreserved, potentially billed calls.
    with _SPEND_LOCK:
        if not _burst(("quota",), 10, 86400):
            raise ApiError("rate_limited", "assistant")
