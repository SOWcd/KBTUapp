"""A friend's Telegram: current permission and handle at the tap, never in a profile or list.

Behind one switch (meta `friend_write`, `admin friend-write on`; no row = off): off, nobody asks, says Yes, opens a username
or is sent a notice. A No, taking a Yes back, turning sharing off and the export work all the same."""
from __future__ import annotations

from ..db import tx
from . import core
from .core import ApiError, PERSON, Viewer, need_student, one, person_ref, rows
from .evpeople import ASK_DELAY
from .friends import blocked
from .seats import notify

SWITCH = "friend_write"  # meta: exactly 'on'
ASKS_A_DAY = 40  # people one person may ask or open in 24 h, together
HOLD = 30 * 86400  # a No outlives the friendship this long: friends again, the asker still waits and nothing is sent
NOTICES = ("friend_contact_ask", "friend_contact_yes")


def enabled(con) -> bool:
    return one(con, "SELECT 1 FROM meta WHERE key = ? AND value = 'on'", SWITCH) is not None


def set_enabled(con, yes: bool) -> None:
    con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, 'on')" if yes else "DELETE FROM meta WHERE key = ?", (SWITCH,))


def restored(con) -> None:
    """A copy put back can't tell which permissions were taken back since: all go, each is asked again. And the switch is
    off: it may have been turned off since the copy; a person turns it on again (restore.settle, its transaction)."""
    set_enabled(con, False)
    con.execute("DELETE FROM friend_contacts")
    con.execute("UPDATE users SET friends_write = 0 WHERE friends_write = 1")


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


def _count(con, uid: int, other: int) -> None:
    """One more person asked or opened today. It survives unfriending, so a new friendship is no new allowance."""
    at = core.now()
    if one(con, "SELECT COUNT(*) FROM friend_contact_attempts WHERE user_id = ? AND at > ?", uid, at - 86400)[0] >= ASKS_A_DAY:
        raise ApiError("rate_limited")
    con.execute("INSERT INTO friend_contact_attempts (user_id, owner_id, at) VALUES (?, ?, ?)", (uid, other, at))


def contact(con, v: Viewer, uid: int) -> dict:
    """Only this POST reveals a handle; a pending and a declined question have identical replies."""
    need_student(v)
    if not 0 < uid < 2**63:
        raise ApiError("not_found")
    from .account import signin
    with tx(con):
        if not enabled(con):
            raise ApiError("not_found")
        require_contact_session(con, v.id)
        u = _pair(con, v.id, uid)
        if not u or v.staff_org:
            raise ApiError("not_found")
        signin.hold_rights(con, v.id)
        if not u["tg_username"]:
            return {"state": "unavailable"}
        at = core.now()
        r = one(con, "SELECT status FROM friend_contacts WHERE asker_id = ? AND owner_id = ?", v.id, uid)
        held = one(con, "SELECT at FROM friend_contact_holds WHERE asker_id = ? AND owner_id = ? AND at > ?", v.id, uid, at - HOLD)
        today = one(con, "SELECT 1 FROM friend_contact_attempts WHERE user_id = ? AND owner_id = ? AND at > ?", v.id, uid, at - 86400)
        said_no = held or r and r["status"] == "no"  # my No to one friend beats my Yes to all
        if r and r["status"] == "yes" or u["friends_write"] and not said_no:
            if not today:
                _count(con, v.id, uid)
            return {"state": "ready", "username": u["tg_username"]}
        if r:
            return {"state": "waiting"}
        _count(con, v.id, uid)
        # Under a hold the request is kept as any other, already answered No: the count, the profile and the export tell nothing.
        rid = con.execute("""INSERT INTO friend_contacts (asker_id, owner_id, a, b, status, created_at, answered_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)""", (v.id, uid, min(v.id, uid), max(v.id, uid),
            "no" if held else "pending", at, held["at"] if held else None)).lastrowid
        if not held and not today:  # one notice per pair a day, a new friendship too: the question itself still waits in the app
            notify(con, uid, "friend_contact_ask", f"fc:{rid}", after=at + ASK_DELAY)
        return {"state": "waiting"}


_INCOMING = """JOIN friend_contacts fc ON fc.asker_id = u.id
    WHERE fc.owner_id = ? AND fc.status = 'pending' AND s.manual = 0 AND u.banned_at IS NULL AND u.delete_at IS NULL"""


def incoming(con, v: Viewer) -> list[dict]:
    need_student(v)
    if restricted_session(con, v.id) or not enabled(con):
        return []
    return [{"id": p["request_id"], "person": person_ref(p)} for p in rows(con,
        PERSON.replace("SELECT ", "SELECT fc.id AS request_id, ", 1) + " " + _INCOMING + " ORDER BY fc.created_at", v.id)]


def incoming_count(con, v: Viewer) -> int:
    if not v.student or restricted_session(con, v.id) or not enabled(con):
        return 0
    return one(con, "SELECT COUNT(*) FROM users u JOIN students s ON s.user_id = u.id " + _INCOMING, v.id)[0]


def profile_state(con, v: Viewer, uid: int) -> dict:
    """On my friend's profile: the pending question I received, the Yes I received, and the Yes I gave (to take it back)."""
    with tx(con, write=False):
        if restricted_session(con, v.id):
            return {}
        out = {}
        for r in rows(con, """SELECT id, owner_id, status FROM friend_contacts
                WHERE asker_id = ? AND owner_id = ? AND status IN ('pending', 'yes')
                UNION ALL SELECT id, owner_id, status FROM friend_contacts
                WHERE asker_id = ? AND owner_id = ? AND status = 'yes'""", uid, v.id, v.id, uid):
            if r["owner_id"] != v.id:
                out["contactAllowed"] = True
            elif r["status"] == "yes":
                out["contactGiven"] = True
            else:
                out["contactRequest"] = r["id"]
        if out and not (enabled(con) and _pair(con, v.id, uid)):
            return {"contactGiven": True} if "contactGiven" in out else {}  # a Yes can be taken back whatever else is closed
        return out


def _refuse(con, asker: int, owner: int) -> None:
    """The last word is No: the pair's request says so, its notices go, and its hold starts (inside the caller's transaction)."""
    at = core.now()
    con.execute("UPDATE friend_contacts SET status = 'no', answered_at = ? WHERE asker_id = ? AND owner_id = ?", (at, asker, owner))
    con.execute("""INSERT OR REPLACE INTO friend_contact_holds (asker_id, owner_id, at)
        SELECT id, ?, ? FROM users WHERE id = ? AND id != ? AND tg_id > 0
        AND EXISTS (SELECT 1 FROM students WHERE user_id = users.id)""", (owner, at, asker, owner))  # every asker is a student; a row on any other account would stop its move (move.holds)
    con.execute("""DELETE FROM bot_outbox WHERE kind IN (?, ?) AND ref IN
        (SELECT 'fc:' || id FROM friend_contacts WHERE asker_id = ? AND owner_id = ?)""", (*NOTICES, asker, owner))


def take_back(con, v: Viewer, uid: int) -> None:
    """My Yes to this friend ends, quietly; it counts as a No from now on."""
    need_student(v)
    if not 0 < uid < 2**63:
        return
    with tx(con):
        require_contact_session(con, v.id)
        if not v.staff_org and one(con, "SELECT 1 FROM friend_contacts WHERE asker_id = ? AND owner_id = ? AND status = 'yes'", uid, v.id):
            _refuse(con, uid, v.id)


def answer(con, v: Viewer, rid: int, yes: bool, asker: int = 0) -> None:
    """`asker`: whose question the screen showed. Unfriending erases the question, and a No to it must still count."""
    need_student(v)
    if not 0 < rid < 2**63:
        return
    with tx(con):
        require_contact_session(con, v.id)
        r = one(con, "SELECT * FROM friend_contacts WHERE id = ? AND owner_id = ?", rid, v.id)
        if v.staff_org:
            return
        if not yes:  # also after a Yes, given here or on another device
            _refuse(con, r["asker_id"] if r else asker, v.id)
            return
        if not r:
            return  # stale, repeated and somebody else's answers disclose nothing and grant nothing
        if not enabled(con):
            raise ApiError("not_found")
        if r["status"] != "pending" or not _pair(con, r["asker_id"], v.id):
            return
        con.execute("UPDATE friend_contacts SET status = 'yes', answered_at = ? WHERE id = ?", (core.now(), rid))
        con.execute("DELETE FROM bot_outbox WHERE kind = 'friend_contact_ask' AND ref = ?", (f"fc:{rid}",))
        notify(con, r["asker_id"], "friend_contact_yes", f"fc:{rid}", after=core.now() + ASK_DELAY)


def render(con, m):
    from .. import texts
    r = one(con, "SELECT * FROM friend_contacts WHERE id = ?", int(m["ref"].split(":")[1]))
    if not r or not enabled(con) or not _pair(con, r["asker_id"], r["owner_id"]):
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
                "holds": [dict(r) for r in rows(con, "SELECT asker_id, at FROM friend_contact_holds WHERE owner_id = ?", uid)],
                "attempts": [dict(r) for r in rows(con, "SELECT owner_id, at FROM friend_contact_attempts WHERE user_id = ?", uid)]}


def sweep(con) -> None:
    with tx(con):
        con.execute("DELETE FROM friend_contact_attempts WHERE at <= ?", (core.now() - 86400,))
        con.execute("DELETE FROM friend_contact_holds WHERE at <= ?", (core.now() - HOLD,))
