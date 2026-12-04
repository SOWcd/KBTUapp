"""Check-in by a QR on a big screen (instead of marking the volunteers' meetings by hand in a 220-row sheet).
The organizer opens /show on a laptop and pairs it from the app (below); Start in the app: a QR rotating every 10 s
(t.me/KBTUappBot?startapp=ci_<session>_<slot>_<sig>). A scan posts at once, signed in or not, and waits as "pending";
it counts once that person is a KBTU student (signed in now or before), until Finish. Tier A: a student before Start,
B: became one during it (a forwarded sign-in link could do that for someone absent: the CSV says which).
The session's expected list (the organizers' sheet, never in the repo) prefills the student ID at sign-up by KBTU mail.
A session is made by `admin checkin new`, with the club whose organizers run it, or by those organizers in Studio (club_new)."""
from __future__ import annotations

import csv
import hashlib
import hmac
import io
import ipaddress
import json
import re
import secrets
import time
from dataclasses import replace

from . import logic, roster
from .logic import ApiError, Viewer, can, log_action, now, one, rows, tx
from .logic import guests
from .texts import _cell

SLOT = 10           # the QR on the screen changes this often (s)
SCAN_OK = 90        # a scan is taken this long after its QR was shown: 5 min lets a photo relay too long, 60 s is tight for
                    # a cold Telegram start on crowded wifi
ROLL_SCAN_OK = 150  # ... at a roll call (roll.py) only: 90 s lost cold Telegram starts on mobile data; ticket doors and
                    # volunteer hours keep the tighter window
GRACE = 30 * 60     # after Finish, someone who scanned in time may still finish signing in this long
PAIR_TTL = 120      # a screen's pairing QR turns this often while nobody has bound it (a photo of it goes stale)
PAIR_MAX = 5000     # unpaired screens at once, all together: junk requests can't fill the table
PAIR_PER_IP = 10    # ... and from one address (its hash): one machine can't take them all and lock every screen out
CSV_TTL = 300       # the CSV link the app hands Telegram's download works this long
LEASE = logic.profiles.QR_LEASE  # each poll of a screen showing the QR renews this: nothing showing it, its code stops this soon after
ROLL_LEASE = 60     # ... a roll call's (its organizer's phone off campus): 15 s died with every blip of mobile data; a locked
                    # phone still stops within the minute
HAND_OK = 45        # how old the helper's QR may be: it gives a whole session's QR, so a forwarded photo dies sooner than SCAN_OK's
HAND_GRACE = 30     # the helper's QR, once its sheet closed: time to read "help run this?" and say yes
SCREEN_SEEN = 60    # a paired screen counts as connected this long after its last poll (a closed tab says nothing: it just stops)
SCREEN_IDLE = 86400 # a paired screen silent this long has lost its pairing
NO_EVENT_LIVE = 86400  # a running session without an event leaves the capsule this long after its Start
STALE = 12 * 3600   # a session left running this long after its Start (its event over too) finishes by itself (sweep)
MEET_SCANS = 20     # a person's scans a meetup keeps: repeats are evidence, a script replaying one fresh QR is not


def _sig(key: bytes, msg: str) -> str:
    return hmac.new(key, msg.encode(), hashlib.sha256).hexdigest()[:16]


def _same(sig: str, given: object) -> bool:
    """compare_digest on bytes: a non-ASCII str would raise TypeError (a 500)"""
    return hmac.compare_digest(sig.encode(), str(given or "").encode("utf-8", "replace"))  # replace: a lone surrogate in JSON


def new(con, title: str, people: list[dict], org_id: int | None = None, crew: int | None = None) -> int:
    """A session with its expected people, run by the club's organizers (none: the admin only); `crew`: the event whose
    team it marks (crew below)."""
    with tx(con):
        # pin_hash: unused (pairing, not a PIN); the column is NOT NULL UNIQUE, so a random one
        sid = con.execute("INSERT INTO qr_sessions (title, pin_hash, org_id, created_at, crew_event_id) VALUES (?, ?, ?, ?, ?)",
                          (title, secrets.token_hex(32), org_id, now(), crew)).lastrowid
        if not crew:  # a team's marks at its event never enter the volunteers ledger (no shifts, no hours)
            logic.vol.meet(con, sid, org_id)  # the volunteers ledger's club: its roster frozen as this session's expected list
        for p in people:
            if p.get("email"):
                con.execute("""INSERT OR IGNORE INTO qr_expected (session_id, email, full_name, student_id, school, course, phone, tg, extra)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""", (sid, p["email"].strip().lower(), p.get("name") or "", p.get("studentId"),
                     p.get("school"), p.get("course"), p.get("phone"), p.get("tg"), json.dumps(p.get("extra") or {}, ensure_ascii=False)))
    return sid


CLUB_OPEN = 5    # a club's own sessions made in the last day and not finished yet (club_new): junk can't pile up in the list
CLUB_DAY = 20    # ... and made in the last day at all


def club_new(con, key: bytes, v: Viewer, org_id: int, title: object, who: object = "club") -> dict:
    """A club's own session, at any moment with no event (a meeting starting in minutes): made by whoever runs its
    sessions (_runs); the web names it in the viewer's language, else the English default. Who is expected, frozen now
    into the usual expected list (by KBTU mail, as the CSV and the absent list match it): the whole club ("club"), one
    department (its tag id), or anyone ("all": no list)."""
    t = now()
    name = " ".join(str(title or "").split())[:80] or "Team meetup · " + time.strftime("%d %b", time.gmtime(t + 5 * 3600))  # plain, one line; Almaty's day
    return _row(con, key, one(con, "SELECT * FROM qr_sessions WHERE id = ?", _club(con, v, org_id, name, who, t)))


def _starts(con, v: Viewer, org_id: int) -> None:
    """Who may start a club's own session: whoever runs its sessions (_runs), the club still active."""
    if not one(con, "SELECT 1 FROM orgs WHERE id = ? AND status = 'active'", org_id) or not _runs(con, v, {"org_id": org_id, "event_id": None}):
        raise ApiError("forbidden", "screen")


def _club(con, v: Viewer, org_id: int, name: str, who: object, t: int, crew: int | None = None) -> int:
    """club_new's session (crew: an event's team's, made once): its expected list, the caps, the log; its id."""
    tag = who if isinstance(who, int) and not isinstance(who, bool) else None
    with tx(con):  # counted under the write lock: two taps at once can't both pass the caps (an event's team's: one per event, never counted)
        _starts(con, v, org_id)  # the right re-checked under the lock: a role removed a moment ago can't still start one
        if crew and not one(con, "SELECT 1 FROM events WHERE id = ? AND status != 'cancelled' AND hidden_at IS NULL", crew):
            raise ApiError("closed", "screen")
        dept = tag and one(con, "SELECT name FROM org_tags WHERE id = ? AND org_id = ? AND department = 1", tag, org_id)
        if who not in ("club", "all") and not dept:
            raise ApiError("bad_input")
        people = [] if who == "all" else _people(con, org_id, tag)
        x = crew and one(con, "SELECT id FROM qr_sessions WHERE crew_event_id = ?", crew)
        if x:  # two taps at once: the one made first
            return x[0]
        c = one(con, "SELECT COUNT(*) FILTER (WHERE ended_at IS NULL), COUNT(*) FROM qr_sessions WHERE org_id = ? AND event_id IS NULL AND crew_event_id IS NULL AND created_at > ?",
                org_id, t - 86400)
        if c[0] >= CLUB_OPEN or c[1] >= CLUB_DAY:
            raise ApiError("rate_limited", "screens")
        sid = new(con, name, people, org_id, crew)
        con.execute("UPDATE qr_sessions SET meetup = 1, department_id = ?, department_name = ? WHERE id = ?", (tag, dept[0] if dept else None, sid))
        log_action(con, v.id, "checkin_new", f"qr:{sid}", json.dumps({"org": org_id, "who": who, **({"event": crew} if crew else {})}))
    return sid


def _people(con, org_id: int, tag: int | None = None) -> list[dict]:
    """The club's own people (one tag's), as its team list names them; flagged so the CSV leaves their mail out (the team never sees it)."""
    return [{"email": r["email"], "name": f"{r['last_name']} {r['first_name']}".strip(), "extra": {"club": 1}}
        for r in rows(con, f"""SELECT s.email, s.first_name, s.last_name FROM org_members m JOIN students s ON s.user_id = m.user_id
            WHERE m.org_id = ? AND s.email IS NOT NULL {"AND m.user_id IN (SELECT user_id FROM member_tags WHERE tag_id = ?)" if tag else ""}""",
                      org_id, *([tag] if tag else []))]


def crew(con, key: bytes, v: Viewer, eid: int, who: object = None, title: object = None) -> dict | None:
    """An event's team marked (a Vice opens the event in Studio, "Mark the team"): a club session of the
    event's own club (a co-host's or partner's team marks in its own club), with club_new's right, list and caps; one
    per event (crew_event_id), never its guests' session (event_id): no ticket, no event check-in; anyone's scan counts
    and who isn't on its list is listed apart (people). Without `who`: the one there is, or None; with it: made if there's none."""
    e = one(con, "SELECT org_id, status, title FROM events WHERE id = ?", eid)
    if not e:
        raise ApiError("forbidden", "screen")
    # the club's own: "door" is every member's and never STAFF_RIGHTS', so the app's admin (with or without
    # X-Staff-Event) is out; the creator from Admin is in as its President (app.viewer)
    if not can(con, v, e["org_id"], "door"):
        raise ApiError("forbidden", "screen")
    _starts(con, v, e["org_id"])
    x = one(con, "SELECT * FROM qr_sessions WHERE crew_event_id = ?", eid)
    if x or who is None:
        return x and _row(con, key, x)
    if e["status"] == "cancelled":
        raise ApiError("closed", "screen")
    name = " ".join(str(title or "").split())[:80] or e["title"][:64] + " · team"  # the web's: the event's title cut to fit, then its marker
    return _row(con, key, one(con, "SELECT * FROM qr_sessions WHERE id = ?", _club(con, v, e["org_id"], name, who, now(), eid)))


# ------------------------------------------------------------ the screen, paired from an organizer's phone
# (not a PIN: one typed in view of the hall lets anyone open the screen elsewhere, press Finish and take the
# CSV with the volunteers' phones). The laptop shows a pairing QR (sh_<code>); only an organizer of a session may bind
# it (anyone else's scan changes nothing, so nobody can lock the organizer out). The screen then only shows: Start,
# Finish, the CSV and "disconnect" live in the app, for any of the session's organizers (a flat phone loses nothing).

# The secret lives in that browser tab alone (Screen.svelte: sessionStorage), so closing the tab ends the pairing: nothing
# holds the secret any more. A reload or a dead network keeps it: nothing here expires a pairing for going quiet under a day.
# ponytail: qr_screens.created_at of a paired row is its last poll, to spare a migration; a column of its own if anything else needs it

def _hash(secret: str) -> str:
    return hashlib.sha256(f"kbtu-screen:{secret}".encode()).hexdigest()


def _where(key: bytes, ip: str) -> str:
    """The address the per-IP limit counts, keyed (a plain hash of an IPv4 is reversed in minutes): an IPv6 by its /48,
    one host's allocation (by its /64, a few hundred blocks of one host would fill PAIR_MAX)"""
    if ":" in ip:
        try:
            ip = str(ipaddress.ip_network(ip + "/48", strict=False))
        except ValueError:
            pass
    return hmac.new(key, f"screen-ip {ip}".encode(), hashlib.sha256).hexdigest()[:16]


def pair(con, key: bytes, ip: str = "") -> dict:
    """A new screen: its pairing code (public, in the QR) and its secret (stays in that browser, only its hash here)."""
    where = _where(key, ip)
    t = now()
    with tx(con):
        # unpaired ones rotate every PAIR_TTL; a paired one goes a day after its session ended or its tab's last poll
        con.execute("""DELETE FROM qr_screens WHERE session_id IS NULL AND created_at < ? OR session_id IS NOT NULL AND created_at < ? OR session_id IN
            (SELECT id FROM qr_sessions WHERE ended_at < ?)""", (t - PAIR_TTL, t - SCREEN_IDLE, t - 86400))
        if one(con, "SELECT COUNT(*) FROM qr_screens WHERE session_id IS NULL")[0] >= PAIR_MAX \
                or one(con, "SELECT COUNT(*) FROM qr_screens WHERE session_id IS NULL AND ip = ?", where)[0] >= PAIR_PER_IP:
            raise ApiError("rate_limited")
        code, secret = secrets.token_hex(8), secrets.token_urlsafe(24)
        con.execute("INSERT INTO qr_screens (code, secret, ip, created_at) VALUES (?, ?, ?, ?)", (code, _hash(secret), where, t))
    return {"code": code, "secret": secret, "ttl": PAIR_TTL}


def screen(con, key: bytes, secret: str) -> dict:
    """What the screen shows: its pairing code until an organizer binds it, then the session (no controls)."""
    r = one(con, "SELECT * FROM qr_screens WHERE secret = ?", _hash(str(secret or "")))
    if not r:
        raise ApiError("forbidden", "screen")
    if r["session_id"] is None:
        return {"code": r["code"], "left": max(0, r["created_at"] + PAIR_TTL - now())}
    t = now()
    s = one(con, "SELECT * FROM qr_sessions WHERE id = ?", r["session_id"])
    # ponytail: the right is read with the last-poll write, once per 10 s of 2 s polls: a removed organizer's screen lasts up to 10 s more
    due = r["created_at"] < t - 10
    if r["created_at"] < t - SCREEN_IDLE or due and not _paired_by_runs(con, r["paired_by"], s):  # idle first: the write below would revive it
        con.execute("DELETE FROM qr_screens WHERE code = ?", (r["code"],))
        raise ApiError("forbidden", "screen")
    if due:
        con.execute("UPDATE qr_screens SET created_at = ? WHERE code = ?", (t, r["code"]))
    _lease(con, s["id"])
    state = _state(con, key, s)
    if state["param"] and s["phase"] == "in" and s["event_id"] and one(con, "SELECT 1 FROM events WHERE id = ? AND age_check = 1", s["event_id"]):
        state["param"] = f"tk_{s['event_id']}"  # staffed ID check: open the ticket instead of self-service admission
    return {"code": r["code"], **state}


def _paired_by_runs(con, uid: int | None, s) -> bool:
    """Who paired the screen may still bind it (bind: _mine), as app.viewer would see them; a deleted account (NULL) can't."""
    u = uid and one(con, """SELECT u.id, u.role, EXISTS (SELECT 1 FROM students WHERE user_id = u.id AND manual = 0) AS student
        FROM users u WHERE u.id = ? AND u.banned_at IS NULL""", uid)
    return bool(u) and _doors(con, Viewer(u["id"], u["role"], bool(u["student"])), s)


def _lease(con, sid: int) -> None:
    con.execute("UPDATE qr_sessions SET lease_until = ? + CASE roll WHEN 1 THEN ? ELSE ? END WHERE id = ? AND started_at IS NOT NULL AND ended_at IS NULL",
                (now(), ROLL_LEASE, LEASE, sid))


def _state(con, key: bytes | None, s, counts: dict | None = None) -> dict:
    sid = s["id"]
    running = s["started_at"] is not None and s["ended_at"] is None
    slot = int(time.time()) // SLOT
    c = counts if counts is not None else _counts(con, [sid], projector=True)[sid]
    return {"session": sid, "event": s["event_id"], "crew": s["crew_event_id"], "title": s["title"], "started": s["started_at"], "ended": s["ended_at"],
            "done": c["done"], "pending": c["pending"], "phase": s["phase"], "departed": c["departed"], "expected": c["expected"],
            "param": f"ci_{sid}_{slot}_{_sig(key, f"ci.{sid}.{slot}.{s['phase']}")}" if running and key else None,
            "next": SLOT - int(time.time()) % SLOT, "created": s["created_at"], "ttl": ROLL_LEASE if s["roll"] else LEASE}


def _runs(con, v: Viewer, s, cohost: bool = True) -> bool:
    """A session's organizers: the admin, or who runs events in its club (an admin-made session without a club: the admin);
    an event's session, its co-host's event team too, except for the CSV."""
    return v.role == "admin" or bool(s["org_id"] and can(con, v, s["org_id"], "events")) \
        or bool(cohost and s["event_id"] and logic.co_runs(con, v, s["event_id"]))


def _doors(con, v: Viewer, s) -> bool:
    """Who works this session's door: its organizers, or whom the volunteers ledger's link handed it to (logic/vol.py
    holds): Start, the QR (a phone or a paired screen), leaving, Finish. The CSV, the helpers and unpairing stay _runs'."""
    return _runs(con, v, s) or logic.vol.holds(con, v, s)


def _guests(con, e, sid: int | None) -> bool:
    """An ordinary public event's door, the one a member may show the QR at: never a team-only one, a meeting, a
    partner's, or the volunteers ledger's club (its scans count hours and misses: its organizers' alone)."""
    return e["visibility"] == "public" and not e["meeting"] and not e["guest_host"] and e["org_id"] != logic.vol.org_id(con) \
        and not (sid and one(con, "SELECT 1 FROM vol_meets WHERE session_id = ?", sid))


def _named(con, v: Viewer, e) -> bool:
    """A door helper a President or Vice named for this event (crew.py's event_crew, its right still holding); a helper
    let in by the QR (qr_helpers) only keeps the QR it was given showing (control's "show")."""
    return bool(logic.crew.kind(con, v, e) and one(con, "SELECT 1 FROM event_crew WHERE event_id = ? AND user_id = ?", e["id"], v.id))


def _door(con, v: Viewer, e, sid: int | None, start: bool = False) -> None:
    """An event's session: every member who works its door (the ticket scanner) may also start and show its QR, for a
    guest who can't open a ticket, at an ordinary public event while its door is open; Start from T-30
    only (a President's early opening doesn't move the tier line). Finishing, the CSV and the screens stay the
    organizers'. Raises why not: forbidden (an organizers' session), closed (with when it opens)."""
    # and a door helper a President or Vice named (crew.py): the same Mark screen as the club's own
    # and as the organizer would, before the door time too (the team comes early; scans are judged as ever)
    named = bool(e) and _named(con, v, e)
    if not e or not (named or can(con, v, e["org_id"], "door")):
        raise ApiError("forbidden", "screen")
    if not _guests(con, e, sid):
        raise ApiError("forbidden", "door_staff")
    at = e["starts_at"] - logic.DOOR_AUTO if start else logic.door_at(e)  # door_at is never later than T-30
    if now() < at and e["status"] == "published" and not e["hidden_at"] and not named:
        raise ApiError("closed", "not_open", {"at": at})
    if e["status"] != "published" or e["hidden_at"] or logic.door_shut(e, now()) == "closed" or not named and logic.door_shut(e, now()):
        raise ApiError("closed", "closed")


def _mine(con, v: Viewer, sid: int, cohost: bool = True, door: bool = False):
    s = one(con, "SELECT * FROM qr_sessions WHERE id = ?", sid)
    if not s or not (_runs(con, v, s, cohost) or door and logic.vol.holds(con, v, s)):
        raise ApiError("forbidden", "screen")
    return s


def _row(con, key: bytes | None, s, counts: dict | None = None) -> dict:
    c = counts if counts is not None else _counts(con, [s["id"]])[s["id"]]
    # screens: polling now; paired: "disconnect" still has something to cut; vol: the volunteers ledger's session (its door: GET /api/vol/meets/<id>/door)
    return {**_state(con, key, s, c), "org": s["org_id"], "meetup": bool(s["meetup"]), "department": s["department_name"], "roll": bool(s["roll"]),
            **{k: c[k] for k in ("flagged", "scans", "screens", "paired", "vol", "came")}}


# Read marked emails once across the selected sessions. IDs use the unique student ID index.
_SCAN_CAME = """((x.session_id, x.email) IN (
    SELECT m.session_id, lower(st.email) FROM qr_marks m JOIN students st ON st.user_id = m.user_id
    WHERE m.session_id IN (SELECT id FROM selected) AND m.done_at IS NOT NULL AND st.manual = 0 AND st.email IS NOT NULL
) OR EXISTS (
    SELECT 1 FROM students st JOIN qr_marks m ON m.user_id = st.user_id AND m.session_id = x.session_id
    WHERE st.student_id = x.student_id AND m.done_at IS NOT NULL AND st.manual = 0
        AND expected_name(x.full_name, st.ms_oid, st.ms_profile, st.manual, st.first_name, st.last_name)
))"""


_CAME = f"({_SCAN_CAME} OR EXISTS (SELECT 1 FROM qr_hand_marks h WHERE h.session_id = x.session_id AND h.who = 'x' || x.door_key))"


def _hand_rows(con, ids: list[int]):
    """Manual-only attendees without accounts; a matching physical arrival is counted once."""
    return rows(con, f"""WITH selected(id) AS (VALUES {', '.join(['(?)'] * len(ids))})
        SELECT h.*, COALESCE(x.full_name, r.full_name, '?') AS name,
        x.email, x.student_id, x.school, x.course, x.phone, x.tg, x.extra
        FROM qr_hand_marks h JOIN qr_sessions q ON q.id = h.session_id
        LEFT JOIN qr_expected x ON x.session_id = h.session_id AND x.door_key = substr(h.who, 2) AND substr(h.who, 1, 1) = 'x'
        LEFT JOIN roster_pending r ON r.org_id = q.org_id AND r.door_key = substr(h.who, 2) AND substr(h.who, 1, 1) = 'r'
        WHERE h.session_id IN (SELECT id FROM selected) AND (x.door_key IS NOT NULL AND NOT {_SCAN_CAME}
            OR r.id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM qr_marks m JOIN students st ON st.user_id = m.user_id
                WHERE m.session_id = h.session_id AND m.done_at IS NOT NULL AND st.manual = 0 AND lower(st.email) = r.email
                    AND expected_name(r.full_name, st.ms_oid, st.ms_profile, st.manual, st.first_name, st.last_name)))""", *ids)


def _counts(con, ids: list[int], *, projector: bool = False) -> dict:
    out = {sid: dict(done=0, pending=0, departed=0, expected=0, screens=0, paired=0, vol=False, came=0, scans=0, flagged=0) for sid in ids}
    if not ids:
        return out
    qs = logic._qs(ids)
    # a leave-only scan at a meetup (_mark) leaves done_at NULL: neither still joining nor a departure of an arrival
    for r in rows(con, f"""SELECT session_id, COUNT(*) FILTER (WHERE done_at IS NOT NULL) AS done,
            COUNT(*) FILTER (WHERE done_at IS NULL AND left_at IS NULL) AS pending,
            COUNT(*) FILTER (WHERE left_at IS NOT NULL AND done_at IS NOT NULL) AS departed
            FROM qr_marks WHERE session_id IN ({qs}) GROUP BY session_id""", *ids):
        out[r["session_id"]].update({k: r[k] for k in ("done", "pending", "departed")})
    for r in _hand_rows(con, ids):
        out[r["session_id"]]["done"] += 1
    if projector:
        for sid, expected in rows(con, f"SELECT session_id, COUNT(*) FROM qr_expected WHERE session_id IN ({qs}) GROUP BY session_id", *ids):
            out[sid]["expected"] = expected
        return out
    for sid, expected, came in rows(con, f"""WITH selected(id) AS (VALUES {', '.join(['(?)'] * len(ids))})
        SELECT session_id, COUNT(*), SUM({_CAME}) FROM qr_expected x WHERE session_id IN (SELECT id FROM selected) GROUP BY session_id""", *ids):
        out[sid].update(expected=expected, came=came)
    for sid, screens, paired in rows(con, f"""SELECT session_id, COUNT(*) FILTER (WHERE created_at > ?), COUNT(*) FILTER (WHERE created_at >= ?)
            FROM qr_screens WHERE session_id IN ({qs}) GROUP BY session_id""", now() - SCREEN_SEEN, now() - SCREEN_IDLE, *ids):
        out[sid].update(screens=screens, paired=paired)
    for (sid,) in rows(con, f"SELECT session_id FROM vol_meets WHERE session_id IN ({qs})", *ids):
        out[sid]["vol"] = True
    for sid, scans, flagged in rows(con, f"""SELECT session_id, COUNT(*), COUNT(DISTINCT user_id) FILTER (WHERE flag IS NOT NULL)
            FROM qr_meet_scans WHERE session_id IN ({qs}) GROUP BY session_id""", *ids):
        out[sid].update(scans=scans, flagged=flagged)
    return out


def people(con, v: Viewer, sid: int) -> dict:
    """The organizer's three lists (someone taken into the club but not yet in the app scans and is
    marked, the organizer sees he isn't a member): who of the list came, who came not on it, who of it hasn't come.
    Names only (the CSV has the rest)."""
    _mine(con, v, sid, cohost=False)
    came, missing = [], []
    for name, matched in rows(con, f"""WITH selected(id) AS (VALUES (?1))
        SELECT full_name, {_CAME} FROM qr_expected x WHERE x.session_id = ?1 ORDER BY full_name""", sid):
        (came if matched else missing).append(name)
    other = [" ".join(n for n in (r["last_name"], r["first_name"]) if n) or logic.short_name(r) for r in rows(con, logic.PERSON + """ JOIN qr_marks m ON m.user_id = u.id AND m.session_id = ? AND m.done_at IS NOT NULL
        WHERE NOT EXISTS (SELECT 1 FROM qr_expected x WHERE x.session_id = m.session_id
        AND s.manual = 0 AND (lower(s.email) = x.email OR (s.student_id = x.student_id
        AND expected_name(x.full_name, s.ms_oid, s.ms_profile, s.manual, s.first_name, s.last_name)))) ORDER BY m.done_at""", sid)]
    other += [r["name"] for r in _hand_rows(con, [sid]) if r["email"] is None]
    return {"came": came, "other": other, "absent": missing}


def _meet_head(con, s, uid: int) -> bool:
    """A current Head's hand-assigned department; chat sync never grants management powers."""
    return bool(s["department_id"] and one(con, """SELECT 1 FROM org_members m JOIN member_tags mt ON mt.user_id = m.user_id
        JOIN org_tags g ON g.id = mt.tag_id AND g.org_id = m.org_id AND g.department = 1
        JOIN orgs o ON o.id = m.org_id AND o.status = 'active'
        JOIN users u ON u.id = m.user_id AND u.banned_at IS NULL
        JOIN students st ON st.user_id = m.user_id AND st.manual = 0
        WHERE m.org_id = ? AND m.user_id = ? AND m.role = 'head' AND mt.tag_id = ? AND mt.sync = 0""", s["org_id"], uid, s["department_id"]))


def _meet_reader(con, v: Viewer, s) -> bool:
    return bool(v.student and s and s["meetup"] and (_meet_head(con, s, v.id) or one(con, """SELECT 1 FROM org_members m
        JOIN orgs o ON o.id = m.org_id AND o.status = 'active'
        WHERE m.org_id = ? AND m.user_id = ? AND m.role IN ('president', 'vice')""", s["org_id"], v.id)))


def meetup_session(con, key: bytes, v: Viewer, sid: int) -> dict:
    s = one(con, "SELECT * FROM qr_sessions WHERE id = ?", sid)
    if not s or not (_meet_reader(con, v, s) or _runs(con, v, s, cohost=False)):
        raise ApiError("forbidden", "screen")
    runs = _runs(con, v, s, cohost=False)
    return {**_row(con, key if runs else None, s), "reviewOnly": not runs}


def _unassigned(con, s, uid: int) -> bool:
    return bool(one(con, "SELECT 1 FROM org_members WHERE org_id = ? AND user_id = ? AND role = 'member'", s["org_id"], uid)) \
        and not logic.teams.depts_of(con, s["org_id"], uid)


def _meet_scan(con, s, uid: int, t: int, out: bool) -> None:
    """Each valid scan stays, even a repeat or a departure without an arrival. Attendance remains one row."""
    if not s["meetup"] or one(con, "SELECT COUNT(*) FROM qr_meet_scans WHERE session_id = ? AND user_id = ?", s["id"], uid)[0] >= MEET_SCANS:
        return  # a fresh QR is replayable for SCAN_OK: without a cap one account could fill the table and bury the Head's list
    flag = None
    if s["department_name"] is not None:
        member = one(con, "SELECT role FROM org_members WHERE org_id = ? AND user_id = ?", s["org_id"], uid)
        if not member:
            flag = "outsider"
        elif s["department_id"] not in logic.teams.depts_of(con, s["org_id"], uid):
            flag = "unassigned" if _unassigned(con, s, uid) else "department"
    con.execute("INSERT INTO qr_meet_scans (session_id, user_id, scanned_at, phase, flag) VALUES (?, ?, ?, ?, ?)",
                (s["id"], uid, t, "out" if out else "in", flag))
    if flag:
        for (head,) in rows(con, "SELECT user_id FROM org_members WHERE org_id = ? AND role = 'head'", s["org_id"]):
            if _meet_head(con, s, head):
                # One outbox key per Head and meeting, including after delivery; render chooses the current ask.
                logic.notify(con, head, "meetup_review", f"meet:{s['id']}", after=t + 30)


def meetup_scans(con, v: Viewer, sid: int, before: int | None = None) -> dict:
    s = one(con, "SELECT * FROM qr_sessions WHERE id = ?", sid)
    if not s or not s["meetup"] or not (_meet_reader(con, v, s) or _runs(con, v, s, cohost=False)):
        raise ApiError("forbidden", "screen")
    head = _meet_head(con, s, v.id)
    # Read membership once for the whole list. Each person's first row carries the decision, repeats keep their times.
    unassigned = {r[0] for r in rows(con, """SELECT m.user_id FROM org_members m WHERE m.org_id = ? AND m.role = 'member'
        AND NOT EXISTS (SELECT 1 FROM member_tags mt JOIN org_tags g ON g.id = mt.tag_id
          WHERE mt.user_id = m.user_id AND g.org_id = m.org_id AND g.department = 1)""", s["org_id"])}
    may_add = head and can(con, v, s["org_id"], "people")
    out = []
    found = rows(con, """SELECT u.id, u.tg_first_name, s.first_name, s.last_name, sc.id AS scan_id,
        sc.scanned_at, sc.phase, sc.flag, m.meetup_review
        FROM users u LEFT JOIN students s ON s.user_id = u.id JOIN qr_meet_scans sc ON sc.user_id = u.id
        JOIN qr_marks m ON m.session_id = sc.session_id AND m.user_id = sc.user_id
        WHERE sc.session_id = ? AND (? IS NULL OR sc.id < ?) ORDER BY sc.id DESC LIMIT 101""", sid, before, before)
    asks = {r[0] for r in rows(con, "SELECT MAX(id) FROM qr_meet_scans WHERE session_id = ? AND flag = 'unassigned' GROUP BY user_id", sid)} if may_add else set()
    for p in found[:100]:
        ask = bool(p["scan_id"] in asks and p["meetup_review"] is None and p["id"] in unassigned)
        out.append({"id": p["scan_id"], "user": p["id"], "name": " ".join(n for n in (p["last_name"], p["first_name"]) if n) or logic.short_name(p),
                    "at": p["scanned_at"], "phase": p["phase"], "flag": p["flag"], "review": p["meetup_review"], "ask": ask})
    return {"rows": out, "next": out[-1]["id"] if len(found) > 100 else None}


def meetup_decide(con, v: Viewer, sid: int, uid: int, add: object) -> dict:
    if not isinstance(add, bool):
        raise ApiError("bad_input")
    with tx(con):
        s = one(con, "SELECT * FROM qr_sessions WHERE id = ?", sid)
        if not s or not _meet_head(con, s, v.id) or not logic.teams.may_dept(con, v, s["org_id"], uid, s["department_id"]):
            raise ApiError("forbidden", "screen")
        m = one(con, "SELECT meetup_review FROM qr_marks WHERE session_id = ? AND user_id = ?", sid, uid)
        if not m or not one(con, "SELECT 1 FROM qr_meet_scans WHERE session_id = ? AND user_id = ? AND flag = 'unassigned'", sid, uid):
            raise ApiError("not_found")
        if m[0] is not None:
            return meetup_scans(con, v, sid)  # a retried tap cannot reverse a decision
        if not _unassigned(con, s, uid):
            raise ApiError("conflict", "department")
        if add:
            logic.teams.set_dept(con, v.id, s["org_id"], uid, s["department_id"], True)
        con.execute("UPDATE qr_marks SET meetup_review = ? WHERE session_id = ? AND user_id = ?", ("added" if add else "declined", sid, uid))
        log_action(con, v.id, "meetup_review", f"user:{uid}", json.dumps({"session": sid, "add": add}))
    return meetup_scans(con, v, sid)


def meetup_notice(con, sid: int, uid: int) -> dict | None:
    """Recheck the Head at delivery time; one template covers all flagged scans, with the assignment ask if needed."""
    s = one(con, "SELECT * FROM qr_sessions WHERE id = ?", sid)
    if not s or not _meet_head(con, s, uid):
        return None
    flagged = rows(con, """SELECT sc.user_id, m.meetup_review, MAX(sc.flag = 'unassigned') AS ask FROM qr_meet_scans sc JOIN qr_marks m
        ON m.session_id = sc.session_id AND m.user_id = sc.user_id WHERE sc.session_id = ? AND sc.flag IS NOT NULL GROUP BY sc.user_id""", sid)
    if not flagged:
        return None
    ask = any(r["ask"] and r["meetup_review"] is None and _unassigned(con, s, r["user_id"]) for r in flagged)
    return {"kind": "meetup_ask" if ask else "meetup_review", "dept": s["department_name"]}


def sessions(con, key: bytes, v: Viewer) -> list[dict]:
    """The sessions I run: open ones (newest first), then those finished in the last day (the sheet folds them)."""
    sweep(con)
    run = [o for o, r in logic._rights(con, v).items() if "events" in r]  # my rights read once, not a query per session
    # and the events we co-host (cohosts.py), and a door of the volunteers ledger handed to me (checked row by row: holds)
    mine = "" if v.role == "admin" else f"""AND (org_id IN ({logic._qs(run)}) OR event_id IN (SELECT x.event_id FROM event_cohosts x
        JOIN orgs o ON o.id = x.org_id WHERE x.status = 'accepted' AND o.status = 'active' AND x.org_id IN ({logic._qs(run)}))
        OR id IN (SELECT session_id FROM vol_hands WHERE user_id = ? AND revoked_at IS NULL)
        OR meetup = 1 AND org_id IN (SELECT org_id FROM org_members WHERE user_id = ? AND role IN ('president', 'vice', 'head')))"""
    found = [s for s in rows(con, f"SELECT * FROM qr_sessions WHERE (ended_at IS NULL OR ended_at > ?) {mine} ORDER BY ended_at IS NOT NULL, crew_event_id IS NOT NULL, id DESC",
                                              now() - 86400, *([] if v.role == "admin" else [*run * 2, v.id, v.id]))
             if v.role == "admin" or s["org_id"] in run or _doors(con, v, s) or _meet_reader(con, v, s)]
    counts = _counts(con, [s["id"] for s in found])  # read once for all rows, never session by session
    out = []
    for s in found:
        doors = v.role == "admin" or s["org_id"] in run or _doors(con, v, s)  # else a Head reading a meetup's review: no QR, no controls
        out.append({**_row(con, key if doors else None, s, counts[s["id"]]), "reviewOnly": not doors})
    return out


def running(con, v: Viewer) -> dict | None:
    """The check-in the capsule shows (/api/me, read once): the newest running one I run in my clubs, else one I help at.
    Not every club's for the app's admin: that's Admin. Gone when it's finished or its event is over (`until`)."""
    if not v.student:
        return None
    run = [o for o, r in logic._rights(con, v).items() if "events" in r]
    end = f"COALESCE(e.ends_at, e.starts_at + {logic.DOOR_LATE}, s.started_at + {NO_EVENT_LIVE})"
    # my clubs only, never _runs: its admin exception would turn an admin who helps into an organizer (one interface for everyone)
    ran = f"""(s.org_id IN ({logic._qs(run)}) OR s.event_id IN (SELECT x.event_id FROM event_cohosts x JOIN orgs o ON o.id = x.org_id
        WHERE x.status = 'accepted' AND o.status = 'active' AND x.org_id IN ({logic._qs(run)})))"""
    s = one(con, f"""SELECT s.*, {end} AS until, {ran} AS ran FROM qr_sessions s LEFT JOIN events e ON e.id = COALESCE(s.event_id, s.crew_event_id)
        WHERE s.started_at IS NOT NULL AND s.ended_at IS NULL AND COALESCE(e.status, '') != 'cancelled' AND {end} > ?
        AND ({ran} OR {logic.crew.QR_HELPING}) ORDER BY ran DESC, s.crew_event_id IS NOT NULL, s.id DESC LIMIT 1""", *run, *run, now(), *run, *run, v.id, v.id)
    if not s:
        return None
    if s["ran"]:
        return {**_row(con, None, s), "helper": False, "until": s["until"]}
    e = s["event_id"] and one(con, "SELECT * FROM events WHERE id = ?", s["event_id"])
    title, event = _title_for(con, s, v.id, True)
    return {"session": s["id"], "event": event, "title": title, "helper": True,
            "scanner": bool(e) and logic.crew.kind(con, v, e) is not None, "until": s["until"]}


def bind(con, key: bytes, v: Viewer, code: str, sid: int | None) -> dict:
    """An organizer's scan of the screen's QR. Unpaired: bound to the session picked (or my only one). Already
    paired: its session's controls, never moved to another session (another club's organizer can't take it)."""
    r = one(con, "SELECT * FROM qr_screens WHERE code = ?", str(code or ""))
    if not r or r["session_id"] is None and r["created_at"] < now() - PAIR_TTL:
        raise ApiError("not_found", "pair")  # rotated away: scan the screen again
    if r["session_id"] is not None:
        return _row(con, key, _mine(con, v, r["session_id"], door=True))
    if sid is None:
        mine = sessions(con, key, v)
        live = [x for x in mine if x["ended"] is None]
        live = [x for x in live if not x["crew"]] or live  # an event's team session beside its guests' (crew_open): the guests' is the screen's
        if not mine:
            raise ApiError("forbidden", "screen")
        if len(live) != 1:
            raise ApiError("conflict", "pick")  # none open or several: the app asks which
        sid = live[0]["session"]
    s = _mine(con, v, sid, door=True)
    if not con.execute("UPDATE qr_screens SET session_id = ?, paired_by = ?, created_at = ? WHERE code = ? AND session_id IS NULL", (sid, v.id, now(), r["code"])).rowcount:
        return bind(con, key, v, code, sid)  # another scan bound it first: the session it really got, if mine (or gone: rotated)
    logic.vol.paired(con, s, v)  # the ledger's club: who paired its screen runs this door
    return _row(con, key, s)


def control(con, key: bytes, v: Viewer, sid: int, act: str) -> dict:
    s = one(con, "SELECT * FROM qr_sessions WHERE id = ?", sid)
    door = act in ("start", "show")
    work = act in ("start", "show", "out", "in", "finish")  # the door's work: the volunteers ledger's link hands these over (vol.holds)
    if not (act == "show" and s and logic.crew.qr_helping(con, v, s)):  # a helper only keeps the QR showing (hand, below)
        if not door or not s or _runs(con, v, s) or logic.vol.holds(con, v, s):  # a co-host starts and shows it; finishing and unpairing (for good) stay the host's
            s = _mine(con, v, sid, cohost=door, door=work)
        else:  # a member at the event's door; who showed this code can't check themselves in with it (mark)
            _door(con, v, s["event_id"] and one(con, "SELECT * FROM events WHERE id = ?", s["event_id"]), sid, act == "start")
    if door and s["event_id"] and not _runs(con, v, s):
        con.execute("INSERT OR IGNORE INTO meta (key, value) VALUES (?, '1')", (f"qrshow:{sid}:{v.id}",))
    if act == "start":  # once: a finished session stays finished (reopened, its CSV and tiers would mix two meetings)
        with tx(con):
            s = one(con, "SELECT * FROM qr_sessions WHERE id = ?", sid)
            if not s or s["ended_at"] is not None or _archived(con, s) or _linked_closed(con, s):
                raise ApiError("closed", "qr")
            if con.execute("UPDATE qr_sessions SET started_at = ?, lease_until = ? WHERE id = ? AND started_at IS NULL AND ended_at IS NULL", (now(), now() + LEASE, sid)).rowcount:
                logic.vol.started(con, s, v)  # the ledger's club: who started it runs this door
            if s["event_id"]:  # the guests' QR started by its organizer: the team's session with it (one QR at the door)
                crew_open(con, v, one(con, "SELECT * FROM events WHERE id = ?", s["event_id"]))
    elif act == "show":  # an organizer's phone showing the QR itself (EventQr.svelte polls this): the same lease as a /show screen's
        _lease(con, sid)
    elif act == "finish":
        _finish(con, s, v.id)
    elif act == "unpair":  # every screen of it goes back to its pairing QR
        con.execute("DELETE FROM qr_screens WHERE session_id = ?", (sid,))
    elif act in ("out", "in"):  # the same QR marks leaving now (a running session), or arriving again
        con.execute("UPDATE qr_sessions SET phase = ? WHERE id = ? AND started_at IS NOT NULL AND ended_at IS NULL", (act, sid))
    else:
        raise ApiError("not_found")
    out = _row(con, key, one(con, "SELECT * FROM qr_sessions WHERE id = ?", s["id"]))
    if act == "show":  # who the last counted scan was: the phone at the door sees a guest's own name, not a screenshot of a toast
        # and the team's (_team): its scans of this QR said as the team's, never counted among the guests
        m = one(con, """SELECT m.user_id, m.done_at, m.session_id != ? AS team FROM qr_marks m WHERE m.done_at IS NOT NULL AND (m.session_id = ?
            OR m.session_id = (SELECT id FROM qr_sessions WHERE crew_event_id = ?)) ORDER BY m.done_at DESC LIMIT 1""", sid, sid, s["event_id"])
        out["last"] = m and {"name": logic.short_name(one(con, logic.PERSON + " WHERE u.id = ?", m[0])), "at": m[1], "team": bool(m[2])}
    if act == "show" and not _runs(con, v, s):
        out["title"], out["event"] = _title_for(con, s, v.id, True)
    return out


def _archived(con, s) -> bool:
    return bool(s["org_id"] and one(con, "SELECT 1 FROM orgs WHERE id = ? AND status = 'archived'", s["org_id"]))


def _linked_closed(con, s) -> bool:
    eid = s["event_id"] or s["crew_event_id"]
    return bool(eid and not one(con, "SELECT 1 FROM events WHERE id = ? AND status = 'published' AND hidden_at IS NULL", eid))


def _finish(con, s, by: int | None) -> None:
    """Finish: no new scans; who scanned in time still completes signing in for GRACE (mark, became_student). Every
    mark stays. `by` None: the app itself (sweep)."""
    with tx(con):
        t = now()
        if con.execute("UPDATE qr_sessions SET ended_at = ? WHERE id = ? AND started_at IS NOT NULL AND ended_at IS NULL", (t, s["id"])).rowcount:
            logic.vol.finished(con, s, by, t)  # who ran the door: there to the end; every other open shift waits for an answer
            if s["event_id"]:  # one QR at the door: finishing it finishes the event's team check-in too (its marks stay)
                con.execute("UPDATE qr_sessions SET ended_at = ? WHERE crew_event_id = ? AND started_at IS NOT NULL AND ended_at IS NULL", (t, s["event_id"]))
        con.execute("DELETE FROM qr_helpers WHERE session_id = ? OR session_id IN (SELECT id FROM qr_sessions WHERE crew_event_id = ?)",
                    (s["id"], s["event_id"]))


def cancelled(con, eid: int) -> None:
    """A cancelled/deleted event keeps history, never a door or pending admission after its links disappear."""
    for s in rows(con, "SELECT * FROM qr_sessions WHERE event_id = ? OR crew_event_id = ?", eid, eid):
        _finish(con, s, None)
        con.execute("UPDATE qr_sessions SET ended_at = COALESCE(ended_at, ?) WHERE id = ?", (now(), s["id"]))
        con.execute("DELETE FROM qr_marks WHERE session_id = ? AND done_at IS NULL", (s["id"],))


def sweep(con) -> None:
    """What was left running (still "running" days later) finishes as Finish would: STALE after its Start, and
    after its event's end for an event's own session or its team's. Nightly (daily.stats_day), and as the organizer's list is read."""
    for s in rows(con, f"""SELECT s.* FROM qr_sessions s LEFT JOIN events e ON e.id = COALESCE(s.event_id, s.crew_event_id) WHERE s.started_at < ? AND s.ended_at IS NULL
            AND (e.id IS NULL OR COALESCE(e.ends_at, e.starts_at + {logic.DOOR_LATE}) < ?)""", now() - STALE, now()):
        _finish(con, s, None)


def for_event(con, key: bytes, v: Viewer, eid: int) -> dict:
    """An event's own session (its organizer's "Check-in screen" in the app), made on first use: its title, its club. A
    paid event keeps its tickets at the door, a partner's has no door."""
    with tx(con):  # rights and qrshow together: a demotion cannot skip the self-check-in guard
        e = one(con, "SELECT * FROM events WHERE id = ?", eid)
        if not e or not can(con, v, e["org_id"], "door") and not logic.co_runs(con, v, eid) and v.role != "admin" and not _named(con, v, e):
            raise ApiError("forbidden", "screen")
        if e["status"] != "published" or e["hidden_at"] or e["guest_host"]:
            raise ApiError("closed", "screen")
        x = one(con, "SELECT * FROM qr_sessions WHERE event_id = ?", eid)
        if x and logic.vol.holds(con, v, x):
            return _row(con, key, x)
        runs = v.role == "admin" or can(con, v, e["org_id"], "events") or logic.co_runs(con, v, eid)  # its organizer (_runs)
        if not runs:  # a member at its door
            _door(con, v, e, x and x["id"])
        if not x:
            sid = con.execute("INSERT INTO qr_sessions (title, pin_hash, org_id, event_id, created_at) VALUES (?, ?, ?, ?, ?)",
                              (e["title"], secrets.token_hex(32), e["org_id"], eid, now())).lastrowid
            logic.vol.meet(con, sid, e["org_id"])
            x = one(con, "SELECT * FROM qr_sessions WHERE id = ?", sid)
        if not runs:  # the code goes to this member: mark's "own"
            con.execute("INSERT OR IGNORE INTO meta (key, value) VALUES (?, '1')", (f"qrshow:{x['id']}:{v.id}",))
        if x["started_at"] and not x["ended_at"]:  # its organizer opening the running guests' QR: the team's session too (one QR at the door)
            crew_open(con, v, e)
        return _row(con, key, x)


def handed(con, key: bytes, v: Viewer, token: object) -> dict:
    """The volunteers ledger's hand-over link opened (logic/vol.py take): that session, mine to run."""
    return _row(con, key, one(con, "SELECT * FROM qr_sessions WHERE id = ?", logic.vol.take(con, v, token)))


def grant_all(con, v: Viewer, sid: int, code: object) -> dict:
    """The owner gives a manual award (e.g. "init26") to everyone counted in a session, once each: how many got it and
    the batch that undoes them all at once (logic.undo_batch)."""
    if not logic._owner(con, v):
        raise ApiError("forbidden")
    if code not in logic.GRANTABLE or code in ("bugs", "dmp", *logic.ONE_BY_ONE) or not one(con, "SELECT 1 FROM qr_sessions WHERE id = ?", sid):
        raise ApiError("bad_input")
    n, batch = 0, f"q{sid}_{now()}"
    with tx(con):
        for (uid,) in rows(con, """SELECT m.user_id FROM qr_marks m JOIN students s ON s.user_id = m.user_id WHERE m.session_id = ?
                AND m.done_at IS NOT NULL AND NOT EXISTS (SELECT 1 FROM achievement_grants g WHERE g.user_id = m.user_id AND g.code = ?)""", sid, code):
            logic._grant(con, v.id, uid, str(code), batch)
            n += 1
    return {"granted": n, "batch": batch}


def csv_link(con, key: bytes, v: Viewer, sid: int) -> dict:
    """A link Telegram's downloadFile can open without our headers: signed, for CSV_TTL."""
    _mine(con, v, sid, cohost=False)  # names, mails, phones: the host's
    log_action(con, v.id, "checkin_csv", f"qr:{sid}")  # names, mails, phones: who took the list is on record
    e = now() + CSV_TTL
    return {"url": f"/api/screen/{sid}/csv?e={e}&k={_sig(key, f'csv.{sid}.{e}')}", "name": f"checkin-{sid}.csv"}


def _id_matches(x, student) -> bool:
    return bool(x["student_id"] and x["student_id"] == student["student_id"] and
                roster.expected_name(x["full_name"], student["ms_oid"], student["ms_profile"], student["manual"],
                                     student["first_name"], student["last_name"]))


def export(con, key: bytes, sid: int, e: int, k: str) -> str:
    """Who came (tier, time), who scanned but never signed in, then who of the expected list didn't; a BOM so Excel
    reads the Cyrillic. The list is matched by mail, else by student ID (a personal mail on the sheet)."""
    s = one(con, "SELECT * FROM qr_sessions WHERE id = ?", sid)
    if not s or e < now() or not _same(_sig(key, f"csv.{sid}.{e}"), k):
        raise ApiError("forbidden", "screen")
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["status", "name", "middle_name", "last_name_latin", "first_name_latin", "middle_name_latin", "email", "student_id", "school", "course", "phone", "telegram", "checked_in", "tier", "left", "hours", "by_hand"])
    hm = lambda ts: time.strftime("%H:%M:%S", time.gmtime(ts + 5 * 3600)) if ts else ""  # noqa: E731
    xs = rows(con, "SELECT * FROM qr_expected WHERE session_id = ? ORDER BY full_name", sid)
    by_mail = {x["email"]: x for x in xs}
    by_sid = {}
    for x in xs:
        if x["student_id"]:
            by_sid.setdefault(x["student_id"], []).append(x)
    seen, out_rows = set(), []
    hand = _hand_rows(con, [sid])
    hand_emails = {r["email"] for r in hand}
    markers = {p["id"]: logic.short_name(p) for p in rows(con, logic.PERSON + """ WHERE u.id IN (
        SELECT marked_by FROM qr_marks WHERE session_id = ? UNION SELECT marked_by FROM qr_hand_marks WHERE session_id = ?)""", sid, sid)}
    for r in rows(con, """SELECT m.hand, m.done_at, m.scanned_at, m.left_at, m.marked_by, st.first_name, st.last_name, st.middle_name, st.last_lat, st.first_lat, st.middle_lat, st.email, st.student_id, st.school, st.course,
            st.verified_at, st.ms_oid, st.ms_profile, st.manual, u.tg_first_name, u.tg_last_name, u.tg_username FROM qr_marks m JOIN users u ON u.id = m.user_id
            LEFT JOIN students st ON st.user_id = m.user_id WHERE m.session_id = ?
            ORDER BY m.done_at IS NULL, COALESCE(m.done_at, m.scanned_at)""", sid):
        x = by_mail.get((r["email"] or "").lower()) if r["manual"] == 0 else None
        if not x:
            x = next((x for x in by_sid.get(r["student_id"], ()) if _id_matches(x, r)), None)
        if x and r["done_at"] is None and x["email"] in hand_emails:
            continue  # a pending scan must not hide a confirmed hand mark
        if x:
            seen.add(x["email"])
        # The CSV may repeat mail the organizer supplied, never a club roster or walk-in's private address.
        email = x["email"] if x and not json.loads(x["extra"] or "{}").get("club") else ""
        done = r["done_at"] is not None
        arrival = r["done_at"] if done and r["hand"] else r["scanned_at"]
        name = " ".join(n for n in (r["last_name"], r["first_name"]) if n) or " ".join(n for n in (r["tg_last_name"], r["tg_first_name"]) if n)
        out_rows.append(list(map(_cell, ["scanned, not signed in" if not done else "came" if x else "came (not on the list)",
                    x["full_name"] if x else name, r["middle_name"], r["last_lat"], r["first_lat"], r["middle_lat"], email, r["student_id"], r["school"], r["course"], x and x["phone"],
                    (x and x["tg"]) or r["tg_username"], hm(arrival),
                    ("A" if r["verified_at"] <= s["started_at"] else "B") if done and r["verified_at"] is not None and s["started_at"] is not None else "", hm(r["left_at"]),  # unlinked since: no tier
                    f"{(r['left_at'] - arrival) / 3600:.1f}" if done and r["left_at"] and r["left_at"] > arrival else "",
                    markers.get(r["marked_by"], "")])))
    for r in hand:
        if r["email"] and r["email"] in seen:
            continue
        if r["email"]:
            seen.add(r["email"])
        club = json.loads(r["extra"] or "{}").get("club")
        out_rows.append(list(map(_cell, ["came", r["name"], "", "", "", "", "" if club else r["email"], r["student_id"],
            r["school"], r["course"], r["phone"], r["tg"], hm(r["at"]), "", "", "", markers.get(r["marked_by"], "")])))
    rank = {"came": 0, "came (not on the list)": 1}
    w.writerows(sorted(out_rows, key=lambda row: rank.get(row[0], 2)))  # stable: by time within each
    for x in xs:
        if x["email"] not in seen:
            club = json.loads(x["extra"] or "{}").get("club")  # a club's own roster: the team never sees its mails
            w.writerow(map(_cell, ["absent", x["full_name"], "", "", "", "", "" if club else x["email"], x["student_id"], x["school"], x["course"], x["phone"], x["tg"], "", "", "", "", ""]))
    return "\ufeff" + out.getvalue()


# ------------------------------------------------------------ helpers, let in by a QR
# Whoever fully runs a session shows a rotating QR (hq_<session>_<slot>_<by>_<sig>, signed
# apart from ci_) to someone beside them. That student then shows the session's QR and works the event's scanner as a
# scanner-only door helper (logic/crew.py), until Finish or "remove all"; nothing else of the session is theirs.

def _hands_over(con, v: Viewer, sid: int):
    """Who may let a helper in: the club's President or Vice, as the privacy policy says of door helpers, or the app's admin."""
    s = _mine(con, v, sid, cohost=False)
    if v.role != "admin" and not (s["org_id"] and one(con, "SELECT 1 FROM org_members WHERE org_id = ? AND user_id = ? AND role IN ('president', 'vice')", s["org_id"], v.id)):
        raise ApiError("forbidden", "screen")
    return s


def hand(con, key: bytes, v: Viewer, sid: int) -> dict:
    """The helper's QR, for the sheet showing it: each poll renews its lease."""
    s = _hands_over(con, v, sid)
    live = s["started_at"] is not None and s["ended_at"] is None
    if live:
        con.execute("UPDATE qr_sessions SET help_until = ? WHERE id = ?", (now() + LEASE, sid))
    slot = int(time.time()) // SLOT
    return {**_row(con, key, s), "param": f"hq_{sid}_{slot}_{v.id}_{_sig(key, f"qh.{sid}.{slot}.{v.id}.{s['help_gen']}")}" if live else None,
            "helpers": one(con, "SELECT COUNT(*) FROM qr_helpers WHERE session_id = ?", sid)[0]}


def hands_off(con, key: bytes, v: Viewer, sid: int) -> dict:
    _hands_over(con, v, sid)
    with tx(con):  # help_gen: every code shown so far stops working too, or the one just removed scans it again
        con.execute("UPDATE qr_sessions SET help_gen = help_gen + 1 WHERE id = ?", (sid,))
        n = con.execute("DELETE FROM qr_helpers WHERE session_id = ?", (sid,)).rowcount
        if n:
            log_action(con, v.id, "checkin_helpers_off", f"qr:{sid}", json.dumps({"n": n}))
    return hand(con, key, v, sid)


def helper(con, key: bytes, v: Viewer, p: str, join: bool) -> dict:
    """A scan of the helper's QR: what it's for (the app asks first), or, with join, I'm in. Scanned again: in already."""
    logic.need_student(v)
    try:
        kind, sid, slot, by, sig = str(p).split("_")
        sid, slot, by = int(sid), int(slot), int(by)
    except ValueError:
        raise ApiError("bad_input", "qr") from None
    s = one(con, "SELECT * FROM qr_sessions WHERE id = ?", sid)
    if kind != "hq" or not s or not _same(_sig(key, f"qh.{sid}.{slot}.{by}.{s['help_gen']}"), sig):
        raise ApiError("bad_input", "qr")
    if s["started_at"] is None or s["ended_at"] is not None:
        raise ApiError("closed", "qr")
    if not 0 <= time.time() - slot * SLOT <= HAND_OK + SLOT or (s["help_until"] or 0) + HAND_GRACE < now():
        raise ApiError("bad_input", "qr_old")
    if logic.crew.barred(con, v.id, s):
        raise ApiError("forbidden", "banned")
    runs = _runs(con, v, s)  # an organizer scanning it: theirs already, no row
    if join and not runs:
        with tx(con):
            issuer = one(con, """SELECT u.id, u.role, EXISTS (SELECT 1 FROM students WHERE user_id = u.id AND manual = 0) AS student
                FROM users u WHERE u.id = ? AND banned_at IS NULL""", by)
            if not issuer:
                raise ApiError("forbidden", "screen")
            current = _hands_over(con, Viewer(by, issuer["role"], bool(issuer["student"])), sid)
            if logic.crew.barred(con, v.id, current):
                raise ApiError("forbidden", "banned")
            # re-checked under the lock: a Finish or "remove all" that landed after the checks above wins
            if con.execute("""INSERT OR IGNORE INTO qr_helpers (session_id, user_id, added_by, created_at) SELECT ?, ?, ?, ?
                    WHERE EXISTS (SELECT 1 FROM qr_sessions WHERE id = ? AND ended_at IS NULL AND help_gen = ?)""",
                           (sid, v.id, by, now(), sid, s["help_gen"])).rowcount:
                log_action(con, by, "checkin_helper", f"user:{v.id}", json.dumps({"session": sid}))
    e = s["event_id"] and one(con, "SELECT * FROM events WHERE id = ?", s["event_id"])
    title, event = _title_for(con, s, v.id, True)
    return {"session": sid, "event": event, "title": title, "joined": runs or logic.crew.qr_helping(con, v, s),
            "scanner": bool(e) and logic.crew.kind(con, v, e) is not None}


# ------------------------------------------------------------ the student's scan

def mark(con, key: bytes, v: Viewer, p: str) -> dict:
    try:
        kind, sid, slot, sig = str(p).split("_")
        sid, slot = int(sid), int(slot)
    except ValueError:
        raise ApiError("bad_input", "qr") from None
    if kind != "ci" or not 0 < sid < 2**63:
        raise ApiError("bad_input", "qr")
    phase = next((p for p in ("in", "out") if _same(_sig(key, f"ci.{sid}.{slot}.{p}"), sig)), None)
    if phase is None:
        raise ApiError("bad_input", "qr")
    with tx(con):
        s = one(con, "SELECT * FROM qr_sessions WHERE id = ?", sid)
        if not s:
            raise ApiError("bad_input", "qr")
        if phase != s["phase"]:
            return _switched(con, v, s, phase)
        return _mark(con, v, s, slot)


def _switched(con, v: Viewer, s, phase: str) -> dict:
    """A scan of the other phase's code, e.g. the app retrying an "in" scan after the organizer switched to "out":
    someone already counted for it gets the confirmation again, not "invalid QR". Never marks anything."""
    had = one(con, "SELECT done_at, left_at FROM qr_marks WHERE session_id = ? AND user_id = ?", s["id"], v.id)
    left = phase == "out"
    if not had or not had["left_at" if left else "done_at"]:
        raise ApiError("bad_input", "qr")
    student = bool(one(con, "SELECT 1 FROM students WHERE user_id = ? AND manual = 0", v.id))
    title, event = _title_for(con, s, v.id, student)
    return {"title": title, "done": student, "left": left, "event": event, "again": student and not left,
            **({"team": True} if s["crew_event_id"] else {})}


def _mark(con, v: Viewer, s, slot: int) -> dict:
    uid, sid = v.id, s["id"]
    student = bool(one(con, "SELECT 1 FROM students WHERE user_id = ? AND manual = 0", uid))
    if student != v.student:
        v = replace(v, student=student)
    had = one(con, "SELECT done_at, scanned_at, left_at FROM qr_marks WHERE session_id = ? AND user_id = ?", sid, uid)
    # Give pending scans GRACE seconds to complete after Finish. Check session closure first so a scan
    # of a finished session gets the closure message even if its code has expired.
    if s["started_at"] is None or s["ended_at"] is not None and not (had and s["ended_at"] > now() - GRACE) or _linked_closed(con, s):
        raise ApiError("closed", "qr")
    out = s["phase"] == "out" and s["ended_at"] is None
    # the same scan again after the sign-up (the app repeats it): its age doesn't matter, it was taken in time. Leaving
    # always looks at it: an old link in Telegram's history must not mark someone gone home as leaving at the end
    fresh = 0 <= time.time() - slot * SLOT <= (ROLL_SCAN_OK if s["roll"] else SCAN_OK) + SLOT and (s["lease_until"] is None or s["lease_until"] >= now())
    if (out or not had) and not fresh:
        raise ApiError("bad_input", "qr_old")
    if out and not had and s["event_id"] and (r := _team_left(con, s, uid)):  # came in on its team's list (_team): leaves there
        return r
    if out and not s["meetup"] and not (had and had["done_at"]) and not logic.vol.on_shift(con, s, uid):  # (who runs the ledger's door came by marking others in: their check-out counts)
        # leaving without having come: no mark, or a "leaving" scan alone would count as there (and earn the badge)
        raise ApiError("bad_input", "qr_not_in")
    t = now()
    e = s["event_id"] and one(con, "SELECT * FROM events WHERE id = ?", s["event_id"])
    if e and out and _guests(con, e, sid) and (logic.door_shut(e, t) == "not_open" or logic.door_shut(e, t - GRACE) == "closed"):
        raise ApiError("closed", "qr")  # leaving an event too: within its door's window (GRACE for the crowd leaving at the end)
    if e and not out and one(con, "SELECT 1 FROM meta WHERE key = ?", f"qrshow:{sid}:{uid}") and not _runs(con, v, s):
        raise ApiError("forbidden", "own")
    guest_session = e and not out and _guests(con, e, sid)
    if guest_session:
        if not had and (student or e["door_audience"] == "team") and (r := _team(con, v, e, s, t)):  # the club's own team: its team's list, never a guest
            return r
        if not had and e["door_audience"] == "team" and not e["guest_list"]:
            raise ApiError("closed", "qr")
    title, event = _title_for(con, s, uid, student)
    if e and not out:
        if e["age_check"]:
            raise ApiError("forbidden", "age")
        if guest_session and not had and logic.door_shut(e, t) == "not_open":
            raise ApiError("closed", "not_open", {"at": logic.door_at(e)})
        guests.need_ticket(con, e["id"], uid)
        if student:
            # A delayed sign-in uses the first scan's time, even if the door opened since.
            result = logic.screen_came(con, e["id"], uid, t if fresh else had["scanned_at"], physical=fresh)
            if not result["done"] and not ("already" in result and had and had["done_at"]):
                if had and had["done_at"] is None:
                    con.execute("DELETE FROM qr_marks WHERE session_id = ? AND user_id = ?", (sid, uid))
                return {"title": title, "event": event, "left": False, **result}
            if fresh:
                _attendance(con, s, uid, t)
    con.execute("INSERT OR IGNORE INTO qr_marks (session_id, user_id, scanned_at) VALUES (?, ?, ?)", (sid, uid, t))
    if s["roll"]:
        from . import roll  # imports this module: here, not at the top
        roll.scanned(con, sid, uid)
    if fresh and s["ended_at"] is None:
        _meet_scan(con, s, uid, t, out)
    if out:
        con.execute("UPDATE qr_marks SET left_at = ? WHERE session_id = ? AND user_id = ?", (t, sid, uid))
    # A checkout-only scan is evidence, not an arrival, even when sign-in retries it after Finish.
    # Door runners already have an arrival in the volunteers ledger, without a qr_marks row.
    arrived = not s["meetup"] or had and (had["done_at"] or had["left_at"] is None) or one(con,
        "SELECT 1 FROM qr_meet_scans WHERE session_id = ? AND user_id = ? AND phase = 'in' LIMIT 1", sid, uid)
    if student and (arrived or logic.vol.on_shift(con, s, uid)):
        con.execute("UPDATE qr_marks SET done_at = ? WHERE session_id = ? AND user_id = ? AND done_at IS NULL", (t, sid, uid))
        if fresh:
            con.execute("UPDATE qr_marks SET hand = 0 WHERE session_id = ? AND user_id = ?", (sid, uid))
            logic.vol.on_scan(con, s, uid, t, out)
    # event: the confirmation's cover and the sheet it settles into; again: counted by an earlier scan already
    # team: an event's team session (crew), the app's cue to ask the reports' consent after a first team mark
    # a roll call lists whoever scanned, under their Telegram name until they sign in: nobody is left "waiting"
    return {"title": title, "done": student or bool(s["roll"]), "left": out, "event": event,
            "again": bool(not out and had and (had["done_at"] if student else s["roll"])), **({"team": True} if s["crew_event_id"] else {})}


def _before_day(e, t: int) -> bool:
    """t is before the event's day (Almaty's): the team's session isn't made or counted yet."""
    return e["starts_at"] is None or (t + 5 * 3600) // 86400 < (e["starts_at"] + 5 * 3600) // 86400 and t < logic.door_at(e)


def _team(con, v: Viewer, e, s, t: int, by: int | None = None) -> dict | None:
    """One QR at the door: at a public event (_guests), a member of its own club (org_members now) with
    no guest seat ('going': a paid one, a let-in team_ask, a President's; or a 'hold' offered) scanning the guests' QR is marked in its team's
    session (crew), exactly as a scan of that QR; on the event's day, the door open or not (a team comes early), never
    after its end. Only a team's session already running, made by its organizer opening this QR (crew_open); none (or
    finished), a co-host's or partner's member, someone not signed in yet: None, the guest's way. ponytail: a forwarded photo of the QR marks a member at home within its
    SCAN_OK, as the team's own QR does; a per-person proof (the badge, a geofence) if that gets abused.
    The event's audience (events.door_audience, set in the event screen) decides first: "guests" never routes here;
    "team" routes every scan here, whoever it is (the Talent Show: guests not recorded), someone not signed in yet
    waiting on the team's list (became_student counts them); "both" (NULL) as above."""
    aud = e["door_audience"] or "both"
    if aud == "guests" or e["status"] != "published" or logic.door_shut(e, t) == "closed" or _before_day(e, t):
        return None
    with tx(con):  # who they are, read under the write lock with the mark: a removal or a sign-up landing meanwhile wins
        member = bool(one(con, "SELECT 1 FROM org_members WHERE org_id = ? AND user_id = ?", e["org_id"], v.id))
        if aud == "both" or e["guest_list"]:
            if not member or one(con, "SELECT 1 FROM registrations WHERE event_id = ? AND user_id = ? AND status IN ('going', 'hold')", e["id"], v.id):
                return None  # a seat (or a waitlist offer held): a guest
        if one(con, "SELECT 1 FROM org_bans WHERE org_id = ? AND user_id = ?", e["org_id"], v.id):
            raise ApiError("forbidden", "banned")  # "team": whoever scans, but never someone the club banned
        x = one(con, "SELECT * FROM qr_sessions WHERE crew_event_id = ? AND started_at IS NOT NULL AND ended_at IS NULL", e["id"])
        if not x:
            return None
        had = one(con, "SELECT done_at FROM qr_marks WHERE session_id = ? AND user_id = ?", x[0], v.id)
        con.execute("INSERT OR IGNORE INTO qr_marks (session_id, user_id, scanned_at, marked_by) VALUES (?, ?, ?, ?)", (x[0], v.id, t, by))
        _meet_scan(con, x, v.id, t, False)
        if v.student:  # a badge keeps its marker for the CSV
            con.execute("UPDATE qr_marks SET done_at = COALESCE(done_at, ?), marked_by = COALESCE(marked_by, ?), hand = 0 WHERE session_id = ? AND user_id = ?", (t, by, x[0], v.id))
    title, event = _title_for(con, s, v.id, v.student)
    # team: the club's own only (the app's cue for the reports' consent); a guest at a team-only door is just counted
    return {"title": title, "done": v.student, "left": False, "event": event, "again": bool(had and had["done_at"]), **({"team": True} if member else {})}


def _team_left(con, s, uid: int) -> dict | None:
    """The guests' QR marking leaving, scanned by whom _team marked in: the leaving goes on that team mark, within the
    guests' leaving window (mark's)."""
    t = now()
    e = one(con, "SELECT * FROM events WHERE id = ?", s["event_id"])
    if e and _guests(con, e, s["id"]) and (logic.door_shut(e, t) == "not_open" or logic.door_shut(e, t - GRACE) == "closed"):
        raise ApiError("closed", "qr")
    with tx(con):
        x = one(con, """SELECT x.* FROM qr_sessions x JOIN qr_marks m ON m.session_id = x.id AND m.user_id = ? AND m.done_at IS NOT NULL
            WHERE x.crew_event_id = ? AND x.ended_at IS NULL""", uid, s["event_id"])
        if not x:
            return None
        con.execute("UPDATE qr_marks SET left_at = ?, hand = 0 WHERE session_id = ? AND user_id = ?", (t, x[0], uid))
        _meet_scan(con, x, uid, t, True)
    title, event = _title_for(con, s, uid, True)
    return {"title": title, "done": True, "left": True, "event": event, "team": True}


def crew_open(con, v: Viewer, e, *, retrospective: bool = False) -> None:
    """The team's session of a public event made and started as its own organizer opens the guests' QR on the event's
    day (for_event; _team routes the club's own scans there): the whole club expected as of now, under that organizer,
    outside the club caps (one per event, never more)."""
    t = now()
    if not (v.role == "admin" or can(con, v, e["org_id"], "events")) or not _guests(con, e, None) or e["status"] != "published" or e["hidden_at"] or e["door_audience"] == "guests" \
            or _before_day(e, t) \
            or not one(con, "SELECT 1 FROM orgs WHERE id = ? AND status = 'active'", e["org_id"]):  # Almaty's day
        return
    past = logic.door_shut(e, t) == "closed"
    if past and not retrospective:
        return
    with tx(con):
        x = one(con, "SELECT id FROM qr_sessions WHERE crew_event_id = ?", e["id"])
        sid = x and x[0]
        if not sid:
            sid = new(con, e["title"][:64] + " · team", _people(con, e["org_id"]), e["org_id"], e["id"])
            con.execute("UPDATE qr_sessions SET meetup = 1 WHERE id = ?", (sid,))
            log_action(con, v.id, "checkin_new", f"qr:{sid}", json.dumps({"org": e["org_id"], "who": "club", "event": e["id"]}))
            if past:
                con.execute("UPDATE qr_sessions SET ended_at = ? WHERE id = ?", (t, sid))
        if not past:
            con.execute("UPDATE qr_sessions SET started_at = ?, lease_until = ? WHERE id = ? AND started_at IS NULL AND ended_at IS NULL", (t, t + LEASE, sid))


def badge(con, v: Viewer, sid: int, raw: object) -> dict:
    """Marked by hand: whoever runs the session scans the badge QR of a student whose own scanner fails (the profile's
    u_<id>_<code>, as the event door reads it: organizing._walk_in). Counted exactly as a scan of the screen's QR, once,
    while the session runs; the badge is the proof (no names typed)."""
    with tx(con):
        s = _mine(con, v, sid, door=True)
        if s["started_at"] is None or s["ended_at"] is not None or _archived(con, s) or _linked_closed(con, s):
            raise ApiError("closed", "qr")
        if s["phase"] == "out":  # the QR marks leaving now: a hand mark would count an arrival at the end
            raise ApiError("closed", "qr_out")
        m = logic.PROFILE_QR.search(str(raw or ""))
        uid = m and int(m[1])
        if not m or uid == v.id or not one(con, "SELECT 1 FROM users u JOIN students st ON st.user_id = u.id AND st.manual = 0 WHERE u.id = ? AND u.qr_code = ? AND u.banned_at IS NULL", uid, m[2]):
            raise ApiError("not_found", "badge")  # a wrong, foreign, stale (rotated) or own badge
        t = now()
        e = s["event_id"] and one(con, "SELECT * FROM events WHERE id = ?", s["event_id"])
        if e and _guests(con, e, sid) and not one(con, "SELECT 1 FROM qr_marks WHERE session_id = ? AND user_id = ?", sid, uid):
            if r := _team(con, Viewer(uid, "user", True), e, s, t, v.id):
                if r["again"]:
                    raise ApiError("conflict", "already")
                log_action(con, v.id, "checkin_badge", f"user:{uid}", json.dumps({"session": sid, "team": True}))
                return {"person": logic.short_name(one(con, logic.PERSON + " WHERE u.id = ?", uid)), "done": True}
            if e["door_audience"] == "team" and not e["guest_list"]:
                raise ApiError("closed", "qr")
        if s["event_id"]:
            guests.need_ticket(con, s["event_id"], uid)
            result = logic.screen_came(con, s["event_id"], uid, t)
            if "already" in result or result.get("flagged"):
                raise ApiError("conflict", "already" if "already" in result else "flagged")
            if not result["done"]:
                return {"done": False, "person": logic.short_name(one(con, logic.PERSON + " WHERE u.id = ?", uid))}
        con.execute("INSERT OR IGNORE INTO qr_marks (session_id, user_id, scanned_at, marked_by) VALUES (?, ?, ?, ?)", (sid, uid, t, v.id))
        if not con.execute("UPDATE qr_marks SET done_at = ?, marked_by = COALESCE(marked_by, ?) WHERE session_id = ? AND user_id = ? AND done_at IS NULL", (t, v.id, sid, uid)).rowcount:
            raise ApiError("conflict", "already")  # counted already (rolls the row above back: none was made)
        _meet_scan(con, s, uid, t, False)
        if s["event_id"]:
            _attendance(con, s, uid, t)
        logic.vol.on_scan(con, s, uid, t, False)
        log_action(con, v.id, "checkin_badge", f"user:{uid}", json.dumps({"session": sid}))
    return {"person": logic.short_name(one(con, logic.PERSON + " WHERE u.id = ?", uid)), "done": True}


def _title_for(con, s, uid: int, student: bool) -> tuple[str, int | None]:
    """Only the club is named when the event is outside the scanning student's audience."""
    e = s["event_id"] and one(con, "SELECT * FROM events WHERE id = ?", s["event_id"])
    if e and not logic._visible(con, Viewer(uid, "user", student), e):
        return one(con, "SELECT name FROM orgs WHERE id = ?", e["org_id"])[0], None
    return s["title"], s["event_id"] or None


def _attendance(con, s, uid: int, t: int) -> None:
    """A DMP office event's scan is that day's Attendance award; the batch (one session, one Almaty day) undoes it."""
    e = logic.profiles.DMP_ON and one(con, "SELECT e.created_by FROM events e JOIN orgs o ON o.id = e.org_id WHERE e.id = ? AND o.slug = 'dmp'", s["event_id"])
    if e:
        try:
            logic._grant(con, e[0], uid, "dmp", f"q{s['id']}_{(t + 5 * 3600) // 86400}", log=False)
        except ApiError as x:
            if x.code != "conflict":  # already got one today
                raise


def became_student(con, uid: int) -> None:
    """Just signed up: the scans waiting for it count now (sessions open or finished under GRACE ago)."""
    t = now()
    with tx(con):
        due = rows(con, """SELECT s.id, s.event_id, s.crew_event_id, m.scanned_at FROM qr_marks m JOIN qr_sessions s ON s.id = m.session_id
            LEFT JOIN events e ON e.id = s.event_id LEFT JOIN registrations r ON r.event_id = e.id AND r.user_id = m.user_id AND r.status = 'going'
            WHERE m.user_id = ? AND m.done_at IS NULL AND (s.ended_at IS NULL OR s.ended_at > ?)
            AND (s.meetup = 0 OR m.left_at IS NULL OR EXISTS (SELECT 1 FROM qr_meet_scans sc
                WHERE sc.session_id = s.id AND sc.user_id = m.user_id AND sc.phase = 'in'))
            AND (e.guest_list IS NOT 1 OR r.id IS NOT NULL)""", uid, t - GRACE)
        for r in due:
            if _linked_closed(con, r):
                con.execute("DELETE FROM qr_marks WHERE session_id = ? AND user_id = ?", (r["id"], uid))
                continue
            if r["event_id"]:
                # Admission is judged at the time of the scan, even if sign-in took longer.
                if not logic.screen_came(con, r["event_id"], uid, r["scanned_at"], physical=False)["done"]:
                    con.execute("DELETE FROM qr_marks WHERE session_id = ? AND user_id = ?", (r["id"], uid))
                    continue
                _attendance(con, r, uid, r["scanned_at"])
            con.execute("UPDATE qr_marks SET done_at = ? WHERE session_id = ? AND user_id = ?", (t, r["id"], uid))


def prefill(con, email: str | None, ms: dict | None = None) -> dict | None:
    """The student ID an organizers' list has for this KBTU mail (open sessions only), else the freshmen list's
    (admin prefill-import) when its name is the Microsoft account's (`ms`: account.prefill_mine). Never an ID another
    student holds: a typo in a list would hand it over."""
    if not email:
        return None
    free = "NOT EXISTS (SELECT 1 FROM students t WHERE t.student_id = x.student_id)"
    e = email.strip().lower()
    r = one(con, f"""SELECT x.student_id FROM qr_expected x JOIN qr_sessions s ON s.id = x.session_id
        WHERE x.email = ? AND x.student_id IS NOT NULL AND s.ended_at IS NULL AND {free} ORDER BY s.id DESC""", e)
    if r:
        return {"studentId": r[0]}
    r = one(con, f"SELECT x.* FROM prefill x WHERE x.email = ? AND {free}", e)
    return {"studentId": r["student_id"]} if r and ms and logic.account.prefill_mine(r, ms.get("first"), ms.get("last")) else None


# ------------------------------------------------------------ the Mark screen: the team's list, by department, marked by hand
# (a club's whole roster, e.g. the Senate's ~104 by department, came / not came, many
# with no account yet). The list is read live: the club's members now (a department tag, else any tag), its roster rows
# still waiting for their student (roster_pending, the sheet's dept), and whom an admin added to the team session's
# expected list (`admin checkin expect`). Each row can be marked by hand, a row with no account too (qr_hand_marks);
# a hand mark is flagged as one, never proof. Who sees and marks: the event's organizers and a door helper a President
# or Vice gave the list to (crew kind "door"), until the midnight ending the day after the event's end (lists fixed after the door).

def _until(e) -> int:
    """Almaty's midnight at the end of the day after the event's end: hand marks close then (owner, Nov 19: a meeting
    over, everyone gone home, the Vice marks who came the next day)."""
    if e["starts_at"] is None or e["status"] != "published" or e["hidden_at"]:
        return 0
    end = logic.end_of(e)
    return ((end + 5 * 3600) // 86400 + 2) * 86400 - 5 * 3600


def _lists(con, v: Viewer, eid: int):
    """The event, if its team's list is mine to see: who runs its events (or the app's admin), or a "door" helper (crew.py,
    short names). Raises forbidden; returns (event, full names?)."""
    e = one(con, "SELECT * FROM events WHERE id = ?", eid)
    if not e:
        raise ApiError("not_found")
    if v.role == "admin" or can(con, v, e["org_id"], "events"):
        return e, True
    if logic.crew.kind(con, v, e) == "door":
        return e, False
    raise ApiError("forbidden", "screen")


def _short(name: str) -> str:
    """A sheet's "Last First Middle" as the door's short name ("First L")."""
    w = name.split()
    return f"{w[1]} {w[0][:1]}" if len(w) > 1 else name


def _marks_at(con, e):
    """Where the team's marks live: its crew session; at a door that isn't the guests' (a meeting, members-only, a
    partner's: crew_open makes no crew there) the event's own session, where its members scan. Not the volunteers
    ledger's (its door counts hours: its own)."""
    s = one(con, "SELECT * FROM qr_sessions WHERE crew_event_id = ?", e["id"])
    if s or _guests(con, e, None) or e["org_id"] == logic.vol.org_id(con):
        return s
    return one(con, "SELECT * FROM qr_sessions WHERE event_id = ?", e["id"])


def team(con, v: Viewer, eid: int) -> dict:
    """The team's list: rows {key, name, group, at (came), manual (by hand), app (has an account)}, then who came not on it."""
    e, full = _lists(con, v, eid)
    s = _marks_at(con, e)
    sid = s["id"] if s else 0
    hand = {r["who"]: r["at"] for r in rows(con, "SELECT who, at FROM qr_hand_marks WHERE session_id = ?", sid)}
    named = lambda p: " ".join(n for n in (p["last_name"], p["first_name"]) if n) if full and p["first_name"] else logic.short_name(p)  # noqa: E731
    base = f"SELECT {logic.PERSON_COLS}, u.tg_username, s.email, s.student_id, s.ms_oid, s.ms_profile, s.manual, m.done_at, m.marked_by, m.hand"
    members = rows(con, base + """, (SELECT g.name FROM member_tags mt JOIN org_tags g ON g.id = mt.tag_id WHERE mt.user_id = u.id AND g.org_id = om.org_id
        ORDER BY g.department DESC, g.id LIMIT 1) AS grp FROM org_members om JOIN users u ON u.id = om.user_id LEFT JOIN students s ON s.user_id = u.id
        LEFT JOIN qr_marks m ON m.session_id = ? AND m.user_id = u.id WHERE om.org_id = ?""", sid, e["org_id"])
    mails0, ids = {(p["email"] or "").lower() for p in members} - {""}, {p["id"] for p in members}
    out = [{"key": f"u{p['id']}", "name": named(p), "group": p["grp"], "at": p["done_at"], "manual": bool(p["done_at"] and p["hand"]), "app": True} for p in members]
    # a roster row whose person is listed above already (a claim waiting, a name that didn't match): once, as the member
    tgs = {(p["tg_username"] or "").lower() for p in members} - {""}
    out += [{"key": f"r{r['door_key']}", "name": (r["full_name"] or "?") if full else _short(r["full_name"] or "?"), "group": r["dept"],
             "at": hand.get(f"r{r['door_key']}"), "manual": f"r{r['door_key']}" in hand, "app": False}
            for r in rows(con, "SELECT door_key, full_name, dept, email, tg, claimed_by FROM roster_pending WHERE org_id = ?", e["org_id"])
            if not (r["email"] and r["email"] in mails0 or r["tg"] and r["tg"] in tgs or r["claimed_by"] in ids)]
    # an admin's additions (not the club's own frozen rows: the members above are read live), matched as the CSV does
    mails = {(p["email"] or "").lower() for p in members if p["manual"] == 0}
    by_sid = {p["student_id"]: p for p in members if p["student_id"]}
    xs = [x for x in rows(con, "SELECT email, full_name, student_id, door_key FROM qr_expected WHERE session_id = ? AND extra NOT LIKE '%\"club\"%'", sid)
          if x["email"] not in mails and not (x["student_id"] in by_sid and _id_matches(x, by_sid[x["student_id"]]))]
    scans = rows(con, base + """ FROM qr_marks m JOIN users u ON u.id = m.user_id LEFT JOIN students s ON s.user_id = u.id
        WHERE m.session_id = ? AND m.done_at IS NOT NULL AND u.id NOT IN (SELECT user_id FROM org_members WHERE org_id = ?) ORDER BY m.done_at""", sid, e["org_id"])
    scanned_mail = {p["email"].lower(): p for p in scans if p["manual"] == 0 and p["email"]}
    scanned_id = {p["student_id"]: p for p in scans if p["student_id"]}
    used = set()
    for x in xs:
        p = scanned_mail.get(x["email"])
        if not p and x["student_id"] in scanned_id and _id_matches(x, scanned_id[x["student_id"]]):
            p = scanned_id[x["student_id"]]
        if p:
            used.add(p["id"])
        k = f"x{x['door_key']}"
        out.append({"key": k, "name": x["full_name"] if full else _short(x["full_name"]), "group": None, "at": hand.get(k) or (p and p["done_at"]),
                    "manual": k in hand, "app": bool(p)})
    out.sort(key=lambda r: (r["group"] is None, (r["group"] or "").lower(), r["name"].lower()))
    return {"session": sid or None, "audience": e["door_audience"] or "both", "rows": out,
            "other": [{"name": named(p), "at": p["done_at"]} for p in scans if p["id"] not in used], "open": now() < _until(e)}


_KEY = re.compile(r"(u)(0|[1-9][0-9]{0,17})|[rx]([0-9a-f]{32})", re.ASCII)


def team_mark(con, v: Viewer, eid: int, key: object, on: bool = True) -> dict:
    """Mark a row of the team's list by hand (on), or take a hand mark back: only a hand one (a scan or a badge stays:
    they prove it), and a door helper only their own. The key must be a row the list shows now (team())."""
    m = _KEY.fullmatch(key) if isinstance(key, str) else None
    if not m:
        raise ApiError("bad_input")
    with tx(con):
        e, _ = _lists(con, v, eid)
        k = m[0]
        if now() >= _until(e):
            raise ApiError("closed", "qr")
        s = _marks_at(con, e)
        runs = v.role == "admin" or can(con, v, e["org_id"], "events")
        if not s and on and runs:
            if _guests(con, e, None):
                crew_open(con, v, e, retrospective=True)
            elif not e["guest_host"] and e["org_id"] != logic.vol.org_id(con) \
                    and not _before_day(e, now()):
                for_event(con, None, v, eid)  # a meeting's: its own session, as Show QR makes it (crew_open's day)
            s = _marks_at(con, e)
        if not s or now() >= _until(e):
            raise ApiError("closed", "qr")
        if k not in {r["key"] for r in team(con, v, eid)["rows"]}:
            raise ApiError("not_found")  # another club's, a hidden expected row, a roster row listed as its member
        mine = "" if runs else f" AND marked_by = {int(v.id)}"
        t = now()
        if m[1] == "u":
            uid = int(m[2])
            if uid == v.id and not runs:
                raise ApiError("forbidden", "own")
            if on:  # hand 1: the row is the hand mark's; 2: a scan waiting for its sign-up, completed by hand (undo leaves the scan)
                con.execute("INSERT OR IGNORE INTO qr_marks (session_id, user_id, scanned_at, marked_by, hand) VALUES (?, ?, ?, ?, 0)", (s["id"], uid, t, v.id))
                con.execute("""UPDATE qr_marks SET done_at = ?, marked_by = COALESCE(marked_by, ?), hand = CASE WHEN scanned_at = ? AND marked_by IS ? THEN 1 ELSE 2 END
                    WHERE session_id = ? AND user_id = ? AND done_at IS NULL""", (t, v.id, t, v.id, s["id"], uid))
            else:
                con.execute(f"DELETE FROM qr_marks WHERE session_id = ? AND user_id = ? AND hand = 1{mine}", (s["id"], uid))
                con.execute(f"UPDATE qr_marks SET done_at = NULL, hand = 0, marked_by = NULL WHERE session_id = ? AND user_id = ? AND hand = 2{mine}", (s["id"], uid))
        elif on:
            con.execute("INSERT OR IGNORE INTO qr_hand_marks (session_id, who, marked_by, at) VALUES (?, ?, ?, ?)", (s["id"], k, v.id, t))
        else:
            con.execute(f"DELETE FROM qr_hand_marks WHERE session_id = ? AND who = ?{mine}", (s["id"], k))
        log_action(con, v.id, "checkin_hand" if on else "checkin_unhand", f"qr:{s['id']}", json.dumps({"who": k if k[0] == "u" else k[0]}))
    return team(con, v, eid)


def set_audience(con, v: Viewer, eid: int, aud: object) -> dict:
    """Whom the event's door records (the event screen): its organizers, before or during the event."""
    if aud not in ("guests", "team", "both"):
        raise ApiError("bad_input")
    e = logic.organizing._staff_event(con, v, eid, "events")
    con.execute("UPDATE events SET door_audience = ?, updated_at = ? WHERE id = ?", (aud, now(), e["id"]))
    log_action(con, v.id, "door_audience", f"event:{eid}", json.dumps({"to": aud}))
    return {"audience": aud}
