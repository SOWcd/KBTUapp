"""The assistant's campus and calendar (logic/assistant.py): the campus facts table, kept by the admin and moderators,
the map's rooms and its "free now" file, and the academic calendar's week and dates; each a fact line for the brief."""
from __future__ import annotations

import json
import math
import re
import time
from datetime import date, timedelta
from functools import cache
from pathlib import Path

from .core import PERSON, TZ, ApiError, Viewer, _qs, academic_year, now, person_ref, rows
from .clubs import SCHOOLS
from .oversight import _mod

ROOM = re.compile(r"^\d{1,3}[a-c]?$")
LANGS = {"ru": "Russian", "kk": "Kazakh", "en": "English"}


def _name(r, lang: str) -> str:
    """A campus fact's name in the student's language, else in English."""
    return (r[f"name_{lang}"] if lang in LANGS else None) or r["name_en"]


@cache
def school_keys() -> dict[str, frozenset[str]]:
    """Every way the app writes a school (slug, short, each language's name and abbreviation; the portal wrote the
    Russian ones), folded, to all of them: a dean's office keyed SITE finds the student whose school is written in Russian."""
    out: dict[str, frozenset[str]] = {}
    for s in SCHOOLS:
        keys = frozenset(x.casefold() for x in (s["slug"], s["short"], *(s[k][f] for k in LANGS for f in ("name", "abbr"))))
        out |= dict.fromkeys(keys, keys)
    return out

AWAY = re.compile("off campus|institut|\u0438\u043d\u0441\u0442\u0438\u0442\u0443\u0442", re.I)  # an office elsewhere (a dean's at the Bekturov institute): its room isn't the plan's


def where(r) -> str:
    """A campus fact's place: its room, its words, or both (a table row or its API shape)."""
    return ", ".join(x for x in (r["room"] and f"room {r['room']}", r["location"]) if x)


# The map's own room list (Uni-Q's plans, by floor 0-5: what the map searches, web CampusMap ROOMS); the image copies it to
# the same place (Dockerfile). A room the question names gets its floor from it, or "unknown": else the model guesses floors
# and wings from the digits ("404, floor 4, Independence hall's wing").
MAP_ROOMS = Path(__file__).parents[3] / "web/src/assets/map/uniq-rooms.json"
_LATIN = str.maketrans("\u0430\u0431\u0432\u0441", "abvc")  # Cyrillic a, b, v, s as the map writes them (web normRoom)
# a number of 1-3 digits standing alone, maybe with one letter; never a time, a date, a price or part of a longer number
ASKED = re.compile(r"(?<![\d:/-])(?<!\d[.,])0?(\d{1,3}[a-z\u0430-\u0433]?)(?![\d:/\w]|[.,]\d)", re.I)

# a wing's code with its floor ("TB1", "kb 2", Cyrillic too): its digit is no room
_CODE = re.compile("(?<![^\\W_])[t\u0442a\u0430p\u043fk\u043a][b\u0431f\u0444][ -]?\\d(?!\\w)", re.I)

# a letter apart at the question's end is the room's ("where is 305 a"): never 305 told instead
_APART = re.compile("(?<!\\d)(\\d{1,3}) ([a-cv\u0430-\u0432\u0441])(?=\\W*$)", re.I)


@cache
def map_floors() -> dict[str, int]:
    try:
        return {r.lower(): f for f, by in enumerate(json.loads(MAP_ROOMS.read_text())) for r in by}
    except OSError:  # no web tree next to the server: every room unknown, never guessed
        return {}


# The building's wings by their codes, each with its lowest and highest floor (evfields._CAMPUS_SIDES), and where each stands
# on the plan, floor by floor from its lowest (web lib/map.ts SIDE_POINTS: the stairs nearest that street)
WING_FLOORS = {"TB": (0, 5), "AB": (0, 4), "PF": (0, 4), "KB": (1, 4)}
WING_AT = {"TB": ((.515, .737), (.502, .756), (.505, .749), (.498, .745), (.496, .772), (.570, .777)),
           "AB": ((.250, .617), (.231, .619), (.226, .615), (.243, .620), (.256, .598)),
           "PF": ((.773, .622), (.764, .621), (.773, .617), (.758, .609), (.748, .618)),
           "KB": ((.234, .269), (.226, .251), (.247, .251), (.256, .235))}
WING_SIDE = {"TB": "Tole bi", "AB": "Abylai Khan", "PF": "Panfilov", "KB": "Kazybek bi"}
PLAN_AR = 5930 / 6613   # the plan's height to its width (assets/map/uniq-tiles.json)
CLEAR = 0.75            # a wing this much nearer than the next one is the room's; closer than that, it is between the two


@cache
def map_places() -> dict[str, tuple[float, float]]:
    """Where the plan prints each room's number: fractions of its width and height."""
    try:
        return {r.lower(): tuple(at[0]) for by in json.loads(MAP_ROOMS.read_text()) for r, at in by.items()}
    except OSError:
        return {}


@cache
def wing_of(room: str) -> tuple[str, ...]:
    """The wing a room of the plan stands in, by its place there, never by its digits: one code; two for a corner
    between wings; none for the middle block between the yards."""
    u, v = map_places()[room]
    if .33 < u < .67 and v < .7:
        return ()
    if u >= .67 and v < .3:  # the corner past Panfilov's stairs: Kazybek bi's are across the yard, near only as the crow flies
        return ("PF",)
    f = map_floors()[room]
    far = sorted((math.hypot(u - at[i][0], (v - at[i][1]) * PLAN_AR), c) for c, at in WING_AT.items() if f <= WING_FLOORS[c][1]
                 for i in [min(max(f - WING_FLOORS[c][0], 0), len(at) - 1)])
    return (far[0][1],) if len(far) == 1 or far[0][0] < CLEAR * far[1][0] else (far[0][1], far[1][1])


def wing_rooms(code: str, floor: int) -> list[str]:
    """A wing's rooms on a floor, in the order of their numbers."""
    return sorted((r for r, f in map_floors().items() if f == floor and wing_of(r) == (code,)), key=lambda r: (int(re.match(r"\d+", r)[0]), r))


def _stands(room: str) -> str:
    w = wing_of(room)
    return "the middle block between the yards" if not w else f"the {w[0]} wing ({WING_SIDE[w[0]]})" if len(w) == 1 else f"between the {w[0]} and {w[1]} wings"


# what the plan prints (assets/map/labels.json) and the students' Q&A says (kbtu-qa 34, 51, 58, 105, 179, 188, 189) without a room number
WINGS_SAID = ("Wings of the main building, as students write them with the floor (TB1 = the Tole bi wing, floor 1; in Cyrillic too): "
              + "; ".join(f"{c} {WING_SIDE[c]}, floors {lo}-{hi}" for c, (lo, hi) in WING_FLOORS.items())
              + ". Also there: the medical room TB3 (9:00-18:00, break 13:00-14:00); the Registrar's Office PF2; the lost and found, room 63 in KB2 (not numbered on the map); coat racks by Halyk "
              "Co-working and in AB1, PF1, KB1; coworkings Halyk (floor 1, the middle block), #2 (floor 2, by 726), AB1, AB4, PF1, PF4, "
              "KB0; printing in the library (158); sports at the dormitory, Islam Karimov 70. Food is sold in the canteen and in TB1 by the "
              "Tole bi entrance; other cafes aren't on the plan. Toilets, men's and women's: AB1, TB1, by Halyk Co-working (floor 1), AB2, AB3, AB4, PF3, PF4; "
              "women's only TB2; men's only PF2. "
              "The map opens by name too: canteen, Halyk Co-working, Independence Hall.")
# the route plan (map_graph_kbtu.json): floor 0's corridors are one piece with every wing's stairs, floor 1's go on to the PF wing alone
BASEMENT_WAY = ("The way from the canteen (floor 0) to any wing: along floor 0 to that wing's stairs, then up to the floor asked for "
                "(KB1: the Kazybek bi stairs, one floor up). "
                "From the Tole bi entrance: to the PF wing along floor 1; to the AB wing only along floor 0 or floor 3, then up or down that wing's "
                "stairs: floors 1 and 2 have no way through to it, so never say \"turn left\" there. By 156 stairs go to "
                "floors 0-5 and a lift to 1-5, but on floor 1 the corridor is shut past 151 and 152: from the Tole bi entrance to 156 go down "
                "to floor 0, along it to those stairs and up. On floor 2 they open only to 252, not into the AB wing. Floors 2 and 4 have no way across to PF either. The map draws the way.")
EMERGENCY = frozenset(("101", "102", "103", "104", "109", "111", "112", "150"))  # said alone, a phone number: our help card gives some
OFF_PLAN = {"63": "the lost and found, floor 2, the KB wing (Kazybek bi), up the stairs opposite Halyk Co-working; not numbered on the map"}  # kbtu-qa 58
SPOT_ROOMS = frozenset(("canteen", "halyk co-working", "independence hall"))  # places without a number the map opens by name
WING_ROOMS = frozenset(f"{c}{f}".lower() for c, (lo, hi) in WING_FLOORS.items() for f in range(lo, hi + 1))


def rooms_asked(q: str) -> tuple[str, set[str]]:
    """The rooms a question names, each with its floor and wing as the map has it or unknown (a fact line), and those that
    open on the map. ponytail: any lone short number counts ("3rd year" gives room 3's floor); the rule tells the model to
    use them only for a room's place."""
    got = list(dict.fromkeys(m.lower().translate(_LATIN) for m in ASKED.findall(_APART.sub(r"\1\2", _CODE.sub(" ", q)))))[:3]
    if not got:
        return "", set()
    fl = map_floors()
    said = [f"{r}: floor {fl[r]}{' (the basement)' if fl[r] == 0 else ''}, {_stands(r)}{'; also an emergency number, which a message of it alone means' if r in EMERGENCY else ''}" if r in fl else
            f"{r}: {OFF_PLAN[r]}" if r in OFF_PLAN else
            f"{r}: not on the app's map, its floor and place unknown (don't guess them; offer the map)" for r in got]
    return "Rooms the question names, as the app's map of the main building has them: " + "; ".join(said) + ".", {r for r in got if r in fl}


OFFICES = MAP_ROOMS.with_name("office-rooms.json")  # rooms with office hours, never called free (web freeRooms.ts)


def free_rooms(path: str) -> tuple[str, set[str]] | None:
    """The rooms with no class this hour and the next, by the map's "free now" file (teams.map_rooms): a fact line and
    the rooms. None where it can't say: no file, no teaching today (exams take rooms too), Sunday, the night."""
    from .teams import map_rooms
    local = time.gmtime(now() + TZ)
    h = local.tm_hour
    if local.tm_wday == 6 or not 8 <= h < 22 or not has_classes(None, time.strftime("%Y-%m-%d", local)):
        return None
    try:
        week, offices = map_rooms(path)["rooms"], set(json.loads(OFFICES.read_text()))
    except (ApiError, OSError, ValueError):
        return None
    fl, by = map_floors(), {}
    for r, days in week.items():
        if r in fl and r not in offices and not {h, h + 1} & set(days.get(str(local.tm_wday + 1), ())):
            by.setdefault(fl[r], []).append(r)
    said = "; ".join(f"floor {f}: {', '.join(sorted(by[f]))}" for f in sorted(by)) or "none"
    return ("Rooms with no class now and in the next hour (asked for a free room: name up to three, on the floor asked for, and say "
            f"it's by the timetable, so one may still be taken): {said}.", {r for rs in by.values() for r in rs})

def intake(s) -> int | None:
    """The year a student most likely entered, from their year of study (both already in the brief): a curriculum is
    the intake's."""
    return academic_year() - s["course"] + 1 if s and s["course"] else None

# The academic calendar the app shows (web lib/academic.ts reads the same file; the image copies it, Dockerfile):
# the teaching week as Me counts it and the rows still to come, each named as the app's English names them (acad.*).
ACADEMIC = Path(__file__).parents[3] / "web/src/lib/academic.json"
ACAD = {"schedule": "Timetable planning", "orientation": "Orientation, credit transfer, language test", "orient": "Orientation",
        "adddrop": "Add/drop", "study": "Classes", "late": "Late registration, paid", "withdraw": "Withdrawal from a course",
        "midterm": "Midterm", "holiday": "Public holiday", "regSpring": "Registration for the spring semester",
        "regYear": "Registration for next year", "reg": "Course registration", "exams": "Exams, finals", "break": "Break",
        "fx": "FX retakes", "final": "Final attestation, graduates", "practice": "Study practice and report defense",
        "thesis": "Dissertation, project: plagiarism check, reviews"}
WHO = {"ise": "ISE students", "site": "SITE students", "y1": "first-year students", "y12": "years 1-2", "y24": "years 2-4"}
YEARS = {"y1": (1,), "y12": (1, 2), "y24": (2, 3, 4)}
CAL_ROWS = 12


@cache
def calendar_terms() -> dict:
    try:
        return json.loads(ACADEMIC.read_text(encoding="utf-8"))
    except OSError:  # no web tree next to the server: no calendar line, never a guessed date
        return {}


def _calendar(s) -> tuple[list, bool]:
    """The student's own terms (master's by the ID's letter M) and whether they are ISE's."""
    return (calendar_terms().get("MASTER" if s and re.match(r"\d{2}M", s["student_id"] or "") else "TERMS", []),
            bool(s and s["school"] and s["school"].casefold() in school_keys().get("ise", {"ise"})))


def _own(x, key: str, ise: bool):
    """A term's row of this kind: ISE's own where it has one, else everyone's."""
    return (next((r for r in x["rows"] if ise and r["key"] == key and r.get("who") == "ise"), None)
            or next((r for r in x["rows"] if r["key"] == key and "who" not in r), None))


def has_classes(s, day: str) -> bool:
    """The timetable runs on `day` (YYYY-MM-DD): inside a term's "Classes" row (ISE's own where it has one) and not a
    day off (web lib/classes.ts, academic.ts teaching and noClasses). No calendar file: the week as it is."""
    cal = calendar_terms()
    if not cal:
        return True
    terms, ise = _calendar(s)
    inside = lambda at: at.split("/")[0] <= day <= at.split("/")[-1]  # noqa: E731
    off = cal["ONLINE"] + [r["at"] for x in terms for r in x["rows"] if r["key"] == "holiday" and "who" not in r]
    return any(r and inside(r["at"]) for r in (_own(x, "study", ise) for x in terms)) and not any(map(inside, off))


def my_terms(s) -> list[tuple[str, str, str, str]]:
    """The terms of the student's own calendar: each one's name ("2027-spring"), the day it begins (its timetable planning or
    its classes, whichever is earlier), its first and last day of classes."""
    terms, ise = _calendar(s)
    out = []
    for x in terms:
        study, plan = _own(x, "study", ise), _own(x, "schedule", ise)
        begins = min(r["at"].split("/")[0] for r in (study, plan) if r)
        out.append((f"{begins[:4]}-{x['key']}", begins, study["at"].split("/")[0], study["at"].split("/")[-1]))
    return out


def term_of(s, day: str) -> str:
    """The term `day` (YYYY-MM-DD) is in for this student: the last one that has begun (web academic.ts termOf). A saved
    week is that term's alone. No calendar file: always the first one kept, so nothing is ever hidden.
    shortcut: before the file's first term it is that term, so next year's calendar goes in once this one's summer is over."""
    terms = my_terms(s)
    return next((name for name, begins, *_ in reversed(terms) if begins <= day), terms[0][0] if terms else "2026-fall")


def no_classes(s, day: str, term: str) -> dict[str, tuple[str, str]]:
    """Between terms on `day`: what the calendar still holds for this student before classes, each its first and last day:
    "exams", "break", and "study", the next term's classes. Empty while classes run, or with no calendar. The summer term
    is only for those whose saved week (`term`) is summer's: it is by choice."""
    named = [(name, a, b, x) for (name, _, a, b), x in zip(my_terms(s), _calendar(s)[0])]
    if any(a <= day <= b for _, a, b, _ in named):
        return {}
    mine = [n for n in named if n[3]["key"] != "summer" or n[0] == term]
    ise, out = _calendar(s)[1], {}
    if last := next((x for _, a, _, x in reversed(mine) if a < day), None):
        for key in ("exams", "break"):
            r = _own(last, key, ise) or next((r for r in last["rows"] if r["key"] == key and s and s["course"] in YEARS.get(r.get("who"), ())), None)
            if r and r["at"].split("/")[-1] >= day:
                out[key] = (r["at"].split("/")[0], r["at"].split("/")[-1])
    if ahead := next(((a, b) for _, a, b, _ in mine if a > day), None):
        out["study"] = ahead
    return out


def past_rooms(updated: str) -> bool:
    """A "free now" file read from the timetable of a term that is over (by ISE's calendar, the first to turn): its rooms are
    no longer known to be free."""
    turn = lambda day: term_of({"student_id": None, "school": "ise"}, day)  # noqa: E731
    return turn(updated[:10]) != turn(time.strftime("%Y-%m-%d", time.gmtime(now() + TZ)))


def calendar_facts(s, today: str) -> str:
    """The calendar line for this student (`today` as YYYY-MM-DD in Almaty): master's by the ID's letter M (web
    termsOf), rows for another school or year left out where theirs is known."""
    master = bool(s and re.match(r"\d{2}M", s["student_id"] or ""))
    terms = calendar_terms().get("MASTER" if master else "TERMS")
    if not terms:
        return ""
    span = lambda r: ((a := r["at"].split("/"))[0] or a[-1], a[-1])  # noqa: E731 ("/to": until)
    school = s["school"].casefold() if s and s["school"] else None
    course = s["course"] if s else None

    def theirs(who: str | None) -> bool:
        if who is None or (school is None if who in ("ise", "site") else course is None):
            return True  # everyone's, or the student's school/year unknown: kept, marked whose it is
        if who in ("ise", "site"):
            return school in school_keys().get(who, {who})
        return course in YEARS[who]

    def own(r) -> bool:  # a row for the student's own school or year, known to be theirs
        return "who" in r and (school if r["who"] in ("ise", "site") else course) is not None and theirs(r["who"])

    # ISE's exams, break and term are its own: the everyone's row of the same term and kind isn't the student's then
    terms = [{**x, "rows": [r for r in x["rows"] if "who" in r or not any(own(o) and o["key"] == r["key"] for o in x["rows"])]}
             for x in terms]
    week = "not in a teaching term"
    for x in terms:  # web semester(): week 1 holds the first day of classes, counted Monday to Sunday, to the exams' last day
        row = lambda k: next((r for r in x["rows"] if r["key"] == k and ("who" not in r or own(r))), None)  # noqa: E731,B023
        if x["key"] == "summer" or not (study := row("study")) or not (exams := row("exams")):
            continue
        a, b = span(study)
        if a <= today <= span(exams)[1]:
            mon = date.fromisoformat(a) - timedelta(days=date.fromisoformat(a).weekday())
            wk = lambda d: (date.fromisoformat(d) - mon).days // 7 + 1  # noqa: E731
            week = f"teaching week {min(wk(b), wk(today))} of {wk(b)}" + (", classes are over" if today > b else "")
    rows_ = sorted(((x["key"], r) for x in terms for r in x["rows"] if span(r)[1] >= today and theirs(r.get("who"))), key=lambda r: span(r[1])[0])
    # the next CAL_ROWS, and past them each term's next of each kind ("when is the spring session?" asked in November)
    rows_ = [r for i, (t, r) in enumerate(rows_) if i < CAL_ROWS or all((u, o["key"]) != (t, r["key"]) for u, o in rows_[:i])]
    said = [f"{ACAD.get(r['key'], r['key'])}{' (' + WHO[r['who']] + ')' if r.get('who') else ''} "
            + (f"until {span(r)[1]}" if r["at"].startswith("/") else span(r)[0] if span(r)[0] == span(r)[1] else f"{span(r)[0]} to {span(r)[1]}")
            for r in rows_]
    return (f"Academic calendar (theirs, as the app shows it): today is {today}, {week}. "
            f"Now and next: {'; '.join(said) or 'nothing more this academic year'}.")


# ------------------------------------------------------------ the campus facts, kept current
# The places the assistant knows are a table, not a list in the code that goes out of date (seeded from one):
# a place's names in three languages and what students call it, its room or words for where, a dean's office's school;
# "checked" once someone has looked on campus. Kept by hand: `admin places` lists it.

STALE = 180 * 86400     # not checked for this long, or never (the seeded ones): to look at again
_COLS = {"kind": "kind", "code": "code", "nameEn": "name_en", "nameRu": "name_ru", "nameKk": "name_kk", "aliases": "aliases",  # API key: column
         "room": "room", "location": "location", "school": "school"}


def places(con, v: Viewer) -> list[dict]:
    """The campus facts for the admin and moderators: deans' offices, the university's offices, the places."""
    _mod(v)
    got = rows(con, "SELECT * FROM campus_places ORDER BY kind, id")
    ids = list({r["updated_by"] for r in got} - {None})
    by = {p["id"]: person_ref(p) for p in rows(con, f"{PERSON} WHERE u.id IN ({_qs(ids)})", *ids)} if ids else {}
    return [{"id": r["id"], **{k: r[c] for k, c in _COLS.items()}, "verifiedAt": r["verified_at"],
             "stale": r["verified_at"] is None or r["verified_at"] < now() - STALE, "updatedAt": r["updated_at"], "updatedBy": by.get(r["updated_by"])}
            for r in got]
