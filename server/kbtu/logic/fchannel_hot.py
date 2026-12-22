"""Forum activity notices (fchannel.py is the map), their own switch (nForumHot), at most one of them a person a day:
- fch_hot: a live post with HOT_PEOPLE distinct commenters (its author left out) in the last hour goes to verified
  students seen in the last ACTIVE seconds who neither wrote, commented nor reacted on it. Never to its author.
- fch_reactions: a post's author hears its reaction total (app and channel) at 5, then each time it doubles.
Templates and a count only: never the post's words, its author or who reacted."""
from __future__ import annotations

import json

from .. import texts
from ..db import tx
from .core import one, rows

HOT_PEOPLE = 3        # prod, Nov 9-Dec 9: 13 of 125 posts reached it within some hour (2: 51, 4: 3)
ACTIVE = 3 * 86400
REACTIONS_FIRST = 5   # prod: 29 of 125 posts reached 5 in the same 30 days
KINDS = ("fch_hot", "fch_reactions", "penpal_invite", "fch_answer")  # invitations to answer share the daily allowance
# a person had one of these in the last day (the postman's take moves send_after to the send)
_CAPPED = f"EXISTS (SELECT 1 FROM bot_outbox b WHERE b.user_id = u.id AND b.kind IN {KINDS} AND b.send_after > ?)"
_TOTAL = """(SELECT COUNT(*) FROM fchan_hearts h WHERE h.post_id = p.id)
    + COALESCE((SELECT SUM(value) FROM json_each(p.reactions)), 0)"""
_READER = "u.n_forum_hot = 1 AND u.can_dm = 1 AND u.banned_at IS NULL AND u.tg_id > 0"
# p is hot: HOT_PEOPLE others commented or replied within the hour (params: since, since, HOT_PEOPLE)
_HOT = """(SELECT COUNT(DISTINCT w) FROM
    (SELECT c.user_id AS w FROM fchan_comments c WHERE c.post_id = p.id AND c.gone = 0 AND c.at > ?
     UNION SELECT s.user_id FROM fchan_replies r JOIN fchan_signed s ON s.reply_id = r.id
     WHERE r.post_id = p.id AND r.status = 'live' AND r.created_at > ?) WHERE w != p.user_id) >= ?"""
# u missed p: neither commented, reacted nor replied on it
_MISSED = """NOT EXISTS (SELECT 1 FROM fchan_comments c WHERE c.post_id = p.id AND c.user_id = u.id)
    AND NOT EXISTS (SELECT 1 FROM fchan_hearts h WHERE h.post_id = p.id AND h.user_id = u.id)
    AND NOT EXISTS (SELECT 1 FROM fchan_replies r JOIN fchan_signed g ON g.reply_id = r.id WHERE r.post_id = p.id AND g.user_id = u.id)"""


def hot_round(con) -> None:
    """The bot's round (chores), every 5 minutes: queue both notices; none at night (a held one is stale by morning)."""
    with tx(con):  # the round's mark and its rows commit together
        if not core.night(core.now()) and core._once(con, "fch_hot", str(core.now() // 300)):
            _queue(con, core.now())


def _queue(con, t: int) -> None:
    # only posts someone commented or replied on within the hour can be hot: never a walk of every live post
    hot = rows(con, f"""SELECT p.id FROM (SELECT post_id FROM fchan_comments WHERE at > ? UNION SELECT post_id FROM fchan_replies
        WHERE created_at > ?) x CROSS JOIN fchan_posts p ON p.id = x.post_id WHERE p.status = 'live' AND p.tg_msg > 0 AND {_HOT}""",
               t - 3600, t - 3600, t - 3600, t - 3600, HOT_PEOPLE)
    for p in hot:
        con.execute(f"""INSERT OR IGNORE INTO bot_outbox (user_id, kind, ref, send_after)
            SELECT u.id, 'fch_hot', 'fh:' || p.id, ? FROM fchan_posts p, users u JOIN students s ON s.user_id = u.id
            WHERE p.id = ? AND u.id != p.user_id AND s.manual = 0 AND u.seen_at > ? AND {_READER} AND NOT {_CAPPED} AND {_MISSED}""",
                    (t, p["id"], t - ACTIVE, t - 86400))
    # the author's reactions: at REACTIONS_FIRST, then at twice the total last told (the count the sent notice showed;
    # an unsent row just waits); one author, one notice a round (the cap above was read before any of them)
    told_now = set()
    for r in rows(con, f"""SELECT p.id, p.user_id, {_TOTAL} AS n,
            COALESCE(CASE WHEN b.sent_at IS NOT NULL THEN json_extract(b.payload, '$.shown') END, json_extract(b.payload, '$.n'), 0) AS told
            FROM fchan_posts p INDEXED BY fchan_posts_live_posted JOIN users u ON u.id = p.user_id
            LEFT JOIN bot_outbox b ON b.user_id = p.user_id AND b.kind = 'fch_reactions' AND b.ref = 'fr:' || p.id
            WHERE p.status = 'live' AND p.tg_msg > 0 AND p.posted_at > ? AND {_READER} AND NOT {_CAPPED}""", t - 7 * 86400, t - 86400):
        if r["n"] >= max(REACTIONS_FIRST, 2 * r["told"]) and r["user_id"] not in told_now:
            told_now.add(r["user_id"])
            con.execute("""INSERT INTO bot_outbox (user_id, kind, ref, payload, send_after) VALUES (?, 'fch_reactions', ?, ?, ?)
                ON CONFLICT (user_id, kind, ref) DO UPDATE SET payload = excluded.payload, send_after = excluded.send_after,
                sent_at = NULL, error = NULL""", (r["user_id"], f"fr:{r['id']}", json.dumps({"n": r["n"]}), t))


def hot_render(con, m) -> tuple[str, str | None, str] | None:
    """outbox._render: the post still live (the author's own, for reactions), the total as it is now (kept as 'shown':
    the next milestone doubles what the author was told); a hot post still hot and still missed by its reader."""
    pid, t = int(m["ref"].split(":")[1]), core.now()
    if m["kind"] == "fch_hot":
        p = one(con, f"""SELECT p.id FROM fchan_posts p, users u WHERE p.id = ? AND u.id = ? AND p.status = 'live' AND p.tg_msg > 0
            AND {_HOT} AND {_MISSED}""", pid, m["user_id"], t - 3600, t - 3600, HOT_PEOPLE)
        return (*texts.bot_message(m["lang"], "fch_hot"), f"fp_{pid}") if p else None
    p = one(con, f"SELECT {_TOTAL} AS n FROM fchan_posts p WHERE p.id = ? AND p.user_id = ? AND p.status = 'live' AND p.tg_msg > 0",
            pid, m["user_id"])
    if not p:
        return None
    con.execute("UPDATE bot_outbox SET payload = json_set(payload, '$.shown', ?) WHERE id = ?", (p["n"], m["id"]))
    return (*texts.bot_message(m["lang"], "fch_reactions", n=p["n"]), f"fp_{pid}")


from . import core  # noqa: E402
