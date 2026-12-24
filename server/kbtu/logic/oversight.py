"""The app's own team and DMP: admins, moderators, bans, the audit log, the admin's clubs, DMP's registry."""
from __future__ import annotations

import calendar
import json
import re
import sqlite3
import time

from ..db import tx

from .core import (STAFF_KINDS, ApiError, PERSON, PERSON_COLS, RANK, Viewer, _admin, _by_id, _org, _qs, evdel, log_action, one, org_ref, overseer, person_ref,
    rows, short_name, shown_name)


# ---------------------------------------------------------------- the clubs registry for DMP

QUIET_FOR = 60 * 86400  # "hasn't come in a while": no check-in at the club's events for this long
DMP_COLS = PERSON_COLS + ", u.tg_username, s.student_id, s.course, s.school, s.email, s.phone, s.middle_name, s.middle_lat"
_MEMBERS = "org_members m JOIN users u ON u.id = m.user_id JOIN students s ON s.user_id = u.id"  # club members who are students


def _overseer_only(con, v: Viewer) -> None:
    if not overseer(con, v):
        raise ApiError("forbidden")


def _month(back: int = 0) -> tuple[int, int]:
    """A month in Almaty (UTC+5), `back` months before this one: its first second and the next month's."""
    t = time.gmtime(core.now() + core.TZ)
    y, m = divmod(t.tm_year * 12 + t.tm_mon - 1 - back, 12)
    start = lambda y, m: calendar.timegm((y, m + 1, 1, 0, 0, 0)) - core.TZ  # noqa: E731  (m is 0-based here)
    return start(y, m), start(y + (m == 11), (m + 1) % 12)


def _dmp_person(p: sqlite3.Row, role: str | None = None) -> dict:
    """What DMP sees of a club member: full name, student ID, course, school; contacts only of Presidents and Vices."""
    lead = role in ("president", "vice")
    return {"person": person_ref(p), "fullName": f"{p['last_name']} {p['first_name']}".strip(), "studentId": p["student_id"],
            "course": p["course"], "school": p["school"], "username": p["tg_username"] if lead else None,
            "email": p["email"] if lead else None, "phone": p["phone"] if lead else None}


def registry_memos(con, v: Viewer) -> list[dict]:
    """The memos clubs marked sent in the last 7 days (DMP sees them in the app): the club, its events, who
    said "sent" and when, newest first. One "Yes, sent" stamps its events at once, so one memo is (club, time). It's the
    club's word: the email itself is in DMP's mailbox, not here."""
    _overseer_only(con, v)
    out: dict[tuple[int, int], dict] = {}
    evs = rows(con, """SELECT id, org_id, title, starts_at, memo_sent_at, memo_sent_by FROM events
            WHERE memo_sent_at > ? ORDER BY memo_sent_at DESC, starts_at""", core.now() - 7 * 86400)
    # the clubs, their logos and who said "sent": one read each for the list
    orgs = _by_id(con, "orgs", (e["org_id"] for e in evs))
    logos = _by_id(con, "files", (o["logo_file_id"] for o in orgs.values()))
    by = list({e["memo_sent_by"] for e in evs if e["memo_sent_by"]})
    people = {p["id"]: p for p in rows(con, PERSON + f" WHERE u.id IN ({_qs(by)})", *by)}
    for e in evs:
        if not (m := out.get(k := (e["org_id"], e["memo_sent_at"]))):
            p = people.get(e["memo_sent_by"])
            m = out[k] = {"org": org_ref(con, orgs[e["org_id"]], logos), "sentAt": e["memo_sent_at"], "by": short_name(p) if p else None, "events": []}
        m["events"].append({"id": e["id"], "title": e["title"], "startsAt": e["starts_at"]})
    return list(out.values())


def registry(con, v: Viewer, back: int = 0) -> list[dict]:
    """Every club with its live numbers (members; a month's events, registrations, who came; this month or up to a year
    back) and its President — instead of monthly reports, and instead of asking in chats who leads what."""
    _overseer_only(con, v)
    if not 0 <= back <= 12:
        raise ApiError("bad_input")
    m0, m1 = _month(back)
    orgs = rows(con, "SELECT * FROM orgs WHERE kind IN ('club', 'school', 'council') AND status != 'archived' ORDER BY official DESC, name")
    # each fact read once for every club (grouped), not four queries per club
    pres: dict[int, sqlite3.Row] = {}
    for p in rows(con, f"SELECT m.org_id, {DMP_COLS} FROM {_MEMBERS} WHERE m.role = 'president'"):
        pres.setdefault(p["org_id"], p)
    stats = {r["org_id"]: r for r in rows(con, """SELECT e.org_id, COUNT(DISTINCT e.id) AS events, COUNT(r.id) AS regs, COUNT(r.checked_in_at) AS came
        FROM events e LEFT JOIN registrations r ON r.event_id = e.id AND r.status = 'going'
        WHERE e.status = 'published' AND e.guest_host IS NULL AND e.starts_at >= ? AND e.starts_at < ? GROUP BY e.org_id""", m0, m1)}  # a partner's isn't the club's work
    members = dict(rows(con, "SELECT org_id, COUNT(*) FROM org_members GROUP BY org_id"))
    logos = _by_id(con, "files", (o["logo_file_id"] for o in orgs))
    none = {"events": 0, "regs": 0, "came": 0}
    return [{"org": org_ref(con, o, logos), "members": members.get(o["id"], 0),
             "president": _dmp_person(p, "president") if (p := pres.get(o["id"])) else None,
             "month": {"events": (st := stats.get(o["id"], none))["events"], "registrations": st["regs"], "came": st["came"]}} for o in orgs]


def registry_roster(con, v: Viewer, oid: int) -> list[dict]:
    """A club's roster for DMP, leaders first; who hasn't come to the club's events in 60 days is marked. A look at
    personal data: audit-logged."""
    _overseer_only(con, v)
    if not _org(con, oid):
        raise ApiError("not_found")
    log_action(con, v.id, "registry_roster", f"org:{oid}")
    out = [{**_dmp_person(p, p["role"]), "role": p["role"], "joinedAt": p["joined_at"], "lastCame": p["seen"],
            "quiet": (p["seen"] or p["joined_at"]) < core.now() - QUIET_FOR}
           for p in rows(con, f"""SELECT {DMP_COLS}, m.role, m.joined_at, (SELECT MAX(r.checked_in_at) FROM registrations r JOIN events e ON e.id = r.event_id
            WHERE e.org_id = m.org_id AND r.user_id = u.id) AS seen FROM {_MEMBERS} WHERE m.org_id = ?""", oid)]
    return sorted(out, key=lambda x: (-RANK[x["role"]], x["fullName"]))


def registry_search(con, v: Viewer, q: str) -> list[dict]:
    """A club member by name or student ID → their clubs and roles (only people in some club: DMP sees club members)."""
    _overseer_only(con, v)
    q = str(q or "").strip()
    if len(q) < 2 or len(q) > 60:
        raise ApiError("bad_input")
    k = search.fold(q)
    matcher = search._Search(q)
    found = [p for p in rows(con, f"SELECT DISTINCT {DMP_COLS} FROM {_MEMBERS}")
             if search.fold(p["student_id"]).startswith(k) or matcher.person_score(p)][:30]
    log_action(con, v.id, "registry_search", "registry", json.dumps({"found": len(found)}))  # a look at personal data
    ids = [p["id"] for p in found]
    of: dict[int, list] = {}
    for c in rows(con, f"""SELECT o.*, m.role, m.user_id AS member FROM org_members m JOIN orgs o ON o.id = m.org_id
            WHERE m.user_id IN ({_qs(ids)}) ORDER BY o.name""", *ids) if ids else []:  # everyone's clubs in one query
        of.setdefault(c["member"], []).append(c)
    logos = _by_id(con, "files", (c["logo_file_id"] for cs in of.values() for c in cs))
    return [{**_dmp_person(p, max((c["role"] for c in cs), key=RANK.__getitem__, default=None)),
             "clubs": [{"org": org_ref(con, c, logos), "role": c["role"]} for c in cs]} for p in found for cs in [of.get(p["id"], [])]]


def set_official(con, v: Viewer, oid: int, on: object) -> dict:
    """DMP marks a club official ✓ or takes it back (DMP Head+ and the admin) — the growth path's last step:
    a student initiative becomes an official club. Its President hears it from the bot (once); the audit log keeps who."""
    _overseer_only(con, v)
    o = one(con, "SELECT * FROM orgs WHERE id = ? AND kind = 'club' AND status != 'archived'", oid)
    if not o:
        raise ApiError("not_found")
    if not isinstance(on, bool):
        raise ApiError("bad_input")
    if bool(o["official"]) != on:
        with tx(con):
            con.execute("UPDATE orgs SET official = ? WHERE id = ?", (int(on), oid))
            log_action(con, v.id, "official", f"org:{oid}", json.dumps({"on": on}))
            for (uid,) in rows(con, "SELECT user_id FROM org_members WHERE org_id = ? AND role = 'president'", oid):
                notify(con, uid, "club_official" if on else "club_unofficial", f"off:{oid}", after=None if on else core.now() + UNDO_WAIT)  # once each; a take-back waits the Undo's minute
    return org_ref(con, _org(con, oid))


def registry_export(con, v: Viewer) -> list[sqlite3.Row]:
    """Every roster at once for the CSV the bot sends (contacts of Presidents and Vices only, as on screen). Personal
    data leaving the app: every export goes to the audit log."""
    _overseer_only(con, v)
    out = rows(con, f"""SELECT o.name AS club, m.role, m.joined_at, {DMP_COLS} FROM {_MEMBERS} JOIN orgs o ON o.id = m.org_id
        WHERE o.kind IN ('club', 'school', 'council') AND o.status != 'archived' ORDER BY o.name, m.role, s.last_name""")
    log_action(con, v.id, "registry_export", "registry", json.dumps({"rows": len(out)}))
    return out


# ---------------------------------------------------------------- my staff notifications (Admin -> My notifications)

def _mod(v: Viewer) -> None:
    """Moderators filter content: the report queue, taking things down and back; the admin too."""
    if v.role not in ("admin", "moderator"):
        raise ApiError("forbidden")


_MOD_MUTES = ("chat_suggested", "tgc_queue", "fch_appeal", "fch_reply_queue", "event_reported")  # what moderators get; admins all of them


def staff_mutes(con, v: Viewer) -> list[dict]:
    """The work items I get, each on or off (seats.notify_staff)."""
    _mod(v)
    off = {r[0] for r in rows(con, "SELECT kind FROM staff_mutes WHERE user_id = ?", v.id)}
    kinds = dict.fromkeys(STAFF_KINDS.values()) if v.role == "admin" else _MOD_MUTES
    return [{"kind": k, "on": k not in off} for k in kinds]


def set_staff_mute(con, v: Viewer, kind: object, on: object) -> list[dict]:
    _mod(v)
    if not isinstance(on, bool) or kind not in [m["kind"] for m in staff_mutes(con, v)]:
        raise ApiError("bad_input")
    if on:
        con.execute("DELETE FROM staff_mutes WHERE user_id = ? AND kind = ?", (v.id, kind))
    else:
        con.execute("INSERT OR IGNORE INTO staff_mutes (user_id, kind) VALUES (?, ?)", (v.id, kind))
    return staff_mutes(con, v)


# ---------------------------------------------------------------- the app's team
# The owner (admin + is_founder) has every right and alone gives or takes the admin role; an admin gives the
# moderator role and bans; nobody touches the owner, himself, or (unless the owner) another admin. All of it audited.

STAFF_ROLES = ("user", "moderator", "admin")
# admin_ban: banned while an admin, so the owner's alone to lift (set_ban)
_STAFF = f"""SELECT {PERSON_COLS}, u.tg_username, u.role, u.ban_reason, u.banned_at IS NOT NULL AND COALESCE((SELECT json_extract(data, '$.admin') FROM audit_log
    WHERE action = 'ban' AND target = 'user:' || u.id ORDER BY id DESC LIMIT 1), 0) AS admin_ban FROM users u LEFT JOIN students s ON s.user_id = u.id"""


def drop_stale_admins(con, admins: frozenset[int]) -> None:
    """At startup: sign-in only ever raises the role, so an id taken out of ADMIN_TG_IDS would stay admin forever.
    An admin is the owner, in ADMIN_TG_IDS, or given the role by hand (the latest staff_role line says admin)."""
    with tx(con):
        stale = rows(con, f"""SELECT id, tg_id FROM users WHERE role = 'admin' AND is_founder = 0
            AND tg_id NOT IN ({_qs(admins)})
            AND (SELECT json_extract(data, '$.to') FROM audit_log WHERE target = 'user:' || users.id
                AND action = 'staff_role' ORDER BY id DESC LIMIT 1) IS NOT 'admin'""", *admins)
        for u in stale:
            con.execute("UPDATE users SET role = 'user' WHERE id = ?", (u["id"],))
            log_action(con, None, "staff_role", f"user:{u['id']}", json.dumps({"from": "admin", "to": "user", "by": "env"}))
            core.log.warning("admin role dropped: user %s (tg %s) is no longer in ADMIN_TG_IDS", u["id"], u["tg_id"])


def _owner(con, v: Viewer) -> bool:
    return v.role == "admin" and bool(one(con, "SELECT is_founder FROM users WHERE id = ?", v.id)["is_founder"])


def _staff_row(p: sqlite3.Row) -> dict:
    return {"person": person_ref(p), "username": p["tg_username"], "role": p["role"], "owner": bool(p["is_founder"]),
            "banReason": p["ban_reason"], "adminBan": bool(p["admin_ban"])}


def staff(con, v: Viewer) -> dict:
    _admin(v)
    return {"team": [_staff_row(p) for p in rows(con, f"{_STAFF} WHERE u.role IN ('admin', 'moderator') AND u.tg_id > 0 ORDER BY u.is_founder DESC, u.role, u.id")],
            "banned": [_staff_row(p) for p in rows(con, f"{_STAFF} WHERE u.banned_at IS NOT NULL AND u.tg_id > 0 ORDER BY u.banned_at DESC, u.id DESC")],
            "owner": _owner(con, v)}


def find_people(con, v: Viewer, q: object) -> list[dict]:
    """Admin → People: anyone who opened the app by exact @username or app id, students also by name or student ID
    (which only matches, never comes back). The team's own row shape, the ban with it."""
    _admin(v)
    q = str(q or "").strip()
    bare = q.lstrip("@")
    if not (2 <= len(bare) or bare.isdigit()) or len(bare) > 64:
        raise ApiError("bad_input")
    q = "@" + bare if q.startswith("@") else bare  # @ can also be a shifted Kazakh letter key
    found = search.people(rows(con, _STAFF.replace("SELECT ", "SELECT u.banned_at, s.student_id, ", 1) + " WHERE u.tg_id > 0 ORDER BY s.last_name, s.first_name"), q)
    return [{**_staff_row(p), "banned": p["banned_at"] is not None} for p in found]


def _touchable(con, v: Viewer, uid) -> sqlite3.Row:
    _admin(v)
    if not isinstance(uid, int) or isinstance(uid, bool):
        raise ApiError("bad_input")
    u = one(con, "SELECT id, tg_id, role, is_founder, banned_at FROM users WHERE id = ? AND tg_id > 0", uid)
    if not u:
        raise ApiError("not_found")
    if u["is_founder"] or u["id"] == v.id or (u["role"] == "admin" and not _owner(con, v)):
        raise ApiError("forbidden")
    return u


def set_staff(con, v: Viewer, uid, role, admins: frozenset[int] = frozenset()) -> dict:
    """admins: ADMIN_TG_IDS, always admins (deps._upsert): another role would be gone on their next request, so it is refused."""
    if role not in STAFF_ROLES:
        raise ApiError("bad_input")
    with tx(con):
        u = _touchable(con, v, uid)
        if not _owner(con, v):  # roles are the creator's alone to give and take, a moderator's too
            raise ApiError("forbidden")
        if u["banned_at"] is not None and role != "user":
            raise ApiError("conflict", "banned")
        if u["tg_id"] in admins and u["banned_at"] is None and role != "admin":
            raise ApiError("conflict", "env_admin")
        if u["role"] != role:
            con.execute("UPDATE users SET role = ? WHERE id = ?", (role, u["id"]))
            log_action(con, v.id, "staff_role", f"user:{u['id']}", json.dumps({"from": u["role"], "to": role}))
    return staff(con, v)


def set_ban(con, v: Viewer, uid, on, reason=None) -> dict:
    """The platform ban: no mutes, no strikes; the reason is required, he sees it, and the role goes.
    His posts stay (moderators hide what's bad); the bot stops writing to him."""
    if not isinstance(on, bool):
        raise ApiError("bad_input")
    why = " ".join(str(reason or "").split())
    if on and not 3 <= len(why) <= 300:
        raise ApiError("bad_input", "reason")
    with tx(con):
        u = _touchable(con, v, uid)
        # the ban takes the role, so _touchable can't see an admin in it any more: the ban's audit line remembers
        was = one(con, "SELECT json_extract(data, '$.admin') FROM audit_log WHERE action = 'ban' AND target = ? ORDER BY id DESC LIMIT 1", f"user:{u['id']}")
        adm = u["role"] == "admin" or bool(u["banned_at"] and was and was[0])  # banned again: still the admin's ban
        if not on and adm and not _owner(con, v):
            raise ApiError("forbidden")  # an admin's ban is lifted by the owner alone, as it was given
        if on:
            con.execute("UPDATE users SET banned_at = ?, ban_reason = ?, role = 'user' WHERE id = ?", (core.now(), why, u["id"]))
            santa.drop(con, u["id"])  # they can't open their Secret Santa person any more: out of every upcoming game
            penpal.drop(con, u["id"])  # nor write to their pen pal: the other side sees "left" and gets a pair back
        else:
            con.execute("UPDATE users SET banned_at = NULL, ban_reason = NULL WHERE id = ?", (u["id"],))
        log_action(con, v.id, "ban" if on else "unban", f"user:{u['id']}", json.dumps({"reason": why, **({"admin": True} if adm else {})} if on else {},
                                                                              ensure_ascii=False))
    return staff(con, v)


def ban_info(con, uid: int) -> dict:
    """What a banned person sees: why, and whom to write."""
    u = one(con, "SELECT ban_reason FROM users WHERE id = ?", uid)
    o = one(con, "SELECT tg_username FROM users WHERE is_founder = 1 AND tg_id > 0")
    return {"reason": u["ban_reason"] if u else None, "contact": o["tg_username"] if o else None}


def audit(con, v: Viewer) -> list[dict]:
    """The owner's log of everything done with power: the last 200."""
    if not _owner(con, v):
        raise ApiError("forbidden")
    found = rows(con, "SELECT * FROM audit_log WHERE action != 'web_sign_in' ORDER BY id DESC LIMIT 200")
    # the actors and the targets named, each read once for the page: one or two queries per row would be up to 400 for 200 rows
    ids = lambda k: {int(t) for a in found if (x := a["target"].partition(":"))[0] == k and (t := x[2]).isdigit()}  # noqa: E731
    uids = [*({a["actor_id"] for a in found if a["actor_id"]} | ids("user"))]
    people = {p["id"]: p for p in rows(con, f"{PERSON} WHERE u.id IN ({_qs(uids)})", *uids)} if uids else {}
    # whom or what, readable: a person, an org or an event by name
    names = {"user": (people, shown_name), "org": (_by_id(con, "orgs", ids("org")), lambda o: o["name"]),
             "event": (_by_id(con, "events", ids("event")), lambda e: e["title"])}

    def named(target: str) -> str | None:
        kind, _, tid = target.partition(":")
        known, name = names.get(kind, ({}, None))
        return name(x) if tid.isdigit() and (x := known.get(int(tid))) else None
    return [{"id": a["id"], "actor": person_ref(p) if (p := people.get(a["actor_id"])) else None, "action": a["action"], "target": a["target"],
             "targetName": named(a["target"]), "data": json.loads(a["data"] or "{}"), "at": a["at"]} for a in found]


def set_role(con, actor: int | None, uid: int, oid: int, role: str, by: str) -> None:
    """One person's role in a club, by the admin (the app or the CLI). One president per club: the old one steps down
    to vice. A role counts once the person has signed in with KBTU (only students act)."""
    if role not in (*RANK, "none"):
        raise ApiError("bad_input")
    with tx(con):
        if role == "president":
            con.execute("UPDATE org_members SET role = 'vice', role_id = ? WHERE org_id = ? AND role = 'president' AND user_id != ?", (_official(con, oid, "vice"), oid, uid))
        if role == "none":
            con.execute("DELETE FROM org_members WHERE org_id = ? AND user_id = ?", (oid, uid))
            santa.drop(con, uid, oid)  # out of the club's Secret Santa too (teams._remove)
            con.execute("DELETE FROM ako_reviewers WHERE org_id = ? AND user_id = ?", (oid, uid))  # and its admissions' reading
        else:
            con.execute("""INSERT INTO org_members (org_id, user_id, role, joined_at, role_id) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT (org_id, user_id) DO UPDATE SET role = excluded.role, role_id = excluded.role_id""", (oid, uid, role, core.now(), _official(con, oid, role)))
            joined(con, oid, uid)
        log_action(con, actor, "role_change", f"user:{uid}", json.dumps({"org": oid, "role": role, "by": by}))


def find_user(con, who: str) -> sqlite3.Row | None:
    """An account by Telegram ID or unique @username. Refuse usernames shared by multiple rows."""
    who = who.strip()
    if who.isdigit():
        return one(con, "SELECT * FROM users WHERE tg_id = ?", int(who)) if re.fullmatch(r"[0-9]{1,18}", who) else None
    if not (username := who.lstrip("@")):
        return None
    matches = rows(con, "SELECT * FROM users WHERE lower(tg_username) = lower(?) LIMIT 2", username)
    if len(matches) > 1:
        raise ApiError("bad_input", "ambiguous username; use the Telegram ID")
    return matches[0] if matches else None


def _admin_orgs(con, orgs: list[sqlite3.Row]) -> list[dict]:
    """Clubs as the admin sees them: the leaders (Telegram names only, as the CLI prints them) and the member count.
    Each fact read once for the whole list, never club by club."""
    ids = [o["id"] for o in orgs]
    team: dict[int, list] = {}
    for m in rows(con, f"""SELECT m.org_id, m.role, u.id, u.tg_username, u.tg_first_name, u.tg_last_name, s.user_id IS NOT NULL AS student
            FROM org_members m JOIN users u ON u.id = m.user_id LEFT JOIN students s ON s.user_id = u.id
            WHERE m.org_id IN ({_qs(ids)}) AND m.role != 'member' ORDER BY m.org_id, m.user_id""", *ids):
        team.setdefault(m["org_id"], []).append(m)
    members = dict(rows(con, f"SELECT org_id, COUNT(*) FROM org_members WHERE org_id IN ({_qs(ids)}) GROUP BY org_id", *ids))
    links: dict[int, list[str]] = {}
    for r in rows(con, f"SELECT org_id, slug FROM short_links WHERE org_id IN ({_qs(ids)}) ORDER BY slug", *ids):
        links.setdefault(r["org_id"], []).append(r["slug"])
    won, logos = clubs.awards(con, ids), _by_id(con, "files", (o["logo_file_id"] for o in orgs))
    return [{**org_ref(con, o, logos), "hidden": o["status"] == "hidden", "members": members.get(o["id"], 0),
             "team": sorted(({"id": m["id"], "role": m["role"], "username": m["tg_username"], "name": f"{m['tg_first_name']} {m['tg_last_name']}".strip(),
                              "student": bool(m["student"])} for m in team.get(o["id"], [])), key=lambda m: (-RANK[m["role"]], m["name"])),
             "shortLinks": links.get(o["id"], []), "awards": won.get(o["id"], [])} for o in orgs]


def admin_orgs(con, v: Viewer) -> list[dict]:
    _admin(v)
    return _admin_orgs(con, rows(con, "SELECT * FROM orgs WHERE status != 'archived' ORDER BY id DESC"))


def admin_hide_org(con, v: Viewer, oid: int, hidden: bool) -> dict:
    """Hide a club, or bring it back: never a delete, so a lost phone can't wipe the clubs. Hidden, it
    leaves the lists, search and its members' profiles, and its events and posts go with it; nothing is removed."""
    _admin(v)
    if not one(con, "SELECT 1 FROM orgs WHERE id = ? AND status != 'archived'", oid):
        raise ApiError("not_found")
    with tx(con):
        con.execute("UPDATE orgs SET status = ? WHERE id = ?", ("hidden" if hidden else "active", oid))
        log_action(con, v.id, "org_hide", f"org:{oid}", json.dumps({"hidden": hidden}))
    return _admin_orgs(con, [_org(con, oid)])[0]


def admin_set_award(con, v: Viewer, oid: int, body: dict) -> dict:
    """A club's KBTU Awards nomination added or removed from Admin's club page (clubs.set_award)."""
    _admin(v)
    clubs.set_award(con, v.id, oid, body.get("year"), body.get("title"), bool(body.get("on")))
    return _admin_orgs(con, [_org(con, oid)])[0]


def admin_org_events(con, v: Viewer, oid: int) -> list[dict]:
    """A club's events for Admin's delete, each with what deleting it takes along (the confirm names it)."""
    _admin(v)
    return [{"id": e["id"], "title": e["title"], "status": e["status"], "startsAt": e["starts_at"], "endsAt": e["ends_at"], "people": e["people"],
             "came": e["came"], "paid": e["paid"], "photos": e["photos"]} for e in rows(con, f"""SELECT e.id, e.title, e.status, e.starts_at, e.ends_at,
        (SELECT COUNT(*) FROM registrations WHERE event_id = e.id AND status != 'cancelled') AS people,
        (SELECT COUNT(*) FROM registrations WHERE event_id = e.id AND checked_in_at IS NOT NULL) AS came,
        (SELECT COUNT(*) FROM receipts c JOIN registrations r ON r.id = c.registration_id WHERE r.event_id = e.id) AS paid,
        (SELECT COUNT(*) FROM event_photos WHERE event_id = e.id) AS photos
        FROM events e WHERE e.org_id = ? AND NOT {evdel()}
        ORDER BY COALESCE(e.starts_at, 0) DESC, e.id DESC""", oid)]


def admin_create_org(con, v: Viewer, body: dict) -> dict:
    _admin(v)
    name, short, emoji = str(body.get("name") or "").strip(), str(body.get("short") or "").strip().upper(), str(body.get("emoji") or "")
    # a school is never made by hand: KBTU's come from its site (seed_schools)
    if not (2 <= len(name) <= 60 and 1 <= len(short) <= 2 and re.fullmatch(r"[a-z0-9_]{1,40}", emoji) and body.get("kind", "club") == "club"):
        raise ApiError("bad_input")
    no_emoji(name)
    return _admin_orgs(con, [_org(con, create_org(con, v.id, name, short, emoji, bool(body.get("official"))))])[0]


def admin_set_role(con, v: Viewer, oid: int, body: dict) -> dict:
    _admin(v)
    o = _org(con, oid)
    if not o:
        raise ApiError("not_found")
    # a row of the team acts by the app's own user id, which never moves to someone else (an @username can),
    # and only on someone who is in this club; a hand-typed @username or Telegram ID finds anyone.
    # The look and the change under one write lock: someone removed in between isn't put back by the row's action
    with tx(con):
        uid = body.get("userId")
        if uid is not None:
            if isinstance(uid, bool) or not isinstance(uid, int) or not one(con, "SELECT 1 FROM org_members WHERE org_id = ? AND user_id = ?", oid, uid):
                raise ApiError("not_found", "who")
        else:
            u = find_user(con, str(body.get("who") or ""))
            if not u:
                raise ApiError("not_found", "who")
            uid = u["id"]
        # the creator alone acts as a club's President without being one (app.py's lent Studio): another admin never gives
        # himself a club role (a President's whole Studio, the real one stepped down), nor touches the creator's
        if (uid == v.id or one(con, "SELECT is_founder FROM users WHERE id = ?", uid)["is_founder"]) and not _owner(con, v):
            raise ApiError("forbidden")
        set_role(con, v.id, uid, oid, str(body.get("role") or ""), "app")
    return _admin_orgs(con, [o])[0]


# the other domains', imported last: they import this one too, and each needs the other's names only
# when a function runs
from . import clubs, core, penpal, santa, search  # noqa: E402
from .clubs import UNDO_WAIT, _official, create_org  # noqa: E402
from .orgnames import no_emoji  # noqa: E402
from .seats import joined, notify  # noqa: E402
