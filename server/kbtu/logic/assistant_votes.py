"""The assistant's feedback (logic/assistant.py): an answer's signed topic and its 👍/👎, the 👎's question and answer
(on the student's own yes), what Admin → AI reads, and the nightly sweep. None of it tied to a person; 30 days."""
from __future__ import annotations

import hashlib
import hmac
import re

from ..db import tx
from .core import ApiError, Viewer, need_student, now, one, rows
from .assistant_brief import Q_MAX, _one_line
from .assistant_quick import redact
from .assistant_consents import DISLIKE_YES, dislike_choice
from .assistant_quota import _burst

KEY = b""                 # app.py sets it from the server's key: signs an answer's mark and its question and answer
KEEP = 30 * 86400
DAY_MARKS, DAY_SENT = 2000, 200   # global caps a day (no user id to cap by); a client's burst is capped per worker below
_CTRL = re.compile("[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")  # one line; nothing that drives a terminal or turns text around


def _topic(x: object) -> str | None:
    """The model's topic as kept: short lowercase English words; none at all if it holds another alphabet or a
    capitalised word past the first (a name: "Professor Ivanov ..."; acronyms like SITE stay)."""
    if not isinstance(x, str) or re.search(r"[^\x00-\x7f]", x) or any(w[:1].isupper() and not w.isupper() for w in x.split()[1:]):
        return None
    t = " ".join(re.sub(r"[^a-z0-9 '-]", " ", x.lower()).split())[:60]
    return t if len(t) >= 3 else None


def _sign(*parts: object) -> str:
    return hmac.new(KEY, "|".join(map(str, parts)).encode(), hashlib.sha256).hexdigest()[:24]


def _week_stamp(con, uid: int, nonce: str) -> str:
    """An answer-specific stamp of the timetable generation; no class data or reusable account token."""
    r = one(con, "SELECT schedule_revision FROM users WHERE id = ?", uid)
    return _sign("week", nonce, uid, r[0]) if r else ""


def _mark(body: dict) -> tuple[str, int, str]:
    """A mark we signed, today's or yesterday's: (topic, day, nonce); else bad_input."""
    m = body.get("mark")
    parts = m.rsplit(".", 3) if isinstance(m, str) else []
    if len(parts) != 4 or not parts[1].isdigit() or not hmac.compare_digest(parts[3], _sign("mark", *parts[:3])) \
            or not 0 <= now() // 86400 - int(parts[1]) <= 1:
        raise ApiError("bad_input")
    return parts[0], int(parts[1]), parts[2]


def _busy(v: Viewer) -> None:
    if not _burst(("fb", v.id), 20, 600):  # one client's loop, per worker (nothing stored)
        raise ApiError("rate_limited")


def vote(con, v: Viewer, body: dict) -> dict:
    """👍 or 👎 on an answer, once per answer (its nonce): the day, the vote and the answer's topic (signed by us). A 👎
    sends that one question and answer (signed by us at the answer, so nothing else can be planted), without the
    student's name, account or timetable, for the admin, only on my own yes (DISLIKE_YES): the first 👎 brings it as
    {"consent", "send"}, later ones follow what was saved. Without a yes, or past the day's cap, only the vote counts."""
    need_student(v)
    topic, _, nonce = _mark(body)
    kind = body.get("vote")
    if kind not in ("up", "down"):
        raise ApiError("bad_input")
    q, a, pair = body.get("q"), body.get("a"), body.get("pair")
    q = redact(q) if isinstance(q, str) else q  # as the answer signed it (assistant.prompt)
    stamp = ""
    if kind == "down":
        if not (isinstance(q, str) and isinstance(a, str) and isinstance(pair, str)):
            raise ApiError("bad_input")
        if "." in pair:
            stamp, signature = pair.split(".", 1)
            expected = _sign("pair", nonce, stamp, _one_line(q), a)
        else:  # Older answers can still be rated, but their timetable generation is unknown.
            signature, expected = pair, _sign("pair", nonce, _one_line(q), a)
        if not hmac.compare_digest(signature, expected):
            raise ApiError("bad_input")
    send = body.get("send")
    if send is not None and (not isinstance(send, bool) or body.get("consent") != DISLIKE_YES):
        raise ApiError("bad_input")
    _busy(v)
    day = now() // 86400
    with tx(con):
        if one(con, "SELECT COUNT(*) FROM assist_marks WHERE day = ? AND kind != 'unknown'", day)[0] >= DAY_MARKS:
            raise ApiError("rate_limited")
        if con.execute("INSERT INTO assist_votes (nonce, day, kind) VALUES (?, ?, ?) ON CONFLICT DO NOTHING", (nonce, day, kind)).rowcount == 0:
            raise ApiError("conflict", "voted")
        con.execute("INSERT INTO assist_marks (day, kind, topic) VALUES (?, ?, ?)", (day, kind, topic))
        if kind == "down" and send is not None:
            con.execute("INSERT OR REPLACE INTO kri_dislike (user_id, version, send, at) VALUES (?, ?, ?, ?)", (v.id, DISLIKE_YES, send, day * 86400))  # the day only: a second would point at the words stored with it
        sent = kind == "down" and bool(stamp) and hmac.compare_digest(stamp, _week_stamp(con, v.id, nonce)) \
            and dislike_choice(con, v.id) is True and one(con, "SELECT COUNT(*) FROM assist_sent WHERE day = ?", day)[0] < DAY_SENT
        if sent:
            con.execute("INSERT INTO assist_sent (day, q, a) VALUES (?, ?, ?)",
                        (day, _CTRL.sub(" ", _one_line(q))[:Q_MAX], _unclassed(con, v.id, _CTRL.sub(" ", redact(a)))[:1200]))
    return {"sent": sent}


def _unclassed(con, uid: int, a: str) -> str:
    """The answer without my timetable (it would point at me): my subjects, my rooms and any time of day generalised."""
    for c in rows(con, "SELECT DISTINCT subject, room FROM schedule_classes WHERE user_id = ?", uid):
        for w, put in ((c["subject"], "[class]"), (c["room"], "[room]")):
            if w and w.strip():
                a = re.sub(rf"(?<!\w){re.escape(w.strip())}(?!\w)", put, a, flags=re.I)
    return re.sub(r"(?<!\d)\d{1,2}[:.]\d{2}(?!\d)", "[time]", a)


def seen(con) -> dict:
    """Admin → AI (the caller checks the admin): the last 30 days' unanswered topics and votes, what was sent, and the
    helplines shown a week."""
    since = now() // 86400 - 30
    top = lambda kind: [{"topic": r[0], "n": r[1]} for r in rows(  # noqa: E731
        con, "SELECT topic, COUNT(*) AS n FROM assist_marks WHERE kind = ? AND day > ? GROUP BY topic ORDER BY n DESC, topic LIMIT 30", kind, since)]
    votes = dict(rows(con, "SELECT kind, COUNT(*) FROM assist_marks WHERE kind != 'unknown' AND day > ? GROUP BY kind", since))
    return {"unknown": top("unknown"), "down": top("down"), "up": votes.get("up", 0), "downs": votes.get("down", 0),
            "sent": [dict(r) for r in rows(con, "SELECT id, day, q, a FROM assist_sent WHERE day > ? ORDER BY id DESC LIMIT 100", since)],
            "care": [dict(r) for r in rows(con, "SELECT week, n FROM assist_care ORDER BY week DESC LIMIT 8")]}


def sweep(con) -> None:
    con.execute("DELETE FROM assist_uses WHERE at < ?", (now() - 2 * 86400,))
    con.execute("DELETE FROM assist_marks WHERE day < ?", ((now() - KEEP) // 86400,))
    con.execute("DELETE FROM assist_sent WHERE day < ?", ((now() - KEEP) // 86400,))
    con.execute("DELETE FROM assist_votes WHERE day < ?", (now() // 86400 - 2,))
