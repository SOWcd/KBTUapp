"""The volunteers ledger: who runs a session's door, their shifts from its scans, and its hand-over link (checkin calls
these)."""
from __future__ import annotations

import hashlib
import json
import secrets

from ..db import tx
from .core import ApiError, Viewer, log_action, now, one, rows
from .vol import FROM, GRACE, HAND_MAX, RESOLVE_FOR, SHIFT_CAP, _edit, _found, _org, _president, org_id
from . import vol


def _held(con, uid: int, s) -> bool:
    """The hand-over link's holder, while it lasts: not taken back, still a member and a student, until GRACE after Finish."""
    t = now()
    return (s["ended_at"] is None or s["ended_at"] > t - GRACE) and bool(one(con, """SELECT 1 FROM vol_hands h
        JOIN vol_meets m ON m.session_id = h.session_id JOIN org_members x ON x.org_id = m.org_id AND x.user_id = h.user_id
        JOIN students st ON st.user_id = h.user_id AND st.manual = 0
        WHERE h.session_id = ? AND h.user_id = ? AND h.revoked_at IS NULL AND h.created_at > ?""", s["id"], uid, t - HAND_MAX))


def holds(con, v: Viewer, s) -> bool:
    """This session's door was handed to me (take): I may start it, show its QR, switch to leaving, finish, and answer
    for the unmarked. Nothing else of it (the CSV, the helpers, another session) is mine."""
    return bool(vol.ORG and v.student and _held(con, v.id, s))


def _mine(con, s) -> bool:
    """The ledger's club's session; never an event team's old session (no shifts, no hours)"""
    return bool(s["org_id"] and s["org_id"] == org_id(con) and not s["crew_event_id"])


def paired(con, s, v: Viewer) -> None:
    """This person's Start began the session (started). A President, a Vice or the link's holder is noted as running
    this door (the same meta mark as a member showing an event's QR, checkin.control): only for what they did
    themselves, never a later tap."""
    if _mine(con, s) and (_president(con, v, s["org_id"]) or vol.holds(con, v, s)):
        con.execute("INSERT OR IGNORE INTO meta (key, value) VALUES (?, '1')", (f"qrshow:{s['id']}:{v.id}",))


def started(con, s, v: Viewer) -> None:
    """checkin.control: this person's Start began the session (ids only in the log)."""
    if _mine(con, s):
        paired(con, s, v)
        log_action(con, v.id, "vol_session_start", f"qr:{s['id']}")


def on_shift(con, s, uid: int) -> bool:
    """An open shift of mine at this session of the club (checkin.mark: who ran the door has no scan of their own to leave by)."""
    return bool(s["org_id"] and s["org_id"] == org_id(con) and one(con, """SELECT 1 FROM vol_shifts h JOIN vol_people p ON p.id = h.vol_id
        WHERE p.user_id = ? AND h.session_id = ? AND h.out_at IS NULL AND h.gone_at IS NULL""", uid, s["id"]))


def _runners(con, s) -> list[int]:
    """Who ran this door (started, paired) and still may: a role or a link lost since doesn't count."""
    k = f"qrshow:{s['id']}:"
    return [u for u in (int(r[0][len(k):]) for r in rows(con, "SELECT key FROM meta WHERE key >= ? AND key < ?", k, k[:-1] + ";"))
            if _held(con, u, s) or one(con, """SELECT 1 FROM org_members m JOIN students st ON st.user_id = m.user_id AND st.manual = 0
                WHERE m.org_id = ? AND m.user_id = ? AND m.role IN ('president', 'vice')""", s["org_id"], u)]


def finished(con, s, by: int, t: int) -> None:
    """Finish (inside checkin.control's transaction): who ran the door was there to the end, their own open shift closes
    now. Every other open shift, the one who pressed Finish too, stays open, 0 minutes, until someone answers for it (resolve)."""
    if not _mine(con, s):
        return
    for u in _runners(con, s):
        con.execute("""UPDATE vol_shifts SET out_at = ?, out_by = ? WHERE session_id = ? AND out_at IS NULL AND gone_at IS NULL AND in_at < ?
            AND vol_id IN (SELECT id FROM vol_people WHERE org_id = ? AND user_id = ?)""", (t, u, s["id"], t, s["org_id"], u))
    log_action(con, by, "vol_session_finish", f"qr:{s['id']}", json.dumps({"duration": t - s["started_at"]}))


def _end(in_at: int, out_at: int, sid: int | None, started: int | None) -> int:
    """Where a shift's hours stop: its check-out, 12 h after its check-in, 12 h after its session's Start, whichever is
    first. A shift once entered by hand (no session) stays as recorded."""
    if sid is None:
        return out_at
    return max(in_at, min(out_at, in_at + SHIFT_CAP, *([started + SHIFT_CAP] if started else [])))


def _open(con, s) -> bool:
    """This finished session's unmarked may still be answered for: finished since the feature came, RESOLVE_FOR ago at most."""
    f = one(con, "SELECT value FROM meta WHERE key = ?", FROM)
    return s["ended_at"] is not None and bool(f) and int(f[0]) <= s["ended_at"] > now() - RESOLVE_FOR


def _thash(token: object) -> str:
    return hashlib.sha256(f"kbtu-vol-hand:{token}".encode("utf-8", "replace")).hexdigest()


def _door(con, v: Viewer, sid: object, lead_only: bool = False):
    """(session, am I the President or a Vice) of a session of the club whose door is mine (lead_only: as the President
    or a Vice); raises otherwise."""
    org = _org(con)
    s = _found(isinstance(sid, int) and one(con, "SELECT s.* FROM qr_sessions s JOIN vol_meets m ON m.session_id = s.id WHERE s.id = ? AND m.org_id = ?", sid, org))
    lead = _president(con, v, org)
    if not lead and (lead_only or not vol.holds(con, v, s)):
        raise ApiError("forbidden")
    return s, lead


def _door_view(con, s, lead: bool) -> dict:
    """After Finish: every shift nobody checked out of, answered for or not yet. For the President and Vice: the link."""
    hs = [] if not _open(con, s) else rows(con, """SELECT h.id AS hid, h.in_at, h.out_at, p.* FROM vol_shifts h JOIN vol_people p ON p.id = h.vol_id
        WHERE h.session_id = ? AND h.gone_at IS NULL AND (h.out_at IS NULL OR EXISTS (SELECT 1 FROM vol_edits e WHERE e.vol_id = h.vol_id
        AND e.what = 'resolve' AND e.ref = h.id)) ORDER BY h.out_at IS NOT NULL, h.in_at, h.id""", s["id"])
    who = _names(con, hs)
    r = one(con, "SELECT user_id FROM vol_hands WHERE session_id = ? AND revoked_at IS NULL AND created_at > ?", s["id"], now() - HAND_MAX) if lead else None
    hand = r and {"holder": r[0] and _names(con, [r]).get(r[0])}
    # the link's holder: who handed the door to them
    by = None if lead else one(con, "SELECT made_by AS user_id FROM vol_hands WHERE session_id = ? AND revoked_at IS NULL", s["id"])
    return {"session": s["id"], "lead": lead, "ended": s["ended_at"], "hand": hand, "by": by and by[0] and _names(con, [by]).get(by[0]),
            "unmarked": [{"id": h["hid"], "name": _name(h, who.get(h["user_id"])), "person": who.get(h["user_id"]), "inAt": h["in_at"], "outAt": h["out_at"],
                          "end": _end(h["in_at"], s["ended_at"], s["id"], s["started_at"])} for h in hs]}


def door(con, v: Viewer, sid: int) -> dict:
    return _door_view(con, *_door(con, v, sid))


def resolve(con, v: Viewer, hid: int, body: dict) -> dict:
    """Someone left without checking out: who ran the door says "until the end" (left: null) or when they left (a time
    from their check-in to Finish, to the minute; _end's 12 h at most); the app counts the minutes. Never the shift of a
    record ever tied to one's own account (an unlink doesn't make it someone else's). Only a session finished since this
    came, within RESOLVE_FOR. Logged in vol_edits (left_unmarked), which is also the volunteer's counter. Answered wrongly:
    the President or a Vice answers again, inside the same window."""
    org = _org(con)
    with tx(con):
        h = _found(one(con, """SELECT h.*, p.user_id FROM vol_shifts h JOIN vol_people p ON p.id = h.vol_id
            WHERE h.id = ? AND p.org_id = ? AND h.gone_at IS NULL AND h.session_id IS NOT NULL""", hid, org))
        s, lead = _door(con, v, h["session_id"])
        if not _open(con, s):
            raise ApiError("closed")
        _not_own(con, v, h["vol_id"])
        if h["out_at"] is not None and not (lead and one(con, "SELECT 1 FROM vol_edits WHERE vol_id = ? AND what = 'resolve' AND ref = ?", h["vol_id"], hid)):
            raise ApiError("conflict")  # checked out by a scan: nothing to answer for; answered already: the President's or Vice's to change
        end = _end(h["in_at"], s["ended_at"], s["id"], s["started_at"])
        left = body.get("left")
        if left is not None and (not isinstance(left, int) or isinstance(left, bool) or not h["in_at"] // 60 * 60 <= left <= end):
            raise ApiError("bad_input", "left")
        out = end if left is None else max(left, h["in_at"])  # the check-in's own minute: from the check-in
        con.execute("UPDATE vol_shifts SET out_at = ?, out_by = ? WHERE id = ?", (out, v.id, hid))
        _edit(con, v.id, h["vol_id"], "resolve", hid, {"out": h["out_at"]}, {"out": out, "left_unmarked": True, "until_end": left is None}, "")
    return _door_view(con, s, lead)


def hand(con, v: Viewer, sid: int) -> dict:
    """The President or a Vice makes the one-time link to this session's door (a new one ends the last). The token is
    given once, here; only its hash is kept, and it is never logged."""
    s, _ = _door(con, v, sid, True)
    if s["ended_at"] is not None:
        raise ApiError("closed")
    token = secrets.token_hex(16)
    with tx(con):
        con.execute("UPDATE vol_hands SET revoked_at = ? WHERE session_id = ? AND revoked_at IS NULL", (now(), s["id"]))
        con.execute("INSERT INTO vol_hands (session_id, token, made_by, created_at) VALUES (?, ?, ?, ?)", (s["id"], _thash(token), v.id, now()))
        log_action(con, v.id, "vol_hand", f"qr:{s['id']}")
    return {**_door_view(con, s, True), "token": token}


def unhand(con, v: Viewer, sid: int) -> dict:
    """Taken back: the link and its holder's right end at once."""
    s, _ = _door(con, v, sid, True)
    with tx(con):
        if con.execute("UPDATE vol_hands SET revoked_at = ? WHERE session_id = ? AND revoked_at IS NULL", (now(), s["id"])).rowcount:
            log_action(con, v.id, "vol_hand_off", f"qr:{s['id']}")
    return _door_view(con, s, True)


def take(con, v: Viewer, token: object) -> int:
    """The link opened: the first verified student of the club to open it holds the session's door (its id); the same
    person again: still theirs; anyone after: refused. A President or a Vice opening it takes nothing (theirs already)."""
    org = _org(con)
    if not v.student:  # a verified student (app.viewer: never a manual one), refused before the link is touched
        raise ApiError("forbidden", "student")
    t = now()
    h = one(con, """SELECT h.id, h.session_id, h.user_id, s.ended_at FROM vol_hands h JOIN vol_meets m ON m.session_id = h.session_id
        JOIN qr_sessions s ON s.id = h.session_id WHERE h.token = ? AND m.org_id = ? AND h.revoked_at IS NULL AND h.created_at > ?""", _thash(token), org, t - HAND_MAX)
    if not h or h["ended_at"] is not None and h["ended_at"] <= t - GRACE:
        raise ApiError("not_found", "hand")
    if _president(con, v, org):
        return h["session_id"]
    if not one(con, "SELECT 1 FROM org_members WHERE org_id = ? AND user_id = ?", org, v.id):
        raise ApiError("forbidden", "member")
    with tx(con):
        if con.execute("UPDATE vol_hands SET user_id = ?, taken_at = ? WHERE id = ? AND user_id IS NULL AND revoked_at IS NULL", (v.id, t, h["id"])).rowcount:
            log_action(con, v.id, "vol_hand_taken", f"qr:{h['session_id']}")
        elif not one(con, "SELECT 1 FROM vol_hands WHERE id = ? AND user_id = ? AND revoked_at IS NULL", h["id"], v.id):
            raise ApiError("conflict", "taken")
    return h["session_id"]


from .vol_ledger import _name, _names, _not_own  # noqa: E402  (it imports this one too)
