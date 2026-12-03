"""An announcement forwarded to the bot in a private chat (bot_dm._forward) becomes an event of a club, by the channel
post's own one model call (autoev: `worth` first, the form's fill prompt, "today" being the post's day).

Whose: the club whose linked channel or group the forward came from (chats.tg_chat_id, else its @name); none, the club
the sender runs ("events" right), several: they pick (buttons, `pick`); the creator (founder and admin) as a President
of the club it came from. The sender who may make the club's events gets its DRAFT, theirs to check and publish (a
trusted org's own post is published as autoev publishes it); anyone else, a verified student, SUGGESTS it: the same
draft, made by them, waiting for the club's President or Vices as a member's draft does (evlife.review_event: yes
publishes it, the sender hears; only the club's people publish). Rights are looked at again on every forward and pick.

Each post once (fwd_events.key: the channel's message, else the text's hash; a channel post the mirror already made
a draft of is that draft), FWD_MAX forwards a person a day and PENDING_MAX suggestions waiting per club, both counted
before the model is asked. The text goes to the model without its Kaspi phones and payees (assistant._fill_contacts)
and is never kept or logged; the bot's answer is a template naming the club, never the sender's words.

ponytail: the forward's photo doesn't become the cover (the person adds one in the editor), and a suggestion nobody
answers stays a draft in Studio until the club deletes it (once its day passed it can't be published). Upgrade: getFile
the photo into media.store; the nightly sweep deleting unanswered suggestions a week past their day."""
from __future__ import annotations

import hashlib
import json
import logging
import time

import httpx

from .. import ai, llm
from ..db import tx
from .core import TZ, log_action, now, one, rights_of, rows

log = logging.getLogger("kbtu.fwdev")

FWD_MAX = 10      # forwards a person a day: each may cost a model call
PENDING_MAX = 20  # suggestions waiting for one club's answer: past it, a sender is told to wait
PICK_MAX = 8      # clubs offered as buttons


def text_of(msg: dict) -> str:
    return str(msg.get("text") or msg.get("caption") or "")


def _key(msg: dict, text: str) -> str:
    o = msg.get("forward_origin") or {}
    if o.get("type") == "channel" and (o.get("chat") or {}).get("id") and o.get("message_id"):
        return f"c{o['chat']['id']}:{o['message_id']}"
    return "t" + hashlib.sha256(" ".join(text.casefold().split()).encode()).hexdigest()[:32]


def _source(con, msg: dict) -> int | None:
    """The active club whose linked channel or group the forward came from."""
    o = msg.get("forward_origin") or {}
    chat = o.get("chat") or o.get("sender_chat") or {}
    if not chat.get("id"):
        return None
    name = str(chat.get("username") or "").lower()
    r = one(con, """SELECT c.org_id FROM chats c JOIN orgs o ON o.id = c.org_id AND o.status = 'active'
        WHERE c.tg_chat_id = ? OR ? != '' AND lower(c.url) = 'https://t.me/' || ? ORDER BY c.main DESC""",
            chat["id"], name, name)
    return r["org_id"] if r else None


def _mirrored(con, msg: dict) -> int | None:
    """The draft the mirror's own look (autoev) made of this very channel post."""
    o = msg.get("forward_origin") or {}
    name = str((o.get("chat") or {}).get("username") or "").lower()
    if o.get("type") != "channel" or not name or not o.get("message_id"):
        return None
    r = one(con, """SELECT a.event_id FROM posts p JOIN auto_events a ON a.post_id = p.id AND a.event_id IS NOT NULL
        WHERE lower(p.tg_url) = ?""", f"https://t.me/{name}/{int(o['message_id'])}")
    return r["event_id"] if r else None


def _runs(con, uid: int) -> list[dict]:
    """The active clubs where this verified student makes events ("events" right), by name."""
    return [dict(r) for r in rows(con, """SELECT o.id, o.name FROM org_members m JOIN orgs o ON o.id = m.org_id AND o.status = 'active'
        WHERE m.user_id = ? ORDER BY o.name""", uid) if "events" in rights_of(con, uid, r["id"])]


def _answer(con, uid: int, creator: bool, runs: set[int], eid: int | None) -> tuple[str, dict]:
    """What a forward of a post already looked at says now: its event as this sender may see it, or no event."""
    e = eid and one(con, "SELECT id, org_id, status, created_by FROM events WHERE id = ? AND hidden_at IS NULL", eid)
    if not e or e["status"] == "cancelled":
        return "not", {}
    org = {"org": e["org_id"], "event": e["id"]}
    if e["status"] == "published":
        return "published", org
    return ("draft" if creator or e["org_id"] in runs else "suggested"), org


async def take(con, cfg, http: httpx.AsyncClient | None, tg_id: int, msg: dict, pick: int | None = None) -> tuple[str, dict]:
    """The forward's outcome and what the answer names: signin, noclub, pick (orgs: [{id, name}]), limit, full (org),
    later (the model didn't answer: may be sent again), not (no upcoming event in it), draft / suggested / published
    (org, event)."""
    text = text_of(msg)
    u = one(con, """SELECT u.id, u.is_founder AND u.role = 'admin' AS creator, s.user_id IS NOT NULL AS student FROM users u
        LEFT JOIN students s ON s.user_id = u.id AND s.manual = 0 WHERE u.tg_id = ? AND u.banned_at IS NULL""", tg_id)
    if not u or not (u["creator"] or u["student"]):
        return "signin", {}
    uid, creator = u["id"], bool(u["creator"])
    mine = _runs(con, uid) if u["student"] else []
    runs, src = {o["id"] for o in mine}, _source(con, msg)
    if pick is not None:  # a button under the question: one of the clubs offered, still theirs
        if pick not in runs:
            return "noclub", {}
        org, own = pick, pick == src
    elif src:
        org, own = src, True
    elif len(mine) == 1:
        org, own = mine[0]["id"], False
    elif mine:
        return "pick", {"orgs": mine[:PICK_MAX]}
    else:
        return "noclub", {}
    staff = creator or org in runs
    key = _key(msg, text)
    with tx(con):
        seen = one(con, "SELECT event_id FROM fwd_events WHERE key = ?", key)
        if seen or (mirrored := _mirrored(con, msg)):
            return _answer(con, uid, creator, runs, seen["event_id"] if seen else mirrored)
        if one(con, "SELECT COUNT(*) FROM fwd_events WHERE user_id = ? AND at > ?", uid, now() - 86400)[0] >= FWD_MAX:
            return "limit", {}
        if not staff and one(con, """SELECT COUNT(*) FROM fwd_events f JOIN events e ON e.id = f.event_id AND e.status = 'draft'
                JOIN event_reviews r ON r.event_id = e.id AND r.asked_at IS NOT NULL WHERE f.org_id = ?""", org)[0] >= PENDING_MAX:
            return "full", {"org": org}
        con.execute("INSERT INTO fwd_events (key, user_id, org_id, at) VALUES (?, ?, ?, ?)", (key, uid, org, now()))
    clean = assistant._fill_contacts(assistant._paras(text, assistant._one_line).strip(), "event")[0][:assistant.FILL_MAX]
    posted = int((msg.get("forward_origin") or {}).get("date") or msg.get("date") or now())
    day = time.gmtime(posted + TZ)  # "tomorrow" is the post's tomorrow
    system = assistant.FILL.format(today=f"{assistant.WEEKDAYS[day.tm_wday]}, {time.strftime('%Y-%m-%d', day)}") + autoev.NOT_ONE
    answer = None
    if llm.available(cfg):
        try:  # a channel's post is public; any other text goes to the providers named for students' own texts
            public = (msg.get("forward_origin") or {}).get("type") == "channel" and ai_on(cfg)
            answer, _ = await llm.chat(cfg, http, [{"role": "system", "content": system}, {"role": "user", "content": clean}], con=con,
                                       only=ai.PUBLIC_PROVIDERS if public else ai.EU_ONLY, chain=ai.chain(cfg), max_tokens=3500,
                                       temperature=0.1, check=autoev.answered, timeout=30, effort="none")
        except (llm.Busy, llm.BadAnswers) as exc:
            log.warning("fwdev: %s", type(exc).__name__)
    if answer is None:  # the post may come again; the row still counts toward the day's cap
        con.execute("UPDATE fwd_events SET key = key || ':' || rowid WHERE key = ?", (key,))
        return "later", {}
    f = autoev.form(answer, clean)
    if not f:
        return "not", {}
    with tx(con):
        runs = {o["id"] for o in _runs(con, uid)} if u["student"] else set()  # again: a right may have gone meanwhile
        staff = creator or org in runs
        if had := autoev.dup(con, org, f, staff and own and autoev._trusted(con, org)):
            con.execute("UPDATE fwd_events SET event_id = ? WHERE key = ?", (had, key))
            return _answer(con, uid, creator, runs, had)
        eid, out = autoev.draft(con, org, f, clean, posted, by=uid, own=staff and own)
        con.execute("UPDATE fwd_events SET event_id = ? WHERE key = ?", (eid, key))
        if out:
            log_action(con, uid, "event_autopublish", f"event:{eid}", json.dumps({"fwd": True, "org": org}))
            return "published", {"org": org, "event": eid}
        if staff:
            return "draft", {"org": org, "event": eid}
        con.execute("INSERT INTO event_reviews (event_id, asked_at) VALUES (?, ?)", (eid, now()))
        for (to,) in rows(con, "SELECT user_id FROM org_members WHERE org_id = ? AND role IN ('president', 'vice') AND user_id != ?", org, uid):
            if "events" in rights_of(con, to, org):  # only who may answer it (evlife.review_event)
                notify(con, to, "fwd_suggest", f"fs:{org}:{now() // 86400}")  # one a day per club, however many came
    return "suggested", {"org": org, "event": eid}


from . import assistant, autoev  # noqa: E402  (they import the other domains last too)
from .account.consents import ai_on  # noqa: E402
from .seats import notify  # noqa: E402
