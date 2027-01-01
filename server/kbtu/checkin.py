"""Check-in sessions by a rotating QR (instead of marking the volunteers' meetings by hand in a 220-row sheet), shown on
the organizer's phone; the roll call (roll.py) runs on these. Start: a QR rotating every 10 s
(t.me/KBTUappBot?startapp=ci_<session>_<slot>_<sig>). A scan posts at once, signed in or not, and waits as "pending";
it counts once that person is a KBTU student (signed in now or before), until Finish. Tier A: a student before Start,
B: became one during it (a forwarded sign-in link could do that for someone absent: the CSV says which).
The session's expected list (the organizers' sheet, never in the repo) prefills the student ID at sign-up by KBTU mail.
A session is made by `admin checkin new`, with the club whose organizers run it, or by those organizers in Studio (club_new).
The old door check-ins (an event's own guest QR, its team's session, the team list by hand) are gone: their sessions
stay readable and take nothing new (_legacy)."""
from __future__ import annotations

import csv
import hashlib
import hmac
import io
import json
import secrets
import time

from . import logic, roster
from .logic import ApiError, Viewer, can, log_action, now, one, rows, tx
from .texts import _cell

SLOT = 10           # the QR on the screen changes this often (s)
SCAN_OK = 90        # a scan is taken this long after its QR was shown: 5 min lets a photo relay too long, 60 s is tight for
                    # a cold Telegram start on crowded wifi
ROLL_SCAN_OK = 150  # ... at a roll call (roll.py) only: 90 s lost cold Telegram starts on mobile data; ticket doors and
                    # volunteer hours keep the tighter window
GRACE = 30 * 60     # after Finish, someone who scanned in time may still finish signing in this long
CSV_TTL = 300       # the CSV link the app hands Telegram's download works this long
LEASE = logic.profiles.QR_LEASE  # each poll of a phone showing the QR renews this: nothing showing it, its code stops this soon after
ROLL_LEASE = 60     # ... a roll call's (its organizer's phone off campus): 15 s died with every blip of mobile data; a locked
                    # phone still stops within the minute
NO_EVENT_LIVE = 86400  # a running session without an event leaves the capsule this long after its Start
STALE = 12 * 3600   # a session left running this long after its Start (its event over too) finishes by itself (sweep)
MEET_SCANS = 20     # a person's scans a meetup keeps: repeats are evidence, a script replaying one fresh QR is not


def _sig(key: bytes, msg: str) -> str:
    return hmac.new(key, msg.encode(), hashlib.sha256).hexdigest()[:16]


def _same(sig: str, given: object) -> bool:
    """compare_digest on bytes: a non-ASCII str would raise TypeError (a 500)"""
    return hmac.compare_digest(sig.encode(), str(given or "").encode("utf-8", "replace"))  # replace: a lone surrogate in JSON


def new(con, title: str, people: list[dict], org_id: int | None = None) -> int:
    """A session with its expected people, run by the club's organizers (none: the admin only)."""
    with tx(con):
        # pin_hash: unused; the column is NOT NULL UNIQUE, so a random one
        sid = con.execute("INSERT INTO qr_sessions (title, pin_hash, org_id, created_at) VALUES (?, ?, ?, ?)",
                          (title, secrets.token_hex(32), org_id, now())).lastrowid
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


def _club(con, v: Viewer, org_id: int, name: str, who: object, t: int) -> int:
    """club_new's session: its expected list, the caps, the log; its id."""
    tag = who if isinstance(who, int) and not isinstance(who, bool) else None
    with tx(con):  # counted under the write lock: two taps at once can't both pass the caps
        _starts(con, v, org_id)  # the right re-checked under the lock: a role removed a moment ago can't still start one
        dept = tag and one(con, "SELECT name FROM org_tags WHERE id = ? AND org_id = ? AND department = 1", tag, org_id)
        if who not in ("club", "all") and not dept:
            raise ApiError("bad_input")
        people = [] if who == "all" else _people(con, org_id, tag)
        c = one(con, "SELECT COUNT(*) FILTER (WHERE ended_at IS NULL), COUNT(*) FROM qr_sessions WHERE org_id = ? AND event_id IS NULL AND crew_event_id IS NULL AND created_at > ?",
                org_id, t - 86400)
        if c[0] >= CLUB_OPEN or c[1] >= CLUB_DAY:
            raise ApiError("rate_limited", "screens")
        sid = new(con, name, people, org_id)
        con.execute("UPDATE qr_sessions SET meetup = 1, department_id = ?, department_name = ? WHERE id = ?", (tag, dept[0] if dept else None, sid))
        log_action(con, v.id, "checkin_new", f"qr:{sid}", json.dumps({"org": org_id, "who": who}))
    return sid


def _people(con, org_id: int, tag: int | None = None) -> list[dict]:
    """The club's own people (one tag's), as its team list names them; flagged so the CSV leaves their mail out (the team never sees it)."""
    return [{"email": r["email"], "name": f"{r['last_name']} {r['first_name']}".strip(), "extra": {"club": 1}}
        for r in rows(con, f"""SELECT s.email, s.first_name, s.last_name FROM org_members m JOIN students s ON s.user_id = m.user_id
            WHERE m.org_id = ? AND s.email IS NOT NULL {"AND m.user_id IN (SELECT user_id FROM member_tags WHERE tag_id = ?)" if tag else ""}""",
                      org_id, *([tag] if tag else []))]


def _lease(con, sid: int) -> None:
    con.execute("UPDATE qr_sessions SET lease_until = ? + CASE roll WHEN 1 THEN ? ELSE ? END WHERE id = ? AND started_at IS NOT NULL AND ended_at IS NULL",
                (now(), ROLL_LEASE, LEASE, sid))


def _state(con, key: bytes | None, s, counts: dict | None = None) -> dict:
    sid = s["id"]
    running = s["started_at"] is not None and s["ended_at"] is None
    slot = int(time.time()) // SLOT
    c = counts if counts is not None else _counts(con, [sid], projector=True)[sid]
    return {"session": sid, "event": s["event_id"], "title": s["title"], "started": s["started_at"], "ended": s["ended_at"],
            "done": c["done"], "pending": c["pending"], "phase": s["phase"], "departed": c["departed"], "expected": c["expected"],
            "param": f"ci_{sid}_{slot}_{_sig(key, f"ci.{sid}.{slot}.{s['phase']}")}" if running and key and not _legacy(s) else None,
            "next": SLOT - int(time.time()) % SLOT, "created": s["created_at"], "ttl": ROLL_LEASE if s["roll"] else LEASE}


def _runs(con, v: Viewer, s, cohost: bool = True) -> bool:
    """A session's organizers: the admin, or who runs events in its club (an admin-made session without a club: the admin);
    an event's session, its co-host's event team too, except for the CSV."""
    return v.role == "admin" or bool(s["org_id"] and can(con, v, s["org_id"], "events")) \
        or bool(cohost and s["event_id"] and logic.co_runs(con, v, s["event_id"]))


def _doors(con, v: Viewer, s) -> bool:
    """Who works this session's door: its organizers, or whom the volunteers ledger's link handed it to (logic/vol_door.py
    holds): Start, the QR, leaving, Finish. The CSV stays _runs'."""
    return _runs(con, v, s) or logic.vol.holds(con, v, s)


def _mine(con, v: Viewer, sid: int, cohost: bool = True, door: bool = False):
    s = one(con, "SELECT * FROM qr_sessions WHERE id = ?", sid)
    if not s or not (_runs(con, v, s, cohost) or door and logic.vol.holds(con, v, s)):
        raise ApiError("forbidden", "screen")
    return s


def _row(con, key: bytes | None, s, counts: dict | None = None) -> dict:
    c = counts if counts is not None else _counts(con, [s["id"]])[s["id"]]
    # vol: the volunteers ledger's session (its door: GET /api/vol/meets/<id>/door)
    return {**_state(con, key, s, c), "org": s["org_id"], "meetup": bool(s["meetup"]), "department": s["department_name"], "roll": bool(s["roll"]),
            **{k: c[k] for k in ("vol", "came")}}


# Read marked emails once across the selected sessions. IDs use the unique student ID index.
_SCAN_CAME = """((x.session_id, x.email) IN (
    SELECT m.session_id, lower(st.email) FROM qr_marks m JOIN students st ON st.user_id = m.user_id
    WHERE m.session_id IN (SELECT id FROM selected) AND m.done_at IS NOT NULL AND st.manual = 0 AND st.email IS NOT NULL
) OR EXISTS (
    SELECT 1 FROM students st JOIN qr_marks m ON m.user_id = st.user_id AND m.session_id = x.session_id
    WHERE st.student_id = x.student_id AND m.done_at IS NOT NULL AND st.manual = 0
        AND expected_name(x.full_name, st.ms_oid, st.ms_profile, st.manual, st.first_name, st.last_name)
) OR (x.session_id, x.door_key) IN (  -- a roll call's row: the scan on it, whatever the row holds of them
    SELECT m.session_id, m.list_key FROM qr_marks m WHERE m.session_id IN (SELECT id FROM selected) AND m.done_at IS NOT NULL AND m.list_key IS NOT NULL
))"""


_CAME = f"({_SCAN_CAME} OR (x.session_id, x.door_key) IN (SELECT m.session_id, m.list_key FROM qr_marks m WHERE m.session_id IN (SELECT id FROM selected) AND m.list_key IS NOT NULL) OR EXISTS (SELECT 1 FROM qr_hand_marks h WHERE h.session_id = x.session_id AND h.who = 'x' || x.door_key))"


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
    out = {sid: dict(done=0, pending=0, departed=0, expected=0, vol=False, came=0) for sid in ids}
    if not ids:
        return out
    qs = logic._qs(ids)
    # a leave-only scan at a meetup (_mark) leaves done_at NULL: neither still joining nor a departure of an arrival;
    # nor is a student an event's roll call refused (roll.settle). On a row of a roll call's list: they are in, a guest
    # with no KBTU account too (no done_at: that is a student's); a row marked by hand as well is counted there (_hand_rows)
    for r in rows(con, f"""SELECT session_id, COUNT(*) FILTER (WHERE done_at IS NOT NULL OR list_key IS NOT NULL AND NOT EXISTS (
                SELECT 1 FROM qr_hand_marks h WHERE h.session_id = qr_marks.session_id AND h.who = 'x' || qr_marks.list_key)) AS done,
            COUNT(*) FILTER (WHERE done_at IS NULL AND list_key IS NULL AND left_at IS NULL AND NOT EXISTS (
                SELECT 1 FROM students st WHERE st.user_id = qr_marks.user_id AND st.manual = 0)) AS pending,
            COUNT(*) FILTER (WHERE left_at IS NOT NULL AND (done_at IS NOT NULL OR list_key IS NOT NULL)) AS departed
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
    for (sid,) in rows(con, f"SELECT session_id FROM vol_meets WHERE session_id IN ({qs})", *ids):
        out[sid]["vol"] = True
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


def _meet_scan(con, s, uid: int, t: int, out: bool) -> None:
    """Each valid scan of a meetup stays, even a repeat or a departure without an arrival (mark and became_student read
    them: a leave-only scan is no arrival). Attendance remains one row."""
    if not s["meetup"] or one(con, "SELECT COUNT(*) FROM qr_meet_scans WHERE session_id = ? AND user_id = ?", s["id"], uid)[0] >= MEET_SCANS:
        return  # a fresh QR is replayable for SCAN_OK: without a cap one account could fill the table
    con.execute("INSERT INTO qr_meet_scans (session_id, user_id, scanned_at, phase) VALUES (?, ?, ?, ?)", (s["id"], uid, t, "out" if out else "in"))


def sessions(con, key: bytes, v: Viewer) -> list[dict]:
    """The sessions I run: open ones (newest first), then those finished in the last day (the sheet folds them)."""
    sweep(con)
    run = [o for o, r in logic._rights(con, v).items() if "events" in r]  # my rights read once, not a query per session
    # and the events we co-host (cohosts.py), and a door of the volunteers ledger handed to me (checked row by row: holds)
    mine = "" if v.role == "admin" else f"""AND (org_id IN ({logic._qs(run)}) OR event_id IN (SELECT x.event_id FROM event_cohosts x
        JOIN orgs o ON o.id = x.org_id WHERE x.status = 'accepted' AND o.status = 'active' AND x.org_id IN ({logic._qs(run)}))
        OR id IN (SELECT session_id FROM vol_hands WHERE user_id = ? AND revoked_at IS NULL))"""
    found = [s for s in rows(con, f"SELECT * FROM qr_sessions WHERE event_id IS NULL AND crew_event_id IS NULL AND (ended_at IS NULL OR ended_at > ?) {mine} ORDER BY ended_at IS NOT NULL, id DESC",
                                              now() - 86400, *([] if v.role == "admin" else [*run * 2, v.id]))
             if v.role == "admin" or s["org_id"] in run or _doors(con, v, s)]
    counts = _counts(con, [s["id"] for s in found])  # read once for all rows, never session by session
    return [_row(con, key, s, counts[s["id"]]) for s in found]


def running(con, v: Viewer) -> dict | None:
    """The check-in the capsule shows (/api/me, read once): the newest running one I run in my clubs.
    Not every club's for the app's admin: that's Admin. Gone when it's finished or its event is over (`until`)."""
    if not v.student:
        return None
    run = [o for o, r in logic._rights(con, v).items() if "events" in r]
    end = f"COALESCE(e.ends_at, e.starts_at + {logic.DOOR_LATE}, s.started_at + {NO_EVENT_LIVE})"
    # my clubs only, never _runs: its admin exception would turn an admin who helps into an organizer (one interface for everyone)
    ran = f"""(s.org_id IN ({logic._qs(run)}) OR s.event_id IN (SELECT x.event_id FROM event_cohosts x JOIN orgs o ON o.id = x.org_id
        WHERE x.status = 'accepted' AND o.status = 'active' AND x.org_id IN ({logic._qs(run)})))"""
    s = one(con, f"""SELECT s.*, {end} AS until FROM qr_sessions s LEFT JOIN events e ON e.id = s.event_id
        WHERE s.started_at IS NOT NULL AND s.ended_at IS NULL AND {_CURRENT} AND {end} > ?
        AND {ran} ORDER BY s.id DESC LIMIT 1""", now(), *run, *run)
    return s and {**_row(con, None, s), "until": s["until"]}


def _legacy(s) -> bool:
    """An event's own guest QR or its team's session: the old door check-ins (the roll call, roll.py, replaced them).
    Their marks stay readable; they take no Start and no scan."""
    return bool(s["event_id"] or s["crew_event_id"])


_CURRENT = "s.event_id IS NULL AND s.crew_event_id IS NULL"  # _legacy's opposite over a qr_sessions row `s`


def control(con, key: bytes, v: Viewer, sid: int, act: str) -> dict:
    with tx(con):
        work = act in ("start", "show", "out", "in", "finish")  # the door's work: the volunteers ledger's link hands these over (vol.holds)
        s = _mine(con, v, sid, cohost=act in ("start", "show"), door=work)  # a co-host starts and shows it; finishing stays the host's
        if act == "start":  # once: a finished session stays finished (reopened, its CSV and tiers would mix two meetings)
            with tx(con):
                s = one(con, "SELECT * FROM qr_sessions WHERE id = ?", sid)
                if not s or s["ended_at"] is not None or _archived(con, s) or _legacy(s):
                    raise ApiError("closed", "qr")
                if con.execute("UPDATE qr_sessions SET started_at = ?, lease_until = ? WHERE id = ? AND started_at IS NULL AND ended_at IS NULL", (now(), now() + LEASE, sid)).rowcount:
                    logic.vol.started(con, s, v)  # the ledger's club: who started it runs this door
        elif act == "show":  # an organizer's phone showing the QR itself (EventQr.svelte polls this): each poll renews the lease
            _lease(con, sid)
        elif act == "finish":
            _finish(con, s, v.id)
        elif act in ("out", "in"):  # the same QR marks leaving now (a running session), or arriving again
            con.execute("UPDATE qr_sessions SET phase = ? WHERE id = ? AND started_at IS NOT NULL AND ended_at IS NULL", (act, sid))
        else:
            raise ApiError("not_found")
        out = _row(con, key, one(con, "SELECT * FROM qr_sessions WHERE id = ?", s["id"]))
        if act == "show":  # who the last counted scan was: the phone showing the QR sees their own name, not a screenshot of a toast
            m = one(con, "SELECT user_id, done_at FROM qr_marks WHERE session_id = ? AND done_at IS NOT NULL ORDER BY done_at DESC LIMIT 1", sid)
            out["last"] = m and {"name": logic.short_name(one(con, logic.PERSON + " WHERE u.id = ?", m[0])), "at": m[1]}
    return out


def _archived(con, s) -> bool:
    return bool(s["org_id"] and one(con, "SELECT 1 FROM orgs WHERE id = ? AND status = 'archived'", s["org_id"]))


def _finish(con, s, by: int | None) -> None:
    """Finish: no new scans; who scanned in time still completes signing in for GRACE (mark, became_student). Every
    mark stays. `by` None: the app itself (sweep)."""
    with tx(con):
        t = now()
        if con.execute("UPDATE qr_sessions SET ended_at = ? WHERE id = ? AND started_at IS NOT NULL AND ended_at IS NULL", (t, s["id"])).rowcount:
            logic.vol.finished(con, s, by, t)  # who ran the door: there to the end; every other open shift waits for an answer


def cancelled(con, eid: int) -> None:
    """A cancelled/deleted event keeps history, never a door or pending admission after its links disappear."""
    for s in rows(con, "SELECT * FROM qr_sessions WHERE event_id = ? OR crew_event_id = ?", eid, eid):
        _finish(con, s, None)
        con.execute("UPDATE qr_sessions SET ended_at = COALESCE(ended_at, ?) WHERE id = ?", (now(), s["id"]))
        con.execute("DELETE FROM qr_marks WHERE session_id = ? AND done_at IS NULL", (s["id"],))
    # its roll call stops taking scans; the marks stay
    for s in rows(con, "SELECT * FROM qr_sessions WHERE roll_event_id = ?", eid):
        _finish(con, s, None)


def sweep(con) -> None:
    """What was left running (still "running" days later) finishes as Finish would: STALE after its Start, and
    after its event's end for an event's own session or its team's. Nightly (daily.stats_day), and as the organizer's list is read."""
    for s in rows(con, f"""SELECT s.* FROM qr_sessions s LEFT JOIN events e ON e.id = COALESCE(s.event_id, s.crew_event_id) WHERE s.started_at < ? AND s.ended_at IS NULL
            AND (e.id IS NULL OR COALESCE(e.ends_at, e.starts_at + {logic.DOOR_LATE}) < ?)""", now() - STALE, now()):
        _finish(con, s, None)


def handed(con, key: bytes, v: Viewer, token: object) -> dict:
    """The volunteers ledger's hand-over link opened (logic/vol_door.py take): that session, mine to run."""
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
    with tx(con):
        _mine(con, v, sid, cohost=False)  # names, mails, phones: the host's
        log_action(con, v.id, "checkin_csv", f"qr:{sid}")  # names, mails, phones: who took the list is on record
        e = now() + CSV_TTL
        tg = one(con, "SELECT tg_id FROM users WHERE id = ?", v.id)[0]
        sig = _sig(key, f"csv.{sid}.{e}.{v.id}.{tg}")  # recovery invalidates the old Telegram's download links
    return {"url": f"/api/screen/{sid}/csv?e={e}&u={v.id}&k={sig}", "name": f"checkin-{sid}.csv"}


def _id_matches(x, student) -> bool:
    return bool(x["student_id"] and x["student_id"] == student["student_id"] and
                roster.expected_name(x["full_name"], student["ms_oid"], student["ms_profile"], student["manual"],
                                     student["first_name"], student["last_name"]))


def export(con, key: bytes, sid: int, e: int, k: str, uid: int = 0) -> str:
    """Who came (tier, time), who scanned but never signed in, then who of the expected list didn't; a BOM so Excel
    reads the Cyrillic. The list is matched by mail, else by student ID (a personal mail on the sheet)."""
    s = one(con, "SELECT * FROM qr_sessions WHERE id = ?", sid)
    u = one(con, "SELECT tg_id FROM users WHERE id = ?", uid) if 0 < uid < 2**63 else None
    if not s or not u or e < now() or not _same(_sig(key, f"csv.{sid}.{e}.{uid}.{u[0]}"), k):
        raise ApiError("forbidden", "screen")
    _mine(con, logic.core.viewer_of(con, uid), sid, cohost=False)  # still theirs to take, as when the link was made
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
    if not one(con, "SELECT 1 FROM users WHERE id = ? AND tg_id = ?", uid, u[0]):
        raise ApiError("forbidden", "screen")  # recovery while the list was being assembled
    return "\ufeff" + out.getvalue()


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
    return {"title": s["title"], "done": student, "left": left, "again": student and not left}


def _mark(con, v: Viewer, s, slot: int) -> dict:
    uid, sid = v.id, s["id"]
    student = bool(one(con, "SELECT 1 FROM students WHERE user_id = ? AND manual = 0", uid))
    had = one(con, "SELECT done_at, scanned_at, left_at, list_key FROM qr_marks WHERE session_id = ? AND user_id = ?", sid, uid)
    # Give pending scans GRACE seconds to complete after Finish. Check session closure first so a scan
    # of a finished session gets the closure message even if its code has expired.
    if s["started_at"] is None or s["ended_at"] is not None and not (had and s["ended_at"] > now() - GRACE) or _legacy(s):
        raise ApiError("closed", "qr")
    out = s["phase"] == "out" and s["ended_at"] is None
    # the same scan again after the sign-up (the app repeats it): its age doesn't matter, it was taken in time. Leaving
    # always looks at it: an old link in Telegram's history must not mark someone gone home as leaving at the end
    fresh = 0 <= time.time() - slot * SLOT <= (ROLL_SCAN_OK if s["roll"] else SCAN_OK) + SLOT and (s["lease_until"] is None or s["lease_until"] >= now())
    if (out or not had) and not fresh:
        raise ApiError("bad_input", "qr_old")
    unseen = False
    if out and (s["roll"] or not s["meetup"]) and not (had and had["done_at"]):
        # A roll's answer waits for roll.settle: the row it finds may be ticked by hand. A guest's in-scan or a ticket already checked in also counts.
        roll_arrived = s["roll"] and (
            had and (had["list_key"] or one(con, "SELECT 1 FROM qr_meet_scans WHERE session_id = ? AND user_id = ? AND phase = 'in' LIMIT 1", sid, uid))
            or s["roll_event_id"] and one(con, """SELECT 1 FROM registrations
                WHERE event_id = ? AND user_id = ? AND status = 'going' AND checked_in_at IS NOT NULL""", s["roll_event_id"], uid))
        unseen = not roll_arrived and not logic.vol.on_shift(con, s, uid)
        if unseen and not s["roll"]:
            raise ApiError("bad_input", "qr_not_in")
    t = now()
    con.execute("INSERT OR IGNORE INTO qr_marks (session_id, user_id, scanned_at) VALUES (?, ?, ?)", (sid, uid, t))
    if s["roll"]:
        from . import roll  # imports this module: here, not at the top
        why = roll.settle(con, s, uid, t, fresh=fresh and not out)  # an old link from the chat's history never checks in
        if why and out and logic.vol.on_shift(con, s, uid):
            why = None  # (who ran the ledger's door came by marking others in)
        # the organizer ticked their name by hand (no phone at the door): they came; else this raise takes the match back
        if unseen and not one(con, """SELECT 1 FROM qr_marks m JOIN qr_hand_marks h ON h.session_id = m.session_id AND h.who = 'x' || m.list_key
                WHERE m.session_id = ? AND m.user_id = ?""", sid, uid):
            raise ApiError("bad_input", "qr_not_in")
        if why in roll.SHUT:
            raise roll.refuse(why)  # a mark now would count nowhere: before it opens they scan again later
        # (someone with no account yet: a typed-in row waiting for Microsoft has nothing to sign in to)
        if why and not out and roll.signs_up(con, s, t) and not one(con, "SELECT 1 FROM students WHERE user_id = ?", uid):
            # the seat is the student's: the sign-in first (became_student); guests: a guest list may name people outside KBTU too
            return {"title": s["title"], "done": False, "left": out, "again": False,
                    **({"guests": True} if one(con, "SELECT 1 FROM events WHERE id = ? AND guest_list = 1", s["roll_event_id"]) else {})}
        if why and (out or not fresh):
            raise ApiError("bad_input", "qr_not_in" if out else "qr_old")
        if why:  # kept for the organizers' board, never a green mark: they are asked to go to the organizers (not told why)
            return {"title": s["title"], "done": False, "left": False, "again": False, "refused": True}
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
    # again: counted by an earlier scan already; a roll call lists whoever scanned, under their Telegram name until they
    # sign in: nobody is left "waiting"
    return {"title": s["title"], "done": student or bool(s["roll"]), "left": out,
            "again": bool(not out and had and (had["done_at"] if student else s["roll"]))}


def badge(con, v: Viewer, sid: int, raw: object) -> dict:
    """Marked by hand: whoever runs the session scans the badge QR of a student whose own scanner fails (the profile's
    u_<id>_<code>, as the event door reads it: organizing._walk_in). Counted exactly as a scan of the screen's QR, once,
    while the session runs; the badge is the proof (no names typed)."""
    with tx(con):
        s = _mine(con, v, sid, door=True)
        if s["started_at"] is None or s["ended_at"] is not None or _archived(con, s) or _legacy(s):
            raise ApiError("closed", "qr")
        if s["phase"] == "out":  # the QR marks leaving now: a hand mark would count an arrival at the end
            raise ApiError("closed", "qr_out")
        m = logic.PROFILE_QR.search(str(raw or ""))
        uid = m and int(m[1])
        if not m or uid == v.id or not one(con, "SELECT 1 FROM users u JOIN students st ON st.user_id = u.id AND st.manual = 0 WHERE u.id = ? AND u.qr_code = ? AND u.banned_at IS NULL", uid, m[2]):
            raise ApiError("not_found", "badge")  # a wrong, foreign, stale (rotated) or own badge
        t = now()
        con.execute("INSERT OR IGNORE INTO qr_marks (session_id, user_id, scanned_at, marked_by) VALUES (?, ?, ?, ?)", (sid, uid, t, v.id))
        if not con.execute("UPDATE qr_marks SET done_at = ?, marked_by = COALESCE(marked_by, ?) WHERE session_id = ? AND user_id = ? AND done_at IS NULL", (t, v.id, sid, uid)).rowcount:
            raise ApiError("conflict", "already")  # counted already (rolls the row above back: none was made)
        if s["roll"]:
            from . import roll
            why = roll.settle(con, s, uid, t, v.id)
            if why == "no_seat":  # on the board, not counted
                return {"person": logic.short_name(one(con, logic.PERSON + " WHERE u.id = ?", uid)), "done": False}
            if why:
                raise roll.refuse(why)
        _meet_scan(con, s, uid, t, False)
        logic.vol.on_scan(con, s, uid, t, False)
        log_action(con, v.id, "checkin_badge", f"user:{uid}", json.dumps({"session": sid}))
    return {"person": logic.short_name(one(con, logic.PERSON + " WHERE u.id = ?", uid)), "done": True}


def became_student(con, uid: int) -> None:
    """Just signed up: the scans waiting for it count now (sessions open or finished under GRACE ago)."""
    t = now()
    with tx(con):
        for sid, scanned_at in rows(con, f"""SELECT s.id, m.scanned_at FROM qr_marks m JOIN qr_sessions s ON s.id = m.session_id
                WHERE m.user_id = ? AND m.done_at IS NULL AND (s.ended_at IS NULL OR s.ended_at > ?) AND {_CURRENT}
                AND (s.meetup = 0 OR m.left_at IS NULL OR EXISTS (SELECT 1 FROM qr_meet_scans sc
                    WHERE sc.session_id = s.id AND sc.user_id = m.user_id AND sc.phase = 'in'))""", uid, t - GRACE):
            s = one(con, "SELECT * FROM qr_sessions WHERE id = ?", sid)
            # an event's roll call: their row, their seat (roll.came), while the scan is GRACE fresh, Finish pressed since
            # or not (signing in hours later, long gone from the hall, seats nobody). In as of the scan: the event may end meanwhile
            if s["roll"]:
                from . import roll
                fresh = scanned_at > t - GRACE
                if roll.settle(con, s, uid, scanned_at if fresh else t, fresh=fresh):
                    continue
            con.execute("UPDATE qr_marks SET done_at = ? WHERE session_id = ? AND user_id = ?", (t, sid, uid))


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
