"""The forum channel. A Microsoft-verified student writes a post in
the app, under their name or anonymously; the bot publishes it in the public channel (FORUM_CHANNEL), where the
comments happen in its Telegram discussion group (tgc.py). One post a day per student. The AI looks first: its exact
OK publishes at once (the bot's next round, seconds); anything else, or an anonymous post aimed at a person, waits for
a moderator. Plain text only: no links, @mentions or phone numbers (the bot is the publisher, nobody pings or doxes
through it). The author deletes, a moderator takes down, a deleted account's posts leave too: all through tg_unpost,
which keeps only the channel's message id. Only the owner reveals an anonymous author, each look in the audit log.

This module is the map; each part lives in its own file beside it, and every name stays importable from here:
- fchannel.py          what the files share: the limits, what a post may say (_clean: links, phones, invisible
                       letters; _meaningful, _repeat), a post's shape, my posts (mine), the knobs tests tune here
- fchannel_digest.py   the Forum's week: Friday's card, counts only (digest_week, its preview)
- fchannel_appeals.py  a refusal sent to a moderator (appeal), the AI's reason asked after (why_post, why_reply, said)
- fchannel_photos.py   photos on a post: the hour's uploads, add_photo, how cards read them, a reported post with
                       photos
- fchannel_polls.py    polls (vote) and asks for help (set_coming, expire_help)
- fchannel_edits.py    my live post edited: edit_reserve, edit_settle, the moderators' queue, the bot's edit in place
- fchannel_replies.py  the anonymous author's replies and signed comments under a post: reserve, settle, send, report
- fchannel_mod.py      moderators: held and recent posts and replies, take-down, undo, republish; the owner's reveal
- fchannel_bot.py      the bot's side (tgc.py): what to send, signatures, sent and lost, the first comment, comments
                       and reactions seen, the sweep, the take-down queue"""
from __future__ import annotations

import difflib
import json
import re
import secrets
import unicodedata
from array import array
from heapq import merge

from .. import texts
from ..db import tx
from .core import ApiError, PERSON, PERSON_COLS, Viewer, avatar_of, need_student, one, person_ref, rows, short_name, shown_name


BODY_MAX = 1000
POSTS_A_GAP, POST_GAP = 2, 10 * 60  # a pace: at most two posts in any ten minutes (no daily cap: nobody reaches one)
CHANNEL_AN_HOUR = 20     # live posts in the channel an hour; past it, a moderator lets the next ones out (a burst can't flood it)
MOD_RECENT = 7 * 86400   # live posts the moderators' list shows, to take one down
COMMENT_GAP = 3 * 3600   # per post, measured from delivery
UNDO_WINDOW = 60         # a moderator's take-down leaves the channel after it: Undo inside keeps the message and its comments
# what Telegram turns into a link or a ping even in plain text, looked for in the text NFKC-normalised (fullwidth
# letters and dots fold to ASCII; the ideographic dots count as dots): a scheme, www., a domain (Latin or IDN labels,
# a Latin TLD or a Cyrillic one Telegram links), an e-mail, @handle, a phone or a card number (+..., a Kazakh 8/7 7xx
# number; ten digits or more in any spacing: _long_number). ponytail: any "word.letters" counts as a domain ("node.js"
# too), since Telegram knows every Latin TLD; a TLD list if students trip on it. The app mirrors these as you type
# (web/src/lib/forumRules.ts); tests/fchannel_rules.json holds the cases both must agree on
_CYR_TLD = "\u0440\u0444|\u0440\u0443\u0441|\u043e\u043d\u043b\u0430\u0439\u043d|\u0441\u0430\u0439\u0442|\u043e\u0440\u0433|\u043a\u043e\u043c|\u043c\u043e\u0441\u043a\u0432\u0430|\u049b\u0430\u0437|\u0431\u0435\u043b|\u0443\u043a\u0440|\u0441\u0440\u0431|\u0434\u0435\u0442\u0438"
LINKY = re.compile(r"(?i)(\b[a-z][a-z0-9+.-]*://|\bwww\.|\b[^\W_][\w-]*(\.[^\W_][\w-]*)*\.(?:[a-z]{2,}|" + _CYR_TLD + r")\b|@\w{3,}"
                   r"|\+\d[\d\s().-]{7,}\d|\b[78][\s(.-]*\d{3}[\s).-]*\d{3}[\s.-]*\d{2}[\s.-]*\d{2}\b)")
# a link disguised so Telegram won't make it one but a reader still can ("https ://www .instagram. com/reel/..."):
# a scheme or www. with spaces, a TLD before a slash, a known site's name with a spaced dot, "dot com",
# a bracketed dot ("x[.]com" reads as a dot, then LINKY). ponytail: lists, not every TLD; the AI is told too
_TLDS = "com|ru|kz|org|net|io|me|ly|gg|app|xyz|link|site|info|tv|co|be|to|dev|ai|su|uk|us|cc|pro|online|store|shop"
_SITES = "t|telegram|tg|instagram|insta|tiktok|youtube|youtu|wa|vk|discord|x|twitter|facebook|fb|threads|linktr|bit|clck|vm"
SPACED = re.compile(r"(?i)\b[a-z]{3,6}\s*:\s*/\s*/|\bwww\s*[.,]|[.,]\s*(?:" + _TLDS + r")\s*/|\b(?:" + _SITES + r")\s*[.,]\s*(?:"
                    + _TLDS + r")\b|\b(?:dot|\u0442\u043e\u0447\u043a\u0430|\u0442\u0447\u043a)\s*(?:" + _TLDS + r")\b")
BRACKET_DOT = re.compile(r"(?i)\s*[\[({]\s*(?:\.|dot|\u0442\u043e\u0447\u043a\u0430)\s*[\])}]\s*")
DIGITS = re.compile(r"\d(?:[\s-]?\d){9,}")  # ten digits or more, one space or dash between any two
SUM = re.compile(r"[1-9]\d{0,2}(?:\s\d{3})*\s\d00")  # a sum in thousands, round to the hundred ("15 000", "12 500", "1 500 000")
MONEY = re.compile(r"\s*(?:\u20b8|\u0442\u0433|\u0442\u0435\u043d\u0433|tg\b|kzt\b)", re.I)  # tenge right after it


def _long_number(s: str) -> bool:
    """A phone or a card: ten digits or more in a run, unless it is a price: one round sum or a range of two ("10 000-15 000
    \u0442\u0433"), each under ten digits, twelve at most in all (a card is 16), with the tenge right after. A date's dots and a time's colons break a run anyway.
    ponytail: a phone shaped as such a range with tenge after it ("8 700-1 234 500 \u0442\u0433") still passes; the AI looks too"""
    for m in DIGITS.finditer(s):
        parts = m[0].split("-")
        if not (len(parts) <= 2 and sum(c.isdigit() for c in m[0]) <= 12 and all(SUM.fullmatch(x) and sum(c.isdigit() for c in x) < 10 for x in parts) and MONEY.match(s, m.end())):
            return True
    return False


DOTS = str.maketrans({"\u3002": ".", "\uff61": ".", "\uff0e": "."})
FILLERS = {"\u034f", "\u115f", "\u1160", "\u3164", "\uffa0"}  # invisible letters a model reads and a moderator doesn't see
ZWJ = "\u200d"   # kept in the words (emoji families, flags); out of the text the link check reads
SIGNED = "\u2212\u2500\u2501\u2796\u30fc"  # with every dash (Pd), what reads as one: minus, box lines, heavy minus, the long vowel mark. A last line like a "- Name L." signature (it reads as one) (read NFKC: fullwidth, small dashes fold)


def _visible(c: str) -> bool:
    """Not a format, private-use or unassigned character (tag letters, zero-width and direction marks), not a filler
    letter, not an ideographic variation selector: what can hide words from the check and the moderators."""
    return c == ZWJ or (unicodedata.category(c) not in ("Cf", "Co", "Cn") and c not in FILLERS and not "\U000e0100" <= c <= "\U000e01ef")


def _linky(s: str) -> bool:
    """A link, a mention or a phone in it, as Telegram or a reader would see one."""
    seen = BRACKET_DOT.sub(".", unicodedata.normalize("NFKC", s.replace(ZWJ, "")).translate(DOTS))
    return bool(LINKY.search(seen) or SPACED.search(seen) or _long_number(seen))


def _clean(raw: object) -> str:
    """The words as published and as the AI reads them: invisible characters out, lines trimmed; refused with a link,
    a mention, a phone or a signature-like last line (an anonymous post posing as a named one)."""
    s = "".join(c for c in str(raw or "") if _visible(c) or c == "\n")
    s = "\n".join(line.rstrip() for line in s.strip().splitlines())
    s = re.sub(r"\n{3,}", "\n\n", s)
    if not 2 <= len(s) <= BODY_MAX:
        raise ApiError("bad_input")
    if _linky(s):
        raise ApiError("bad_input", "links")
    last = unicodedata.normalize("NFKC", s.rsplit("\n", 1)[1].replace(ZWJ, "")).lstrip() if "\n" in s else ""
    if last and (unicodedata.category(last[0]) == "Pd" or last[0] in SIGNED):
        raise ApiError("bad_input", "signature")
    return s


# A cheap gate for text without a plausible word. One word can be a whole post, so leave borderline noise to the AI.
# For this and the repeat check, squeeze runs of the same letter ("\u0444\u0440\u0440\u0440" becomes "\u0444\u0440").
VOWELS = set("aeiouy\u0430\u0435\u0451\u0438\u043e\u0443\u044b\u044d\u044e\u044f\u04d9\u04e9\u04af\u04b1\u0456")  # Latin, Russian, Kazakh
SAME_DAYS, SAME_AT = 7, 0.9


def _squeeze(s: str) -> list[str]:
    """The post's words as letters only, lower case, each run of one letter as one."""
    return [re.sub(r"(.)\1+", r"\1", w) for w in re.findall(r"[^\W\d_]+", s.lower())]


def _meaningful(s: str) -> bool:
    return any(len(w) >= 3 or (len(w) == 2 and VOWELS.intersection(w)) for w in _squeeze(s))


def _repeat(con, uid: int, text: str, skip: int = 0) -> bool:
    """The same words (or nearly) as one of my posts this week, still up or waiting (skip: the post being edited)."""
    me = " ".join(_squeeze(text))
    return any(difflib.SequenceMatcher(None, me, " ".join(_squeeze(p["body"]))).ratio() >= SAME_AT for p in rows(con,
        "SELECT body FROM fchan_posts WHERE user_id = ? AND status != 'gone' AND created_at > ? AND id != ? ORDER BY id DESC LIMIT 20", uid, core.now() - SAME_DAYS * 86400, skip))


def _nick(p) -> list[int] | None:
    """An anonymous post's nick as indexes (the app words it in its language); None for one from before nicks."""
    return [p["nick_a"], p["nick_n"]] if p["anon"] and p["nick_a"] is not None else None


def _mod_at(anon: bool, at: int, posted: int | None = None) -> int:
    """When, as moderators see it: an anonymous author's own moment (writing, editing) only to the hour, as the feed never
    shows it; once out, when it went out (the channel shows that to everyone). Queues still sort by id."""
    return at if not anon else posted or at - at % 3600  # Almaty is UTC+5: the UTC hour is its hour


def _shape(p) -> dict:
    return {"id": p["id"], "body": p["body"], "anon": bool(p["anon"]), "nick": _nick(p), "status": p["status"], "at": p["created_at"]}


def mine(con, v: Viewer) -> list[dict]:
    """My posts, newest first: published, under review, removed (the ones I deleted are gone)."""
    need_student(v)
    ps = rows(con, "SELECT * FROM fchan_posts WHERE user_id = ? AND status != 'gone' ORDER BY id DESC LIMIT 30", v.id)
    pics = _photos(con, [p["id"] for p in ps])
    polls = _poll_texts(con, [p["id"] for p in ps])
    return [_shape(p) | polls.get(p["id"], {}) | {"photos": pics.get(p["id"], [])} for p in ps]


def _poll_texts(con, ids) -> dict[int, dict]:
    """The polls among these posts as their author and the moderators read them: {"poll": {options, days}}, no votes."""
    return {r["post_id"]: {"poll": {"options": json.loads(r["options"]), "days": r["days"]}} for r in rows(con,
            "SELECT post_id, options, days FROM fchan_polls WHERE post_id IN (SELECT value FROM json_each(?))", json.dumps(list(ids)))}


FEED_MAX = 50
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


# tuned by tests through this module (PHOTO_UPLOADS): the files beside it read it here when a function runs
# read by several of the files (CHECK_OVER)
PHOTO_UPLOADS = 12      # uploads an hour on no post yet (the decode is the costly part): past it, wait
CHECK_OVER = 60       # a post still 'check' this long after it was written got no AI answer: a moderator's now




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


FACES = 10  # the newest commenters a card has room for at most (the card shows as many as fit)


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


def _next_id(con, table: str) -> int:
    """Keep the last reservation even when erasure deletes the highest row during screening."""
    return one(con, f"""INSERT INTO meta (key, value) VALUES (?, (SELECT COALESCE(MAX(id), 0) + 1 FROM {table}))
        ON CONFLICT(key) DO UPDATE SET value = MAX(CAST(meta.value AS INTEGER) + 1, CAST(excluded.value AS INTEGER))
        RETURNING CAST(value AS INTEGER)""", f"last:{table}")[0]


def reserve(con, v: Viewer, body: dict) -> tuple[int, str]:
    """A new post, held ('check') before the AI is asked, the pace counted in the same transaction (posts
    sent at the same moment can't all pass it, nor all cost the AI a look). settle() puts the verdict on it."""
    need_student(v)
    anon, hours = body.get("anon", False), body.get("help")
    if not isinstance(anon, bool) or hours is not None and (type(hours) is not int or hours not in HELP_HOURS):
        raise ApiError("bad_input")
    if hours and anon:  # an ask for help is signed: who's coming shows to its author, never to a mask
        raise ApiError("bad_input", "help_anon")
    pics = _pics(body)
    text = _clean(body.get("body"))
    poll = _poll_in(body["poll"]) if body.get("poll") is not None else None
    if poll and (pics or hours or len(text) > QUESTION_MAX):  # a poll is the question and its options alone
        raise ApiError("bad_input", "poll")
    if pics and len(text) > CAPTION_MAX:  # a caption: Telegram's 1024 with the signature under it
        raise ApiError("bad_input", "long")
    if not _meaningful(text):
        raise ApiError("bad_input", "short")
    with tx(con):
        core.need_current_student(con, v)
        if poll and one(con, """SELECT COUNT(*) FROM fchan_polls q JOIN fchan_posts p ON p.id = q.post_id
                WHERE p.user_id = ? AND p.created_at > ?""", v.id, core.now() - 86400)[0] >= POLLS_A_DAY:
            raise ApiError("rate_limited", "polls")
        # the pace: two in any ten minutes; a post the AI called noise doesn't count (its author rewrites it now: told
        # why, ChannelCompose gives the words back); an ad does, and so does one I deleted myself (a
        # delete refunds nothing, else post-delete-post floods the channel)
        if nxt := next_post(con, v.id):
            raise ApiError("rate_limited", "posts", {"retry": nxt})
        if _repeat(con, v.id, text):
            raise ApiError("bad_input", "duplicate")
        sign = None if anon else signature(one(con, PERSON + " WHERE u.id = ?", v.id))
        a, n = pick_nick(con) if anon else (None, None)
        pid = _next_id(con, "fchan_posts")
        con.execute("INSERT INTO fchan_posts (id, user_id, body, anon, status, why, created_at, sign, nick_a, nick_n, help_until) VALUES (?, ?, ?, ?, 'held', 'check', ?, ?, ?, ?, ?)",
                    (pid, v.id, text, int(anon), core.now(), sign, a, n, core.now() + hours * 3600 if hours else None))
        _attach(con, v.id, pid, pics)
        if poll:
            con.execute("INSERT INTO fchan_polls (post_id, options, days) VALUES (?, ?, ?)", (pid, json.dumps(poll[0], ensure_ascii=False), poll[1]))
            if _linky(words(con, pid, text)):  # the lines together (each passed alone)
                raise ApiError("bad_input", "links")
            return pid, words(con, pid, text)  # the AI reads the options too
        return pid, text


def _pics(body: dict) -> list[int]:
    """The photo ids a post names: up to PHOTOS_MAX distinct ints."""
    pics = body.get("photos") or []
    if not isinstance(pics, list) or len(pics) > PHOTOS_MAX or len(set(pics)) < len(pics) or not all(isinstance(x, int) and not isinstance(x, bool) for x in pics):
        raise ApiError("bad_input")
    return pics


def _attach(con, uid: int, pid: int, pics: list[int]) -> None:
    """My own uploads on no post yet onto this one, in order; they take the post's author (user_id off: one link, the post's)."""
    if pics and one(con, f"SELECT COUNT(*) FROM fchan_photos WHERE user_id = ? AND post_id IS NULL AND id IN ({','.join('?' * len(pics))})", uid, *pics)[0] < len(pics):
        raise ApiError("bad_input", "photos")
    for i, x in enumerate(pics):
        con.execute("UPDATE fchan_photos SET post_id = ?, n = ?, user_id = NULL WHERE id = ?", (pid, i, x))




def next_post(con, uid: int) -> int | None:
    """When I may post again under the pace (two in any ten minutes, an edit counted as a post; one the AI called noise
    doesn't count); None: now."""
    since = core.now() - POST_GAP
    got = [r[0] for r in rows(con, """SELECT created_at FROM fchan_posts WHERE user_id = ? AND created_at > ? AND why IS NOT 'noise'
        UNION ALL SELECT e.created_at FROM fchan_edits e JOIN fchan_posts p ON p.id = e.post_id WHERE p.user_id = ? AND e.created_at > ? AND e.why IS NOT 'noise'
        ORDER BY 1 DESC LIMIT ?""", uid, since, uid, since, POSTS_A_GAP)]
    return got[-1] + POST_GAP if len(got) >= POSTS_A_GAP else None


NICK_FRESH = 800  # a new nick is none of the last this many anonymous posts' (no false links, no drawing another's)


def pick_nick(con) -> tuple[int, int]:
    """A fresh random nick for an anonymous post (texts.NICK_*): secrets over the ones no recent anonymous post holds, the
    same for every author; nothing of the person goes in. ponytail: past NICK_FRESH posts an old one's nick can return"""
    taken = {(r[0], r[1]) for r in rows(con, "SELECT nick_a, nick_n FROM fchan_posts WHERE anon = 1 AND nick_a IS NOT NULL ORDER BY id DESC LIMIT ?", NICK_FRESH)}
    free = [(a, n) for a in range(len(texts.NICK_ADJ)) for n in range(len(texts.NICK_NOUN)) if (a, n) not in taken]
    return secrets.choice(free)


def signature(p) -> str:
    """A signed post's name in the channel, fixed as it's written: the first name and last initial, a nick or not (the
    nick rule: the app's feed shows the nick, the channel the name; posts signed with a nick before it keep
    theirs). Escaped when sent."""
    return short_name(p)


def settle(con, v: Viewer, pid: int, verdict: str | None) -> dict:
    """The AI's word on a reserved post (untouched meanwhile): only 'ok' goes live (the bot's round sends it); 'person'
    (named or not: an accusation goes out under the bot's name), a 'flag' or no answer wait for a moderator, and so does
    anything past the hour's cap."""
    with tx(con):
        p = one(con, "SELECT * FROM fchan_posts WHERE id = ? AND user_id = ?", pid, v.id)
        if not p:
            raise ApiError("not_found")
        if p["status"] == "held" and p["why"] == "check":
            if verdict in ("noise", "ad"):  # no message in it, or an ad: refused, its author told (the route), the words wiped
                con.execute("UPDATE fchan_posts SET status = 'gone', why = ?, body = '', sign = NULL, refused = ? WHERE id = ?",
                            (verdict, _refused(pid, p["body"]), pid))
                # its photos back to me, on no post (Edit or the appeal names them again; unused, swept in the hour)
                con.execute("UPDATE fchan_photos SET user_id = ?, post_id = NULL, created_at = ? WHERE post_id = ?", (p["user_id"], core.now(), pid))
                _poll_off(con, pid)
                return _shape(one(con, "SELECT * FROM fchan_posts WHERE id = ?", pid))
            if verdict == "ok" and _is_poll(con, pid):  # every poll waits for a moderator's yes
                status, why = "held", "poll"
            elif verdict == "ok" and p["anon"] and _has_photos(con, pid):  # the AI can't judge pictures: a person looks first
                status, why = "held", "photo"
            elif verdict == "ok":
                busy = one(con, "SELECT COUNT(*) FROM fchan_posts WHERE status = 'live' AND created_at > ?", core.now() - 3600)[0] >= CHANNEL_AN_HOUR
                status, why = ("held", "busy") if busy else ("live", None)
            else:
                status, why = "held", {"person": "person", "flag": "ai"}.get(verdict or "", "check")
            con.execute("UPDATE fchan_posts SET status = ?, why = ? WHERE id = ?", (status, why, pid))
        return _shape(one(con, "SELECT * FROM fchan_posts WHERE id = ?", pid))


def _refused(pid: int, text: str) -> str:
    """A refused post's words as a hash (the words are wiped): the words given back later must be these (else an
    appeal with other words reaches a moderator labelled with the AI's word on the first ones)."""
    import hashlib
    return hashlib.sha256(f"{pid}\0{text}".encode()).hexdigest()




def _unpost(con, p, why: str, delay: int = 0) -> None:
    """Its channel messages (if it went out: the words, or each photo of an album) to the bot's round: deleted there, or
    edited to a template (a photo to a blank picture)."""
    pics = [r[0] for r in rows(con, "SELECT msg FROM fchan_photos WHERE post_id = ? AND msg > 0", p["id"])]
    for m in dict.fromkeys(([p["tg_msg"]] if p["tg_msg"] else []) + pics):
        con.execute("INSERT OR IGNORE INTO tg_unpost (msg_id, why, at, photo) VALUES (?, ?, ?, ?)", (m, why, core.now() + delay, int(bool(pics))))


def delete(con, v: Viewer, pid: int) -> None:
    """The author takes it down: the words wiped at once, the channel message after it; a wordless row stays for the
    day's count (deleting can't buy another post)."""
    with tx(con):
        p = one(con, "SELECT * FROM fchan_posts WHERE id = ? AND user_id = ? AND status != 'gone'", pid, v.id)
        if not p:
            raise ApiError("not_found")
        _wipe(con, p)


def _wipe(con, p) -> None:
    """The author's take-down (or an ask for help's time up), inside the caller's transaction."""
    pid = p["id"]
    con.execute("DELETE FROM fchan_hearts WHERE post_id = ?", (pid,))
    con.execute("DELETE FROM fchan_coming WHERE post_id = ?", (pid,))
    _poll_off(con, pid)
    _unpost(con, p, "author")
    con.execute("""UPDATE fchan_replies SET status = 'gone', why = 'author', body = '', ai_reason = NULL,
        drop_at = CASE WHEN tg_msg >= 0 THEN ? END WHERE post_id = ?""", (core.now(), pid))
    con.execute("""UPDATE fchan_posts SET status = 'gone', body = '', sign = NULL, why = NULL, tg_msg = NULL, ai_reason = NULL, ai_fix = NULL,
                   ai_quote = NULL, refused = NULL WHERE id = ?""", (pid,))
    con.execute("UPDATE reports SET body = NULL WHERE target = 'fpost' AND target_id = ?", (pid,))  # the reported words go with them
    con.execute("DELETE FROM fchan_photos WHERE post_id = ?", (pid,))  # its photos with the words (their files: the bot's round)
    _edits_off(con, pid)
    _notes_off(con, pid)


def _notes_off(con, pid: int) -> None:
    """The bot's notes to the author about this post: out of the outbox with it, so no row ties
    them to a removed post (a sent one's time would match the channel's)."""
    con.execute("DELETE FROM bot_outbox WHERE kind IN ('fch_posted', 'fch_declined', 'fch_comments') AND ref IN (?, ?, ?)",
                (f"fp:{pid}", f"fd:{pid}", f"fc:{pid}"))


def resigns(con) -> list:
    """A deleted account's named posts still signed with its name in the channel (account.delete_me): (message, words,
    the deleted account's signature), a few a round; one whose post is gone meanwhile leaves the queue."""
    out = []
    for (k,) in rows(con, "SELECT key FROM meta WHERE key >= 'fch_resign:' AND key < 'fch_resign;' LIMIT 5"):
        p = one(con, "SELECT id, body, sign FROM fchan_posts WHERE tg_msg = ? AND status = 'live'", int(k[11:]))
        if p:
            out.append((int(k[11:]), words(con, p["id"], p["body"]), p["sign"], _has_photos(con, p["id"])))
        else:
            resigned(con, int(k[11:]))
    return out


def resigned(con, msg: int) -> None:
    con.execute("DELETE FROM meta WHERE key = ?", (f"fch_resign:{msg}",))


# the other domains' and the sibling files', imported last: each needs the other's names only when a function runs
from . import core  # noqa: E402
from . import fchannel  # noqa: E402  (its knobs: tests tune them there)
# the parts split out of this module (the map above), re-exported: `from .fchannel import X` keeps working
from .fchannel_digest import DIGEST, DIGEST_DAY, DIGEST_HOUR, digest_counts, digest_week, digest_render  # noqa: E402,F401
from .fchannel_digest import digest_preview  # noqa: E402,F401
from .fchannel_appeals import APPEALS_A_DAY, APPEAL_WINDOW, appeals_left, appeal, WHY_OF, why_post  # noqa: E402,F401
from .fchannel_appeals import why_reply, said  # noqa: E402,F401
from .fchannel_photos import PHOTOS_MAX, CAPTION_MAX, PHOTO_FRESH, PHOTO_HIDE_AT, photo_room  # noqa: E402,F401
from .fchannel_photos import PHOTO_RATIO, add_photo, _pic, _photos, _has_photos, pics_gone, reported  # noqa: E402,F401
from .fchannel_polls import POLL_DAYS, POLL_OPTIONS, OPTION_MAX, QUESTION_MAX, POLLS_A_DAY, POLL_SHOWN  # noqa: E402,F401
from .fchannel_polls import OPTION_MARK, _option, _poll_in, _is_poll, words, _polls, vote, _poll_closes  # noqa: E402,F401
from .fchannel_polls import _poll_off, HELP_HOURS, _coming, set_coming, _expired, expire_help  # noqa: E402,F401
from .fchannel_edits import edit_reserve, _edit_shape, edit_settle, _apply_edit, _edits_off, _edit_marks  # noqa: E402,F401
from .fchannel_edits import _edit_pics, edit_mod_queue, edit_mod_decide, edits_due, edit_synced  # noqa: E402,F401
from .fchannel_replies import REPLY_GAP, REPLIES_MORE, COMMENT_LINK, _my_anon_post, _reply_shape  # noqa: E402,F401
from .fchannel_replies import replies, reply_reserve, reply_cap, COMMENTS_DAY, comment_reserve, thread  # noqa: E402,F401
from .fchannel_replies import reply_settle, _drop, reply_delete, _post_off, REPLY_HIDE_AT  # noqa: E402,F401
from .fchannel_replies import reply_reported, replies_to_send, reply_sending, reply_sent, reply_unsend  # noqa: E402,F401
from .fchannel_replies import reply_missing, replies_lost, reply_drops, reply_dropped, reply_drop_later  # noqa: E402,F401
from .fchannel_mod import revealed, mod_queue, mod_decide, _pending, mod_restore, mod_republish, moved  # noqa: E402,F401
from .fchannel_mod import reveal, _reply_mod_shape, reply_mod_queue, _mod_reply, reply_mod_decide  # noqa: E402,F401
from .fchannel_mod import reply_mod_restore  # noqa: E402,F401
from .fchannel_bot import to_send, anon_sign, _marks, anon_mark, _anon_sign, _sign, sending, sent  # noqa: E402,F401
from .fchannel_bot import edit_refused, refused_send, unsend, lost, found, RULES_LATE, rules_due, copied  # noqa: E402,F401
from .fchannel_bot import RULES_TRIES, rules_retry, rules_claim, rules_unclaim, rules_sent, commented  # noqa: E402,F401
from .fchannel_bot import _comment_note, reacted, sweep, unposts, unpost_later, copy_gone, copies  # noqa: E402,F401
from .fchannel_bot import copy_done, unposted  # noqa: E402,F401
