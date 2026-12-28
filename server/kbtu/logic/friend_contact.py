"""A friend's Telegram: current permission and handle at the tap, never in a profile or list."""
from __future__ import annotations

from ..db import tx
from . import core
from .core import ApiError, PERSON, Viewer, need_student, one, person_ref, rows
from .evpeople import ASK_DELAY
from .friends import blocked
from .seats import notify

ASKS_A_DAY = 40
NOTICES = ("friend_contact_ask", "friend_contact_yes")


def _microsoft_joined(con, uid: int) -> bool:
    return one(con, "SELECT 1 FROM meta WHERE key = ?", f"ms_joined:{uid}") is not None


def restricted_session(con, uid: int) -> bool:
    """A Microsoft-only join must not share this Telegram or open other people's Telegram contacts."""
    digest = (core.CALLER.get() or {}).get("web_session")
    if digest is None:
        return False
    return bool(one(con, """SELECT NOT EXISTS (SELECT 1 FROM web_sessions WHERE digest = ? AND user_id = ?)
        OR EXISTS (SELECT 1 FROM meta WHERE key = ?)""", digest, uid, f"ms_joined:{uid}")[0])


def require_contact_session(con, uid: int) -> None:
    if restricted_session(con, uid):
        raise ApiError("forbidden", "contact_session")


def _pair(con, asker: int, owner: int):
    if blocked(con, asker, owner):
        return None
    return one(con, """SELECT u.tg_username, u.friends_write FROM users u
        JOIN students s ON s.user_id = u.id AND s.manual = 0
        JOIN friendships f ON f.a = min(?, u.id) AND f.b = max(?, u.id)
        JOIN users caller ON caller.id = ? JOIN students cs ON cs.user_id = caller.id AND cs.manual = 0
        WHERE u.id = ? AND u.banned_at IS NULL AND u.delete_at IS NULL
        AND caller.banned_at IS NULL AND caller.delete_at IS NULL""", asker, asker, asker, owner)


def contact(con, v: Viewer, uid: int) -> dict:
    """Only this POST reveals a handle; a pending and a declined question have identical replies."""
    need_student(v)
    if not 0 < uid < 2**63:
        raise ApiError("not_found")
    from .account import signin
    with tx(con):
        require_contact_session(con, v.id)
        u = _pair(con, v.id, uid)
        if not u or v.staff_org:
            raise ApiError("not_found")
        signin.hold_rights(con, v.id)
        if not u["tg_username"]:
            return {"state": "unavailable"}
        r = one(con, "SELECT status FROM friend_contacts WHERE asker_id = ? AND owner_id = ?", v.id, uid)
        if u["friends_write"] or r and r["status"] == "yes":
            return {"state": "ready", "username": u["tg_username"]}
        if r:
            return {"state": "waiting"}
        # Attempts survive unfriend/re-friend cycles; no target or answer is kept in this daily counter.
        at = core.now()
        if one(con, "SELECT COUNT(*) FROM friend_contact_attempts WHERE user_id = ? AND at > ?", v.id, at - 86400)[0] >= ASKS_A_DAY:
            raise ApiError("rate_limited")
        con.execute("INSERT INTO friend_contact_attempts (user_id, at) VALUES (?, ?)", (v.id, at))
        rid = con.execute("""INSERT INTO friend_contacts (asker_id, owner_id, a, b, created_at)
            VALUES (?, ?, ?, ?, ?)""", (v.id, uid, min(v.id, uid), max(v.id, uid), at)).lastrowid
        notify(con, uid, "friend_contact_ask", f"fc:{rid}", after=at + ASK_DELAY)
        return {"state": "waiting"}


_INCOMING = """JOIN friend_contacts fc ON fc.asker_id = u.id
    WHERE fc.owner_id = ? AND fc.status = 'pending' AND s.manual = 0 AND u.banned_at IS NULL AND u.delete_at IS NULL"""


def incoming(con, v: Viewer) -> list[dict]:
    need_student(v)
    if restricted_session(con, v.id):
        return []
    return [{"id": p["request_id"], "person": person_ref(p)} for p in rows(con,
        PERSON.replace("SELECT ", "SELECT fc.id AS request_id, ", 1) + " " + _INCOMING + " ORDER BY fc.created_at", v.id)]


def incoming_count(con, v: Viewer) -> int:
    if not v.student or restricted_session(con, v.id):
        return 0
    return one(con, "SELECT COUNT(*) FROM users u JOIN students s ON s.user_id = u.id " + _INCOMING, v.id)[0]


def profile_state(con, v: Viewer, uid: int) -> dict:
    """Only the pending question I received and the Yes I received can appear on my friend's profile."""
    with tx(con, write=False):
        if restricted_session(con, v.id):
            return {}
        incoming_id = allowed = None
        for r in rows(con, """SELECT id, owner_id FROM friend_contacts
                WHERE asker_id = ? AND owner_id = ? AND status = 'pending'
                UNION ALL SELECT id, owner_id FROM friend_contacts
                WHERE asker_id = ? AND owner_id = ? AND status = 'yes'""", uid, v.id, v.id, uid):
            if r["owner_id"] == v.id:
                incoming_id = r["id"]
            else:
                allowed = True
        if (incoming_id or allowed) and not _pair(con, v.id, uid):
            return {}
        return {**({"contactRequest": incoming_id} if incoming_id else {}),
                **({"contactAllowed": True} if allowed else {})}


def answer(con, v: Viewer, rid: int, yes: bool) -> None:
    need_student(v)
    if not 0 < rid < 2**63:
        return
    with tx(con):
        require_contact_session(con, v.id)
        r = one(con, "SELECT * FROM friend_contacts WHERE id = ? AND owner_id = ? AND status = 'pending'", rid, v.id)
        if not r or v.staff_org or not _pair(con, r["asker_id"], v.id):
            return  # stale, repeated and somebody else's answers disclose nothing and grant nothing
        con.execute("UPDATE friend_contacts SET status = ?, answered_at = ? WHERE id = ?", ("yes" if yes else "no", core.now(), rid))
        con.execute("DELETE FROM bot_outbox WHERE kind = 'friend_contact_ask' AND ref = ?", (f"fc:{rid}",))
        if yes:
            notify(con, r["asker_id"], "friend_contact_yes", f"fc:{rid}", after=core.now() + ASK_DELAY)


def render(con, m):
    from .. import texts
    r = one(con, "SELECT * FROM friend_contacts WHERE id = ?", int(m["ref"].split(":")[1]))
    if not r or not _pair(con, r["asker_id"], r["owner_id"]):
        return None
    ask = m["kind"] == "friend_contact_ask"
    if m["user_id"] != r["owner_id" if ask else "asker_id"] or r["status"] != ("pending" if ask else "yes"):
        return None
    # An old question link must never open the prompt for a new request.
    start = f"fc_{r['asker_id']}_{r['id']}" if ask else f"u_{r['owner_id']}"
    return (*texts.bot_message(m["lang"], m["kind"]), start)


def notice_allowed(con, m, app: bool = False) -> bool:
    from . import notifications
    if app and _microsoft_joined(con, m["user_id"]):
        return False
    return bool(one(con, """SELECT 1 FROM bot_outbox WHERE id = ? AND user_id = ? AND kind = ? AND ref = ?
                    AND sent_at IS NULL AND (error IS NULL OR ? AND error = 'attempted')""",
                    m["id"], m["user_id"], m["kind"], m["ref"], int(app)) and
                notifications.allowed(con, "nFriends", m["user_id"], m["tg_id"], app=app) and render(con, m) is not None)


def export_account(con, uid: int) -> dict:
    """Only the owner exports their answers; the asker's export keeps a no indistinguishable from silence."""
    with tx(con, write=False):
        require_contact_session(con, uid)
        return {"friendsWrite": bool(one(con, "SELECT friends_write FROM users WHERE id = ?", uid)[0]),
                "received": [dict(r) for r in rows(con, "SELECT id, asker_id, status, created_at, answered_at FROM friend_contacts WHERE owner_id = ?", uid)],
                "sent": [dict(r) for r in rows(con, """SELECT id, owner_id, created_at,
                    CASE WHEN status = 'yes' THEN 'yes' ELSE 'waiting' END AS status FROM friend_contacts WHERE asker_id = ?""", uid)],
                "attempts": [dict(r) for r in rows(con, "SELECT at FROM friend_contact_attempts WHERE user_id = ?", uid)]}


def sweep(con) -> None:
    with tx(con):
        con.execute("DELETE FROM friend_contact_attempts WHERE at <= ?", (core.now() - 86400,))
