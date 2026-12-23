"""A club's word on a member: its President, Vices and Heads mark good qualities from a fixed list (no free text). The
member sees every mark and hides any; another club reading the member's application sees the rest as the club's word,
never who marked, and only after the member's own yes to CONSENT (asked once, when applying with a mark to show; off by
default, withdrawn in Settings -> Privacy). Leaving the club takes its marks (table trigger member_marks_gone); a
deleted club takes its own. Every list comes in QUALITIES order: an order of giving would tell which mark was hidden."""
from __future__ import annotations

from ..db import tx
from .core import RANK, ApiError, Viewer, _qs, need_student, now, one, org_ref, rows

QUALITIES = ("responsible", "punctual", "teamwork", "initiative", "organised", "creative", "people", "languages")
CONSENT = "marks1"  # the ask's text (web: qual.ask*); a reworded one is a new version, and old answers ask again
_IN_ORDER = "CASE k.quality " + " ".join(f"WHEN '{q}' THEN {i}" for i, q in enumerate(QUALITIES)) + " END"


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
    return {"marks": [r[0] for r in rows(con, f"SELECT quality FROM member_marks k WHERE org_id = ? AND user_id = ? AND taken = 0 ORDER BY {_IN_ORDER}", oid, uid)]}


def club_marks(con, v: Viewer, oid: int, uid: int) -> dict:
    _marker(con, v, oid, uid)
    return _given(con, oid, uid)


def mark(con, v: Viewer, oid: int, uid: int, quality: str, on: bool) -> dict:
    """Taking a mark back deletes it; a hidden one is kept as `taken` (in no list), so giving it again can't undo the
    member's hiding. The club's answers are the same either way."""
    if quality not in QUALITIES:
        raise ApiError("bad_input")
    with tx(con):
        _marker(con, v, oid, uid)
        if on:
            con.execute("""INSERT INTO member_marks (org_id, user_id, quality, by_id, created_at) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT (org_id, user_id, quality) DO UPDATE SET taken = 0, by_id = excluded.by_id, created_at = excluded.created_at WHERE taken = 1""",
                        (oid, uid, quality, v.id, now()))
        else:
            con.execute("DELETE FROM member_marks WHERE org_id = ? AND user_id = ? AND quality = ? AND hidden = 0", (oid, uid, quality))
            con.execute("UPDATE member_marks SET taken = 1, by_id = NULL WHERE org_id = ? AND user_id = ? AND quality = ?", (oid, uid, quality))
    return _given(con, oid, uid)


def shown(con, uid: int) -> bool | None:
    """My answer to CONSENT: None = not asked (or asked an older text)."""
    r = one(con, "SELECT yes FROM mark_consents WHERE user_id = ? AND version = ?", uid, CONSENT)
    return None if r is None else bool(r["yes"])


def mine(con, v: Viewer) -> dict:
    """Every mark my clubs gave me, with my switch, and my answer on showing them to clubs I apply to."""
    need_student(v)
    found = rows(con, f"""SELECT k.quality, k.hidden, o.* FROM member_marks k JOIN orgs o ON o.id = k.org_id
        WHERE k.user_id = ? AND k.taken = 0 ORDER BY o.name, o.id, {_IN_ORDER}""", v.id)
    return {"marks": [{"org": org_ref(con, r), "quality": r["quality"], "hidden": bool(r["hidden"])} for r in found], "shown": shown(con, v.id)}


def hide(con, v: Viewer, body: dict) -> dict:
    """{"shown": bool}: my answer to CONSENT (the ask, or Settings' switch); {"org", "quality", "hidden"}: one mark."""
    need_student(v)
    if isinstance(body, dict) and set(body) == {"shown"} and isinstance(body["shown"], bool):
        with tx(con):
            con.execute("INSERT OR REPLACE INTO mark_consents (user_id, version, yes, at) VALUES (?, ?, ?, ?)", (v.id, CONSENT, int(body["shown"]), now()))
        return mine(con, v)
    if not isinstance(body, dict) or not isinstance(body.get("hidden"), bool) or not isinstance(body.get("org"), int) or body.get("quality") not in QUALITIES:
        raise ApiError("bad_input")
    with tx(con):
        if not con.execute("UPDATE member_marks SET hidden = ? WHERE org_id = ? AND user_id = ? AND quality = ? AND taken = 0",
                           (int(body["hidden"]), body["org"], v.id, body.get("quality"))).rowcount:
            raise ApiError("not_found")
    return mine(con, v)


def notes(con, oid: int, uids: list[int], reader: int) -> dict[int, list[dict]]:
    """What the applicants' other clubs note about them, for the club reading their applications: per applicant who said
    yes to CONSENT, each active club's shown marks. Hidden marks and a missing yes leave no trace (no club, no count). A
    club the reader is in is left out: its Heads see its marks whole in its Team, and the gap would tell them what was hidden."""
    if not uids:
        return {}
    out: dict[int, dict[int, dict]] = {}
    for r in rows(con, f"""SELECT k.user_id, k.org_id, k.quality, o.name, o.abbr FROM member_marks k JOIN orgs o ON o.id = k.org_id
            JOIN mark_consents c ON c.user_id = k.user_id AND c.version = ? AND c.yes = 1
            WHERE k.user_id IN ({_qs(uids)}) AND k.org_id != ? AND k.hidden = 0 AND o.status = 'active'
            AND k.org_id NOT IN (SELECT org_id FROM org_members WHERE user_id = ?) ORDER BY k.org_id, {_IN_ORDER}""", CONSENT, *uids, oid, reader):
        out.setdefault(r["user_id"], {}).setdefault(r["org_id"], {"org": r["org_id"], "club": r["abbr"] or r["name"], "marks": []})["marks"].append(r["quality"])
    return {u: list(x.values()) for u, x in out.items()}
