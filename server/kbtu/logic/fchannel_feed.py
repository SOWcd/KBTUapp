"""The Forum's feed: its order, pages and cards, reactions, what I saw (fchannel.py is the map)."""
from __future__ import annotations

import json
import re
import secrets
from array import array
from heapq import merge

from ..db import tx
from .core import ApiError, PERSON, PERSON_COLS, Viewer, avatar_of, need_student, one, person_ref, rows, short_name, shown_name
from .fchannel import CHECK_OVER, FEED_MAX, _nick


FEED_RANK_MAX = 500  # ponytail: keep the older archive chronological; precompute engagement if the ranked window grows
FEED_AGE = 15 * 60
FEED_SNAPSHOTS = 12  # per viewer and order
# an ask for help is out of sight once its time is up (expire_help takes it down within the bot's round)
_FEED_VISIBLE = "COALESCE(help_until, 1 << 62) > ? AND (status = 'live' AND tg_msg > 0 OR user_id = ? AND status != 'gone')"


# The app's own reactions (fchan_hearts, the heart first): one emoji per student per post, picking another replaces it.
# Counts and my own pick only, never who. ponytail: the set is the spec's pick until the owner names his five; one
# taken out later stays counted on old posts (picks sort it last)
REACTIONS = ("❤️", "\U0001f602", "\U0001f62e", "\U0001f622", "\U0001f525")


def _feed_hearts(con, ids, uid: int) -> dict:
    """Each post's reactions in one query: n (all of them, what For you reads), picks (per emoji, the set's order) and
    pick (mine, or None)."""
    out: dict[int, dict] = {}
    for r in rows(con, """SELECT post_id, emoji, COUNT(*) n, MAX(user_id = ?) mine FROM fchan_hearts
            WHERE post_id IN (SELECT value FROM json_each(?)) GROUP BY post_id, emoji""", uid, json.dumps(ids)) if ids else []:
        h = out.setdefault(r["post_id"], {"n": 0, "picks": [], "pick": None})
        h["n"] += r["n"]
        h["picks"].append({"emoji": r["emoji"], "n": r["n"]})
        if r["mine"]:
            h["pick"] = r["emoji"]
    for h in out.values():
        h["picks"].sort(key=lambda x: REACTIONS.index(x["emoji"]) if x["emoji"] in REACTIONS else len(REACTIONS))
    return out


def _feed_comments(con, ids) -> dict:
    now = core.now()
    return {r["post_id"]: r for r in rows(con, """SELECT c.post_id, MAX(c.msg_id) AS newest,
        COUNT(DISTINCT c.user_id) AS people, SUM(c.at > ?) AS busy,
        COUNT(DISTINCT CASE WHEN c.at > ? AND (p.anon = 1 OR c.user_id != p.user_id) THEN c.user_id END) AS talked
        FROM fchan_comments c JOIN fchan_posts p ON p.id = c.post_id
        WHERE c.gone = 0 AND c.post_id IN (SELECT value FROM json_each(?)) GROUP BY c.post_id""",
        now - 3600, now - TALK_AGE, json.dumps(ids))} if ids else {}


def _feed_order(con, v: Viewer, order: str):
    live = rows(con, """SELECT id, tg_msg, COALESCE(posted_at, created_at) AS published,
        CASE WHEN anon = 0 THEN user_id END AS signed_author FROM fchan_posts
        WHERE status = 'live' AND tg_msg > 0 ORDER BY tg_msg DESC, id DESC""")
    private = rows(con, """SELECT id, tg_msg FROM fchan_posts WHERE user_id = ? AND status != 'gone'
        AND (status != 'live' OR COALESCE(tg_msg, 0) <= 0)
        ORDER BY COALESCE(NULLIF(tg_msg, 0), 1 << 62) DESC, id DESC""", v.id)
    if order == "new":
        def channel_order(p):
            return (p["tg_msg"] or (1 << 62), p["id"])
        return [p["id"] for p in merge(live, private, key=channel_order, reverse=True)], None, None
    ranked, archive = live[:FEED_RANK_MAX], live[FEED_RANK_MAX:]
    ids = [p["id"] for p in ranked]
    hearts = dict.fromkeys(ids) | _feed_hearts(con, ids, v.id)
    comments = dict.fromkeys(ids) | _feed_comments(con, ids)
    friends = {r[0] for r in rows(con, "SELECT b FROM friendships WHERE a = ? UNION ALL SELECT a FROM friendships WHERE b = ?", v.id, v.id)}
    now = core.now()

    def score(p):
        heart, discussion = hearts[p["id"]], comments[p["id"]]
        likes = heart["n"] if heart else 0
        people = discussion["people"] if discussion else 0
        hours = max(0, now - p["published"]) / 3600
        # engagement under a square root: a club hearting its own post together can't hold the top for days
        return ((3 + 2 * (likes + 2 * people) ** 0.5 + 3 * (p["signed_author"] in friends)) / (hours + 6) ** 1.35,
                p["tg_msg"], p["id"])

    ordered = [p["id"] for p in private] + [p["id"] for p in sorted(ranked, key=score, reverse=True)] + [p["id"] for p in archive]
    return ordered, hearts, comments


def _feed_rows(con, v: Viewer, ids, limit: int = FEED_MAX) -> list:
    if not ids:
        return []
    return rows(con, f"""SELECT p.*, j.key AS feed_index FROM json_each(?) j CROSS JOIN fchan_posts p ON p.id = j.value
        WHERE {_FEED_VISIBLE} ORDER BY j.key LIMIT ?""", json.dumps(list(ids)), core.now(), v.id, limit)


def _feed_account(con, uid: int) -> int | None:
    student = one(con, "SELECT verified_at FROM students WHERE user_id = ?", uid)
    return student[0] if student else None


def _save_feed(con, uid: int, order: str, ids: list[int], account: int | None) -> str:
    # SQLite shares the short-lived order across web workers. Cards are always read through current visibility.
    # ponytail: the whole live channel's ids per snapshot (8 B a post, up to FEED_SNAPSHOTS per reader and order, a new one
    # whenever the 30 s poll sees the rank move); fine for a few thousand posts. Past that, keep only the ranked
    # FEED_RANK_MAX and page the archive by tg_msg.
    data = array("q", ids).tobytes()
    now = core.now()
    latest = one(con, """SELECT token, post_ids FROM fchan_feed_pages WHERE user_id = ? AND sort = ?
        AND expires_at > ? ORDER BY expires_at DESC, rowid DESC LIMIT 1""", uid, order, now + FEED_AGE // 2)
    if latest and latest["post_ids"] == data:
        return latest["token"]
    token = secrets.token_urlsafe(18)
    with tx(con):
        if _feed_account(con, uid) != account:  # an in-flight read cannot recreate data after account erasure
            raise ApiError("not_found", "feed_cursor")
        con.execute("INSERT INTO fchan_feed_pages VALUES (?, ?, ?, ?, ?)", (token, uid, order, now + FEED_AGE, data))
        con.execute("""DELETE FROM fchan_feed_pages WHERE user_id = ? AND sort = ? AND
            (expires_at <= ? OR token IN (SELECT token FROM fchan_feed_pages WHERE user_id = ? AND sort = ?
            ORDER BY expires_at DESC, rowid DESC LIMIT -1 OFFSET ?))""", (uid, order, now, uid, order, FEED_SNAPSHOTS))
    return token


def feed_page(con, v: Viewer, order: str, cursor: str | None = None) -> dict:
    """Freeze ordering across pages, even while hearts, comments and friendships change."""
    with tx(con, write=False):
        if cursor is None:
            ids, hearts, comments = _feed_order(con, v, order)
            offset = 0
        else:
            match = re.fullmatch(r"([A-Za-z0-9_-]{24})[.]([1-9][0-9]{0,9})", cursor)
            if match is None:
                raise ApiError("bad_input", "feed_cursor")
            token, offset = match[1], int(match[2])
            snap = one(con, """SELECT post_ids FROM fchan_feed_pages
                WHERE token = ? AND user_id = ? AND sort = ? AND expires_at > ?""", token, v.id, order, core.now())
            if not snap:
                raise ApiError("not_found", "feed_cursor")
            ids = array("q")
            ids.frombytes(snap["post_ids"])
            hearts = comments = None
        end = min(len(ids), offset + fchannel.FEED_MAX)
        ps = _feed_rows(con, v, ids[offset:end])
        if len(ps) < fchannel.FEED_MAX and end < len(ids):
            # Skip posts taken down since the snapshot. Fill the resulting gap in one batch.
            need = fchannel.FEED_MAX - len(ps)
            extra = _feed_rows(con, v, ids[end:], need)
            end = end + extra[-1]["feed_index"] + 1 if len(extra) == need else len(ids)
            ps.extend(extra)
        posts = _feed_cards(con, v, ps, hearts, comments)
        more = end < len(ids)
        if more and cursor is None:
            account = _feed_account(con, v.id)
    if more and cursor is None:
        token = _save_feed(con, v.id, order, ids, account)
    return {"posts": posts, "cursor": f"{token}.{end}" if more else None}


def feed_post(con, v: Viewer, pid: int) -> dict:
    if not 0 < pid < 1 << 63:
        raise ApiError("not_found")
    with tx(con, write=False):
        ps = _feed_rows(con, v, [pid])
        if not ps:
            raise ApiError("not_found")
        return _feed_cards(con, v, ps)[0]


def feed(con, v: Viewer, before: int | None = None, *, order: str = "for_you") -> list[dict]:
    """The first page, or the channel's chronological page before a Telegram message."""
    if order == "for_you" and before is None:
        with tx(con, write=False):
            ids, hearts, comments = _feed_order(con, v, order)
            return _feed_cards(con, v, _feed_rows(con, v, ids[:fchannel.FEED_MAX]), hearts, comments)
    cursor = before if isinstance(before, int) and before > 0 else (1 << 63) - 1
    # Each side contributes at most a page: the public side walks its message index, instead of sorting the whole
    # channel's history on every poll. UNION deduplicates my live posts before the final page limit.
    ps = rows(con, """SELECT * FROM fchan_posts WHERE id IN (
        SELECT id FROM (SELECT id FROM fchan_posts WHERE status = 'live' AND tg_msg > 0 AND tg_msg < ?
            ORDER BY tg_msg DESC, id DESC LIMIT ?)
        UNION
        SELECT id FROM (SELECT id FROM fchan_posts WHERE user_id = ? AND status != 'gone'
            AND COALESCE(NULLIF(tg_msg, 0), 1 << 62) < ?
            ORDER BY COALESCE(NULLIF(tg_msg, 0), 1 << 62) DESC, id DESC LIMIT ?)
        ) AND COALESCE(help_until, 1 << 62) > ? ORDER BY COALESCE(NULLIF(tg_msg, 0), 1 << 62) DESC, id DESC LIMIT ?""",
              cursor, fchannel.FEED_MAX, v.id, cursor, fchannel.FEED_MAX, core.now(), fchannel.FEED_MAX)
    return _feed_cards(con, v, ps)


def _feed_cards(con, v: Viewer, ps, hearts=None, comments=None) -> list[dict]:
    ids = {p["user_id"] for p in ps if not p["anon"]}
    who = {p["id"]: p for p in rows(con, f"{PERSON} WHERE u.id IN ({','.join('?' * len(ids))})", *ids)} if ids else {}
    # people for students alone (a guest: none); never under an anonymous post: its author's face among them, or left
    # out of them, would tell
    faces = _faces(con, [p["id"] for p in ps if p["comments"] and not p["anon"]]) if v.student else {}
    own = {p["id"] for p in ps if p["user_id"] == v.id}
    pics = _photos(con, [p["id"] for p in ps], own)
    live = {p["id"] for p in ps if p["status"] == "live" and (p["tg_msg"] or 0) > 0}
    helps = _coming(con, v, [p for p in ps if p["help_until"]])
    polls = _polls(con, v, [p["id"] for p in ps])
    edits = _edit_marks(con, own & live)
    hearts, comments = hearts or {}, comments or {}
    hearts.update(_feed_hearts(con, sorted(live - hearts.keys()), v.id))
    comments.update(_feed_comments(con, [p["id"] for p in ps if p["id"] not in comments and (p["comments"] or p["id"] in live)]))
    out = []
    for p in ps:
        heart, discussion = hearts.get(p["id"]), comments.get(p["id"])
        a = None if p["anon"] else who.get(p["user_id"])  # an anonymous row never reads its author's person
        # at: when it went out (posted_at), never when it was written: a held anonymous post's writing time is the
        # author's moment in the app; mine not out yet: when I wrote it
        out.append({"id": p["id"], "body": p["body"], "status": p["status"], "at": p["posted_at"] or p["created_at"], "msg": p["tg_msg"] or None, "anon": bool(p["anon"]), "nick": _nick(p),
             "sign": _anon_sign(p) if p["anon"] else p["sign"] or (short_name(a) if a else "?"), "person": person_ref(a) if a else None,
             "mine": p["user_id"] == v.id, "photos": pics.get(p["id"], []),
             # changed by its author since it went out (a mark only: never when, a moment of an anonymous author's);
             # my own edit still waiting for a moderator, or one a moderator declined lately: to me alone
             "edited": bool(p["edited_at"]), **({"edit": edits[p["id"]]} if p["id"] in edits else {}),
             # the comments: the students' count, and where the link opens the thread: the newest, or the bot's first with none yet
             "comments": p["comments"], "thread": ((discussion["newest"] if p["comments"] and discussion else None) or p["rules_msg"]) if p["tg_msg"] else None,
             # the app's reactions: picks and pick; hearts (all of them) and hearted (any of mine) for builds before them
             **_reactions(heart),
             # Telegram's side of the post: the latest commenters' faces (app students only), its top reactions
             "faces": faces.get(p["id"], []), "reactions": _top(p["reactions"]),
             **({"help": helps[p["id"]]} if p["id"] in helps else {}),
             **({"poll": polls[p["id"]]} if p["id"] in polls else {}),
             "hot": bool(discussion and (p["comments"] >= HOT and discussion["busy"] >= HOT
                     or p["id"] in live and discussion["talked"] >= TALK_MIN)),  # being discussed (one label, in place): a busy hour, or several people over the day
             # my own held post: the AI passed it to a person (why != 'check': not still being checked), or its look is
             # clearly over with no answer (the moderators' queue has it then too: CHECK_OVER); nobody else's
             "human": p["user_id"] == v.id and p["status"] == "held" and (p["why"] != "check" or p["created_at"] < core.now() - CHECK_OVER),
             # why my held post waits, to me alone (it survives a reload): I sent it to a moderator, it has photos and
             # is anonymous, or the AI's own words (reason, its tip, the piece it stopped at) once it gave them
             **({"review": _review(p)} if p["user_id"] == v.id and p["status"] == "held" and p["why"] != "check" else {})})
    return out


def _reactions(h: dict | None) -> dict:
    """A card's reactions (types.ts ChannelPost): picks, pick, and the older builds' hearts and hearted."""
    return {"picks": h["picks"], "pick": h["pick"], "hearts": h["n"], "hearted": h["pick"] is not None} if h else \
        {"picks": [], "pick": None, "hearts": 0, "hearted": False}


def set_reaction(con, v: Viewer, pid: int, emoji: object) -> dict:
    """My reaction on a post live in the channel: one of REACTIONS (replacing mine), or None to take it back. Any
    student's, my own and an anonymous one's too (refusing the author's would tell who wrote it)."""
    need_student(v)
    if emoji == "❤":  # the heart without its emoji selector (some keyboards): the same heart
        emoji = REACTIONS[0]
    if emoji is not None and emoji not in REACTIONS or not 0 < pid < 1 << 63:
        raise ApiError("bad_input")
    with tx(con):
        if not one(con, "SELECT 1 FROM students WHERE user_id = ? AND manual = 0", v.id):
            raise ApiError("need_student")
        if not one(con, "SELECT 1 FROM fchan_posts WHERE id = ? AND status = 'live' AND tg_msg > 0", pid):
            raise ApiError("not_found")
        if emoji is None:
            con.execute("DELETE FROM fchan_hearts WHERE post_id = ? AND user_id = ?", (pid, v.id))
        else:
            con.execute("""INSERT INTO fchan_hearts (post_id, user_id, emoji) VALUES (?, ?, ?)
                ON CONFLICT (post_id, user_id) DO UPDATE SET emoji = excluded.emoji""", (pid, v.id, emoji))
        return _reactions(_feed_hearts(con, [pid], v.id).get(pid))


def set_heart(con, v: Viewer, pid: int, picked: bool) -> dict:
    """Builds before reactions: a heart, unless I reacted already (kept); off takes back whatever I picked."""
    if not isinstance(picked, bool):
        raise ApiError("bad_input")
    mine = picked and 0 < pid < 1 << 63 and one(con, "SELECT emoji FROM fchan_hearts WHERE post_id = ? AND user_id = ?", pid, v.id)
    got = set_reaction(con, v, pid, (mine[0] if mine else REACTIONS[0]) if picked else None)
    return {"hearts": got["hearts"], "hearted": got["hearted"]}


def visit(con, v: Viewer) -> dict:
    return dict(one(con, """SELECT forum_seen_msg AS seen, (SELECT COALESCE(MAX(tg_msg), 0) FROM fchan_posts
        WHERE status = 'live' AND tg_msg > 0) AS latest FROM users WHERE id = ?""", v.id))


def mark_seen(con, v: Viewer, msg: int) -> None:
    if type(msg) is not int or not 0 < msg < 1 << 63:
        raise ApiError("bad_input")
    with tx(con):
        if not one(con, "SELECT 1 FROM fchan_posts WHERE status = 'live' AND tg_msg = ?", msg):
            raise ApiError("not_found")
        con.execute("UPDATE users SET forum_seen_msg = MAX(forum_seen_msg, ?) WHERE id = ?", (msg, v.id))


def _review(p) -> dict:
    kind = "appeal" if p["appealed_at"] else "photo" if p["why"] == "photo" else "tg" if p["why"] == "tgno" else "poll" if p["why"] == "poll" else "ai"
    ex = {"quote": p["ai_quote"], "reason": p["ai_reason"], "fix": p["ai_fix"]} if p["ai_reason"] else None
    return {"kind": kind, "explain": ex}


HOT = 5  # comments in the last hour that make a post "being discussed" (the feed's label)


TALK_MIN, TALK_AGE = 3, 86400  # distinct commenters in the last day; the signed author is left out


def _faces(con, ids: list[int]) -> dict[int, list[dict]]:
    """The newest FACES distinct commenters of each post, one query for all of them: students of the app alone (a
    stranger's comment never gets here) who agreed to the policy that says so (CONSENT in their version; staff
    too), not banned, comments still in Telegram; a deleted account's rows went with it. Rows are kept either way: a
    face shows once its owner agrees. A face is an avatar and nothing more (no id, no name: who is there, not a list)."""
    from .account import CONSENT, CONSENT_VOL  # here: account imports this module
    if not ids:
        return {}
    got = rows(con, f"""SELECT f.post_id, {PERSON_COLS} FROM (SELECT post_id, user_id, ROW_NUMBER() OVER
        (PARTITION BY post_id ORDER BY MAX(at) DESC, user_id) AS n FROM fchan_comments WHERE gone = 0 AND post_id IN ({','.join('?' * len(ids))})
        AND user_id IN (SELECT u.id FROM users u LEFT JOIN students s ON s.user_id = u.id WHERE u.banned_at IS NULL
            AND (s.consent_version IN (?, ?) OR s.consent_version = 'staff' OR u.role IN ('admin', 'moderator')))
        GROUP BY post_id, user_id) f
        JOIN users u ON u.id = f.user_id LEFT JOIN students s ON s.user_id = u.id WHERE f.n <= ? ORDER BY f.post_id, f.n""", *ids, CONSENT, CONSENT + CONSENT_VOL, fchannel.FACES)
    out: dict[int, list[dict]] = {}
    for r in got:
        # name: one letter, the avatar's fallback without a photo (the name the app shows, its first letter)
        out.setdefault(r["post_id"], []).append({"avatar": avatar_of(r), "name": (shown_name(r) or "?")[:1].upper()})
    return out


def _top(raw: str | None) -> list[dict]:
    """The three biggest reactions, as Telegram shows them first."""
    got = json.loads(raw) if raw else {}
    return [{"emoji": k, "n": n} for k, n in sorted(got.items(), key=lambda kv: -kv[1])[:3]]


# the other domains' and the sibling files', imported last: each needs the other's names only when a function runs
from . import core  # noqa: E402
from . import fchannel  # noqa: E402  (its knobs: tests tune them there)
from .fchannel_photos import _photos  # noqa: E402
from .fchannel_polls import _coming, _polls  # noqa: E402
from .fchannel_edits import _edit_marks  # noqa: E402
from .fchannel_bot import _anon_sign  # noqa: E402
