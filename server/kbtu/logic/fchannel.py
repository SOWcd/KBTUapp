"""The forum channel. A Microsoft-verified student writes a post in
the app, under their name or anonymously; the bot publishes it in the public channel (FORUM_CHANNEL), where the
comments happen in its Telegram discussion group (tgc.py). Everything goes out at once (the bot's next round, seconds):
nothing waits for a moderator or the AI. The AI looks after (settle, reply_settle): a threat, someone's private data or
an anonymous author's sexual words about a person (HARM) is hidden at once, its author told why, a moderator may bring it back;
what it only doubts (doubt), or never answered on, stays up with a note in the moderators' queue. Plain text only. No links, @mentions,
phone numbers, short or repeated texts while the switch `free` is off; on (fchannel_free.py), anything goes out and the founder hears
of a doubt at once. The author deletes, a moderator takes down, a deleted account's posts leave too: all through tg_unpost,
which keeps only the channel's message id. Only the owner reveals an anonymous author, each look in the audit log.

This module is the map; each part lives in its own file beside it, and every name stays importable from here:
- fchannel.py          what the files share: the limits, what a post may say (_clean: links, phones, invisible
                       letters; _meaningful, _repeat), a post's shape, the knobs tests tune here
- fchannel_question.py the team's question: once a day a poll from the admin's queue, signed as the app
- fchannel_hot.py      a hot post to students who missed it while the smart notices are off, reactions to the author
- fchannel_notices.py  smart notices (`admin forum-notices`): one post worth joining, when, how often, the holdout
- fchannel_appeals.py  a refusal sent to a moderator (appeal), the AI's reason kept on the row (said)
- fchannel_photos.py   photos on a post: the hour's uploads, add_photo, how cards read them, a reported post with
                       photos
- fchannel_polls.py    polls (vote) and asks for help (set_coming, expire_help)
- fchannel_edits.py    my live post edited (edit), the edits held from before, the bot's edit in place
- fchannel_replies.py  the anonymous author's replies and signed comments under a post: reserve, settle, send, report
- fchannel_club.py     a club's own posts and comments: who may, how a reader sees them, who hears which of the team wrote
- fchannel_free.py     the switches (`admin forum`), the founder's message about a text the AI doubts and its Remove
- fchannel_mod.py      moderators: held and recent posts and replies, take-down, undo, republish; the owner's reveal
- fchannel_bot.py      the bot's side (tgc.py): what to send, signatures, sent and lost, the first comment, comments
                       and reactions seen, the sweep, the take-down queue
- fchannel_post.py     writing a post: reserve and the AI's look after it (settle), nicks and signatures; the author's
                       delete (_wipe) and the channel's take-down queue (_unpost); a deleted account's signatures
- fchannel_feed.py     the feed: For you and New, its pages, one card, reactions, seen marks, commenters' faces"""
from __future__ import annotations

import difflib
import json
import re
import unicodedata

from .core import ApiError, one, rows


BODY_MAX = 1000
HARM = ("threat", "sexual", "private")  # the AI's words that hide a post or a comment at once (the row's why then)
HARM_SQL = "('threat', 'sexual', 'private')"
HID_SQL = f"(r.why IN {HARM_SQL} OR r.why = 'moderator' AND r.note IN {HARM_SQL})"  # a comment (r) the AI hid, a moderator's yes to it included


def doubt(verdict: str, signed: bool) -> str | None:
    """The AI's word (ai.POST_WORDS) as the row keeps it: HARM, a note for the moderators, or None: nothing to look at. Under
    their own name people may tease and insult (no note); sexual words about a person hide at once, signed too (owner, Dec 25)."""
    return {"ok": None, "flag": "ai", **({"person": None} if signed else {})}.get(verdict, verdict)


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


def _clean(raw: object, *, short: bool = False, free: bool = False) -> str:
    """The words as published and as the AI reads them: invisible characters out, lines trimmed; refused with a link,
    a mention, a phone or a signature-like last line (an anonymous post posing as a named one), unless free."""
    s = "".join(c for c in str(raw or "") if (_visible(c) and c != "\x00" and not "\ud800" <= c <= "\udfff") or c == "\n")
    s = "\n".join(line.rstrip() for line in s.strip().splitlines())
    s = re.sub(r"\n{3,}", "\n\n", s)
    if not (0 if short else 1 if free else 2) <= len(s) <= BODY_MAX:
        raise ApiError("bad_input")
    if free:
        return s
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


def _stored_body(text: str) -> str:
    """The post and reply tables require two characters: one more, invisible, after a single one (_clean strips it)."""
    return text.ljust(2, "\u2063")


def _again(con, uid: int, text: str, pics: list[int]) -> bool:
    """The very same post is in already: this is the app's retry of one whose answer was lost."""
    recent = "SELECT id FROM fchan_posts p WHERE user_id = ? AND body = ? AND status != 'gone' AND created_at > ?"
    args = (uid, text, core.now() - AGAIN)
    if not pics:
        return one(con, recent + " AND NOT EXISTS (SELECT 1 FROM fchan_photos f WHERE f.post_id = p.id)", *args) is not None
    p = one(con, recent + " AND id = (SELECT post_id FROM fchan_photos WHERE id = ?)", *args, pics[0])
    return bool(p and [r[0] for r in rows(con, "SELECT id FROM fchan_photos WHERE post_id = ? ORDER BY n", p["id"])] == pics)


def _repeat(con, uid: int, text: str, skip: int = 0) -> bool:
    """The same words (or nearly) as one of my posts this week, still up or waiting (skip: the post being edited)."""
    me = " ".join(_squeeze(text))
    return any(difflib.SequenceMatcher(None, me, " ".join(_squeeze(p["body"]))).ratio() >= SAME_AT for p in rows(con,
        "SELECT body FROM fchan_posts WHERE user_id = ? AND status != 'gone' AND created_at > ? AND id != ? ORDER BY created_at DESC LIMIT 20", uid, core.now() - SAME_DAYS * 86400, skip))


def _nick(p) -> list[int] | None:
    """An anonymous post's nick as indexes (the app words it in its language); None for one from before nicks."""
    return [p["nick_a"], p["nick_n"]] if p["anon"] and p["nick_a"] is not None else None


def _mod_at(anon: bool, at: int, posted: int | None = None) -> int:
    """When, as moderators see it: an anonymous author's own moment (writing, editing) only to the hour, as the feed never
    shows it; once out, when it went out (the channel shows that to everyone). Queues sort by it (fchannel_mod._POST_AT)."""
    return at if not anon else posted or at - at % 3600  # Almaty is UTC+5: the UTC hour is its hour


def _shape(p) -> dict:
    return {"id": p["id"], "body": p["body"], "anon": bool(p["anon"]), "nick": _nick(p), "status": p["status"], "at": p["created_at"]}


def _poll_texts(con, ids) -> dict[int, dict]:
    """The polls among these posts as their author and the moderators read them: {"poll": {options, days}}, no votes."""
    return {r["post_id"]: {"poll": {"options": json.loads(r["options"]), "days": r["days"]}} for r in rows(con,
            "SELECT post_id, options, days FROM fchan_polls WHERE post_id IN (SELECT value FROM json_each(?))", json.dumps(list(ids)))}


# tuned by tests through this module (FEED_MAX, FACES, PHOTO_UPLOADS): the files beside it read them here when a function runs
# read by several of the files (CHECK_OVER)
FEED_MAX = 50
FEED_DEPTH = 1000  # the newest live posts a feed snapshot holds (20 pages): past it the feed ends
FACES = 3  # the newest commenters by a card's count: what a row has room for at 320 px
PHOTO_UPLOADS = 12      # uploads an hour on no post yet (the decode is the costly part): past it, wait
CHECK_OVER = 60       # a row still 'check' (from when the AI looked first) this long after it was written: a moderator's


# the other domains' and the sibling files', imported last: each needs the other's names only when a function runs
from . import core  # noqa: E402
# the parts split out of this module (the map above), re-exported: `from .fchannel import X` keeps working
from .fchannel_hot import hot_round, hot_render  # noqa: E402,F401
from .fchannel_appeals import APPEALS_A_DAY, appeal, said  # noqa: E402,F401
from .fchannel_photos import PHOTOS_MAX, CAPTION_MAX, PHOTO_FRESH, PHOTO_HIDE_AT, photo_room  # noqa: E402,F401
from .fchannel_photos import PHOTO_RATIO, add_photo, _pic, _photos, _has_photos, pics_gone, reported  # noqa: E402,F401
from .fchannel_polls import POLL_DAYS, POLL_OPTIONS, OPTION_MAX, QUESTION_MAX, POLL_SHOWN  # noqa: E402,F401
from .fchannel_polls import OPTION_MARK, _option, _poll_in, _is_poll, words, _polls, vote, _poll_closes  # noqa: E402,F401
from .fchannel_polls import _poll_off, _coming, set_coming, _expired, expire_help  # noqa: E402,F401
from .fchannel_edits import edit, _apply_edit, _edits_off, _edit_marks  # noqa: E402,F401
from .fchannel_edits import _edit_pics, edit_mod_queue, edit_mod_decide, edits_due, edit_due, edit_synced  # noqa: E402,F401
from .fchannel_edits import comment_edit_input, comment_edit_save, comment_edits_due, comment_edit_due, comment_edit_synced  # noqa: E402,F401
from .fchannel_replies import COMMENT_LINK, _my_anon_post, _reply_shape  # noqa: E402,F401
from .fchannel_replies import replies, reply_reserve, comment_reserve, thread  # noqa: E402,F401
from .fchannel_replies import reply_settle, own_reply, _drop, reply_delete, _post_off, REPLY_HIDE_AT  # noqa: E402,F401
from .fchannel_replies import THREAD, reply_report, tg_comment_report, _comment_nick, TG_KEEP, tg_comment_delete, tg_comment_gone, tg_words_forget  # noqa: E402,F401
from .fchannel_replies import reply_reported, replies_to_send, reply_sending, reply_sent, reply_unsend  # noqa: E402,F401
from .fchannel_replies import reply_missing, replies_lost, reply_drops, reply_dropped, reply_drop_later  # noqa: E402,F401
from . import fchannel_club as club  # noqa: E402,F401
from .fchannel_free import AGAIN, FLOOD, SWITCHES, flag, flag_render, flag_tap, guarded, on, switch  # noqa: E402,F401
from .fchannel_mod import revealed, WAITING, NOTED, unconfirm, mod_queue, mod_decide, _pending, mod_restore, mod_republish, moved  # noqa: E402,F401
from .fchannel_mod import reveal, _reply_mod_shape, reply_mod_queue, _mod_reply, reply_mod_decide  # noqa: E402,F401
from .fchannel_mod import reply_mod_restore  # noqa: E402,F401
from .fchannel_bot import to_send, waiting, anon_sign, _marks, anon_mark, _anon_sign, _sign, sending, sent  # noqa: E402,F401
from .fchannel_bot import edit_refused, refused_send, unsend, lost, found, RULES_LATE, rules_due, copied  # noqa: E402,F401
from .fchannel_bot import RULES_TRIES, rules_retry, rules_claim, rules_unclaim, rules_sent, commented, comment_edited  # noqa: E402,F401
from .fchannel_bot import _comment_note, reacted, sweep, unposts, unpost_later, copy_gone, copies  # noqa: E402,F401
from .fchannel_bot import copy_done, unposted  # noqa: E402,F401
from .fchannel_post import _next_id, reserve, _pics, _attach, NICK_FRESH, pick_nick, MC, mc_head  # noqa: E402,F401
from .fchannel_post import signature, settle, to_look, own_post, _unpost, delete, _wipe, _notes_off, resigns  # noqa: E402,F401
from .fchannel_post import resigned  # noqa: E402,F401
from .fchannel_feed import FEED_AGE, FEED_SNAPSHOTS, _FEED_VISIBLE, REACTIONS  # noqa: E402,F401
from .fchannel_feed import _feed_hearts, _feed_comments, _feed_order, _feed_rows, _feed_account  # noqa: E402,F401
from .fchannel_feed import _save_feed, feed_cards, feed_page, feed_post, _feed_cards, _reactions, set_reaction  # noqa: E402,F401
from .fchannel_feed import set_heart, visit, mark_seen, _review, HOT, TALK_AGE, TALK_MIN, _faces, _top  # noqa: E402,F401
from .fchannel_question import QUESTION, TEAM, question_add, question_drop, question_list  # noqa: E402,F401
from .fchannel_question import question_restored, question_round, question_switch  # noqa: E402,F401
