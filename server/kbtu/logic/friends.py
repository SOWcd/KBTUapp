"""Friends: requests and their quiet decline, the Friends page, finding a student by @username, the invite link
(profiles.py is the map)."""
from __future__ import annotations

import re
import sqlite3

from ..db import tx

from .core import NO_END, PERSON, PERSON_COLS, ApiError, Viewer, cards, need_student, one, person_ref, rows, short_name


# ---------------------------------------------------------------- friends

FRIEND_ASKS_A_DAY = 500  # no limit for a person (20 a day stops an initiation crowd); only a script hits it
REASK_AFTER = 30 * 86400    # a declined request looks pending to the asker this long, then they may ask again
# The reverse check also covers requests recorded before we hid the quiet decline at the time of a reverse ask.
_OUTGOING = """(r.status = 'pending' OR (r.status = 'declined' AND r.decided_at > ? AND r.hidden = 0
    AND NOT EXISTS (SELECT 1 FROM friend_requests other WHERE other.from_id = r.to_id AND other.to_id = r.from_id
        AND other.status = 'pending')))"""


def friendship(con, me: int, uid: int) -> str:
    """'friends' | 'requested' (mine, waiting; a quiet decline looks the same for 30 days) | 'incoming' | 'none'."""
    if one(con, "SELECT 1 FROM friendships WHERE a = ? AND b = ?", min(me, uid), max(me, uid)):
        return "friends"
    if one(con, "SELECT 1 FROM friend_requests WHERE from_id = ? AND to_id = ? AND status = 'pending'", uid, me):
        return "incoming"
    if one(con, f"SELECT 1 FROM friend_requests r WHERE r.from_id = ? AND r.to_id = ? AND {_OUTGOING}",
           me, uid, core.now() - REASK_AFTER):
        return "requested"
    return "none"


def _student(con, uid: int | None) -> sqlite3.Row:
    p = one(con, PERSON + " WHERE u.id = ? AND s.user_id IS NOT NULL", uid) if uid else None
    if not p:
        raise ApiError("not_found")
    return p


def _befriend(con, a: int, b: int) -> None:
    """Friends from now on; requests between the two, either way, are settled by it. Each hears it from the bot
    except the one who made it happen (the caller notifies the other)."""
    con.execute("INSERT OR IGNORE INTO friendships (a, b, created_at) VALUES (?, ?, ?)", (min(a, b), max(a, b), core.now()))
    con.execute("DELETE FROM meta WHERE key = 'birthdays_hour'")  # a new friend can still hear on today's birthday
    con.execute("""UPDATE friend_requests SET status = 'accepted', decided_at = ? WHERE status = 'pending'
        AND ((from_id = ? AND to_id = ?) OR (from_id = ? AND to_id = ?))""", (core.now(), a, b, b, a))
    con.execute("DELETE FROM friend_requests WHERE status = 'declined' AND ((from_id = ? AND to_id = ?) OR (from_id = ? AND to_id = ?))", (a, b, b, a))


def _friend_row(p: sqlite3.Row, at: int, friend: bool = True) -> dict:
    """Full names only between friends; a request shows the short one, with course and school like any card."""
    name = f"{p['first_name']} {p['last_name']}".strip() if friend else short_name(p)
    return {"person": person_ref(p), "fullName": name, "course": p["course"], "school": p["school"], "at": at}


def friends(con, v: Viewer) -> dict:
    """The Friends page: friends (full names), requests both ways, and the coming events friends go to (only
    those who let friends see it; the card lists them)."""
    need_student(v)
    cols = PERSON_COLS + ", s.course, s.school"
    # closest first, not by the alphabet: the events we both went to, the clubs we share (a club weighs two
    # events), then the newest friends; my events whose guests friends may see are read once, not once per friend
    mine = [_friend_row(p, p["since"]) for p in rows(con, f"""WITH shared AS MATERIALIZED (SELECT r1.event_id FROM registrations r1
            WHERE r1.user_id = ? AND r1.status = 'going' AND {core.GUESTS_SEEN.format(e='r1.event_id')})
        SELECT {cols}, f.created_at AS since FROM friendships f
        JOIN users u ON u.id = CASE WHEN f.a = ? THEN f.b ELSE f.a END JOIN students s ON s.user_id = u.id
        WHERE f.a = ? OR f.b = ?
        ORDER BY (SELECT COUNT(*) FROM shared JOIN registrations r2 ON r2.event_id = shared.event_id
                  WHERE r2.user_id = u.id AND r2.status = 'going' AND u.show_going = 1)
               + 2 * (SELECT COUNT(*) FROM org_members a JOIN org_members b ON b.org_id = a.org_id WHERE a.user_id = ? AND b.user_id = u.id) DESC,
               f.created_at DESC, s.first_name""", v.id, v.id, v.id, v.id, v.id)]
    at = core.now()
    incoming = [_friend_row(p, p["at"], False) for p in rows(con, f"""SELECT {cols}, r.created_at AS at FROM friend_requests r
        JOIN users u ON u.id = r.from_id JOIN students s ON s.user_id = u.id
        WHERE r.to_id = ? AND r.status = 'pending' ORDER BY r.created_at DESC""", v.id)]
    outgoing = [{**_friend_row(p, p["at"], False), **({"cvShared": True} if p["cv_shared"] and p["at"] > at - friend_cv.LIFE else {})}
        for p in rows(con, f"""SELECT {cols}, r.created_at AS at, r.cv_shared FROM friend_requests r
        JOIN users u ON u.id = r.to_id JOIN students s ON s.user_id = u.id
        WHERE r.from_id = ? AND {_OUTGOING} AND NOT EXISTS
            (SELECT 1 FROM friendships f WHERE f.a = MIN(r.from_id, r.to_id) AND f.b = MAX(r.from_id, r.to_id))
        ORDER BY r.created_at DESC""",
        v.id, at - REASK_AFTER)]
    going = visible_events(con, v, rows(con, f"""SELECT DISTINCT e.* FROM registrations r JOIN events e ON e.id = r.event_id JOIN users u ON u.id = r.user_id
        WHERE r.status = 'going' AND u.show_going = 1 AND e.status = 'published' AND COALESCE(e.ends_at, e.starts_at + {NO_END}) > ?
        AND {core.GUESTS_SEEN.format(e='e.id')}
        AND r.user_id IN (SELECT b FROM friendships WHERE a = ? UNION SELECT a FROM friendships WHERE b = ?)
        ORDER BY e.starts_at LIMIT 30""", core.now(), v.id, v.id))  # school, sign-ups and roles read once, not per event
    lit = streaks(con, [r["person"]["id"] for r in mine])  # friends only: their flames by mine on Profile, their records
    for r in mine:
        r["best"], r["streak"] = lit.get(r["person"]["id"], (0, 0))
    return {"friends": mine, "incoming": incoming, "outgoing": outgoing, "going": cards(con, v, going),
            "contactRequests": friend_contact.incoming(con, v), "suggest": pymk.shown(con, v)}  # People you may know: with the page, never fetched on open


def find_student(con, v: Viewer, username: str) -> dict:
    """A student by Telegram @username (public in Telegram anyway), with where the two of us stand."""
    need_student(v)
    name = username.strip().lstrip("@")
    if not re.fullmatch(r"[A-Za-z0-9_]{4,32}", name):
        raise ApiError("bad_input")
    u = one(con, "SELECT u.id FROM users u JOIN students s ON s.user_id = u.id WHERE lower(u.tg_username) = lower(?)", name)
    p = _student(con, u["id"] if u else None)
    me = p["id"] == v.id
    state = "none" if me else friendship(con, v.id, p["id"])
    # a stranger's real name counts as a profile opened, as in person(): @usernames from the chats can't be mapped to names in bulk
    if not me and state != "friends" and v.role not in ("admin", "moderator") and not one(
            con, """SELECT 1 FROM org_members a JOIN org_members b ON b.org_id = a.org_id JOIN orgs o ON o.id = a.org_id
                WHERE a.user_id = ? AND b.user_id = ? AND o.status = 'active'""", v.id, p["id"]):
        _stranger_view(con, v, p["id"])
    s = one(con, "SELECT course, school FROM students WHERE user_id = ?", p["id"])
    out = {"person": person_ref(p), "course": s["course"], "school": s["school"], "friendship": state, "me": me}
    return {**out, "closed": True} if state == "none" and not _can_friend(con, p["id"], v.id) else out


def _can_friend(con, uid: int, me: int) -> bool:
    """Their "Can add me as a friend" (Settings): off, nobody may send them a new request; nor across a block either
    way (forum.block), which looks the same: requests closed"""
    return bool(one(con, "SELECT can_friend FROM users WHERE id = ?", uid)[0]) and not blocked(con, me, uid)


def blocked(con, a: int, b: int) -> bool:
    """Either of the two blocked the other (forum.block)"""
    return bool(one(con, "SELECT 1 FROM blocks WHERE (user_id = ? AND blocked_id = ?) OR (user_id = ? AND blocked_id = ?)", a, b, b, a))


def ask_friend(con, v: Viewer, uid: int, cv: object = None, cv_consent: object = None) -> dict:
    """Add friend: a request the other one answers; if they had asked me already, this is the answer (friends now).
    A request after a quiet decline changes nothing for 30 days and says nothing to anyone."""
    need_student(v)
    if uid == v.id:
        raise ApiError("bad_input")
    document = friend_cv.prepare(cv, cv_consent) if cv is not None else None
    with tx(con):
        p = _student(con, uid)
        state = friendship(con, v.id, uid)
        if state == "incoming":
            _befriend(con, v.id, uid)
            notify(con, uid, "friend_new", f"fn:{v.id}:{core.now() // 86400}")
            state = "friends"
        elif state == "none" and con.execute("UPDATE friend_requests SET hidden = 0 WHERE from_id = ? AND to_id = ? AND status = 'declined' AND decided_at > ?",
                                             (v.id, uid, core.now() - REASK_AFTER)).rowcount:
            state = "requested"  # re-asking within a quiet decline's 30 days sends nothing
        elif state == "none":
            if not _can_friend(con, uid, v.id):
                raise ApiError("closed")
            _stranger_view(con, v, uid)
            at = core.now()
            if one(con, "SELECT COUNT(*) FROM friend_requests WHERE from_id = ? AND created_at > ?", v.id, at - 86400)[0] >= FRIEND_ASKS_A_DAY:
                raise ApiError("rate_limited")
            if document is not None:
                core.need_current_student(con, v)
            con.execute("""INSERT INTO friend_requests (from_id, to_id, status, created_at, cv_shared) VALUES (?, ?, 'pending', ?, ?)
                ON CONFLICT (from_id, to_id) DO UPDATE SET status = 'pending', created_at = excluded.created_at,
                decided_at = NULL, hidden = 0, cv_shared = excluded.cv_shared""", (v.id, uid, at, int(document is not None)))
            # asking them myself takes my quiet "no" back
            con.execute("DELETE FROM friend_requests WHERE from_id = ? AND to_id = ? AND status = 'declined'", (uid, v.id))
            if document is not None:
                con.execute("INSERT INTO friend_request_cvs VALUES (?, ?, ?, ?, ?)", (v.id, uid, document, friend_cv.CONSENT, at + friend_cv.LIFE))
            notify(con, uid, "friend_request", f"fq:{v.id}:{core.now() // 86400}")
            state = "requested"
    return {"person": person_ref(p), "friendship": state}


def answer_friend(con, v: Viewer, uid: int, accept: bool) -> dict:
    need_student(v)
    with tx(con):
        if not one(con, "SELECT 1 FROM friend_requests WHERE from_id = ? AND to_id = ? AND status = 'pending'", uid, v.id):
            # the same answer again (its first reply was lost on a bad network): what it did, not an error
            if one(con, "SELECT 1 FROM friend_requests WHERE from_id = ? AND to_id = ? AND status = ?", uid, v.id, "accepted" if accept else "declined") \
                    and (not accept or one(con, "SELECT 1 FROM friendships WHERE a = ? AND b = ?", min(v.id, uid), max(v.id, uid))):
                return friends(con, v)
            raise ApiError("not_found")
        if accept:
            _befriend(con, v.id, uid)
            notify(con, uid, "friend_new", f"fn:{v.id}:{core.now() // 86400}")
        else:  # quietly: the asker keeps seeing "request sent"
            con.execute("UPDATE friend_requests SET status = 'declined', decided_at = ? WHERE from_id = ? AND to_id = ?", (core.now(), uid, v.id))
    return friends(con, v)


def take_back_request(con, v: Viewer, uid: int) -> None:
    """Cancel my waiting request. A quietly declined one looks the same to me, so it goes from my list the same way
    (else it comes back on the next load, which also tells me I was declined); its row stays,
    hidden, and still holds the 30 days."""
    with tx(con):
        need_student(v)
        con.execute("DELETE FROM friend_requests WHERE from_id = ? AND to_id = ? AND status = 'pending'", (v.id, uid))
        con.execute("UPDATE friend_requests SET hidden = 1 WHERE from_id = ? AND to_id = ? AND status = 'declined'", (v.id, uid))
        pymk.forget(con, v.id, uid)  # a request taken back isn't offered again as a suggestion


def unfriend(con, v: Viewer, uid: int) -> None:
    """Quietly; either side, any time."""
    need_student(v)
    with tx(con):
        con.execute("DELETE FROM friendships WHERE a = ? AND b = ?", (min(uid, v.id), max(uid, v.id)))
        pymk.forget(con, v.id, uid)  # never back as a suggestion either way


def _inviter(con, code: object) -> sqlite3.Row:
    """Whose invite link r_<link code> this is (a student's; the code, never a user ID)."""
    p = one(con, PERSON + " WHERE u.link_code = ? AND s.user_id IS NOT NULL AND u.banned_at IS NULL", code) \
        if isinstance(code, str) and re.fullmatch(r"[A-Z2-7]{10}", code) else None
    if not p:
        raise ApiError("not_found")
    return p


def link_card(con, v: Viewer, code: object) -> dict:
    """My one invite link opened (the referral link and the friend link are one): whose it is and where we
    stand ('self' on my own). Adds nobody. Guests too: the inviter posted it, and the bot's card already shows their
    name; the 50-bit code can't be walked."""
    p = _inviter(con, code)
    state = "self" if p["id"] == v.id else friendship(con, v.id, p["id"]) if v.student else "none"
    return {"person": person_ref(p), "friendship": state, "registered": v.student}  # the viewer when the link opened


def add_by_link(con, v: Viewer, code: object) -> dict:
    """The landing's one tap: friends at once, no request (sharing the link was the inviter's yes). My request they
    quietly declined still holds for its 30 days (it stays 'requested', as everywhere)."""
    need_student(v)
    p = _inviter(con, code)
    if p["id"] == v.id:
        raise ApiError("bad_input")
    out = {"person": person_ref(p)}
    with tx(con):
        state = friendship(con, v.id, p["id"])
        if state == "friends":
            return {**out, "friendship": "friends", "created": False}
        if state != "incoming" and one(con, "SELECT 1 FROM friend_requests WHERE from_id = ? AND to_id = ? AND status = 'declined' AND decided_at > ?",
                                      v.id, p["id"], core.now() - REASK_AFTER):
            return {**out, "friendship": "requested", "created": False}
        if blocked(con, v.id, p["id"]):  # a block either way (forum.block): as if their requests were off
            raise ApiError("closed")
        # ponytail: counts every new friend of mine today, not only by links; a per-link log if that ever bites
        if one(con, "SELECT COUNT(*) FROM friendships WHERE (a = ? OR b = ?) AND created_at > ?", v.id, v.id, core.now() - 86400)[0] >= FRIEND_ASKS_A_DAY:
            raise ApiError("rate_limited")  # a stranger collecting posted links for friends' full names and plans
        _befriend(con, v.id, p["id"])
        notify(con, p["id"], "friend_new", f"fn:{v.id}:{core.now() // 86400}")
    return {**out, "friendship": "friends", "created": True}


def friend_joined(con, v: Viewer, since: int) -> dict:
    """While my invite QR is on screen (AddFriend): the newest friend since then, to celebrate."""
    need_student(v)
    r = one(con, """SELECT CASE WHEN a = ? THEN b ELSE a END AS uid, created_at FROM friendships WHERE (a = ? OR b = ?) AND created_at > ?
        ORDER BY created_at DESC LIMIT 1""", v.id, v.id, v.id, since)
    return {"usedBy": person_ref(_student(con, r["uid"])) if r else None, "at": r["created_at"] if r else since}


# the other domains', imported last: they import this one too, and each needs the other's names only
# when a function runs
from . import core, friend_contact, friend_cv, pymk  # noqa: E402
from .medals import streaks  # noqa: E402
from .profiles import _stranger_view  # noqa: E402
from .seats import notify, visible_events  # noqa: E402
