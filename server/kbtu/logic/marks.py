"""A club's word on a member: its President, Vices and Heads mark good qualities from a fixed list (no free text). The
member sees every mark and hides any; another club reading the member's application sees the rest as the club's word,
never who marked. Leaving the club takes its marks (table trigger member_marks_gone); a deleted club takes its own."""
from __future__ import annotations

from ..db import tx
from .core import RANK, ApiError, Viewer, _qs, need_student, now, one, org_ref, rows

QUALITIES = ("responsible", "punctual", "teamwork", "initiative", "organised", "creative", "people", "languages")


def _marker(con, v: Viewer, oid: int, uid: int) -> None:
    """Only a student who is the club's Head or above in their own right (never a role borrowed from Admin), on a
    current member, never on themselves."""
    need_student(v)
    r = one(con, "SELECT role FROM org_members WHERE org_id = ? AND user_id = ?", oid, v.id)
    if not r or RANK[r["role"]] < RANK["head"] or uid == v.id:
        raise ApiError("forbidden")
    if not one(con, "SELECT 1 FROM org_members WHERE org_id = ? AND user_id = ?", oid, uid):
        raise ApiError("not_found")


def _given(con, oid: int, uid: int) -> dict:
    # the club sees what it gave, hidden or not, unflagged: it wrote them, and a gap would tell it the member hid one
    return {"marks": [r[0] for r in rows(con, "SELECT quality FROM member_marks WHERE org_id = ? AND user_id = ? AND given = 1 ORDER BY rowid", oid, uid)]}


def club_marks(con, v: Viewer, oid: int, uid: int) -> dict:
    _marker(con, v, oid, uid)
    return _given(con, oid, uid)


def mark(con, v: Viewer, oid: int, uid: int, quality: str, on: bool) -> dict:
    if quality not in QUALITIES:
        raise ApiError("bad_input")
    with tx(con):
        _marker(con, v, oid, uid)
        key = (oid, uid, quality)
        if on:  # a mark the member hid and the club took back comes back hidden: the member's no stands
            con.execute("""INSERT INTO member_marks (org_id, user_id, quality, by_id, created_at) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT DO UPDATE SET given = 1, by_id = excluded.by_id, created_at = excluded.created_at WHERE given = 0""", (*key, v.id, now()))
        else:
            con.execute("DELETE FROM member_marks WHERE org_id = ? AND user_id = ? AND quality = ? AND hidden = 0", key)
            con.execute("UPDATE member_marks SET given = 0, by_id = NULL WHERE org_id = ? AND user_id = ? AND quality = ?", key)
    return _given(con, oid, uid)


def mine(con, v: Viewer) -> list[dict]:
    """Every mark my clubs gave me, with my switch."""
    need_student(v)
    found = rows(con, """SELECT k.quality, k.hidden, o.* FROM member_marks k JOIN orgs o ON o.id = k.org_id
        WHERE k.user_id = ? AND k.given = 1 ORDER BY o.name, k.rowid""", v.id)
    return [{"org": org_ref(con, r), "quality": r["quality"], "hidden": bool(r["hidden"])} for r in found]


def hide(con, v: Viewer, body: dict) -> list[dict]:
    need_student(v)
    if not isinstance(body, dict) or not isinstance(body.get("hidden"), bool) or not isinstance(body.get("org"), int) or body.get("quality") not in QUALITIES:
        raise ApiError("bad_input")
    with tx(con):
        if not con.execute("UPDATE member_marks SET hidden = ? WHERE org_id = ? AND user_id = ? AND quality = ? AND given = 1",
                           (int(body["hidden"]), body["org"], v.id, body.get("quality"))).rowcount:
            raise ApiError("not_found")
    return mine(con, v)


def notes(con, oid: int, uids: list[int], reader: int) -> dict[int, list[dict]]:
    """What the applicants' other clubs note about them, for the club reading their applications: per applicant, each
    active club's shown marks. Hidden marks leave no trace (no club, no count). A club the reader is in is left out:
    its Heads see its marks whole in its Team, and the gap between the two would tell them what was hidden."""
    if not uids:
        return {}
    out: dict[int, dict[int, dict]] = {}
    for r in rows(con, f"""SELECT k.user_id, k.org_id, k.quality, o.name, o.abbr FROM member_marks k JOIN orgs o ON o.id = k.org_id
            WHERE k.user_id IN ({_qs(uids)}) AND k.org_id != ? AND k.given = 1 AND k.hidden = 0 AND o.status = 'active'
            AND k.org_id NOT IN (SELECT org_id FROM org_members WHERE user_id = ?) ORDER BY k.org_id, k.rowid""", *uids, oid, reader):
        out.setdefault(r["user_id"], {}).setdefault(r["org_id"], {"org": r["org_id"], "club": r["abbr"] or r["name"], "marks": []})["marks"].append(r["quality"])
    return {u: list(x.values()) for u, x in out.items()}
