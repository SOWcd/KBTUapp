"""A quiet invitation to answer an unanswered question; off until the owner approves the templates.

Only public participation selects helpers. Never use an anonymous author's school, identity or a masked
commenter's history for matching; an anonymous question's author is a reader as any other (no u.id check). No new profile or text copy: the existing outbox holds a post id alone.
"""
from __future__ import annotations

import json

from .. import texts
from ..db import tx
from . import core, fchannel_asks, fchannel_hot, fchannel_plus
from .core import one

FLAG = "forum_answers"  # meta: exactly 'on', only after the owner's preview
KIND = "fch_answer"
WAIT, AGE, HISTORY = 2 * 3600, 2 * 86400, 30 * 86400
READERS, DAILY = 3, 6  # lifetime recipients per post; reservations across the whole forum in a rolling day
PLUS_WAIT, PLUS_READERS = 3 * 3600, 5

_QUESTION = f"""{fchannel_asks.RULE}
    AND EXISTS (SELECT 1 FROM meta m WHERE m.key = 'fchcopy:' || p.tg_msg)
    AND p.posted_at <= :old AND p.posted_at > :since"""
_READER = """u.n_forum_hot = 1 AND u.can_dm = 1 AND u.tg_id > 0 AND u.banned_at IS NULL
    AND u.delete_at IS NULL AND s.manual = 0 AND u.seen_at > :active AND u.id IS NOT :author
    AND (:author IS NULL OR NOT EXISTS (SELECT 1 FROM blocks b WHERE b.user_id = u.id AND b.blocked_id = :author
        OR b.user_id = :author AND b.blocked_id = u.id))"""
# Public comments on question threads, grouped once per round. Anonymous app comments are never consulted.
_HISTORY = """WITH public_answers AS (
    SELECT c.user_id, c.post_id, c.at FROM fchan_comments c WHERE c.gone = 0 AND c.at > :history
    UNION ALL SELECT s.user_id, r.post_id, r.created_at FROM fchan_replies r
        JOIN fchan_signed s ON s.reply_id = r.id AND s.anon = 0 AND s.org_id IS NULL
        WHERE r.status = 'live' AND r.tg_msg > 0 AND r.created_at > :history
    ) SELECT a.user_id, p.topic, p.tag, MAX(a.at) AS recent FROM public_answers a
    JOIN fchan_posts p ON p.id = a.post_id AND p.status = 'live' AND p.tg_msg > 0
    WHERE (CASE WHEN :plus THEN p.sensitive = 0 AND COALESCE(p.topic, '') NOT IN ('psych', 'sensitive')
                ELSE forum_asks(p.body) END)
    GROUP BY a.user_id, p.topic, p.tag"""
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
    fchannel_asks.prepare(con)
    with tx(con):
        if not (plus or enabled(con)) or core.night(t) or not core._once(con, KIND, str(t // 300)):
            return
        left = DAILY - one(con, f"SELECT COUNT(*) FROM bot_outbox b WHERE kind = ? AND send_after > ? AND {fchannel_hot._LIVE}", KIND, t - 86400)[0]
        if left <= 0:
            return
        times = _times(t, plus)
        question = _PLUS_QUESTION if plus else _QUESTION
        helpers = list(con.execute(_HISTORY, times))
        for p in con.execute(f"SELECT p.id, CASE WHEN p.anon = 0 AND p.org_id IS NULL THEN p.user_id END AS author, p.topic, p.tag FROM fchan_posts p WHERE {question} ORDER BY p.posted_at, p.id", times).fetchall():
            ref = f"fa:{p['id']}"
            room = (PLUS_READERS if plus else READERS) - one(con, f"SELECT COUNT(*) FROM bot_outbox b WHERE kind = ? AND ref = ? AND {fchannel_hot._LIVE}", KIND, ref)[0]
            if room <= 0:
                continue
            candidates = {r["id"] for r in con.execute(f"""SELECT u.id FROM users u JOIN students s ON s.user_id = u.id
                WHERE {_READER} AND NOT EXISTS (SELECT 1 FROM bot_outbox b WHERE b.user_id = u.id
                    AND {fchannel_hot.SPENDS} AND b.send_after > :day)
                AND NOT EXISTS (SELECT 1 FROM bot_outbox b WHERE b.user_id = u.id AND b.kind = :kind AND b.ref = :ref)
                AND NOT EXISTS (SELECT 1 FROM fchan_hearts h WHERE h.user_id = u.id AND h.post_id = :pid)""",
                times | {"author": p["author"], "day": t - 86400, "kind": KIND, "ref": ref, "pid": p["id"]})}
            matched = sorted((h for h in helpers if (h["tag"] == p["tag"] if p["tag"] and not plus else h["topic"] == p["topic"]) and h["user_id"] in candidates),
                             key=lambda h: (-h["recent"], h["user_id"]))
            matched = list(dict.fromkeys(h["user_id"] for h in matched))[:min(room, left)]
            for uid in matched:
                con.execute("INSERT OR IGNORE INTO bot_outbox (user_id, kind, ref, send_after, payload) VALUES (?, ?, ?, ?, ?)",
                            (uid, KIND, ref, t, '{"plus":true}' if plus else "{}"))
            left -= len(matched)
            if not left:
                break


def render(con, m, plus: bool = False) -> tuple[str, str | None, str] | None:
    """Recheck at delivery and again at the Telegram send slot: off, answered or no longer eligible means silence."""
    fchannel_asks.prepare(con)
    trial = json.loads(m["payload"]).get("plus") is True
    if not (plus if trial else enabled(con)):
        return None
    pid, t = int(m["ref"].split(":")[1]), core.now()
    times = _times(t, trial)  # each message by the rules it was queued under, whatever the round runs now
    question = _PLUS_QUESTION if trial else _QUESTION
    p = con.execute(f"SELECT CASE WHEN p.anon = 0 AND p.org_id IS NULL THEN p.user_id END AS author, p.tag, p.topic, {fchannel_asks.COMMENTS} AS comments FROM fchan_posts p WHERE p.id = :pid AND {question}", times | {"pid": pid}).fetchone()
    if not p:
        return None
    u = con.execute(f"""SELECT 1 FROM users u JOIN students s ON s.user_id = u.id WHERE u.id = :uid
        AND u.tg_id = :tg AND {_READER} AND NOT EXISTS
        (SELECT 1 FROM fchan_hearts h WHERE h.user_id = u.id AND h.post_id = :pid)""",
        times | {"author": p["author"], "uid": m["user_id"], "tg": m["tg_id"], "pid": pid}).fetchone()
    key = "fch_plus_answer" if trial else f"{KIND}_more" if p["comments"] else KIND
    topics = texts.pick(texts.FCH_TOPICS, m["lang"])
    topic = topics.get(p["tag"] or ("study" if (p["topic"] or "").startswith("sj:") else None), topics[None])
    return (*texts.bot_message(m["lang"], key, topic=topic), f"fp_{pid}") if u else None


def delivery_room(con, mid: int) -> bool:
    """Delayed queues must also respect the forum-wide daily ceiling when actually attempted."""
    return one(con, f"""SELECT COUNT(*) FROM bot_outbox b WHERE kind = ? AND id != ? AND {fchannel_hot._LIVE}
        AND COALESCE(sent_at, json_extract(payload, '$.notice_at')) > ?""", KIND, mid, core.now() - 86400)[0] < DAILY
