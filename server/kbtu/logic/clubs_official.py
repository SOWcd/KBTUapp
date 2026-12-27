"""The Ascent: a student initiative's checklist to the full tools of an official club, and asking DMP for the ✓."""
from __future__ import annotations

import json
import sqlite3

from . import core
from ..db import tx
from .core import ApiError, Viewer, _admin, _by_id, _org, _qs, log_action, one, org_ref, role_in, rows
from .clubs import REAPPLY, UNDO_WAIT, _may_ask
from . import clubs


# A student initiative's checklist, any order, each read live when Studio opens (one query, every fact once). It never
# locks a tool: a checklist and a reward. A collab with an official club puts that event in the afisha
# (its co-host's right); the top (every step, and two events with outside guests: _path_guests) gives the full tools of an official club but
# no ✓ (orgs.top_at, kept once reached; the owner makes its lanyard by hand). The ✓ is DMP's own decision: a club at the
# top may ask (ask_official), the path never asks for it.

PATH_MEMBERS = 5   # members in the app for a ready profile
PATH_GUESTS = 5    # outside guests scanned at the door for an own event to count
PATH_EVENTS = 2    # such events for the top
PATH_REACH = 10    # different outside guests across those two


def _path_facts(con, oid: int) -> sqlite3.Row:
    return con.execute("""SELECT
        (SELECT COUNT(*) FROM org_members m JOIN students s ON s.user_id = m.user_id JOIN users u ON u.id = m.user_id
          WHERE m.org_id = :o AND u.banned_at IS NULL) AS members,
        (SELECT logo_file_id IS NOT NULL AND length(trim(description)) >= 10 FROM orgs WHERE id = :o) AS look,
        EXISTS (SELECT 1 FROM rounds r JOIN round_apps a ON a.round_id = r.id WHERE r.org_id = :o AND r.status = 'done' AND a.stage = 'yes') AS round,
        EXISTS (SELECT 1 FROM chats WHERE org_id = :o AND kind = 'channel') AS channel,
        -- an accepted co-host row with an official club, whichever of the two hosted
        EXISTS (SELECT 1 FROM event_cohosts c JOIN events e ON e.id = c.event_id
          JOIN orgs x ON x.id = CASE WHEN e.org_id = :o THEN c.org_id ELSE e.org_id END
          WHERE c.status = 'accepted' AND :o IN (e.org_id, c.org_id) AND x.official = 1 AND e.status = 'published' AND e.hidden_at IS NULL) AS collab,
        (SELECT top_at FROM orgs WHERE id = :o) AS top_at""",
        {"o": oid}).fetchone()


def _path_guests(con, oid: int) -> tuple[int, int]:
    """(own events over with PATH_GUESTS outside guests, the most different guests any two of them drew). A guest: scanned
    at the door (not ticked by hand), not the event's creator or helper (Studio's or the QR screen's), never in the club or its co-host before it began
    (current and former members alike: org_history keeps who left; joining after counts). One query for all events.
    ponytail: no anti-cheat review (proven cheating cancels the top); add a staff undo of top_at when needed.
    Helpers (event_crew, qr_helpers) and co-hosts are read as they are now: one removed after the event counts as a guest;
    keep their history if that gets abused."""
    by: dict[int, set[int]] = {}
    for eid, uid in con.execute("""SELECT e.id, g.user_id FROM events e JOIN registrations g ON g.event_id = e.id
            WHERE e.org_id = :o AND e.status = 'published' AND e.hidden_at IS NULL AND e.guest_host IS NULL
            AND COALESCE(e.ends_at, e.starts_at + :fallback) <= :t AND g.checked_in_at IS NOT NULL AND g.checkin_manual = 0
            AND g.user_id IS NOT e.created_by
            AND NOT EXISTS (SELECT 1 FROM event_crew w WHERE w.event_id = e.id AND w.user_id = g.user_id)
            AND NOT EXISTS (SELECT 1 FROM qr_helpers q JOIN qr_sessions x ON x.id = q.session_id WHERE x.event_id = e.id AND q.user_id = g.user_id)
            AND NOT EXISTS (SELECT 1 FROM (SELECT org_id, joined_at AS at FROM org_members WHERE user_id = g.user_id
                UNION ALL SELECT org_id, since FROM org_history WHERE user_id = g.user_id) h
              WHERE h.at < e.starts_at AND (h.org_id IN (e.org_id, e.co_org_id)
                OR h.org_id IN (SELECT org_id FROM event_cohosts WHERE event_id = e.id AND status = 'accepted')))""",
            {"o": oid, "t": core.now(), "fallback": core.NO_END}).fetchall():
        by.setdefault(eid, set()).add(uid)
    ok = [s for s in by.values() if len(s) >= PATH_GUESTS]
    reach = max((len(a | b) for i, a in enumerate(ok) for b in ok[i + 1:]), default=max(map(len, ok), default=0))  # ponytail: pairs, O(n^2) on a club's few events
    return len(ok), reach


def stories_open(con, o: sqlite3.Row) -> bool:
    """A club may post stories (newsfeed.create_post, the channel mirror): official, not a club, or a student initiative
    past the Ascent's collab step (an official club vouched for it, it's on the afisha). Old posts stay."""
    if o["official"] or o["kind"] != "club" or o["top_at"]:
        return True
    facts = _path_facts(con, o["id"])
    return facts["top_at"] is not None or bool(facts["collab"])


def _reached_top(con, oid: int) -> None:
    """Once: the top kept, the owner told (the lanyard is made by hand)."""
    with tx(con):
        if con.execute("UPDATE orgs SET top_at = ? WHERE id = ? AND top_at IS NULL", (core.now(), oid)).rowcount:
            log_action(con, None, "path_top", f"org:{oid}")
            for (uid,) in rows(con, "SELECT id FROM users WHERE is_founder = 1 AND role = 'admin' AND tg_id > 0"):
                clubs.notify(con, uid, "club_top", f"top:{oid}")
    core._SHARED.clear()  # the clubs list's block


def _official_request(r: sqlite3.Row | None) -> dict | None:
    return r and {"id": r["id"], "status": r["status"], "reason": r["reason"], "createdAt": r["created_at"], "decidedAt": r["decided_at"],
                  "againAt": r["decided_at"] + REAPPLY if r["status"] == "rejected" else None}


def official_path(con, v: Viewer, oid: int) -> dict | None:
    """The ladder in Studio, for the club's team: each level, the counts toward the next, and the latest request for
    the ✓. None: official, or not a club."""
    if not role_in(con, v, oid):
        raise ApiError("forbidden")
    o = _org(con, oid)
    if o["official"] or o["kind"] != "club":
        return None
    # each step done or not, any order; the top needs every other one too (and, once reached, stays)
    f = dict(_path_facts(con, oid))
    steps = {"profile": bool(f["look"]) and f["members"] >= PATH_MEMBERS, "round": bool(f["round"]), "channel": bool(f["channel"]),
             "collab": bool(f["collab"])}
    if f["top_at"] is not None:
        steps, f["events"], f["guests"] = dict.fromkeys((*steps, "top"), True), PATH_EVENTS, PATH_REACH
    else:
        f["events"], f["guests"] = _path_guests(con, oid)
        steps["top"] = all(steps.values()) and f["events"] >= PATH_EVENTS and f["guests"] >= PATH_REACH
    if steps["top"] and not o["top_at"]:
        _reached_top(con, oid)
    last = one(con, "SELECT * FROM official_requests WHERE org_id = ? ORDER BY id DESC LIMIT 1", oid)
    return {"steps": steps, "members": f["members"], "events": f["events"], "guests": f["guests"], "request": _official_request(last)}


def ask_official(con, v: Viewer, oid: int) -> dict | None:
    """At the top, the President or a Vice may ask DMP for the ✓ (not a level). One pending request per club; after a
    no, again in 30 days."""
    o = _org(con, oid)
    with tx(con):  # a double tap makes one request
        if role_in(con, v, oid) not in ("president", "vice"):
            raise ApiError("forbidden")
        if o["official"] or o["kind"] != "club" or o["status"] != "active":
            raise ApiError("bad_input")
        _may_ask(one(con, "SELECT * FROM official_requests WHERE org_id = ? ORDER BY id DESC LIMIT 1", oid))
        if not o["top_at"]:
            raise ApiError("bad_input", "steps")
        # its President already leads an official organization: one post goes first; DMP's own ✓ stays free
        if one(con, """SELECT 1 FROM org_members me JOIN org_members m ON m.user_id = me.user_id AND m.role = 'president' JOIN orgs b ON b.id = m.org_id
                WHERE me.org_id = ? AND me.role = 'president' AND b.official = 1 AND b.status = 'active' AND b.id != ?""", oid, oid):
            raise ApiError("conflict", "president_elsewhere")
        rid = con.execute("INSERT INTO official_requests (org_id, created_at) VALUES (?, ?)", (oid, core.now())).lastrowid
        log_action(con, v.id, "opath_ask", f"opath:{rid}", json.dumps({"title": o["name"]}))
        clubs.notify_staff(con, [r[0] for r in rows(con, "SELECT id FROM users WHERE role = 'admin' AND banned_at IS NULL")], "club_path", f"opath:{rid}")
    return official_path(con, v, oid)


def official_requests(con, v: Viewer) -> list[dict]:
    """Admin → Inbox: the requests waiting, oldest first (a club given the ✓ meanwhile by DMP drops out)."""
    _admin(v)
    found = rows(con, """SELECT r.*, (SELECT COUNT(*) FROM org_members m WHERE m.org_id = r.org_id) AS members FROM official_requests r
        JOIN orgs o ON o.id = r.org_id WHERE r.status = 'pending' AND o.official = 0 ORDER BY r.id""")
    orgs = {o["id"]: o for o in rows(con, f"SELECT * FROM orgs WHERE id IN ({_qs(found)})", *(r["org_id"] for r in found))} if found else {}
    logos = _by_id(con, "files", (o["logo_file_id"] for o in orgs.values()))
    return [{**_official_request(r), "org": org_ref(con, orgs[r["org_id"]], logos), "members": r["members"]} for r in found]


def decide_official(con, v: Viewer, rid: int, approve: bool, reason: object) -> dict:
    """Yes: the club is official (its name is DMP's from now on, update_org); its President hears it from the bot after
    the Undo's minute. No: a reason the club reads in Studio, no message (the card says it)."""
    _admin(v)
    why = str(reason or "").strip()
    if not approve and not 3 <= len(why) <= 300:
        raise ApiError("bad_input")
    with tx(con):
        r = one(con, "SELECT r.*, o.name FROM official_requests r JOIN orgs o ON o.id = r.org_id WHERE r.id = ?", rid)
        if not r:
            raise ApiError("not_found")
        if r["status"] != "pending":
            raise core.decided(con, f"opath:{rid}")
        con.execute("UPDATE official_requests SET status = ?, reason = ?, decided_at = ? WHERE id = ?",
                    ("approved" if approve else "rejected", None if approve else why, core.now(), rid))
        if approve:
            con.execute("UPDATE orgs SET official = 1 WHERE id = ?", (r["org_id"],))
            for (uid,) in rows(con, "SELECT user_id FROM org_members WHERE org_id = ? AND role = 'president'", r["org_id"]):
                clubs.notify(con, uid, "club_official", f"off:{r['org_id']}", after=core.now() + UNDO_WAIT)  # said only while still so (bot)
        log_action(con, v.id, "opath_yes" if approve else "opath_no", f"opath:{rid}", json.dumps({"title": r["name"]}))
    core._SHARED.clear()  # event cards carry the club's ✓
    return _official_request(one(con, "SELECT * FROM official_requests WHERE id = ?", rid))


def undo_official(con, v: Viewer, rid: int) -> None:
    """Admin → Done: a yes or a no taken back, the request waits again (a yes takes the ✓ back, its message unsent if
    still waiting). Not once the club has asked anew."""
    _admin(v)
    with tx(con):
        r = one(con, "SELECT * FROM official_requests WHERE id = ? AND status != 'pending'", rid)
        if not r:
            raise ApiError("not_found")
        if one(con, "SELECT 1 FROM official_requests WHERE org_id = ? AND id > ?", r["org_id"], rid):
            raise ApiError("conflict", "newer")
        if r["status"] == "approved":
            con.execute("UPDATE orgs SET official = 0 WHERE id = ?", (r["org_id"],))
            con.execute("DELETE FROM bot_outbox WHERE kind = 'club_official' AND ref = ? AND sent_at IS NULL", (f"off:{r['org_id']}",))
        con.execute("UPDATE official_requests SET status = 'pending', reason = NULL, decided_at = NULL WHERE id = ?", (rid,))
        log_action(con, v.id, "opath_undo", f"opath:{rid}")
    core._SHARED.clear()
