"""Career recommendations for opted-in students with shared directions or a shared school."""
from __future__ import annotations

from . import pymk
from .account.badges import school_slug
from .core import ApiError, PERSON_COLS, Viewer, need_current_student, need_student, now, one, person_ref
from ..db import tx

CONSENT = "career_people4"  # 4: same-school students fill spare slots, a wider audience, so everyone agrees again
# Consent to programme matches only: still shown to and shown shared programmes, never schoolmates, until they agree to 4.
PROGRAMME_ONLY = "career_people3"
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
_CANDIDATES = """SELECT u.id, s.school FROM career_people c
    JOIN users u ON u.id = c.user_id JOIN students s ON s.user_id = u.id
    WHERE c.version IN (:consent, :programme) AND u.id != :viewer AND s.manual = 0
      AND u.can_friend = 1 AND u.banned_at IS NULL AND u.delete_at IS NULL"""


def browse(con, v: Viewer) -> dict:
    need_student(v)
    # Eligibility, exclusions and the resulting list must use the same snapshot.
    with tx(con, write=False):
        return _browse(con, v)


def _browse(con, v: Viewer) -> dict:
    me = one(con, """SELECT c.version, s.school, u.can_friend AND u.banned_at IS NULL AND u.delete_at IS NULL AS eligible
        FROM students s JOIN users u ON u.id = s.user_id
        LEFT JOIN career_people c ON c.user_id = s.user_id
        WHERE s.user_id = ? AND s.manual = 0""", v.id)
    chosen = {r[0] for r in con.execute("SELECT track FROM career_tracks WHERE user_id = ?", (v.id,))}
    selected = [track for track in TRACKS if track in chosen]
    eligible = bool(me and me["eligible"])
    active = bool(me and me["version"] in (CONSENT, PROGRAMME_ONLY) and selected)
    # current: the picker shows the current text again before a save moves a programme-only consent to CONSENT.
    result = {"selected": selected, "active": active, "current": bool(me and me["version"] == CONSENT),
              "hasPreference": bool(me and me["version"]), "eligible": eligible,
              "tracks": TRACKS, "consent": CONSENT, "people": []}
    if not eligible or not active:
        return result

    # Rank by overlap. Keep a result for each direction with a match, even if a different one fills the first eight.
    barred = {b if a == v.id else a for a, b in pymk.barred_pairs(con, v.id)}
    picks, covered = {}, set()
    allowed = set(selected)
    params = {"viewer": v.id, "consent": CONSENT, "programme": PROGRAMME_ONLY}
    for match in con.execute(f"""WITH eligible AS ({_CANDIDATES})
        SELECT e.id, GROUP_CONCAT(candidate.track) AS matches
        FROM career_tracks own JOIN career_tracks candidate ON candidate.track = own.track
        JOIN eligible e ON e.id = candidate.user_id
        WHERE own.user_id = :viewer GROUP BY e.id ORDER BY COUNT(*) DESC, e.id""", params):
        uid = match["id"]
        if uid in barred:
            continue
        overlap = allowed.intersection(match["matches"].split(","))
        if not overlap:
            continue
        if len(picks) < SHOWN or overlap - covered:
            picks[uid] = [track for track in selected if track in overlap]
            covered.update(overlap)
        if len(picks) >= SHOWN and covered == allowed:
            break

    # Only people who agreed to the wider text both see and are seen by schoolmates.
    if len(picks) < SHOWN and me["version"] == CONSENT and (school := school_slug(me["school"])):
        for uid, candidate_school in con.execute(_CANDIDATES + " AND c.version = :consent ORDER BY c.user_id", params):
            if uid in picks or uid in barred or school_slug(candidate_school) != school:
                continue
            picks[uid] = []
            if len(picks) == SHOWN:
                break
    if not picks:
        return result

    slots = ",".join("?" for _ in picks)
    profiles = {r["id"]: r for r in con.execute(f"""SELECT {PERSON_COLS}, s.course, s.school
        FROM users u JOIN students s ON s.user_id = u.id WHERE u.id IN ({slots})""", tuple(picks))}
    for uid, overlap in picks.items():
        row = profiles[uid]
        ref = person_ref(row)
        person = {key: ref[key] for key in ("id", "name", "avatar", "birthdayToday")}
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
