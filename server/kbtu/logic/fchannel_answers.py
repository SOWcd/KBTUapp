"""A quiet invitation to answer an unanswered question; off until the owner approves the templates.

Only public participation selects helpers. Never use an anonymous author's school, identity or a masked
commenter's history for matching. No new profile or text copy: the existing outbox holds a post id alone.
"""
from __future__ import annotations

import json

from .. import texts
from ..db import tx
from . import core, fchannel_hot, fchannel_plus
from .core import one

FLAG = "forum_answers"  # meta: exactly 'on', only after the owner's preview
KIND = "fch_answer"
WAIT, AGE, HISTORY = 4 * 3600, 2 * 86400, 30 * 86400
READERS, DAILY = 3, 6  # lifetime recipients per post; reservations across the whole forum in a rolling day
PLUS_WAIT, PLUS_READERS = 3 * 3600, 5

_QUESTION = f"""p.status = 'live' AND p.tg_msg > 0 AND p.sensitive = 0
    AND COALESCE(p.topic, '') NOT IN ('psych', 'sensitive')
    AND {fchannel_plus.NO_PRIVATE_REPLY}
    AND NOT EXISTS (SELECT 1 FROM fchan_guarantee g WHERE g.post_id = p.id AND g.finished_at IS NOT NULL) AND instr(p.body, '?') > 0
    AND EXISTS (SELECT 1 FROM meta m WHERE m.key = 'fchcopy:' || p.tg_msg)
    AND p.posted_at <= :old AND p.posted_at > :since AND COALESCE(p.help_until, :future) > :now
    AND p.comments = 0 AND NOT EXISTS (SELECT 1 FROM fchan_polls q WHERE q.post_id = p.id)
    AND NOT EXISTS (SELECT 1 FROM fchan_comments c WHERE c.post_id = p.id AND c.gone = 0)
    AND {fchannel_plus.NO_REPLY}"""
_READER = """u.n_forum_hot = 1 AND u.can_dm = 1 AND u.tg_id > 0 AND u.banned_at IS NULL
    AND u.delete_at IS NULL AND s.manual = 0 AND u.seen_at > :active AND (:author IS NULL OR u.id != :author)"""
# Public comments on question threads, grouped once per round. Anonymous app comments are never consulted.
_HISTORY = """WITH public_answers AS (
    SELECT c.user_id, c.post_id, c.at FROM fchan_comments c WHERE c.gone = 0 AND c.at > :history
    UNION ALL SELECT s.user_id, r.post_id, COALESCE(r.published_at, r.created_at) FROM fchan_replies r
        JOIN fchan_signed s ON s.reply_id = r.id AND s.anon = 0
        WHERE r.status = 'live' AND r.tg_msg > 0 AND COALESCE(r.published_at, r.created_at) > :history
    ) SELECT a.user_id, p.topic, MAX(a.at) AS recent FROM public_answers a
    JOIN fchan_posts p ON p.id = a.post_id AND p.status = 'live' AND p.tg_msg > 0
    WHERE (CASE WHEN :plus THEN p.sensitive = 0 AND COALESCE(p.topic, '') NOT IN ('psych', 'sensitive')
                ELSE instr(p.body, '?') > 0 END)
    GROUP BY a.user_id, p.topic"""
_PLUS_QUESTION = f"{fchannel_plus.UNANSWERED} AND p.posted_at <= :old AND p.posted_at > :deadline"


def enabled(con) -> bool:
    return one(con, "SELECT 1 FROM meta WHERE key = ? AND value = 'on'", FLAG) is not None


def set_enabled(con, on: bool) -> None:
    with tx(con):
        if on:
            con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, 'on')", (FLAG,))
        else:
            con.execute("DELETE FROM meta WHERE key = ?", (FLAG,))
            # Turning it back on must not resurrect invitations left over from an earlier trial.
            con.execute("""UPDATE bot_outbox SET error = 'disabled' WHERE kind = ? AND sent_at IS NULL AND error IS NULL
                AND json_extract(payload, '$.plus') IS NOT 1""", (KIND,))


def _times(t: int, plus: bool) -> dict:
    return {"now": t, "old": t - (PLUS_WAIT if plus else WAIT), "since": t - AGE, "future": t + 1,
            "active": t - fchannel_hot.ACTIVE, "history": t - HISTORY, "plus": plus, "deadline": t - fchannel_plus.WAIT}


def round_due(con, plus: bool = False) -> None:
    """Every five minutes, under the same write lock as the caps; no audience expansion if no helper matches."""
    t = core.now()
    with tx(con):
        if not (plus or enabled(con)) or core.night(t) or not core._once(con, KIND, str(t // 300)):
            return
        left = DAILY - one(con, "SELECT COUNT(*) FROM bot_outbox WHERE kind = ? AND send_after > ?", KIND, t - 86400)[0]
        if left <= 0:
            return
        times = _times(t, plus)
        question = _PLUS_QUESTION if plus else _QUESTION
        helpers = list(con.execute(_HISTORY, times))
        for p in con.execute(f"""SELECT p.id, p.anon, CASE WHEN p.anon = 0 THEN p.user_id END AS author, p.topic
            FROM fchan_posts p WHERE {question} ORDER BY p.posted_at, p.id""", times).fetchall():
            ref = f"fa:{p['id']}"
            kept = """(NOT :anonymous OR b.sent_at IS NOT NULL OR json_extract(b.payload, '$.notice_at') IS NOT NULL
                OR json_extract(b.payload, '$.public') = 1)"""
            hints = {"anonymous": p["anon"], "kind": KIND, "ref": ref}
            used = con.execute(f"SELECT COUNT(*) FROM bot_outbox b WHERE b.kind = :kind AND b.ref = :ref AND {kept}", hints).fetchone()[0]
            room = (PLUS_READERS if plus else READERS) - used
            if room <= 0:
                continue
            candidates = {r["id"] for r in con.execute(f"""SELECT u.id FROM users u JOIN students s ON s.user_id = u.id
                WHERE {_READER} AND NOT EXISTS (SELECT 1 FROM bot_outbox b WHERE b.user_id = u.id
                    AND {fchannel_hot.CAP_ROW} AND b.send_after > :day)
                AND NOT EXISTS (SELECT 1 FROM bot_outbox b WHERE b.user_id = u.id AND b.kind = :kind AND b.ref = :ref AND {kept})
                AND NOT EXISTS (SELECT 1 FROM fchan_hearts h WHERE h.user_id = u.id AND h.post_id = :pid)""",
                times | hints | {"author": p["author"], "day": t - 86400, "pid": p["id"]})}
            matched = sorted((h for h in helpers if h["topic"] == p["topic"] and h["user_id"] in candidates),
                             key=lambda h: (-h["recent"], h["user_id"]))[:min(room, left)]
            for h in matched:
                con.execute("""INSERT INTO bot_outbox (user_id, kind, ref, send_after, payload) VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT (user_id, kind, ref) DO UPDATE SET send_after = excluded.send_after, payload = excluded.payload, error = NULL""",
                    (h["user_id"], KIND, ref, t, '{"plus":true,"public":true}' if plus else '{"public":true}'))
            left -= len(matched)
            if not left:
                break


def render(con, m, plus: bool = False) -> tuple[str, str | None, str] | None:
    """Recheck at delivery and again at the Telegram send slot: off, answered or no longer eligible means silence."""
    payload = json.loads(m["payload"])
    trial = payload.get("plus") is True
    if not (plus if trial else enabled(con)):
        return None
    pid, t = int(m["ref"].split(":")[1]), core.now()
    times = _times(t, trial)  # each message by the rules it was queued under, whatever the round runs now
    question = _PLUS_QUESTION if trial else _QUESTION
    p = con.execute(f"""SELECT CASE WHEN p.anon = 0 THEN p.user_id END AS author FROM fchan_posts p
        WHERE p.id = :pid AND (:public OR p.anon = 0) AND {question}""",
        times | {"pid": pid, "public": bool(payload.get("public"))}).fetchone()
    if not p:
        return None
    u = con.execute(f"""SELECT 1 FROM users u JOIN students s ON s.user_id = u.id WHERE u.id = :uid
        AND u.tg_id = :tg AND {_READER} AND NOT EXISTS
        (SELECT 1 FROM fchan_hearts h WHERE h.user_id = u.id AND h.post_id = :pid)""",
        times | {"author": p["author"], "uid": m["user_id"], "tg": m["tg_id"], "pid": pid}).fetchone()
    return (*texts.bot_message(m["lang"], "fch_plus_answer" if trial else KIND), f"fp_{pid}") if u else None


def delivery_room(con, mid: int) -> bool:
    """Delayed queues must also respect the forum-wide daily ceiling when actually attempted."""
    return one(con, """SELECT COUNT(*) FROM bot_outbox WHERE kind = ? AND id != ?
        AND COALESCE(sent_at, json_extract(payload, '$.notice_at')) > ?""", KIND, mid, core.now() - 86400)[0] < DAILY
