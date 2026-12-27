"""Appeals to the Student Government (APPEALS=1 everyone, APPEALS=staff the admins, moderators and SG's people).

A verified student writes anything in any form; only technical limits stop it (length, a day's count). Named or
anonymous: the author's link lives apart (appeal_authors), for "my appeals", the quota and the answer's bot message;
SG's people never get it for an anonymous one (no name, user id, profile or contact through any route, audit line or
message), only the app's creator reveals it, from the server (admin `appeals reveal`), each look in the audit log.
SG's people: a right of its own (appeal_staff), granted and revoked by the creator from the server, never by a club
role. 5 working days to answer; overdue stays overdue whatever the status. Closing needs an answer. Every look, status
change, answer, grant, revoke and reveal goes to the audit log (ids only, never the words). Kept 90 days after
closing, 180 at most from sending; the author deletes theirs whenever. No drafts here: those stay on the phone.

Two desks share it all (the column appeals.desk): `sg` the Student Government's appeals, `help` the questions KRI (the
assistant) couldn't answer and the student handed to a person (ASK=1 everyone, ASK=staff the pilot).
Each desk has its own people (appeal_staff, help_staff) and its own consent (appeal_consents, help_consents); a desk's
people never see the other's. An older consent still lets the sender read or delete their submissions;
the next send requires the current notice. The help desk has no topics, no AI tips (KRI tried already) and no "Solved" feed."""
from __future__ import annotations

import datetime as dt
import json
import re
import unicodedata

from ..db import tx
from . import core
from .core import PERSON, ApiError, Viewer, log_action, need_student, one, rows, short_name
from .seats import notify

TOPICS = ("study", "dorm", "food", "campus", "events", "money", "other")  # the composer's optional chips (broad on purpose)
STATUSES = ("new", "work", "closed")    # Received / In progress / Closed
MAX = 4000
A_DAY = 3                               # sent in 24 h; deleting one gives nothing back (appeal_sends)
CONSENT = "apl2"                        # the privacy policy's appeals section, agreed to on the first send
AI_CONSENT = "apl-ai1"                  # the separate cross-border draft transfer prompt
ASK_CONSENT = "ask2"                    # the help desk's own: new recipients read the question (its policy clause)
# a desk: its consent table and version, its people's table, the answer's bot message kind, the audit's prefix
DESKS = {"sg": ("appeal_consents", CONSENT, "appeal_staff", "appeal_answer", "appeal"),
         "help": ("help_consents", ASK_CONSENT, "help_staff", "ask_answer", "help")}
DUE_DAYS = 5                            # working days to answer
KEEP_CLOSED, KEEP_MAX = 90 * 86400, 180 * 86400
FEW = 5                                 # a topic's month with fewer authors goes into "other" in SG's numbers
ALMATY = dt.timezone(dt.timedelta(hours=5))


def is_sg(con, uid: int, desk: str = "sg") -> bool:
    return one(con, f"SELECT 1 FROM {DESKS[desk][2]} WHERE user_id = ?", uid) is not None


ASK = APPEALS = ""  # the two switches for the bot's answer messages (app.py sets them from the config, as vol.ORG)


def ask_on(con, mode: str, v: Viewer) -> bool:
    """ASK=all: everyone; staff: admins, moderators and the help desk's people."""
    return mode == "all" or mode == "staff" and (v.role in ("admin", "moderator") or is_sg(con, v.id, "help"))


def answer_open(con, uid: int, desk: str) -> bool:
    """on / ask_on by user id, for the bot: an answer's message only where its button opens the desk."""
    mode, r = ASK if desk == "help" else APPEALS, one(con, "SELECT role FROM users WHERE id = ?", uid)
    return mode == "all" or mode == "staff" and r is not None and (r[0] in ("admin", "moderator") or is_sg(con, uid, desk))


def on(con, mode: str, v: Viewer) -> bool:
    """APPEALS=all: everyone; staff: admins, moderators and SG's people (the pilot)."""
    return mode == "all" or mode == "staff" and (v.role in ("admin", "moderator") or is_sg(con, v.id))


def summary(con, v: Viewer) -> dict:
    """/api/me's part: agreed to the section yet, and SG's queue mine to open."""
    return {"consent": one(con, "SELECT 1 FROM appeal_consents WHERE user_id = ? AND version = ?", v.id, CONSENT) is not None,
            "sg": is_sg(con, v.id)}


def ask_summary(con, v: Viewer) -> dict:
    """/api/me's part for the help desk: its own consent given, its queue mine to open."""
    return {"consent": one(con, "SELECT 1 FROM help_consents WHERE user_id = ? AND version = ?", v.id, ASK_CONSENT) is not None,
            "staff": is_sg(con, v.id, "help")}


def due(t: int) -> int:
    """DUE_DAYS working days (Mon-Fri, Almaty) after t, the same time of day."""
    d, left = dt.datetime.fromtimestamp(t, ALMATY), DUE_DAYS
    while left:
        d += dt.timedelta(days=1)
        left -= d.weekday() < 5
    return int(d.timestamp())


def _agree(con, v: Viewer, body: dict, desk: str = "sg") -> None:
    """Record the desk's consent on the first send, including in the staff pilot."""
    table, version = DESKS[desk][:2]
    if one(con, f"SELECT 1 FROM {table} WHERE user_id = ? AND version = ?", v.id, version):
        return
    if body.get("consent") != version:
        raise ApiError("forbidden", "consent")
    con.execute(f"INSERT OR REPLACE INTO {table} (user_id, version, at) VALUES (?, ?, ?)", (v.id, version, core.now()))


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
            "overdue": (a["answered_at"] or t) > a["due_at"]}


def help_ok(con, v: Viewer, body: dict) -> str:
    """Record the opt-in for this draft before it leaves the app. Each new transfer asks again."""
    from .assistant import _spend
    need_student(v)
    text = _text(body.get("text"))
    if body.get("aiConsent") != AI_CONSENT:
        raise ApiError("forbidden", "ai_consent")
    with tx(con):
        if not con.execute("""INSERT OR REPLACE INTO appeal_ai_consents (user_id, version, at)
                SELECT user_id, ?, ? FROM students WHERE user_id = ? AND manual = 0""", (AI_CONSENT, core.now(), v.id)).rowcount:
            raise ApiError("forbidden")
        _spend(con, v)
    return text


SYSTEM = """You help a university student make an appeal to the Student Government clearer. You never rewrite it and
never judge it: rude, angry, short or messy appeals are fine. Look at what is missing for the Student Government to act:
where, when, who is affected, what happened, what outcome the student wants. Answer only with JSON:
{{"tips": ["...", "..."], "care": false}}
tips: 2 or 3 short questions or suggestions in {lang}, each under 90 characters, addressed to the student ("you"),
about what to add; none about style or tone. If nothing important is missing, one tip saying it is clear.
care: true only when the text speaks of wanting to die, hurting oneself or being in danger now (not jokes or
exaggeration about studies)."""
LANGS = {"ru": "Russian", "kk": "Kazakh", "en": "English"}


def help_prompt(text: str, lang: str) -> list[dict]:
    return [{"role": "system", "content": SYSTEM.format(lang=LANGS.get(lang, "Russian"))}, {"role": "user", "content": text}]


def _tips(answer: str) -> dict | None:
    from .assistant import _parse
    x = _parse(answer or "")
    if not isinstance(x, dict) or not isinstance(x.get("tips"), list):
        return None
    tips = [" ".join(s.split())[:140] for s in x["tips"] if isinstance(s, str) and s.strip()][:3]
    return {"tips": tips, "care": x.get("care") is True} if tips or x.get("care") is True else None


def tips_usable(answer: str) -> bool:
    return _tips(answer) is not None


def help_reply(con, answer: str, text: str, lang: str) -> dict:
    """The model's 2-3 tips; signs of self-harm (its own flag or the assistant's keywords) bring the helplines instead.
    Nothing of it is kept."""
    from .assistant import care, distress
    x = _tips(answer) or {"tips": [], "care": False}
    if x["care"] or distress(text):
        return {"tips": [], **care(con, lang)}
    return {"tips": x["tips"]}


def send(con, v: Viewer, body: dict, desk: str = "sg") -> dict:
    need_student(v)
    text = _text(body.get("text"))
    topic = body.get("topic") if desk == "sg" and body.get("topic") in TOPICS else None
    key = body.get("key") if isinstance(body.get("key"), str) and 8 <= len(body["key"]) <= 64 else None
    t = core.now()
    with tx(con):
        _agree(con, v, body, desk)
        if key:  # the same tap sent twice (a retry after a lost answer): the one already there
            a = one(con, "SELECT a.* FROM appeals a JOIN appeal_authors w ON w.appeal_id = a.id WHERE a.nonce = ? AND w.user_id = ? AND a.desk = ?", key, v.id, desk)
            if a:
                return _shape(a, t)
        if one(con, "SELECT COUNT(*) FROM appeal_sends WHERE user_id = ? AND at > ? AND desk = ?", v.id, t - 86400, desk)[0] >= A_DAY:
            raise ApiError("rate_limited", "appeals")  # each desk its own day's count
        aid = con.execute("INSERT INTO appeals (topic, body, anon, created_at, due_at, nonce, desk) VALUES (?, ?, ?, ?, ?, ?, ?)",
                          (topic, text, 1 if body.get("anon") is True else 0, t, due(t), key, desk)).lastrowid
        con.execute("INSERT INTO appeal_authors (appeal_id, user_id) VALUES (?, ?)", (aid, v.id))
        con.execute("INSERT INTO appeal_sends (user_id, at, desk) VALUES (?, ?, ?)", (v.id, t, desk))
    return _shape(one(con, "SELECT * FROM appeals WHERE id = ?", aid), t)


def mine(con, v: Viewer, desk: str = "sg") -> dict:
    """My appeals (or questions) and the "Solved" feed, in one request (the screen's only one)."""
    t = core.now()
    return {"items": [_shape(a, t) for a in rows(con, """SELECT a.* FROM appeals a JOIN appeal_authors w ON w.appeal_id = a.id
        WHERE w.user_id = ? AND a.desk = ? ORDER BY a.id DESC""", v.id, desk)], "solved": solved(con, is_sg(con, v.id)) if desk == "sg" else []}


def _drop(con, aid: int) -> None:
    con.execute("DELETE FROM bot_outbox WHERE kind IN ('appeal_answer', 'ask_answer') AND ref = ?", (f"apl:{aid}",))
    con.execute("DELETE FROM appeals WHERE id = ?", (aid,))  # its author link goes with it (ON DELETE CASCADE)


def delete(con, v: Viewer, aid: int, desk: str = "sg") -> None:
    """Mine, through its own desk's route only (the other desk's switch off never reaches it)."""
    with tx(con):
        if not one(con, "SELECT 1 FROM appeal_authors w JOIN appeals a ON a.id = w.appeal_id WHERE w.appeal_id = ? AND w.user_id = ? AND a.desk = ?", aid, v.id, desk):
            raise ApiError("not_found")
        _drop(con, aid)
        log_action(con, None, f"{DESKS[desk][4]}_delete", f"appeal:{aid}")  # no actor: the line would tie me to it


# ------------------------------------------------------------ SG's queue

def _sg(con, v: Viewer, desk: str = "sg") -> None:
    if not is_sg(con, v.id, desk):
        raise ApiError("forbidden")


def _for_sg(con, a, t: int) -> dict:
    """An appeal as SG sees it: a named one's author as a short name only (no id, profile or contact); an anonymous one, nothing."""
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
    out = _for_sg(con, a, t)
    head = out["text"].split("\n")[0]
    out["text"] = head if len(head) <= 70 else head[:68] + "\u2026"
    del out["answer"]
    return out


def queue(con, v: Viewer, desk: str = "sg") -> dict:
    """The desk's whole queue (one audit line for the look; rows carry a preview only) and the months' counts by topic."""
    _sg(con, v, desk)
    t = core.now()
    items = [_queue_row(con, a, t) for a in rows(con, "SELECT * FROM appeals WHERE desk = ? ORDER BY status = 'closed', id DESC", desk)]
    log_action(con, v.id, f"{DESKS[desk][4]}_queue", "appeals")
    return {"items": items, "months": months(con, desk)}


def detail(con, v: Viewer, aid: int, desk: str = "sg") -> dict:
    _sg(con, v, desk)
    a = one(con, "SELECT * FROM appeals WHERE id = ? AND desk = ?", aid, desk)
    if not a:
        raise ApiError("not_found")
    log_action(con, v.id, f"{DESKS[desk][4]}_view", f"appeal:{aid}")
    return _for_sg(con, a, core.now())


def act(con, v: Viewer, aid: int, body: dict, desk: str = "sg") -> dict:
    """A status and/or the answer. Closing needs an answer (the new one or the one already given). The author's bot
    message (a template, no words) goes once, with the first answer."""
    pre = DESKS[desk][4]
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
        _sg(con, v, desk)
        a = one(con, "SELECT * FROM appeals WHERE id = ? AND desk = ?", aid, desk)
        if not a:
            raise ApiError("not_found")
        new_answer = answer if answer is not None else a["answer"]
        status = status or a["status"]
        if status == "closed" and not new_answer:
            raise ApiError("bad_input", "answer")
        if answer is not None and answer != (a["answer"] or ""):
            con.execute("UPDATE appeals SET answer = ?, answered_at = COALESCE(answered_at, ?) WHERE id = ?", (answer or None, t, aid))
            log_action(con, v.id, f"{pre}_answer", f"appeal:{aid}")
            if answer:
                w = one(con, "SELECT user_id FROM appeal_authors WHERE appeal_id = ?", aid)
                if w:
                    notify(con, w[0], DESKS[desk][3], f"apl:{aid}")
        if status != a["status"]:
            con.execute("UPDATE appeals SET status = ?, closed_at = ? WHERE id = ?", (status, t if status == "closed" else None, aid))
            log_action(con, v.id, f"{pre}_status", f"appeal:{aid}", json.dumps({"from": a["status"], "to": status}))
    return _for_sg(con, one(con, "SELECT * FROM appeals WHERE id = ?", aid), t)


def months(con, desk: str = "sg") -> list[dict]:
    """Sent appeals a month by topic (Almaty months); a topic with fewer than FEW appeals that month goes into "other"
    (none chosen counts as other). Read from the appeals alone, never their authors: the numbers say nothing the queue
    doesn't (counting authors would tell SG when a named and an anonymous appeal are one person's)."""
    got: dict[str, dict[str, int]] = {}
    for r in rows(con, "SELECT created_at, topic FROM appeals WHERE desk = ?", desk):
        m = dt.datetime.fromtimestamp(r["created_at"], ALMATY).strftime("%Y-%m")
        t = got.setdefault(m, {})
        t[r["topic"] or "other"] = t.get(r["topic"] or "other", 0) + 1
    out = []
    for m in sorted(got, reverse=True):
        counts: dict[str, int] = {}
        for topic, n in got[m].items():
            k = topic if n >= FEW else "other"
            counts[k] = counts.get(k, 0) + n
        out.append({"month": m, "total": sum(counts.values()), "topics": counts})
    return out


# ------------------------------------------------------------ "Solved by your appeals": SG's public lines

# Two general lines, never an appeal's words and never linked to one (no appeal id anywhere): proof that writing
# changes things. Who wrote it is kept for the audit only and never sent. The shapes below could point at an
# anonymous author (a room, a floor, a date, an id, a contact), so they never pass; names no regex catches: the SG
# writer is told why.
SOLVED_LEN = (10, 140)
SOLVED_MONTH = 10                       # new entries a calendar month (Almaty); a deleted one still counts
SOLVED_TOPIC = 90 * 86400               # an entry's topic shows only if FEW appeals had it in this time before
SOLVED_QUOTE = 6                        # words in a row the same as in an appeal: its words, not SG's
SOLVED_SHOWN = 3                        # students see the feed from this many entries; SG always
_CONTACT = re.compile(r"@|\((?:at|dog)\)|\[(?:at|dog)\]|\d(?:[\s().+-]*\d){5,}", re.I)  # mentions, e-mails, phones
# a room, a floor, a date, an id (Unicode digits too): two digits however split ("4 0 5", keycaps' marks between),
# a digit beside a letter that reads as one ("4O5", "l2"), Roman numerals ("XII", Cyrillic look-alikes too), a day
# and its month ("5 March"); one digit alone passes ("Floor 3")
_LOOKS = "Oo\u041e\u043eIl\u0406\u0417"
_NUMBER = re.compile(rf"\d[\W_]*\d|\d[{_LOOKS}]|[{_LOOKS}]\d|(?<!\w)[IVXLC\u0406\u0425\u0421]{{2,}}(?!\w)")
_DATE = re.compile(r"\d[\W_]*(?:(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?"
                   r"|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)(?![a-z])|\u044f\u043d\u0432\u0430\u0440|\u0444\u0435\u0432\u0440\u0430\u043b|\u043c\u0430\u0440\u0442|\u0430\u043f\u0440\u0435\u043b|\u043c\u0430[\u0439\u044f]|\u0438\u044e\u043d|\u0438\u044e\u043b"
                   r"|\u0430\u0432\u0433\u0443\u0441\u0442|\u0441\u0435\u043d\u0442\u044f\u0431\u0440|\u043e\u043a\u0442\u044f\u0431\u0440|\u043d\u043e\u044f\u0431\u0440|\u0434\u0435\u043a\u0430\u0431\u0440|\u049b\u0430\u04a3\u0442\u0430\u0440|\u0430\u049b\u043f\u0430\u043d|\u043d\u0430\u0443\u0440\u044b\u0437|\u0441\u04d9\u0443\u0456\u0440|\u043c\u0430\u043c\u044b\u0440|\u043c\u0430\u0443\u0441\u044b\u043c"
                   r"|\u0448\u0456\u043b\u0434\u0435|\u0442\u0430\u043c\u044b\u0437|\u049b\u044b\u0440\u043a\u04af\u0439\u0435\u043a|\u049b\u0430\u0437\u0430\u043d|\u049b\u0430\u0440\u0430\u0448\u0430|\u0436\u0435\u043b\u0442\u043e\u049b\u0441\u0430\u043d)", re.I)
_INITIALS = re.compile(r"(?<!\w)(\w)\. ?(\w)\.")  # "A. B.": a name's initials (both capitals)


def solved_line(x: object) -> str:
    """One line, plain: the forum channel's invisible characters out (they could split a number past the checks) and
    control ones, whitespace collapsed; then the length and, read as the forum channel reads it (NFKC, odd dots), a
    contact, a link (its LINKY, SPACED), a number or initials. ApiError's message: which. The app mirrors it (web/src/lib/solved.ts;
    the cases both agree on: server/tests/solved_rules.json)."""
    from .fchannel import BRACKET_DOT, DOTS, LINKY, SPACED, ZWJ, _visible
    s = x if isinstance(x, str) else ""
    s = " ".join("".join(c for c in s if c.isspace() or (_visible(c) and c != ZWJ and unicodedata.category(c) != "Cc")).split())
    if not SOLVED_LEN[0] <= len(s) <= SOLVED_LEN[1]:
        raise ApiError("bad_input", "length")
    seen = BRACKET_DOT.sub(".", unicodedata.normalize("NFKC", s).translate(DOTS))
    for why, bad in (("contact", _CONTACT.search(seen)), ("link", LINKY.search(seen) or SPACED.search(seen)),
                     ("number", _NUMBER.search(seen) or _DATE.search(seen)),
                     ("name", any(a.isupper() and b.isupper() for a, b in _INITIALS.findall(seen)))):
        if bad:
            raise ApiError("bad_input", why)
    return s


def _month_start(t: int) -> int:
    return int(dt.datetime.fromtimestamp(t, ALMATY).replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp())


def _solved_shape(r, sg: bool = True) -> dict:
    """The id for SG's delete only: students get none (its gaps would count what was deleted)."""
    return {**({"id": r["id"]} if sg else {}), "raised": r["raised"], "changed": r["changed"], "topic": r["topic"],
            "month": dt.datetime.fromtimestamp(r["created_at"], ALMATY).strftime("%Y-%m")}


def solved(con, sg: bool) -> list[dict]:
    """Newest first; empty for students until SOLVED_SHOWN entries (a lonely one proves nothing)."""
    rs = rows(con, "SELECT * FROM appeal_solved WHERE gone_at IS NULL ORDER BY id DESC")
    return [_solved_shape(r, sg) for r in rs] if sg or len(rs) >= SOLVED_SHOWN else []


def _room(con, t: int) -> None:
    if one(con, "SELECT COUNT(*) FROM appeal_solved WHERE created_at >= ?", _month_start(t))[0] >= SOLVED_MONTH:
        raise ApiError("rate_limited", "solved")


def _quoted(con, *lines: str) -> None:
    """SOLVED_QUOTE words in a row from any appeal: an author's own words could give them away; SG says it in theirs.
    (SG reads every appeal anyway: the refusal tells them nothing new.)"""
    def runs(s: str) -> set:
        w = re.findall(r"\w+", unicodedata.normalize("NFKC", s).casefold())
        return {tuple(w[i:i + SOLVED_QUOTE]) for i in range(len(w) - SOLVED_QUOTE + 1)}
    mine = set().union(*map(runs, lines))
    # ponytail: every appeal read on each add (hundreds at most, 10 adds a month); an index if appeals grow to many thousands
    if mine and any(mine & runs(b) for (b,) in rows(con, "SELECT body FROM appeals WHERE desk = 'sg'")):
        raise ApiError("bad_input", "quote")


def solved_add(con, v: Viewer, body: dict) -> dict:
    raised, changed = solved_line(body.get("raised")), solved_line(body.get("changed"))
    topic = body.get("topic") if body.get("topic") in TOPICS else None
    t = core.now()
    with tx(con):
        _sg(con, v)
        _room(con, t)
        _quoted(con, raised, changed)
        # a topic few wrote about could point at them (an entry right after the one appeal): none then, as SG's
        # numbers merge a small one into "other" (appeals counted, never authors: months())
        if topic and one(con, "SELECT COUNT(*) FROM appeals WHERE desk = 'sg' AND topic = ? AND created_at >= ?", topic, t - SOLVED_TOPIC)[0] < FEW:
            topic = None
        sid = con.execute("INSERT INTO appeal_solved (raised, changed, topic, created_by, created_at) VALUES (?, ?, ?, ?, ?)",
                          (raised, changed, topic, v.id, t)).lastrowid
        log_action(con, v.id, "solved_add", f"solved:{sid}")
    return _solved_shape(one(con, "SELECT * FROM appeal_solved WHERE id = ?", sid))


def solved_delete(con, v: Viewer, sid: int) -> None:
    """Any of SG's people, any entry; undoable for a day (solved_restore), then its words gone for good (forget)."""
    with tx(con):
        _sg(con, v)
        if not con.execute("UPDATE appeal_solved SET gone_at = ? WHERE id = ? AND gone_at IS NULL", (core.now(), sid)).rowcount:
            raise ApiError("not_found")
        log_action(con, v.id, "solved_delete", f"solved:{sid}")


def solved_restore(con, v: Viewer, sid: int) -> dict:
    t = core.now()
    with tx(con):
        _sg(con, v)
        r = one(con, "SELECT * FROM appeal_solved WHERE id = ? AND gone_at > ?", sid, t - 86400)
        if not r:
            raise ApiError("not_found")
        con.execute("UPDATE appeal_solved SET gone_at = NULL WHERE id = ?", (sid,))
        log_action(con, v.id, "solved_restore", f"solved:{sid}")
    return _solved_shape(r)


# ------------------------------------------------------------ the creator, from the server (admin.py)

def grant(con, actor: int | None, uid: int, on_: bool, desk: str = "sg") -> None:
    table, pre = DESKS[desk][2], DESKS[desk][4]
    with tx(con):
        if on_:
            con.execute(f"INSERT OR IGNORE INTO {table} (user_id, at) VALUES (?, ?)", (uid, core.now()))
        else:
            con.execute(f"DELETE FROM {table} WHERE user_id = ?", (uid,))
        log_action(con, actor, f"{pre}_grant" if on_ else f"{pre}_revoke", f"user:{uid}")


def reveal(con, actor: int, aid: int, reason: str):
    """Who wrote an appeal: the creator alone, from the server, each look and its reason in the audit log (counted in
    fchannel_mod.revealed, the number every student sees)."""
    with tx(con):
        p = one(con, PERSON + " JOIN appeal_authors w ON w.user_id = u.id WHERE w.appeal_id = ?", aid)
        if p:
            anon = bool(one(con, "SELECT anon FROM appeals WHERE id = ?", aid)[0])  # only an anonymous one's counts in revealed()
            log_action(con, actor, "appeal_reveal", f"appeal:{aid}", json.dumps({"reason": reason, "anon": anon}, ensure_ascii=False))
    return p


def forget(con) -> None:
    """Nightly: 90 days after closing, 180 at most from sending; the day's quota rows and deleted "Solved" entries' words after a day."""
    t = core.now()
    for (aid,) in rows(con, "SELECT id FROM appeals WHERE closed_at < ? OR created_at < ?", t - KEEP_CLOSED, t - KEEP_MAX):
        _drop(con, aid)
    con.execute("DELETE FROM appeal_sends WHERE at < ?", (t - 86400,))
    # "Solved" entries deleted a day ago: their words and writer out; the row itself stays to its month's end (the cap
    # counts it: delete and add again can't pass SOLVED_MONTH)
    con.execute("UPDATE appeal_solved SET raised = '', changed = '', topic = NULL, created_by = NULL WHERE gone_at < ?", (t - 86400,))
    con.execute("DELETE FROM appeal_solved WHERE gone_at < ? AND created_at < ?", (t - 86400, _month_start(t)))
