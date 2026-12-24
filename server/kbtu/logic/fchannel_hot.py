"""Forum activity notices (fchannel.py is the map), their own switch (nForumHot), at most one of them a person a day:
- fch_hot: a post with HOT_PEOPLE distinct visible voices in the last hour goes to active verified students
  who missed it. The signed author's participation is public. A mask counts as its own voice.
- fch_reactions: at 5 reactions and then each doubling, the signed author hears the total. For an anonymous
  post, one eligible reader gets the community template, chosen independently of the author.
Templates and a count only: never the post's words, its author or who reacted.

GROW (the server's FORUM_GROW, off until the owner's yes) replaces fch_hot's readers:
- a post counts only under FRESH old; readers are picked without looking at who wrote, commented or reacted on it
  (comparing who got a notice must not tell who took part), so its author and commenters may get it too;
- active students (seen in ACTIVE) get at most 2 a week if they commented or replied in the 30 days before the
  freshest 12 h (so joining this thread changes nothing), else 1; the shared one-a-day cap and quiet hours stay;
- win-back: absent students get one try at day 7-10 and one at day 21-24 of an absence, only with a hot post; a
  return starts over, after the two nothing until they come back by themselves;
- two or more hot posts in one round: an active reader gets one fch_hot_digest (into the Forum) instead of a single;
- a fixed random 10% of students (forum_notice_state.control) gets none of HELD; `admin stats-hot` compares the arms."""
from __future__ import annotations

import json
import secrets

from .. import texts
from ..db import tx
from .core import one, rows

HOT_PEOPLE = 3        # prod, Nov 9-Dec 9: 13 of 125 posts reached it within some hour (2: 51, 4: 3)
ACTIVE = 3 * 86400
REACTIONS_FIRST = 5   # prod: 29 of 125 posts reached 5 in the same 30 days
GROW = False  # FORUM_GROW (app.py)
FRESH = 12 * 3600
WEEK = 7 * 86400
REGULAR = 30 * 86400
WINBACK = ((1, 7, 10), (2, 21, 24))  # (stage bit, from day, to day) of an absence
HELD = ("fch_hot", "fch_reactions", "fch_comments", "forum_week")  # the holdout gets none of these
KINDS = ("fch_hot", "fch_reactions", "penpal_invite", "fch_answer")  # invitations to answer share the daily allowance
# Old notices about anonymous posts used ownership or mask identity to choose recipients.
_COMMUNITY = "json_extract(b.payload, '$.community') = 1"
CAP_ROW = f"""b.kind IN {KINDS} AND (b.kind = 'penpal_invite' OR {_COMMUNITY}
    OR json_extract(b.payload, '$.public') = 1 OR EXISTS (
        SELECT 1 FROM fchan_posts p WHERE p.id = CAST(substr(b.ref, 4) AS INTEGER) AND p.anon = 0))"""
# Grow keeps its existing exception for signed reaction notices. Community milestones spend the same slot as hot posts.
GROW_CAP_ROW = f"{CAP_ROW} AND (b.kind != 'fch_reactions' OR {_COMMUNITY})"
_CAPPED = f"EXISTS (SELECT 1 FROM bot_outbox b WHERE b.user_id = u.id AND {CAP_ROW} AND b.send_after > ?)"
_GROW_CAPPED = f"EXISTS (SELECT 1 FROM bot_outbox b WHERE b.user_id = u.id AND ({GROW_CAP_ROW}) AND b.send_after > ?)"
_LIVE = "(b.sent_at IS NOT NULL OR b.error IS NULL)"  # a row that went or may still go: a dropped one spends nothing
_TOTAL = """(SELECT COUNT(*) FROM fchan_hearts h WHERE h.post_id = p.id)
    + COALESCE((SELECT SUM(value) FROM json_each(p.reactions)), 0)"""
_READER = "u.n_forum_hot = 1 AND u.can_dm = 1 AND u.banned_at IS NULL AND u.tg_id > 0"
# The integer IDs of public commenters and the text keys of masks occupy separate namespaces.
_HOT = """(SELECT COUNT(*) FROM (
    SELECT c.user_id FROM fchan_comments c WHERE c.post_id = p.id AND c.gone = 0 AND c.at > :hour
        AND (p.anon = 1 OR c.user_id != p.user_id)
    UNION SELECT CASE WHEN s.reply_id IS NULL THEN 'post-mask'
        WHEN s.anon = 1 THEN 'm:' || s.nick_a || ':' || s.nick_n ELSE s.user_id END
    FROM fchan_replies r LEFT JOIN fchan_signed s ON s.reply_id = r.id
    WHERE r.post_id = p.id AND r.status = 'live' AND (r.tg_msg > 0 OR p.anon = 0 AND s.anon = 0)
        AND (CASE WHEN p.anon = 0 AND s.anon = 0 THEN r.created_at
            ELSE COALESCE(r.published_at, CASE WHEN s.anon = 0 THEN r.created_at END) END) > :hour
        AND (p.anon = 1 OR s.anon = 1 OR s.user_id != p.user_id))) >= :people"""
_RECENT = """(SELECT post_id FROM fchan_comments WHERE at > :hour
    UNION SELECT post_id FROM fchan_replies WHERE created_at > :hour
    UNION SELECT post_id FROM fchan_replies WHERE published_at > :hour)"""
# u missed p: neither commented, reacted nor replied on it
_MISSED = """(p.anon = 1 OR u.id != p.user_id)
    AND NOT EXISTS (SELECT 1 FROM fchan_comments c WHERE c.post_id = p.id AND c.user_id = u.id AND (p.anon = 0 OR c.gone = 0))
    AND NOT EXISTS (SELECT 1 FROM fchan_hearts h WHERE h.post_id = p.id AND h.user_id = u.id)
    AND NOT EXISTS (SELECT 1 FROM fchan_replies r JOIN fchan_signed g ON g.reply_id = r.id
        WHERE r.post_id = p.id AND g.anon = 0 AND g.user_id = u.id
          AND (p.anon = 0 OR r.status = 'live' AND r.tg_msg > 0))"""


def hot_round(con) -> None:
    """The bot's round (chores), every 5 minutes: queue both notices; none at night (a held one is stale by morning)."""
    with tx(con):  # the round's mark and its rows commit together
        if GROW:
            enroll(con)  # every round, nights too: a new student has an arm before any notice reaches them
        if not core.night(core.now()) and core._once(con, "fch_hot", str(core.now() // 300)):
            _queue(con, core.now())


def enroll(con) -> None:
    """Each verified student's fixed arm, drawn once, whatever their activity or switches (1 in 10: no forum notices)."""
    for (uid,) in rows(con, """SELECT s.user_id FROM students s LEFT JOIN forum_notice_state n ON n.user_id = s.user_id
            WHERE s.manual = 0 AND n.user_id IS NULL"""):
        con.execute("INSERT INTO forum_notice_state (user_id, control) VALUES (?, ?)", (uid, int(secrets.randbelow(10) == 0)))


def held(con, uid: int) -> bool:
    return GROW and bool(one(con, "SELECT 1 FROM forum_notice_state WHERE user_id = ? AND control = 1", uid))


def _fresh_hot(con, t: int, ids: list[int] | None = None, *, legacy: bool = False) -> list[int]:
    """Live posts under FRESH old that are hot now, newest first (only posts commented on within the hour can be)."""
    only = " AND p.id IN (SELECT value FROM json_each(:ids))" if ids is not None else ""
    return [r[0] for r in con.execute(f"""SELECT p.id FROM {_RECENT} x CROSS JOIN fchan_posts p ON p.id = x.post_id
        WHERE p.status = 'live' AND p.tg_msg > 0 AND p.posted_at > :fresh AND (NOT :legacy OR p.anon = 0) AND {_HOT}{only}
        ORDER BY p.posted_at DESC, p.id DESC""",
        {"hour": t - 3600, "fresh": t - FRESH, "people": HOT_PEOPLE, "ids": json.dumps(ids), "legacy": legacy})]


# u is a regular: commented or replied in the REGULAR days before the freshest FRESH hours (params: from, to, from, to)
_REGULAR = """(EXISTS (SELECT 1 FROM fchan_comments c WHERE c.user_id = u.id AND c.gone = 0 AND c.at > ? AND c.at <= ?)
    OR EXISTS (SELECT 1 FROM fchan_signed g JOIN fchan_replies r ON r.id = g.reply_id WHERE g.user_id = u.id AND g.anon = 0
        AND r.status = 'live' AND r.tg_msg > 0 AND COALESCE(r.published_at, r.created_at) > ?
        AND COALESCE(r.published_at, r.created_at) <= ?))"""


def _stage(seen: int, t: int) -> int:
    days = (t - seen) / 86400
    return next((bit for bit, lo, hi in WINBACK if lo <= days < hi), 0)


def _grow(con, t: int) -> None:
    from . import stats
    hot = _fresh_hot(con, t)
    if not hot:
        return
    told = {}  # each reader's posts of the week, read once a round
    for r in rows(con, f"SELECT user_id, ref, payload FROM bot_outbox b WHERE kind = 'fch_hot' AND send_after > ? AND {_LIVE} AND {CAP_ROW}", t - WEEK):
        told.setdefault(r["user_id"], set()).update(json.loads(r["payload"] or "{}").get("posts", [int(r["ref"].split(":")[1])]))
    reg = (t - FRESH - REGULAR, t - FRESH) * 2
    for u in rows(con, f"""SELECT u.id, u.seen_at, u.seen_at > ? AS active, {_REGULAR} AS regular, n.winback_seen, n.winback_steps,
            (SELECT COUNT(*) FROM bot_outbox b WHERE b.user_id = u.id AND b.kind = 'fch_hot' AND b.send_after > ?
                AND {_LIVE} AND {CAP_ROW}) AS weekly
            FROM users u JOIN students s ON s.user_id = u.id JOIN forum_notice_state n ON n.user_id = u.id
            WHERE s.manual = 0 AND n.control = 0 AND {_READER} AND NOT {_GROW_CAPPED}
            AND (u.seen_at > ? OR u.seen_at BETWEEN ? AND ?)""",
            t - ACTIVE, *reg, t - WEEK, t - 86400, t - ACTIVE, t - WINBACK[-1][2] * 86400, t - WINBACK[0][1] * 86400):
        posts = [p for p in hot if p not in told.get(u["id"], ())]
        if not posts:
            continue
        if u["active"]:
            if u["weekly"] >= (2 if u["regular"] else 1):
                continue
            data = {"cohort": "active", "posts": posts[:3] if len(posts) >= 2 else posts[:1], "public": True}
        else:
            step = _stage(u["seen_at"], t)
            if not step or u["winback_seen"] == u["seen_at"] and u["winback_steps"] & step:
                continue
            data = {"cohort": "winback", "posts": posts[:1], "seen": u["seen_at"], "step": step, "public": True}
        if con.execute("""INSERT INTO bot_outbox (user_id, kind, ref, payload, send_after) VALUES (?, 'fch_hot', ?, ?, ?)
                       ON CONFLICT (user_id, kind, ref) DO UPDATE SET send_after = excluded.send_after, payload = excluded.payload, error = NULL
                       WHERE bot_outbox.sent_at IS NULL AND json_extract(bot_outbox.payload, '$.notice_at') IS NULL
                           AND json_extract(bot_outbox.payload, '$.public') IS NOT 1 AND EXISTS (
                               SELECT 1 FROM fchan_posts p WHERE p.id = CAST(substr(excluded.ref, 4) AS INTEGER) AND p.anon = 1)""",
                       (u["id"], f"fh:{posts[0]}", json.dumps(data), t)).rowcount:
            if not u["active"]:  # a stage is spent once queued, sent or not
                con.execute("""UPDATE forum_notice_state SET winback_steps = (CASE WHEN winback_seen = ? THEN winback_steps ELSE 0 END) | ?,
                    winback_seen = ? WHERE user_id = ?""", (u["seen_at"], data["step"], u["seen_at"], u["id"]))
            stats.bump(con, f"hot.{data['cohort']}.queued")


def _grow_render(con, m, pid: int, t: int):
    """Still hot and fresh (the holdout: outbox_render.forum); a win-back's reader still away in the same stage."""
    data = json.loads(m["payload"] or "{}")
    posts = data.get("posts", [pid])
    u = one(con, f"SELECT seen_at FROM users u WHERE u.id = ? AND {_READER}", m["user_id"])
    posts = _fresh_hot(con, t, posts, legacy=not data.get("public"))  # a digest goes on with those still hot
    if not u or not posts:
        return None
    pid = posts[0]
    if data.get("cohort") == "winback":
        if u["seen_at"] != data.get("seen") or _stage(u["seen_at"], t) != data.get("step"):
            return None
        return (*texts.bot_message(m["lang"], "fch_hot"), f"fh_{pid}_w")
    if u["seen_at"] <= t - ACTIVE:
        return None
    if len(posts) >= 2:
        return (*texts.bot_message(m["lang"], "fch_hot_digest"), "fh_0_a")
    return (*texts.bot_message(m["lang"], "fch_hot"), f"fh_{pid}_a")


def report(con) -> str:
    """`admin stats-hot`: the last 7 whole Almaty days, holdout against the rest (every enrolled student, sent or not),
    then the anonymous daily counts of the same days. Contributors: wrote, commented or replied; repeat: 2+ days seen."""
    end = core.day_of(core.now())
    lo, hi = (end - 7) * 86400 - core.TZ, end * 86400 - core.TZ
    arms = con.execute("""WITH c AS (SELECT user_id FROM fchan_posts WHERE posted_at >= :lo AND posted_at < :hi AND status = 'live'
          UNION SELECT user_id FROM fchan_comments WHERE at >= :lo AND at < :hi AND gone = 0
          UNION SELECT g.user_id FROM fchan_replies r JOIN fchan_signed g ON g.reply_id = r.id
            WHERE r.created_at >= :lo AND r.created_at < :hi AND r.status = 'live'),
        v AS (SELECT user_id, COUNT(*) AS days FROM visits WHERE day >= :start AND day < :end GROUP BY user_id)
        SELECT n.control, COUNT(*) AS n, SUM(c.user_id IS NOT NULL) AS wrote, SUM(COALESCE(v.days, 0) >= 2) AS again
        FROM forum_notice_state n LEFT JOIN c ON c.user_id = n.user_id LEFT JOIN v ON v.user_id = n.user_id
        GROUP BY n.control ORDER BY n.control""", {"lo": lo, "hi": hi, "start": end - 7, "end": end}).fetchall()
    out = [f"{'holdout' if a['control'] else 'notified'}: {a['n']} students, contributors {a['wrote']} "
           f"({100 * a['wrote'] / a['n']:.1f}%), repeat visitors {a['again']} ({100 * a['again'] / a['n']:.1f}%)" for a in arms]
    counts = dict(rows(con, """SELECT key, SUM(n) FROM usage_days WHERE day >= ? AND day < ? AND (key GLOB 'hot.*'
        OR key IN ('from.hotactive', 'from.hotwinback')) GROUP BY key""", end - 7, end))
    out += [f"{c}: queued {counts.get(f'hot.{c}.queued', 0)}, sent {counts.get(f'hot.{c}.sent', 0)}, "
            f"Open taps {counts.get(f'from.hot{c}', 0)}" for c in ("active", "winback")]
    out.append(f"switched off {counts.get('hot.off', 0)}, bot blocked {counts.get('hot.blocked', 0)}")
    return "\n".join(out)


def _queue(con, t: int) -> None:
    # only posts someone commented or replied on within the hour can be hot: never a walk of every live post
    hot = [] if GROW else con.execute(f"""SELECT p.id, p.anon FROM {_RECENT} x CROSS JOIN fchan_posts p ON p.id = x.post_id
        WHERE p.status = 'live' AND p.tg_msg > 0 AND {_HOT}""", {"hour": t - 3600, "people": HOT_PEOPLE}).fetchall()
    if GROW:
        _grow(con, t)
    for p in hot:
        con.execute(f"""INSERT INTO bot_outbox (user_id, kind, ref, send_after, payload)
            SELECT u.id, 'fch_hot', 'fh:' || p.id, ?, ? FROM fchan_posts p, users u JOIN students s ON s.user_id = u.id
            WHERE p.id = ? AND s.manual = 0 AND u.seen_at > ? AND {_READER} AND NOT {_CAPPED} AND {_MISSED}
            ON CONFLICT (user_id, kind, ref) DO UPDATE SET send_after = excluded.send_after, payload = excluded.payload, error = NULL
            WHERE ? AND bot_outbox.sent_at IS NULL AND json_extract(bot_outbox.payload, '$.notice_at') IS NULL
              AND json_extract(bot_outbox.payload, '$.public') IS NOT 1""",
                    (t, '{"public":true}', p["id"], t - ACTIVE, t - 86400, p["anon"]))
    # the author's reactions: at REACTIONS_FIRST, then at twice the total last told (the count the sent notice showed;
    # an unsent row just waits); one author, one notice a round (the cap above was read before any of them)
    told_now = set()
    for r in rows(con, f"""SELECT p.id, p.user_id, {_TOTAL} AS n,
            COALESCE(CASE WHEN b.sent_at IS NOT NULL THEN json_extract(b.payload, '$.shown') END, json_extract(b.payload, '$.n'), 0) AS told
            FROM fchan_posts p INDEXED BY fchan_posts_live_posted JOIN users u ON u.id = p.user_id
            LEFT JOIN bot_outbox b ON b.user_id = p.user_id AND b.kind = 'fch_reactions' AND b.ref = 'fr:' || p.id
            WHERE p.anon = 0 AND p.status = 'live' AND p.tg_msg > 0 AND p.posted_at > ? AND {_READER} AND NOT {_CAPPED}""", t - 7 * 86400, t - 86400):
        if r["n"] >= max(REACTIONS_FIRST, 2 * r["told"]) and r["user_id"] not in told_now and not held(con, r["user_id"]):
            told_now.add(r["user_id"])
            con.execute("""INSERT INTO bot_outbox (user_id, kind, ref, payload, send_after) VALUES (?, 'fch_reactions', ?, ?, ?)
                ON CONFLICT (user_id, kind, ref) DO UPDATE SET payload = excluded.payload, send_after = excluded.send_after,
                sent_at = NULL, error = NULL""", (r["user_id"], f"fr:{r['id']}", json.dumps({"n": r["n"], "public": True}), t))
    _community_milestones(con, t)


def _community_milestones(con, t: int) -> None:
    """One reservation per milestone of an anonymous post, independent of account ownership or erasure."""
    for p in rows(con, f"""SELECT p.id, {_TOTAL} AS n, MAX(COALESCE(json_extract(m.value, '$.n'), 0), COALESCE((
            SELECT MAX(COALESCE(json_extract(b.payload, '$.shown'), json_extract(b.payload, '$.n')))
            FROM bot_outbox b WHERE b.kind = 'fch_reactions' AND b.ref = 'fr:' || p.id AND b.sent_at IS NOT NULL), 0)) AS told
            FROM fchan_posts p INDEXED BY fchan_posts_live_posted LEFT JOIN meta m ON m.key = 'fch_milestone:' || p.id
            WHERE p.anon = 1 AND p.status = 'live' AND p.tg_msg > 0 AND p.posted_at > ?
              AND COALESCE(json_extract(m.value, '$.at'), 0) <= ?""", t - WEEK, t - 86400):
        if p["n"] < max(REACTIONS_FIRST, 2 * p["told"]):
            continue
        reader = one(con, f"""SELECT u.id FROM users u JOIN students s ON s.user_id = u.id
            WHERE s.manual = 0 AND u.seen_at > ? AND {_READER} AND NOT {_CAPPED}
              AND (NOT ? OR NOT EXISTS (SELECT 1 FROM forum_notice_state n WHERE n.user_id = u.id AND n.control = 1))
            ORDER BY random() LIMIT 1""", t - ACTIVE, t - 86400, GROW)
        if reader:
            ref = f"fr:{p['id']}"
            con.execute("""INSERT INTO bot_outbox (user_id, kind, ref, send_after, payload)
                VALUES (?, 'fch_reactions', ?, ?, ?) ON CONFLICT (user_id, kind, ref) DO UPDATE SET
                send_after = excluded.send_after, payload = excluded.payload, sent_at = NULL, error = NULL""",
                (reader[0], ref, t, json.dumps({"community": True, "n": p["n"]})))
            con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                        (f"fch_milestone:{p['id']}", json.dumps({"n": p["n"], "at": t})))


def hot_render(con, m) -> tuple[str, str | None, str] | None:
    """outbox._render: the post still live (the author's own, for reactions), the total as it is now (kept as 'shown':
    the next milestone doubles what the author was told); a hot post still hot and still missed by its reader."""
    pid, t = int(m["ref"].split(":")[1]), core.now()
    if m["kind"] == "fch_hot" and GROW:
        return _grow_render(con, m, pid, t)
    data = json.loads(m["payload"] or "{}")
    if m["kind"] == "fch_hot":
        p = con.execute(f"""SELECT p.id FROM fchan_posts p, users u
            WHERE p.id = :pid AND u.id = :uid AND p.status = 'live' AND p.tg_msg > 0 AND (:public OR p.anon = 0)
              AND {_READER} AND {_HOT} AND {_MISSED}""",
            {"pid": pid, "uid": m["user_id"], "hour": t - 3600, "people": HOT_PEOPLE, "public": bool(data.get("public"))}).fetchone()
        return (*texts.bot_message(m["lang"], "fch_hot"), f"fp_{pid}") if p else None
    if data.get("community"):
        p = one(con, f"""SELECT p.id FROM fchan_posts p, users u
            WHERE p.id = ? AND u.id = ? AND p.anon = 1 AND p.status = 'live' AND p.tg_msg > 0 AND p.posted_at > ?
              AND u.seen_at > ? AND {_READER} AND {_TOTAL} >= ?""", pid, m["user_id"], t - WEEK, t - ACTIVE, data["n"])
        return (*texts.bot_message(m["lang"], "fch_hot"), f"fp_{pid}") if p else None
    p = one(con, f"""SELECT {_TOTAL} AS n FROM fchan_posts p JOIN users u ON u.id = p.user_id
        WHERE p.id = ? AND p.user_id = ? AND p.anon = 0 AND p.status = 'live' AND p.tg_msg > 0 AND {_READER}""",
            pid, m["user_id"])
    if not p:
        return None
    con.execute("UPDATE bot_outbox SET payload = json_set(payload, '$.shown', ?) WHERE id = ?", (p["n"], m["id"]))
    return (*texts.bot_message(m["lang"], "fch_reactions", n=p["n"]), f"fp_{pid}")


from . import core  # noqa: E402
