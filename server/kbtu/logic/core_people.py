"""People and seats: how a person shows (names, avatars, nicks), the door's times, seats taken, years of study and free
first-year seats."""
from __future__ import annotations

import re
import sqlite3
import time
import unicodedata

from .core import ApiError, CALLER, DOOR_AUTO, DOOR_EARLY, DOOR_LATE, TZ, _once, day_of, one, rows
from . import core


def short_name(p: sqlite3.Row) -> str:
    """"Alikhan S" for students (no dot), the Telegram first name otherwise."""
    if p["first_name"]:
        return f"{p['first_name']} {p['last_name'][:1] if p['last_name'] else ''}".strip()
    return p["tg_first_name"] or GONE["ru"]  # Telegram never has an empty first name: a deleted account's


# a deleted account's name where its posts and comments stay: content stays, the person goes
GONE = {"ru": "\u0423\u0434\u0430\u043b\u0451\u043d\u043d\u044b\u0439 \u0430\u043a\u043a\u0430\u0443\u043d\u0442",
        "kk": "\u0416\u043e\u0439\u044b\u043b\u0493\u0430\u043d \u0430\u043a\u043a\u0430\u0443\u043d\u0442", "en": "Deleted account"}


def shown_name(p: sqlite3.Row) -> str:
    """The name lists, cards and feeds show: the nickname when there is one. A nick is a display name, not a mask:
    the profile shows the real short name too (person_ref's `realName`)."""
    return p["nick"] or short_name(p)


def name_i18n(p) -> dict:
    """The short name in the English UI: the Latin one where KBTU's directory, the freshmen list or the student gave it
    (the client's localize() swaps it in, `name` unless a nick stands there, and `realName`); no Latin name: as in every
    language. ponytail: never a generated transliteration (a spelling is personal); a display-only
    one needs its own title-cased table."""
    if "first_lat" not in p.keys() or not p["first_lat"]:
        return {}
    lat = f"{p['first_lat']} {p['last_lat'][:1] if p['last_lat'] else ''}".strip()
    return {"i18n": {"en": {"realName": lat} if p["nick"] else {"name": lat, "realName": lat}}}


def avatar_of(p: sqlite3.Row) -> str | None:
    """My own photo while the "Photo from Telegram" switch is off, else Telegram's (refreshed on every open): our copy
    once the bot has made it, t.me until then."""
    copy = p["tg_photo_path"] if p["tg_photo_src"] == p["tg_photo_url"] else None  # a new t.me photo: t.me till copied
    return f"media/{p['own_photo'] or copy}.t.webp" if p["own_photo"] or copy else p["tg_photo_url"]


def birthday_today(birth_date: str | None) -> bool:
    """Only this flag leaves another person's row; February 29 matches only on that date."""
    return bool(birth_date and birth_date[5:] == time.strftime("%m-%d", time.gmtime(core.now() + TZ)))


def person_ref(p: sqlite3.Row) -> dict:
    # the app's moderators and admins carry a badge everyone sees, like the founder's
    staff = p["platform_role"] if "platform_role" in p.keys() and p["platform_role"] in ("admin", "moderator") else None
    # a nick never hides the name from students; anyone else sees the nick alone (link_card's rule)
    real = p["nick"] and (CALLER.get() or {}).get("student") is not False
    return {"id": p["id"], "name": shown_name(p), "nick": p["nick"], "avatar": avatar_of(p), "founder": bool(p["is_founder"]), "mark": p["mark"], "staff": staff,
            "birthdayToday": birthday_today(p["birth_date"]),
            **({"realName": short_name(p)} if real else {}),
            **({"i18n": {k: {"name": x} for k, x in GONE.items()}} if not p["first_name"] and not p["tg_first_name"] else name_i18n(p) if real or not p["nick"] else {})}


def end_of(e: sqlite3.Row) -> int:
    end = e["ends_at"]
    return end if end is not None else e["starts_at"] + DOOR_LATE


def door_at(e) -> int:
    """When the event's door opens: the early opening, unless the event moved since (more than 4 h off), else T-30."""
    early = e["door_open_at"]
    return early if early is not None and e["starts_at"] - DOOR_EARLY <= early < e["starts_at"] - DOOR_AUTO else e["starts_at"] - DOOR_AUTO


def door_shut(e, t: int) -> str | None:
    """Why the door is shut now: "not_open" (before it opens), "closed" (after the end), None when open."""
    return "not_open" if t < door_at(e) else "closed" if t > end_of(e) else None


def _door_ref(p: sqlite3.Row) -> dict:
    """The door checks the real short name beside a nick, and without one."""
    return {**person_ref(p), "realName": short_name(p)}


def clean_nick(val: object) -> str | None:
    """2-24 characters, spaces squeezed, nothing invisible; no @handles or links (a nick is a name, not an ad). Empty
    clears it."""
    s = _one_line(val)
    if not s:
        return None
    from .fchannel import anon_mark
    if not 2 <= len(s) <= 24 or _AD.search(s) or anon_mark(s):  # nor an anonymous author's mark
        raise ApiError("bad_input", "nick")
    return s


def clean_bio(val: object) -> str:
    """My profile's line under the name, by the nick's rule: one line, nothing invisible, no @handles or links; 150
    characters at most. Empty clears it. A line break is a space; the emoji joiner stays (one emoji, not its parts)."""
    if val is not None and not isinstance(val, str):
        raise ApiError("bad_input", "bio")
    s = " ".join("".join(ch for ch in " ".join((val or "").split()) if ch == "‍" or unicodedata.category(ch)[0] != "C").split())
    s = s.strip("‍ ")[:150]
    if _AD.search(s):
        raise ApiError("bad_input", "bio")
    return s


_AD = re.compile(r"@|https?:|t\.me/|www\.", re.I)
def _one_line(val: object) -> str:
    return " ".join("".join(ch for ch in str(val or "") if unicodedata.category(ch)[0] != "C").split())


def taken(con, eid: int) -> int:
    """Seats not free: held, going, and whoever is in the hall already, their receipt rejected after they came in."""
    return one(con, "SELECT COUNT(*) FROM registrations WHERE event_id = ? AND (status IN ('hold','going') OR checked_in_at IS NOT NULL)", eid)[0]


def free_taken(con, eid: int) -> int:
    """A paid event's free seats for 1st-year students already given."""
    return one(con, "SELECT COUNT(*) FROM registrations WHERE event_id = ? AND status = 'going' AND free = 1", eid)[0]


def course_of(sid: str | None, t: int | None = None) -> int | None:
    """The year of study from the student ID: 24B031234 entered in 2024, the academic year turning on September 1
    (Almaty); 1 to 6 (an ID handed out in August for the coming intake is a 1st year already). None for an ID without
    that shape (staff, an admin's own marks)."""
    m = re.match(r"(\d{2})[A-Z]", sid or "")
    if not m:
        return None
    n = academic_year(t) - (2000 + int(m.group(1))) + 1
    return None if n < 0 else max(1, min(course_cap(sid), n))  # an ID from a year still ahead is made up (the coming intake's: 0 -> 1)


def course_cap(sid: str | None) -> int:
    """The last year of the degree the ID's letter names: B bachelor 4, M master 2; any other letter 6.
    Nobody is ever marked graduated: the app can't know (repeaters, leave), so the year stops at the last one."""
    m = re.match(r"\d{2}([A-Z])", sid or "")
    return {"B": 4, "M": 2}.get(m.group(1) if m else "", 6)


def academic_year(t: int | None = None) -> int:
    """2026 from September 1, 2026 to August 31, 2027 (Almaty)."""
    d = time.gmtime((core.now() if t is None else t) + TZ)
    return d.tm_year if d.tm_mon >= 9 else d.tm_year - 1


def course_day(con) -> None:
    """Daily, so on September 1 (Almaty): every year of study a year on, up to the degree's last (course_cap; a
    stored year already past it, the portal's, is never lowered). A course was right for
    course_year, or else for the academic year it was written in (synced_at; an August ID of the coming intake: its own
    year). Moved on, not re-read from the ID: the portal's years stay (a repeater's ID is older than their year)."""
    if not _once(con, "course_day", str(day_of(core.now()))):
        return
    ay = academic_year()
    for r in rows(con, "SELECT user_id, student_id, course, course_year, synced_at FROM students WHERE course IS NOT NULL"):
        m = re.match(r"(\d{2})[A-Z]", r["student_id"])
        since = r["course_year"] or max(academic_year(r["synced_at"]), 2000 + int(m.group(1)) if m else 0)
        if since < ay:
            con.execute("UPDATE students SET course = ?, course_year = ? WHERE user_id = ?", (min(max(course_cap(r["student_id"]), r["course"]), r["course"] + ay - since), ay, r["user_id"]))


def first_year_free(con, uid: int) -> bool:
    """A first-year bachelor needs directory evidence before a paid seat can be issued for free. The ID names this
    academic year's intake, or the coming one's (handed out in August, before the year turns on September 1); the
    intake date, if configured, is read in the ID's own year."""
    ay = academic_year() % 100
    return bool(one(con, """SELECT 1 FROM students WHERE user_id = ? AND manual = 0 AND ms_oid IS NOT NULL
        AND course = 1 AND (student_id GLOB ? OR student_id GLOB ?) AND
        (upper(json_extract(ms_profile, '$.employeeId')) = student_id OR
         date(json_extract(ms_profile, '$.createdDateTime')) >= '20' || substr(student_id, 1, 2) || '-' || ?)""",
        uid, f"{ay:02d}B*", f"{(ay + 1) % 100:02d}B*", core.MS_AGE_CUTOFF))


def _free_seat(con, e: sqlite3.Row, uid: int) -> bool:
    """Whether this person gets one of the event's free seats: first_year_free, while some are left."""
    return bool(e["price"] and e["free_first"] and free_taken(con, e["id"]) < e["free_first"] and first_year_free(con, uid))


def friend_ids(con, uid: int) -> list[int]:
    return [r[0] for r in rows(con, "SELECT b FROM friendships WHERE a = ? UNION SELECT a FROM friendships WHERE b = ?", uid, uid)]
