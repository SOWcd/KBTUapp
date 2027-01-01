"""Smart Forum notices (fchannel.py is the map): at most one live post a day worth joining, around the hour of the
person's last visit. Behind one switch, `admin forum-notices on` (meta forum_notices), off by default; off, nothing here runs.
On, it takes the place of the hot post to everyone (fchannel_hot), and a mask's own notices come late (`wait`).

- What: a live post of the last day they have not seen, scored by _posts and _best; under FLOOR nothing goes.
- Words: fixed templates (texts FCH_TOPICS, fch_pick_*): the topic's name, never a quote, a name or a number.
- When: _slot; never at night, over the evening's rest, soon after a visit or on a day with enough other messages.
- How much: WEEK a week; TIRED unopened in a row slow it to one a week, SILENT stop it until they open the Forum.

Masks: every read here is of a signed act or of what everyone sees. A masked voice counts by its nick, a masked
author is a reader like all. What a mask is told (an answer, reactions, a moderator's decision) comes LATE at random, what
a name is told at once (owner, Dec 30), both in words that never say "anonymous"; and the mask's has a budget of its own:
it holds back, moves or replaces no other notice of that person, and none of theirs moves it (fm:<post> beside fa:<post>, fchannel_hot._queue, outbox._hold).
What stays (the owner's choice, Dec 26): a phone that lights up LATE after an answer, again and again, still points at its
owner; who reads the phone itself sees more (reactions beyond the day's one, two notes about one post); and the last
visit is any visit, one that wrote under a mask too."""
from __future__ import annotations

import hashlib
import json
import secrets

from .. import texts
from ..db import tx
from . import core, fchannel_asks, fchannel_hot
from .core import one, rows

FLAG, KIND = "forum_notices", "fch_pick"  # meta: exactly 'on'
FLOOR = 3
ASK_READERS = 40  # per post, lifetime ask reservations that went or may still go
HOUR, DAY = 3600, 86400
WEEK, TIRED, SILENT = 3, 2, 4   # a week; unopened in a row before one a week; before none
AWAY = (6 * HOUR, 14 * DAY)     # since the last visit: neither someone just here nor someone long gone
LATE = (60, 180)                # a mask's own notice: this many seconds after what it tells (wait)
OPEN = 1800                     # how long a slot stays open; twice that from the queue to the send
SHAPES = {"poll": ("poll1", "poll2"), "ask": ("ask1", "ask2"), "talk": ("talk1", "talk2")}


def enabled(con) -> bool:
    return one(con, "SELECT 1 FROM meta WHERE key = ? AND value = 'on'", FLAG) is not None


def set_enabled(con, on: bool) -> None:
    """Both ways, what waits under the other side's rules goes to nobody (on: hot_render sees to the hot posts)."""
    with tx(con):
        if not on:
            con.execute("DELETE FROM meta WHERE key = ?", (FLAG,))
            con.execute("UPDATE bot_outbox SET error = 'disabled' WHERE kind IN (?, 'newcomer_day2') AND sent_at IS NULL AND error IS NULL", (KIND,))
        elif not enabled(con):
            con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, 'on')", (FLAG,))
            # an answer to my comment, a mask's or not, sent or not: the row doesn't say which, and a mask's holds the next back
            con.execute("DELETE FROM bot_outbox WHERE kind = 'fch_comments' AND ref LIKE 'fa:%'")
            # an author's note already waiting, maybe for the night's end: late as well, each by its own draw
            con.execute("""UPDATE bot_outbox SET send_after = MAX(send_after, ?) + ? + abs(random()) % ? WHERE sent_at IS NULL AND error IS NULL
                AND kind IN ('fch_comments', 'fch_reactions', 'fch_posted', 'fch_declined', 'fch_hidden')""",
                        (core.now(), LATE[0], LATE[1] - LATE[0] + 1))
            _enroll(con)


def wait(con, ref: str) -> int:
    """Seconds before an author hears of an answer, reactions or a moderator's decision (ref: the notice's own, what it
    tells of): none for words under their name, LATE for a mask's and a club's (who wrote is hidden both times), drawn anew for each notice from nothing that repeats."""
    what, n = ref.split(":")
    if what == "fa" or not enabled(con):
        return 0
    signed = what != "fm" and one(con, "SELECT 1 FROM fchan_signed WHERE reply_id = ? AND anon = 0 AND org_id IS NULL" if what == "fy"
                                  else "SELECT 1 FROM fchan_posts WHERE id = ? AND anon = 0 AND org_id IS NULL", int(n))
    return 0 if signed else LATE[0] + secrets.randbelow(LATE[1] - LATE[0] + 1)


def _enroll(con) -> None:
    for (uid,) in rows(con, """SELECT s.user_id FROM students s LEFT JOIN forum_notice_state n ON n.user_id = s.user_id
            WHERE s.manual = 0 AND n.user_id IS NULL"""):
        con.execute("INSERT INTO forum_notice_state (user_id, control) VALUES (?, ?)", (uid, 0))  # control: the holdout till Dec 30, read by nothing now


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


# Shared eligibility and counts use public voices only; each post is read once per round.
_POSTS = f"""SELECT p.id, p.body, p.topic, p.tag, p.posted_at, {fchannel_hot._VOICES} AS voices, {fchannel_hot._TOTAL} AS reactions,
    {fchannel_asks.COMMENTS} AS comments, {fchannel_asks.ANSWERS} AS answers,
    EXISTS (SELECT 1 FROM fchan_polls q WHERE q.post_id = p.id AND q.closes_at > :t) AS poll,
    p.posted_at BETWEEN :t - 12 * 3600 AND :t - 2 * 3600 AND {fchannel_asks.RULE.replace(':now', ':t')} AS ask,
    (SELECT COUNT(*) FROM bot_outbox b WHERE b.kind = 'fch_pick' AND b.ref = 'fh:' || p.id
        AND json_extract(b.payload, '$.words') IN ('ask1', 'ask2') AND {fchannel_hot._LIVE}) AS invited
    FROM fchan_posts p WHERE p.status = 'live' AND p.tg_msg > 0 AND p.posted_at > :t - 86400 AND p.sensitive = 0
    AND COALESCE(p.topic, '') NOT IN ('team', 'mc', 'psych', 'sensitive') AND COALESCE(p.help_until, :t + 1) > :t"""


def _topic(p) -> str | None:
    return p["tag"] or ("study" if (p["topic"] or "").startswith("sj:") else None)


def _posts(con, t: int) -> list[dict]:
    """The day's posts someone could be called to, each with its shape and its points before anything about the reader."""
    from .assistant import distress
    fchannel_asks.prepare(con)
    out = []
    for p in con.execute(_POSTS, {"t": t, "since": t - 6 * HOUR}).fetchall():
        shape = "poll" if p["poll"] else "ask" if p["ask"] else "talk" if p["voices"] >= 2 else None
        if shape and not distress(p["body"]):  # nobody is called to a person in trouble
            points = (min(p["voices"], 3) if p["voices"] >= 2 else 0) + (p["reactions"] >= 3) + (p["reactions"] >= 8) + 2 * p["poll"] + FLOOR * p["ask"]
            out.append({"id": p["id"], "at": p["posted_at"], "topic": _topic(p), "shape": shape, "points": points,
                        "comments": p["comments"], "empty": bool(p["ask"] and not p["answers"]), "invited": p["invited"]})
    return out


# u may be called to p: not seen in the feed, nothing signed of theirs on it, no block with a signed author (a club's: as if there were none), never told of it
_FOR = f"""p.tg_msg > u.forum_seen_msg AND {fchannel_hot._MISSED}
    AND NOT EXISTS (SELECT 1 FROM fchan_voted x WHERE x.post_id = p.id AND x.user_id = u.id)
    AND (p.anon = 1 OR p.org_id IS NOT NULL OR NOT EXISTS (SELECT 1 FROM blocks b WHERE b.user_id = u.id AND b.blocked_id = p.user_id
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
    for points, _, _, _, p in sorted(((p["points"] + (p["topic"] in liked), p["empty"], p["at"], p["id"], p)
                                      for p in posts if p["id"] in mine and (p["shape"] != "ask" or p["invited"] < ASK_READERS)),
                                     reverse=True, key=lambda x: x[:4]):
        if points < FLOOR:
            break
        if words := next((w for w in SHAPES[p["shape"]] if w not in used), None):
            return p, words
    return None


# other messages of the switches in Settings; answers to me (I asked for them) and the ones written under a mask elsewhere don't count
def _optional() -> str:
    from .notifications import CATEGORY_OF
    return repr(tuple(k for k, c in CATEGORY_OF.items() if c != "nForumComments" and k not in ("fch_reactions", "app_broadcast")
                      and not k.startswith(("penpal_", "santa_", "gq_"))))


def _readers(con, t: int, only: tuple[int, int] | None = None, newcomers: bool = False) -> list:
    """Everyone a pick could go to today, whatever the hour."""
    today = core.day_start(t)
    live = f"b.user_id = u.id AND {fchannel_hot._LIVE}"
    sent = f"(SELECT COUNT(*) FROM bot_outbox b WHERE {live} AND b.kind IN ('{KIND}', 'newcomer_day2') AND b.send_after > {t - 7 * DAY} AND b.id != :row)"
    return con.execute(f"""SELECT u.id, u.seen_at FROM users u JOIN students s ON s.user_id = u.id
        LEFT JOIN forum_notice_state n ON n.user_id = u.id
        WHERE s.manual = 0 AND {fchannel_hot._reader(t)} AND u.delete_at IS NULL
        AND u.seen_at BETWEEN {t - AWAY[1]} AND {t} AND COALESCE(n.unopened, 0) < {SILENT}
        AND {sent} < CASE WHEN COALESCE(n.unopened, 0) >= {TIRED} THEN 1 ELSE {WEEK} END
        AND NOT EXISTS (SELECT 1 FROM bot_outbox b WHERE {live} AND b.kind = 'app_broadcast' AND COALESCE(b.sent_at, {t}) >= {today})
        AND (SELECT COUNT(*) FROM bot_outbox b WHERE {live} AND b.kind IN {_optional()} AND b.id != :row
            AND COALESCE(b.sent_at, b.send_after) BETWEEN {today} AND {t}) < 2
        AND (:row != 0 OR NOT {fchannel_hot._CAPPED.replace('?', str(t - DAY))}) AND (:only IS NULL OR u.id = :only)
        AND (:newcomers = 0 OR u.created_at > {t - 2 * DAY} AND u.created_at <= {t - DAY})""",
        {"row": 0, "only": None, "newcomers": int(newcomers)} | ({"row": only[0], "only": only[1]} if only else {})).fetchall()


def queue(con, t: int) -> None:
    """The bot's round (fchannel_hot.hot_round, every 5 minutes, inside its transaction)."""
    _enroll(con)
    if _resting(t):
        return
    from . import newcomer_notices
    newcomer_notices.queue(con, t)
    due = [u for u in _readers(con, t) if (at := _slot(u["id"], u["seen_at"], t)) <= t < at + OPEN and t - u["seen_at"] >= AWAY[0]]
    posts = _posts(con, t) if due else []
    for u in due:
        if got := _best(con, u["id"], posts, t):
            p, words = got
            added = con.execute("INSERT OR IGNORE INTO bot_outbox (user_id, kind, ref, payload, send_after) VALUES (?, ?, ?, ?, ?)",
                        (u["id"], KIND, f"fh:{p['id']}", json.dumps({"words": words, "at": t}), t)).rowcount
            if p["shape"] == "ask":
                p["invited"] += added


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
    if p["shape"] == "ask" and one(con, f"""SELECT COUNT(*) FROM bot_outbox b WHERE b.kind = ? AND b.ref = ?
            AND b.id < ? AND json_extract(b.payload, '$.words') IN ('ask1', 'ask2') AND {fchannel_hot._LIVE}""",
            KIND, m["ref"], m["id"])[0] >= ASK_READERS:
        return None
    topics = texts.pick(texts.FCH_TOPICS, m["lang"])
    topic = topics.get(p["topic"], topics[None])
    suffix = "_more" if p["shape"] == "ask" and p["comments"] else ""
    return (*texts.bot_message(m["lang"], f"{KIND}_{data['words']}{suffix}", topic=topic), f"fh_{pid}_a")


def delivered(con, uid: int) -> None:
    con.execute("UPDATE forum_notice_state SET unopened = unopened + 1 WHERE user_id = ?", (uid,))


def opened(con, uid: int) -> None:
    """They opened the Forum (fchannel_feed.mark_seen), from a pick or by themselves."""
    con.execute("UPDATE forum_notice_state SET unopened = 0 WHERE user_id = ? AND unopened > 0", (uid,))


def report(con) -> str:
    """`admin forum-notices stats`: the last four weeks of 7 whole days, counts only. Wrote: under their name."""
    out, end = [f"switch: {'on' if enabled(con) else 'off'}"], core.day_of(core.now())
    for last in range(end, end - 28, -7):
        lo, hi = (last - 7) * DAY - core.TZ, last * DAY - core.TZ
        for a in con.execute("""WITH c AS (SELECT user_id FROM fchan_posts WHERE anon = 0 AND org_id IS NULL AND posted_at >= :lo AND posted_at < :hi AND status = 'live'
              UNION SELECT user_id FROM fchan_comments WHERE at >= :lo AND at < :hi AND gone = 0
              UNION SELECT g.user_id FROM fchan_replies r JOIN fchan_signed g ON g.reply_id = r.id
                WHERE g.anon = 0 AND g.org_id IS NULL AND r.created_at >= :lo AND r.created_at < :hi AND r.status = 'live'),
            v AS (SELECT user_id, COUNT(*) AS days FROM visits WHERE day >= :first AND day < :last GROUP BY user_id)
            SELECT COUNT(*) AS n, SUM(c.user_id IS NOT NULL) AS wrote, SUM(COALESCE(v.days, 0) >= 2) AS again
            FROM forum_notice_state n LEFT JOIN c ON c.user_id = n.user_id LEFT JOIN v ON v.user_id = n.user_id
            HAVING COUNT(*) > 0""", {"lo": lo, "hi": hi, "first": last - 7, "last": last}).fetchall():
            out.append(f"{(end - last) // 7 + 1} week(s) back: {a['n']} students, "
                       f"back on 2+ days {a['again']} ({100 * a['again'] / a['n']:.1f}%), wrote {a['wrote']} ({100 * a['wrote'] / a['n']:.1f}%)")
        sent = dict(rows(con, """SELECT substr(json_extract(payload, '$.words'), 1, length(json_extract(payload, '$.words')) - 1), COUNT(*)
            FROM bot_outbox WHERE kind = ? AND sent_at >= ? AND sent_at < ? GROUP BY 1""", KIND, lo, hi))
        blocked = one(con, "SELECT COUNT(*) FROM bot_outbox WHERE kind = ? AND error = 'blocked' AND send_after >= ? AND send_after < ?", KIND, lo, hi)[0]
        taps = one(con, "SELECT COALESCE(SUM(n), 0) FROM usage_days WHERE key = 'from.pick' AND day >= ? AND day < ?", last - 7, last)[0]
        out.append(f"{(end - last) // 7 + 1} week(s) back, sent: " + ", ".join(f"{s} {sent.get(s, 0)}" for s in SHAPES)
                   + f"; opened {taps}; bot blocked on one {blocked}")
    a = one(con, """SELECT COALESCE(SUM(u.n_forum_hot = 0), 0) AS off, COALESCE(SUM(u.can_dm = 0), 0) AS shut FROM forum_notice_state n
        JOIN users u ON u.id = n.user_id""")
    out.append(f"now: switched off {a['off']}, the bot can't write to {a['shut']}")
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
                if got[0]["shape"] == "ask":
                    got[0]["invited"] += 1
            else:
                quiet += 1
    return (f"would go today: {sum(n.values())} (" + ", ".join(f"{s} {k}" for s, k in n.items()) + f"); nothing good enough for {quiet}; posts to pick from {len(posts)}")
