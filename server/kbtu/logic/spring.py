"""Student-typed spring groups. No portal access, inference, or public contributor identifiers.

Each option is an indivisible group of meetings. Plans contain IDs, never stale copies; hidden or erased
options invalidate a plan. All writes check verification again under the write lock. Enable only after the
policy clause and the feature's consent screen have been approved. The global consent version stays unchanged.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import unicodedata

from .. import portal
from ..db import tx
from . import core
from .core import ApiError, Viewer, one, rows

CONSENT = "spring1"
ADD_DAY, REPORT_DAY, HIDE_AT = 24, 40, 3
MAX_SUBJECTS, MAX_MEETINGS = 8, 6


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _text(value, limit: int, *, empty: bool = False) -> str:
    if not isinstance(value, str) or len(value) > limit or any(unicodedata.category(c).startswith("C") for c in value):
        raise ApiError("bad_input", "text")
    value = " ".join(unicodedata.normalize("NFKC", value).split())
    if len(value) > limit or not value and not empty:
        raise ApiError("bad_input", "text")
    return value


def _code(value) -> str:
    value = _text(value, 24).upper()
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9 ._-]{0,23}", value):
        raise ApiError("bad_input", "code")
    return value


def term_name(value) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"20[0-9]{2}-spring", value):
        raise ApiError("bad_input", "term")
    # Open from November before the term through July 14. Nightly erasure on July 15.
    today = dt.datetime.fromtimestamp(core.now() + core.TZ, dt.timezone.utc).date()
    year = int(value[:4])
    if not dt.date(year - 1, 11, 1) <= today < dt.date(year, 7, 15):
        raise ApiError("bad_input", "term")
    return value


def need_student(con, v: Viewer) -> None:
    if not v.student or not one(con, "SELECT 1 FROM students WHERE user_id = ? AND manual = 0", v.id):
        raise ApiError("need_student")


def _agree(con, v: Viewer, body: dict) -> None:
    need_student(con, v)
    if one(con, "SELECT 1 FROM spring_consents WHERE user_id = ? AND version = ?", v.id, CONSENT):
        return
    if body.get("consent") != CONSENT:
        raise ApiError("forbidden", "consent")
    con.execute("INSERT OR REPLACE INTO spring_consents (user_id, version, at) VALUES (?, ?, ?)", (v.id, CONSENT, core.now()))


def _time(value) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value):
        raise ApiError("bad_input", "time")
    return value


def clash(a: dict, b: dict) -> bool:
    return a["weekday"] == b["weekday"] and a["begins"] < b["ends"] and b["begins"] < a["ends"]


def validate(body: dict) -> dict:
    term, code = term_name(body.get("term")), _code(body.get("code"))
    subject, group = _text(body.get("subject"), 120), _text(body.get("group"), 40)
    meetings = body.get("meetings")
    if not isinstance(meetings, list) or not 1 <= len(meetings) <= MAX_MEETINGS:
        raise ApiError("bad_input", "meetings")
    clean = []
    for m in meetings:
        if not isinstance(m, dict) or set(m) != {"weekday", "begins", "ends", "kind", "room", "teacher"}:
            raise ApiError("bad_input", "meeting")
        day, kind = m["weekday"], m["kind"]
        if type(day) is not int or not 1 <= day <= 6 or kind not in ("lecture", "practice", "lab"):
            raise ApiError("bad_input", "meeting")
        begins, ends = _time(m["begins"]), _time(m["ends"])
        if begins >= ends:
            raise ApiError("bad_input", "time")
        teacher, room = _text(m["teacher"], 100, empty=True), _text(m["room"], 40, empty=True)
        if teacher and (not any(c.isalpha() for c in teacher) or any(not (c.isalpha() or c in " .'-\u2019") for c in teacher)):
            raise ApiError("bad_input", "teacher_name")
        if any("." in token and not re.fullmatch(r"(?:[^\W\d_]\.)+", token) for token in teacher.split()):
            raise ApiError("bad_input", "teacher_name")  # periods belong to initials, never domains or handles
        item = dict(weekday=day, begins=begins, ends=ends, kind=kind, room=room, teacher=teacher)
        if any(clash(item, x) for x in clean):
            raise ApiError("bad_input", "group_clash")
        clean.append(item)
    clean.sort(key=lambda m: (m["weekday"], m["begins"], m["ends"], m["kind"]))
    return dict(term=term, code=code, subject=subject, group=group, meetings=clean)


def _identity(value: dict) -> str:
    # Subject wording is descriptive: the course code identifies it. Whitespace, case and meeting order do not clone it.
    return _json({k: v for k, v in value.items() if k != "subject"}).casefold()


def _shape(row) -> dict:
    return {"id": row["id"], "term": row["term"], "code": row["code"], "subject": row["subject"],
            "group": row["group_name"], "meetings": json.loads(row["meetings"])}


def _insert(con, value: dict, author: int | None) -> tuple[int, bool]:
    identity = _identity(value)
    if old := one(con, "SELECT id FROM spring_options WHERE identity = ?", identity):
        return old["id"], False  # even hidden rows: reposting cannot undo reports
    cur = con.execute("""INSERT INTO spring_options (term, code, subject, group_name, meetings, identity, author_id, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)""", (value["term"], value["code"], value["subject"], value["group"],
                                             _json(value["meetings"]), identity, author, core.now()))
    return cur.lastrowid, True


def add_option(con, v: Viewer, body: dict) -> dict:
    value = validate(body)
    with tx(con):
        _agree(con, v, body)
        old = one(con, "SELECT * FROM spring_options WHERE identity = ?", _identity(value))
        if old:
            if old["hidden"]:
                raise ApiError("conflict", "hidden")
            return {"option": _shape(old), "created": False}
        if one(con, "SELECT COUNT(*) FROM spring_options WHERE author_id = ? AND created_at > ?", v.id, core.now() - 86400)[0] >= ADD_DAY:
            raise ApiError("rate_limited", "spring_add")
        oid, _ = _insert(con, value, v.id)
        return {"option": _shape(one(con, "SELECT * FROM spring_options WHERE id = ?", oid)), "created": True}


def catalogue(con, v: Viewer, term, code: str = "", after: int = 0) -> dict:
    need_student(con, v)
    term = term_name(term)
    if type(after) is not int or not 0 <= after <= 2**53 - 1:
        raise ApiError("bad_input", "after")
    code = _code(code) if code else ""
    found = rows(con, """SELECT * FROM spring_options WHERE term = ? AND hidden = 0 AND id > ?
        AND (? = '' OR code = ?) ORDER BY id LIMIT 101""", term, after, code, code)
    return {"options": [_shape(r) for r in found[:100]], "next": found[99]["id"] if len(found) > 100 else None}


def wrong(con, v: Viewer, oid: int, body: dict) -> dict:
    with tx(con):
        _agree(con, v, body)
        r = one(con, "SELECT * FROM spring_options WHERE id = ?", oid)
        if not r:
            raise ApiError("not_found")
        term_name(r["term"])
        if r["author_id"] == v.id:
            raise ApiError("bad_input", "own_option")
        if one(con, "SELECT 1 FROM spring_reports WHERE option_id = ? AND user_id = ?", oid, v.id):
            return {"reported": True, "hidden": bool(r["hidden"])}
        if r["hidden"]:
            raise ApiError("not_found")
        if one(con, "SELECT COUNT(*) FROM spring_reports WHERE user_id = ? AND created_at > ?", v.id, core.now() - 86400)[0] >= REPORT_DAY:
            raise ApiError("rate_limited", "spring_wrong")
        con.execute("INSERT INTO spring_reports (option_id, user_id, created_at) VALUES (?, ?, ?)", (oid, v.id, core.now()))
        hidden = one(con, "SELECT COUNT(*) FROM spring_reports WHERE option_id = ?", oid)[0] >= HIDE_AT
        if hidden:
            con.execute("UPDATE spring_options SET hidden = 1 WHERE id = ?", (oid,))
        return {"reported": True, "hidden": hidden}


def _ids(value) -> list[int]:
    if not isinstance(value, list) or len(value) > MAX_SUBJECTS or any(type(x) is not int or not 1 <= x <= 2**53 - 1 for x in value) or len(set(value)) != len(value):
        raise ApiError("bad_input", "options")
    return value


def _chosen(con, term: str, subjects: list[str], ids: list[int]) -> list[dict]:
    if not ids:
        return []
    got = rows(con, f"SELECT * FROM spring_options WHERE term = ? AND hidden = 0 AND id IN ({','.join('?' for _ in ids)})", term, *ids)
    if len(got) != len(ids):
        raise ApiError("conflict", "unavailable_option")
    options = [_shape(r) for r in got]
    if len(options) != len(subjects) or {o["code"] for o in options} != set(subjects):
        raise ApiError("bad_input", "subjects")
    for i, a in enumerate(options):
        for b in options[i + 1:]:
            if any(clash(x, y) for x in a["meetings"] for y in b["meetings"]):
                raise ApiError("conflict", "clash", {"subjects": [a["code"], b["code"]]})
    return options


def save_plan(con, v: Viewer, term, body: dict) -> dict:
    term = term_name(term)
    subjects = body.get("subjects")
    if not isinstance(subjects, list) or len(subjects) > MAX_SUBJECTS:
        raise ApiError("bad_input", "subjects")
    subjects = [_code(x) for x in subjects]
    if len(set(subjects)) != len(subjects):
        raise ApiError("bad_input", "subjects")
    main, spare = _ids(body.get("main")), _ids(body.get("spare"))
    with tx(con):
        _agree(con, v, body)
        _chosen(con, term, subjects, main)
        _chosen(con, term, subjects, spare)
        con.execute("""INSERT INTO spring_plans (user_id, term, subjects, main, spare, updated_at) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT (user_id, term) DO UPDATE SET subjects = excluded.subjects, main = excluded.main,
                spare = excluded.spare, updated_at = excluded.updated_at""", (v.id, term, _json(subjects), _json(main), _json(spare), core.now()))
        return plan(con, v, term)


def _replacement(con, uid: int, term: str) -> str | None:
    saved = [dict(r) for r in rows(con, "SELECT * FROM schedule_classes WHERE user_id = ? AND term = ? ORDER BY id", uid, term)]
    return hashlib.sha256(_json(saved).encode()).hexdigest() if saved else None


def _review(term: str, subjects: list, main: list) -> str:
    return hashlib.sha256(_json([term, subjects, main]).encode()).hexdigest()


def plan(con, v: Viewer, term) -> dict:
    need_student(con, v)
    term = term_name(term)
    with tx(con, write=False):
        r = one(con, "SELECT * FROM spring_plans WHERE user_id = ? AND term = ?", v.id, term)
        got = {key: json.loads(r[key]) if r else [] for key in ("subjects", "main", "spare")}
        ids = set(got["main"] + got["spare"])
        options = [_shape(x) for x in rows(con, f"SELECT * FROM spring_options WHERE hidden = 0 AND id IN ({','.join('?' for _ in ids)})", *ids)] if ids else []
        return {"term": term, **got, "options": options, "invalid": sorted(ids - {o["id"] for o in options}),
                "review": _review(term, got["subjects"], got["main"]),
                "replace": _replacement(con, v.id, term), "consent": bool(one(con, "SELECT 1 FROM spring_consents WHERE user_id = ? AND version = ?", v.id, CONSENT))}


def apply(con, v: Viewer, term, body: dict) -> dict:
    from .account.schedules import save_schedule
    term = term_name(term)
    replacement = body.get("replace")
    if replacement is not None and (not isinstance(replacement, str) or not re.fullmatch(r"[0-9a-f]{64}", replacement)):
        raise ApiError("bad_input", "replace")
    with tx(con):
        _agree(con, v, body)
        p = one(con, "SELECT * FROM spring_plans WHERE user_id = ? AND term = ?", v.id, term)
        if not p or not json.loads(p["main"]):
            raise ApiError("bad_input", "main")
        options = _chosen(con, term, json.loads(p["subjects"]), json.loads(p["main"]))
        if body.get("review") != _review(term, json.loads(p["subjects"]), json.loads(p["main"])):
            raise ApiError("conflict", "review_plan")
        actual = _replacement(con, v.id, term)
        if replacement != actual:
            raise ApiError("conflict", "replace_spring", {"replace": actual})
        lessons = [portal.Lesson(**m, subject=o["subject"], code=o["code"]) for o in options for m in o["meetings"]]
        result = save_schedule(con, v.id, lessons, term=term, scoped=True)
        if not result or result.get("old"):
            raise ApiError("conflict", "term")
        return {"applied": True, "term": term, "classes": len(lessons)}


def export_account(con, uid: int) -> dict:
    """All four tables for the account export, also callable by an operator while the feature is off.
    No author/reporter identifiers, identities or other students' reports are included.
    """
    with tx(con, write=False):
        return {"options": [_shape(r) | {"hidden": bool(r["hidden"]), "createdAt": r["created_at"]}
                            for r in rows(con, "SELECT * FROM spring_options WHERE author_id = ?", uid)],
                "reports": [dict(r) for r in rows(con, "SELECT option_id, created_at FROM spring_reports WHERE user_id = ?", uid)],
                "plans": [{"term": r["term"], **{k: json.loads(r[k]) for k in ("subjects", "main", "spare")}, "updatedAt": r["updated_at"]}
                          for r in rows(con, "SELECT * FROM spring_plans WHERE user_id = ?", uid)],
                "consent": dict(r) if (r := one(con, "SELECT version, at FROM spring_consents WHERE user_id = ?", uid)) else None}


def import_official(con, document, *, dry_run: bool) -> dict:
    """A local UTF-8 JSON array transcribed from a university-published file; never fetch a URL.
    Validate the whole file before writing, and never unhide an existing reported option.
    """
    if not isinstance(document, list) or not 1 <= len(document) <= 5000:
        raise ApiError("bad_input", "file")
    values = {_identity(v): v for item in document if isinstance(item, dict) for v in [validate(item)]}
    if any(not isinstance(item, dict) for item in document):
        raise ApiError("bad_input", "file")
    with tx(con, write=not dry_run):
        new = [v for identity, v in values.items() if not one(con, "SELECT 1 FROM spring_options WHERE identity = ?", identity)]
        if not dry_run:
            for value in new:
                _insert(con, value, None)
    return {"dryRun": dry_run, "read": len(document), "create": len(new), "duplicate": len(document) - len(new)}


def sweep(con) -> None:
    today = dt.datetime.fromtimestamp(core.now() + core.TZ, dt.timezone.utc).date().isoformat()
    with tx(con):
        con.execute("DELETE FROM spring_options WHERE substr(term, 1, 4) || '-07-15' <= ?", (today,))
        con.execute("DELETE FROM spring_plans WHERE substr(term, 1, 4) || '-07-15' <= ?", (today,))
