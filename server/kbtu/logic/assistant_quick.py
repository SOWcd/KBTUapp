"""What the assistant answers at once, with no model, no documents and none of the day's 30: small talk, the student's own
profile, a wing of the building, a room, a place (words and patterns: texts/kri.py). Only a message that is wholly one of
these; anything more ("hi, I feel awful", "is 305 free?") goes to the model. Never once the conversation held distress.
The profile's facts (name, clubs, tickets, awards) and, between terms, the dates and the first class go into the text
here, between invisible marks: the app sends them back in the conversation's history, and redact() takes them out before
any model reads it or a thumbs-down is stored."""
from __future__ import annotations

import random
import re
import time
import unicodedata
from collections.abc import Callable
from datetime import date, timedelta
from functools import cache

from .. import swear
from ..texts import kri
from .assistant_campus import (AWAY, EMERGENCY, ROOM, WING_FLOORS, _LATIN, has_classes, map_floors, no_classes, school_keys, term_of, wing_of,
                               wing_rooms)
from .assistant_quota import _burst
from .clubs import SCHOOLS
from .core import TZ, Viewer, now, one, rows

MARK, END = "\u2063", "\u2064"        # invisible, round what is filled in: a model's own are stripped (_answer_text), so it can't forge them
OWN = re.compile(r"\[(NAME|CLUBS|TICKETS|BADGES|CLASSES)(?:[ :]+(\d{4}-\d\d-\d\d))?\]", re.I)  # [CLASSES 2027-01-08]: that day's
_HELD = re.compile(f"{MARK}[^{END}]*{END}?|(?<![^{MARK}{END}])[^{MARK}{END}]*{END}")  # a cut one: to the text's end, or from its start (looked for from there alone: from each letter, a long text took minutes)
MOST = 6                              # clubs or awards named in a line; the rest as a number
SMALL = ("hello", "how", "thanks", "bye", "ok", "who", "can", "rude")  # never after distress, nor beside a sad face
# small talk only beside a face or sign known to be a happy one ("thanks" with a crying face is the model's), never a sad smiley
HAPPY = set("\U0001f600\U0001f601\U0001f602\U0001f603\U0001f604\U0001f605\U0001f606\U0001f609\U0001f60a\U0001f60b\U0001f60d\U0001f60e\U0001f60f\U0001f61b"
            "\U0001f61c\U0001f607\U0001f642\U0001f643\U0001f618\U0001f917\U0001f923\U0001f929\U0001f970\U0001f973\u263a\u2764\U0001f499\U0001f49a\U0001f49b"
            "\U0001f49c\U0001f9e1\U0001faf6\U0001f44b\U0001f44c\U0001f44d\U0001f44f\U0001f64c\U0001f64f\U0001f91d\U0001f91f\U0001f4aa\u270c\U0001f525\u2728\U0001f389"
            "\U0001f4af\u2705\u2714")
GRIEF = set("\U0001f622\U0001f62d\U0001f61e\U0001f614\U0001f61f\U0001f641\u2639\U0001f623\U0001f616\U0001f62b\U0001f629\U0001f97a\U0001f63f\U0001f494\U0001f625"
            "\U0001f630\U0001f628\U0001f613\U0001f62a\U0001f940\U0001f5a4\U0001f631")
_SAD = re.compile("[:;=]['\u2019]?-?[(\\[/|]|[)\\]]-?['\u2019]?[:;=]|\\(\\W*$")
AMOUNT = re.compile("\\d\\s*[%$\u20ac\u20b8\u20bd\u00a3+]|[$\u20ac\u20b8\u20bd\u00a3+]\\s*\\d")  # "100%", "300$": no room; fold() drops the sign


def _sad(s: str) -> bool:
    return bool(_SAD.search(s)) or any(unicodedata.category(c) == "So" and c not in HAPPY and c != "\u2116" for c in s)


ADMIN = re.compile(r"46[2-8]|47[1-6]|41[6-8]")  # the administration's rooms, as the map says (web lib/map.ts adminZone)


def redact(text: str) -> str:
    """A text without what fill() put in it."""
    return _HELD.sub("(hidden)", text)


def fold(s: str) -> str:
    """Lower case, no punctuation or emoji, a letter run cut ("hiiii"), single spaces."""
    s = re.sub("['\u2019\u02bc`]", "", s.casefold().replace("\u0451", "\u0435"))
    s = " ".join(re.sub(r"([^\W\d_])\1{2,}", r"\1", re.sub(r"[\W_]+", " ", s)).split())
    # "332 a" is room 332a, not 332 and a word
    return re.sub(r"\b0?(\d{1,3}) ([a-cv\u0430-\u0432\u0441])(?= |$)", lambda m: m[1] + m[2] if (m[1] + m[2]).translate(_LATIN) in map_floors() else m[0], s)


@cache
def _ends(kind: str, lang: str) -> tuple[re.Pattern, re.Pattern]:
    words = "|".join(sorted(getattr(kri, kind)[lang].split("|"), key=len, reverse=True))
    return re.compile(rf"^(?:{words})(?= |$) ?"), re.compile(rf"(?:^| )(?:{words})$")


def _cut(q: str, kind: str) -> tuple[str, str | None]:
    """The text without such words at both ends, and the language of the first one cut."""
    said = None
    while q:
        for lang in kri.LANGS:
            head, tail = _ends(kind, lang)
            rest = tail.sub("", head.sub("", q, count=1), count=1).strip()
            if rest != q:
                q, said = rest, said or lang
                break
        else:
            break
    return q, said


def _is(table: dict[str, str], q: str) -> str | None:
    return next((lang for lang in kri.LANGS if re.fullmatch(table[lang], q)), None)


def _rude(q: str) -> str | None:
    if at := _is(kri.RUDE_SAID, q):
        return at
    words = q.split()
    for lang, (core, near, aim) in kri.RUDE.items():
        hit = lambda p: any(re.fullmatch(p, w) for w in words)  # noqa: E731,B023
        if all(re.fullmatch(f"{core}|{near}", w) for w in words) and hit(core) and hit(aim):
            return lang
    return None


@cache
def _rude_words() -> tuple[re.Pattern, re.Pattern]:
    cores = "|".join([kri.RUDE_MORE, *(core for core, _, _ in kri.RUDE.values())])
    return re.compile(cores), re.compile("|".join([kri.RUDE_ROUND, *kri.FILLER.values(), *(near for _, near, _ in kri.RUDE.values())]))


def aside(q: str) -> bool:
    """A line that asks nothing: rude words alone, or no words at all ("...", a face). Its answer is one short line, and the
    question before it stays answered. Never "???" (it asks about the answer), nor what may be about the student: a sad face, "me", "so stupid" with nobody named."""
    if _SAD.search(q) or GRIEF & set(q):
        return False
    core, near = _rude_words()
    words = [(w, bool(core.fullmatch(w) or swear.find(w))) for w in fold(q).split()]
    if not words:
        return bool(q) and "?" not in q
    if not any(bad for _, bad in words) or not all(bad or near.fullmatch(w) for w, bad in words):
        return False
    return len(words) == 1 or any(re.fullmatch(kri.RUDE_MORE, w) or swear.find(w) or any(re.fullmatch(aim, w) for _, _, aim in kri.RUDE.values())
                                  for w, _ in words)


def hard(past: list) -> bool:
    """The student spoke of something hard in this conversation: the model reads all of it, whatever comes next."""
    said = [m["text"] for m in past if isinstance(m, dict) and m.get("role") == "user" and isinstance(m.get("text"), str)]
    return any(_SAD.search(x) or GRIEF & set(x) or re.search(kri.HARD, x.casefold()) for x in said)


def _wing(q: str) -> tuple[str, int | None] | None:
    """The wing (and floor) a text is, whole: "TB1", "tole bi 1", "floor 1 of kb"; two letters of mixed alphabets too."""
    m = re.fullmatch(rf"(?:(?P<a>\d) ?{kri.FLOOR} )?(?P<w>.+?)(?: ?(?P<b>\d)(?: ?{kri.FLOOR})?)?", re.sub(kri.WING_WORD, "", q))
    if not m:
        return None
    floor, word = m["a"] or m["b"], m["w"]
    code = None
    if re.fullmatch(r"\w \w", word):  # "T B 1"
        word = word.replace(" ", "")
    if len(word) == 2:
        code = kri.WING_OF.get(word)
        if not code and word.isalpha() and sum(c.isascii() for c in word) == 1:  # one letter of each alphabet
            code = kri.WING_OF.get(word.translate(kri.LOOKALIKE))
    code = code or next((c for c, (names, _, _) in kri.WINGS.items() if re.fullmatch(names, word)), None)
    return (code, int(floor) if floor else None) if code else None


def _pick(lines: tuple[str, ...], said: list[str]) -> str:
    """A line not yet said in this conversation; all said: the one said longest ago."""
    mask = lambda x: OWN.sub("#", x)  # noqa: E731
    was = [_HELD.sub("#", x) for x in said]
    fresh = [x for x in lines if mask(x) not in was]
    return random.choice(fresh) if fresh else min(lines, key=lambda x: len(was) - was[::-1].index(mask(x)))


def _place(room: str, lang: str) -> str:
    """Where in the building the plan has a room's number: its wing, the corner of two, or the middle block."""
    w, t = wing_of(room), kri.SAID[lang]
    if len(w) == 2:
        return t["corner"].format(a=kri.CODES[lang][w[0]], b=kri.CODES[lang][w[1]])
    return t["in"].format(c=kri.CODES[lang][w[0]], s=kri.STREETS[lang][w[0]]) if w else t["mid"]


def _way(code: str, floor: int | None, lang: str) -> str:
    """How to walk in to a wing's floor (None: to the wing) from the street."""
    t = kri.WAY[lang]
    door = kri.DOOR_FLOOR[code]
    up = "." if floor in (door, None) else t["down" if floor < door else "up"].format(f=floor)
    return t[code] + (t["over"][floor] if code == "AB" else up) + (t["late"] if code == "KB" else t["pf_late"] if code == "PF" else "") \
        + (f"\n{t['sunday']}" if time.gmtime(now() + TZ).tm_wday == 6 else "")


def _room(room: str, lang: str, said: list[str], name: str = "", also: str = "") -> dict:
    f, w, t = map_floors()[room], wing_of(room), kri.SAID[lang]
    heads = tuple(x.format(n=name, r=also or room, f=f, w=_place(room, lang)) for x in t["place" if name else "room"])
    way = _way(w[0], f, lang) if len(w) == 1 else ""
    text = _pick(tuple("\n".join(x for x in (h, t["admin"] if ADMIN.fullmatch(room) else "", way) if x) for h in heads), said)
    return {"text": text, "actions": [{"type": "map", "room": room}]}


def _known_room(r) -> list[str]:
    """A fact's rooms ("400A/403") as the plan has them; none when they aren't plainly rooms of the main building."""
    if not r or AWAY.search(r["location"] or ""):
        return []
    parts = (r["room"] or "").lower().split("/")
    return [x for x in parts if x in map_floors()] if all(ROOM.match(x) for x in parts) else []


def _side(con, code: str, floor: int | None, lang: str, said: list[str]) -> dict:
    lo, hi = WING_FLOORS[code]
    t, c, s = kri.SAID[lang], kri.CODES[lang][code], kri.STREETS[lang][code]
    if floor is None:
        one_ = max(lo, 1)
        return {"text": t["side"].format(c=c, s=s, lo=lo, hi=hi, one=one_) + (f"\n{t['kb0']}" if code == "KB" else "") + f"\n{_way(code, None, lang)}", "actions": [{"type": "map", "room": f"{code}{one_}"}]}
    here = wing_rooms(code, floor)
    if (code, floor) == ("KB", 0):
        return {"text": t["kb0"], "actions": [{"type": "map"}]}
    if not lo <= floor <= hi:
        return {"text": t["no_floor"].format(c=c, f=floor, lo=lo, hi=hi), "actions": [{"type": "map", "room": f"{code}{hi}"}]}
    named = [f"{kri.PLACE_NAMES[r['code']][lang]} ({x[0]})" for r in rows(con, "SELECT code, room, location FROM campus_places WHERE kind != 'dean' ORDER BY id")
             if r["code"] in kri.PLACE_NAMES and (x := [y for y in _known_room(r) if y in here])][:3]
    named += [kri.HERE[f"{code}{floor}"][lang]] if f"{code}{floor}" in kri.HERE else []
    fact = t["here"].format(x=", ".join(named)) if named else t["eg"].format(x=", ".join(here[::max(1, len(here) // 3)][:3])) if here else ""
    text = _pick(tuple("\n".join(x for x in (h.format(c=c, f=floor, s=s), fact, _way(code, floor, lang)) if x) for h in t["wing"]), said)
    return {"text": text, "actions": [{"type": "map", "room": f"{code}{floor}"}]}


def _building(con, v: Viewer, q: str, raw: str, asked: str | None, lang: str, said: list[str], distress: bool = False) -> dict | None:
    if w := _wing(q):
        lo, hi = WING_FLOORS[w[0]]
        return None if distress and w[1] is not None and not lo <= w[1] <= hi else _side(con, *w, lang, said)
    if re.search(rf"\b(?:{kri.DEFINE})\b", raw):  # "what is accounting", "what does 100 mean"
        return None
    m = re.fullmatch(rf"(?:(?:{kri.ROOM}) )?0?(?P<n>\d{{1,3}}) ?(?P<x>{kri.LETTER})?(?: (?:{kri.ROOM}))?", q)
    if m:
        room = (m["n"] + (m["x"] or "")).translate(_LATIN)
        where = re.search(rf"\b(?:{kri.WHERE}|{kri.ROOM})\b", raw)
        # "to 100", "it's 100", "100 k": a number, not a place; so is 112 alone, and any number alone after distress
        if not where and (distress or room in EMERGENCY or raw != q and all(w in kri.SMALL_WORDS or w[0].isdigit() for w in raw.split())):
            return None
        if room in map_floors() and (where or len(m["n"]) == 3):
            return _room(room, lang, said)
        if where and room in kri.OFF_PLAN:
            _, text, open_ = kri.SPOTS[kri.OFF_PLAN[room]]
            return {"text": text[lang], "actions": [{"type": "map", "room": r} for r in open_]}
        return None  # a bare number, or a room the plan doesn't number: an office or the Q&A may know it, so the model's
    for code, (names, text, open_) in () if distress else kri.SPOTS.items():  # their lines joke
        if (len(q) > 2 or re.search(rf"\b(?:{kri.WHERE})\b", raw)) and (re.fullmatch(names, q) or re.fullmatch(names, raw)):
            return {"text": text[lang], "actions": [{"type": "map", "room": r} for r in open_]}
    for code, names in kri.PLACES.items():
        if re.fullmatch(names, q):
            r = one(con, "SELECT room, location FROM campus_places WHERE code = ?", code)
            got = _known_room(r)
            return _room(got[0], lang, said, kri.PLACE_NAMES[code][lang]) if got else None
    for code, (names, room) in kri.PLAN_ROOMS.items():
        if re.fullmatch(names, q) and room in map_floors():
            return _room(room, lang, said, kri.PLAN_NAMES[code][lang])
    if re.fullmatch(kri.DEAN, q):
        school = (one(con, "SELECT school FROM students WHERE user_id = ?", v.id) or [None])[0]
        if not school:
            return {"text": kri.SAID[lang]["dean0"], "actions": [{"type": "settings", "kind": "school"}]}
        mine = school_keys().get(school.casefold(), {school.casefold()})
        r = next((r for r in rows(con, "SELECT * FROM campus_places WHERE kind = 'dean' AND school IS NOT NULL") if r["school"].casefold() in mine), None)
        if not (got := _known_room(r)):
            return None
        near = [x for x in got if (map_floors()[x], wing_of(x)) == (map_floors()[got[0]], wing_of(got[0]))]
        out = _room(got[0], lang, said, kri.SAID[lang]["dean"].format(n=_school(school, lang)), ", ".join(near))
        for x in (far := [x for x in got if x not in near]):
            out["text"] += "\n" + kri.SAID[lang]["also"].format(r=x, f=map_floors()[x], w=_place(x, lang))
        return {**out, "actions": (out["actions"] + [{"type": "map", "room": x} for x in far])[:3]}
    return None


def _school(school: str, lang: str) -> str:
    keys = school_keys().get(school.casefold(), ())
    return next((s[lang]["abbr"] or s["short"] for s in SCHOOLS if s["slug"].casefold() in keys), school)


# ------------------------------------------------------------ the student's own facts
def _clubs(con, uid: int) -> list[str]:
    return [r["name"] for r in rows(con, """SELECT o.name FROM org_members m JOIN orgs o ON o.id = m.org_id
        WHERE m.user_id = ? AND o.status = 'active' ORDER BY m.joined_at""", uid)]


def _tickets(con, uid: int, lang: str) -> list[str]:
    from ..texts import MONTHS
    from .core import NO_END
    out = []
    for e in rows(con, """SELECT e.title, e.starts_at FROM registrations r JOIN events e ON e.id = r.event_id WHERE r.user_id = ?
            AND r.status = 'going' AND e.status = 'published' AND COALESCE(e.ends_at, e.starts_at + ?) > ? ORDER BY e.starts_at LIMIT 3""", uid, NO_END, now()):
        t = time.gmtime(e["starts_at"] + TZ)
        out.append(f"{e['title']}, {t.tm_mday} {MONTHS[lang][t.tm_mon - 1]}, {t.tm_hour}:{t.tm_min:02}")
    return out


def _badges(con, uid: int, lang: str) -> list[str]:
    from ..texts import ACH_NAMES
    from .medals_levels import achievements
    got = [ACH_NAMES[lang][a["code"]] for a in achievements(con, uid) if a["level"] and a["code"] in ACH_NAMES[lang]]
    return got + [r["badge_name"] for r in rows(con, """SELECT e.badge_name FROM registrations r JOIN events e ON e.id = r.event_id
        WHERE r.user_id = ? AND r.checked_in_at IS NOT NULL AND e.badge_name IS NOT NULL ORDER BY e.starts_at DESC""", uid)]


def _classes(con, uid: int, lang: str) -> list[str]:
    """Between terms: what goes on and when classes begin, by the academic calendar; then the coming term's first class."""
    from ..texts import MONTHS
    from .account import my_week
    s = one(con, "SELECT school, course, student_id FROM students WHERE user_id = ?", uid)
    term, week = my_week(con, uid)
    today = date.fromisoformat(time.strftime("%Y-%m-%d", time.gmtime(now() + TZ)))
    off = no_classes(s, str(today), term) or no_classes(s, str(today + timedelta(days=1)), term)
    if not off:
        return []
    t = kri.CLASSES[lang]
    said = lambda d: f"{d.day} {MONTHS[lang][d.month - 1]}"  # noqa: E731
    bits = []
    for kind, (a, b) in off.items():
        a, b = date.fromisoformat(a), date.fromisoformat(b)
        key = kind if a > today else f"{kind}_on"
        if kind == "break" and "study" not in off:  # no next classes to name: the break's own end
            key += "_till"
        bits.append(t[key].format(a=said(a), b=said(b)))
    out = [t["none"].format(", ".join(bits))]
    if "study" in off:
        start = date.fromisoformat(off["study"][0])
        ahead = (start + timedelta(days=i) for i in range(14)) if term == term_of(s, str(start)) else ()
        d, c = next(((d, c) for d in ahead if has_classes(s, str(d)) for c in week if c["weekday"] == d.isoweekday()), (None, None))
        out.append(t["first"].format(day=t["days"].split()[d.weekday()], date=said(d), begins=c["begins"], subject=c["subject"])
                   + (t["room"].format(c["room"]) if c["room"] else "") + "." if c else t["unknown"])
    return out


def _day(con, uid: int, day: date, lang: str) -> list[str]:
    """One day's classes (a day after tomorrow never goes to the model: our server writes them in), by the calendar too."""
    from ..texts import MONTHS
    from .account import class_ends, my_week
    s = one(con, "SELECT school, course, student_id FROM students WHERE user_id = ?", uid)
    term, week = my_week(con, uid)
    t = kri.CLASSES[lang]
    head = {"day": t["days"].split()[day.weekday()], "date": f"{day.day} {MONTHS[lang][day.month - 1]}"}
    if not week:
        return [t["unknown"]]
    if not has_classes(s, str(day)):
        return [t["free"].format(**head)]
    if term_of(s, str(day)) != term:
        return [t["other"].format(**head)]
    got = [c for c in week if c["weekday"] == day.isoweekday()]
    return [t["on"].format(**head), *(f"{c['begins']}-{c['ends'] if c['exact_end'] else class_ends(c['ends'])} {c['subject']}"
                                      + (t["room"].format(c["room"]) if c["room"] else "") for c in got)] if got else [t["free"].format(**head)]


def own(con, v: Viewer, kind: str, lang: str, day: str | None = None) -> list[str]:
    """One of the student's own facts, read by their own id alone; day: [CLASSES YYYY-MM-DD]'s date."""
    try:
        on = date.fromisoformat(day) if kind == "CLASSES" and day else None
    except ValueError:
        on = None
    if on:
        got = _day(con, v.id, on, lang)
    elif kind == "NAME":
        r = one(con, "SELECT first_name, first_lat FROM students WHERE user_id = ?", v.id)
        got = [(lang == "en" and r["first_lat"] or r["first_name"]) if r else ""]
    else:
        got = _clubs(con, v.id) if kind == "CLUBS" else _tickets(con, v.id, lang) if kind == "TICKETS" else \
            _classes(con, v.id, lang) if kind == "CLASSES" else _badges(con, v.id, lang)
    return [y for x in got if (y := " ".join(x.replace(MARK, "").replace(END, "").split()))]


def filler(con, v: Viewer, lang: str) -> Callable[[str], str]:
    """Puts the student's own facts where a text says [NAME], [CLUBS], [TICKETS], [BADGES], [CLASSES] or [CLASSES YYYY-MM-DD], each between marks; each read
    at most once (an answer on its way is filled again with every piece of it)."""
    read = cache(lambda kind, day: own(con, v, kind, lang, day))

    def put(m: re.Match) -> str:
        kind = m[1].upper()
        got = read(kind, m[2])
        if not got:
            return "" if kind == "NAME" else f"{MARK}{kri.MINE[lang]['none']}{END}"
        more = [kri.MINE[lang]["more"].format(n=len(got) - MOST)] if len(got) > MOST else []
        return f"{MARK}{(chr(10) if kind in ('TICKETS', 'CLASSES') else ', ').join(got[:MOST] + more)}{END}"

    def fill(text: str) -> str:
        out = OWN.sub(put, text)
        return out if MARK in out or out == text else re.sub(r"^[,.!] *|,? +(?=[!.,?])", "", out)  # no name: its comma goes too
    return fill


def _mine(con, v: Viewer, kind: str, lang: str) -> dict:
    t = kri.MINE[lang]
    if kind == "me":
        s = one(con, "SELECT school, course FROM students WHERE user_id = ?", v.id)
        bits = [t["me"], s and s["course"] and t["year"].format(n=s["course"]), s and s["school"] and _school(s["school"], lang)]
        return {"text": ", ".join(b for b in bits if b) + f".\n{t['knows']}", "actions": [{"type": "profile"}]}
    has = own(con, v, kind.upper(), lang)
    return {"text": t[kind] if has else f"{MARK}{t[kind + '0']}{END}",  # "none" is theirs too: out of the history
             "actions": [{"type": {"clubs": "clubs", "tickets": "tickets" if has else "afisha", "badges": "awards"}[kind]}]}


def quick(con, v: Viewer, body: dict, lang: str, *, campus_map: bool = True) -> dict | None:
    """The answer at once, or None: the model's. `quick` tells the app there was nothing to think about."""
    q0 = body.get("q")
    past = body.get("history") or []
    if not isinstance(q0, str) or len(q0) > 120 or not isinstance(past, list) or AMOUNT.search(q0) or not _burst(("quick", v.id), 40, 600):
        return None
    said = [x for x in body.get("said") or [] if isinstance(x, str)] if isinstance(body.get("said"), list) else []
    # a model's own question ("Which programme?") came last: "accounting", "KB", "ok" answer it (a line of ours is in `said`)
    last = past[-1] if past and isinstance(past[-1], dict) and past[-1].get("role") == "assistant" else {}
    # its "?" may stand before the source's line
    replying = "?" in str(last.get("text") or "") and last["text"] not in said
    said = [*(m["text"] for m in past if isinstance(m, dict) and m.get("role") == "assistant" and isinstance(m.get("text"), str)), *said][-60:]
    lang = lang if lang in kri.LANGS else "ru"
    whole = fold(q0)
    if re.search(r"\b\d{1,3} [a-cv\u0430-\u0432\u0441]$", whole):  # "305 a" that the plan lacks: never 305 instead
        return None
    q = _cut(whole, "FILLER")[0] or whole
    # "hi, where is 305": the greeting goes, the matter stays
    m = next((m for x in (kri.HELLO, kri.THANKS) for p in x.values() if (m := re.match(rf"(?:{p}) (?=\S)", q))), None)
    rest = _cut(q[m.end():], "FILLER")[0] if m else ""
    out = None
    for x in dict.fromkeys((q, rest)):
        if x and (out := _one(con, v, x, lang, said, body.get("supportOffered") is True or _sad(q0), campus_map, replying)):
            break
    if not out:
        return None
    out, lang = out
    return {**out, "text": filler(con, v, lang)(out["text"]), "quick": True}


def _one(con, v: Viewer, q: str, lang: str, said: list[str], distress: bool, campus_map: bool, replying: bool) -> tuple[dict, str] | None:
    for kind in ("contacts",) if distress else ("name", "contacts", "me", "clubs", "tickets", "badges"):  # the rest have jokes in them
        if at := _is(getattr(kri, kind.upper()), q):
            if kind in ("name", "contacts"):
                return {"text": _pick(kri.LINES[kind][at], said), "actions": [{"type": "profile"}] if kind == "contacts" else []}, at
            return _mine(con, v, kind, at), at
    for kind in () if distress else (x for x in SMALL if x != "ok" or not replying):
        if at := _rude(q) if kind == "rude" else _is(getattr(kri, kind.upper()), q):
            return {"text": _pick(kri.LINES[kind][at], said), "actions": [{"type": "map"}, {"type": "afisha"}, {"type": "timetable"}] if kind == "can" else []}, at
    if not campus_map:
        return None
    rest, asked = _cut(q, "ASK")
    # a reply to its question is a place only when it asks for one: "on 120" may be a score
    got = rest and (not replying or re.search(rf"\b(?:{kri.WHERE}|{kri.DEFINE})\b", q)) and _building(con, v, rest, q, asked, asked or lang, said, distress)
    return (got, asked or lang) if got else None
