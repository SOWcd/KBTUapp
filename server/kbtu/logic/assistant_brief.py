"""The assistant's brief (logic/assistant.py): the facts one student's question is answered from (their classes, the
coming public events, the clubs, the campus), the card they asked from, and their own club's Studio; with the rooms,
events and clubs a button may open."""
from __future__ import annotations

import json
import re
import time
import calendar

from .core import RANK, TZ, ApiError, Viewer, _qs, club_rights, now, one, rows
from .clubs import shown_links
from .assistant_campus import AWAY, ROOM, _name, calendar_facts, has_classes, intake, no_classes, school_keys, term_of, where

CLUBS_MAX, CLUBS_MORE = 5000, 2000  # a question about which clubs: their own list, then the rest of it by name and state alone
CLUBS_HEAD = "The clubs of the app"   # its first words: with them the model gets the rule for such answers (assistant.CLUBS_RULE)
PICTURES = "screenshots of the portal's timetable, picked under the timetable button or sent to the app's bot, then checked and saved; or "
Q_MAX = 300               # a question's length, kept in feedback at most this
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
FACTS_MAX, CARD_MAX = 6000, 2000   # the data message's bound: the brief, then the page the student asked from


# a question about the student's classes, about events, about clubs (stems, ru, kk, en): which reading it is told of
_ABOUT = {
    "places": re.compile(r"\b(\u0433\u0434\u0435|\u049b\u0430\u0439\u0434\u0430|where|dean|\u0434\u0435\u043a\u0430\u043d|\u043a\u0430\u0431\u0438\u043d\u0435\u0442|\u0430\u0443\u0434\u0438\u0442|\u044d\u0442\u0430\u0436|\u049b\u0430\u0431\u0430\u0442|\u043a\u0430\u043a (\u043f\u0440\u043e\u0439\u0442\u0438|\u0434\u043e\u0439\u0442\u0438|\u043f\u043e\u043f\u0430\u0441\u0442\u044c)|room|floor|(get|way) to)", re.I),
    "timetable": re.compile(r"\b(\u043f\u0430\u0440(\u0430|\u044b|\u0443|\u0435)?\b|\u0440\u0430\u0441\u043f\u0438\u0441|\u0437\u0430\u043d\u044f\u0442|\u0443\u0440\u043e\u043a|\u043b\u0435\u043a\u0446\u0438|\u0441\u0430\u0431\u0430[\u0493\u049b]|\u043a\u0435\u0441\u0442\u0435|class|lesson|lecture|timetable|schedule)", re.I),
    "events": re.compile(r"\b(\u0441\u043e\u0431\u044b\u0442|\u0438\u0432\u0435\u043d\u0442|\u043c\u0435\u0440\u043e\u043f\u0440|\u0430\u0444\u0438\u0448|\u0431\u0438\u043b\u0435\u0442|\u0456\u0441[- ]\u0448\u0430\u0440|event|ticket|tonight|this week|what'?s on)", re.I),
    "clubs": re.compile(r"\b(\u043a\u043b\u0443\u0431|\u043a\u0440\u0443\u0436\u043e\u043a|\u04af\u0439\u0456\u0440\u043c\u0435|club|society)", re.I),
}

# which clubs: a word of recruiting, or of clubs as such; not one club by its name (its page answers), nor how to create one
_RECRUIT = re.compile(r"\b(\u043d\u0430\u0431\u0438\u0440\u0430(\u0435\u0442|\u044e\u0442)|\u043d\u0430\u0431\u043e\u0440(\u044b|\u0430|\u043e\u0432)?\b|\u0432\u0441\u0442\u0443\u043f\u0438\u0442\u044c|\u043a\u0430\u0441\u0442\u0438\u043d\u0433|\u043c\u04af\u0448\u0435 \u0431\u043e\u043b|\u043c\u04af\u0448\u0435 \u049b\u0430\u0431\u044b\u043b\u0434\u0430|recruit|casting)", re.I)
_CREATE = re.compile(r"\b(\u0441\u043e\u0437\u0434\u0430|\u043e\u0441\u043d\u043e\u0432\u0430\u0442\u044c|\u043e\u0442\u043a\u0440\u044b\u0442\u044c|\u049b\u04b1\u0440|\u0430\u0448\u0443|\u0430\u0448\u049b|create|start|found|set up)", re.I)
_WHICH = re.compile(r"\b(\u043a\u0430\u043a(\u043e\u0439|\u0438\u0435|\u0438\u0445|\u043e\u043c)|\u049b\u0430\u043d\u0434\u0430\u0439|\u049b\u0430\u0439|which|what|any)\b", re.I)


def _one_line(x: str) -> str:
    return " ".join(x.split())


def _mentioned(q: str, *names: str | None) -> bool:
    """Whether a text says one of these names. Two Latin letters only as written in capitals: a club's "TO" or "IT" is an
    English word too, and "how do I get to 180" isn't about it."""
    words = lambda s: " " + " ".join(re.findall(r"\w+", s.casefold())) + " "  # noqa: E731
    return any(name and words(name).strip() and words(name) in words(q)
               and (len(name) != 2 or not name.isascii() or name.upper() in re.findall(r"\w+", q)) for name in names)


# question words that name no topic (their five-letter stems): "what is on this week", Russian "which", Kazakh "when";
# also the brand and "event", in most event titles, which would rank next month's events above this week's
_STOP = frozenset("what when where which this that there have does with about from will your week today tomor kbtu event".split()) | frozenset(
    "\u043a\u0430\u043a\u043e\u0439 \u043a\u0430\u043a\u0430\u044f \u043a\u0430\u043a\u0438\u0435 \u043a\u0430\u043a\u0438\u0445 \u043a\u043e\u0433\u0434\u0430 \u0431\u0443\u0434\u0435\u0442 \u043c\u043e\u0436\u043d\u043e \u043d\u0443\u0436\u043d\u043e \u0435\u0441\u0442\u044c \u044d\u0442\u043e\u0439 \u044d\u0442\u043e\u0442 \u043d\u0435\u0434\u0435\u043b \u0441\u0435\u0433\u043e\u0434 \u0437\u0430\u0432\u0442\u0440 \u043c\u0435\u043d\u044f \u0447\u0442\u043e\u0431\u044b "
    "\u049b\u0430\u0439\u0434\u0430 \u049b\u0430\u0448\u0430\u043d \u049b\u0430\u043d\u0434\u0430 \u043a\u0435\u0440\u0435\u043a \u0430\u043f\u0442\u0430\u0434 \u0430\u043f\u0442\u0430\u0441 \u043a\u0431\u0442\u0443 \u049b\u0431\u0442\u0443 \u043c\u0435\u0440\u043e\u043f \u0448\u0430\u0440\u0430\u043b \u0431\u04af\u0433\u0456\u043d \u0435\u0440\u0442\u0435\u04a3".split())


def _stems(s: str) -> set[str]:
    """A text's words cut to five letters, so Russian and Kazakh endings still match (a Geology school "geologii" ~ "geologiya")."""
    return {w[:5] for w in re.findall(r"\w+", s.casefold()) if len(w) >= 4 and not w.isdigit()} - _STOP


def _overlap(q: str, texts: list[str]) -> list[int]:
    """How many of the question's words each text holds, words most texts share ("club", "school") not counted.
    ponytail: same-language word stems, no synonyms or translation; a search index if the clubs outgrow this."""
    asked = _stems(q)
    got = [_stems(x) & asked for x in texts]
    common = {w for w in asked if sum(w in g for g in got) > max(2, len(texts) // 4)}
    return [len(g - common) for g in got]


def _tr(i18n: str | None) -> str:
    """An event's or a club's texts in the other languages (ai.py translated them), for matching the question only."""
    try:
        got = json.loads(i18n) if i18n else {}
    except ValueError:
        return ""
    return " ".join(x for t in got.values() if isinstance(t, dict) for x in t.values() if isinstance(x, str))


def _no_contacts(place: str) -> str:
    """A place's words up to its first phone, e-mail or handle (another school's office: where it is, not whom to call)."""
    parts = re.split(r"[;,]\s*", place)
    keep = next((i for i, x in enumerate(parts) if "@" in x or "phone" in x or re.search(r"\d{4}", x)), len(parts))
    return ", ".join(parts[:keep]) or place


# Keep preparation instructions even at the end of an announcement. These only choose an excerpt, never infer rules.
_BRING = re.compile(r"\b(bring|wear|prepare|dress[ -]?code|with you)\b|"
                    r"\u0441 \u0441\u043e\u0431\u043e\u0439|\u043f\u0440\u0438\u043d\u0435\u0441|\u043f\u0440\u0438\u043d\u043e\u0441|\u0432\u043e\u0437\u044c\u043c|\u0432\u0437\u044f\u0442\u044c|\u0434\u0440\u0435\u0441\u0441|\u043f\u043e\u0434\u0433\u043e\u0442\u043e\u0432|"
                    r"\u0430\u043b\u044b\u043f \u043a\u0435\u043b|\u0430\u043b\u0430 \u043a\u0435\u043b|\u04e9\u0437\u0456\u04a3\u043c\u0435\u043d|\u043a\u0438\u0456\u043c|\u0434\u0430\u0439\u044b\u043d\u0434\u0430", re.I)


_CONTACT_PART = re.compile(r"[+\uff0b]?\d[\d \t\u00a0().-]{7,}\d|\S+")


def _fact_excerpt(text: str, limit: int) -> str:
    """Keep whole tokens, including spaced phone numbers, so a cut cannot create a new contact."""
    if len(text) <= limit:
        return text
    cut = next((part.start() for part in _CONTACT_PART.finditer(text) if part.end() > limit), limit)
    return text[:min(limit, cut)].rstrip()


def _event_about(text: str, limit: int = 320) -> str:
    if len(flat := _one_line(text)) <= limit:
        return flat
    # A wrapped instruction ("Do not\nbring food") must keep its negation.
    parts = re.split(r"(?<=[.!?])\s+", flat)
    start = next((i for i, part in enumerate(parts) if _BRING.search(part)), 0)
    if not start:
        return _fact_excerpt(flat, limit)
    excerpt = _fact_excerpt(_one_line(" ".join(parts[start:])), min(limit, 320))
    intro = _fact_excerpt(flat, max(0, limit - len(excerpt) - 5))
    return f"{intro} ... {excerpt}" if intro else excerpt


def brief(con, v: Viewer, lang: str = "en", q: str = "", *, timetable: bool = True,
          campus_map: bool = True, step: Callable[[str], None] = lambda _: None) -> tuple[str, set[str], set[int], set[int]]:
    """The facts for this student (and the rooms, events and clubs a button may open). step: told of a read the question is
    about (all are read each time, in milliseconds: "looking through the clubs" on every question says nothing)."""
    s = one(con, "SELECT school, course, student_id FROM students WHERE user_id = ?", v.id)  # the ID only picks the calendar
    t = now()
    local = time.gmtime(t + TZ)
    facts = rows(con, "SELECT * FROM campus_places ORDER BY kind, id") if campus_map else []
    school = s["school"] if s else None
    mine = school_keys().get(school.casefold(), {school.casefold()}) if school else set()
    dean = next((r for r in facts if r["kind"] == "dean" and r["school"] and r["school"].casefold() in mine), None)
    # the coming two weeks' dates spelled out: a model counting "Friday" or "the 5th" from today's date alone miscounts
    ahead = [time.strftime("%a %d %b %Y", time.gmtime(calendar.timegm(local) + d * 86400)) for d in range(1, 14)]
    lines = [f"Now: {WEEKDAYS[local.tm_wday]}, {time.strftime('%d %B %Y, %H:%M', local)} (Almaty). The coming days: tomorrow {ahead[0]}; {'; '.join(ahead[1:])}.",
             f"The student: school {school or 'unknown'}{f' ({_name(dean, lang)})' if dean else ''}, year {s['course'] if s and s['course'] else 'unknown'}"
             f"{f' (so most likely intake {intake(s)})' if intake(s) else ''}, programme unknown."]
    lines.append("KBTU psychological service: consultations are free and confidential.")
    if cal := calendar_facts(s, time.strftime("%Y-%m-%d", local)):
        lines.append(cal)
    rooms: set[str] = set()
    from .account import class_ends, my_week  # a class is 50 minutes of its hour
    lesson = lambda c: (f"{c['begins']}-{c['ends'] if c['exact_end'] else class_ends(c['ends'])} {c['subject']}{' (' + c['kind'] + ')' if c['kind'] else ''}, "
                        f"room {c['room'] or 'unknown'}")  # noqa: E731
    if timetable:
        if _ABOUT["timetable"].search(q):
            step("timetable")
        term, week = my_week(con, v.id)
        today, hm = local.tm_wday + 1, time.strftime('%H:%M:%S', local)
        dated = lambda d: time.strftime("%Y-%m-%d", time.gmtime(calendar.timegm(local) + d * 86400))  # noqa: E731
        # between terms; on the last day of classes too, once its last one is over (a week not here: unknown, so not yet)
        off = no_classes(s, dated(0), term) or week and no_classes(s, dated(1), term)
        if not week and not off:  # most askers never added it: the answer is how, not "I don't know"
            lines.insert(2, "Next class: their timetable isn't in the app yet, so the answer is how to add it (known true). They add it once: "
                            + PICTURES * timetable_photo.ON + "the portal's Schedule page "
                            "saved (iPhone Safari: Share, Options, Web Archive; Android Chrome: the menu, Download page) and sent "
                            "to the app's bot in Telegram; the timetable button shows how.")
        shown = []
        def on(d: int) -> list | None:  # the classes d days from today; None: a teaching day of a term whose week isn't here
            day = dated(d)
            if not has_classes(s, day):
                return []
            return [c for c in week if c["weekday"] == (today - 1 + d) % 7 + 1] if term_of(s, day) == term else None

        for label, d in (("today", 0), ("tomorrow", 1)) if week else ():
            cls = on(d)
            lines.append(f"Their classes {label}: " + ("not known, it is another term's day and that term's timetable isn't in the app: never say there are none; "
                         "they send the bot the portal's Schedule page once it shows that term" if cls is None else "; ".join(lesson(c) for c in cls) or "none"))
            shown += cls or []
        # today's or tomorrow's only: the policy names the classes that leave for the AI, and no later one
        d, nxt = next(((d, c) for d in (0, 1) for c in on(d) or [] if (d or c["begins"] + ':00' >= hm)), (0, None))
        if nxt:
            lines.insert(2, f"Next class (not yet started): {'tomorrow' if d else 'today'}, {lesson(nxt)}")
        elif off:  # the dates and the first class (a later one: never to the model) are our server's words: assistant_quick
            lines.insert(2, "Next class: none now, it is between terms. Asked about their classes (the next one, today, tomorrow, this week), the "
                            "whole text is [CLASSES], exactly so, with the timetable button (known true): the app puts there the exams, the break, the day classes "
                            "begin and the first class. Add no date, day or class of your own.")
        elif week and None not in (on(0), on(1)):
            lines.insert(2, "Next class: none left today or tomorrow; the later days are in the app's timetable (the timetable button).")
        if week and not off:  # a later day's classes are our server's words, put in after the model
            lines.append("Their classes on any day after tomorrow: the app has them and puts them in itself. Asked about such a day (a weekday, a "
                         "date, \"what do I have on the 5th\", a bare \"and on Tuesday?\"), your text is [CLASSES YYYY-MM-DD], exactly so, with that day's date from the coming "
                         "days, and the timetable button (known true). Never write yourself that such a day has classes, has none or isn't loaded, even if another day had none: you can't see it. "
                         "Today's and tomorrow's are above: no placeholder for them.")
        rooms |= {c["room"].lower() for c in shown if c["room"]}  # "260A" as the portal writes it; the answer's is lowered
    else:
        lines.append("The timetable is unavailable.")
    # what students call a place helps match the question; a room opens on the map only in the pattern a button takes
    said = lambda r: _name(r, lang) + (f" (also: {r['aliases']})" if r["aliases"] else "")  # noqa: E731
    for kind, label in (("place", "Campus places"), ("office", "University offices")):
        lines.append(f"{label}: " + ("; ".join(f"{said(r)}: {where(r)}" for r in facts if r["kind"] == kind) or "none known"))
    # every school's office in full ran to half the brief and pushed the week's events and the clubs out: in full only
    # the student's own and one the question names; the others by their room alone (no phones nobody asked for)
    deans = [r for r in facts if r["kind"] == "dean"]
    asked = _overlap(q, [said(r) for r in deans])
    # by its names and abbreviations too (the Russian "SHPM"); never a two-letter Latin code ("IS", "IT" are English words)
    asked = [n or bool(r["school"]) and _mentioned(q, *(k for k in school_keys().get(r["school"].casefold(), {r["school"]})
                                                        if len(k) > 2 or not k.isascii())) for r, n in zip(deans, asked)]
    if any(asked) or any(_overlap(q, [said(r) for r in facts if r["kind"] != "dean"])) or _ABOUT["places"].search(q):
        step("places")
    known = "; ".join(f"{r['school']} ({said(r)}): {where(r)}" if r is dean or n else f"{r['school']} ({_name(r, lang)}): {_no_contacts(where(r))}"
                      for r, n in zip(deans, asked))
    lines.append(f"Schools' dean's offices (a student goes there for cards: scholarship bank and transport; course re-credits; applications: expulsion, transfer, other; sick notes; the study process): {known}. Other schools' dean's offices: unknown." if known else "Schools' dean's offices: unknown.")
    # "332A/341": an office over two rooms, each opens on the map as the answer lowers it
    rooms |= {x for r in facts if r["room"] and not AWAY.search(r["location"] or "") for x in r["room"].lower().split("/") if ROOM.match(x)}
    # the afisha's own (seats.on_afisha: an initiative's event only with an official co-host, or if it's mine):
    # this week's events, and later ones (up to 90 days) the question's words find: "when is the hackathon?" a month ahead
    ahead = rows(con, f"""SELECT e.id, e.title, e.description, e.i18n, e.starts_at, e.place, e.online, o.name AS org, o.id AS oid, o.status AS ost FROM events e JOIN orgs o ON o.id = e.org_id
        WHERE e.status = 'published' AND e.visibility = 'public' AND e.hidden_at IS NULL AND o.status != 'hidden' AND e.school IS NULL
          AND e.starts_at BETWEEN ? AND ? AND {on_afisha()} ORDER BY e.starts_at LIMIT 200""", t - 3 * 3600, t + 90 * 86400, *on_afisha_args(v))
    evs = [e for e in ahead if e["starts_at"] <= t + 7 * 86400][:15]
    if not evs:
        lines.append("Coming events: none this week")
    orgs = rows(con, "SELECT id, name, slug, abbr, description, i18n FROM orgs WHERE kind = 'club' AND status = 'active' ORDER BY id")
    named = {o["id"] for o in orgs if _mentioned(q, o["name"], o["slug"], o["abbr"])}
    listed, listed_ids = clubs_list(con, q) if (not named or _WHICH.search(q)) and (
        _RECRUIT.search(q) or _ABOUT["clubs"].search(q) and not _CREATE.search(q)) else ("", set())
    soon = {e["id"] for e in evs}
    public = [(int(e["oid"] in named or _mentioned(q, e["title"])),
                f"Event [{e['id']}] {e['title']}, {_when(e['starts_at'])}, {e['place'] or ('online' if e['online'] is not None else 'place to be announced')}, {e['org']}"
                + (f" (club {e['oid']})" if e["ost"] == "active" else "")
                + f". About (excerpt): {_event_about(e['description']) or 'not specified'}", e["id"], e["oid"] if e["ost"] == "active" else None, _tr(e["i18n"]))
              for e in ahead if e["id"] in soon or e["starts_at"] > t + 7 * 86400]
    public += [(2 if o["id"] in named else 0, f"[club {o['id']}] {o['name']}. About: {_fact_excerpt(_one_line(o['description']), 180) or 'not specified'}", None, o["id"], _tr(o["i18n"])) for o in orgs if o["id"] not in listed_ids]
    # then by the question's words, in any of its texts' languages (a club "for robots" when asked about robotics,
    # a question in Russian for a title in English); a later event only if they find it
    later = {e["id"] for e in ahead} - soon
    public = [(p, n, line, eid, oid) for (p, line, eid, oid, _), n in zip(public, _overlap(q, [f"{x[1]} {x[4]}" for x in public]))
              if p or n or eid not in later]
    if _ABOUT["events"].search(q) or any(n for _, n, _, eid, _ in public if eid):
        step("events")
    if named or listed or _ABOUT["clubs"].search(q) or any(n for _, n, _, eid, _ in public if not eid):
        step("clubs")
    # a club the question names: what it did and does (many write no About), its page, its public events past the week and its posts
    for oid in named:
        if page := club_page(con, oid):
            public.append((2, 0, page[0], None, oid))
        for e in rows(con, f"""SELECT id, title, starts_at FROM events WHERE org_id = ? AND status = 'published' AND visibility = 'public'
                AND hidden_at IS NULL AND school IS NULL AND starts_at BETWEEN ? AND ? AND id NOT IN ({_qs(ahead)})
                ORDER BY starts_at DESC LIMIT 3""", oid, t - 90 * 86400, t + 90 * 86400, *(e["id"] for e in ahead)):
            public.append((1, 0, f"Event [{e['id']}] {e['title']}, {_when(e['starts_at'])} (club {oid})", e["id"], oid))
        posts = rows(con, """SELECT title, body, created_at FROM posts WHERE org_id = ? AND audience = 'public' AND hidden_at IS NULL
            AND created_at > ? ORDER BY created_at DESC LIMIT 3""", oid, t - 90 * 86400)
        if posts:
            public.append((2, 0, f"[club {oid}]'s latest public posts: " + "; ".join(
                f"{_when(p['created_at'])[:15]}: {_fact_excerpt(_one_line(p['title'] + '. ' + p['body']), 160)}" for p in posts), None, oid))
    # Named records first, whole records only: a long directory must not cut off the club the question asks about,
    # nor allow a button for an event/club the model never received. No extra model call or topic classifier.
    text, events, clubs = _fact_excerpt("\n".join(lines), FACTS_MAX), set(), set()
    for _, _, line, eid, oid in sorted(public, key=lambda p: (-p[0], -p[1])):
        if len(text) + len(line) + 1 > FACTS_MAX:
            continue
        text += "\n" + line
        events |= {eid} - {None}
        clubs |= {oid} - {None}
    return f"{text}\n{listed}" if listed else text, rooms, events, clubs | listed_ids


def _castings(con) -> dict[int, tuple[int, str]]:
    """Each club's casting not over yet (newsfeed.castings, the Clubs tab's own): when it ends, and the words for it."""
    return {p["org_id"]: (p["casting_to"], f"a casting in person, {_when(p['casting_from'])} to {_when(p['casting_to'])}, {_one_line(p['casting_place'])}")
            for p in rows(con, """SELECT org_id, casting_from, casting_to, casting_place FROM posts WHERE hidden_at IS NULL AND audience = 'public'
                AND casting_to > ? AND casting_cancelled_at IS NULL ORDER BY casting_to DESC""", now())}


def clubs_list(con, q: str) -> tuple[str, set[int]]:
    """The registry's clubs (clubs.listed: CLUB_MIN people) as any student sees them, for "who recruits now?" and "which
    club suits me?": each one's interest, whether and till when it recruits, its own words, its public events; and their
    ids. Nothing of whether the student applied. Who recruits first, the soonest date on top; past the bound the clubs
    the question's words don't find go by name and state alone, those that don't recruit first."""
    from .clubs import CLUB_MIN
    t = now()
    got = rows(con, """SELECT * FROM (SELECT o.id, o.name, o.category, o.description, o.i18n, o.recruiting,
          (SELECT COUNT(*) FROM org_members m WHERE m.org_id = o.id) AS members,
          (SELECT MIN(closes_at) FROM rounds r WHERE r.org_id = o.id AND r.status = 'open' AND r.closes_at > ?) AS round
        FROM orgs o WHERE o.kind = 'club' AND o.status = 'active') WHERE members >= ?""", t, CLUB_MIN)
    if not got:
        return "", set()
    cast, events = _castings(con), {}
    for e in rows(con, """SELECT org_id, title FROM events WHERE status = 'published' AND visibility = 'public' AND hidden_at IS NULL
            AND school IS NULL AND starts_at BETWEEN ? AND ? ORDER BY starts_at DESC""", t - 90 * 86400, t + 90 * 86400):
        events.setdefault(e["org_id"], []).append(_fact_excerpt(_one_line(e["title"]), 60))
    clubs = []
    for o in got:
        due, state = cast.get(o["id"], (None, ""))
        if o["round"]:
            due, state = min(due or o["round"], o["round"]), "; ".join(x for x in (f"applications until {_when(o['round'])}", state) if x)
        head = f"[club {o['id']}] {o['name']}; category: {o['category'] or 'none'}; " + (
            f"RECRUITS: {state}" if due else "RECRUITS: applications any time, no end date" if o["recruiting"] else "not recruiting now")
        full = f"{head}. About: {_fact_excerpt(_one_line(o['description']), 160) or 'it has written nothing about itself'}" \
            + (f". Its events: {'; '.join(events[o['id']][:3])}" if o["id"] in events else "")
        clubs.append(((0, due) if due else (1 if o["recruiting"] else 2, -o["members"]), o["id"], head, full, _tr(o["i18n"])))
    clubs.sort(key=lambda c: c[:2])
    found = _overlap(q, [f"{c[3]} {c[4]}" for c in clubs])
    said, size = {}, 0
    for i in sorted(range(len(clubs)), key=lambda i: -found[i]):  # stable: then who recruits first
        _, oid, head, full, _ = clubs[i]
        line = next((x for x, most in ((full, CLUBS_MAX), (head, CLUBS_MAX + CLUBS_MORE)) if size + len(x) < most), None)
        if line:
            said[i], size = line, size + len(line) + 1
    kinds = [c[0][0] for c in clubs]
    left = f"; {n} more not listed here" if (n := len(clubs) - len(said)) else ""
    return (f"{CLUBS_HEAD}: {kinds.count(0)} recruit with an end date, {kinds.count(1)} take applications any time, {kinds.count(2)} don't recruit now{left}.\n"
            + "\n".join(said[i] for i in sorted(said))), {clubs[i][1] for i in said}


def studio(con, v: Viewer) -> dict[str, int | None]:
    """The club Studio's and new event's buttons open (the model is never told which, or whether there is one): of the
    active clubs /api/me lists, the highest role first as the Clubs tab's Mine row (web byRank); Studio where it opens
    (web perms.opensStudio: a role above member, or a right past the door), a new event where I have the events right."""
    mine = [(m, club_rights(m["role"], m["rights"], m)) for m in rows(con, """SELECT o.id, o.official, o.top_at, m.role, t.rights
        FROM org_members m JOIN orgs o ON o.id = m.org_id LEFT JOIN org_roles t ON t.id = m.role_id
        WHERE m.user_id = ? AND o.status = 'active'""", v.id)] if v.student else []
    mine.sort(key=lambda x: (-RANK[x[0]["role"]], x[0]["id"]))
    first = lambda ok: next((m["id"] for m, r in mine if ok(m, r)), None)  # noqa: E731
    return {"studio": first(lambda m, r: m["role"] != "member" or bool(r - {"door"})), "new_event": first(lambda m, r: "events" in r)}

def _when(t: int | None) -> str:
    return time.strftime('%a %d %b %Y %H:%M', time.gmtime(t + TZ)) if t else "unknown"


def card(con, ctx: object) -> tuple[str, int | None, set[int]] | None:
    """The card the student asked from ("Ask AI" on an event or a club): its facts read here by id, one query, never
    the client's words; only what any student sees on it (a public, published or cancelled event of a shown club; an
    active org), else None, the same as an unknown id. The event's id and the clubs' are ones a button may open."""
    if ctx is None:
        return None
    if not isinstance(ctx, dict) or ctx.get("kind") not in ("event", "club") or type(ctx.get("id")) is not int:
        raise ApiError("bad_input")
    if ctx["kind"] == "event":
        e = one(con, """SELECT e.id, e.title, e.description, e.starts_at, e.ends_at, e.place, e.place_url, e.online, e.price, e.status,
              e.first_year, e.external_url, e.reg_until, o.name AS org, o.id AS oid, c.name AS co, c.id AS cid FROM events e JOIN orgs o ON o.id = e.org_id
              LEFT JOIN event_cohosts x ON x.event_id = e.id AND x.status = 'accepted' LEFT JOIN orgs c ON c.id = x.org_id AND c.status = 'active'
            WHERE e.id = ? AND e.status IN ('published', 'cancelled') AND e.visibility = 'public' AND e.hidden_at IS NULL
              AND o.status = 'active' AND e.school IS NULL""", ctx["id"])
        if not e:
            return None
        bits = [f"[{e['id']}] {e['title']}", f"starts {_when(e['starts_at'])}" + (f", ends {_when(e['ends_at'])}" if e["ends_at"] else ""),
                f"where: {e['place'] or ('online' if e['online'] is not None else 'to be announced')}" + (" (off campus, a 2GIS route on its page)" if e["place_url"] else ""),
                f"organized by {e['org']} (club {e['oid']})" + (f" with {e['co']} (club {e['cid']})" if e["co"] else ""),
                f"price {e['price']} tenge, paid by Kaspi in the app" if e["price"] else "free",
                e["external_url"] and "registration on an outside site (its page has the link)",
                e["reg_until"] and f"registration until {_when(e['reg_until'])}",
                e["first_year"] and "for first-year students", e["status"] == "cancelled" and "CANCELLED"]
        facts, about, eid, clubs, head = "; ".join(str(b) for b in bits if b), _event_about(e["description"], 1200), e["id"], \
            {e["oid"]} | ({e["cid"]} if e["co"] else set()), "an event's page"
    else:
        if not (page := club_page(con, ctx["id"])):
            return None
        (facts, about), eid, clubs, head = page, None, {ctx["id"]}, "a club's page"
    facts += f". About: {_fact_excerpt(_one_line(about), 1200)}" if about else ""
    return _fact_excerpt(f'The student opened you from {head} in the app; "this", "it", "here", "they" mean it: {facts}', CARD_MAX), eid, clubs


def club_page(con, oid: int) -> tuple[str, str] | None:
    """What a club's page shows any student (an active org): its facts line and its About; else None."""
    o = one(con, """SELECT o.id, o.name, o.kind, o.description, o.official, o.recruiting, o.links, o.category, o.join_questions,
          (SELECT COUNT(*) FROM org_members m WHERE m.org_id = o.id) AS members,
          (SELECT MIN(closes_at) FROM rounds r WHERE r.org_id = o.id AND r.status = 'open' AND r.closes_at > ?) AS round
        FROM orgs o WHERE o.id = ? AND o.status = 'active'""", now(), oid)
    if not o:
        return None
    casting = _castings(con).get(oid)
    bits = [f"[club {o['id']}] {o['name']}", {"club": "a student club", "school": "a school of KBTU", "council": "a student council",
                        "office": "a university office", "app": "this app's own page"}.get(o["kind"], o["kind"]),
            "registered with the university" if o["official"] else "a student initiative", f"{o['members']} members",
            f"taking applications in a recruitment round until {_when(o['round'])} (the Apply button on its page)" if o["round"]
            else "taking join requests (the Apply button on its page)" if o["recruiting"]
            else "recruiting" if casting
            else "not taking applications now (one can write to it with the Message the club button)",
            casting and casting[1],
            (ls := shown_links(o["links"])) and f"links: {', '.join(ls)}",
            o["category"] and f"category: {o['category']}",
            (qs := [q[1] for q in json.loads(o["join_questions"] or "[]")]) and f"its application asks: {_fact_excerpt(_one_line('; '.join(qs)), 300)}"]
    return "; ".join(str(b) for b in bits if b), o["description"]


from . import timetable_photo  # noqa: E402
from .seats import on_afisha, on_afisha_args  # noqa: E402  (seats imports the other domains last too)
