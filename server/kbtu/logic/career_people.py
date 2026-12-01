"""Career recommendations between students who separately chose to share overlapping directions."""
from __future__ import annotations

from . import pymk
from .core import ApiError, PERSON_COLS, Viewer, need_current_student, need_student, now, one, person_ref
from ..db import tx

CONSENT = "career_people3"
# IDs in web/src/lib/i18n/cvPrograms.ts. Names are translated in the picker.
TRACKS = (
    "site-automation", "site-information-systems", "site-computer-technology", "site-it-management", "site-robotics",
    "site-data-science", "site-games", "seogi-petroleum", "seogi-uranium", "seogi-upc", "sg-exploration",
    "sg-geoinformatics", "bs-management", "bs-finance", "bs-accounting", "bs-marketing", "bs-entrepreneurship",
    "bs-business-management", "bs-ai", "bs-administration", "ise-economics", "ise-finance", "ise-information-systems",
    "ise-modeling", "ise-computational-economics", "ise-uol-data", "ise-uol-mathematics", "sam-modeling",
    "kma-navigation", "kma-marine-engineering", "kma-electrical", "sce-organic-chemistry", "smsgt-materials", "law-digital",
)
SHOWN = 8


def browse(con, v: Viewer) -> dict:
    need_student(v)
    # Eligibility, exclusions and the resulting list must use the same snapshot.
    with tx(con, write=False):
        return _browse(con, v)


def _browse(con, v: Viewer) -> dict:
    me = one(con, """SELECT c.version, u.can_friend AND u.banned_at IS NULL AND u.delete_at IS NULL AS eligible
        FROM students s JOIN users u ON u.id = s.user_id
        LEFT JOIN career_people c ON c.user_id = s.user_id
        WHERE s.user_id = ? AND s.manual = 0""", v.id)
    chosen = {r[0] for r in con.execute("SELECT track FROM career_tracks WHERE user_id = ?", (v.id,))}
    selected = [track for track in TRACKS if track in chosen]
    eligible = bool(me and me["eligible"])
    active = bool(me and me["version"] == CONSENT and selected)
    result = {"selected": selected, "active": active, "hasPreference": bool(me and me["version"]), "eligible": eligible,
              "tracks": TRACKS, "consent": CONSENT, "people": []}
    if not eligible or not active:
        return result

    # Rank by overlap. Keep a result for each direction with a match, even if a different one fills the first eight.
    barred = pymk.barred_pairs(con, v.id)
    picks, covered = {}, set()
    allowed = set(selected)
    for match in con.execute("""SELECT u.id, GROUP_CONCAT(candidate.track) AS matches
        FROM career_tracks own JOIN career_tracks candidate ON candidate.track = own.track
        JOIN career_people c ON c.user_id = candidate.user_id
        JOIN users u ON u.id = c.user_id JOIN students s ON s.user_id = u.id
        WHERE own.user_id = ? AND c.version = ? AND u.id != own.user_id AND s.manual = 0
          AND u.can_friend = 1 AND u.banned_at IS NULL AND u.delete_at IS NULL
        GROUP BY u.id ORDER BY COUNT(*) DESC, u.id""", (v.id, CONSENT)):
        uid = match["id"]
        if (min(v.id, uid), max(v.id, uid)) in barred:
            continue
        overlap = allowed.intersection(match["matches"].split(","))
        if not overlap:
            continue
        if len(picks) < SHOWN or overlap - covered:
            picks[uid] = [track for track in selected if track in overlap]
            covered.update(overlap)
        if len(picks) >= SHOWN and covered == allowed:
            break
    if not picks:
        return result

    slots = ",".join("?" for _ in picks)
    profiles = {r["id"]: r for r in con.execute(f"""SELECT {PERSON_COLS}, s.course, s.school
        FROM users u JOIN students s ON s.user_id = u.id WHERE u.id IN ({slots})""", tuple(picks))}
    for uid, overlap in picks.items():
        row = profiles[uid]
        ref = person_ref(row)
        person = {key: ref[key] for key in ("id", "name", "avatar")}
        if not ref["nick"] and "i18n" in ref:
            person["i18n"] = ref["i18n"]
        result["people"].append({"person": person, "course": row["course"], "school": row["school"], "matches": overlap})
    return result


def change(con, v: Viewer, body: dict) -> dict:
    need_student(v)
    selected = body.get("selected")
    if not isinstance(selected, list) or len(selected) > len(TRACKS) or any(not isinstance(track, str) or track not in TRACKS for track in selected):
        raise ApiError("bad_input")
    wanted = set(selected)
    with tx(con):
        need_current_student(con, v)
        if not wanted:
            con.execute("DELETE FROM career_people WHERE user_id = ?", (v.id,))
        else:
            if body.get("consent") != CONSENT:
                raise ApiError("bad_input")
            if not one(con, "SELECT 1 FROM users WHERE id = ? AND can_friend = 1 AND banned_at IS NULL AND delete_at IS NULL", v.id):
                raise ApiError("forbidden")
            before = {r[0] for r in con.execute("SELECT track FROM career_tracks WHERE user_id = ?", (v.id,))}
            old = one(con, "SELECT version FROM career_people WHERE user_id = ?", v.id)
            if before != wanted or not old or old["version"] != CONSENT:
                con.execute("""INSERT INTO career_people (user_id, version, at) VALUES (?, ?, ?)
                    ON CONFLICT(user_id) DO UPDATE SET version = excluded.version, at = excluded.at""",
                    (v.id, CONSENT, now()))
                con.execute("DELETE FROM career_tracks WHERE user_id = ?", (v.id,))
                con.executemany("INSERT INTO career_tracks (user_id, track) VALUES (?, ?)", ((v.id, track) for track in wanted))
    return browse(con, v)
