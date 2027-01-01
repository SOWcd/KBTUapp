"""My class schedule from the portal's page: matching a new week against the saved one, its names by language."""
from __future__ import annotations

import json
import re
import time
from collections import Counter
from itertools import combinations
from math import comb

from ... import portal
from ...db import tx
from .. import core
from ..core import ApiError, Viewer, _qs, one, rows


def class_ends(hm: str) -> str:
    """When a class really ends: the portal gives the hour's slot ("14:00-15:00"), a class lasts 50 minutes of it:
    an end on the hour is ten minutes earlier. Any other end is the portal's own."""
    h, m = hm.split(":")
    return f"{int(h) - 1:02d}:50" if m == "00" and int(h) else hm


KEEP_PAST = 14 * 86400  # a past term's week, hidden from the student's own switch day, is deleted this long after it


def _day(ts: int) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(ts + core.TZ))


def my_term(con, uid: int) -> str:
    """The term it is for this student today (assistant_campus.term_of): the one a week saved now is for."""
    from ..assistant_campus import term_of
    return term_of(one(con, "SELECT student_id, school FROM students WHERE user_id = ?", uid), _day(core.now()))


def _rank(term: str) -> tuple[str, int]:
    return term[:4], ("spring", "summer", "fall").index(term[5:])


def forget_past_weeks(con) -> None:
    """Nightly: the weeks of terms that ended for their student KEEP_PAST ago or earlier. A week the previous image wrote (no
    term) first gets the one it is shown as, once: it ends with that term."""
    from ..assistant_campus import term_of
    day = _day(core.now() - KEEP_PAST)
    gone = [(r["user_id"], r["term"]) for r in rows(con, """SELECT DISTINCT c.user_id, c.term, s.student_id, s.school
        FROM schedule_classes c LEFT JOIN students s ON s.user_id = c.user_id WHERE c.term IS NOT NULL""") if _rank(r["term"]) < _rank(term_of(r, day))]
    bare = [(my_term(con, r["user_id"]), r["user_id"]) for r in rows(con, "SELECT DISTINCT user_id FROM schedule_classes WHERE term IS NULL")]
    with tx(con):
        con.executemany("UPDATE schedule_classes SET term = ? WHERE user_id = ? AND term IS NULL", bare)
        con.executemany("DELETE FROM schedule_classes WHERE user_id = ? AND term = ?", gone)


def my_week(con, uid: int) -> tuple[str, list]:
    """My saved week and the term it is for: this one, or the next, sent early. A past term's is none. A student has one week
    at a time, so the previous image (it knows no terms) reads and replaces exactly it; one that image wrote has no term: this one."""
    term, saved = my_term(con, uid), rows(con, "SELECT * FROM schedule_classes WHERE user_id = ? ORDER BY weekday, begins, id", uid)
    of = saved[0]["term"] or term if saved else term
    return (of, saved) if _rank(of) >= _rank(term) else (term, [])


def _slots(week) -> set:
    """A week's days, times and rooms, the same in every language of the page ("Online", a room with no number, is a word)."""
    return {(c["weekday"], c["begins"], c["ends"], _room(c) if re.search(r"\d", _room(c)) else "") for c in week}


def week_terms(con, uid: int, dates: list[str], lessons: list) -> tuple[str, str | None]:
    """The term a portal page is for, and the other one it may be for (None: no doubt). The dates over its days say it when
    classes run that week. Else (a week between terms, no dates, or a past term's saved week under a new term's dates): the
    saved week's term when it is that very week, else today's: from Jan 1 spring, before the student's own switch day too."""
    from ..assistant_campus import my_terms
    terms, today = my_terms(one(con, "SELECT student_id, school FROM students WHERE user_id = ?", uid)), _day(core.now())
    told = next((name for name, _, a, b in terms if any(a <= d <= b for d in dates)), None)
    saved = rows(con, "SELECT * FROM schedule_classes WHERE user_id = ?", uid)
    of = saved[0]["term"] if saved and _slots(saved) == _slots(vars(x) for x in lessons if x.weekday < 7) else None
    if told and not (of and _rank(of) < _rank(told)):
        return told, None
    term = of or max(my_term(con, uid), f"{today[:4]}-spring", key=_rank)
    i = next((i for i, x in enumerate(terms) if x[0] == term), None)
    if i is None:
        return term, None
    i += 1 if today > terms[i][3] else -1  # its classes are over: the next one, else the one before
    return term, terms[i][0] if 0 <= i < len(terms) else None


def schedule(con, v: Viewer) -> list[dict]:
    if not v.student:
        return []
    term, got = my_week(con, v.id)
    return [{"weekday": c["weekday"], "begins": c["begins"], "ends": c["ends"] if c["exact_end"] else class_ends(c["ends"]), "subject": c["subject"], "kind": c["kind"],
             "room": c["room"], "teacher": c["teacher"], "names": n or None, "term": term} for c, n in zip(got, _names(got)[1])]


def _names(saved) -> tuple[list[dict], list[dict]]:
    """Each saved class's names by language, decoded once: (stored, shown). A week the bot saved before it kept them
    has its subject alone: shown also names it in the language its letters tell (portal.guess_lang), the same for the
    whole week (one page). The guess is for showing and matching only, never written: a wrong one would stick."""
    stored = [json.loads(c["names"]) if c["names"] else {} for c in saved]
    shown = [dict(n) for n in stored]
    bare = [(c["subject"], n) for c, n in zip(saved, shown) if c["subject"] not in n.values()]
    if lang := portal.guess_lang([s for s, _ in bare]):
        for s, n in bare:
            n.setdefault(lang, s)
    return stored, shown


def sched_langs(names: list[dict]) -> list[str]:
    """The languages a week is in: those at least half its classes have a name in (a class new in the last page has
    that page's alone)."""
    return [x for x in ("ru", "kk", "en") if names and 2 * sum(x in n for n in names) >= len(names)]


def _at(c: dict) -> int:
    """A class's start in minutes from Monday 00:00."""
    h, m = c["begins"].split(":")
    return (c["weekday"] * 24 + int(h)) * 60 + int(m)


def _room(c: dict) -> str:
    return (c["room"] or "").strip().casefold()


def _who(c: dict) -> str:
    """The teacher as the page in any language writes them, down to the consonants of each name (Akhmetov A. and its
    Cyrillic spelling: "mtv"; TRANSLIT, then kh = h, ts = c, q = k, j = zh, x = ks; vowels, y and h out, a doubled
    letter once); "" without one."""
    words = re.findall(r"[a-z]{2,}", (c["teacher"] or "").lower().translate(TRANSLIT))
    bones = (re.sub(r"(.)\1+", r"\1", re.sub(r"[aeiouyh]", "", w.replace("kh", "h").replace("ts", "c").replace("q", "k")
                                                                .replace("j", "zh").replace("x", "ks"))) for w in words)
    return " ".join(sorted({b for b in bones if b}))


def _initial(c: dict) -> str:
    """The teacher's first initial, one letter for the spellings of both alphabets (Y and E, never I; K, Q and Kh); "" without one."""
    m = re.search(r"\b[a-z]\b", (c["teacher"] or "").lower().translate(TRANSLIT))
    return m[0].translate(str.maketrans("yqhjwc", "ekkzvs")) if m else ""


# How a new page's class finds itself among the saved ones, tier by tier, each class taken once. By its name in the
# page's language, when the saved class has one: the same class; then moved within its day or to another room; then to
# another day. A class with no name in that language (a page in a new language: other words, no course code) by its
# place and its teacher (a course dropped and another taken in its slot, a new semester: another teacher), never
# without one, nor with another initial (Ivanov A. and Ivanov B.): day, time,
# kind, room; then another room at the same time; then another time on its day in its room.
# By place only a class alone with its key in both weeks pairs (two of one teacher's in one room on one day: course A
# swapped for B would take A's names); what could go two ways pairs none: a wrong name is worse than one in another
# language. ponytail: a teacher spelt apart in Latin and Cyrillic beyond _who's rules, or missing, carries no names
# over (the safe side); one course swapped for another of the same teacher, room and day, the only one there, does
_BY_NAME = (lambda c: (c["weekday"], c["begins"], c["ends"], c["kind"], _room(c), c["name"]),
            lambda c: (c["weekday"], c["kind"], c["name"]),
            lambda c: (c["kind"], c["name"]))
_BY_PLACE = (lambda c: (c["weekday"], c["begins"], c["ends"], c["kind"], _room(c), c["who"]),
             lambda c: (c["weekday"], c["begins"], c["ends"], c["kind"], c["who"]),
             lambda c: (c["weekday"], c["kind"], _room(c), c["who"]))
WEEK_MOST = 60  # the resulting saved week, including days retained by a picture import
PAIR_MAX = 200  # ways to pair one group weighed at most (a real group has 1-4 classes)


def _pair(old: list[dict], new: list[dict]) -> list[tuple[dict, dict]]:
    """One group's saved and new classes by name (each in the week's order) paired in that order, the fewest minutes
    moved: the bigger side's extra ones stay unpaired; more ways than PAIR_MAX (a made-up page) in order (the same
    names either way)."""
    few, many = sorted((old, new), key=len)
    keep = (min(combinations(many, len(few)), key=lambda k: sum(abs(_at(a) - _at(b)) for a, b in zip(few, k)))
            if comb(len(many), len(few)) <= PAIR_MAX else many)
    return [(a, b) if few is old else (b, a) for a, b in zip(few, keep)]


def save_schedule(con, uid: int, lessons: list, lang: str | None = None, *, tg_id: int | None = None, term: str | None = None,
                  other: str | None = None, pick: bool = False, pick_at: int = 0, days: set[int] | None = None) -> dict | None:
    """A week from the portal's page (portal.Lesson): the truth about times, rooms and which classes there are, so it
    replaces the student's rows, while each class keeps the names earlier pages in other languages gave it and gets this
    page's (`lang`, by its day names; None: matched as its words' letters tell, with nothing written under a guess).
    Matched outside the write lock, written in one short transaction (matching can hold it for seconds);
    None when the student is gone meanwhile. What changed, for the bot's answer: the page's language, the week's
    languages before and after, classes added, removed and moved. It is `term`'s (week_terms; None: the current one), matched
    with that term's rows alone; {"old": True} and nothing saved when that term is over or a later one's week is here.
    `other`: the page may be for this term instead; an earlier one, and the page shares under half of the saved week: old too,
    so a guess never replaces a good week. `pick`: the student named the term; the week this very page made under the other
    one is taken back. `days`: the lessons are of these weekdays alone (pictures of some days): `term`'s saved classes on the
    other days stay, and a lesson put on one of them joins it."""
    term = term or my_term(con, uid)
    lessons = [x for x in lessons if x.weekday < 7]  # no Sunday classes (the online duplicates)
    page = _slots(map(vars, lessons))

    def match() -> tuple[list, bool, tuple | None, list]:
        """My saved week, whether it is this very page's, what to save (None: the page is a past term's), the classes that stay."""
        of, week = my_week(con, uid)
        stay = [c for c in week if c["weekday"] not in days] if days is not None and of == term else []
        had: dict[tuple, set[tuple]] = {}
        for c in stay:
            had.setdefault((c["weekday"], c["begins"], c["ends"], c["subject"]), set()).add((c["kind"], c["room"], c["teacher"]))
        fresh = []
        for x in lessons:
            details = had.get((x.weekday, x.begins, x.ends, x.subject))
            if details is None:
                fresh.append(x)
            elif details != {(x.kind, x.room, x.teacher)}:
                raise ApiError("conflict", "class_conflict")  # explicitly include this day in the replacement before changing it
        # A builder week is never the portal upload a correction button can take back.
        same = not any(c["exact_end"] for c in week) and _slots(week) == page
        if _rank(term) < _rank(my_term(con, uid) if pick and same else of):
            return week, same, None, stay
        res = _merge([c for c in week if c not in stay] if of == term or pick and same else [], fresh, lang)
        doubt = other and not pick and not same and _rank(other) < _rank(term)
        return week, same, None if doubt and 2 * res[0]["removed"] > res[0]["was"] else res, stay
    week, same, res, stay = match()
    with tx(con):
        if tg_id is not None and not one(con, "SELECT 1 FROM users WHERE id = ? AND tg_id = ?", uid, tg_id):
            return None  # the bot's download or matching overlapped an account recovery
        if not one(con, "SELECT 1 FROM students WHERE user_id = ? AND manual = 0", uid):
            return None  # the account (or its KBTU sign-in) deleted while the page was matched: its week doesn't come back
        # A past builder week is hidden by my_week but still stored until retention removes it.
        # Photo saves check their reservation's schedule revision under this transaction instead.
        if pick and days is None and one(con, """SELECT 1 FROM schedule_classes WHERE user_id = ? AND exact_end = 1
                AND (applied_at IS NULL OR applied_at >= ?) LIMIT 1""", uid, pick_at):
            return {"old": True}
        if my_week(con, uid)[1] != week:  # another page landed meanwhile: matched again (the caps keep it short)
            week, same, res, stay = match()
        if res and days is not None and len(stay) + len(res[1]) > WEEK_MOST:
            raise ApiError("bad_input", "week_limit")
        if res or pick and same:
            con.execute(f"DELETE FROM schedule_classes WHERE user_id = ? AND id NOT IN ({_qs(stay)})", (uid, *(c["id"] for c in stay)))
        if not res:
            return {"old": True}
        got, new, names = res
        con.executemany("""INSERT INTO schedule_classes (user_id, weekday, begins, ends, subject, code, kind, room, teacher, names, term)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", [(uid, x["weekday"], x["begins"], x["ends"], x["subject"], x.get("code"), x["kind"],
                                                         x["room"], x["teacher"], json.dumps(n, ensure_ascii=False) if n else None, term)
                                                        for x, n in zip(new, names)])
    return got


def _merge(saved, lessons: list, lang: str | None) -> tuple[dict, list[dict], list[dict]]:
    """save_schedule's matching, no database: what changed, the new classes, each one's names."""
    page, lang = lang, lang or portal.guess_lang([x.subject for x in lessons])
    stored, shown = _names(saved)
    old = [{**c, "known": n, "stored": s, "name": n.get(lang)} for c, n, s in zip(map(dict, saved), shown, stored)]
    new = sorted(({**vars(x), "name": x.subject} for x in lessons), key=_at)
    for c in old + new:
        c["who"] = _who(c)
    for keys, among in ((_BY_NAME, old), (_BY_PLACE, [o for o in old if o["name"] is None and o["who"]])):
        for key in keys:
            groups: dict = {}
            for o in among:
                if not o.get("taken"):
                    groups.setdefault(key(o), ([], []))[0].append(o)
            for x in new:
                if "was" not in x and key(x) in groups:
                    groups[key(x)][1].append(x)
            if keys is _BY_PLACE:  # alone with its key in both whole weeks, taken or not
                alone = [{k for k, n in Counter(map(key, side)).items() if n == 1} for side in (old, new)]
                groups = {k: g for k, g in groups.items() if k in alone[0] and k in alone[1]}
            for o, x in (p for g in groups.values() if g[0] and g[1] for p in (_pair(*g) if keys is _BY_NAME else zip(*g))):
                if keys is _BY_PLACE and _initial(o) and _initial(x) and _initial(o) != _initial(x):
                    continue
                o["taken"], x["was"] = True, o
    names = [{**(x["was"]["stored"] if "was" in x else {}), **({page: x["subject"]} if page else {})} for x in new]
    kept = [x for x in new if "was" in x]
    return {"lang": page, "was": len(old), "had": sched_langs([o["known"] for o in old]), "has": sched_langs(names), "added": len(new) - len(kept),
            "removed": len(old) - len(kept), "moved": sum(1 for x in kept if (_at(x), class_ends(x["ends"]) if x["was"].get("exact_end") else x["ends"], _room(x))
                != (_at(x["was"]), x["was"]["ends"], _room(x["was"])))}, new, names


def drop_my_schedule(con, v: Viewer) -> None:
    """My week deleted (the Week sheet). These rows are all of it: the names ride in them, the page sent to the bot is
    never kept, the assistant reads the rows live. A guest has none, as with the GET."""
    if v.student:
        with tx(con):
            con.execute("DELETE FROM schedule_classes WHERE user_id = ?", (v.id,))
            con.execute("UPDATE timetable_reads SET draft = NULL, pending = 0 WHERE user_id = ?", (v.id,))  # pictures read and not saved (timetable_photo.py)


# Last: the package's other areas first, so all its names exist before any other domain loads (as when it
# was one module), then the other domains: they import this package too, and each needs the other's names
# only when a function runs
from . import badges, consents, deletion, journal, me_page, prefill, settings, signin  # noqa: E402,F401
from ..orgnames import TRANSLIT  # noqa: E402
