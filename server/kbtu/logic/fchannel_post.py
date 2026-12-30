"""Writing a forum post and taking it down (fchannel.py is the map)."""
from __future__ import annotations

import json
import secrets

from .. import texts
from ..db import tx
from .core import ApiError, PERSON, Viewer, log_action, need_student, one, rows, short_name
from .fchannel import BODY_MAX, HARM, _again, _clean, _linky, _meaningful, _repeat, _shape, _stored_body, doubt


OPAQUE_POST = 1 << 51  # anonymous posts' ids: a separate range within JavaScript's safe integers


def _post_id(con, anon: bool) -> int:
    """A named post's id is the next one; an anonymous one's is random, so its id never tells when it was written
    (moderators see that only to the hour, _mod_at). Nothing orders posts by id: the channel's message or the time."""
    if not anon:
        return _next_id(con, "fchan_posts", below=OPAQUE_POST)
    while one(con, "SELECT 1 FROM fchan_posts WHERE id = ?", pid := OPAQUE_POST + secrets.randbelow(OPAQUE_POST)):
        pass
    return pid


def _next_id(con, table: str, *, below: int = 1 << 62) -> int:
    """Keep the last reservation even when erasure deletes the highest row during screening."""
    return one(con, f"""INSERT INTO meta (key, value) VALUES (?, (SELECT COALESCE(MAX(id), 0) + 1 FROM {table} WHERE id < ?))
        ON CONFLICT(key) DO UPDATE SET value = MAX(CAST(meta.value AS INTEGER) + 1, CAST(excluded.value AS INTEGER))
        RETURNING CAST(value AS INTEGER)""", f"last:{table}", below)[0]


TOPICS = (None, "advice")  # None: an ordinary post; 'sj:<id>': a review (head); "advice": what older app copies still send, an ordinary post now
# 'mc': a build on the students' Minecraft server. Its place is the head line, the server's own (never the author's
# words: no rule of _clean reads it), as a review's subject: the channel, the moderators and the AI read it with the
# post, and the app reads it back for its own chip (web lib/build.ts: the two agree on this line). Out of the whole
# feed (fchannel_feed._feed_order): the server's players read it in their own place, nobody else scrolls past it
MC = "mc"
MC_WORLDS = {"overworld": "", "nether": " \u00b7 \u041d\u0435\u0437\u0435\u0440", "end": " \u00b7 \u042d\u043d\u0434"}  # the channel speaks Russian
MC_REACH = 30_000_000  # the game's own world border


def mc_head(on: bool, body: dict) -> str | None:
    """A build's head line, "\u26cf KBTU SMP \u00b7 X 120 Y 64 Z -340 \u00b7 <world>". None: not a build."""
    if body.get("topic") != MC:
        return None
    at = body.get("mc")
    if not on or not isinstance(at, dict) or at.get("world") not in MC_WORLDS or not all(type(at.get(k)) is int and abs(at[k]) <= MC_REACH for k in "xyz"):
        raise ApiError("bad_input", "topic")
    return "\u26cf KBTU SMP \u00b7 X {x} Y {y} Z {z}".format(**at) + MC_WORLDS[at["world"]]


def with_head(head: str | None, text: str, pics: list) -> str:
    """The words under a review's subject line (the server's, never the author's), the limits counted on the whole:
    a caption is Telegram's 1024 (it counts UTF-16 units: most emoji are two) with the signature under it."""
    full = f"{head}\n\n{text}" if head else text
    if (len(full.encode("utf-16-le", "surrogatepass")) // 2 if pics else len(full)) > (CAPTION_MAX if pics else BODY_MAX):
        raise ApiError("bad_input", "long")
    return full


def reserve(con, v: Viewer, body: dict, head: str | None = None, *, plus: bool = False) -> tuple[int, str]:
    """A new post, live at once (the bot's next round sends it): its id and the words for the AI's look after (settle)."""
    need_student(v)
    apple.need_terms(con, v)
    anon, topic = body.get("anon", False), body.get("topic")
    # "help" (an ask for help with its hours): no new one is made (owner, Dec 24); an app copy from before says so
    # rather than putting a post meant to leave in a few hours up for good. The ones out already live on to their time
    if (topic not in TOPICS and not head) or not isinstance(anon, bool) or body.get("help") is not None:
        raise ApiError("bad_input")
    if (org := club.asked(body)) is not None and head:  # a review and a build are one person's
        raise ApiError("bad_input", "org")
    pics, free = _pics(body), on(con, "free")
    text = _clean(body.get("body"), free=free)
    if head and body.get("poll") is not None:  # a review is words (and photos) alone
        raise ApiError("bad_input", "topic")
    poll = _poll_in(body["poll"], free) if body.get("poll") is not None else None
    if poll and (pics or len(text) > QUESTION_MAX):  # a poll is the question and its options alone
        raise ApiError("bad_input", "poll")
    if not free and not _meaningful(text):
        raise ApiError("bad_input", "short")
    text = _stored_body(with_head(head, text, pics))
    with tx(con):
        core.need_current_student(con, v)
        # no pace and no daily count (owner, Dec 23); only the same words again: a retry of a post whose answer was lost
        if body.get("again") is True and _again(con, v.id, text, pics) if free else _repeat(con, v.id, text):
            raise ApiError("bad_input", "duplicate")
        sign = club.signature(con, v, org) if org is not None else None if anon else signature(one(con, PERSON + " WHERE u.id = ?", v.id))
        a, n = pick_nick(con) if anon else (None, None)
        pid = _post_id(con, anon)
        con.execute("""INSERT INTO fchan_posts (id, user_id, body, anon, status, created_at, sign, nick_a, nick_n, topic, answer_guarantee, note, org_id)
            VALUES (?, ?, ?, ?, 'live', ?, ?, ?, ?, ?, ?, 'check', ?)""",
                    (pid, v.id, text, int(anon), core.now(), sign, a, n, topic, int(plus), org))
        _attach(con, v.id, pid, pics)
        if poll:
            con.execute("INSERT INTO fchan_polls (post_id, options, days) VALUES (?, ?, ?)", (pid, json.dumps(poll[0], ensure_ascii=False), poll[1]))
            if not free and _linky(words(con, pid, text)):  # the lines together (each passed alone)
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


NICK_FRESH = 800  # a new nick is none of the last this many anonymous posts' (no false links, no drawing another's)


def draw_nick(taken: set[tuple[int, int]]) -> tuple[int, int]:
    """A random nick nobody in `taken` holds: a funny student one (texts.NICK_STUDENT on) while any is free, else any."""
    free = [(a, n) for a in range(len(texts.NICK_ADJ)) for n in range(len(texts.NICK_NOUN)) if (a, n) not in taken]
    return secrets.choice([x for x in free if min(x) >= texts.NICK_STUDENT] or free)


def pick_nick(con) -> tuple[int, int]:
    """A fresh random nick for an anonymous post (texts.NICK_*): secrets over the ones no recent anonymous post holds, the
    same for every author; nothing of the person goes in. ponytail: past NICK_FRESH posts an old one's nick can return"""
    taken = {(r[0], r[1]) for r in rows(con, "SELECT nick_a, nick_n FROM fchan_posts WHERE anon = 1 AND nick_a IS NOT NULL ORDER BY created_at DESC LIMIT ?", NICK_FRESH)}
    return draw_nick(taken)


def signature(p) -> str:
    """A signed post's name in the channel, fixed as it's written: the first name and last initial, a nick or not (the
    nick rule: the app's feed shows the nick, the channel the name; posts signed with a nick before it keep
    theirs). Escaped when sent."""
    return short_name(p)


def own_post(con, pid: int) -> dict:
    return _shape(one(con, "SELECT * FROM fchan_posts WHERE id = ?", pid))


def to_look(con, table: str, rid: int, text: str) -> bool | None:
    """Whether these words are anonymous (all the AI hears of their author; a club's are: no person's name stands under them), or None: no longer the row's, edited again, taken
    down or deleted meanwhile (an edit has a look of its own). Not by its
    note: a Keep from a card opened before an edit clears it, and those words were read by nobody."""
    if table == "fchan_replies":
        r = one(con, """SELECT COALESCE(s.anon OR s.org_id IS NOT NULL, 1) FROM fchan_replies r LEFT JOIN fchan_signed s ON s.reply_id = r.id
            WHERE r.id = ? AND r.status IN ('live', 'held') AND r.edit_rev = 0""", rid)
        return bool(r[0]) if r else None
    p = one(con, "SELECT body, anon OR org_id IS NOT NULL AS anon FROM fchan_posts WHERE id = ? AND status IN ('live', 'held')", rid)
    return bool(p["anon"]) if p and words(con, rid, p["body"]) == text else None


def settle(con, pid: int, text: str, verdict: str | None, tag: str | None = None) -> str | None:
    """The AI's look at a post already out: HARM hides it (the word is returned), any other doubt is a note in the
    moderators' queue and a message to the founder (fchannel_free.flag), none clears the note it was written with; no answer leaves it (the queue shows it after CHECK_OVER). Only while the post still says `text`: an edit has a look of its
    own. Never over a take-down. tag: its topic from the same answer (ai.POST_TAGS)."""
    if verdict is None:
        return None
    with tx(con):
        p = one(con, "SELECT * FROM fchan_posts WHERE id = ? AND status IN ('live', 'held')", pid)
        if not p or words(con, pid, p["body"]) != text:
            return None
        if tag:  # the topic its first words got: an edit's look keeps it
            con.execute("UPDATE fchan_posts SET tag = COALESCE(tag, ?) WHERE id = ?", (tag, pid))
        note = doubt(verdict, not p["anon"] and not p["org_id"])
        if note in HARM and p["status"] == "live" and guarded(con, note):
            ai_hide(con, p, note)
            return note
        # held meanwhile (a lost or refused send): its moderator reads the note; found() hides a harmful one that did go out
        con.execute("UPDATE fchan_posts SET note = ? WHERE id = ? AND (? IS NOT NULL OR note = 'check')", (note, pid, note))
        if note and note != p["note"] and p["status"] == "live":
            flag(con, "p", pid)
        return None


def ai_hide(con, p, why: str) -> None:
    """Out of the feed and the channel at once, inside the caller's transaction; its author told, the moderators' queue
    has it (mod_queue)."""
    pid = p["id"]
    _unpost(con, p, "moderator")
    _post_off(con, pid)
    _edits_off(con, pid)
    # edit_sync off: the hidden words never go into the channel message while its delete waits
    con.execute("UPDATE fchan_posts SET status = 'hidden', why = ?, note = NULL, tg_msg = NULLIF(tg_msg, 0), edit_sync = NULL WHERE id = ?", (why, pid))
    log_action(con, None, "fchan_ai_hide", f"fchan:{pid}")
    tell_hidden(con, p["user_id"], f"fx:{pid}")


HIDDEN_NOTICE = False  # the bot's word to the author (texts: fch_hidden, fch_reply_hidden), off until the owner's yes: the app says it


def tell_hidden(con, uid: int, ref: str) -> None:
    """fx:<post> or fy:<reply>, to its author alone, with HIDDEN_NOTICE; told again if it was brought back and hidden anew.
    Without it the author sees it in the app: the post's card, the comment's line."""
    if not HIDDEN_NOTICE:
        return
    con.execute("DELETE FROM bot_outbox WHERE user_id = ? AND kind = 'fch_hidden' AND ref = ?", (uid, ref))
    notify(con, uid, "fch_hidden", ref, after=core.now() + fchannel_notices.wait(con, ref))


def _unpost(con, p, why: str, delay: int = 0) -> None:
    """Its channel messages (if it went out: the words, or each photo of an album) to the bot's round: deleted there, or
    edited to a template (a photo to a blank picture)."""
    pics = [r[0] for r in rows(con, "SELECT msg FROM fchan_photos WHERE post_id = ? AND msg > 0", p["id"])]
    for m in dict.fromkeys(([p["tg_msg"]] if p["tg_msg"] else []) + pics):
        # already leaving: the sooner of the two (its author's delete never waits out a moderator's undo minute)
        con.execute("""INSERT INTO tg_unpost (msg_id, why, at, photo) VALUES (?, ?, ?, ?)
            ON CONFLICT (msg_id) DO UPDATE SET at = MIN(at, excluded.at)""", (m, why, core.now() + delay, int(bool(pics))))


def delete(con, v: Viewer, pid: int) -> None:
    """The author takes it down (a club's: whoever may write as it, fchannel_club.may_delete): the words wiped at once, the channel message after it; a wordless row stays for the
    day's count (deleting can't buy another post)."""
    with tx(con):
        p = one(con, "SELECT * FROM fchan_posts WHERE id = ? AND status != 'gone'", pid)
        if not p or not club.may_delete(con, v, p["user_id"], p["org_id"]):
            raise ApiError("not_found")
        _wipe(con, p)


def _wipe(con, p) -> None:
    """The author's take-down (or an ask for help's time up), inside the caller's transaction."""
    pid = p["id"]
    con.execute("DELETE FROM fchan_hearts WHERE post_id = ?", (pid,))
    con.execute("DELETE FROM fchan_coming WHERE post_id = ?", (pid,))
    _poll_off(con, pid)
    con.execute("UPDATE fchan_private SET body = '', deleted = 1 WHERE post_id = ?", (pid,))
    con.execute("UPDATE fchan_guarantee SET body = NULL WHERE post_id = ?", (pid,))
    _unpost(con, p, "author")
    con.execute("""UPDATE fchan_replies SET status = 'gone', why = 'author', body = '', ai_reason = NULL,
        drop_at = CASE WHEN tg_msg >= 0 THEN ? END WHERE post_id = ?""", (core.now(), pid))
    con.execute("""UPDATE fchan_posts SET status = 'gone', body = '', sign = NULL, why = NULL, note = NULL, tg_msg = NULL, ai_reason = NULL, ai_fix = NULL, keep_until = NULL,
                   ai_quote = NULL, refused = NULL WHERE id = ?""", (pid,))
    con.execute("UPDATE reports SET body = NULL WHERE target = 'fpost' AND target_id = ?", (pid,))  # the reported words go with them
    con.execute("UPDATE fchan_comments SET body = NULL, name = NULL WHERE post_id = ?", (pid,))  # the group's words the app kept, too
    con.execute("""DELETE FROM fchan_comment_photos WHERE reply_id IN
        (SELECT id FROM fchan_replies WHERE post_id = ? AND tg_msg IS NULL)""", (pid,))
    con.execute("DELETE FROM fchan_photos WHERE post_id = ?", (pid,))  # its photos with the words (their files: the bot's round)
    _edits_off(con, pid)
    _notes_off(con, pid)


def _notes_off(con, pid: int) -> None:
    """The bot's notes to the author about this post: out of the outbox with it, so no row ties
    them to a removed post (a sent one's time would match the channel's)."""
    con.execute("DELETE FROM bot_outbox WHERE kind IN ('fch_posted', 'fch_declined', 'fch_comments', 'fch_hidden') AND ref IN (?, ?, ?, ?, ?, ?)",
                (f"fp:{pid}", f"fd:{pid}", f"fc:{pid}", f"fa:{pid}", f"fm:{pid}", f"fx:{pid}"))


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
from . import apple, core, fchannel_notices  # noqa: E402
from .seats import notify  # noqa: E402
from .fchannel_photos import CAPTION_MAX, PHOTOS_MAX, _has_photos  # noqa: E402
from .fchannel_polls import QUESTION_MAX, _is_poll, _poll_in, _poll_off, words  # noqa: E402
from .fchannel_edits import _edits_off  # noqa: E402
from . import fchannel_club as club  # noqa: E402
from .fchannel_free import flag, guarded, on  # noqa: E402
from .fchannel_replies import _post_off  # noqa: E402
