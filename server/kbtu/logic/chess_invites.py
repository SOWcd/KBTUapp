"""Chess challenges, split from chess: inviting a friend or a searchable stranger, answering, and muting a sender.
INVITE_ALLOWED and STRANGER_RELEASE are read through chess, where they are set."""
from __future__ import annotations

import re

from ..db import tx
from . import chess, core
from .core import ApiError, Viewer, one
from .seats import notify
from .chess import (DECLINE_LIFE, DEFAULT_CONTROL, FRIENDS, INVITE_LIFE, SEARCHABLE, _clock, _pair, _player, _ready, _start,
    _student, lobby)


def set_invite_mute(con, v: Viewer, uid: int, muted: bool) -> dict:
    with tx(con):
        _student(con, v)
        if muted:
            if not (one(con, "SELECT 1 WHERE " + FRIENDS.format(a="?1", b="?2"), v.id, uid)
                    or one(con, "SELECT 1 FROM chess_invites WHERE from_id = ? AND to_id = ?", uid, v.id)
                    or one(con, "SELECT 1 FROM chess_invite_limits WHERE user_id = ? AND to_id = ?", uid, v.id)):
                raise ApiError("not_found")
            con.execute("INSERT OR IGNORE INTO chess_invite_mutes VALUES (?, ?)", (v.id, uid))
        else:
            con.execute("DELETE FROM chess_invite_mutes WHERE user_id = ? AND from_id = ?", (v.id, uid))
    return lobby(con, v)


def _invite_muted(con, uid: int, sender: int) -> bool:
    return one(con, "SELECT 1 FROM chess_invite_mutes WHERE user_id = ? AND from_id = ?", uid, sender) is not None


def invitation_sender(con, uid: int, iid: int) -> str | None:
    """Resolve the recipient's pending, unmuted challenge at delivery time."""
    sender = one(con, """SELECT from_id FROM chess_invites WHERE id = ? AND to_id = ?
        AND status = 'pending' AND at > ?""", iid, uid, core.now() - INVITE_LIFE)
    if not sender or _invite_muted(con, uid, sender[0]) or not _pair(con, uid, sender[0], True):
        return None
    person = one(con, core.PERSON + " WHERE u.id = ?", sender[0])
    return core.shown_name(person) if person else None


def _stranger_ok(con, uid: int) -> bool:
    p = _player(con, uid)
    return bool(p and p["joined_at"] >= chess.STRANGER_RELEASE)


def _daily_invites(con, uid: int) -> None:
    if one(con, "SELECT COUNT(*) FROM chess_invite_limits WHERE user_id = ? AND at > ?", uid, core.now() - INVITE_LIFE)[0] >= 20:
        raise ApiError("rate_limited", "chess_invites")


def invite(con, v: Viewer, uid: int, control: str = DEFAULT_CONTROL, ranked: bool = False, username: str | None = None) -> dict:
    from .profiles import search_invite_attempt

    _student(con, v)
    # Sender-only checks first: a sender who can't challenge anyone must learn nothing about the target.
    with tx(con):
        _ready(con, v.id)
        _daily_invites(con, v.id)
    friend = one(con, "SELECT 1 WHERE " + FRIENDS.format(a="?1", b="?2"), v.id, uid)
    searching = username is not None or not friend
    if searching:
        # Commit even a missing, closed, mismatched or malformed target's attempt before validation.
        search_invite_attempt(con, v)
    _clock(control)
    with tx(con):
        _student(con, v)
        _ready(con, v.id)
        if not _pair(con, v.id, uid, False):
            raise ApiError("not_found", "chess_target")
        friend = one(con, "SELECT 1 WHERE " + FRIENDS.format(a="?1", b="?2"), v.id, uid)
        if not searching and not friend:
            # A friendship removed before this transaction cannot bypass the search allowance.
            raise ApiError("not_found", "chess_target")
        # Outside the friends list, require the exact handle the sender searched for.
        if searching or not friend:
            handle = (username or "").strip()
            if ranked or not re.fullmatch(r"@[A-Za-z0-9_]{4,32}", handle) or not one(
                    con, f"SELECT 1 FROM users u WHERE u.id = ? AND {SEARCHABLE.format(u='u')} AND lower(u.tg_username) = lower(?)",
                    uid, handle[1:]) or (not friend and (not _stranger_ok(con, uid) or _invite_muted(con, uid, v.id))):
                raise ApiError("not_found", "chess_target")
        t = core.now()
        if not friend and one(con, """SELECT 1 FROM chess_invite_limits
                WHERE user_id = ? AND to_id = ? AND declined_at > ?""", v.id, uid, t - DECLINE_LIFE):
            raise ApiError("not_found", "chess_target")
        pending = """i.status = 'pending' AND i.at > ?3
            AND ((i.from_id = ?1 AND i.to_id = ?2) OR (i.from_id = ?2 AND i.to_id = ?1))"""
        pair = (v.id, uid, t - INVITE_LIFE)
        found = one(con, f"SELECT i.from_id FROM chess_invites i WHERE {pending} AND {chess.INVITE_ALLOWED}", *pair)
        if found and found["from_id"] != v.id:
            raise ApiError("conflict", "chess_incoming")
        if not found:
            _daily_invites(con, v.id)
            if (one(con, "SELECT 1 FROM chess_invite_limits WHERE user_id = ? AND to_id = ? AND at > ?",
                       v.id, uid, t - (INVITE_LIFE if searching or not friend else 120))
                or one(con, "SELECT 1 FROM chess_invites WHERE from_id = ? AND to_id = ? AND at > ?",
                       v.id, uid, t - (INVITE_LIFE if searching or not friend else 120))):
                raise ApiError("rate_limited", "chess_invites")
        if not found:
            # one bot message per friend a day: cancel and re-invite every 2 minutes must not become 20 DMs
            told = friend and one(con, "SELECT 1 FROM chess_invite_limits WHERE user_id = ? AND to_id = ? AND at > ?", v.id, uid, t - INVITE_LIFE)
            con.execute("INSERT INTO chess_invite_limits (user_id, to_id, at) VALUES (?, ?, ?)", (v.id, uid, t))
            # Close pending challenges that no longer apply before creating a new one for the pair.
            con.execute(f"UPDATE chess_invites AS i SET status = 'closed' WHERE {pending}", pair)
            iid = con.execute("""INSERT INTO chess_invites (from_id, to_id, at, status, time_control, ranked, via_search)
                VALUES (?, ?, ?, 'pending', ?, ?, ?)""", (v.id, uid, t, control, int(ranked), not friend)).lastrowid
            if friend and not told and not _invite_muted(con, uid, v.id):
                notify(con, uid, "chess_invite", f"ch:{iid}")
    return lobby(con, v)


def answer(con, v: Viewer, iid: int, action: str) -> dict:
    with tx(con):
        _student(con, v)
        col = "from_id" if action == "cancel" else "to_id"
        r = one(con, f"SELECT * FROM chess_invites WHERE id = ? AND {col} = ? AND status = 'pending' AND at > ?",
                iid, v.id, core.now() - INVITE_LIFE)
        if not r:
            raise ApiError("not_found")
        if action == "accept":
            if not _pair(con, v.id, r["from_id"], False) or not one(
                    con, f"SELECT 1 FROM chess_invites i WHERE i.id = ? AND {chess.INVITE_ALLOWED}", iid):
                raise ApiError("not_found")
            _start(con, _ready(con, v.id), _ready(con, r["from_id"]), bool(r["ranked"]), r["time_control"],
                   friend_challenge=not r["via_search"])
        elif action == "decline" and (r["via_search"] or not one(
                con, "SELECT 1 WHERE " + FRIENDS.format(a="?1", b="?2"), r["from_id"], v.id)):
            con.execute("""UPDATE chess_invite_limits SET declined_at = ?
                WHERE user_id = ? AND to_id = ? AND at = ?""", (core.now(), r["from_id"], v.id, r["at"]))
        con.execute("UPDATE chess_invites SET status = 'closed' WHERE id = ?", (iid,))
    return lobby(con, v)
