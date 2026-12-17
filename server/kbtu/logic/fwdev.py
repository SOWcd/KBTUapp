"""An announcement forwarded to the bot in a private chat (bot_dm._forward) becomes an event of a club, by the channel
post's own one model call (autoev: `worth` first, the form's fill prompt, "today" being the post's day).

Whose: the club whose linked channel or group the forward came from (chats.tg_chat_id, else its @name); none, they
pick: the clubs they run ("events" right) as buttons, or any active org found by name (`find`); the creator (founder and
admin) as a President of any. The sender who may make the club's events gets its DRAFT, theirs to check and publish;
even a trusted org's forward waits for that review. Anyone else, a verified student, SUGGESTS it: the same
draft, made by them, waiting for the club's President or Vices as a member's draft does (evlife.review_event: yes
publishes it, the sender hears; only the club's people publish). Rights are looked at again on every forward and pick.

Each post once per club (fwd_events.key: the channel's message, else the text's hash; a channel post the mirror already made
a draft of is that draft), FWD_MAX forwards a person a day and PENDING_MAX suggestions waiting per club, both counted
before the model is asked. The text goes to the model without its Kaspi phones and payees (eventfill._fill_contacts)
and is never kept or logged; the bot's answer is a template naming the club, never the sender's words.

ponytail: the forward's photo doesn't become the cover (the person adds one in the editor), and a suggestion nobody
answers stays a draft in Studio until the club deletes it (once its day passed it can't be published). Upgrade: getFile
the photo into media.store; the nightly sweep deleting unanswered suggestions a week past their day."""
from __future__ import annotations

import hashlib
import logging
import re
import time

import httpx

from .. import ai, llm
from ..db import tx
from .core import TZ, Viewer, meet_link, now, one, rights_of, rows

log = logging.getLogger("kbtu.fwdev")

FWD_MAX = 10      # forwards a person a day: each may cost a model call
PENDING_MAX = 20  # suggestions waiting for one club's answer: past it, a sender is told to wait
PICK_MAX = 8      # clubs offered as buttons

_VENUE = re.compile(r"\b(?:room|hall|venue|location|address|auditorium|campus|kbtu|"
                    r"\u043c\u0435\u0441\u0442\u043e|\u0430\u0443\u0434\u0438\u0442\u043e\u0440\u0438\u044f|\u0437\u0430\u043b|\u0430\u0434\u0440\u0435\u0441|\u043a\u0431\u0442\u0443|"
                    r"\u043e\u0440\u043d\u044b|\u043c\u0435\u043a\u0435\u043d\u0436\u0430\u0439|\u0431\u04e9\u043b\u043c\u0435|\u049b\u0431\u0442\u0443)\b", re.I)


def text_of(msg: dict) -> str:
    return str(msg.get("text") or msg.get("caption") or "")


def worth(text: str) -> bool:
    """A short poster caption can still be an announcement when it gives a venue or meeting link."""
    return autoev.worth(text) or bool((_VENUE.search(text) or "\U0001f4cd" in text or meet_link(text)) and autoev.worth(text, min_text=0))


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
    r = one(con, """SELECT c.org_id, o.status FROM chats c LEFT JOIN orgs o ON o.id = c.org_id
        WHERE c.tg_chat_id = ? OR c.tg_chat_id IS NULL AND ? != '' AND lower(rtrim(c.url, '/')) = 'https://t.me/' || ?
        ORDER BY c.tg_chat_id IS NULL, c.org_id IS NULL, c.main DESC, c.id LIMIT 1""", chat["id"], name, name)
    return r["org_id"] if r and r["status"] == "active" else None


def _mirrored(con, org: int, msg: dict) -> int | None:
    """The draft the mirror's own look (autoev) made of this very channel post."""
    from .. import mirror

    o = msg.get("forward_origin") or {}
    channel = mirror.tid((o.get("chat") or {}).get("id"))
    if o.get("type") != "channel" or channel is None or not o.get("message_id"):
        return None
    r = one(con, """SELECT a.event_id FROM tg_post_msgs m JOIN posts p ON p.id = m.post_id AND p.hidden_at IS NULL
        JOIN auto_events a ON a.post_id = p.id AND a.event_id IS NOT NULL
        WHERE m.channel = ? AND m.msg_id = ? AND a.org_id = ?""", channel, o["message_id"], org)
    return r["event_id"] if r else None


def _runs(con, uid: int) -> list[dict]:
    """The active clubs where this verified student makes events ("events" right), by name."""
    return [dict(r) for r in rows(con, """SELECT o.id, o.name FROM org_members m JOIN orgs o ON o.id = m.org_id AND o.status = 'active'
        WHERE m.user_id = ? ORDER BY o.name""", uid) if "events" in rights_of(con, uid, r["id"])]


def _active(con, org: int) -> bool:
    return one(con, "SELECT 1 FROM orgs WHERE id = ? AND status = 'active'", org) is not None


def _reviewers(con, org: int) -> list[int]:
    """Who may answer a suggestion to this club (evlife.review_event)."""
    return [to for (to,) in rows(con, "SELECT user_id FROM org_members WHERE org_id = ? AND role IN ('president', 'vice')", org)
            if "events" in rights_of(con, to, org)]


def find(con, words: str) -> list[dict]:
    """The active orgs these typed words name, the best match first."""
    q = search._Search(words[:64])
    got = [(q.score(search.names(o, "name", "abbr", "slug")), o) for o in rows(con, "SELECT id, name, abbr, slug, i18n FROM orgs WHERE status = 'active' ORDER BY name")]
    return [{"id": o["id"], "name": o["name"]} for n, o in sorted(got, key=lambda x: -x[0]) if n][:PICK_MAX]


def _sender(con, tg_id: int):
    return one(con, """SELECT u.id, u.is_founder AND u.role = 'admin' AS creator, s.user_id IS NOT NULL AS student FROM users u
        LEFT JOIN students s ON s.user_id = u.id AND s.manual = 0 WHERE u.tg_id = ? AND u.banned_at IS NULL
        AND (u.is_founder AND u.role = 'admin' OR s.user_id IS NOT NULL)""", tg_id)


def _answer(con, sender, org: int, staff: bool, eid: int | None) -> tuple[str, dict]:
    """What a forward of a post already looked at says now: its event as this sender may see it, or no event."""
    e = eid and one(con, "SELECT * FROM events WHERE id = ? AND org_id = ? AND hidden_at IS NULL", eid, org)
    if not e or e["status"] == "cancelled":
        return "not", {}
    dest = {"org": org, "event": e["id"]}
    if e["status"] == "published":
        v = Viewer(sender["id"], "user", bool(sender["student"]))
        return ("published", dest) if _visible(con, v, e) else ("not", {})
    if staff:
        return "draft", dest
    if one(con, "SELECT 1 FROM event_reviews WHERE event_id = ? AND asked_at IS NOT NULL", eid):
        return "suggested", dest
    return "not", {}


def _pending_full(con, org: int) -> bool:
    return one(con, """SELECT COUNT(DISTINCT e.id) FROM fwd_events f
        JOIN events e ON e.id = f.event_id AND e.status = 'draft' AND e.hidden_at IS NULL
        JOIN event_reviews r ON r.event_id = e.id AND r.asked_at IS NOT NULL WHERE f.org_id = ?""", org)[0] >= PENDING_MAX


def _retry(con, key: str, claim: int) -> None:
    """Allow the post to be sent again while the attempt still counts towards the day's cap."""
    con.execute("UPDATE fwd_events SET key = key || ':retry:' || rowid WHERE key = ? AND rowid = ?", (key, claim))


async def take(con, cfg, http: httpx.AsyncClient | None, tg_id: int, msg: dict, pick: int | None = None) -> tuple[str, dict]:
    """The forward's outcome and what the answer names: signin, noclub, pick (orgs: [{id, name}]), limit, full (org), nobody (org: no one there to approve it),
    later (the model didn't answer: may be sent again), not (no upcoming event in it), draft / suggested / published
    (org, event)."""
    text = text_of(msg)
    u = _sender(con, tg_id)
    if not u:
        return "signin", {}
    uid = u["id"]
    mine = _runs(con, uid) if u["student"] else []
    runs, src = {o["id"] for o in mine}, _source(con, msg)
    if pick is not None:  # a button under the question: an unlinked announcement, an active org
        if src or not _active(con, pick):
            return "noclub", {}
        org = pick
    elif src:
        org = src
    else:
        return "pick", {"orgs": mine[:PICK_MAX]}
    staff = bool(u["creator"]) or org in runs
    legacy_key = _key(msg, text)
    key = f"{org}:{legacy_key}"
    with tx(con):
        seen = one(con, "SELECT event_id FROM fwd_events WHERE key IN (?, ?) AND org_id = ?", key, legacy_key, org)
        if seen or (mirrored := _mirrored(con, org, msg)):
            return _answer(con, u, org, staff, seen["event_id"] if seen else mirrored)
        if one(con, "SELECT COUNT(*) FROM fwd_events WHERE user_id = ? AND at > ?", uid, now() - 86400)[0] >= FWD_MAX:
            return "limit", {}
        if not staff and not _reviewers(con, org):
            return "nobody", {"org": org}
        if not staff and _pending_full(con, org):
            return "full", {"org": org}
        claim = con.execute("INSERT INTO fwd_events (key, user_id, org_id, at) VALUES (?, ?, ?, ?)", (key, uid, org, now())).lastrowid
    clean = eventfill._fill_contacts(eventfill._paras(text, assistant._one_line).strip(), "event")[0][:eventfill.FILL_MAX]
    posted = int((msg.get("forward_origin") or {}).get("date") or msg.get("date") or now())
    day = time.gmtime(posted + TZ)  # "tomorrow" is the post's tomorrow
    system = eventfill.FILL.format(today=f"{assistant.WEEKDAYS[day.tm_wday]}, {time.strftime('%Y-%m-%d', day)}") + autoev.NOT_ONE
    system += "\nKeep any stated entry fee in the description. Leave out payment instructions and contact details."
    answer = None
    if llm.available(cfg):
        try:  # only a channel with a public username goes to public-text providers; private forwards stay in the EU
            origin = msg.get("forward_origin") or {}
            public = origin.get("type") == "channel" and bool((origin.get("chat") or {}).get("username")) and ai_on(cfg) and accepted(con, uid)
            answer, _ = await llm.chat(cfg, http, [{"role": "system", "content": system}, {"role": "user", "content": clean}], con=con,
                                       only=ai.PUBLIC_PROVIDERS if public else ai.EU_ONLY, chain=ai.chain(cfg), max_tokens=3500,
                                       temperature=0.1, check=autoev.answered, timeout=30, effort="none", log_response=False)
        except (llm.Busy, llm.BadAnswers) as exc:
            log.warning("fwdev: %s", type(exc).__name__)
    if answer is None:
        _retry(con, key, claim)
        return "later", {}
    f = autoev.form(answer, clean, redact_contacts=True)
    if not f:
        return "not", {}
    with tx(con):
        # A deleted account loses its reservation too; signing in again cannot revive its in-flight forward.
        u = _sender(con, tg_id)
        if not u or u["id"] != uid or not one(con, "SELECT 1 FROM fwd_events WHERE key = ? AND rowid = ? AND user_id = ?", key, claim, uid):
            _retry(con, key, claim)
            return "signin", {}
        runs = {o["id"] for o in _runs(con, uid)} if u["student"] else set()
        staff = bool(u["creator"]) or org in runs
        if _source(con, msg) != src or not _active(con, org):
            _retry(con, key, claim)
            return "noclub", {}
        if not staff and not _reviewers(con, org):
            _retry(con, key, claim)
            return "nobody", {"org": org}
        if not staff and _pending_full(con, org):
            _retry(con, key, claim)
            return "full", {"org": org}
        if had := _mirrored(con, org, msg) or autoev.dup(con, org, f):
            con.execute("UPDATE fwd_events SET event_id = ? WHERE key = ?", (had, key))
            return _answer(con, u, org, staff, had)
        # A forward requests a draft to review, even when the club's mirrored posts may publish automatically.
        eid, _ = autoev.draft(con, org, f, clean, posted, by=uid, own=False)
        con.execute("UPDATE fwd_events SET event_id = ? WHERE key = ?", (eid, key))
        if staff:
            return "draft", {"org": org, "event": eid}
        con.execute("INSERT INTO event_reviews (event_id, asked_at) VALUES (?, ?)", (eid, now()))
        for to in _reviewers(con, org):
            notify(con, to, "fwd_suggest", f"fs:{org}:{now() // 86400}")  # one a day per club, however many came
    return "suggested", {"org": org, "event": eid}


from . import assistant, autoev, eventfill, search  # noqa: E402  (they import the other domains last too)
from .account.consents import accepted, ai_on  # noqa: E402
from .seats import _visible, notify  # noqa: E402
