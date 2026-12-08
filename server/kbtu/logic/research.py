"""Forum research: verified, once-only surveys and signed proposals reviewed in Admin.
A proposal carries its typed questions; the owner's approval publishes it as form r<request id>, owned by its author,
who sees the answers without names or accounts (results, export) and can close it. The owner's hand-made forms
(`admin form new`) have no author.
"""
from __future__ import annotations

import csv
import io
import json
import re
import secrets

from ..db import tx
from .. import texts
from . import core, forms
from .core import PERSON, ApiError, Viewer, need_student, one, person_ref, rows
from .seats import notify

CONSENT = "2026-12-08"  # web research.consent (published to students once approved); separate from the account's consent
ANSWER_CONSENT = "2026-12-08"  # web research.signedConsent / anonymousConsent: the author sees answers, without names
A_DAY, KEEP = 3, 180 * 86400
ANSWER_KEEP = 365 * 86400
BODY_MOST = 1 << 18  # 20 questions of 30 options fit even when JSON escapes every character
_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ud800-\udfff]")
LIMITS = {"title": 120, "goal": 1200, "organizer": 200}
QUESTIONS = 20


def surveys(con, v: Viewer) -> list[dict]:
    # The spec is prefetched with the list: opening a survey never waits for another request. My own closed ones stay
    # listed (their results), marked closed.
    return [{"slug": r["slug"], "title": (spec := json.loads(r["spec"]))["title"], "spec": spec,
             "about": r["about"], "answers": r["n"], "answered": bool(r["answered"]),
             **({"mine": True, "closed": r["closed_at"] is not None} if r["owner_id"] == v.id else {})}
            for r in rows(con, """SELECT f.slug, f.spec, f.closed_at, r.about, r.owner_id,
                (SELECT COUNT(*) FROM research_answers a WHERE a.form_id = f.id) n,
                EXISTS(SELECT 1 FROM research_participants p WHERE p.form_id = f.id AND p.user_id = ?) answered
                FROM research_forms r JOIN forms f ON f.id = r.form_id
                WHERE f.closed_at IS NULL OR r.owner_id = ? ORDER BY f.id DESC""", v.id, v.id)]


def _mine(con, v: Viewer, slug: str):
    f = one(con, """SELECT f.id, f.spec, f.closed_at FROM forms f JOIN research_forms r ON r.form_id = f.id
        WHERE f.slug = ? AND r.owner_id = ?""", slug, v.id)
    if not f:
        raise ApiError("not_found")
    return f


def _answers(con, fid: int) -> list[dict]:
    # Only answers given under the consent that names the author; random ids: no order, no time, no account.
    return [json.loads(r[0]) for r in rows(con, "SELECT answers FROM research_answers WHERE form_id = ? AND consent = ? ORDER BY id",
                                           fid, ANSWER_CONSENT)]


def results(con, v: Viewer, slug: str) -> dict:
    """The author's view of their survey's answers: each sheet as given, nothing about who gave it."""
    with tx(con, write=False):
        f = _mine(con, v, slug)
        return {"answers": _answers(con, f["id"]), "closed": f["closed_at"] is not None}


def export(con, v: Viewer, slug: str, lang: str = "ru") -> tuple[str, bytes, str]:
    """(file name, the file, caption) for the bot to send the author: a column per question, a row per answer sheet."""
    with tx(con, write=False):
        f = _mine(con, v, slug)
        spec, got = json.loads(f["spec"]), _answers(con, f["id"])
    qs = [q for s in spec["sections"] for q in s["questions"]]
    out = io.StringIO()
    w = csv.writer(out, delimiter=";")
    w.writerow([texts._cell(q["label"]) for q in qs])
    for a in got:
        w.writerow([texts._cell("; ".join(x) if isinstance(x := a.get(q["id"], ""), list) else x) for q in qs])
    caption = texts.pick(texts.RESEARCH_CAPTION, lang).format(title=spec["title"])[:1000]
    return f"{slug}.csv", ("\ufeff" + out.getvalue()).encode(), caption


def close(con, v: Viewer, slug: str) -> None:
    with tx(con):
        if _mine(con, v, slug)["closed_at"] is not None:
            return
        forms.close(con, slug)


def _student(con, v: Viewer) -> None:
    # Inside the write lock: verification, a ban or account deletion may have changed since authentication.
    if not one(con, f"""SELECT 1 FROM students s JOIN users u ON u.id = s.user_id
        WHERE s.user_id = ? AND s.manual = 0 AND NOT {core.staff_sql()} AND u.banned_at IS NULL""", v.id):
        raise ApiError("need_student")


def answer(con, v: Viewer, slug: str, body: object) -> None:
    need_student(v)
    if not isinstance(body, dict) or body.get("consent") != ANSWER_CONSENT:
        raise ApiError("bad_input", "consent")
    anonymous = body.get("anonymous", False)
    if type(anonymous) is not bool:
        raise ApiError("bad_input", "anonymous")
    with tx(con):
        _student(con, v)
        f = one(con, """SELECT f.id, f.spec, f.closed_at FROM forms f
            JOIN research_forms r ON r.form_id = f.id WHERE f.slug = ?""", slug)
        if not f:
            raise ApiError("not_found")
        if f["closed_at"] is not None:
            raise ApiError("closed")
        if one(con, "SELECT 1 FROM research_participants WHERE form_id = ? AND user_id = ?", f["id"], v.id):
            raise ApiError("conflict", "answered")
        out = forms.answers(json.loads(f["spec"]), body.get("answers"))
        con.execute("INSERT INTO research_participants (form_id, user_id) VALUES (?, ?)", (f["id"], v.id))
        # Random keys and no submission time on anonymous rows keep ordering and timing out of the export.
        con.execute("""INSERT INTO research_answers (id, form_id, user_id, answers, consent, day)
            VALUES (?, ?, ?, ?, ?, ?)""", (secrets.token_hex(16), f["id"], None if anonymous else v.id,
                json.dumps(out, ensure_ascii=False), ANSWER_CONSENT, None if anonymous else core.now() // 86400 * 86400))


def propose(con, v: Viewer, body: object) -> None:
    need_student(v)
    if not isinstance(body, dict) or body.get("consent") != CONSENT:
        raise ApiError("bad_input", "consent")
    fields = {}
    for key, cap in LIMITS.items():
        value = body.get(key)
        if isinstance(value, str):
            value = value.replace("\r\n", "\n").replace("\r", "\n")
        if not isinstance(value, str) or _CTRL.search(value) or not 1 <= len(value.strip()) <= cap:
            raise ApiError("bad_input", key)
        fields[key] = value.strip()
    spec = _spec(fields, body.get("questions"), body.get("lang"))
    with tx(con):
        # Recheck inside the write lock: deletion or loss of verification may have raced the request.
        _student(con, v)
        if one(con, "SELECT COUNT(*) FROM research_requests WHERE user_id = ? AND created_at > ?",
               v.id, core.now() - 86400)[0] >= A_DAY:
            raise ApiError("rate_limited", "research_day")
        rid = core.next_id(con, "research_requests")
        con.execute("""INSERT INTO research_requests (id, user_id, title, goal, organizer, questions, spec, consent, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""", (rid, v.id, *(fields[k] for k in LIMITS), _summary(spec),
                                                     json.dumps(spec, ensure_ascii=False), CONSENT, core.now()))
        for f in rows(con, "SELECT id FROM users WHERE is_founder = 1 AND role = 'admin' AND tg_id > 0"):
            notify(con, f[0], "research_request", f"rr:{rid}")


def _spec(fields: dict, questions: object, lang: object) -> dict:
    """The builder's questions as a one-section form spec (forms.check_spec has the final word on every field)."""
    if not isinstance(questions, list) or not 1 <= len(questions) <= QUESTIONS or not all(isinstance(q, dict) for q in questions):
        raise ApiError("bad_input", "questions")
    keep = ("type", "label", "options", "other", "low", "high", "required")
    qs = [{k: q[k] for k in keep if k in q} | {"id": f"q{i}"} for i, q in enumerate(questions, 1)]
    return forms.check_spec({"title": fields["title"], "intro": f"{fields['goal']}\n\n{fields['organizer']}", "thanks": "",
                             "lang": lang if lang in ("ru", "kk", "en") else "ru", "sections": [{"title": "", "questions": qs}]})


def _summary(spec: dict) -> str:
    """The questions as lines for Admin's review: the label, and a choice's options after it."""
    return "\n".join(f"{i}. {q['label']}" + (f" ({' / '.join(q['options'])})" if q.get("options") else f" [{q['type']}]")
                     for i, q in enumerate(spec["sections"][0]["questions"], 1))[:4000]


def requests(con, v: Viewer) -> list[dict]:
    with tx(con, write=False):
        if not one(con, "SELECT 1 FROM users WHERE id = ? AND role IN ('admin', 'moderator') AND banned_at IS NULL", v.id):
            raise ApiError("forbidden")
        items = rows(con, f"""SELECT p.*, u.tg_username, r.id rid, r.title, r.goal, r.questions, r.organizer,
            r.created_at requested_at, r.approved_at FROM research_requests r
            JOIN users u ON u.id = r.user_id JOIN ({PERSON}) p ON p.id = r.user_id
            WHERE r.created_at >= ? ORDER BY r.approved_at IS NOT NULL, r.id DESC""", core.now() - KEEP)
    return [{"id": r["rid"], "person": person_ref(r), "username": r["tg_username"], "questions": r["questions"],
             **{k: r[k] for k in LIMITS}, "at": r["requested_at"], "approved": r["approved_at"] is not None} for r in items]


def approve(con, v: Viewer, rid: int, body: object) -> None:
    if not isinstance(body, dict) or type(body.get("approved")) is not bool:
        raise ApiError("bad_input")
    with tx(con):
        # Owner only, checked from today's row; a stale viewer role is not enough.
        if not one(con, "SELECT 1 FROM users WHERE id = ? AND role = 'admin' AND is_founder = 1 AND banned_at IS NULL", v.id):
            raise ApiError("forbidden")
        r = one(con, "SELECT user_id, goal, spec FROM research_requests WHERE id = ? AND created_at >= ?", rid, core.now() - KEEP)
        if not r:
            raise ApiError("not_found")
        con.execute("UPDATE research_requests SET approved_at = ? WHERE id = ?", (core.now() if body["approved"] else None, rid))
        if not r["spec"]:  # an old free-text proposal: the form is made by hand
            return
        slug = f"r{rid}"
        f = one(con, "SELECT id, closed_at FROM forms WHERE slug = ?", slug)
        if body["approved"] and not f:
            fid = forms.create(con, slug, json.loads(r["spec"]) | {"research": True, "about": r["goal"]})
            con.execute("UPDATE research_forms SET owner_id = ? WHERE form_id = ?", (r["user_id"], fid))
            notify(con, r["user_id"], "research_live", f"rl:{rid}")
        elif body["approved"] and f["closed_at"] is not None:  # an Undo undone: open again
            con.execute("UPDATE forms SET closed_at = NULL WHERE id = ?", (f["id"],))
        elif not body["approved"] and f and f["closed_at"] is None:
            forms.close(con, slug)


def sweep(con) -> None:
    with tx(con):
        now = core.now()
        con.execute("DELETE FROM research_requests WHERE created_at < ?", (now - KEEP,))
        for table in ("research_answers", "research_participants"):
            con.execute(f"""DELETE FROM {table} WHERE form_id IN (
                SELECT r.form_id FROM research_forms r JOIN forms f ON f.id = r.form_id WHERE f.closed_at < ?
                )""", (now - ANSWER_KEEP,))
