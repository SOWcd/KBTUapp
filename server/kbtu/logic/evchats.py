"""An event's own Telegram group, and the bot as the guard of join requests (seats.py is the map)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import sqlite3
import time

from ..db import tx

from .core import ApiError, Viewer, can, one


# ------------------------------------------------------------ event chats (no userbot)
# "Create chat" opens t.me/<bot>?startgroup=ec_<token>&admin=...: Telegram lets the organizer make or pick a group and
# adds the bot as its admin; the bot's /start there carries the token, so the group is this event's. The bot makes a
# join-request link and lets in only those signed up, approved volunteers and the club's team. The group is the
# organizer's own (they made it); the bot only lets people in.
# ponytail: someone who cancels stays in the group; the organizer removes them by hand if it matters.

def _chat_ok(con, e: sqlite3.Row, uid: int) -> bool:
    """Who the event's group takes: going (paid ones once paid), an approved volunteer, a member of the club."""
    return bool(one(con, """SELECT 1 FROM registrations WHERE event_id = ? AND user_id = ? AND status = 'going'
        UNION ALL SELECT 1 FROM volunteers WHERE event_id = ? AND user_id = ? AND status = 'yes'
        UNION ALL SELECT 1 FROM org_members WHERE org_id = ? AND user_id = ?""", e["id"], uid, e["id"], uid, e["org_id"], uid))


def _organizers(con, v: Viewer, eid: int) -> None:
    """The event's own organizers, not the admin from Admin (a new token or link would cut the organizers' own: the
    creator acts as its President), and not a cancelled event."""
    if v.staff_org and not v.lent_full:
        raise ApiError("forbidden", "staff")
    if _staff_event(con, v, eid, "events")["status"] == "cancelled":
        raise ApiError("closed")


def chat_start(con, v: Viewer, eid: int) -> str:
    """The token for "Create chat" (the organizers'): a new one each time, the old link stops working."""
    with tx(con):
        _organizers(con, v, eid)
        token = secrets.token_urlsafe(12)
        con.execute("UPDATE events SET chat_token = ? WHERE id = ?", (token, eid))
    return token


def chat_set(con, v: Viewer, eid: int, link: str | None) -> str | None:
    """"Paste the group's link": the organizers' own group by any t.me or invite link (chat_link), shown at once to
    those _chat_ok lets in; None removes it. Our bot isn't in that group, so whoever has the link gets in: a group the
    bot linked stops being the event's (its join requests no longer ours to decide). Rights as chat_start's."""
    with tx(con):
        _organizers(con, v, eid)
        url = chat_link(link[:200]) if link else None
        if link and not url:
            raise ApiError("bad_input", "link")
        con.execute("UPDATE events SET chat_link = ?, chat_id = NULL, chat_token = NULL WHERE id = ?", (url, eid))
    return url


def chat_claim(con, token: str, tg_id: int, chat_id: int) -> sqlite3.Row | None:
    """The bot's /start ec_<token> in a group from someone who may run the event: the event, its token spent; else None."""
    with tx(con):
        e = one(con, "SELECT * FROM events WHERE chat_token = ?", token)
        u = one(con, """SELECT u.id, u.role FROM users u JOIN students s ON s.user_id = u.id
            WHERE u.tg_id = ? AND u.banned_at IS NULL AND s.manual = 0""", tg_id)
        if not e or not u or not can(con, Viewer(u["id"], u["role"], True), e["org_id"], "events"):
            return None
        # a group another club's event or any chat of the app's list already holds stays theirs; the same club's earlier
        # event gives its group up to this one
        if core.chat_owners(con, chat_id) - {e["org_id"]} or one(con, "SELECT 1 FROM chats WHERE tg_chat_id = ? AND org_id IS NOT ?", chat_id, e["org_id"]):
            return None  # a synced chat too
        con.execute("UPDATE events SET chat_id = NULL, chat_link = NULL WHERE chat_id = ? AND id != ?", (chat_id, e["id"]))
        con.execute("UPDATE events SET chat_token = NULL, chat_id = ?, chat_link = NULL WHERE id = ?", (chat_id, e["id"]))
        return e


def chat_join(con, chat_id: int, tg_id: int) -> bool | None:
    """A join request to an event's group: True let in, False not; None when the group is no event's."""
    e = one(con, "SELECT * FROM events WHERE chat_id = ?", chat_id)
    if not e:
        return None
    u = one(con, "SELECT id FROM users WHERE tg_id = ?", tg_id)
    return bool(u and _chat_ok(con, e, u["id"]))


def guard_join(con, chat_id: int, tg_id: int) -> str:
    """A join request in a chat that made our bot its guard (Bot API 10.1 join request queries): an event's group keeps
    its own rule; a chat linked in the app (a club's, the chats list): a confirmed student in, a banned person out, the
    rest ("app") get the app to sign up; a chat the app doesn't know: its admins decide ("queue"; any chat can name us
    its guard, and it mustn't learn who our students are)."""
    ev = chat_join(con, chat_id, tg_id)
    if ev is not None:  # a ban outranks a ticket: else a banned attendee is let in
        return "approve" if ev and not one(con, "SELECT 1 FROM users WHERE tg_id = ? AND banned_at IS NOT NULL", tg_id) else "decline"
    if not one(con, "SELECT 1 FROM chats WHERE tg_chat_id = ? AND status IN ('live', 'org')", chat_id):
        return "queue"
    u = one(con, """SELECT u.banned_at, s.user_id AS student FROM users u
        LEFT JOIN students s ON s.user_id = u.id AND s.manual = 0 WHERE u.tg_id = ?""", tg_id)  # typed-in, unconfirmed: not yet
    return "decline" if u and u["banned_at"] else "approve" if u and u["student"] else "app"


GUARD_TTL = 15 * 60  # a guarded request's app link, then join again


def guard_token(key: bytes, chat_id: int, tg_id: int, qid: str) -> str:
    """The app's link for a guarded join request: who, where, which query, when, signed (no row kept: nothing to delete)."""
    body = base64.urlsafe_b64encode(json.dumps([chat_id, tg_id, qid, int(time.time())], separators=(",", ":")).encode()).decode().rstrip("=")
    return body + "." + hmac.new(key, body.encode(), hashlib.sha256).hexdigest()[:24]


def guard_read(key: bytes, token: str) -> tuple[int, int, str]:
    """(chat, Telegram id, query) from guard_token's link; forbidden when it's forged, gone when it's old."""
    body, _, sig = (token or "").partition(".")
    if not body or not hmac.compare_digest(sig.encode(), hmac.new(key, body.encode(), hashlib.sha256).hexdigest()[:24].encode()):  # bytes: a forged é is a 403, not a 500
        raise ApiError("forbidden")
    chat_id, tg_id, qid, at = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    if at < time.time() - GUARD_TTL:
        raise ApiError("conflict", "expired")
    return int(chat_id), int(tg_id), str(qid)


# the other domains' and organizing's, imported last (as seats.py does): each needs their names only
# when a function runs
from . import core  # noqa: E402
from .chatlist import chat_link  # noqa: E402
from .organizing import _staff_event  # noqa: E402
