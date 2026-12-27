"""Events held outside KBTU, in tables of their own: they never enter the Afisha's lists, search, tickets or reports.
The app's admin pastes a link (eventpage.py reads it), gets a draft per event, and publishes or drops each one himself;
a student sees only published ones, told who runs it (not KBTU) and where its registration leads.
What the partner is told: `views`, the card opened, once a person a day (who opened is kept for that check until the
night, as link_opens), the app's staff never counted; `going`, the students whose "Going" stands now, the staff not counted either."""
from __future__ import annotations

import json
import re

import httpx

from ..db import tx
from . import core
from .core import _HOST, NO_END, ONLINE_MAX, ApiError, Viewer, _admin, at, day_of, log_action, need_student, one, rows

TELL = False  # the bot's word to those who switched outside events on (texts: outside_new): off until the owner approves the text
TELL_AFTER = 1800  # one link gives several cards: one message a day, half an hour after the day's first
KEEP = 7 * 86400   # a dropped or never published card, this long after its event
STATUSES = ("draft", "published", "dropped")


def link_ok(raw: str, upgrade: bool = True) -> str | None:
    """A link a student may be sent to: https (an http one made https, unless typed), a plain named host in ASCII (an
    IDN one as xn--, never a look-alike), no login, no port, at most ONLINE_MAX. None: refused."""
    if upgrade and raw[:7].lower() == "http://":
        raw = "https://" + raw[7:]
    try:
        u = httpx.URL(raw)
        s = str(u)
        ok = u.scheme == "https" and not u.userinfo and u.port is None and _HOST.fullmatch(u.raw_host.decode()) and len(s) <= ONLINE_MAX
    except (httpx.InvalidURL, ValueError):
        return None
    return s if ok and re.fullmatch(r"[\x21-\x7e]+", s) and "\\" not in s else None


def leads_to(url: str) -> str:
    """Where the button goes, for people: the site, and the channel on Telegram."""
    u = httpx.URL(url)
    host = u.raw_host.decode().removeprefix("www.")
    first = u.path.strip("/").split("/")[0]
    return f"{host}/{first}" if host == "t.me" and re.fullmatch(r"\w+", first) else host


def _when(date: str, start: str | None, end_date: str | None, end: str | None) -> dict:
    """The form's days and times as the row's. No start written: timed = 0, the day alone, never a guessed hour.
    over_at: when it leaves the list."""
    starts = at(date, start or "00:00")
    ends = at(end_date or date, end or "23:59") if end_date or end else None
    if ends is not None and ends <= starts and not end_date:
        ends += 86400  # till past midnight
    if ends is not None and not starts < ends <= starts + 366 * 86400:
        raise ApiError("bad_input", "end")
    return {"starts_at": starts, "timed": int(bool(start)), "ends_at": ends, "over_at": ends or starts + (NO_END if start else 86400)}


def _shape(con, e) -> dict:
    return {"id": e["id"], "title": e["title"], "description": e["description"], "startsAt": e["starts_at"], "endsAt": e["ends_at"],
            "timed": bool(e["timed"]), "place": e["place"], "url": e["url"], "leadsTo": leads_to(e["url"]),
            "cover": core.photo(con, e["cover_file_id"]), "emoji": e["emoji"], "color": e["color"], "outside": True}


def _open(con, eid: int):
    e = one(con, "SELECT * FROM outside_events WHERE id = ? AND status = 'published' AND over_at > ?", eid, core.now())
    if not e:
        raise ApiError("not_found")
    return e


def listed(con, v: Viewer) -> list[dict]:
    """The Afisha's "Outside KBTU" filter: what is published and not over."""
    mine = {r[0] for r in rows(con, "SELECT event_id FROM outside_going WHERE user_id = ?", v.id)}
    return [{**_shape(con, e), "going": e["id"] in mine} for e in
            rows(con, "SELECT * FROM outside_events WHERE status = 'published' AND over_at > ? ORDER BY starts_at, id", core.now())]


def shown(con) -> bool:
    """The Settings switch has a meaning: something is published and the notices go out."""
    return TELL and bool(one(con, "SELECT 1 FROM outside_events WHERE status = 'published' LIMIT 1"))


def opened(con, v: Viewer, eid: int) -> None:
    with tx(con):
        _open(con, eid)
        if v.role == "user" and con.execute("INSERT OR IGNORE INTO outside_opens (event_id, user_id, day) VALUES (?, ?, ?)",
                                            (eid, v.id, day_of(core.now()))).rowcount:
            con.execute("UPDATE outside_events SET views = views + 1 WHERE id = ?", (eid,))


def going(con, v: Viewer, eid: int, on: object) -> dict:
    need_student(v)
    if not isinstance(on, bool):
        raise ApiError("bad_input")
    with tx(con):
        core.need_current_student(con, v)
        _open(con, eid)
        if on:
            con.execute("INSERT OR IGNORE INTO outside_going (event_id, user_id, created_at) VALUES (?, ?, ?)", (eid, v.id, core.now()))
        else:
            con.execute("DELETE FROM outside_going WHERE event_id = ? AND user_id = ?", (eid, v.id))
    return {"going": on}


# ---------------------------------------------------------------- the app's admin

def _staff_shape(con, e) -> dict:
    return {**_shape(con, e), "status": e["status"], "source": e["source"], "views": e["views"], "over": e["over_at"] <= core.now(),
            "going": one(con, """SELECT COUNT(*) FROM outside_going g JOIN users u ON u.id = g.user_id AND u.role = 'user'
                WHERE g.event_id = ?""", e["id"])[0]}


def queue(con, v: Viewer) -> list[dict]:
    """Drafts first, then the published ones, the newest event first (an old one keeps its counts for the partner)."""
    _admin(v)
    return [_staff_shape(con, e) for e in rows(con, """SELECT * FROM outside_events WHERE status = 'draft' ORDER BY starts_at, id""")] \
        + [_staff_shape(con, e) for e in rows(con, "SELECT * FROM outside_events WHERE status = 'published' ORDER BY starts_at DESC, id DESC LIMIT 100")]


def take(con, v: Viewer, source: str, found: list[dict], cover: dict | None) -> dict:
    """The link's events as drafts. Not again: one that is over, or one kept or dropped before (the same name that day,
    as it was read or as it was corrected), so a weekly digest pasted again brings only what is new. cover: the page's picture, for a link with one event."""
    _admin(v)
    out = {"made": 0, "over": 0, "had": 0}
    with tx(con):
        for f in found:
            f = f | {k: s for k, most in (("title", 80), ("place", 80), ("description", 2000)) if (s := _tidy(f.get(k, ""), most)) or k in f}
            if not f["title"]:
                continue
            try:
                w = _when(f["date"], f.get("start"), f.get("endDate"), f.get("end"))
            except ApiError:  # the page's end makes no sense: the day alone
                w = _when(f["date"], f.get("start"), None, None)
            day = at(f["date"], "00:00")
            if w["over_at"] <= core.now():
                out["over"] += 1
            elif any(f["title"].casefold() in (r["title"].casefold(), r["read_title"].casefold()) for r in rows(
                    con, "SELECT title, read_title FROM outside_events WHERE read_day = ? OR starts_at >= ? AND starts_at < ?", day, day, day + 86400)):
                out["had"] += 1
            else:
                e = {**w, "title": f["title"], "description": f.get("description", ""), "place": f.get("place", ""), "url": f["url"],
                     "source": source, "read_title": f["title"], "read_day": day,
                     "cover_file_id": core.add_photo(con, v, cover)["id"] if cover else None, "emoji": f.get("emoji", "sparkles_3d"), "color": f.get("color", "#3B6BFF"),
                     "created_by": v.id, "created_at": core.now()}
                con.execute(f"INSERT INTO outside_events ({', '.join(e)}) VALUES ({', '.join('?' * len(e))})", tuple(e.values()))  # keys from above
                out["made"] += 1
    return out


def _tidy(s: str, most: int) -> str:
    """No control, zero-width or text-direction characters: a page could make a name read as another."""
    from ..formimport import _text as tidy
    return tidy(s, most)


def _text(body: dict, key: str, most: int, least: int = 0) -> str:
    s = body.get(key)
    if not isinstance(s, str) or not least <= len(s := s.strip()) <= most:
        raise ApiError("bad_input", key)
    return _tidy(s, most)


def save(con, v: Viewer, eid: int, body: dict) -> dict:
    """The form (whole, or none of it) and the card's status, together: Publish sends both. A dropped card keeps its row
    for the Undo; a published one may be dropped too (it leaves every student's list at once, and comes back even once over: its counts stay)."""
    _admin(v)
    with tx(con):
        e = one(con, "SELECT * FROM outside_events WHERE id = ?", eid)
        if not e:
            raise ApiError("not_found")
        new = {}
        if "title" in body:
            date, start, end_date, end = (body.get(k) or None for k in ("date", "start", "endDate", "end"))
            if not eventfill._date(date) or start and not eventfill._hhmm(start) or end_date and not eventfill._date(end_date) \
                    or end and not eventfill._hhmm(end):
                raise ApiError("bad_input", "date")
            url = link_ok(_text(body, "url", ONLINE_MAX, 1), upgrade=False)
            if not url:
                raise ApiError("bad_input", "url")
            new = {**_when(date, start, end_date, end), "title": " ".join(_text(body, "title", 80, 2).split()), "url": url,
                   "description": _text(body, "description", 2000), "place": _text(body, "place", 80),
                   "cover_file_id": evfields._cover(con, v, body, e["cover_file_id"])}
        status = body.get("status", e["status"])
        if status not in STATUSES:
            raise ApiError("bad_input", "status")
        out = status == "published" and e["status"] != "published"
        if out and e["published_at"] is None and new.get("over_at", e["over_at"]) <= core.now():
            raise ApiError("closed")
        new |= {"status": status, "published_at": e["published_at"] or (core.now() if out else None)}
        con.execute(f"UPDATE outside_events SET {', '.join(f'{k} = ?' for k in new)} WHERE id = ?", (*new.values(), eid))  # keys from above
        retire(con, e["cover_file_id"])  # replaced or taken off: one still on it stays
        if status != e["status"]:
            log_action(con, v.id, f"outside_{status}", f"outside:{eid}", json.dumps({"title": new.get("title", e["title"])}, ensure_ascii=False))
        if out and TELL and e["published_at"] is None:  # an Undo is no news
            seats.notify_many(con, "outside_new", f"xe:{day_of(core.now())}", "SELECT id AS user_id FROM users WHERE n_outside = 1 AND id != ?",
                              v.id, after=core.now() + TELL_AFTER)
        return _staff_shape(con, one(con, "SELECT * FROM outside_events WHERE id = ?", eid))


def news(con, day: int) -> list:
    """What the day's message names: published that Almaty day, still up and ahead."""
    return rows(con, """SELECT title FROM outside_events WHERE status = 'published' AND published_at >= ? AND published_at < ? AND over_at > ?
        ORDER BY starts_at, id""", day * 86400 - core.TZ, (day + 1) * 86400 - core.TZ, core.now())


def sweep(con) -> None:
    """Nightly: who opened a card goes (the counts stay); a card that never went out goes a week after its event. A
    cover nothing shows any more leaves with its uploader's unused ones (settings.trim_covers)."""
    with tx(con):
        con.execute("DELETE FROM outside_opens WHERE day < ?", (day_of(core.now()),))
        con.execute("DELETE FROM outside_events WHERE published_at IS NULL AND over_at < ?", (core.now() - KEEP,))


from . import eventfill, evfields, seats  # noqa: E402  (they import the other domains last too)
from .account.settings import retire  # noqa: E402
