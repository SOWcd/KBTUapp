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
from .assistant_campus import ROOM, _name, calendar_facts, has_classes, intake, school_keys, where

Q_MAX = 300               # a question's length, kept in feedback at most this
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
FACTS_MAX, CARD_MAX = 6000, 2000   # the data message's bound: the brief, then the page the student asked from


def _one_line(x: str) -> str:
    return " ".join(x.split())


def _mentioned(q: str, *names: str | None) -> bool:
    words = lambda s: " " + " ".join(re.findall(r"\w+", s.casefold())) + " "  # noqa: E731
    return any(name and words(name).strip() and words(name) in words(q) for name in names)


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
          campus_map: bool = True) -> tuple[str, set[str], set[int], set[int]]:
    """The facts for this student (and the rooms, events and clubs a button may open)."""
    s = one(con, "SELECT school, course, student_id FROM students WHERE user_id = ?", v.id)  # the ID only picks the calendar
    t = now()
    local = time.gmtime(t + TZ)
    facts = rows(con, "SELECT * FROM campus_places ORDER BY kind, id") if campus_map else []
    school = s["school"] if s else None
    mine = school_keys().get(school.casefold(), {school.casefold()}) if school else set()
    dean = next((r for r in facts if r["kind"] == "dean" and r["school"] and r["school"].casefold() in mine), None)
    lines = [f"Now: {WEEKDAYS[local.tm_wday]}, {time.strftime('%d %B %Y, %H:%M', local)} (Almaty).",
             f"The student: school {school or 'unknown'}{f' ({_name(dean, lang)})' if dean else ''}, year {s['course'] if s and s['course'] else 'unknown'}"
             f"{f' (so most likely intake {intake(s)})' if intake(s) else ''}, programme unknown."]
    lines.append("KBTU psychological service: consultations are free and confidential.")
    if cal := calendar_facts(s, time.strftime("%Y-%m-%d", local)):
        lines.append(cal)
    rooms: set[str] = set()
    from .account import class_ends  # a class is 50 minutes of its hour
    lesson = lambda c: (f"{c['begins']}-{class_ends(c['ends'])} {c['subject']}{' (' + c['kind'] + ')' if c['kind'] else ''}, "
                        f"room {c['room'] or 'unknown'}")  # noqa: E731
    if timetable:
        week = rows(con, "SELECT weekday, begins, ends, subject, kind, room FROM schedule_classes WHERE user_id = ? ORDER BY weekday, begins", v.id)
        today, hm = local.tm_wday + 1, time.strftime('%H:%M:%S', local)
        if not week:  # most askers never added it: the answer is how, not "I don't know"
            lines.insert(2, "Next class: their timetable isn't in the app yet, so the answer is how to add it (known true). They add it once: the portal's Schedule page "
                            "saved (iPhone Safari: Share, Options, Web Archive; Android Chrome: the menu, Download page) and sent "
                            "to the app's bot in Telegram; the timetable button shows how.")
        shown = []
        def on(d: int) -> list:  # the classes d days from today
            day = time.strftime("%Y-%m-%d", time.gmtime(calendar.timegm(local) + d * 86400))
            return [c for c in week if c["weekday"] == (today - 1 + d) % 7 + 1] if has_classes(s, day) else []

        for label, d in (("today", 0), ("tomorrow", 1)) if week else ():
            cls = on(d)
            lines.append(f"Their classes {label}: " + ("; ".join(lesson(c) for c in cls) or "none"))
            shown += cls
        # the next one up to a week ahead: on a Saturday evening it is Monday's
        d, nxt = next(((d, c) for d in range(8) for c in on(d) if (d or c["begins"] + ':00' >= hm)), (0, None))
        if nxt:
            when = "today" if d == 0 else "tomorrow" if d == 1 else f"on {WEEKDAYS[nxt['weekday'] - 1]}" + (" next week" if d == 7 else "")
            lines.insert(2, f"Next class (not yet started): {when}, {lesson(nxt)}")
            shown.append(nxt)
        rooms |= {c["room"].lower() for c in shown if c["room"]}  # "260A" as the portal writes it; the answer's is lowered
    else:
        lines.append("The timetable is unavailable.")
    # what students call a place helps match the question; a room opens on the map only in the pattern a button takes
    said = lambda r: _name(r, lang) + (f" (also: {r['aliases']})" if r["aliases"] else "")  # noqa: E731
    for kind, label in (("place", "Campus places"), ("office", "University offices")):
        lines.append(f"{label}: " + ("; ".join(f"{said(r)}: {where(r)}" for r in facts if r["kind"] == kind) or "none known"))
    known = "; ".join(f"{r['school']} ({said(r)}): {where(r)}" for r in facts if r["kind"] == "dean")
    lines.append(f"Schools' dean's offices (a student goes there for cards: scholarship bank and transport; course re-credits; applications: expulsion, transfer, other; sick notes; the study process): {known}. Other schools' dean's offices: unknown." if known else "Schools' dean's offices: unknown.")
    rooms |= {r["room"] for r in facts if r["room"] and ROOM.match(r["room"])}
    # the afisha's own (seats.on_afisha: an initiative's event only with an official co-host, or if it's mine)
    evs = rows(con, f"""SELECT e.id, e.title, e.description, e.starts_at, e.place, e.online, o.name AS org, o.id AS oid, o.status AS ost FROM events e JOIN orgs o ON o.id = e.org_id
        WHERE e.status = 'published' AND e.visibility = 'public' AND e.hidden_at IS NULL AND o.status != 'hidden' AND e.school IS NULL
          AND e.starts_at BETWEEN ? AND ? AND {on_afisha()} ORDER BY e.starts_at LIMIT 15""", t - 3 * 3600, t + 7 * 86400, *on_afisha_args(v))
    if not evs:
        lines.append("Coming events: none this week")
    orgs = rows(con, "SELECT id, name, slug, abbr, description FROM orgs WHERE kind = 'club' AND status = 'active' ORDER BY id")
    named = {o["id"] for o in orgs if _mentioned(q, o["name"], o["slug"], o["abbr"])}
    public = [(e["oid"] in named or _mentioned(q, e["title"]),
                f"Event [{e['id']}] {e['title']}, {_when(e['starts_at'])}, {e['place'] or ('online' if e['online'] is not None else 'place to be announced')}, {e['org']}"
                + (f" (club {e['oid']})" if e["ost"] == "active" else "")
                + f". About (excerpt): {_event_about(e['description']) or 'not specified'}", e["id"], e["oid"] if e["ost"] == "active" else None) for e in evs]
    public += [(2 if o["id"] in named else 0, f"[club {o['id']}] {o['name']}. About: {_fact_excerpt(_one_line(o['description']), 180) or 'not specified'}", None, o["id"]) for o in orgs]
    # a club the question names: what it did and does (many write no About), its page, its public events past the week and its posts
    for oid in named:
        if page := club_page(con, oid):
            public.append((2, page[0], None, oid))
        for e in rows(con, f"""SELECT id, title, starts_at FROM events WHERE org_id = ? AND status = 'published' AND visibility = 'public'
                AND hidden_at IS NULL AND school IS NULL AND starts_at BETWEEN ? AND ? AND id NOT IN ({_qs(evs)})
                ORDER BY starts_at DESC LIMIT 3""", oid, t - 90 * 86400, t + 90 * 86400, *(e["id"] for e in evs)):
            public.append((1, f"Event [{e['id']}] {e['title']}, {_when(e['starts_at'])} (club {oid})", e["id"], oid))
        posts = rows(con, """SELECT title, body, created_at FROM posts WHERE org_id = ? AND audience = 'public' AND hidden_at IS NULL
            AND created_at > ? ORDER BY created_at DESC LIMIT 3""", oid, t - 90 * 86400)
        if posts:
            public.append((2, f"[club {oid}]'s latest public posts: " + "; ".join(
                f"{_when(p['created_at'])[:15]}: {_fact_excerpt(_one_line(p['title'] + '. ' + p['body']), 160)}" for p in posts), None, oid))
    # Named records first, whole records only: a long directory must not cut off the club the question asks about,
    # nor allow a button for an event/club the model never received. No extra model call or topic classifier.
    text, events, clubs = _fact_excerpt("\n".join(lines), FACTS_MAX), set(), set()
    for _, line, eid, oid in sorted(public, key=lambda p: -p[0]):
        if len(text) + len(line) + 1 > FACTS_MAX:
            continue
        text += "\n" + line
        events |= {eid} - {None}
        clubs |= {oid} - {None}
    return text, rooms, events, clubs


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
    bits = [f"[club {o['id']}] {o['name']}", {"club": "a student club", "school": "a school of KBTU", "council": "a student council",
                        "office": "a university office", "app": "this app's own page"}.get(o["kind"], o["kind"]),
            "registered with the university" if o["official"] else "a student initiative", f"{o['members']} members",
            f"taking applications in a recruitment round until {_when(o['round'])} (the Apply button on its page)" if o["round"]
            else "taking join requests (the Apply button on its page)" if o["recruiting"]
            else "not taking applications now (one can write to it with the Message the club button)",
            (ls := shown_links(o["links"])) and f"links: {', '.join(ls)}",
            o["category"] and f"category: {o['category']}",
            (qs := [q[1] for q in json.loads(o["join_questions"] or "[]")]) and f"its application asks: {_fact_excerpt(_one_line('; '.join(qs)), 300)}"]
    return "; ".join(str(b) for b in bits if b), o["description"]


from .seats import on_afisha, on_afisha_args  # noqa: E402  (seats imports the other domains last too)
