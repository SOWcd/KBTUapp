"""The volunteers ledger of one club (VOLUNTEERS=<slug>; Zhyly Zhurek first): its spreadsheet as an app.

A volunteer is a record of the club, apart from any account (people never in the app are on it too); the President
links one to an account and back. Hours come only from scans (nobody types
hours): real check-in and check-out at the club's sessions (checkin.mark), never a teambuilding's; the shifts once entered
by hand stay as recorded. A check-in never checked out counts 0 minutes, the attendance stays; after Finish whoever ran
the door answers for each such shift (resolve: "until the end", or the time they left, between the check-in and Finish),
and the volunteer's "left without checking out" counter grows; no minutes are taken off. Who runs the door (a President,
a Vice, the holder of the hand-over link), if they started the session or paired its screen themselves (started, paired),
is on shift from the first volunteer they mark in until their own check-out or Finish. No shift counts more than 12 hours,
nor past 12 hours after its session's Start (SHIFT_CAP). The door of one session can be handed to a club member by a one-time link (hand, take). Misses: a session the
President marks as a teambuilding; its expected list (the whole roster) is frozen when the session is made. A miss
counts only once that session really ran: Finished, GRACE after it, and at least max(3, ceil(expected / 4)) of the
expected people marked. Readers: the club's President and whom she grants (club members); each volunteer sees only
their own hours and misses. "The President" here is the President or a Vice-president (_president), the same in
everything. Only they edit (misses, links, a shift taken out), with a reason, every edit in vol_edits (numbers
and times, never a contact). The import's columns are kept as they were (`raw`); the monthly "deposit" columns are
shown raw, nothing is computed from them until the club explains them. Nothing here is deleted by itself."""
from __future__ import annotations

import hashlib
import hmac
import json

from ..db import tx
from .core import ApiError, Viewer, log_action, now, one, rows, _qs

# ponytail: grants survive a new President (have her re-confirm them). A scan that
# waits for a sign-in (checkin.became_student) opens no shift (hook it there); only the club's own sessions count, not
# other clubs' events it helps at (the request flow); a teambuilding's validity is frozen only when an account is deleted
# (freeze_held), live until then so the President's corrections still count; the hand-over link's holder gets no capsule
# (checkin.running): the link itself is the way back; nobody answers for their own unmarked shift, so a club with one
# President and no Vice needs her to check out herself (upgrade: the app's admin answers from Admin); the 12 h caps
# (SHIFT_CAP) are applied when hours are read (_end), the rows keep the scans' own times, and no job finishes a session
# left open: its unmarked shifts wait for Finish (upgrade: a nightly Finish at Start + 12 h).
KEY = b""                # keys the hashes of deleted people's import keys (app.create, admin: from TOKEN_KEY)
ORG = ""                 # the club's slug (config VOLUNTEERS, set by app.create); empty: all of this is off
GRACE = 30 * 60          # as checkin.GRACE: a late sign-in may still complete a scan this long after Finish
REASON_MAX = 200
SHIFT_CAP = 12 * 3600    # one shift counts this long at most, and a session of the club gives hours for this long after its Start
RESOLVE_FOR = 7 * 86400  # an unmarked shift is answered for within this long after Finish; later it stays 0
FROM = "vol_resolve_from"  # Only sessions finished from this cutoff count unmarked shifts for resolution.
HAND_MAX = 14 * 86400    # a hand-over link dies this long after it was made, opened or not (a session never finished)
MEMBERS, HOURS = "ZhZh \u0443\u0447\u0430\u0441\u0442\u043d\u0438\u043a\u0438", "\u0427\u0430\u0441\u044b 26-27"   # the club's sheets, matched loosely below


def org_id(con) -> int | None:
    r = ORG and one(con, "SELECT id FROM orgs WHERE slug = ?", ORG)
    return r[0] if r else None


def _found(r):
    if not r:
        raise ApiError("not_found")
    return r


def _org(con) -> int:
    return _found(org_id(con))


def _president(con, v: Viewer, org: int) -> bool:
    """The President or a Vice-president: one and the same for the whole ledger; decided here alone."""
    return v.student and bool(one(con, "SELECT 1 FROM org_members WHERE org_id = ? AND user_id = ? AND role IN ('president', 'vice')", org, v.id))


def _reader(con, v: Viewer, org: int) -> bool:
    """The President, or a member she granted (leaving the club ends it)."""
    return _president(con, v, org) or v.student and bool(one(con, """SELECT 1 FROM vol_access a JOIN org_members m ON m.org_id = a.org_id
        AND m.user_id = a.user_id WHERE a.org_id = ? AND a.user_id = ?""", org, v.id))


def _need_pres(con, v: Viewer) -> int:
    org = _org(con)
    if not _president(con, v, org):
        raise ApiError("forbidden")
    return org


def _reason(body: dict) -> str:
    r = " ".join(str(body.get("reason") or "").split())
    if not 2 <= len(r) <= REASON_MAX:
        raise ApiError("bad_input", "reason")
    return r


def _person(con, org: int, vid: object):
    return _found(isinstance(vid, int) and one(con, "SELECT * FROM vol_people WHERE id = ? AND org_id = ?", vid, org))


def _edit(con, by: int | None, vid: int, what: str, ref: int | None, old, new, reason: str) -> None:
    con.execute("INSERT INTO vol_edits (vol_id, what, ref, old, new, reason, by, at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (vid, what, ref, None if old is None else json.dumps(old), None if new is None else json.dumps(new), reason, by, now()))


# ------------------------------------------------------------ the roster and its sessions

def _tie(con, vid: int, uid: int) -> None:
    """Keep its last known owner for erasure, even after an unlink. A corrected owner replaces that tie."""
    con.execute("DELETE FROM vol_ties WHERE vol_id = ? AND user_id != ?", (vid, uid))
    con.execute("INSERT OR IGNORE INTO vol_ties (vol_id, user_id) VALUES (?, ?)", (vid, uid))


def _attach(con, by: int | None, org: int, vid: int, uid: int) -> None:
    """Record vid to the account uid (by: who, None the app itself). The member's own record, if any (made by a check-in
    or another row of the import), merges into this one: its shifts, misses and columns move here."""
    y = one(con, "SELECT * FROM vol_people WHERE org_id = ? AND user_id = ? AND id != ?", org, uid, vid)
    if y:
        p = one(con, "SELECT raw FROM vol_people WHERE id = ?", vid)
        raw = json.loads(p["raw"])
        for k, x in json.loads(y["raw"]).items():
            raw[k if k not in raw else f"{k} ({y['id']})"] = x
        for t in ("vol_shifts", "vol_misses", "vol_edits", "vol_keys"):  # its import keys stay as aliases
            con.execute(f"UPDATE {t} SET vol_id = ? WHERE vol_id = ?", (vid, y["id"]))
        con.execute("INSERT OR IGNORE INTO vol_expected (session_id, vol_id) SELECT session_id, ? FROM vol_expected WHERE vol_id = ?", (vid, y["id"]))
        con.execute("UPDATE vol_people SET raw = ?, balance = balance + ?, name = CASE WHEN name = '' THEN ? ELSE name END, tg = COALESCE(tg, ?) WHERE id = ?",
                    (json.dumps(raw, ensure_ascii=False), y["balance"], y["name"], y["tg"], vid))
        con.execute("DELETE FROM vol_people WHERE id = ?", (y["id"],))
        _edit(con, by, vid, "merge", y["id"], None, {"balance": y["balance"]}, "")
    con.execute("UPDATE vol_people SET user_id = ? WHERE id = ?", (uid, vid))
    _tie(con, vid, uid)
    log_action(con, by, "vol_link", f"user:{uid}", json.dumps({"vol": vid, **({} if by else {"auto": "name_tg"})}))


def autolink(con, org: int) -> int:
    """Link unambiguous import records when both the Telegram username and the verified name agree."""
    n = 0
    with tx(con):
        candidates = rows(con, """SELECT p.id, u.id AS uid,
                expected_name(p.name, s.ms_oid, s.ms_profile, s.manual, s.first_name, s.last_name) AS name_matches,
                COUNT(*) OVER (PARTITION BY u.id) AS records, COUNT(*) OVER (PARTITION BY p.id) AS members
            FROM org_members m JOIN students s ON s.user_id = m.user_id AND s.manual = 0
            JOIN users u ON u.id = m.user_id AND u.banned_at IS NULL
            JOIN vol_people p ON p.org_id = m.org_id AND p.user_id IS NULL AND p.tg = lower(u.tg_username)
            WHERE m.org_id = ? AND NOT EXISTS (SELECT 1 FROM vol_people own WHERE own.org_id = m.org_id AND own.user_id = u.id)""", org)
        for r in candidates:
            if r["records"] == r["members"] == 1 and r["name_matches"]:
                _attach(con, None, org, r["id"], r["uid"])
                n += 1
    return n


def _record(con, org: int, uid: int) -> int | None:
    """My record in the club; a member without one gets an empty one (people who joined in the app after the import)."""
    r = one(con, "SELECT id FROM vol_people WHERE org_id = ? AND user_id = ?", org, uid)
    if r:
        return r[0]
    if not one(con, "SELECT 1 FROM org_members WHERE org_id = ? AND user_id = ?", org, uid):
        return None
    vid = con.execute("INSERT INTO vol_people (org_id, user_id, created_at) VALUES (?, ?, ?)", (org, uid, now())).lastrowid
    _tie(con, vid, uid)
    return vid


def concerned(con, v: Viewer) -> bool:
    """The ledger holds this account's data or shows it others' (linked, granted, the President): its policy section
    must be agreed to (app.py: consent +vol1). Nobody else is asked."""
    org = org_id(con)
    return bool(org and v.student and (_president(con, v, org) or one(con, """SELECT 1 FROM vol_people WHERE org_id = ? AND user_id = ?
        UNION ALL SELECT 1 FROM vol_access WHERE org_id = ? AND user_id = ?""", org, v.id, org, v.id)))


def key(cfg) -> bytes:
    """KEY from TOKEN_KEY (app.create and admin set it alike, so a deletion from either hashes the same)."""
    return hmac.new(cfg.token_key, b"kbtu-vol", hashlib.sha256).digest()


def _khash(org: int, key: str) -> str:
    return hmac.new(KEY, f"vol-gone {org} {key}".encode(), hashlib.sha256).hexdigest()


def gone(con, uid: int) -> None:
    """An account being deleted (account.delete_me, before its rows go): every record ever tied to it goes with its
    shifts and misses, its import keys kept only as keyed hashes so a later list can't bring the person back; the club's
    teambuildings that already ran keep their validity (freeze_held). An import's record never linked goes too when it
    carries my @username (as autolink matches it) and was never tied to anyone (else it may be another's, whose username
    I hold now): called before delete_me clears the username."""
    vids = [r[0] for r in rows(con, """SELECT vol_id FROM vol_ties WHERE user_id = ? UNION SELECT id FROM vol_people WHERE user_id = ?
        UNION SELECT id FROM vol_people p WHERE user_id IS NULL AND tg = (SELECT lower(NULLIF(tg_username, '')) FROM users WHERE id = ?)
        AND NOT EXISTS (SELECT 1 FROM vol_ties t WHERE t.vol_id = p.id)""", uid, uid, uid)]
    if not vids:
        return
    freeze_held(con)
    for org, key in rows(con, f"SELECT org_id, ikey FROM vol_keys WHERE vol_id IN ({_qs(vids)})", *vids):
        con.execute("INSERT OR IGNORE INTO vol_gone (org_id, khash) VALUES (?, ?)", (org, _khash(org, key)))
    con.execute(f"DELETE FROM vol_people WHERE id IN ({_qs(vids)})", vids)


def meet(con, sid: int, org: int | None) -> None:
    """A check-in session just made (checkin.new): the club's roster frozen as its expected list."""
    if not org or org != org_id(con):
        return
    with tx(con):
        for (uid,) in rows(con, """SELECT user_id FROM org_members m WHERE org_id = ? AND NOT EXISTS
                (SELECT 1 FROM vol_people p WHERE p.org_id = m.org_id AND p.user_id = m.user_id)""", org):
            _record(con, org, uid)
        con.execute("INSERT OR IGNORE INTO vol_meets (session_id, org_id, created_at) VALUES (?, ?, ?)", (sid, org, now()))
        n = con.execute("INSERT OR IGNORE INTO vol_expected (session_id, vol_id) SELECT ?, id FROM vol_people WHERE org_id = ?", (sid, org)).rowcount
        con.execute("UPDATE vol_meets SET expected_n = ? WHERE session_id = ?", (n, sid))


def on_scan(con, s, uid: int, t: int, out: bool) -> None:
    """A student's check-in scan at the club's session (inside checkin.mark's transaction): arriving opens a shift unless
    one is open; leaving closes the open one, else moves the last one's end (the last leaving counts, as qr_marks.left_at)."""
    org = s["org_id"]
    if not _mine(con, s) or s["ended_at"] is not None:  # a sign-in completed after Finish (GRACE) is attendance, never a shift
        return
    vid = _record(con, org, uid)
    if not vid:
        return  # a guest at the club's public event isn't a volunteer
    last = one(con, "SELECT * FROM vol_shifts WHERE vol_id = ? AND session_id = ? AND gone_at IS NULL ORDER BY in_at DESC, id DESC", vid, s["id"])
    if not out:
        if not last or last["out_at"] is not None:
            con.execute("INSERT INTO vol_shifts (vol_id, session_id, in_at, in_by) VALUES (?, ?, ?, ?)", (vid, s["id"], t, uid))
            for r in _runners(con, s):  # whoever runs the door is here from the first volunteer they mark in
                rv = r != uid and _record(con, org, r)
                if rv and not one(con, "SELECT 1 FROM vol_shifts WHERE vol_id = ? AND session_id = ? AND gone_at IS NULL", rv, s["id"]):
                    con.execute("INSERT INTO vol_shifts (vol_id, session_id, in_at, in_by) VALUES (?, ?, ?, ?)", (rv, s["id"], t, r))
    elif last:
        con.execute("UPDATE vol_shifts SET out_at = ?, out_by = ? WHERE id = ?", (t, uid, last["id"]))


# ------------------------------------------------------------ who runs a session's door (checkin calls these)


# ------------------------------------------------------------ the numbers, each read once for all rows


# ------------------------------------------------------------ the import (admin vol import), from the club's xlsx


# split out by topic (the same names, reached here as before); imported last: each imports this one
from .vol_door import _mine, _runners, door, finished, hand, holds, on_shift, resolve, started, take  # noqa: E402,F401
from .vol_door import unhand  # noqa: E402,F401
from .vol_ledger import add_miss, drop_miss, edit_shift, freeze_held, ledger, link, person  # noqa: E402,F401
from .vol_ledger import set_access, set_team, summary  # noqa: E402,F401
from .vol_import import apply, counts, plan, undo  # noqa: E402,F401
