"""Comments, reports, take-downs and their undo."""
from __future__ import annotations

import json
import sqlite3

from .. import swear
from ..db import tx

from .core import (ApiError, NOT_BLOCKED, PERSON, PERSON_COLS, Viewer, _org, can, deleting, log_action, need_student, one, org_ref,
    person_ref, rows, shown_name)


# ---------------------------------------------------------------- comments and reports

COMMENTS_A_MINUTE, REPORTS_A_DAY = 10, 20


def _sees_event(con, v: Viewer, eid: int) -> bool:
    try:
        _thread(con, v, "event", eid)
    except ApiError:
        return False
    return True


def _thread(con, v: Viewer, kind: str, tid: int) -> sqlite3.Row:
    """The post or event a comment thread hangs under, if the viewer can see it."""
    if kind == "post":
        p = one(con, """SELECT * FROM posts WHERE id = ? AND hidden_at IS NULL
                     AND org_id NOT IN (SELECT id FROM orgs WHERE status = 'hidden')""", tid)  # the feed's own rules (posts())
        if not p or (p["audience"] == "clubs" and not one(con, "SELECT 1 FROM org_members WHERE user_id = ?", v.id)):
            raise ApiError("not_found")
        return p
    if kind == "event":
        return _event(con, v, tid)
    raise ApiError("not_found")


def _moderates(con, v: Viewer, org: int) -> bool:
    return v.role in ("admin", "moderator") or can(con, v, org, "posts")


def comments(con, v: Viewer, kind: str, tid: int) -> dict:
    """Comments under a post or an event: questions to the organizer ("where's the entrance?"). Students read and write
    (short names); the club's Head+ answer as the club, take any down and turn the thread off; authors take theirs."""
    need_student(v)
    t = _thread(con, v, kind, tid)
    # the flags are the club's own (Head+ with posts): the app's staff see the thread as any student does; they act in
    # Admin (the reports), where _moderates still lets them
    org = org_ref(con, _org(con, t["org_id"]))
    lead = head = can(con, v, t["org_id"], "posts")
    if lead and kind == "event":  # read: Studio's "questions waiting" go, for me
        con.execute("INSERT OR REPLACE INTO comment_reads (event_id, user_id, last_id) SELECT ?, ?, COALESCE(MAX(id), 0) FROM comments WHERE event_id = ?",
                    (tid, v.id, tid))
    col = "post_id" if kind == "post" else "event_id"
    # mine held for a look (note, below) stand in their place, to me alone; the club still reads every question
    found = rows(con, f"""SELECT c.id AS cid, c.user_id, c.as_org, c.body, c.created_at, c.reply_to, c.note, c.deleted_at, {PERSON_COLS} FROM comments c
                 JOIN users u ON u.id = c.user_id LEFT JOIN students s ON s.user_id = u.id
                 WHERE c.{col} = ? AND (c.deleted_at IS NULL OR c.note IS NOT NULL AND c.user_id = ?)
                 AND (c.as_org = 1 OR ? OR {NOT_BLOCKED.format(u="c.user_id")})
                 ORDER BY c.created_at, c.id LIMIT 300""", tid, v.id, head, v.id)
    by_id = {c["cid"]: c for c in found}  # a reply quotes the comment it answers while that is still up
    quote = lambda q: {"id": q["cid"], "name": org["name"] if q["as_org"] else person_ref(q)["name"], "body": q["body"][:140]} if q else None  # noqa: E731
    items = [{"id": c["cid"], "person": None if c["as_org"] else person_ref(c), "org": org if c["as_org"] else None, "body": c["body"],
              "at": c["created_at"], "mine": c["user_id"] == v.id, "canDelete": head or c["user_id"] == v.id, "replyTo": quote(by_id.get(c["reply_to"])),
              **({"held": "ai" if c["note"] == "check" and c["created_at"] < core.now() - CHECK_OVER else c["note"]} if c["deleted_at"] else {})} for c in found]  # no answer: a moderator's now
    return {"items": items, "on": bool(t["comments_on"]), "canModerate": head, "asOrg": org if lead else None}


# The check (as the Forum's, ai.screen_reply), in comments.note: 'check' while the AI hasn't answered, then its doubt. A
# clean comment shows at once and the AI looks after; one with a word of swear.py's lists (local, microseconds) is written
# held, deleted_at set so that nothing reads it, and shows when the AI or a moderator says it is fine. HARM holds one that
# was up. What keeps a note waits for a moderator (report_queue). NULL: nothing to look at.
NOTED = "(note IS NOT NULL AND (note != 'check' OR created_at < ?))"  # an unanswered look: a moderator's after CHECK_OVER


def _tell(con, uid: int, kind: str, tid: int, org: int, cid: int, at: int, to: sqlite3.Row | None, askers: set[int] | None) -> None:
    """The bot, as the comment shows: a question pings the club's Head+ (hourly at most); an answer (the club's Head+
    write, as the club or as themselves) pings the askers (_askers, None: not the club's answer). at: when it was written, so
    that one hidden and let in again tells nobody twice."""
    if askers is not None:
        for u in sorted(askers):
            notify(con, u, "comment_answer", f"ca:{tid}:{cid}")
    elif kind == "event":
        for (u,) in rows(con, "SELECT user_id FROM org_members WHERE org_id = ? AND role IN ('president', 'vice', 'head') AND user_id != ?", org, uid):
            notify(con, u, "comment_question", f"cq:{tid}:{at // 3600}")
    if to and to["user_id"] != uid and to["user_id"] not in (askers or ()):  # its author hears it, replies in a thread merged by the hour
        notify(con, to["user_id"], "comment_reply", f"cr:{kind}:{tid}:{at // 3600}")


def _askers(con, kind: str, tid: int, lead: bool) -> set[int] | None:
    """Whom the club's answer is for, read before it is in the thread: _asking counts to the last answer."""
    return {r["user_id"] for r in _asking(con, tid)} if lead and kind == "event" else None


def _show(con, cid: int) -> None:
    """A held comment is fine: in the thread now, and whom it is for hears of it."""
    c = one(con, "SELECT * FROM comments WHERE id = ?", cid)
    kind, tid = ("event", c["event_id"]) if c["event_id"] else ("post", c["post_id"])
    org = one(con, f"SELECT org_id FROM {kind}s WHERE id = ?", tid)[0]
    to = one(con, "SELECT id, user_id FROM comments WHERE id = ? AND deleted_at IS NULL", c["reply_to"])
    lead = bool(c["as_org"]) or can(con, Viewer(c["user_id"], "user", True), org, "posts")
    _tell(con, c["user_id"], kind, tid, org, cid, c["created_at"], to, _askers(con, kind, tid, lead))
    con.execute("UPDATE comments SET deleted_at = NULL, note = NULL WHERE id = ?", (cid,))
    # Studio's "questions waiting" goes by ids: whoever read on past it meanwhile hasn't seen this one
    # ponytail: one let in after the club wrote again counts as answered (_asking); an order of its own if clubs miss them
    con.execute("UPDATE comment_reads SET last_id = MIN(last_id, ?) WHERE event_id = ?", (cid - 1, c["event_id"]))


def comment_settle(con, cid: int, verdict: str | None) -> None:
    """The AI's look at a comment (no answer leaves it as it stands): 'ok' shows a held one, HARM holds one that is up,
    any other doubt is a note. Never over a moderator's decision (the note is gone then)."""
    with tx(con):
        c = verdict and one(con, "SELECT deleted_at FROM comments WHERE id = ? AND note = 'check'", cid)
        if not c:
            return
        if verdict == "ok":
            if c["deleted_at"]:
                return _show(con, cid)
            con.execute("UPDATE comments SET note = NULL WHERE id = ?", (cid,))
        elif verdict in HARM and not c["deleted_at"]:
            con.execute("UPDATE comments SET note = ?, deleted_at = ? WHERE id = ?", (verdict, core.now(), cid))
            log_action(con, None, "comment_ai_hide", f"comment:{cid}")
        else:
            # deleted_at as it was: its author's open thread is told where it stands (the trigger live_comments)
            con.execute("UPDATE comments SET note = ?, deleted_at = deleted_at WHERE id = ?", (NOTE.get(verdict, verdict), cid))


RESENT = 600  # seconds: the same words again within this are the same comment sent twice


def add_comment(con, v: Viewer, kind: str, tid: int, body: object, as_org: object, reply_to: object = None,
                look: bool = False) -> tuple[dict, int | None]:
    """The thread with my comment in it, and its id when the AI should look at it (look: the AI is on; comment_settle)."""
    with tx(con):
        need_student(v)
        apple.need_terms(con, v)
        t = _thread(con, v, kind, tid)
        text = str(body or "").strip()
        col = "post_id" if kind == "post" else "event_id"
        to = None
        if reply_to is not None:  # a reply: to a comment still up in this thread
            to = one(con, f"SELECT id, user_id FROM comments WHERE id = ? AND {col} = ? AND deleted_at IS NULL", reply_to, tid) if isinstance(reply_to, int) else None
            if not to:
                raise ApiError("bad_input")
        if not 1 <= len(text) <= 500:
            raise ApiError("bad_input")
        if not t["comments_on"]:
            raise ApiError("closed")
        lead = can(con, v, t["org_id"], "posts")
        if as_org and not lead:
            raise ApiError("forbidden")
        if one(con, "SELECT COUNT(*) FROM comments WHERE user_id = ? AND created_at > ?", v.id, core.now() - 60)[0] >= COMMENTS_A_MINUTE:
            raise ApiError("rate_limited")
        # the same words again this soon: a resend after the first send's answer was lost on a bad network, not a second
        # comment; the thread as it is (with the first one) is its answer
        if one(con, f"""SELECT 1 FROM comments WHERE {col} = ? AND user_id = ? AND body = ? AND as_org = ? AND reply_to IS ?
                AND (deleted_at IS NULL OR note IS NOT NULL) AND created_at > ?""", tid, v.id, text, int(bool(as_org)), to["id"] if to else None, core.now() - RESENT):
            return comments(con, v, kind, tid), None
        held = swear.find(text) is not None
        now, askers = core.now(), _askers(con, kind, tid, lead)
        cid = con.execute(f"INSERT INTO comments ({col}, user_id, as_org, body, created_at, reply_to, note, deleted_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                          (tid, v.id, int(bool(as_org)), text, now, to["id"] if to else None, "check" if held or look else None, now if held else None)).lastrowid
        if not held:
            _tell(con, v.id, kind, tid, t["org_id"], cid, now, to, askers)
    return comments(con, v, kind, tid), cid if look else None


def delete_comment(con, v: Viewer, cid: int) -> None:
    """Taken down, not erased (the reports keep pointing at something)."""
    with tx(con):
        c = one(con, "SELECT * FROM comments WHERE id = ? AND (deleted_at IS NULL OR note IS NOT NULL AND user_id = ?)", cid, v.id)
        if not c:
            raise ApiError("not_found")
        org = one(con, "SELECT org_id FROM posts WHERE id = ?", c["post_id"]) if c["post_id"] else one(con, "SELECT org_id FROM events WHERE id = ?", c["event_id"])
        if c["user_id"] != v.id and not _moderates(con, v, org["org_id"]):
            raise ApiError("forbidden")
        con.execute("UPDATE comments SET deleted_at = ?, deleted_by = ?, note = NULL WHERE id = ?", (core.now(), v.id, cid))


def set_comments_on(con, v: Viewer, kind: str, tid: int, on: object) -> dict:
    with tx(con):
        t = _thread(con, v, kind, tid)
        if not _moderates(con, v, t["org_id"]):
            raise ApiError("forbidden")
        con.execute(f"UPDATE {'posts' if kind == 'post' else 'events'} SET comments_on = ? WHERE id = ?", (int(bool(on)), tid))
    return comments(con, v, kind, tid)


REPORT_NOTE = 500  # characters of "what's wrong", optional


def report(con, v: Viewer, target: object, tid: object, reason: object, note: object = None) -> None:
    """"Report" → the moderators' queue (one sheet for every thing: a reason and, if they like, a few words). One open
    report per person and thing: a repeat while it waits updates it, free; after a decision they may report again.
    20 new a day."""
    with tx(con):
        apple.may_report(v)
        # a photo's own three with the Gallery on (GALLERY): "breaks the rules", "not from this event" (a meme), "I'm in it and against it"
        if target not in ("post", "comment", "event", "user", "photo", "ask", "fpost") \
                or reason not in (("rules", "offtopic", "me") if target == "photo" and gallery.on(v) else ()) + ("spam", "insult", "danger", "other") \
                or not isinstance(tid, int) or isinstance(tid, bool) or not (note is None or isinstance(note, str)):
            raise ApiError("bad_input")
        note = (note or "").strip() or None
        if note and len(note) > REPORT_NOTE:
            raise ApiError("bad_input")
        if target == "photo":  # an album or Gallery photo (its file id): hidden for me at once, for everyone at PHOTO_HIDE people
            # one file can sit in several albums (the same picture added twice): any album I can see will do
            ps = rows(con, "SELECT event_id, added_by FROM event_photos WHERE file_id = ?", tid)
            g = one(con, "SELECT user_id, event_id FROM gallery_photos WHERE file_id = ?", tid)
            if (g and g["user_id"] == v.id) or any(p["added_by"] == v.id for p in ps) \
                    or not (any(_sees_event(con, v, p["event_id"]) for p in ps) or (g and g["event_id"] is None and gallery.on(v))):
                raise ApiError("not_found")
        elif target == "user":  # a profile: its nick, own photo and "about me"
            if tid == v.id or not one(con, "SELECT 1 FROM students WHERE user_id = ?", tid):
                raise ApiError("not_found")
        elif target == "ask":  # a forum request (forum.py): not my own, still up, one this caller may see
            if not one(con, "SELECT 1 FROM asks WHERE id = ? AND status = 'live' AND user_id != ?", tid, v.id) or not may_touch_ask(con, tid):
                raise ApiError("not_found")
        elif target == "fpost":  # a post in the forum channel (fchannel.py): in the channel now, not my own; whose stays hidden
            if tgcomments.report_closed(con, v.id):  # their reports count no more, here as in the group
                return
            if not one(con, "SELECT 1 FROM fchan_posts WHERE id = ? AND status = 'live' AND tg_msg > 0 AND user_id != ?", tid, v.id):
                raise ApiError("not_found")
        elif target == "comment":
            c = one(con, "SELECT post_id, event_id, user_id FROM comments WHERE id = ? AND deleted_at IS NULL", tid)
            if not c or c["user_id"] == v.id:  # my own comment I delete, not report
                raise ApiError("not_found")
            _thread(con, v, "post" if c["post_id"] else "event", c["post_id"] or c["event_id"])
        else:
            _thread(con, v, target, tid)
        if con.execute("UPDATE reports SET reason = ?, note = COALESCE(?, note) WHERE reporter_id = ? AND target = ? AND target_id = ? AND status = 'open'",
                       (reason, note, v.id, target, tid)).rowcount:
            return
        if one(con, "SELECT COUNT(*) FROM reports WHERE reporter_id = ? AND created_at > ?", v.id, core.now() - 86400)[0] >= REPORTS_A_DAY:
            raise ApiError("rate_limited")
        # a channel post: its words now, so an edit before the decision can't hide what was reported
        body = one(con, "SELECT body FROM fchan_posts WHERE id = ?", tid)[0] if target == "fpost" else None
        con.execute("INSERT OR IGNORE INTO reports (reporter_id, target, target_id, reason, note, created_at, body) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (v.id, target, tid, reason, note, core.now(), body))
        if target == "user":  # never suggested to each other (People you may know), the report resolved later included
            pymk.forget(con, v.id, tid)
        if target == "event":
            _urgent_event(con, tid)
        if target == "fpost":  # one with photos leaves the channel at two people's reports
            fchannel.reported(con, tid)


EVENT_ALARM = 3  # different people's open reports of an event: the moderators hear at once (it isn't hidden)


def _urgent_event(con, eid: int) -> None:
    """The 3rd person reporting an event: an urgent work item to the moderators (Admin's report queue decides). The ref
    is its oldest open report, so a new round after a decision rings again; the same round only once."""
    r = one(con, "SELECT COUNT(DISTINCT reporter_id), MIN(id) FROM reports WHERE target = 'event' AND target_id = ? AND status = 'open'", eid)
    if r[0] >= EVENT_ALARM:
        notify_staff(con, _mods(con), "event_reported", f"er:{eid}:{r[1]}")


def _about(con, target: str, tid: int) -> int | None:
    """Whose the reported thing is: the person, a comment's author, a photo's uploader, taken down or not (a club's post or event: nobody's)."""
    r = (one(con, "SELECT ?", tid) if target == "user" else one(con, "SELECT user_id FROM comments WHERE id = ?", tid) if target == "comment"
         else one(con, """SELECT COALESCE((SELECT user_id FROM gallery_photos WHERE file_id = ?), (SELECT added_by FROM event_photos WHERE file_id = ?),
                  (SELECT user_id FROM takedowns WHERE target = 'photo' AND target_id = ?))""", tid, tid, tid) if target == "photo"
         else one(con, "SELECT user_id FROM asks WHERE id = ?", tid) if target == "ask"
         else one(con, "SELECT user_id FROM fchan_posts WHERE id = ?", tid) if target == "fpost" else None)
    return r[0] if r else None


FPOST_UP = "(status = 'live' OR status = 'hidden' AND why = 'reports')"  # in the channel, or out by its reports (fchannel.reported) and waiting
FORUM_TARGETS = ("ask", "fpost", "tgc", "fchan", "fchanr", "fchane", "tgreport", "subject_hold")


def report_queue(con, v: Viewer, *, forum: bool = True) -> list[dict]:
    """The admin's queue: one row per reported thing still up, the reasons counted, oldest first."""
    _mod(v)
    out = []
    for r in rows(con, """SELECT target, target_id, MIN(created_at) AS first, COUNT(*) AS n, GROUP_CONCAT(reason) AS reasons FROM reports
            WHERE status = 'open' GROUP BY target, target_id ORDER BY first"""):
        if not forum and r["target"] in FORUM_TARGETS:
            continue
        if r["target"] == "comment":
            c = one(con, "SELECT body, post_id, event_id, note, deleted_at FROM comments WHERE id = ? AND (deleted_at IS NULL OR note IS NOT NULL)", r["target_id"])
            text, where = (c["body"], ("post", c["post_id"]) if c["post_id"] else ("event", c["event_id"])) if c else (None, None)
        elif r["target"] == "user":  # what the person wrote about themselves: the nick and "about me" (the photo shows on the card)
            p = one(con, PERSON + " WHERE u.id = ?", r["target_id"])
            text, where = (" · ".join(x for x in (shown_name(p), one(con, "SELECT bio FROM users WHERE id = ?", p["id"])[0]) if x),
                           ("person", r["target_id"])) if p else (None, None)
        elif r["target"] == "photo":  # the picture itself is the thing to look at
            p = one(con, """SELECT f.path, (SELECT MAX(event_id) FROM event_photos WHERE file_id = f.id) AS eid FROM files f WHERE f.id = ?
                AND (EXISTS (SELECT 1 FROM event_photos WHERE file_id = f.id) OR EXISTS (SELECT 1 FROM gallery_photos WHERE file_id = f.id))""", r["target_id"])
            # a Gallery post of no event: the photo itself opens (where: gallery)
            text, where = (f"media/{p['path']}.t.webp", ("event", p["eid"]) if p["eid"] else ("gallery", r["target_id"])) if p else (None, None)
        elif r["target"] == "ask":  # a forum request: its words (forum.py hides it only with three reports and the AI, or here)
            a = may_touch_ask(con, r["target_id"]) and one(con, "SELECT title, body FROM asks WHERE id = ? AND status IN ('live', 'held')", r["target_id"])
            text, where = (" · ".join(x for x in (a["title"], a["body"][:400]) if x), ("ask", r["target_id"])) if a else (None, None)
        elif r["target"] == "fpost":  # a forum channel post: its words, and the way to it in the channel (an anonymous one names nobody)
            p = one(con, f"SELECT body, tg_msg, anon, nick_a, nick_n, user_id, why FROM fchan_posts WHERE id = ? AND {FPOST_UP}", r["target_id"])
            # whose it is, with the card itself (a post out by its reports, or older than a week, is in no moderators' list):
            # a signed one its author, an anonymous one only its random nick
            au = p and not p["anon"] and one(con, PERSON + " WHERE u.id = ?", p["user_id"])
            who = {"anon": bool(p["anon"]), "nick": fchannel._nick(p), "author": person_ref(au) if au else None} if p else {}
            text, where = (fchannel.words(con, r["target_id"], p["body"]), ("fpost", r["target_id"], p["tg_msg"])) if p else (None, None)  # a poll's options too
            photos = fchannel._photos(con, [r["target_id"]]).get(r["target_id"], [])
            # edited since: the words as they were reported, oldest report's first
            was = one(con, """SELECT body FROM reports WHERE target = 'fpost' AND target_id = ? AND status = 'open' AND body IS NOT NULL
                ORDER BY id LIMIT 1""", r["target_id"])
            was = was[0] if was and p and was[0] != p["body"] else None
        elif r["target"] == "post":
            # no post screen of its own to open: its words are the thing to judge, title and body
            p = one(con, "SELECT title, body FROM posts WHERE id = ? AND hidden_at IS NULL", r["target_id"])
            text, where = (" · ".join(x for x in (p["title"], (p["body"] or "")[:400]) if x), ("post", r["target_id"])) if p else (None, None)
        else:
            e = one(con, "SELECT title FROM events WHERE id = ? AND hidden_at IS NULL", r["target_id"])
            text, where = (e["title"], ("event", r["target_id"])) if e else (None, None)
        if _about(con, r["target"], r["target_id"]) == v.id:  # about me: another moderator decides (the notes could name the reporter)
            continue
        if text is None:  # already gone: nothing to decide (close_gone closes its reports; a GET never writes)
            continue
        reasons = r["reasons"].split(",")
        # what the reporters wrote, newest first, never who wrote it
        notes = [{"reason": n["reason"], "note": n["note"], "at": n["created_at"]} for n in rows(con, """SELECT reason, note, created_at FROM reports
            WHERE status = 'open' AND target = ? AND target_id = ? AND note IS NOT NULL ORDER BY created_at DESC, id DESC LIMIT 5""", r["target"], r["target_id"])]
        out.append({**({"photos": photos, "was": was, "removed": bool(p and p["why"] == "reports"), **who} if r["target"] == "fpost" else {"note": c["note"], "removed": c["deleted_at"] is not None} if r["target"] == "comment" else {}), "target": r["target"], "id": r["target_id"], "text": text, "where": {"kind": where[0], "id": where[1], **({"msg": where[2]} if len(where) > 2 else {})}, "count": r["n"],
                    "reasons": {k: reasons.count(k) for k in dict.fromkeys(reasons)}, "notes": notes, "at": r["first"]})
    # comments the check holds or doubts, reported by nobody (a reported one is above, with its note); the held first: their authors wait
    for c in rows(con, f"""SELECT * FROM comments WHERE {NOTED} AND user_id != ? AND NOT EXISTS
            (SELECT 1 FROM reports WHERE target = 'comment' AND target_id = comments.id AND status = 'open') ORDER BY deleted_at IS NULL, created_at LIMIT 100""", core.now() - CHECK_OVER, v.id):
        out.append({"target": "comment", "id": c["id"], "text": c["body"], "where": {"kind": "post", "id": c["post_id"]} if c["post_id"] else {"kind": "event", "id": c["event_id"]},
                    "count": 0, "reasons": {}, "notes": [], "at": c["created_at"], "note": c["note"], "removed": c["deleted_at"] is not None})
    # and the channel's comments in Telegram; those the reports removed first (a person waits for the verdict)
    return sorted(out + (tgcomments.queue_items(con, v) if forum else []), key=lambda x: (not x.get("removed"), x["at"]))


def close_gone(con) -> None:
    """The bot's round: reports of what is gone by itself (its author deleted it, its event went) close quietly."""
    gone = {"comment": "SELECT 1 FROM comments WHERE id = ? AND (deleted_at IS NULL OR note IS NOT NULL)", "user": "SELECT 1 FROM users WHERE id = ?",
            "photo": """SELECT 1 FROM files f WHERE f.id = ? AND (EXISTS (SELECT 1 FROM event_photos WHERE file_id = f.id)
                        OR EXISTS (SELECT 1 FROM gallery_photos WHERE file_id = f.id))""", "ask": "SELECT 1 FROM asks WHERE id = ? AND status IN ('live', 'held')",
            "fpost": f"SELECT 1 FROM fchan_posts WHERE id = ? AND {FPOST_UP}", "post": "SELECT 1 FROM posts WHERE id = ? AND hidden_at IS NULL",
            "event": "SELECT 1 FROM events WHERE id = ? AND hidden_at IS NULL"}
    with tx(con):
        for t, i in rows(con, "SELECT DISTINCT target, target_id FROM reports WHERE status = 'open'"):
            if t in gone and not one(con, gone[t], i):
                con.execute("UPDATE reports SET status = 'actioned', resolved_at = ? WHERE target = ? AND target_id = ? AND status = 'open'", (core.now(), t, i))


def resolve_report(con, v: Viewer, target: str, tid: int, remove: bool, seen: object = None) -> list[str]:
    """Take the thing down (a comment deleted, a post or an event hidden, an album photo out, a profile's own words and
    photo gone) or leave it; either way its reports close. A photo and a profile's words are kept 30 days for an undo
    (takedowns: restore, purge_takedowns). seen: a forum post's words on the card, as mod_decide's. Returns files to delete from disk (none now; kept for the route's shape)."""
    _mod(v)
    if _about(con, target, tid) == v.id:
        raise ApiError("forbidden")
    if target == "ask" and not may_touch_ask(con, tid):
        raise ApiError("not_found")
    noted = target == "comment" and one(con, "SELECT 1 FROM comments WHERE id = ? AND note IS NOT NULL", tid) is not None  # the check's, not a report's
    if not noted and not one(con, "SELECT 1 FROM reports WHERE target = ? AND target_id = ? AND status = 'open'", target, tid):
        raise core.decided(con, f"{target}:{tid}")  # another moderator came first (or it went by itself)
    if target == "fpost":  # the channel's own take-down (its audit line fchan_hide, the minute's Undo) and its reports close, as one
        with tx(con):
            p = one(con, "SELECT body FROM fchan_posts WHERE id = ?", tid)
            if not remove and isinstance(seen, str) and p and seen != fchannel.words(con, tid, p["body"]):
                raise ApiError("conflict", "edited")
            out = one(con, "SELECT 1 FROM fchan_posts WHERE id = ? AND status = 'hidden' AND why = 'reports'", tid)
            if out and remove:  # out by its reports already: the moderator's take-down now (its Undo as any)
                con.execute("UPDATE fchan_posts SET why = 'moderator' WHERE id = ?", (tid,))
                log_action(con, v.id, "fchan_hide", f"fchan:{tid}", '{"was": "reports"}')
            elif out:  # kept: back in the channel (a new message), its photos with it
                fchannel.mod_restore(con, v, tid)
            elif remove:
                fchannel.mod_decide(con, v, tid, False)  # joins this transaction
            if not con.execute("UPDATE reports SET status = ?, resolved_by = ?, resolved_at = ? WHERE target = 'fpost' AND target_id = ? AND status = 'open'",
                               ("actioned" if remove else "dismissed", v.id, core.now(), tid)).rowcount:
                raise core.decided(con, f"fpost:{tid}")
            if not remove:  # a take-down's line is fchan_hide's: one decision, one line
                con.execute("UPDATE fchan_posts SET note = NULL WHERE id = ? AND note != 'check'", (tid,))  # read and kept: the AI's doubt is no second card
                log_action(con, v.id, "report_keep", f"fpost:{tid}")
        return []
    photos: list[str] = []
    with tx(con):  # a take-down and its reports closing go together, or neither
        noted = target == "comment" and one(con, "SELECT deleted_at FROM comments WHERE id = ? AND note IS NOT NULL", tid)
        if noted and not remove:
            _show(con, tid) if noted["deleted_at"] else con.execute("UPDATE comments SET note = NULL WHERE id = ?", (tid,))
        if remove:
            if target == "comment":
                con.execute("""UPDATE comments SET deleted_at = ?, deleted_by = ?, note = NULL WHERE id = ?
                    AND (deleted_at IS NULL OR note IS NOT NULL)""", (core.now(), v.id, tid))
            elif target in ("post", "event"):
                con.execute(f"UPDATE {target}s SET hidden_at = ? WHERE id = ? AND hidden_at IS NULL", (core.now(), tid))
            elif target == "photo" and gallery.take_down(con, tid):  # a Gallery post: out, kept 30 days for an undo like an album photo
                pass
            elif target == "photo":  # out of the album; the row and the file kept 30 days for an undo (purge_takedowns)
                at = core.now()  # one decision, one time: restore brings back every album row stamped with it
                for p in rows(con, "DELETE FROM event_photos WHERE file_id = ? RETURNING *", tid):
                    con.execute("INSERT INTO takedowns (target, target_id, user_id, data, file_id, at) VALUES ('photo', ?, ?, ?, ?, ?)",
                                (tid, p["added_by"], json.dumps(dict(p)), tid, at))
            elif target == "ask":  # its reports close below, with this decision (hide_ask leaves them to it); only the row
                # the reports were made on (there when the first came, its author the same since): else they just close
                a = one(con, """SELECT user_id, created_at FROM asks WHERE id = ? AND created_at <= (SELECT MIN(created_at) FROM reports
                    WHERE target = 'ask' AND target_id = ? AND status = 'open')""", tid, tid)
                if a:
                    hide_ask(con, tid, "moderator", v.id, close_reports=False, made=(a["user_id"], a["created_at"]))
            elif target == "user":  # the nick, the own photo and "about me" go, the Telegram photo is back; kept 30 days for an undo
                u = one(con, "SELECT nick, bio, avatar_tg, avatar_file_id FROM users WHERE id = ?", tid)
                if u and (u["nick"] or u["bio"] or u["avatar_file_id"]):
                    con.execute("INSERT INTO takedowns (target, target_id, user_id, data, file_id, at) VALUES ('user', ?, ?, ?, ?, ?)",
                                (tid, tid, json.dumps(dict(u)), u["avatar_file_id"], core.now()))
                con.execute("UPDATE users SET nick = NULL, avatar_tg = 1, avatar_file_id = NULL, bio = '' WHERE id = ?", (tid,))
            else:
                raise ApiError("bad_input")
        if not con.execute("UPDATE reports SET status = ?, resolved_by = ?, resolved_at = ? WHERE target = ? AND target_id = ? AND status = 'open'",
                           ("actioned" if remove else "dismissed", v.id, core.now(), target, tid)).rowcount and not noted:
            raise core.decided(con, f"{target}:{tid}")  # a moment ago, by someone else: the take-down rolls back
        log_action(con, v.id, "report_remove" if remove else "report_keep", f"{target}:{tid}")
    return photos


def restore(con, v: Viewer, target: str, tid: int) -> list[str]:
    """Undo a take-down: the comment, post or event is back as it was; an album photo back in its album; a profile's
    nick, photo and "about me" back where the person hasn't set new ones since (a kept photo not used then goes).
    Audited. Returns files to remove from disk."""
    _mod(v)
    if target != "tgc" and _about(con, target, tid) == v.id:  # my own thing: another moderator decides, as for its report
        raise ApiError("forbidden")
    # someone else's take-down is theirs or an admin's to undo, as Done's Undo (inbox.undo): never a moderator over an admin.
    # The newest take-down not undone since; none (an author's or a club's delete): nothing here, the checks below answer
    last = one(con, """SELECT a.actor_id, (SELECT role FROM users WHERE id = a.actor_id) AS role FROM audit_log a WHERE a.target = ? AND a.action IN ('report_remove', 'post_hide', 'tg_confirm')
        AND NOT EXISTS (SELECT 1 FROM audit_log r WHERE r.action = 'restore' AND r.target = a.target AND r.at >= a.at)
        ORDER BY a.id DESC LIMIT 1""", f"{target}:{tid}")
    # (a club's own delete logs post_hide too: wiped, nothing comes back, the checks below say so)
    if last and last["role"] in ("admin", "moderator") and last["actor_id"] != v.id and v.role != "admin":
        raise ApiError("forbidden")
    # only what a moderator took down (the report queue, a post's direct hide), in the undo list's 30 days and not undone since: never an author's own delete
    # (photos and profiles: their takedowns row says so, purged at 30 days)
    if target in ("comment", "post", "event") and not one(con, """SELECT 1 FROM audit_log a WHERE action IN ('report_remove', 'post_hide') AND target = ?
            AND at > ? AND NOT EXISTS (SELECT 1 FROM audit_log r WHERE r.action = 'restore' AND r.target = a.target AND r.at >= a.at)""",
            f"{target}:{tid}", core.now() - TAKEDOWN_KEEP):
        raise ApiError("not_found")
    if target == "event" and deleting(con, tid):
        raise ApiError("conflict", "deleting")  # the admin's delete: its own Undo brings it back
    gone: list[str] = []
    with tx(con):
        if target == "comment":
            # never the author's own delete, even when a later "take down" of its report logged report_remove over it
            n = con.execute("""UPDATE comments SET deleted_at = NULL, deleted_by = NULL WHERE id = ? AND deleted_at IS NOT NULL
                AND deleted_by IS NOT user_id""", (tid,)).rowcount
        elif target in ("post", "event"):
            # a wiped post (its club deleted it, or 30 days passed: wipe_post) has nothing left to bring back
            n = con.execute(f"UPDATE {target}s SET hidden_at = NULL WHERE id = ? AND hidden_at IS NOT NULL AND title != ''", (tid,)).rowcount
        elif target == "tgc":  # Telegram can't bring it back: its author gets his words in DM
            n = tgcomments.restore(con, v, tid)
        elif target in ("photo", "user"):
            k = one(con, "DELETE FROM takedowns WHERE id = (SELECT MAX(id) FROM takedowns WHERE target = ? AND target_id = ?) RETURNING *", target, tid)
            n = 1 if k else 0
            d = json.loads(k["data"]) if k else {}
            if k and target == "photo" and "gallery" in d:  # a Gallery post (gallery.take_down)
                gallery.restore(con, d)
            elif k and target == "photo":  # an album photo: one row per album it was in (resolve_report), all back as one
                more = rows(con, "DELETE FROM takedowns WHERE target = 'photo' AND target_id = ? AND at = ? RETURNING data", tid, k["at"])
                for x in [d, *(json.loads(r[0]) for r in more)]:
                    if one(con, "SELECT 1 FROM events WHERE id = ?", x["event_id"]):
                        con.execute("INSERT OR IGNORE INTO event_photos (event_id, file_id, sort, added_by) VALUES (?, ?, ?, ?)",
                                    (x["event_id"], x["file_id"], x["sort"], x["added_by"]))
            elif k and target == "user":
                con.execute("""UPDATE users SET nick = COALESCE(nick, ?), bio = CASE WHEN bio = '' THEN ? ELSE bio END,
                    avatar_file_id = COALESCE(avatar_file_id, ?), avatar_tg = CASE WHEN avatar_file_id IS NULL AND ? IS NOT NULL THEN 0 ELSE avatar_tg END
                    WHERE id = ?""", (d["nick"], d["bio"], d["avatar_file_id"], d["avatar_file_id"], tid))
            if k:
                gone = _drop_unused(con, k["file_id"])  # an event gone meanwhile, a new photo set since: the kept one isn't shown
        else:
            raise ApiError("bad_input")
        if not n:
            raise ApiError("not_found")
        log_action(con, v.id, "restore", f"{target}:{tid}")
    return gone


TAKEDOWN_KEEP = 30 * 86400


def purge_takedowns(con) -> list[str]:
    """Daily: what was taken down 30 days ago and not restored is gone for good, its files from disk too (returned)."""
    with tx(con):
        kept = [r[0] for r in rows(con, "DELETE FROM takedowns WHERE at <= ? RETURNING file_id", core.now() - TAKEDOWN_KEEP)]
        return [p for f in kept for p in _drop_unused(con, f)]


# the other domains', imported last: they import this one too, and each needs the other's names only
# when a function runs
from . import apple, core, pymk  # noqa: E402
from .account.settings import _drop_unused  # noqa: E402
from .forum import hide_ask, may_touch_ask  # noqa: E402
from . import fchannel, gallery  # noqa: E402
from .fchannel import CHECK_OVER, HARM  # noqa: E402
from .fchannel_post import NOTE  # noqa: E402
from .organizing import _asking  # noqa: E402
from .oversight import _mod  # noqa: E402
from .seats import _event, notify, notify_staff  # noqa: E402
from .tgcomments import _mods  # noqa: E402
from . import tgcomments  # noqa: E402
