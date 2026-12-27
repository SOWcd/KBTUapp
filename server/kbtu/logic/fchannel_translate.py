"""On-demand translation of the live Forum words a reader can see."""
from __future__ import annotations

import hashlib
import json

from fastapi.concurrency import run_in_threadpool

from .. import ai, texts
from ..db import tx
from . import core
from .account.consents import accepted
from .core import ApiError, Viewer, one, rows
from .fchannel_replies import PUBLIC_POST, PUBLIC_REPLY, TG_KEEP, VISIBLE_REPLY, VISIBLE_TG

DAY = 86400
PER_PERSON = 30
PER_DAY = 400
COMMENTS = 20
CHARS = 6000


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


def _sources(con, v: Viewer, pid: int, comments: bool, chat: int) -> dict[tuple[str, int], tuple[str, int]]:
    if not 0 < pid < 1 << 63:
        raise ApiError("not_found")
    now = core.now()
    p = one(con, f"""SELECT p.body, p.user_id FROM fchan_posts p WHERE p.id = ? AND {PUBLIC_POST}
            AND p.appealed_at IS NULL AND COALESCE(p.help_until, 1 << 62) > ?""", pid, v.id, now)
    if not p:
        raise ApiError("not_found")
    found = {("p", pid): (p["body"], p["user_id"])} if ai.CONTROL.sub("", p["body"]).strip() else {}
    if not comments:
        return found

    replies = rows(con, f"""SELECT r.id, r.body, COALESCE(s.user_id, ?) AS author,
            COALESCE(r.published_at, r.created_at) AS at, r.tg_msg AS msg FROM fchan_replies r
            LEFT JOIN fchan_signed s ON s.reply_id = r.id WHERE r.post_id = ? AND {PUBLIC_REPLY} AND {VISIBLE_REPLY}
            AND trim(rtrim(r.body, char(8291))) != ''
            ORDER BY at DESC, msg DESC LIMIT ?""", p["user_id"], pid, v.id, COMMENTS)
    telegram = rows(con, f"""SELECT msg_id AS id, body, user_id AS author, at, msg_id AS msg {VISIBLE_TG}
            AND at >= ? AND trim(body) != '' AND body NOT IN (?, ?, ?) ORDER BY at DESC, msg_id DESC LIMIT ?""",
                    v.id, pid, chat, now - TG_KEEP * DAY, *texts.WORDLESS, COMMENTS) if v.student else []
    eligible = [("r", r, r["body"].rstrip("\u2063")) for r in replies] + [("c", c, c["body"]) for c in telegram]
    room = CHARS - len(p["body"])
    count = 0
    for kind, r, body in sorted(eligible, key=lambda x: (x[1]["at"], x[0] == "c", x[1]["msg"]), reverse=True):
        if len(body) <= room and ai.CONTROL.sub("", body).strip():
            found[kind, r["id"]] = body, r["author"]
            room -= len(body)
            count += 1
            if count == COMMENTS:
                break
    return found


def _begin(con, v, pid, to, comments, chat, policy, only):
    with tx(con):
        sources = _sources(con, v, pid, comments, chat)
        hashes = {k: hashlib.sha256(body.encode()).digest() for k, (body, _) in sources.items()}
        wanted = ",".join("(?, ?)" for _ in sources)
        saved = rows(con, f"""SELECT kind, id, h, text FROM fchan_tr WHERE post_id = ? AND lang = ?
            AND (kind, id) IN (VALUES {wanted})""", pid, to, *(x for k in sources for x in k)) if sources else []
        cached = {(r["kind"], r["id"]): r["text"] for r in saved if hashes[r["kind"], r["id"]] == r["h"]}
        missing = sources.keys() - cached.keys()
        if missing:
            _spend(con, v.id, core.now())
            if only != ai.EU_ONLY and any(not accepted(con, uid, policy) for uid in {sources[k][1] for k in missing}):
                only = ai.EU_ONLY
        return sources, hashes, cached, only


def _finish(con, v, pid, to, comments, chat, sources, hashes, cached, translated):
    with tx(con):
        current = _sources(con, v, pid, comments, chat)
        live = {k for k, source in sources.items() if current.get(k) == source}
        con.executemany("INSERT OR REPLACE INTO fchan_tr (post_id, kind, id, lang, h, text, at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        [(pid, *k, to, hashes[k], translated[k], core.now()) for k in live & translated.keys()])
        return {k: text for k, text in (cached | translated).items() if k in live}


async def translate(cfg, http, con, v: Viewer, pid: int, to: str, comments: bool, policy: str, only: tuple[str, ...]) -> dict:
    def key(k: tuple[str, int]) -> str:
        kind, rid = k
        return "p" if kind == "p" else f"{kind}{rid}"

    chat = cfg.tgc_chat
    sources, hashes, cached, only = await run_in_threadpool(_begin, con, v, pid, to, comments, chat, policy, only)
    missing = {k: body for k, (body, _) in sources.items() if k not in cached}
    if missing:
        try:
            got = await ai.translate_to(cfg, http, {key(k): body for k, body in missing.items()}, to, con, only)
        except ai.Busy:
            raise ApiError("unavailable", "translate") from None
        cached = await run_in_threadpool(_finish, con, v, pid, to, comments, chat, sources, hashes, cached,
                                         {k: got[key(k)] for k in missing})
    return {key(k): {"source": sources[k][0], "text": text} for k, text in cached.items()}


def sweep(con) -> None:
    now = core.now()
    con.execute("DELETE FROM tr_uses WHERE at <= ?", (now - DAY,))
    con.execute("""DELETE FROM fchan_tr AS tr WHERE NOT EXISTS (SELECT 1 FROM fchan_posts p WHERE p.id = tr.post_id
        AND p.status = 'live' AND p.tg_msg > 0 AND p.appealed_at IS NULL AND COALESCE(p.help_until, 1 << 62) > ?)
        OR kind = 'r' AND NOT EXISTS (SELECT 1 FROM fchan_replies r WHERE r.id = tr.id AND r.post_id = tr.post_id AND r.status = 'live' AND r.tg_msg > 0)
        OR kind = 'c' AND NOT EXISTS (SELECT 1 FROM fchan_comments c WHERE c.msg_id = tr.id AND c.post_id = tr.post_id
            AND c.gone = 0 AND c.photo_hidden = 0 AND c.body IS NOT NULL AND c.at >= ?)""", (now, now - TG_KEEP * DAY))
