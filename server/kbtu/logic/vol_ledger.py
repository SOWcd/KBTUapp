"""The volunteers ledger: hours and misses, each read once for all rows, and the President's and Vice's edits (each with
a reason, in vol_edits)."""
from __future__ import annotations

import json
from collections import Counter

from ..db import tx
from .core import ApiError, PERSON_COLS, Viewer, _qs, log_action, now, one, person_ref, rows
from .vol_door import _end, _open
from .vol import GRACE, _attach, _edit, _found, _need_pres, _org, _person, _president, _reader, _reason, org_id


def _minutes(con, org: int, vid: int | None = None) -> dict[int, tuple[int, int]]:
    """{volunteer: (minutes of closed shifts, open shifts)}; an open shift (never checked out) counts 0, and time in two
    shifts at once counts once (the union). A teambuilding's shifts give no hours (hours are for
    volunteering at events; a teambuilding only counts for misses)."""
    out: dict[int, list] = {}
    end: dict[int, int] = {}
    for r in rows(con, f"""SELECT h.vol_id, h.in_at, h.out_at, h.session_id, (SELECT started_at FROM qr_sessions WHERE id = h.session_id)
            FROM vol_shifts h JOIN vol_people p ON p.id = h.vol_id
            WHERE p.org_id = ? AND h.gone_at IS NULL AND NOT EXISTS (SELECT 1 FROM vol_meets m WHERE m.session_id = h.session_id AND m.team = 1)
            {'AND h.vol_id = ?' if vid else ''} ORDER BY h.vol_id, h.in_at""", org, *([vid] if vid else [])):
        x = out.setdefault(r[0], [0, 0])
        if r[2] is None:
            x[1] += 1
        elif r[2] > r[1]:
            o = _end(r[1], r[2], r[3], r[4])
            a = max(r[1], end.get(r[0], 0))
            x[0] += max(0, o - a)
            end[r[0]] = max(end.get(r[0], 0), o)
    return {k: (s // 60, n) for k, (s, n) in out.items()}


# a teambuilding that really ran: Finished, GRACE ago, at least max(3, ceil(expected / 4)) of its expected people marked
# (frozen in vol_meets.held once an account is deleted: its marks going can't flip a past result, freeze_held)
_LIVE = """(SELECT COUNT(DISTINCT y.vol_id) FROM vol_expected y JOIN vol_shifts h ON h.vol_id = y.vol_id AND h.session_id = y.session_id
    AND h.gone_at IS NULL WHERE y.session_id = m.session_id) >= MAX(3, (m.expected_n + 3) / 4)"""
_HELD = f"""m.team = 1 AND s.ended_at IS NOT NULL AND s.ended_at <= ? AND COALESCE(m.held, {_LIVE})"""


def freeze_held(con) -> None:
    """Every teambuilding past GRACE keeps its validity as it is now (counts only, no person)."""
    con.execute(f"""UPDATE vol_meets AS m SET held = {_LIVE} WHERE held IS NULL AND team = 1 AND session_id IN
        (SELECT id FROM qr_sessions WHERE ended_at IS NOT NULL AND ended_at <= ?)""", (now() - GRACE,))


def _missed(con, org: int, vid: int | None = None) -> list:
    """(volunteer, session, title, ended) of every miss: expected at a held teambuilding, never marked there."""
    return rows(con, f"""SELECT x.vol_id, s.id, s.title, s.ended_at FROM vol_expected x JOIN vol_meets m ON m.session_id = x.session_id
        JOIN qr_sessions s ON s.id = m.session_id WHERE m.org_id = ? AND {_HELD} {'AND x.vol_id = ?' if vid else ''}
        AND NOT EXISTS (SELECT 1 FROM vol_shifts h WHERE h.vol_id = x.vol_id AND h.session_id = x.session_id AND h.gone_at IS NULL)
        ORDER BY s.ended_at DESC""", org, now() - GRACE, *([vid] if vid else []))


def _misses(con, org: int, vid: int | None = None) -> dict[int, int]:
    n = Counter(r[0] for r in _missed(con, org, vid))
    for r in rows(con, f"""SELECT x.vol_id, SUM(x.n) FROM vol_misses x JOIN vol_people p ON p.id = x.vol_id WHERE p.org_id = ? AND x.gone_at IS NULL
            {'AND x.vol_id = ?' if vid else ''} GROUP BY x.vol_id""", org, *([vid] if vid else [])):
        n[r[0]] += r[1]
    return {k: max(0, x) for k, x in n.items()}


def _unmarked(con, org: int, vid: int | None = None) -> dict[int, int]:
    """{volunteer: shifts they left without checking out of}: the ones someone had to answer for (resolve)."""
    return {r[0]: r[1] for r in rows(con, f"""SELECT h.vol_id, COUNT(*) FROM vol_shifts h JOIN vol_people p ON p.id = h.vol_id
        WHERE p.org_id = ? AND h.gone_at IS NULL AND EXISTS (SELECT 1 FROM vol_edits e WHERE e.vol_id = h.vol_id AND e.what = 'resolve' AND e.ref = h.id)
        {'AND h.vol_id = ?' if vid else ''} GROUP BY h.vol_id""", org, *([vid] if vid else []))}


def _names(con, ps) -> dict[int, dict]:
    ids = [p["user_id"] for p in ps if p["user_id"]]
    return {r["id"]: person_ref(r) for r in rows(con, f"SELECT {PERSON_COLS} FROM users u LEFT JOIN students s ON s.user_id = u.id WHERE u.id IN ({_qs(ids)})", *ids)}


def _name(p, who: dict | None) -> str:
    return p["name"] or (who or {}).get("realName") or (who or {}).get("name") or ""


def _row(p, who: dict | None, mins: dict, misses: dict, unmarked: dict) -> dict:
    """One volunteer's line, from the numbers read once for all (_minutes, _misses, _unmarked)."""
    m = mins.get(p["id"], (0, 0))
    return {"id": p["id"], "name": _name(p, who), "tg": p["tg"], "person": who, "minutes": p["balance"] + m[0], "open": m[1],
            "misses": misses.get(p["id"], 0), "unmarked": unmarked.get(p["id"], 0)}


def _own(con, org: int, p, who: dict | None) -> dict:
    return _row(p, who, _minutes(con, org, p["id"]), _misses(con, org, p["id"]), _unmarked(con, org, p["id"]))


def summary(con, v: Viewer) -> dict | None:
    """/api/me's part: may I read the ledger, edit it, and my own numbers (when I'm on it)."""
    org = org_id(con)
    if not org or not v.student:
        return None
    me = one(con, "SELECT * FROM vol_people WHERE org_id = ? AND user_id = ?", org, v.id)
    pres = _president(con, v, org)
    ledger = pres or _reader(con, v, org)
    if not me and not ledger:
        return None
    mine = me and {k: x for k, x in _own(con, org, me, None).items() if k in ("id", "minutes", "open", "misses", "unmarked")}
    return {"org": org, "ledger": ledger, "edit": pres, "mine": mine}


def ledger(con, v: Viewer) -> dict:
    org = _org(con)
    if not _reader(con, v, org):
        raise ApiError("forbidden")
    ps = rows(con, "SELECT * FROM vol_people WHERE org_id = ?", org)
    who, mins, miss, unm = _names(con, ps), _minutes(con, org), _misses(con, org), _unmarked(con, org)
    people = sorted((_row(p, who.get(p["user_id"]), mins, miss, unm) for p in ps), key=lambda x: x["name"].lower())
    t = now()
    held = {r[0] for r in rows(con, f"SELECT m.session_id FROM vol_meets m JOIN qr_sessions s ON s.id = m.session_id WHERE m.org_id = ? AND {_HELD}", org, t - GRACE)}
    meets = [{"session": r["session_id"], "title": r["title"], "at": r["started_at"] or r["created_at"], "ended": r["ended_at"], "team": bool(r["team"]),
              "expected": r["expected_n"], "marked": r["marked"], "held": r["session_id"] in held,
              "unresolved": r["unresolved"] if _open(con, r) else 0}
             for r in rows(con, """SELECT m.*, s.title, s.started_at, s.ended_at, (SELECT COUNT(DISTINCT h.vol_id) FROM vol_shifts h
                JOIN vol_expected y ON y.vol_id = h.vol_id AND y.session_id = h.session_id WHERE h.session_id = m.session_id AND h.gone_at IS NULL) AS marked,
                (SELECT COUNT(*) FROM vol_shifts h WHERE h.session_id = m.session_id AND h.gone_at IS NULL AND h.out_at IS NULL) AS unresolved
                FROM vol_meets m JOIN qr_sessions s ON s.id = m.session_id WHERE m.org_id = ? ORDER BY m.session_id DESC LIMIT 40""", org)]
    pres = _president(con, v, org)
    access = [person_ref(r) for r in rows(con, f"""SELECT {PERSON_COLS} FROM vol_access a JOIN users u ON u.id = a.user_id
        LEFT JOIN students s ON s.user_id = u.id WHERE a.org_id = ? ORDER BY a.at""", org)] if pres else []
    return {"edit": pres, "people": people, "meets": meets, "access": access}


def person(con, v: Viewer, vid: int | None) -> dict:
    """One volunteer: shifts, misses; for the readers also the imported columns and the edits. None: my own."""
    org = _org(con)
    reader = _reader(con, v, org)
    if vid is None:
        vid = _found(v.student and one(con, "SELECT id FROM vol_people WHERE org_id = ? AND user_id = ?", org, v.id))[0]
    p = _person(con, org, vid)
    if not reader and not (v.student and p["user_id"] == v.id):
        raise ApiError("forbidden")
    who = _names(con, [p]).get(p["user_id"])
    out = _own(con, org, p, who)
    out["balance"] = p["balance"]
    unm = {r[0] for r in rows(con, "SELECT ref FROM vol_edits WHERE vol_id = ? AND what = 'resolve'", vid)}
    # a shift taken out stays on its volunteer's own page, with why: they see that hours were removed
    why = {r[0]: r[1] for r in rows(con, "SELECT ref, reason FROM vol_edits WHERE vol_id = ? AND what = 'shift' AND json_extract(new, '$.gone') ORDER BY id", vid)}
    out["shifts"] = [{"id": h["id"], "session": h["session_id"], "title": h["title"], "inAt": h["in_at"],
                      "outAt": h["out_at"] and _end(h["in_at"], h["out_at"], h["session_id"], h["started_at"]),
                      "byHand": h["in_by"] != p["user_id"] or h["session_id"] is None, "gone": h["gone_at"] is not None, "unmarked": h["id"] in unm, "team": bool(h["team"]),
                      **({"goneReason": why.get(h["id"], "")} if h["gone_at"] is not None else {})}
                     for h in rows(con, """SELECT h.*, s.title, s.started_at, EXISTS (SELECT 1 FROM vol_meets m WHERE m.session_id = h.session_id AND m.team = 1) AS team
                        FROM vol_shifts h LEFT JOIN qr_sessions s ON s.id = h.session_id
                        WHERE h.vol_id = ? ORDER BY h.in_at DESC""", vid)]
    out["missed"] = [{"session": r[1], "title": r[2], "at": r[3]} for r in _missed(con, org, vid)]
    out["manual"] = [{"id": r["id"], "n": r["n"], "session": r["session_id"], "at": r["at"]}
                     for r in rows(con, "SELECT * FROM vol_misses WHERE vol_id = ? AND gone_at IS NULL ORDER BY at DESC", vid)]
    if reader:
        out["raw"] = json.loads(p["raw"])
        out["edits"] = [{"what": r["what"], "ref": r["ref"], "old": r["old"] and json.loads(r["old"]), "new": r["new"] and json.loads(r["new"]),
                         "reason": r["reason"], "at": r["at"], "by": r["by"]} for r in rows(con, "SELECT * FROM vol_edits WHERE vol_id = ? ORDER BY id DESC LIMIT 100", vid)]
    return out


# ------------------------------------------------------------ the President's and Vice's edits (each with a reason, in vol_edits)

def _not_own(con, v: Viewer, vid: int) -> None:
    """Never one's own record: linked to one's account now or ever (vol_ties: an unlink doesn't make it someone else's)."""
    if one(con, "SELECT 1 FROM vol_people WHERE id = ? AND user_id = ?", vid, v.id) \
            or one(con, "SELECT 1 FROM vol_ties WHERE vol_id = ? AND user_id = ?", vid, v.id):
        raise ApiError("forbidden", "own")


def edit_shift(con, v: Viewer, hid: int, body: dict) -> dict:
    """A shift taken out (gone) or put back, never its times: hours come from scans alone. The shifts once made
    or changed by hand stay as recorded; the old values are in vol_edits."""
    org = _need_pres(con, v)
    reason = _reason(body)
    h = _found(one(con, "SELECT h.* FROM vol_shifts h JOIN vol_people p ON p.id = h.vol_id WHERE h.id = ? AND p.org_id = ?", hid, org))
    _not_own(con, v, h["vol_id"])
    if not isinstance(body.get("gone"), bool):
        raise ApiError("bad_input", "gone")
    gone = (h["gone_at"] or now()) if body["gone"] else None
    with tx(con):
        con.execute("UPDATE vol_shifts SET gone_at = ? WHERE id = ?", (gone, hid))
        _edit(con, v.id, h["vol_id"], "shift", hid, {"gone": h["gone_at"] is not None}, {"gone": gone is not None}, reason)
    return person(con, v, h["vol_id"])


def add_miss(con, v: Viewer, vid: int, body: dict) -> dict:
    """+1 a miss the app didn't see (a meeting without check-in), -1 one excused."""
    org = _need_pres(con, v)
    reason, _ = _reason(body), _person(con, org, vid)
    _not_own(con, v, vid)
    n, sid = body.get("n"), body.get("session")
    if n not in (1, -1) or isinstance(n, bool) or sid is not None and not (isinstance(sid, int) and one(con, "SELECT 1 FROM vol_meets WHERE session_id = ? AND org_id = ?", sid, org)):
        raise ApiError("bad_input")
    with tx(con):
        mid = con.execute("INSERT INTO vol_misses (vol_id, session_id, n, by, at) VALUES (?, ?, ?, ?, ?)", (vid, sid, n, v.id, now())).lastrowid
        _edit(con, v.id, vid, "miss", mid, None, {"n": n, "session": sid}, reason)
    return person(con, v, vid)


def drop_miss(con, v: Viewer, mid: int, body: dict) -> dict:
    org = _need_pres(con, v)
    reason = _reason(body)
    m = _found(one(con, "SELECT x.* FROM vol_misses x JOIN vol_people p ON p.id = x.vol_id WHERE x.id = ? AND p.org_id = ? AND x.gone_at IS NULL", mid, org))
    _not_own(con, v, m["vol_id"])
    with tx(con):
        con.execute("UPDATE vol_misses SET gone_at = ? WHERE id = ?", (now(), mid))
        _edit(con, v.id, m["vol_id"], "miss_gone", mid, {"n": m["n"]}, None, reason)
    return person(con, v, m["vol_id"])


def link(con, v: Viewer, vid: int, body: dict) -> dict:
    """The record to a member's account, or off it (user null). The member's own record, if any (made by a check-in or
    another row of the import), merges into this one: its shifts, misses and columns move here. ponytail: a merge isn't
    split back by unlinking; the edits log keeps what moved."""
    org = _need_pres(con, v)
    uid = body.get("user")
    with tx(con):
        p = _person(con, org, vid)
        if uid is None:
            if p["user_id"]:
                con.execute("UPDATE vol_people SET user_id = NULL WHERE id = ?", (vid,))
                log_action(con, v.id, "vol_unlink", f"user:{p['user_id']}", json.dumps({"vol": vid}))
            return person(con, v, vid)
        if uid == v.id:  # a record onto my own account (its hours mine, its last owner's tie gone): another President or Vice links it
            raise ApiError("forbidden", "own")
        if not isinstance(uid, int) or not one(con, """SELECT 1 FROM org_members m JOIN students s ON s.user_id = m.user_id
                WHERE m.org_id = ? AND m.user_id = ?""", org, uid):
            raise ApiError("bad_input", "user")
        if p["user_id"] not in (None, uid):
            raise ApiError("conflict", "linked")
        _attach(con, v.id, org, vid, uid)
    return person(con, v, vid)


def set_team(con, v: Viewer, sid: int, body: dict) -> dict:
    """A session of the club is a teambuilding (its frozen list may get misses) or not."""
    with tx(con):
        org = _need_pres(con, v)
        on = body.get("team")
        if not isinstance(on, bool) or not con.execute("UPDATE vol_meets SET team = ? WHERE session_id = ? AND org_id = ?", (int(on), sid, org)).rowcount:
            raise ApiError("bad_input" if not isinstance(on, bool) else "not_found")
        log_action(con, v.id, "vol_team", f"qr:{sid}", json.dumps({"on": on}))
    return ledger(con, v)


def set_access(con, v: Viewer, body: dict) -> dict:
    """The President lets a member read the ledger, or stops it."""
    from .account.signin import hold_rights  # account imports this module
    org = _need_pres(con, v)
    uid, on = body.get("user"), body.get("on")
    if not isinstance(uid, int) or not isinstance(on, bool) or uid == v.id:
        raise ApiError("bad_input")
    with tx(con):
        if on:
            if not one(con, "SELECT 1 FROM org_members m JOIN students s ON s.user_id = m.user_id WHERE m.org_id = ? AND m.user_id = ?", org, uid):
                raise ApiError("bad_input", "user")
            hold_rights(con, uid)
            con.execute("INSERT OR IGNORE INTO vol_access (org_id, user_id, granted_by, at) VALUES (?, ?, ?, ?)", (org, uid, v.id, now()))
        else:
            con.execute("DELETE FROM vol_access WHERE org_id = ? AND user_id = ?", (org, uid))
        log_action(con, v.id, "vol_access", f"user:{uid}", json.dumps({"on": on}))
    return ledger(con, v)
