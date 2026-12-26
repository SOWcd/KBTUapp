"""Smart Forum notices (fchannel.py is the map): at most one live post a day worth joining, around the hour of the
person's last visit. Behind one switch, `admin forum-notices on` (meta forum_notices), off by default; off, nothing here runs.
On, it takes the place of the hot post to everyone (fchannel_hot), and nothing reaches a person because of their mask.

- What: a live post of the last day they have not seen, scored by _posts and _best; under FLOOR nothing goes.
- Words: fixed templates (texts FCH_TOPICS, fch_pick_*): the topic's name, never a quote, a name or a number.
- When: _slot; never at night, over the evening's rest, soon after a visit or on a day with enough other messages.
- How much: WEEK a week; TIRED unopened in a row slow it to one a week, SILENT stop it until they open the Forum.
- A random fifth of students (forum_notice_state.control) gets none of it: `admin forum-notices stats` compares the two.

Masks: every read here is of a signed act or of what everyone sees. A masked voice counts by its nick, a masked
author is a reader like all, and what a mask is told (an answer, a moderator's decision) stays in the app (`unmasked`,
fchannel_replies.answered): a phone that lights up, even minutes later, would tell whose mask it is. What stays: the last
visit is any visit, one that wrote under a mask too, as for everyone who came at that hour."""
from __future__ import annotations

import hashlib
import json
import secrets

from .. import texts
from ..db import tx
from . import core, fchannel_hot
from .core import one, rows

FLAG, KIND = "forum_notices", "fch_pick"  # meta: exactly 'on'
FLOOR = 3
HOUR, DAY = 3600, 86400
WEEK, TIRED, SILENT = 3, 2, 4   # a week; unopened in a row before one a week; before none
AWAY = (6 * HOUR, 14 * DAY)     # since the last visit: neither someone just here nor someone long gone
OPEN = 1800                     # how long a slot stays open; twice that from the queue to the send
SHAPES = {"poll": ("poll1", "poll2"), "ask": ("ask1", "ask2"), "talk": ("talk1", "talk2")}


def enabled(con) -> bool:
    return one(con, "SELECT 1 FROM meta WHERE key = ? AND value = 'on'", FLAG) is not None


def set_enabled(con, on: bool) -> None:
    """Both ways, what waits under the other side's rules goes to nobody (on: `unmasked` and hot_render see to the rest)."""
    with tx(con):
        if not on:
            if enabled(con):
                # what a mask was not told while on stays untold: all of it at once would tie the phone to the switch
                for m in rows(con, "SELECT id, kind, ref FROM bot_outbox WHERE sent_at IS NULL AND error IS NULL AND kind IN (SELECT value FROM json_each(?))",
                              json.dumps(sorted({k for k, _ in _AUTHORS}))):
                    if not unmasked(con, m["kind"], m["ref"].split(":")):
                        con.execute("UPDATE bot_outbox SET error = 'disabled' WHERE id = ?", (m["id"],))
                con.execute(f"""INSERT INTO bot_outbox (user_id, kind, ref, payload, send_after, error)
                    SELECT user_id, 'fch_reactions', 'fr:' || id, json_object('n', n, 'anon', 1), :t, 'disabled'
                    FROM (SELECT p.id, p.user_id, {fchannel_hot._TOTAL} AS n FROM fchan_posts p
                          WHERE p.anon = 1 AND p.status = 'live' AND p.posted_at > :t - 7 * 86400) WHERE n >= :first
                    ON CONFLICT (user_id, kind, ref) DO UPDATE SET payload = excluded.payload, sent_at = NULL, error = 'disabled'""",
                            {"t": core.now(), "first": fchannel_hot.REACTIONS_FIRST})
            con.execute("DELETE FROM meta WHERE key = ?", (FLAG,))
            con.execute("UPDATE bot_outbox SET error = 'disabled' WHERE kind = ? AND sent_at IS NULL AND error IS NULL", (KIND,))
        elif not enabled(con):
            con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, 'on')", (FLAG,))
            # an answer to my comment, a mask's or not, sent or not: the row doesn't say which, and a mask's holds the next back
            con.execute("DELETE FROM bot_outbox WHERE kind = 'fch_comments' AND ref LIKE 'fa:%'")
            _enroll(con)


# notices to a post's or a comment's author (outbox kind and ref prefix): whether that author wears a mask
_AUTHORS = {("fch_comments", "fc"): "fchan_posts", ("fch_reactions", "fr"): "fchan_posts", ("fch_posted", "fp"): "fchan_posts",
            ("fch_declined", "fd"): "fchan_posts", ("fch_hidden", "fx"): "fchan_posts", ("fch_hidden", "fy"): "fchan_replies",
            ("fch_reply_gone", "fg"): "fchan_replies"}


def unmasked(con, kind: str, ref: list[str]) -> bool:
    """The last word before a notice is written: while on, none goes to someone as the author behind a mask (whoever
    answers, reacts, approves or takes down could watch whose phone lights up). They see it in the app."""
    table = _AUTHORS.get((kind, ref[0]))
    if not table or not enabled(con):
        return True
    return not one(con, "SELECT 1 FROM fchan_posts WHERE id = ? AND anon = 1" if table == "fchan_posts" else
                   "SELECT 1 FROM fchan_replies r LEFT JOIN fchan_signed s ON s.reply_id = r.id WHERE r.id = ? AND COALESCE(s.anon, 1) = 1", int(ref[1]))


def _enroll(con) -> None:
    for (uid,) in rows(con, """SELECT s.user_id FROM students s LEFT JOIN forum_notice_state n ON n.user_id = s.user_id
            WHERE s.manual = 0 AND n.user_id IS NULL"""):
        con.execute("INSERT INTO forum_notice_state (user_id, control) VALUES (?, ?)", (uid, int(secrets.randbelow(5) == 0)))


def _resting(t: int) -> bool:
    """18:30-20:00 and the night: no pick goes."""
    return bool(core.night(t)) or 18.5 * HOUR <= (t + core.TZ) % DAY < 20 * HOUR


def _slot(uid: int, seen: int, t: int) -> int:
    """When today's pick may go: the hour of the last visit, moved out of the resting hours, its middle +-15 minutes."""
    hour = (seen + core.TZ) % DAY // HOUR
    hour = 9 if hour < 9 else 20 if hour in (18, 19) else min(hour, 22)
    today = core.day_start(t)
    jitter = int.from_bytes(hashlib.sha256(f"{uid}:{today}".encode()).digest()[:4]) % (OPEN + 1)
    return today + hour * HOUR + 900 + jitter


# params: since, since (as fchannel_hot._HOT); an unanswered question as everyone sees it
_POSTS = f"""SELECT p.id, p.body, p.topic, p.tag, p.posted_at, {fchannel_hot._VOICES} AS voices, {fchannel_hot._TOTAL} AS reactions,
    EXISTS (SELECT 1 FROM fchan_polls q WHERE q.post_id = p.id AND q.closes_at > :t) AS poll,
    p.posted_at BETWEEN :t - 12 * 3600 AND :t - 2 * 3600 AND instr(p.body, '?') > 0 AND p.comments = 0
        AND NOT EXISTS (SELECT 1 FROM fchan_polls q WHERE q.post_id = p.id)
        AND NOT EXISTS (SELECT 1 FROM fchan_replies r WHERE r.post_id = p.id AND r.status = 'live')
        AND NOT EXISTS (SELECT 1 FROM fchan_private r WHERE r.post_id = p.id AND r.deleted = 0)
        AND NOT EXISTS (SELECT 1 FROM fchan_guarantee g WHERE g.post_id = p.id AND g.body IS NOT NULL) AS ask
    FROM fchan_posts p WHERE p.status = 'live' AND p.tg_msg > 0 AND p.posted_at > :t - 86400 AND p.sensitive = 0
    AND COALESCE(p.topic, '') NOT IN ('team', 'psych', 'sensitive') AND COALESCE(p.help_until, :t + 1) > :t"""


def _topic(p) -> str | None:
    return p["tag"] or ("study" if (p["topic"] or "").startswith("sj:") else None)


def _posts(con, t: int) -> list[dict]:
    """The day's posts someone could be called to, each with its shape and its points before anything about the reader."""
    from .assistant import distress
    out = []
    for p in con.execute(_POSTS, {"t": t, "since": t - 6 * HOUR}).fetchall():
        shape = "poll" if p["poll"] else "ask" if p["ask"] else "talk" if p["voices"] >= 2 else None
        if shape and not distress(p["body"]):  # nobody is called to a person in trouble
            points = (min(p["voices"], 3) if p["voices"] >= 2 else 0) + (p["reactions"] >= 3) + (p["reactions"] >= 8) + 2 * (p["poll"] + p["ask"])
            out.append({"id": p["id"], "at": p["posted_at"], "topic": _topic(p), "shape": shape, "points": points})
    return out


# u may be called to p: not seen in the feed, nothing signed of theirs on it, no block with a signed author, never told of it
_FOR = f"""p.tg_msg > u.forum_seen_msg AND {fchannel_hot._MISSED}
    AND NOT EXISTS (SELECT 1 FROM fchan_voted x WHERE x.post_id = p.id AND x.user_id = u.id)
    AND (p.anon = 1 OR NOT EXISTS (SELECT 1 FROM blocks b WHERE b.user_id = u.id AND b.blocked_id = p.user_id
        OR b.user_id = p.user_id AND b.blocked_id = u.id))"""


def _best(con, uid: int, posts: list[dict], t: int) -> tuple[dict, str] | None:
    """The post with the most points for this reader and its phrasing, one that rested a week."""
    if not posts:
        return None
    mine = {r[0] for r in rows(con, f"""SELECT p.id FROM users u, fchan_posts p WHERE u.id = ? AND p.id IN ({','.join('?' * len(posts))})
        AND {_FOR} AND NOT EXISTS (SELECT 1 FROM bot_outbox b WHERE b.user_id = u.id AND (b.kind IN ('fch_hot', '{KIND}') AND b.ref = 'fh:' || p.id
            OR b.kind = 'fch_answer' AND b.ref = 'fa:' || p.id))""", uid, *(p["id"] for p in posts))}
    liked = {_topic(r) for r in rows(con, """SELECT DISTINCT p.tag, p.topic FROM fchan_hearts h JOIN fchan_posts p ON p.id = h.post_id
        WHERE h.user_id = ? AND p.posted_at > ? AND p.status = 'live'""", uid, t - 30 * DAY)} - {None}
    used = {json.loads(r[0]).get("words") for r in rows(con, f"""SELECT payload FROM bot_outbox b WHERE user_id = ? AND kind = ?
        AND send_after > ? AND {fchannel_hot._LIVE}""", uid, KIND, t - 7 * DAY)}
    for points, _, _, p in sorted(((p["points"] + (p["topic"] in liked), p["at"], p["id"], p) for p in posts if p["id"] in mine), reverse=True,
                                  key=lambda x: x[:3]):
        if points < FLOOR:
            break
        if words := next((w for w in SHAPES[p["shape"]] if w not in used), None):
            return p, words
    return None


# other messages of the switches in Settings; answers to me (I asked for them) and the ones written under a mask elsewhere don't count
def _optional() -> str:
    from .notifications import CATEGORY_OF
    return repr(tuple(k for k, c in CATEGORY_OF.items() if c != "nForumComments" and k not in ("fch_reactions", "app_broadcast")
                      and not k.startswith(("penpal_", "santa_"))))


def _readers(con, t: int, only: int | None = None) -> list:
    """Everyone a pick could go to today, whatever the hour. No arm drawn yet (a dry run): counted as a reader."""
    today = core.day_start(t)
    live = f"b.user_id = u.id AND {fchannel_hot._LIVE}"
    sent = f"(SELECT COUNT(*) FROM bot_outbox b WHERE {live} AND b.kind = '{KIND}' AND b.send_after > {t - 7 * DAY} AND b.id != :row)"
    return con.execute(f"""SELECT u.id, u.seen_at FROM users u JOIN students s ON s.user_id = u.id
        LEFT JOIN forum_notice_state n ON n.user_id = u.id
        WHERE s.manual = 0 AND COALESCE(n.control, 0) = 0 AND {fchannel_hot._reader(t)} AND u.delete_at IS NULL
        AND u.seen_at BETWEEN {t - AWAY[1]} AND {t} AND COALESCE(n.unopened, 0) < {SILENT}
        AND {sent} < CASE WHEN COALESCE(n.unopened, 0) >= {TIRED} THEN 1 ELSE {WEEK} END
        AND NOT EXISTS (SELECT 1 FROM bot_outbox b WHERE {live} AND b.kind = 'app_broadcast' AND COALESCE(b.sent_at, {t}) >= {today})
        AND (SELECT COUNT(*) FROM bot_outbox b WHERE {live} AND b.kind IN {_optional()} AND b.id != :row
            AND COALESCE(b.sent_at, b.send_after) BETWEEN {today} AND {t}) < 2
        AND (:row != 0 OR NOT {fchannel_hot._CAPPED.replace('?', str(t - DAY))}) AND (:only IS NULL OR u.id = :only)""",
        {"row": 0, "only": None} | ({"row": only[0], "only": only[1]} if only else {})).fetchall()


def queue(con, t: int) -> None:
    """The bot's round (fchannel_hot.hot_round, every 5 minutes, inside its transaction)."""
    _enroll(con)
    if _resting(t):
        return
    due = [u for u in _readers(con, t) if (at := _slot(u["id"], u["seen_at"], t)) <= t < at + OPEN and t - u["seen_at"] >= AWAY[0]]
    posts = _posts(con, t) if due else []
    for u in due:
        if got := _best(con, u["id"], posts, t):
            p, words = got
            con.execute("INSERT OR IGNORE INTO bot_outbox (user_id, kind, ref, payload, send_after) VALUES (?, ?, ?, ?, ?)",
                        (u["id"], KIND, f"fh:{p['id']}", json.dumps({"words": words, "at": t}), t))


def render(con, m) -> tuple[str, str | None, str] | None:
    """All of it again when the message is written: a held or late one, or one no longer true, goes to nobody."""
    pid, t = int(m["ref"].split(":")[1]), core.now()
    data = json.loads(m["payload"] or "{}")
    if not enabled(con) or _resting(t) or t - data.get("at", 0) > 2 * OPEN:
        return None
    u = next(iter(_readers(con, t, (m["id"], m["user_id"]))), None)
    p = next((p for p in _posts(con, t) if p["id"] == pid), None)
    if not u or u["seen_at"] > t - 600 or not p or data.get("words") not in SHAPES[p["shape"]] \
            or not one(con, f"SELECT 1 FROM users u, fchan_posts p WHERE u.id = ? AND p.id = ? AND {_FOR}", m["user_id"], pid):
        return None
    topic = texts.pick(texts.FCH_TOPICS, m["lang"])[p["topic"]]
    return (*texts.bot_message(m["lang"], f"{KIND}_{data['words']}", topic=topic), f"fh_{pid}_a")


def delivered(con, uid: int) -> None:
    con.execute("UPDATE forum_notice_state SET unopened = unopened + 1 WHERE user_id = ?", (uid,))


def opened(con, uid: int) -> None:
    """They opened the Forum (fchannel_feed.mark_seen), from a pick or by themselves."""
    con.execute("UPDATE forum_notice_state SET unopened = 0 WHERE user_id = ? AND unopened > 0", (uid,))


def report(con) -> str:
    """`admin forum-notices stats`: the last four weeks of 7 whole days, both arms, counts only. Wrote: under their name."""
    out, end = [f"switch: {'on' if enabled(con) else 'off'}"], core.day_of(core.now())
    for last in range(end, end - 28, -7):
        lo, hi = (last - 7) * DAY - core.TZ, last * DAY - core.TZ
        for a in con.execute("""WITH c AS (SELECT user_id FROM fchan_posts WHERE anon = 0 AND posted_at >= :lo AND posted_at < :hi AND status = 'live'
              UNION SELECT user_id FROM fchan_comments WHERE at >= :lo AND at < :hi AND gone = 0
              UNION SELECT g.user_id FROM fchan_replies r JOIN fchan_signed g ON g.reply_id = r.id
                WHERE g.anon = 0 AND r.created_at >= :lo AND r.created_at < :hi AND r.status = 'live'),
            v AS (SELECT user_id, COUNT(*) AS days FROM visits WHERE day >= :first AND day < :last GROUP BY user_id)
            SELECT n.control, COUNT(*) AS n, SUM(c.user_id IS NOT NULL) AS wrote, SUM(COALESCE(v.days, 0) >= 2) AS again
            FROM forum_notice_state n LEFT JOIN c ON c.user_id = n.user_id LEFT JOIN v ON v.user_id = n.user_id
            GROUP BY n.control ORDER BY n.control""", {"lo": lo, "hi": hi, "first": last - 7, "last": last}).fetchall():
            out.append(f"{(end - last) // 7 + 1} week(s) back, {'without' if a['control'] else 'with'} notices: {a['n']} students, "
                       f"back on 2+ days {a['again']} ({100 * a['again'] / a['n']:.1f}%), wrote {a['wrote']} ({100 * a['wrote'] / a['n']:.1f}%)")
        sent = dict(rows(con, """SELECT substr(json_extract(payload, '$.words'), 1, length(json_extract(payload, '$.words')) - 1), COUNT(*)
            FROM bot_outbox WHERE kind = ? AND sent_at >= ? AND sent_at < ? GROUP BY 1""", KIND, lo, hi))
        blocked = one(con, "SELECT COUNT(*) FROM bot_outbox WHERE kind = ? AND error = 'blocked' AND send_after >= ? AND send_after < ?", KIND, lo, hi)[0]
        taps = one(con, "SELECT COALESCE(SUM(n), 0) FROM usage_days WHERE key = 'from.pick' AND day >= ? AND day < ?", last - 7, last)[0]
        out.append(f"{(end - last) // 7 + 1} week(s) back, sent: " + ", ".join(f"{s} {sent.get(s, 0)}" for s in SHAPES)
                   + f"; opened {taps}; bot blocked on one {blocked}")
    for a in rows(con, """SELECT n.control, SUM(u.n_forum_hot = 0) AS off, SUM(u.can_dm = 0) AS shut FROM forum_notice_state n
            JOIN users u ON u.id = n.user_id GROUP BY n.control ORDER BY n.control"""):
        out.append(f"now, {'without' if a['control'] else 'with'} notices: switched off {a['off']}, the bot can't write to {a['shut']}")
    return "\n".join(out)


def dry(con) -> str:
    """`admin forum-notices dry`: how many would go today, by shape, as the Forum is now. Reads only."""
    t = core.now()
    if core.night(t):
        t = core.night(t)  # the day that comes, with the posts there are
    posts = _posts(con, t)
    n = dict.fromkeys(SHAPES, 0)
    quiet = 0
    for u in _readers(con, t):
        at = _slot(u["id"], u["seen_at"], t)
        if at - u["seen_at"] >= AWAY[0]:
            got = _best(con, u["id"], posts, t)
            if got:
                n[got[0]["shape"]] += 1
            else:
                quiet += 1
    drawn = one(con, "SELECT 1 FROM forum_notice_state LIMIT 1")
    return (f"would go today: {sum(n.values())} (" + ", ".join(f"{s} {k}" for s, k in n.items()) + f"); nothing good enough for {quiet}; posts to pick from {len(posts)}"
            + ("" if drawn else "; the fifth without notices is not drawn yet, so about a fifth fewer"))
