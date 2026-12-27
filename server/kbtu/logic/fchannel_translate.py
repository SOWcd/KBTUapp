"""On-demand translation of the live Forum words a reader can see."""
from __future__ import annotations

import asyncio
import hashlib
from functools import lru_cache

from fastapi.concurrency import run_in_threadpool

from .. import ai, texts
from ..db import tx
from . import core
from .account.consents import accepted
from .core import ApiError, Viewer, one, rows
from .fchannel_replies import PUBLIC_POST, PUBLIC_REPLY, TG_KEEP, THREAD, VISIBLE_REPLY, VISIBLE_TG

DAY = 86400
PER_PERSON = 30
PER_DAY = 200
COMMENTS = 20
CHARS = 6000
AT_ONCE = 4     # model calls a worker has in flight, all taps together: the harm check asks the same providers
WAIT = 25       # seconds for all of them: what came by then is shown and kept


def _spend(con, uid: int, now: int) -> None:
    if one(con, "SELECT COUNT(*) FROM tr_uses WHERE user_id = ? AND at > ?", uid, now - DAY)[0] >= PER_PERSON:
        raise ApiError("rate_limited", "translate")
    day = now // DAY
    row = one(con, "SELECT value FROM meta WHERE key = 'tr_calls'")
    try:
        last, used = map(int, row[0].split(":")) if row else (day, 0)
        if not 0 <= last <= day or used < 0 or last == day and used >= PER_DAY:
            raise ValueError
    except ValueError:
        raise ApiError("rate_limited", "translate") from None
    used = used if last == day else 0
    con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('tr_calls', ?)", (f"{day}:{used + 1}",))
    con.execute("INSERT INTO tr_uses (user_id, at) VALUES (?, ?)", (uid, now))


def _refund(con, uid: int, at: int) -> None:
    with tx(con):
        con.execute("DELETE FROM tr_uses WHERE rowid = (SELECT rowid FROM tr_uses WHERE user_id = ? AND at = ? LIMIT 1)", (uid, at))
        row = one(con, "SELECT value FROM meta WHERE key = 'tr_calls'")
        day, used = map(int, row[0].split(":"))
        if day == at // DAY and used > 0:  # else a new day's count began meanwhile
            con.execute("UPDATE meta SET value = ? WHERE key = 'tr_calls'", (f"{day}:{used - 1}",))


def _sources(con, v: Viewer, pid: int, to: str, comments: bool, chat: int) -> dict[tuple[str, int], tuple[str, int]]:
    def foreign(body: str) -> bool:
        return any(map(str.isalpha, body)) and (ai.forum_lang(body) or ai.lang_of(body)) != to

    if not 0 < pid < 1 << 63:
        raise ApiError("not_found")
    now = core.now()
    p = one(con, f"""SELECT p.body, p.user_id FROM fchan_posts p WHERE p.id = ? AND {PUBLIC_POST}
            AND p.appealed_at IS NULL AND COALESCE(p.help_until, 1 << 62) > ?""", pid, v.id, now)
    if not p:
        raise ApiError("not_found")
    found = {("p", pid): (p["body"], p["user_id"])} if foreign(p["body"]) else {}
    if not comments:
        return found

    replies = rows(con, f"""SELECT r.id, r.body, COALESCE(s.user_id, ?) AS author,
            COALESCE(r.published_at, r.created_at) AS at, r.tg_msg AS msg FROM fchan_replies r
            LEFT JOIN fchan_signed s ON s.reply_id = r.id WHERE r.post_id = ? AND {PUBLIC_REPLY} AND {VISIBLE_REPLY}
            AND trim(rtrim(r.body, char(8291))) != ''
            ORDER BY at DESC, msg DESC LIMIT ?""", p["user_id"], pid, v.id, THREAD)
    telegram = rows(con, f"""SELECT msg_id AS id, body, user_id AS author, at, msg_id AS msg {VISIBLE_TG}
            AND at >= ? AND trim(body) != '' AND body NOT IN (?, ?, ?) ORDER BY at DESC, msg_id DESC LIMIT ?""",
                    v.id, pid, chat, now - TG_KEEP * DAY, *texts.WORDLESS, THREAD) if v.student else []
    eligible = [("r", r, r["body"].rstrip("\u2063")) for r in replies] + [("c", c, c["body"]) for c in telegram]
    room = CHARS - sum(len(body) for body, _ in found.values())
    count = 0
    for kind, r, body in sorted(eligible, key=lambda x: (x[1]["at"], x[0] == "c", x[1]["msg"]), reverse=True):
        if len(body) <= room and foreign(body):
            found[kind, r["id"]] = body, r["author"]
            room -= len(body)
            count += 1
            if count == COMMENTS:
                break
    return found


def _begin(con, v, pid, to, comments, chat, policy, only):
    with tx(con):
        sources = _sources(con, v, pid, to, comments, chat)
        hashes = {k: hashlib.sha256(body.encode()).digest() for k, (body, _) in sources.items()}
        wanted = ",".join("(?, ?)" for _ in sources)
        saved = rows(con, f"""SELECT kind, id, h, text FROM fchan_tr WHERE post_id = ? AND lang = ?
            AND (kind, id) IN (VALUES {wanted})""", pid, to, *(x for k in sources for x in k)) if sources else []
        cached = {(r["kind"], r["id"]): r["text"] for r in saved if hashes[r["kind"], r["id"]] == r["h"]}
        missing = [k for k in sources if k not in cached]
        now = core.now()
        if missing:
            try:
                _spend(con, v.id, now)
            except ApiError:
                if not cached:
                    raise
                missing = []  # at a cap the saved ones still show
        agreed = {uid: accepted(con, uid, policy) for uid in {sources[k][1] for k in missing}}
        return sources, hashes, cached, {k: only if agreed[sources[k][1]] else ai.EU_ONLY for k in missing}, now


def _finish(con, v, pid, to, comments, chat, sources, hashes, cached, translated):
    with tx(con):
        current = _sources(con, v, pid, to, comments, chat)
        live = {k for k, source in sources.items() if current.get(k) == source}
        con.executemany("INSERT OR REPLACE INTO fchan_tr (post_id, kind, id, lang, h, text) VALUES (?, ?, ?, ?, ?, ?)",
                        [(pid, *k, to, hashes[k], translated[k]) for k in live & translated.keys()])
        return {k: text for k, text in (cached | translated).items() if k in live}


@lru_cache(maxsize=1)
def _gate(loop) -> asyncio.Semaphore:  # by loop: a semaphore that made someone wait belongs to that loop for good
    return asyncio.Semaphore(AT_ONCE)


async def _ask(cfg, http, con, asked: dict, to: str) -> dict:
    """{key: (body, providers)} -> each one's translation, or the exception that kept it back."""
    loop = asyncio.get_running_loop()
    gate, deadline = _gate(loop), loop.time() + WAIT

    async def ask(body: str, only: tuple[str, ...]):
        try:
            async with asyncio.timeout_at(deadline), gate:
                return await ai.translate_to(cfg, http, body, to, con, only)
        except TimeoutError:
            return ai.Busy("out of time")
        except (ai.Busy, ai.Failed) as exc:
            return exc

    return dict(zip(asked, await asyncio.gather(*(ask(*x) for x in asked.values()))))


async def translate(cfg, http, con, v: Viewer, pid: int, to: str, comments: bool, policy: str, only: tuple[str, ...]) -> dict:
    chat = cfg.tgc_chat
    sources, hashes, cached, missing, at = await run_in_threadpool(_begin, con, v, pid, to, comments, chat, policy, only)
    if missing:
        got = await _ask(cfg, http, con, {k: (sources[k][0], allowed) for k, allowed in missing.items()}, to)
        translated = {k: x for k, x in got.items() if isinstance(x, str)}
        if not translated:
            # nobody answered: the tap is given back. An unusable answer is the text's fault and stays counted,
            # or a crafted text would be free to ask about again and again
            if all(isinstance(x, ai.Busy) for x in got.values()):
                await run_in_threadpool(_refund, con, v.id, at)
            if not cached:
                raise ApiError("unavailable", "translate")
        cached = await run_in_threadpool(_finish, con, v, pid, to, comments, chat, sources, hashes, cached, translated)
    return {"p" if k[0] == "p" else f"{k[0]}{k[1]}": {"source": sources[k][0], "text": text} for k, text in cached.items()}


def sweep(con) -> None:
    now = core.now()
    con.execute("DELETE FROM tr_uses WHERE at <= ?", (now - DAY,))
    con.execute("""DELETE FROM fchan_tr AS tr WHERE NOT EXISTS (SELECT 1 FROM fchan_posts p WHERE p.id = tr.post_id
        AND p.status = 'live' AND p.tg_msg > 0 AND p.appealed_at IS NULL AND COALESCE(p.help_until, 1 << 62) > ?)
        OR kind = 'r' AND NOT EXISTS (SELECT 1 FROM fchan_replies r WHERE r.id = tr.id AND r.post_id = tr.post_id AND r.status = 'live' AND r.tg_msg > 0)
        OR kind = 'c' AND NOT EXISTS (SELECT 1 FROM fchan_comments c WHERE c.msg_id = tr.id AND c.post_id = tr.post_id
            AND c.gone = 0 AND c.photo_hidden = 0 AND c.body IS NOT NULL AND c.at >= ?)""", (now, now - TG_KEEP * DAY))
