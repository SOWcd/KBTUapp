"""Events found in a club's channel (clubs announce in Telegram and rarely add the event to Afisha).
A NEW post the mirror takes (mirror.take, from userbot.Mirror.post; never an edit, no sweep) that reads like an
announcement (`worth`: long enough, a date or a time in it, no model) gets ONE model call: the event form's own fill
prompt (eventfill.FILL, "today" being the post's day), which may also say it's no event. A future date and time: a DRAFT
of that club, never published by itself (a wrong date in Afisha is worse than none), with the post as its source: a person
publishes it, the club's or the app's admin. Only with SELF_PUBLISH (off: the privacy policy promises that person): an org
nobody in the app can publish for (no President, Vice or Head) gets it PUBLISHED at once, and a led org's draft nobody
touched for LATE goes out too (`publish_due`, hourly); the same announcement posted again in another language is `dup`.
Its leaders see it on top of Studio, the app's admins in Admin's queue (open it, or dismiss: Admin's event delete, with
its Undo); the club's President hears it once from the bot. Each post is looked at once (auto_events), whatever came of it.

With SELF_PUBLISH too, an org the creator trusts (orgs.auto_publish: admin auto-publish, a KBTU office such as its psychological service) gets
the event PUBLISHED at once instead, its followers told as by its own Publish, when the post itself says the day and the
time the model read (`clear`), within AHEAD_MAX, and at most PUBLISH_MAX a day; anything less certain stays a draft as
for everyone. A later edit of the post changes nothing (no post is looked at twice); Admin's event delete takes it down."""
from __future__ import annotations

import difflib
import json
import logging
import re
import time

import httpx

from .. import ai, llm
from ..db import tx
from .core import TZ, _event_cover, _once, at, day_start, log_action, now, one, org_ref, rows

log = logging.getLogger("kbtu.autoev")

MIN_TEXT = 60     # shorter is a caption, not an announcement
DAY_MAX = 10      # model calls per club a day at most: a channel posting dates all day costs no more
PUBLISH_MAX = 3   # a trusted org's events published by themselves a day at most: past it, drafts (a channel gone wrong floods no Afisha)
SELF_PUBLISH = False  # the policy: "An authorised person reviews an event draft before publishing it"; True only once its words say otherwise
AHEAD_MAX = 60 * 86400  # further off than that published by itself is more likely a misread date: a draft

_MONTHS = (r"(?:\u044f\u043d\u0432\u0430\u0440|\u0444\u0435\u0432\u0440\u0430\u043b|\u043c\u0430\u0440\u0442|\u0430\u043f\u0440\u0435\u043b|\u043c\u0430[\u0439\u044f]|\u0438\u044e\u043d|\u0438\u044e\u043b|\u0430\u0432\u0433\u0443\u0441\u0442|\u0441\u0435\u043d\u0442\u044f\u0431\u0440|\u043e\u043a\u0442\u044f\u0431\u0440|\u043d\u043e\u044f\u0431\u0440|\u0434\u0435\u043a\u0430\u0431\u0440"
           r"|\u049b\u0430\u04a3\u0442\u0430\u0440|\u0430\u049b\u043f\u0430\u043d|\u043d\u0430\u0443\u0440\u044b\u0437|\u0441\u04d9\u0443\u0456\u0440|\u043c\u0430\u043c\u044b\u0440|\u043c\u0430\u0443\u0441\u044b\u043c|\u0448\u0456\u043b\u0434\u0435|\u0442\u0430\u043c\u044b\u0437|\u049b\u044b\u0440\u043a\u04af\u0439\u0435\u043a|\u049b\u0430\u0437\u0430\u043d|\u049b\u0430\u0440\u0430\u0448\u0430|\u0436\u0435\u043b\u0442\u043e\u049b\u0441\u0430\u043d"
           r"|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)")
_WORDS = (r"\u0437\u0430\u0432\u0442\u0440\u0430|\u043f\u043e\u0441\u043b\u0435\u0437\u0430\u0432\u0442\u0440\u0430|\u0441\u0435\u0433\u043e\u0434\u043d\u044f|\u0435\u0440\u0442\u0435\u04a3|\u0431\u04af\u0433\u0456\u043d|tomorrow|tonight|today"
          r"|\u043f\u043e\u043d\u0435\u0434\u0435\u043b\u044c\u043d\u0438\u043a|\u0432\u0442\u043e\u0440\u043d\u0438\u043a|\u0441\u0440\u0435\u0434[\u0430\u0443]|\u0447\u0435\u0442\u0432\u0435\u0440\u0433|\u043f\u044f\u0442\u043d\u0438\u0446|\u0441\u0443\u0431\u0431\u043e\u0442|\u0432\u043e\u0441\u043a\u0440\u0435\u0441\u0435\u043d|\u0434\u04af\u0439\u0441\u0435\u043d\u0431\u0456|\u0441\u0435\u0439\u0441\u0435\u043d\u0431\u0456|\u0441\u04d9\u0440\u0441\u0435\u043d\u0431\u0456|\u0431\u0435\u0439\u0441\u0435\u043d\u0431\u0456|\u0436\u04b1\u043c\u0430|\u0441\u0435\u043d\u0431\u0456|\u0436\u0435\u043a\u0441\u0435\u043d\u0431\u0456"
          r"|monday|tuesday|wednesday|thursday|friday|saturday|sunday")
_DATEISH = re.compile(
    r"\b(?:[01]?\d|2[0-3])[:.][0-5]\d\b"                        # 19:00, 19.00
    r"|\b[0-3]?\d[./][01]?\d\b"                                 # 21.11, 21/11
    rf"|\b[0-3]?\d(?:-?(?:\u0433\u043e|\u0448\u0456|\u0448\u044b|th|st|nd|rd))?\s+{_MONTHS}"  # 21 \u043d\u043e\u044f\u0431\u0440\u044f, 21-\u0433\u043e \u043d\u043e\u044f\u0431\u0440\u044f, 21 \u049b\u0430\u0440\u0430\u0448\u0430, 21st Nov
    rf"|\b{_MONTHS}[a-z\u0430-\u044f\u04d9\u0456\u04a3\u0493\u04af\u04b1\u049b\u04e9\u04bb]*\s+[0-3]?\d\b"             # November 21, \u049b\u0430\u0440\u0430\u0448\u0430 21
    rf"|\b(?:{_WORDS})", re.I)


def worth(text: str, *, min_text: int = MIN_TEXT) -> bool:
    """A channel post worth the model's look: long enough, with a date or a time expression in it (ru, kk, en)."""
    return len(text.strip()) >= min_text and bool(_DATEISH.search(text))


# each month (ru stem, kk, en) and weekday (Monday first) on its own, for `clear`: the day the post says must be the
# model's day, not just any month or weekday in it
_MONTH = (r"\u044f\u043d\u0432\u0430\u0440|\u049b\u0430\u04a3\u0442\u0430\u0440|jan", r"\u0444\u0435\u0432\u0440\u0430\u043b|\u0430\u049b\u043f\u0430\u043d|feb", r"\u043c\u0430\u0440\u0442|\u043d\u0430\u0443\u0440\u044b\u0437|mar", r"\u0430\u043f\u0440\u0435\u043b|\u0441\u04d9\u0443\u0456\u0440|apr", r"\u043c\u0430[\u0439\u044f]|\u043c\u0430\u043c\u044b\u0440|may",
          r"\u0438\u044e\u043d|\u043c\u0430\u0443\u0441\u044b\u043c|jun", r"\u0438\u044e\u043b|\u0448\u0456\u043b\u0434\u0435|jul", r"\u0430\u0432\u0433\u0443\u0441\u0442|\u0442\u0430\u043c\u044b\u0437|aug", r"\u0441\u0435\u043d\u0442\u044f\u0431\u0440|\u049b\u044b\u0440\u043a\u04af\u0439\u0435\u043a|sep", r"\u043e\u043a\u0442\u044f\u0431\u0440|\u049b\u0430\u0437\u0430\u043d|oct",
          r"\u043d\u043e\u044f\u0431\u0440|\u049b\u0430\u0440\u0430\u0448\u0430|nov", r"\u0434\u0435\u043a\u0430\u0431\u0440|\u0436\u0435\u043b\u0442\u043e\u049b\u0441\u0430\u043d|dec")
_WEEKDAY = (r"\u043f\u043e\u043d\u0435\u0434\u0435\u043b\u044c\u043d\u0438\u043a|\u0434\u04af\u0439\u0441\u0435\u043d\u0431\u0456|monday", r"\u0432\u0442\u043e\u0440\u043d\u0438\u043a|\u0441\u0435\u0439\u0441\u0435\u043d\u0431\u0456|tuesday", r"\u0441\u0440\u0435\u0434[\u0430\u0443]|\u0441\u04d9\u0440\u0441\u0435\u043d\u0431\u0456|wednesday",
            r"\u0447\u0435\u0442\u0432\u0435\u0440\u0433|\u0431\u0435\u0439\u0441\u0435\u043d\u0431\u0456|thursday", r"\u043f\u044f\u0442\u043d\u0438\u0446|\u0436\u04b1\u043c\u0430|friday", r"\u0441\u0443\u0431\u0431\u043e\u0442|\u0441\u0435\u043d\u0431\u0456|saturday", r"\u0432\u043e\u0441\u043a\u0440\u0435\u0441\u0435\u043d|\u0436\u0435\u043a\u0441\u0435\u043d\u0431\u0456|sunday")
# today, tomorrow, the day after: by how many days after the post's own day
_REL = (r"\u0441\u0435\u0433\u043e\u0434\u043d\u044f|\u0431\u04af\u0433\u0456\u043d|today|tonight", r"\u0437\u0430\u0432\u0442\u0440\u0430|\u0435\u0440\u0442\u0435\u04a3|tomorrow", r"\u043f\u043e\u0441\u043b\u0435\u0437\u0430\u0432\u0442\u0440\u0430")
_LETTERS = r"a-z\u0430-\u044f\u0451\u04d9\u0456\u04a3\u0493\u04af\u04b1\u049b\u04e9\u04bb"


def clear(text: str, starts: int, posted: int) -> bool:
    """The post itself says the start the model read: its time as typed (19:00, 19.00), and elsewhere in it that very
    day: its number with its month (21.11, 21 \u043d\u043e\u044f\u0431\u0440\u044f, November 21), or a word that comes to it from the post's own day
    (tomorrow; Friday within the week). Published by itself only then."""
    t, ahead = time.gmtime(starts + TZ), (starts + TZ) // 86400 - (posted + TZ) // 86400
    hm = re.search(rf"(?<!\d)0?{t.tm_hour}[:.]{t.tm_min:02d}(?!\d)", text)
    if not hm:
        return False
    rest = text[:hm.start()] + " " + text[hm.end():]  # one token is the time or the day, never both ("21.11" at 21:11)
    d, m, mon = rf"0?{t.tm_mday}", rf"0?{t.tm_mon}", _MONTH[t.tm_mon - 1]
    days = [rf"(?<![\d.:]){d}[./]{m}(?![\d:])", rf"(?<!\d){d}(?:-?(?:\u0433\u043e|\u0448\u0456|\u0448\u044b|th|st|nd|rd))?\s+(?:{mon})",
            rf"\b(?:{mon})[{_LETTERS}]*\s+{d}(?!\d)"]
    if 0 <= ahead < len(_REL):
        days.append(rf"\b(?:{_REL[ahead]})\b")
    if 0 <= ahead < 7:
        days.append(rf"\b(?:{_WEEKDAY[t.tm_wday]})")
    return bool(re.search("|".join(days), rest, re.I))


NOT_ONE = """
First decide whether this is an announcement of one upcoming event people can come to. If it is not (a report on a past
event, news, a recruitment call, a list of several events, an ad), reply {"event": false} and nothing else. The same
announcement repeated in several languages (Russian, Kazakh, English) in one post is ONE event, never a list (lang and
tr above say how to fill it)."""


def answered(text: str) -> bool:
    """The model filled the form, or said it's no event."""
    x = assistant._parse(text)
    return x is not None and (x.get("event") is False or eventfill.fill_answered(text))


def claim(con, pid: int, text: str, posted: int) -> list[dict] | None:
    """The post taken for its one look (none before, its club active, under the day's cap): the model's messages; None: let be."""
    with tx(con):
        p = one(con, """SELECT p.org_id FROM posts p JOIN orgs o ON o.id = p.org_id AND o.status = 'active'
            WHERE p.id = ? AND p.hidden_at IS NULL""", pid)
        if not p or one(con, "SELECT 1 FROM auto_events WHERE post_id = ?", pid) \
                or one(con, "SELECT COUNT(*) FROM auto_events WHERE org_id = ? AND at > ?", p["org_id"], now() - 86400)[0] >= DAY_MAX:
            return None
        con.execute("INSERT INTO auto_events (post_id, org_id, at) VALUES (?, ?, ?)", (pid, p["org_id"], now()))
    day = time.gmtime(posted + TZ)  # "tomorrow" is the post's tomorrow (a first link takes posts of the last month)
    system = eventfill.FILL.format(today=f"{assistant.WEEKDAYS[day.tm_wday]}, {time.strftime('%Y-%m-%d', day)}") + NOT_ONE
    return [{"role": "system", "content": system}, {"role": "user", "content": text.strip()[:eventfill.FILL_MAX]}]


def _similar(a: str, b: str) -> bool:
    a, b = " ".join(a.casefold().split()), " ".join(b.casefold().split())
    return a in b or b in a or difflib.SequenceMatcher(None, a, b).ratio() >= 0.6


def made(con, pid: int, answer: str, text: str = "", posted: int | None = None) -> int | None:
    """The model's answer as the club's draft (a trusted org's: published, see the top): the event's id; None when it's
    no event, has no future day and time, or the club has it already (`dup`)."""
    f = form(answer, text)
    if not f:
        return None
    with tx(con):
        a = one(con, "SELECT org_id, event_id FROM auto_events WHERE post_id = ?", pid)
        if not a or a["event_id"]:
            return None
        if had := dup(con, a["org_id"], f, _trusted(con, a["org_id"])):
            groupfind.stand_aside(con, had)
        got = draft(con, a["org_id"], f, text, posted)
        if not got:
            return None
        eid, out = got
        con.execute("UPDATE auto_events SET event_id = ? WHERE post_id = ?", (eid, pid))
        cover(con, pid)
        if out:
            log_action(con, None, "event_autopublish", f"event:{eid}", json.dumps({"post": pid, "org": a["org_id"]}))
            return eid
        for (uid,) in rows(con, "SELECT user_id FROM org_members WHERE org_id = ? AND role = 'president'", a["org_id"]):
            notify(con, uid, "auto_event", f"ae:{eid}")
    return eid


def form(answer: str, text: str = "", *, redact_contacts: bool = False) -> dict | None:
    """The model's filled form with a future day and time (the post's meeting link: an online event); None: no event."""
    x = assistant._parse(answer) or {}
    f = eventfill.filled(answer, text, redact_contacts=redact_contacts)
    if x.get("event") is False or not {"title", "date", "start"} <= f.keys() or at(f["date"], f["start"]) <= now():
        return None
    return f


def dup(con, oid: int, f: dict, trusted: bool = False) -> int | None:
    """The club has this event already: any event that day with a like title; a trusted org's, any event within half an
    hour of it (a reminder post worded otherwise is no second event); any org's, a channel's other found event within half
    an hour (the same announcement posted again in another language). That event's id."""
    starts = at(f["date"], f["start"])
    day = day_start(starts)
    for e in rows(con, "SELECT id, title FROM events WHERE org_id = ? AND starts_at >= ? AND starts_at < ?", oid, day, day + 86400):
        if _similar(e["title"], f["title"]):
            return e["id"]
    near = one(con, """SELECT id FROM events WHERE org_id = ? AND starts_at BETWEEN ? AND ? AND status != 'cancelled'
        AND hidden_at IS NULL AND (? OR id IN (SELECT event_id FROM auto_events WHERE event_id IS NOT NULL))""",
               oid, starts - 1800, starts + 1800, int(trusted))
    return near["id"] if near else None


def draft(con, oid: int, f: dict, text: str, posted: int | None, by: int | None = None, own: bool = True) -> tuple[int, bool] | None:
    """Inside the caller's tx: the form (`form`) as the club's draft made by `by` (None: found by the app); (its id,
    published?). Published instead when the post is the trusted org's own (`own`), fresh, says the day and the time
    (`clear`), within AHEAD_MAX and under PUBLISH_MAX a day, its followers told as by its own Publish. None: `dup`."""
    trusted = own and _trusted(con, oid)
    lone = own and not _led(con, oid)  # nobody in the app can publish it: it goes out itself (form() checked title and a future start)
    if dup(con, oid, f, trusted):
        return None
    starts = at(f["date"], f["start"])
    ends = at(f.get("endDate") or f["date"], f.get("end") or "23:59") if f.get("endDate") or f.get("end") else None
    if ends is not None and ends <= starts and not f.get("endDate"):
        ends += 86400  # till past midnight
    if ends is not None and not starts < ends <= starts + 31 * 86400:
        ends = None
    e = {"title": f["title"], "description": f.get("description", ""), "starts_at": starts, "ends_at": ends, "place": f.get("place", ""),
         "emoji": f.get("emoji", "party_popper_3d"), "color": f.get("color", "#3B6BFF"), "created_by": by}
    if "onlineUrl" in f:  # a known meeting host's only (core.meet_link): online, no place
        e.update(place="", online=f["onlineUrl"])
    # ponytail: a stated price stays in the description: a paid event needs the club's own Kaspi details first
    if "tr" in f:
        e.update(organizing._own_tr({"tr": f["tr"]}, e))
    e["tint"] = organizing.shade(e["color"])
    t = now()  # one time for both: an untouched event is one whose updated_at is its created_at (cover)
    # a fresh post only (a first link takes the last month's: one a later post rescheduled stays a draft)
    out = SELF_PUBLISH and (lone or trusted and posted is not None and posted > t - 86400 and starts <= t + AHEAD_MAX and clear(text, starts, posted) \
        and one(con, """SELECT COUNT(*) FROM audit_log WHERE action = 'event_autopublish' AND at > ?
            AND json_extract(data, '$.org') = ?""", t - 86400, oid)[0] < PUBLISH_MAX)
    if out:
        e["published_at"] = t
    eid = con.execute(f"""INSERT INTO events (org_id, status, {', '.join(e)}, created_at, updated_at)
        VALUES (?, ?, {', '.join('?' * len(e))}, ?, ?)""", (oid, "published" if out else "draft", *e.values(), t, t)).lastrowid  # keys from above
    if out:
        _told(con, eid)
    return eid, bool(out)


def _told(con, eid: int) -> None:
    """Its followers hear as from its own Publish; nobody is asked to check it."""
    row = one(con, "SELECT * FROM events WHERE id = ?", eid)
    if organizing._tell_after(con, row) is None:
        organizing.tell_followers(con, row, row["org_id"], 0)


def _led(con, oid: int) -> bool:
    """The org has someone who can publish its events (President, Vice, Head)."""
    return bool(one(con, "SELECT 1 FROM org_members WHERE org_id = ? AND role IN ('president', 'vice', 'head')", oid))


LATE = 12 * 3600  # a led org's found draft nobody touched this long goes out by itself


def publish_due(con) -> int:
    """Hourly (chores): found drafts that still wait go to Afisha: an org nobody can publish for (any age, so the
    first run also clears the old ones), a led org's untouched one after LATE. Title and a future start are checked
    again; the others stay drafts. Staff hide one from Admin's queue (its delete, with its Undo). How many went out."""
    if not SELF_PUBLISH or not _once(con, "autoev_due", str(now() // 3600)):
        return 0
    n = 0
    for e in rows(con, f"""SELECT e.id, e.org_id, a.post_id FROM auto_events a JOIN events e ON e.id = a.event_id
            JOIN orgs o ON o.id = e.org_id AND o.status = 'active'
        WHERE e.status = 'draft' AND e.hidden_at IS NULL AND e.title != '' AND e.starts_at > ? AND e.visibility = 'public'
            AND (NOT EXISTS (SELECT 1 FROM org_members m WHERE m.org_id = e.org_id AND m.role IN ('president', 'vice', 'head'))
                 OR {UNTOUCHED} AND e.created_at <= ?)""", now(), now() - LATE):
        with tx(con):
            con.execute("UPDATE events SET status = 'published', published_at = ? WHERE id = ? AND status = 'draft'", (now(), e["id"]))
            log_action(con, None, "event_autopublish_due", f"event:{e['id']}", json.dumps({"post": e["post_id"], "org": e["org_id"]}))
            _told(con, e["id"])
        n += 1
    if n:
        log.info("autoev: %d found drafts published", n)
    return n


def _trusted(con, oid: int) -> bool:
    """The creator lets the org publish its found events itself (org_flags.auto_publish, admin auto-publish)."""
    return bool(one(con, """SELECT 1 FROM org_flags f JOIN orgs o ON o.id = f.org_id AND o.status = 'active'
        WHERE f.org_id = ? AND f.auto_publish = 1""", oid))


async def propose(con, cfg, http: httpx.AsyncClient, pid: int, text: str, posted: int) -> int | None:
    """A new channel post's one look (userbot.Mirror.post): the draft's id, or None. The model's failure drops it, said
    in the log only (the post stays looked at: no retries)."""
    if not worth(text) or not llm.available(cfg) or not (msgs := claim(con, pid, text, posted)):
        return None
    try:
        # a club's public announcement: the providers the policy names for public texts
        answer, _ = await llm.chat(cfg, http, msgs, con=con, only=ai.PUBLIC_PROVIDERS if ai_on(cfg) else ai.EU_ONLY, chain=ai.chain(cfg),
                                   max_tokens=3500, temperature=0.1, check=answered, timeout=30, effort="none")
    except (llm.Busy, llm.BadAnswers) as exc:
        log.warning("autoev: post %d: %s", pid, type(exc).__name__)
        return None
    return made(con, pid, answer, text, posted)


TALL_FOCUS = "0.500,0.200"  # a poster taller than wide (4:5, 3:4): its title sits high, the wide frames keep it in view
# an untouched draft: nobody saved it yet (the editor's save sets updated_at); +1: rows made before `at` above
UNTOUCHED = "e.status = 'draft' AND e.updated_at <= e.created_at + 1"
FRESH = "e.status != 'cancelled' AND e.updated_at <= e.created_at + 1"  # or published by itself (a trusted org's), untouched since


def cover(con, pid: int) -> None:
    """The post's picture as its draft's cover (the draft is the finished post), whenever it reaches the
    post (an album's photo after its caption: mirror.take calls this too), only while the draft (or the event a trusted
    org's post published) is untouched and has none:
    a cover a person set, or took off, stays. The event gets its own file row (event_cover, no owner) over the same
    stored picture (files are named by their content, media.store): the draft's delete drops that row, the post's
    take-down the post's (uncover), and the picture leaves the disk with the last row (account._drop_photo)."""
    with tx(con):
        r = one(con, f"""SELECT e.id AS eid, f.* FROM auto_events a
            JOIN events e ON e.id = a.event_id AND {FRESH} AND e.hidden_at IS NULL AND e.cover_file_id IS NULL
            JOIN posts p ON p.id = a.post_id AND p.hidden_at IS NULL JOIN files f ON f.id = p.photo_file_id WHERE a.post_id = ?""", pid)
        if not r:
            return
        own = one(con, "SELECT id FROM files WHERE path = ? AND kind = 'event_cover' AND owner_id IS NULL ORDER BY id LIMIT 1", r["path"])
        fid = own["id"] if own else con.execute("""INSERT INTO files (sha256, kind, mime, bytes, width, height, path, owner_id, created_at, color)
            VALUES (?, 'event_cover', ?, ?, ?, ?, ?, NULL, ?, ?)""", (r["sha256"], r["mime"], r["bytes"], r["width"], r["height"],
                                                                   r["path"], now(), r["color"])).lastrowid
        con.execute("UPDATE events SET cover_file_id = ?, cover_focus = ? WHERE id = ?",
                    (fid, TALL_FOCUS if (r["height"] or 0) > (r["width"] or 0) else None, r["eid"]))


def uncover(con, pid: int) -> list[str]:
    """A post taken down (newsfeed.wipe_post): its picture leaves its draft too while that is still the untouched draft
    wearing it; a published event, or a cover a person chose, keeps its own. Inside the caller's tx, before the post's
    photo goes; the files to remove from disk (none: the post's row still has the picture)."""
    r = one(con, f"""SELECT e.id, e.cover_file_id FROM auto_events a JOIN events e ON e.id = a.event_id AND {UNTOUCHED}
        JOIN files c ON c.id = e.cover_file_id AND c.kind = 'event_cover' AND c.owner_id IS NULL
        JOIN posts p ON p.id = a.post_id JOIN files f ON f.id = p.photo_file_id AND f.path = c.path WHERE a.post_id = ?""", pid)
    if not r:
        return []
    con.execute("UPDATE events SET cover_file_id = NULL, cover_focus = NULL WHERE id = ?", (r["id"],))
    return _drop_unused(con, r["cover_file_id"])


def from_posts(con, eids: list[int]) -> dict[int, str]:
    """Which of these drafts came from a channel post: event id -> the post's link."""
    if not eids:
        return {}
    return dict(rows(con, f"""SELECT a.event_id, p.tg_url FROM auto_events a JOIN posts p ON p.id = a.post_id
        WHERE a.event_id IN ({','.join('?' * len(eids))}) AND p.tg_url IS NOT NULL""", *eids))


def queue(con) -> list[dict]:
    """Admin's queue: the events found in channels and in groups (groupfind.py), still drafts of a coming event or published by themselves in the last 3 days untouched, not dismissed (an admin's delete hides it at once)."""
    found = rows(con, f"""SELECT o.*, e.id AS ev, e.title AS ev_title, e.starts_at AS ev_at, e.place AS ev_place, a.at AS found_at, a.url AS ev_url,
            e.cover_file_id, e.cover_focus, e.emoji AS ev_emoji, e.color AS ev_color, e.tint AS ev_tint
        FROM (SELECT x.event_id, x.at, p.tg_url AS url FROM auto_events x JOIN posts p ON p.id = x.post_id
            UNION ALL SELECT event_id, at, link FROM group_found) a JOIN events e ON e.id = a.event_id AND e.hidden_at IS NULL
            AND (e.status = 'draft' AND e.starts_at > {now()} OR e.status = 'published' AND e.published_at > {now() - 3 * 86400} AND EXISTS (
                SELECT 1 FROM audit_log l WHERE l.target = 'event:' || e.id AND l.action IN ('event_autopublish', 'event_autopublish_due')))
        JOIN orgs o ON o.id = e.org_id AND o.status = 'active' ORDER BY a.at""")
    return [{"id": r["ev"], "title": r["ev_title"], "startsAt": r["ev_at"], "place": r["ev_place"], "at": r["found_at"], "url": r["ev_url"],
             "org": org_ref(con, r), "cover": _event_cover(con, r, by=[]), "emoji": r["ev_emoji"], "color": r["ev_color"], "tint": r["ev_tint"]} for r in found]


from . import assistant, eventfill, groupfind, organizing  # noqa: E402  (they import the other domains last too)
from .account.consents import ai_on  # noqa: E402
from .account.settings import _drop_unused  # noqa: E402
from .seats import notify  # noqa: E402
