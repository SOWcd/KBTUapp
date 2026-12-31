"""The Forum's feed: its order, pages and cards, reactions, what I saw (fchannel.py is the map)."""
from __future__ import annotations

import json
import re
import secrets
from array import array
from heapq import merge

from .. import ai
from ..db import tx
from .core import ApiError, NOT_BLOCKED, PERSON, PERSON_COLS, Viewer, avatar_of, need_student, one, person_ref, rows, short_name, shown_name
from .fchannel import CHECK_OVER, FEED_MAX, HARM, _nick


FEED_AGE = 15 * 60
FEED_SNAPSHOTS = 12  # per viewer and order
# an ask for help is out of sight once its time is up (expire_help takes it down within the bot's round)
_FEED_VISIBLE = "COALESCE(help_until, 1 << 62) > ? AND (status = 'live' AND tg_msg > 0 OR user_id = ? AND status != 'gone')"


# The app's own reactions (fchan_hearts, the heart first): one emoji per student per post, picking another replaces it.
# Counts and my own pick only, never who. The five are ones Telegram's own reactions have too (the channel's message
# and the app's row read as one set: a helper, Dec 24). ponytail: my pick until the owner names his five; one taken
# out later stays counted on old posts (picks sort it last)
REACTIONS = ("❤️", "\U0001f44d", "\U0001f923", "\U0001f622", "\U0001f525")
_WAS = ("\U0001f602", "\U0001f62e")  # in the set until Dec 24: an app copy from before may still send them


def _feed_hearts(con, ids, uid: int) -> dict:
    """Each post's reactions in one query: n (all of them), picks (per emoji, the set's order) and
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
        COUNT(DISTINCT CASE WHEN c.at > ? AND (p.anon = 1 OR p.org_id IS NOT NULL OR c.user_id != p.user_id) THEN c.user_id END) AS talked
        FROM fchan_comments c JOIN fchan_posts p ON p.id = c.post_id
        WHERE c.gone = 0 AND c.post_id IN (SELECT value FROM json_each(?)) GROUP BY c.post_id""",
        now - 3600, now - TALK_AGE, json.dumps(ids))} if ids else {}


# the founder's and admins' own words under a post, where the thread itself shows their name: a mask or a club's voice
# is an answer like any other, or a post still on top would tell who is behind it
_TEAM = "SELECT id FROM users WHERE is_founder = 1 OR role = 'admin'"
# under the present copy in the group alone, as _uncount: a republished post starts at 0 again, its old rows stay
_COPY = "(SELECT CAST(value AS INTEGER) FROM meta WHERE key = 'fchcopy:' || fchan_posts.tg_msg)"
# +r.status: by the post's index, never through every live reply
_TEAM_SAID = f"""(SELECT COUNT(*) FROM fchan_comments c WHERE c.post_id = fchan_posts.id AND c.gone = 0
        AND c.msg_id > {_COPY} AND c.user_id IN ({_TEAM}))
    + (SELECT COUNT(*) FROM fchan_replies r JOIN fchan_signed s ON s.reply_id = r.id WHERE r.post_id = fchan_posts.id
        AND +r.status = 'live' AND r.tg_msg > {_COPY} AND s.anon = 0 AND s.org_id IS NULL AND s.user_id IN ({_TEAM}))"""


# Public facts alone (and the time, by the caller): a private answer must never move a post, that would tell of it
_UNANSWERED = f"""COALESCE(topic, '') NOT IN ('team', 'mc')
        AND NOT EXISTS (SELECT 1 FROM fchan_tally t WHERE t.post_id = fchan_posts.id AND t.n > 0)
        AND (comments = 0 OR comments <= {_TEAM_SAID})"""
# may its author keep it on top for another day (once a post)? Nor while it has an answer only they see, or one on its way
# the +: by the posts asked for, never through every live one
_CAN_KEEP = f"""+status = 'live' AND +tg_msg > 0 AND keep_until IS NULL AND help_until IS NULL AND {_UNANSWERED}
        AND NOT EXISTS (SELECT 1 FROM fchan_private a WHERE a.post_id = fchan_posts.id AND a.deleted = 0)
        AND NOT EXISTS (SELECT 1 FROM fchan_guarantee g WHERE g.post_id = fchan_posts.id AND g.body IS NOT NULL)
        AND NOT EXISTS (SELECT 1 FROM fchan_replies r WHERE r.post_id = fchan_posts.id AND +r.status = 'live' AND COALESCE(r.tg_msg, 0) <= 0)"""


def keep_day(con, v: Viewer, pid: int) -> dict:
    """My live post nobody answered: another day above the rest, offered in its delete confirmation. No event and no
    mark on the card: the order is all anyone else sees."""
    with tx(con):
        p = one(con, f"SELECT user_id, org_id, posted_at FROM fchan_posts WHERE id = ? AND user_id = ? AND {_CAN_KEEP}", pid, v.id)
        if not p or not club.may_delete(con, v, p["user_id"], p["org_id"]):
            raise ApiError("not_found")
        until = max(core.now(), (p["posted_at"] or 0) + 86400) + 86400
        con.execute("UPDATE fchan_posts SET keep_until = ? WHERE id = ?", (until, pid))
    return {"until": until}


def _feed_order(con, v: Viewer, tag: str | None = None):
    """Unanswered public posts get their first day (keep_day: one more) above the rest, each group newest first. My private slots stay put.
    Only public facts decide the lift, including for a mask; the team's signed words are no answer yet (_TEAM_SAID).
    tag: that topic's alone;
    'mc': the Minecraft server's builds, which the whole feed and the other topics leave out."""
    of = "AND topic = ?" if tag == MC else f"AND topic IS NOT '{MC}'" + (" AND tag = ?" if tag else "")
    now = core.now()
    live = rows(con, f"""SELECT id, tg_msg, CASE WHEN (posted_at > ? OR keep_until > ?) AND posted_at <= ?
        AND COALESCE(help_until, 1 << 62) > ? AND {_UNANSWERED}
        THEN 1 ELSE 0 END AS unanswered FROM fchan_posts WHERE status = 'live' AND tg_msg > 0 {of}
        ORDER BY tg_msg DESC, id DESC LIMIT ?""", now - 86400, now, now, now, *([tag] if tag else []), fchannel.FEED_DEPTH)
    private = rows(con, f"""SELECT id, tg_msg FROM fchan_posts WHERE user_id = ? AND status != 'gone'
        AND (status != 'live' OR COALESCE(tg_msg, 0) <= 0) {of}
        ORDER BY COALESCE(NULLIF(tg_msg, 0), 1 << 62) DESC, id DESC""", v.id, *([tag] if tag else []))

    def channel_order(p):
        return (p["tg_msg"] or (1 << 62), p["id"])
    public = {p["id"] for p in live}
    lifted = iter([p["id"] for p in live if p["unanswered"]] + [p["id"] for p in live if not p["unanswered"]])
    return [next(lifted) if p["id"] in public else p["id"] for p in merge(live, private, key=channel_order, reverse=True)]


def _feed_rows(con, v: Viewer, ids, limit: int = FEED_MAX) -> list:
    if not ids:
        return []
    return rows(con, f"""SELECT p.*, j.key AS feed_index FROM json_each(?) j CROSS JOIN fchan_posts p ON p.id = j.value
        WHERE {_FEED_VISIBLE} AND (p.anon = 1 OR p.org_id IS NOT NULL OR {NOT_BLOCKED.format(u="p.user_id")}) ORDER BY j.key LIMIT ?""",
                json.dumps(list(ids)), core.now(), v.id, v.id, limit)


def _feed_account(con, uid: int) -> int | None:
    student = one(con, "SELECT verified_at FROM students WHERE user_id = ?", uid)
    return student[0] if student else None


def _save_feed(con, uid: int, order: str, ids: list[int], account: int | None) -> str:
    # SQLite shares the short-lived order across web workers. Cards are always read through current visibility.
    # ponytail: up to FEED_DEPTH ids per snapshot (8 B a post, up to FEED_SNAPSHOTS per reader and order, a new one
    # whenever the 30 s poll sees a new post); older ones open by their link. Page by tg_msg to scroll further.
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


def feed_page(con, v: Viewer, order: str, cursor: str | None = None, *, plus: bool = False, tag: str | None = None) -> dict:
    """Freeze ordering across pages, even while hearts, comments and friendships change. tag: one topic's posts (the
    feed's filter), their pages a snapshot of their own."""
    if tag is not None and tag not in POST_TAGS and tag != MC:
        raise ApiError("bad_input", "tag")
    order = f"{order}:{tag}" if tag else order
    with tx(con, write=False):
        if cursor is None:
            ids = _feed_order(con, v, tag)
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
        end = min(len(ids), offset + fchannel.FEED_MAX)
        ps = _feed_rows(con, v, ids[offset:end])
        if len(ps) < fchannel.FEED_MAX and end < len(ids):
            # Skip posts taken down since the snapshot. Fill the resulting gap in one batch.
            need = fchannel.FEED_MAX - len(ps)
            extra = _feed_rows(con, v, ids[end:], need)
            end = end + extra[-1]["feed_index"] + 1 if len(extra) == need else len(ids)
            ps.extend(extra)
        posts = _feed_cards(con, v, ps, plus=plus)
        more = end < len(ids)
        if more and cursor is None:
            account = _feed_account(con, v.id)
    if more and cursor is None:
        token = _save_feed(con, v.id, order, ids, account)
    return {"posts": posts, "cursor": f"{token}.{end}" if more else None}


def feed_post(con, v: Viewer, pid: int, *, plus: bool = False) -> dict:
    if not 0 < pid < 1 << 63:
        raise ApiError("not_found")
    with tx(con, write=False):
        ps = _feed_rows(con, v, [pid])
        if not ps:
            raise ApiError("not_found")
        return _feed_cards(con, v, ps, plus=plus)[0]


def feed_cards(con, v: Viewer, ids: list[int], *, plus: bool = False) -> list[dict]:
    """These posts' cards as this viewer sees them; the ones out of their feed are left out (kbtu/live.py)."""
    return _feed_cards(con, v, _feed_rows(con, v, ids), plus=plus) if ids else []


def _feed_cards(con, v: Viewer, ps, *, plus: bool = False) -> list[dict]:
    ids = {p["user_id"] for p in ps if not p["anon"] and not p["org_id"] and p["topic"] != "team"}  # the team's question: nobody's card
    who = {p["id"]: p for p in rows(con, f"{PERSON} WHERE u.id IN ({','.join('?' * len(ids))})", *ids)} if ids else {}
    clubs = club.voices(con, v, {(p["org_id"], p["user_id"]) for p in ps})
    flame = fchannel_streak.flames(con, v, ids)
    # people for students alone (a guest: none). An anonymous post's too, by the same rule: an author who comments there
    # from Telegram stands as any commenter, as in the thread (left out, their absence would tell)
    faces = _faces(con, v.id, [p["id"] for p in ps if p["comments"]]) if v.student else {}
    own = {p["id"] for p in ps if p["user_id"] == v.id}
    pics = _photos(con, [p["id"] for p in ps], own)
    live = {p["id"] for p in ps if p["status"] == "live" and (p["tg_msg"] or 0) > 0}
    helps = _coming(con, v, [p for p in ps if p["help_until"]])
    polls = _polls(con, v, [p["id"] for p in ps])
    edits = _edit_marks(con, own & live)
    keep = {r["id"] for r in rows(con, f"SELECT id FROM fchan_posts WHERE id IN (SELECT value FROM json_each(?)) AND {_CAN_KEEP}",
                                  json.dumps(sorted(own & live)))} if own & live else set()
    hearts = _feed_hearts(con, sorted(live), v.id)
    comments = _feed_comments(con, [p["id"] for p in ps if p["comments"] or p["id"] in live])
    out = []
    for p in ps:
        heart, discussion = hearts.get(p["id"]), comments.get(p["id"])
        a = None if p["anon"] or p["org_id"] else who.get(p["user_id"])  # an anonymous row never reads its author's person
        # at: when it went out (posted_at), never when it was written: a held anonymous post's writing time is the
        # author's moment in the app; mine not out yet: when I wrote it
        out.append({"id": p["id"], "body": p["body"], "status": p["status"], "at": p["posted_at"] or p["created_at"], "msg": p["tg_msg"] or None, "anon": bool(p["anon"]), "nick": _nick(p), "topic": p["topic"], "tag": p["tag"],
             "lang": ai.forum_lang(p["body"]) if p["id"] in live else None,
             "sign": _anon_sign(p) if p["anon"] else p["sign"] or (short_name(a) if a else "?"), "person": person_ref(a) if a else None, **({"flame": flame[a["id"]]} if a and a["id"] in flame else {}), **clubs.get((p["org_id"], p["user_id"]), {}),
             "mine": p["user_id"] == v.id, **({"canKeep": True} if p["id"] in keep else {}), **({"sensitive": bool(p["sensitive"])} if plus and p["user_id"] == v.id else {}), "photos": pics.get(p["id"], []),
             # changed by its author since it went out (a mark only: never when, a moment of an anonymous author's);
             # my own edit still waiting for a moderator, or one a moderator declined lately: to me alone
             "edited": bool(p["edited_at"]), **({"edit": edits[p["id"]]} if p["id"] in edits else {}),
             # the comments: the students' count, and where the link opens the thread: the newest, or the bot's first with none yet
             "comments": p["comments"], "thread": ((discussion["newest"] if p["comments"] and discussion else None) or p["rules_msg"]) if p["tg_msg"] else None,
             # the app's reactions: picks and pick; hearts (all of them) and hearted (any of mine) for builds before them
             **_reactions(heart),
             # the latest commenters' faces and masks (_faces), Telegram's top reactions
             "faces": faces.get(p["id"], []), "reactions": _top(p["reactions"]),
             **({"help": helps[p["id"]]} if p["id"] in helps else {}),
             **({"poll": polls[p["id"]]} if p["id"] in polls else {}),
             "hot": bool(discussion and (p["comments"] >= HOT and discussion["busy"] >= HOT
                     or p["id"] in live and discussion["talked"] >= TALK_MIN)),  # being discussed (one label, in place): a busy hour, or several people over the day
             # my own post a moderator is to look at: held (from before posts went out at once, a refused or lost send), or
             # hidden by the AI; nobody else's
             "human": (human := p["user_id"] == v.id and (p["status"] == "held" and (p["why"] != "check" or p["created_at"] < core.now() - CHECK_OVER)
                                                          or p["status"] == "hidden" and p["why"] in HARM)),
             # why, to me alone (it survives a reload): the harm the AI named, I sent it to a moderator, or the AI's own
             # words (reason, its tip, the piece it stopped at) once it gave them
             **({"review": _review(p)} if human and p["why"] != "check" else {})})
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
    if emoji is not None and emoji not in REACTIONS + _WAS or not 0 < pid < 1 << 63:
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
    # the tab's dot is the whole feed's: a build lights nothing for those who do not play
    return dict(one(con, f"""SELECT forum_seen_msg AS seen, (SELECT COALESCE(MAX(tg_msg), 0) FROM fchan_posts
        WHERE status = 'live' AND tg_msg > 0 AND topic IS NOT '{MC}') AS latest FROM users WHERE id = ?""", v.id))


def mark_seen(con, v: Viewer, msg: int) -> None:
    if type(msg) is not int or not 0 < msg < 1 << 63:
        raise ApiError("bad_input")
    with tx(con):
        if not one(con, "SELECT 1 FROM fchan_posts WHERE status = 'live' AND tg_msg = ?", msg):
            raise ApiError("not_found")
        con.execute("UPDATE users SET forum_seen_msg = MAX(forum_seen_msg, ?) WHERE id = ?", (msg, v.id))
        fchannel_notices.opened(con, v.id)


def _review(p) -> dict:
    kind = "appeal" if p["appealed_at"] else p["why"] if p["why"] in HARM else "photo" if p["why"] == "photo" else "tg" if p["why"] == "tgno" else "poll" if p["why"] == "poll" else "ai"
    ex = {"quote": p["ai_quote"], "reason": p["ai_reason"], "fix": p["ai_fix"]} if p["ai_reason"] else None
    return {"kind": kind, "explain": ex}


HOT = 5  # comments in the last hour that make a post "being discussed" (the feed's label)


TALK_MIN, TALK_AGE = 3, 86400  # distinct commenters in the last day; the signed author is left out


def _faces(con, uid: int, ids: list[int]) -> dict[int, list[dict]]:
    """The newest FACES commenters of each post, one query for all of them: what the thread shows this student (uid)
    anyway, comments from Telegram and from the app that are out, and nothing it does not. Private answers are another
    table's; the post's author answering as its mask is not in the count, so not here either.
    A mask is told by its nick alone, never by its account: one per nick, blank for everyone, me too. It stays whatever
    happens to its account (a ban, my block, a consent), and the same person's signed comments are a face of their own:
    a mask that came, went or merged with a face would tell whose it is. The order is the messages' in the group, which
    everyone sees there.
    A signed face: students of the app alone who agreed to the current policy, a Telegram comment's for TG_KEEP days (as
    its words: the privacy policy, section 5); not a banned one's, nor one's I blocked. A face shows once its owner agrees. (EXISTS looks up each
    commenter; IN (SELECT ...) walked every user for every phone a heart woke.) A face is an avatar and nothing more (no
    id, no name: who is there, not a list)."""
    from .account import CONSENT  # here: account imports this module
    if not ids:
        return {}
    # Unary + leaves the page's post_id index eligible without walking all live replies.
    these = json.dumps(ids)
    got = rows(con, f"""WITH said AS (
            SELECT post_id, user_id AS uid, NULL AS a, NULL AS n, NULL AS org, msg_id AS msg FROM fchan_comments
                WHERE post_id IN (SELECT value FROM json_each(?)) AND gone = 0 AND photo_hidden = 0 AND at >= ?
            UNION ALL SELECT r.post_id, CASE WHEN s.anon = 0 AND s.org_id IS NULL THEN s.user_id END, CASE WHEN s.anon = 1 THEN s.nick_a END,
                CASE WHEN s.anon = 1 THEN s.nick_n END, s.org_id, r.tg_msg FROM fchan_replies r JOIN fchan_signed s ON s.reply_id = r.id
                WHERE r.post_id IN (SELECT value FROM json_each(?)) AND +r.status = 'live' AND r.tg_msg > 0)
        SELECT f.post_id, f.uid, f.org, {PERSON_COLS} FROM (SELECT post_id, uid, org, ROW_NUMBER() OVER (PARTITION BY post_id ORDER BY MAX(msg) DESC) AS place
            FROM said WHERE uid IS NULL OR {NOT_BLOCKED.format(u='said.uid')}
            AND EXISTS (SELECT 1 FROM users u LEFT JOIN students s ON s.user_id = u.id WHERE u.id = said.uid AND u.banned_at IS NULL
                AND ((s.manual = 0 AND s.consent_version = ?) OR u.policy_version = ?))
            GROUP BY post_id, uid, a, n, org) f
        LEFT JOIN users u ON u.id = f.uid LEFT JOIN students s ON s.user_id = u.id WHERE f.place <= ? ORDER BY f.post_id, f.place""",
               these, core.now() - fchannel.TG_KEEP * 86400, these, uid, CONSENT, CONSENT, fchannel.FACES)
    out: dict[int, list[dict]] = {}
    logos = {o: x["org"] for (o, _), x in club.voices(con, Viewer(0, "user", False), {(r["org"], 0) for r in got}).items()}
    for r in got:
        if org := logos.get(r["org"]):  # a club's answer: its picture, as the thread shows it
            out.setdefault(r["post_id"], []).append({"avatar": org["logo"], "name": org["name"][:1].upper(), "birthdayToday": False})
            continue
        # name: one letter, the avatar's fallback without a photo (the name the app shows, its first letter); a mask: none
        out.setdefault(r["post_id"], []).append({"avatar": None, "name": "", "birthdayToday": False} if r["uid"] is None else
            {"avatar": avatar_of(r), "name": (shown_name(r) or "?")[:1].upper(), "birthdayToday": core.birthday_today(r["birth_date"])})
    return out


def _top(raw: str | None) -> list[dict]:
    """The three biggest reactions, as Telegram shows them first."""
    got = json.loads(raw) if raw else {}
    return [{"emoji": k, "n": n} for k, n in sorted(got.items(), key=lambda kv: -kv[1])[:3]]


# the other domains' and the sibling files', imported last: each needs the other's names only when a function runs
from . import core, fchannel_notices, fchannel_streak  # noqa: E402
from . import fchannel_club as club  # noqa: E402
from . import fchannel  # noqa: E402  (its knobs: tests tune them there)
from .fchannel_photos import _photos  # noqa: E402
from .fchannel_polls import _coming, _polls  # noqa: E402
from .fchannel_edits import _edit_marks  # noqa: E402
from .fchannel_bot import _anon_sign  # noqa: E402
from .fchannel_post import MC  # noqa: E402
from ..ai import POST_TAGS  # noqa: E402
