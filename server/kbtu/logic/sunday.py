"""The "Sunday at KBTU" award: KBTU is shut on Sundays, and who is inside anyway proves it by the phone's location, sent
once by a tap. The coordinates are checked here and forgotten: never a row, a log line or an error's words. Kept: the
consent (its version and time), the day's count of tries, and the award's own date."""
from __future__ import annotations

import math

from ..db import tx
from . import core
from .core import ApiError, Viewer, need_student, one
from .profiles import unlocked

CONSENT = "geo1"     # the card's words (web sun.consentText) and the privacy policy's clause; reworded: a new version
A_DAY = 10
ACCURACY_M = 50
# the main building's outer walls, Tole bi 59, (lat, lon); its courtyards count as inside.
# (c) OpenStreetMap contributors (ODbL), relation 3206854
WALLS = (
    (43.2552629, 76.9425357), (43.2553974, 76.9425174), (43.2555566, 76.9424958), (43.2556968, 76.9424768), (43.2562115, 76.942407),
    (43.2562271, 76.9426172), (43.2561401, 76.9426293), (43.2558552, 76.9426687), (43.2558661, 76.9428248), (43.255877, 76.9429809),
    (43.255947, 76.9429717), (43.256017, 76.9429625), (43.2560888, 76.9429531), (43.256097, 76.9430791), (43.2561052, 76.9432052),
    (43.2560311, 76.943215), (43.2558942, 76.9432331), (43.2559056, 76.9433919), (43.2559169, 76.9435506), (43.2560564, 76.9435296),
    (43.256196, 76.9435085), (43.2562865, 76.9434949), (43.2563013, 76.9437084), (43.2562295, 76.9437191), (43.2558097, 76.9437817),
    (43.2556468, 76.943806), (43.2554938, 76.9438288), (43.2553519, 76.94385), (43.2553382, 76.9436346), (43.2552925, 76.9436409),
    (43.2552869, 76.9435644), (43.2552245, 76.943573), (43.2551977, 76.9432058), (43.2551709, 76.9428386), (43.2552406, 76.942829),
    (43.2552347, 76.9427475), (43.2552776, 76.9427416),
)


def inside(lat: float, lon: float) -> bool:
    """Ray casting: an odd number of walls east of the point."""
    odd = False
    for (a, b), (c, d) in zip(WALLS, WALLS[1:] + WALLS[:1]):
        if (a > lat) != (c > lat) and lon < b + (lat - a) * (d - b) / (c - a):
            odd = not odd
    return odd


def near(lat: float, lon: float, metres: float) -> bool:
    """A wall within `metres` of the point (the ground taken as flat, a degree of latitude is 111,320 m)."""
    kx = 111320 * math.cos(math.radians(WALLS[0][0]))
    pts = [((b - lon) * kx, (a - lat) * 111320) for a, b in WALLS]
    for (x, y), (u, w) in zip(pts, pts[1:] + pts[:1]):
        dx, dy = u - x, w - y
        k = max(0, min(1, -(x * dx + y * dy) / (dx * dx + dy * dy)))
        if math.hypot(x + k * dx, y + k * dy) <= metres:
            return True
    return False


def _number(x: object) -> bool:
    return type(x) in (int, float) and abs(x) <= 1e6  # NaN fails it too


def here(con, v: Viewer, body: dict) -> list[dict]:
    """The tap "I'm at KBTU": the award, once; what the app hasn't celebrated yet comes back, as anthem_heard's."""
    need_student(v)
    lat, lon, acc = (body.get(k) for k in ("lat", "lon", "acc"))
    if not _number(lat) or not _number(lon) or acc is not None and not _number(acc):
        raise ApiError("bad_input")
    if body.get("consent") != CONSENT:
        raise ApiError("forbidden", "geo_consent")  # never "consent": the app reads that as the policy's own gate
    t = core.now()
    day = core.day_of(t)
    if (day + 3) % 7 != 6:  # day 0 was a Thursday; Monday is 0
        raise ApiError("closed", "sunday")
    with tx(con):
        r = one(con, "SELECT tries FROM sunday_tries WHERE user_id = ? AND day = ?", v.id, day)
        tries = r["tries"] if r else 0
        if tries >= A_DAY:
            raise ApiError("rate_limited", "sunday")
        con.execute("INSERT OR REPLACE INTO sunday_tries (user_id, consent, consent_at, day, tries) VALUES (?, ?, ?, ?, ?)",
                    (v.id, CONSENT, t, day, tries + 1))
    if acc is None or not 0 <= acc <= ACCURACY_M:
        raise ApiError("conflict", "accuracy")
    if not inside(lat, lon) and not near(lat, lon, acc):  # indoors the point drifts: the phone's own error counts for it
        raise ApiError("conflict", "outside")
    with tx(con):
        if not one(con, "SELECT 1 FROM achievement_grants WHERE user_id = ? AND code = 'sunday'", v.id):
            con.execute("INSERT INTO achievement_grants (user_id, code, created_at) VALUES (?, 'sunday', ?)", (v.id, t))
            con.execute("""INSERT INTO achievement_levels (user_id, code, level, reached_at) VALUES (?, 'sunday', 1, ?)
                ON CONFLICT (user_id, code) DO UPDATE SET level = MAX(level, 1)""", (v.id, t))
    return unlocked(con, v)
