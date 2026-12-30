"""The host club's automatic guest seating at a roll call."""
from __future__ import annotations

import sqlite3

from .core import one


GUESTS_OK = frozenset({"cybersportkbtu"})


def team_guest(con, e: sqlite3.Row, uid: int) -> bool | None:
    """Whether a host member may get a guest seat from their own roll-call scan."""
    m = one(con, "SELECT role FROM org_members WHERE org_id = ? AND user_id = ?", e["org_id"], uid)
    if not m:
        return None
    # a team event (a tournament) is the club's members' to play in too (CyberSport's own play its cups), and so is an
    # online one: no door for them to work at (Dec 29, a chess club's own people couldn't enter its tournament)
    if e["team_max"] is not None or e["online"] is not None or one(con, "SELECT slug FROM orgs WHERE id = ?", e["org_id"])["slug"] in GUESTS_OK:
        return True
    return m["role"] in ("president", "vice") or bool(one(
        con, "SELECT 1 FROM team_asks WHERE event_id = ? AND user_id = ? AND status = 'yes'", e["id"], uid))

