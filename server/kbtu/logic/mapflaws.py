"""The map's flaws, marked in the app (endless small mistakes, and screenshots bloat the work): a long
press on the plan, a line of text, and the spot lands in the admin's list with its floor and plan units. The app's staff
mark 200 a day each; students three, with the forum's switch (its policy section covers it). Fixed ones go 30 days after;
unresolved ones go 180 days after submission."""
from __future__ import annotations

import math
import re

from ..db import tx
from .core import ApiError, Viewer, _admin, need_student, now, one, rows

A_DAY, A_DAY_STUDENT = 200, 3  # owner Dec 8: he marks many flaws in one walk; students stay capped
KEEP = 30 * 86400
OPEN_KEEP = 180 * 86400
_CTRL = re.compile("[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")


def report(con, v: Viewer, body: dict, student: bool = False) -> None:
    """student: not the team (the route has checked the forum's switch and the consent)."""
    need_student(v)
    # control and bidi characters out: the notes are printed raw in the admin's terminal (`admin mapflaws`)
    ver, floor = body.get("ver"), body.get("floor")
    text = " ".join(_CTRL.sub(" ", str(body.get("body") or "")).split())
    try:
        u, w = float(body["u"]), float(body["v"])
        px, py = (float(body["px"]), float(body["py"])) if body.get("px") is not None else (None, None)
    except (KeyError, TypeError, ValueError):
        raise ApiError("bad_input") from None
    if ver not in ("main", "old", "kbtu") or not isinstance(floor, int) or isinstance(floor, bool) or not 0 <= floor <= 5 \
            or not (0 <= u <= 1 and 0 <= w <= 1) or not 2 <= len(text) <= 300 \
            or px is not None and not (math.isfinite(px) and math.isfinite(py)):
        raise ApiError("bad_input")
    with tx(con):  # the count and the insert as one: parallel taps can't pass the day's limit
        at, limit = now(), A_DAY_STUDENT if student else A_DAY
        if one(con, "SELECT COUNT(*) FROM map_flaws WHERE user_id = ? AND created_at > ?", v.id, at - 86400)[0] >= limit:
            # Enough reports must age out to leave a slot, even if a team member now has the student cap.
            retry = one(con, """SELECT created_at FROM map_flaws WHERE user_id = ? AND created_at > ?
                ORDER BY created_at DESC LIMIT 1 OFFSET ?""", v.id, at - 86400, limit - 1)[0] + 86400
            raise ApiError("rate_limited", "map_flaws_daily", {"retry": retry})
        con.execute("INSERT INTO map_flaws (user_id, ver, floor, u, v, px, py, body, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (v.id, ver, floor, u, w, px, py, text, at))


def listing(con, v: Viewer) -> list[dict]:
    """The admin's list: open ones first, oldest first, then the last fixed ones."""
    _admin(v)
    return [{"id": r["id"], "ver": r["ver"], "floor": r["floor"], "u": r["u"], "v": r["v"], "px": r["px"], "py": r["py"], "body": r["body"],
             "at": r["created_at"], "done": r["done_at"]} for r in rows(con, """SELECT * FROM map_flaws
        ORDER BY done_at IS NOT NULL, CASE WHEN done_at IS NULL THEN created_at ELSE -done_at END LIMIT 200""")]


def mine(con, v: Viewer) -> list[dict]:
    """My own open flaws, as pins on the map (where I already marked them); never anyone else's."""
    need_student(v)
    return [{"id": r["id"], "ver": r["ver"], "floor": r["floor"], "u": r["u"], "v": r["v"], "px": r["px"], "py": r["py"], "body": r["body"]}
            for r in rows(con, "SELECT * FROM map_flaws WHERE user_id = ? AND done_at IS NULL ORDER BY id LIMIT 100", v.id)]


def done(con, v: Viewer, fid: int, on: object = True) -> None:
    _admin(v)
    if not con.execute("UPDATE map_flaws SET done_at = ? WHERE id = ?", (now() if on is not False else None, fid)).rowcount:
        raise ApiError("not_found")


def sweep(con) -> None:
    con.execute("DELETE FROM map_flaws WHERE done_at <= ? OR (done_at IS NULL AND created_at <= ?)",
                (now() - KEEP, now() - OPEN_KEEP))
