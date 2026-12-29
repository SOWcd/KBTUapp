"""Questions KRI (the assistant) couldn't answer, handed to a person at the help desk (ASK=1 everyone, ASK=staff the
pilot), and the old appeals to the Student Government, which nobody can send or answer any more.

Both live in `appeals` (the column desk: `help`, `sg`). An old appeal (`sg`) is its author's alone: they read it with
its answer and delete it until it expires; only the app's creator still finds an anonymous one's author, from the
server (admin `appeals reveal`), each look in the audit log.

The help desk: a verified student writes anything in any form; only technical limits stop it (length, a day's count).
Named or anonymous: the author's link lives apart (appeal_authors), for "my questions", the quota and the answer's bot
message; the desk's people never get it for an anonymous one (no name, user id, profile or contact through any route,
audit line or message). They are a right of its own (help_staff), granted and revoked by the creator from the server,
never by a club role. 5 working days to answer; overdue stays overdue whatever the status. Closing needs an answer. Every
look, status change, answer, grant, revoke and reveal goes to the audit log (ids only, never the words). Kept 90 days
after closing, 180 at most from sending; the author deletes theirs whenever. No drafts here: those stay on the phone. An
older consent still lets the sender read or delete their questions; the next send requires the current notice."""
from __future__ import annotations

import datetime as dt
import json

from ..db import tx
from . import core
from .core import PERSON, ApiError, Viewer, log_action, need_student, one, rows, short_name
from .seats import notify

STATUSES = ("new", "work", "closed")    # Received / In progress / Closed
MAX = 4000
A_DAY = 3                               # sent in 24 h; deleting one gives nothing back (appeal_sends)
ASK_CONSENT = "ask2"                    # the help desk's own: new recipients read the question (its policy clause)
DUE_DAYS = 5                            # working days to answer
KEEP_CLOSED, KEEP_MAX = 90 * 86400, 180 * 86400
ALMATY = dt.timezone(dt.timedelta(hours=5))


def is_helper(con, uid: int) -> bool:
    return one(con, "SELECT 1 FROM help_staff WHERE user_id = ?", uid) is not None


ASK = ""  # the switch for the bot's answer messages (app.py sets it from the config, as vol.ORG)


def ask_on(con, mode: str, v: Viewer) -> bool:
    """ASK=all: everyone; staff: admins, moderators and the help desk's people."""
    return mode == "all" or mode == "staff" and (v.role in ("admin", "moderator") or is_helper(con, v.id))


def answer_open(con, uid: int) -> bool:
    """ask_on by user id, for the bot: an answer's message only where its button opens the desk."""
    r = one(con, "SELECT role FROM users WHERE id = ?", uid)
    return ASK == "all" or ASK == "staff" and r is not None and (r[0] in ("admin", "moderator") or is_helper(con, uid))


def has_old(con, uid: int) -> bool:
    """An appeal of mine to the Student Government still kept: without one, /api/me never mentions them."""
    return one(con, "SELECT 1 FROM appeal_authors w JOIN appeals a ON a.id = w.appeal_id WHERE w.user_id = ? AND a.desk = 'sg'", uid) is not None


def ask_summary(con, v: Viewer) -> dict:
    """/api/me's part for the help desk: its own consent given, its queue mine to open."""
    return {"consent": one(con, "SELECT 1 FROM help_consents WHERE user_id = ? AND version = ?", v.id, ASK_CONSENT) is not None,
            "staff": is_helper(con, v.id)}


def due(t: int) -> int:
    """DUE_DAYS working days (Mon-Fri, Almaty) after t, the same time of day."""
    d, left = dt.datetime.fromtimestamp(t, ALMATY), DUE_DAYS
    while left:
        d += dt.timedelta(days=1)
        left -= d.weekday() < 5
    return int(d.timestamp())


def _agree(con, v: Viewer, body: dict) -> None:
    """Record the desk's consent on the first send, including in the staff pilot."""
    if one(con, "SELECT 1 FROM help_consents WHERE user_id = ? AND version = ?", v.id, ASK_CONSENT):
        return
    if body.get("consent") != ASK_CONSENT:
        raise ApiError("forbidden", "consent")
    con.execute("INSERT OR REPLACE INTO help_consents (user_id, version, at) VALUES (?, ?, ?)", (v.id, ASK_CONSENT, core.now()))


def _text(x: object) -> str:
    t = x.strip() if isinstance(x, str) else ""
    if not t or len(t) > MAX:
        raise ApiError("bad_input", "length")
    return t


def _day(t: int) -> int:
    """The Almaty midnight of t's day."""
    return int(dt.datetime.fromtimestamp(t, ALMATY).replace(hour=0, minute=0, second=0).timestamp())


def _shape(a, t: int) -> dict:
    return {"id": a["id"], "topic": a["topic"], "text": a["body"], "anon": bool(a["anon"]), "status": a["status"], "answer": a["answer"],
            "at": a["created_at"], "due": a["due_at"], "answeredAt": a["answered_at"], "closedAt": a["closed_at"],
            "overdue": a["desk"] == "help" and (a["answered_at"] or t) > a["due_at"]}  # nobody answers an old appeal: no date promised


def send(con, v: Viewer, body: dict) -> dict:
    need_student(v)
    text = _text(body.get("text"))
    key = body.get("key") if isinstance(body.get("key"), str) and 8 <= len(body["key"]) <= 64 else None
    t = core.now()
    with tx(con):
        _agree(con, v, body)
        if key:  # the same tap sent twice (a retry after a lost answer): the one already there
            a = one(con, "SELECT a.* FROM appeals a JOIN appeal_authors w ON w.appeal_id = a.id WHERE a.nonce = ? AND w.user_id = ? AND a.desk = 'help'", key, v.id)
            if a:
                return _shape(a, t)
        if one(con, "SELECT COUNT(*) FROM appeal_sends WHERE user_id = ? AND at > ? AND desk = 'help'", v.id, t - 86400)[0] >= A_DAY:
            raise ApiError("rate_limited", "appeals")
        aid = con.execute("INSERT INTO appeals (body, anon, created_at, due_at, nonce, desk) VALUES (?, ?, ?, ?, ?, 'help')",
                          (text, 1 if body.get("anon") is True else 0, t, due(t), key)).lastrowid
        con.execute("INSERT INTO appeal_authors (appeal_id, user_id) VALUES (?, ?)", (aid, v.id))
        con.execute("INSERT INTO appeal_sends (user_id, at, desk) VALUES (?, ?, 'help')", (v.id, t))
    return _shape(one(con, "SELECT * FROM appeals WHERE id = ?", aid), t)


def mine(con, v: Viewer, desk: str) -> dict:
    """My questions, or my old appeals."""
    t = core.now()
    return {"items": [_shape(a, t) for a in rows(con, """SELECT a.* FROM appeals a JOIN appeal_authors w ON w.appeal_id = a.id
        WHERE w.user_id = ? AND a.desk = ? ORDER BY a.id DESC""", v.id, desk)]}


def _drop(con, aid: int) -> None:
    con.execute("DELETE FROM bot_outbox WHERE kind IN ('appeal_answer', 'ask_answer') AND ref = ?", (f"apl:{aid}",))
    con.execute("DELETE FROM appeals WHERE id = ?", (aid,))  # its author link goes with it (ON DELETE CASCADE)


def delete(con, v: Viewer, aid: int, desk: str) -> None:
    """Mine, through its own desk's route only (the other desk's switch off never reaches it)."""
    with tx(con):
        if not one(con, "SELECT 1 FROM appeal_authors w JOIN appeals a ON a.id = w.appeal_id WHERE w.appeal_id = ? AND w.user_id = ? AND a.desk = ?", aid, v.id, desk):
            raise ApiError("not_found")
        _drop(con, aid)
        log_action(con, None, "help_delete" if desk == "help" else "appeal_delete", f"appeal:{aid}")  # no actor: the line would tie me to it


# ------------------------------------------------------------ the help desk's queue

def _helper(con, v: Viewer) -> None:
    if not is_helper(con, v.id):
        raise ApiError("forbidden")


def _for_desk(con, a, t: int) -> dict:
    """A question as the desk sees it: a named one's author as a short name only (no id, profile or contact); an anonymous one, nothing."""
    out = _shape(a, t)
    # when it was written only to the Almaty day (due_at keeps its time of day: the day too), every appeal's alike: a
    # named one's exact time beside an anonymous one in the queue's order would pin the anonymous one's; overdue once
    # the due day is over (its flip at the exact due time would tell the time of day too)
    out["at"], out["due"] = _day(a["created_at"]), _day(a["due_at"])
    out["overdue"] = (a["answered_at"] or t) >= out["due"] + 86400
    if not a["anon"]:
        p = one(con, PERSON + " JOIN appeal_authors w ON w.user_id = u.id WHERE w.appeal_id = ?", a["id"])
        out["author"] = short_name(p) if p else None
    return out


def _queue_row(con, a, t: int) -> dict:
    """A queue row: the list's first line of the words (as the web's headOf cuts it), no answer; the whole only from
    detail, each read of it logged."""
    out = _for_desk(con, a, t)
    head = out["text"].split("\n")[0]
    out["text"] = head if len(head) <= 70 else head[:68] + "\u2026"
    del out["answer"]
    return out


def queue(con, v: Viewer) -> dict:
    """The desk's whole queue (one audit line for the look; rows carry a preview only) and the months' counts."""
    _helper(con, v)
    t = core.now()
    items = [_queue_row(con, a, t) for a in rows(con, "SELECT * FROM appeals WHERE desk = 'help' ORDER BY status = 'closed', id DESC")]
    log_action(con, v.id, "help_queue", "appeals")
    return {"items": items, "months": months(con)}


def detail(con, v: Viewer, aid: int) -> dict:
    _helper(con, v)
    a = one(con, "SELECT * FROM appeals WHERE id = ? AND desk = 'help'", aid)
    if not a:
        raise ApiError("not_found")
    log_action(con, v.id, "help_view", f"appeal:{aid}")
    return _for_desk(con, a, core.now())


def act(con, v: Viewer, aid: int, body: dict) -> dict:
    """A status and/or the answer. Closing needs an answer (the new one or the one already given). The author's bot
    message (a template, no words) goes once, with the first answer."""
    status = body.get("status")
    if status is not None and status not in STATUSES:
        raise ApiError("bad_input")
    answer = body.get("answer")
    if answer is not None:
        answer = answer.strip() if isinstance(answer, str) else ""
        if len(answer) > MAX:
            raise ApiError("bad_input", "length")
    t = core.now()
    with tx(con):
        _helper(con, v)
        a = one(con, "SELECT * FROM appeals WHERE id = ? AND desk = 'help'", aid)
        if not a:
            raise ApiError("not_found")
        new_answer = answer if answer is not None else a["answer"]
        status = status or a["status"]
        if status == "closed" and not new_answer:
            raise ApiError("bad_input", "answer")
        if answer is not None and answer != (a["answer"] or ""):
            con.execute("UPDATE appeals SET answer = ?, answered_at = COALESCE(answered_at, ?) WHERE id = ?", (answer or None, t, aid))
            log_action(con, v.id, "help_answer", f"appeal:{aid}")
            if answer:
                w = one(con, "SELECT user_id FROM appeal_authors WHERE appeal_id = ?", aid)
                if w:
                    notify(con, w[0], "ask_answer", f"apl:{aid}")
        if status != a["status"]:
            con.execute("UPDATE appeals SET status = ?, closed_at = ? WHERE id = ?", (status, t if status == "closed" else None, aid))
            log_action(con, v.id, "help_status", f"appeal:{aid}", json.dumps({"from": a["status"], "to": status}))
    return _for_desk(con, one(con, "SELECT * FROM appeals WHERE id = ?", aid), t)


def months(con) -> list[dict]:
    """Sent questions a month (Almaty months). Read from the questions alone, never their authors: the numbers say
    nothing the queue doesn't."""
    got: dict[str, int] = {}
    for (at,) in rows(con, "SELECT created_at FROM appeals WHERE desk = 'help'"):
        m = dt.datetime.fromtimestamp(at, ALMATY).strftime("%Y-%m")
        got[m] = got.get(m, 0) + 1
    return [{"month": m, "total": n, "topics": {"other": n}} for m, n in sorted(got.items(), reverse=True)]


# ------------------------------------------------------------ the creator, from the server (admin.py)

def grant(con, actor: int | None, uid: int, on_: bool) -> None:
    with tx(con):
        if on_:
            con.execute("INSERT OR IGNORE INTO help_staff (user_id, at) VALUES (?, ?)", (uid, core.now()))
        else:
            con.execute("DELETE FROM help_staff WHERE user_id = ?", (uid,))
        log_action(con, actor, "help_grant" if on_ else "help_revoke", f"user:{uid}")


def reveal(con, actor: int, aid: int, reason: str):
    """Who wrote an appeal: the creator alone, from the server, each look and its reason in the audit log (counted in
    fchannel_mod.revealed, the number every student sees)."""
    with tx(con):
        p = one(con, PERSON + " JOIN appeal_authors w ON w.user_id = u.id WHERE w.appeal_id = ?", aid)
        if p:
            anon = bool(one(con, "SELECT anon FROM appeals WHERE id = ?", aid)[0])  # only an anonymous one's counts in revealed()
            log_action(con, actor, "appeal_reveal", f"appeal:{aid}", json.dumps({"reason": reason, "anon": anon}, ensure_ascii=False))
    return p


def _month_start(t: int) -> int:
    return int(dt.datetime.fromtimestamp(t, ALMATY).replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp())


def forget(con) -> None:
    """Nightly: 90 days after closing, 180 at most from sending; the day's quota rows and deleted "Solved" entries' words after a day."""
    t = core.now()
    for (aid,) in rows(con, "SELECT id FROM appeals WHERE closed_at < ? OR created_at < ?", t - KEEP_CLOSED, t - KEEP_MAX):
        _drop(con, aid)
    con.execute("DELETE FROM appeal_sends WHERE at < ?", (t - 86400,))
    # old "Solved" entries deleted a day ago: their words and writer out; the row itself goes at its month's end
    con.execute("UPDATE appeal_solved SET raised = '', changed = '', topic = NULL, created_by = NULL WHERE gone_at < ?", (t - 86400,))
    con.execute("DELETE FROM appeal_solved WHERE gone_at < ? AND created_at < ?", (t - 86400, _month_start(t)))
