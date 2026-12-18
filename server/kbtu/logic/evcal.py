"""Calendars: one event's .ics, my calendar feed and its secret (seats.py is the map)."""
from __future__ import annotations

import json
import secrets
import sqlite3
import time

from .. import texts
from ..config import BRAND_NAME
from ..db import tx

from .core import ApiError, NO_END, Viewer, _roles, need_student, one, rows


def _ics_text(s: str) -> str:
    # a bare CR is a line break to some calendar apps: an organizer's title could add properties to every feed
    return s.replace("\r", "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> str:
    """RFC 5545: at most 75 octets a line, continued after a space, never inside a UTF-8 character."""
    out, cur, n = [], "", 0
    for ch in line:
        b = len(ch.encode())
        if n + b > 75:
            out.append(cur)
            cur, n = " ", 1
        cur, n = cur + ch, n + b
    return "\r\n".join([*out, cur])


def title_in(row: sqlite3.Row, lang: str | None) -> str:
    """A title in a reader's language: an event's or a post's translation (ai.py, mirror.py) where
    there is one, else as typed. For the bot's messages and the calendar, which otherwise show only the source language."""
    tr = json.loads(row["i18n"]) if "i18n" in row.keys() and row["i18n"] else {}
    return (tr.get(lang) or {}).get("title") or row["title"]


def _vevent(e: sqlite3.Row, link: str, lang: str | None = None) -> list[str]:
    """One event (with its org's name as org_name) as VEVENT lines, its title in lang where translated; a cancelled one
    says so, and calendars strike it."""
    utc = lambda ts: time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(ts))  # noqa: E731
    return ["BEGIN:VEVENT", f"UID:ev{e['id']}@kbtu-app", f"DTSTAMP:{utc(core.now())}", f"DTSTART:{utc(e['starts_at'])}", f"DTEND:{utc(end_of(e))}",
            # an online event: the word, never its link (event_ics checks no visibility)
            "SUMMARY:" + _ics_text(title_in(e, lang)), "LOCATION:" + _ics_text(texts.where(e["place"], e["online"] is not None, lang or "en")),
            "DESCRIPTION:" + _ics_text(f"{e['org_name']}\n{link}"),
            "URL:" + link, *(["STATUS:CANCELLED"] if e["status"] == "cancelled" else []), "END:VEVENT"]


def _calendar(lines: list[str], *head: str) -> str:
    return "\r\n".join(_fold(x) for x in ["BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:-//{BRAND_NAME}//EN", "METHOD:PUBLISH", *head, *lines, "END:VCALENDAR"]) + "\r\n"


def event_ics(con, eid: int, link: str) -> str:
    # Shared links have no viewer. Restricted events use the personal feed.
    e = one(con, """SELECT e.*, o.name AS org_name FROM events e JOIN orgs o ON o.id = e.org_id WHERE e.id = ? AND e.status = 'published'
        AND e.hidden_at IS NULL AND o.status != 'hidden' AND e.school IS NULL AND e.visibility = 'public'""", eid)
    if not e or not e["starts_at"]:
        raise ApiError("not_found")
    return _calendar(_vevent(e, link))


def cal_token(con, v: Viewer) -> str:
    """My calendar feed's secret: made once and kept, so a subscribed calendar stays subscribed."""
    need_student(v)
    t = one(con, "SELECT cal_token FROM users WHERE id = ?", v.id)[0]
    if not t:  # two first taps at once: only an empty one is set, both answer with the one kept
        with tx(con):
            con.execute("UPDATE users SET cal_token = ? WHERE id = ? AND cal_token IS NULL", (secrets.token_urlsafe(18), v.id))
            t = one(con, "SELECT cal_token FROM users WHERE id = ?", v.id)[0]
    return t


def reset_cal_token(con, v: Viewer) -> None:
    """A leaked feed address told where I'd be: the old one stops at once, the next tap on Calendar makes a new one."""
    need_student(v)
    with tx(con):
        con.execute("UPDATE users SET cal_token = NULL WHERE id = ?", (v.id,))


def calendar_owner(con, token: str) -> sqlite3.Row:
    u = one(con, """SELECT u.id, u.lang, u.role FROM users u JOIN students s ON s.user_id = u.id
        WHERE u.cal_token = ? AND s.manual = 0 AND u.banned_at IS NULL""", token) if token else None
    if not u:
        raise ApiError("not_found")
    return u


def cal_feed(con, token: str, link) -> str:
    """Everything I go to, from a month ago on: the phone's calendar refreshes it on its own (hourly asked), so a new
    registration shows up and a cancelled one goes; a cancelled event stays, struck through."""
    u = calendar_owner(con, token)
    # what the app would show me now: a club I left or was banned from keeps its team-only events to itself, a club the
    # admin hid is gone (else the feed keeps telling them)
    v = Viewer(u["id"], u["role"], True)
    roles, hidden = _roles(con, v), _hidden_orgs(con)
    evs = [e for e in rows(con, """SELECT e.*, o.name AS org_name FROM registrations r JOIN events e ON e.id = r.event_id JOIN orgs o ON o.id = e.org_id
        WHERE r.user_id = ? AND r.status IN ('going', 'hold') AND e.status IN ('published', 'cancelled') AND e.hidden_at IS NULL
        AND COALESCE(e.ends_at, e.starts_at + ?) > ? ORDER BY e.starts_at LIMIT 300""", u["id"], NO_END, core.now() - 30 * 86400)
        if _visible(con, v, e, roles, hidden)]
    body = _calendar([x for e in evs for x in _vevent(e, link(e["id"]), u["lang"])], "X-WR-CALNAME:" + _ics_text(BRAND_NAME), "REFRESH-INTERVAL;VALUE=DURATION:PT1H", "X-PUBLISHED-TTL:PT1H")
    calendar_owner(con, token)  # a reset or recovery can revoke the feed while it is being assembled
    return body


# the other domains' and organizing's, imported last (as seats.py does): each needs their names only
# when a function runs
from . import core  # noqa: E402
from .seats import end_of, _visible, _hidden_orgs  # noqa: E402
