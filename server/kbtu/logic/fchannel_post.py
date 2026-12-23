"""Writing a forum post and taking it down (fchannel.py is the map)."""
from __future__ import annotations

import json
import secrets

from .. import texts
from ..db import tx
from .core import ApiError, PERSON, Viewer, need_student, one, rows, short_name
from .fchannel import BODY_MAX, CHANNEL_AN_HOUR, POSTS_A_GAP, POST_GAP, _clean, _linky, _meaningful, _repeat, _shape


def _next_id(con, table: str, *, below: int = 1 << 62) -> int:
    """Keep the last reservation even when erasure deletes the highest row during screening."""
    return one(con, f"""INSERT INTO meta (key, value) VALUES (?, (SELECT COALESCE(MAX(id), 0) + 1 FROM {table} WHERE id < ?))
        ON CONFLICT(key) DO UPDATE SET value = MAX(CAST(meta.value AS INTEGER) + 1, CAST(excluded.value AS INTEGER))
        RETURNING CAST(value AS INTEGER)""", f"last:{table}", below)[0]


TOPICS = (None, "advice")  # None: an ordinary post; 'sj:<id>': a review (head); "advice": what older app copies still send, an ordinary post now


def with_head(head: str | None, text: str, pics: list) -> str:
    """The words under a review's subject line (the server's, never the author's), the limits counted on the whole:
    a caption is Telegram's 1024 with the signature under it."""
    full = f"{head}\n\n{text}" if head else text
    if len(full) > (CAPTION_MAX if pics else BODY_MAX):
        raise ApiError("bad_input", "long")
    return full


def reserve(con, v: Viewer, body: dict, head: str | None = None, *, plus: bool = False) -> tuple[int, str]:
    """A new post, held ('check') before the AI is asked, the pace counted in the same transaction (posts
    sent at the same moment can't all pass it, nor all cost the AI a look). settle() puts the verdict on it."""
    need_student(v)
    anon, hours, topic = body.get("anon", False), body.get("help"), body.get("topic")
    if (topic not in TOPICS and not head) or not isinstance(anon, bool) or hours is not None and (type(hours) is not int or hours not in HELP_HOURS):
        raise ApiError("bad_input")
    if hours and anon:  # an ask for help is signed: who's coming shows to its author, never to a mask
        raise ApiError("bad_input", "help_anon")
    pics = _pics(body)
    text = _clean(body.get("body"))
    if head and (hours or body.get("poll") is not None):  # a review is words (and photos) alone
        raise ApiError("bad_input", "topic")
    poll = _poll_in(body["poll"]) if body.get("poll") is not None else None
    if poll and (pics or hours or len(text) > QUESTION_MAX):  # a poll is the question and its options alone
        raise ApiError("bad_input", "poll")
    if not _meaningful(text):
        raise ApiError("bad_input", "short")
    text = with_head(head, text, pics)
    with tx(con):
        core.need_current_student(con, v)
        if poll and one(con, """SELECT COUNT(*) FROM fchan_polls q JOIN fchan_posts p ON p.id = q.post_id
                WHERE p.user_id = ? AND p.created_at > ?""", v.id, core.now() - 86400)[0] >= POLLS_A_DAY:
            raise ApiError("rate_limited", "polls")
        # the pace: two in any ten minutes; a post the AI called noise doesn't count (its author rewrites it now: told
        # why, ChannelCompose gives the words back); an ad does, and so does one I deleted myself (a
        # delete refunds nothing, else post-delete-post floods the channel)
        # (the same words first: a retry of a post whose answer was lost must hear that it went in, not the pace)
        if _repeat(con, v.id, text):
            raise ApiError("bad_input", "duplicate")
        if nxt := next_post(con, v.id):
            raise ApiError("rate_limited", "posts", {"retry": nxt})
        sign = None if anon else signature(one(con, PERSON + " WHERE u.id = ?", v.id))
        a, n = pick_nick(con) if anon else (None, None)
        pid = _next_id(con, "fchan_posts")
        con.execute("""INSERT INTO fchan_posts (id, user_id, body, anon, status, why, created_at, sign, nick_a, nick_n, help_until, topic, answer_guarantee)
            VALUES (?, ?, ?, ?, 'held', 'check', ?, ?, ?, ?, ?, ?, ?)""",
                    (pid, v.id, text, int(anon), core.now(), sign, a, n, core.now() + hours * 3600 if hours else None, topic, int(plus)))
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


def settle(con, v: Viewer, pid: int, verdict: str | None, tag: str | None = None) -> dict:
    """The AI's word on a reserved post (untouched meanwhile): only 'ok' goes live (the bot's round sends it); 'person'
    (named or not: an accusation goes out under the bot's name), a 'flag' or no answer wait for a moderator, and so does
    anything past the hour's cap. tag: its topic from the same answer (ai.POST_TAGS), kept whatever the way out."""
    with tx(con):
        p = one(con, "SELECT * FROM fchan_posts WHERE id = ? AND user_id = ?", pid, v.id)
        if not p:
            raise ApiError("not_found")
        if p["status"] == "held" and p["why"] == "check":
            if verdict in ("noise", "ad"):  # no message in it, or an ad: refused, its author told (the route), the words wiped
                con.execute("UPDATE fchan_posts SET status = 'gone', why = ?, body = '', sign = NULL, refused = ?, tag = ? WHERE id = ?",
                            (verdict, _refused(pid, p["body"]), tag, pid))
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
            con.execute("UPDATE fchan_posts SET status = ?, why = ?, tag = ? WHERE id = ?", (status, why, tag, pid))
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
    con.execute("UPDATE fchan_private SET body = '', deleted = 1 WHERE post_id = ?", (pid,))
    con.execute("UPDATE fchan_guarantee SET body = NULL WHERE post_id = ?", (pid,))
    _unpost(con, p, "author")
    con.execute("""UPDATE fchan_replies SET status = 'gone', why = 'author', body = '', ai_reason = NULL,
        drop_at = CASE WHEN tg_msg >= 0 THEN ? END WHERE post_id = ?""", (core.now(), pid))
    con.execute("""UPDATE fchan_posts SET status = 'gone', body = '', sign = NULL, why = NULL, tg_msg = NULL, ai_reason = NULL, ai_fix = NULL,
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
    con.execute("DELETE FROM bot_outbox WHERE kind IN ('fch_posted', 'fch_declined', 'fch_comments') AND ref IN (?, ?, ?, ?)",
                (f"fp:{pid}", f"fd:{pid}", f"fc:{pid}", f"fa:{pid}"))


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
from .fchannel_photos import CAPTION_MAX, PHOTOS_MAX, _has_photos  # noqa: E402
from .fchannel_polls import HELP_HOURS, POLLS_A_DAY, QUESTION_MAX, _is_poll, _poll_in, _poll_off, words  # noqa: E402
from .fchannel_edits import _edits_off  # noqa: E402
