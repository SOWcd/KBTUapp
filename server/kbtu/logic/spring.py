"""Student-typed spring groups. No portal access, inference, or public contributor identifiers.

Each option is an indivisible group of meetings. Official corrections retain IDs. Plans contain IDs; hidden or erased
options invalidate a plan. All writes check verification again under the write lock. Enable only after the
policy clause and the feature's consent screen have been approved. The global consent version stays unchanged.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import unicodedata

from ..db import tx
from . import apple, core, subjects
from .core import ApiError, Viewer, one, rows

CONSENT = "spring1"
ADD_DAY, REPORT_DAY, HIDE_AT = 3, 40, 3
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
    # Open from November before the term through July 14; startup and nightly sweeps erase overdue data.
    today = dt.datetime.fromtimestamp(core.now() + core.TZ, dt.timezone.utc).date()
    year = int(value[:4])
    if not dt.date(year - 1, 11, 1) <= today < dt.date(year, 7, 15):
        raise ApiError("bad_input", "term")
    return value


def current_term() -> str | None:
    """The term the builder plans today (Almaty): next spring from November 1, this spring until July 14, else none."""
    today = dt.datetime.fromtimestamp(core.now() + core.TZ, dt.timezone.utc).date()
    year = today.year + (today.month >= 11)
    return f"{year}-spring" if today < dt.date(year, 7, 15) else None


def courses(con, v: Viewer, path: str) -> dict:
    """The term and the catalogue's courses a student may name: one per code, its names as subjects.json has them."""
    need_student(con, v)
    try:
        cat = subjects.catalogue(path)
    except ApiError:
        cat = {}
    seen: dict[str, dict] = {}
    for item in cat.values():
        for code in item["codes"]:
            seen.setdefault(code.upper(), {"code": code.upper(), "names": item["names"]})
    return {"term": current_term(), "courses": list(seen.values())}


def _starts(con, v: Viewer, term: str) -> str | None:
    """The student's own first day of `term` while it is still ahead, else None."""
    from .assistant_campus import my_terms
    student = one(con, "SELECT student_id, school FROM students WHERE user_id = ?", v.id)
    starts = next((begins for name, begins, *_ in my_terms(student) if name == term), None)
    today = dt.datetime.fromtimestamp(core.now() + core.TZ, dt.timezone.utc).date().isoformat()
    return starts if starts and today < starts else None


def need_student(con, v: Viewer) -> None:
    core.need_current_student(con, v)
    if not v.student or core.is_staff(one(con, "SELECT student_id, consent_version FROM students WHERE user_id = ?", v.id)):
        raise ApiError("need_student")


def _agree(con, v: Viewer, body: dict) -> None:
    from .account.consents import accepted
    need_student(con, v)
    if not accepted(con, v.id):
        raise ApiError("forbidden", "consent")
    if one(con, "SELECT 1 FROM spring_consents WHERE user_id = ? AND version = ?", v.id, CONSENT):
        return
    if body.get("consent") != CONSENT:
        raise ApiError("forbidden", "spring_consent")
    con.execute("INSERT OR REPLACE INTO spring_consents (user_id, version, at) VALUES (?, ?, ?)", (v.id, CONSENT, core.now()))


def _time(value) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value):
        raise ApiError("bad_input", "time")
    return value


def clash(a: dict, b: dict) -> bool:
    return a["weekday"] == b["weekday"] and a["begins"] < b["ends"] and b["begins"] < a["ends"]


def _label(value, *, room: bool = False) -> str:
    value = _text(value, 12, empty=room).upper()
    pattern = r"(?:[A-Z]?[0-9]{1,4}[A-Z]?(?:-[A-Z0-9]{1,4})?|ONLINE)?" if room else r"[A-Z0-9]{1,6}(?:[-/][A-Z0-9]{1,5})?"
    if not re.fullmatch(pattern, value) or sum(c.isdigit() for c in value) > 6:
        raise ApiError("bad_input", "room" if room else "group")
    return value


def _subject_names(path: str) -> dict[str, str]:
    try:
        catalogue = subjects.catalogue(path)
    except ApiError:
        return {}
    return {code.upper(): item["names"].get("en") or next(iter(item["names"].values()))
            for item in catalogue.values() for code in item["codes"]}


def validate(body: dict, *, official: bool = False) -> dict:
    term, code = term_name(body.get("term")), _code(body.get("code"))
    subject, group = _text(body.get("subject"), 120), _label(body.get("group"))
    meetings = body.get("meetings")
    if not isinstance(meetings, list) or not 1 <= len(meetings) <= MAX_MEETINGS:
        raise ApiError("bad_input", "meetings")
    clean = []
    for m in meetings:
        if not isinstance(m, dict) or set(m) != ({"weekday", "begins", "ends", "kind", "room"} | ({"teacher"} if official and "teacher" in m else set())):
            raise ApiError("bad_input", "meeting")
        day, kind = m["weekday"], m["kind"]
        if type(day) is not int or not 1 <= day <= 6 or kind not in ("lecture", "practice", "lab"):
            raise ApiError("bad_input", "meeting")
        begins, ends = _time(m["begins"]), _time(m["ends"])
        if begins >= ends:
            raise ApiError("bad_input", "time")
        item = dict(weekday=day, begins=begins, ends=ends, kind=kind, room=_label(m["room"], room=True))
        if official and "teacher" in m:
            item["teacher"] = _text(m["teacher"], 100, empty=True)
        if any(clash(item, x) for x in clean):
            raise ApiError("bad_input", "group_clash")
        clean.append(item)
    clean.sort(key=lambda m: (m["weekday"], m["begins"], m["ends"], m["kind"]))
    return dict(term=term, code=code, subject=subject, group=group, meetings=clean)


def _identity(value: dict) -> str:
    # Descriptions cannot clone a group: only course, term and meeting slots identify it.
    return _json([value["term"], value["code"],
                  [[m[k] for k in ("weekday", "begins", "ends", "kind")] for m in value["meetings"]]])


def _shape(row) -> dict:
    return {"id": row["id"], "term": row["term"], "code": row["code"], "subject": row["subject"],
            "group": row["group_name"], "official": bool(row["official"]), "meetings": json.loads(row["meetings"])}


def _insert(con, value: dict, author: int | None, *, official: bool = False) -> tuple[int, bool]:
    # Separate official identities: a student's slot claim must never reserve a university group.
    identity = ("official:" if official else "") + _identity(value)
    if old := one(con, "SELECT id FROM spring_options WHERE identity = ?", identity):
        return old["id"], False  # even hidden rows: reposting cannot undo reports
    cur = con.execute("""INSERT INTO spring_options (term, code, subject, group_name, meetings, identity, author_id, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)""", (value["term"], value["code"], value["subject"], value["group"],
                                             _json(value["meetings"]), identity, author, core.now()))
    return cur.lastrowid, True


def add_option(con, v: Viewer, body: dict, *, subjects_file: str = "") -> dict:
    value = validate(body)
    name = _subject_names(subjects_file).get(value["code"])
    with tx(con):
        _agree(con, v, body)
        term_name(value["term"])
        apple.need_terms(con, v)
        if name is None:
            raise ApiError("bad_input", "unknown_code")
        value["subject"] = name
        identity = _identity(value)
        candidates = rows(con, """SELECT * FROM spring_options WHERE identity IN (?, ?)
            OR (official = 1 AND term = ? AND code = ? AND group_name = ?) ORDER BY official DESC, id""",
                          identity, "official:" + identity, value["term"], value["code"], value["group"])
        old = next((r for r in candidates if r["identity"] in (identity, "official:" + identity) or _group(_shape(r)) == _group(value)), None)
        if old:
            if old["hidden"]:
                raise ApiError("conflict", "hidden")
            return {"option": _shape(old), "created": False}
        if one(con, "SELECT COUNT(*) FROM spring_options WHERE author_id = ? AND code = ? AND created_at > ?", v.id, value["code"], core.now() - 86400)[0] >= ADD_DAY:
            raise ApiError("rate_limited", "spring_add")
        oid, _ = _insert(con, value, v.id)
        return {"option": _shape(one(con, "SELECT * FROM spring_options WHERE id = ?", oid)), "created": True}


def catalogue(con, v: Viewer, term, code: str = "", after: int = 0, ids: str = "") -> dict:
    need_student(con, v)
    term = term_name(term)
    if ids:  # a friend's week: its groups by id (a shared link carries nothing else)
        wanted = ids.split(",")
        if len(wanted) > MAX_SUBJECTS or not all(re.fullmatch(r"[1-9][0-9]{0,15}", x) for x in wanted):
            raise ApiError("bad_input", "ids")
        found = rows(con, f"SELECT * FROM spring_options WHERE term = ? AND hidden = 0 AND id IN ({','.join('?' for _ in wanted)}) ORDER BY id",
                     term, *map(int, wanted))
        return {"options": [_shape(r) for r in found], "next": None}
    if type(after) is not int or not 0 <= after <= 2**53 - 1:
        raise ApiError("bad_input", "after")
    code = _code(code) if code else ""
    cursor = one(con, "SELECT official FROM spring_options WHERE id = ? AND term = ?", after, term) if after else None
    if after and not cursor:
        raise ApiError("bad_input", "after")
    rank = cursor["official"] if cursor else 1
    where, args = (" AND code = ?", [code]) if code else ("", [])
    found = rows(con, f"""SELECT * FROM spring_options WHERE term = ? AND hidden = 0{where}
        AND (official < ? OR (official = ? AND id > ?)) ORDER BY official DESC, id LIMIT 101""", term, *args, rank, rank, after)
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
        con.execute("INSERT INTO spring_reports (option_id, user_id, created_at, epoch) VALUES (?, ?, ?, ?)", (oid, v.id, core.now(), r["report_epoch"]))
        hidden = not r["official"] and one(con, "SELECT COUNT(*) FROM spring_reports WHERE option_id = ? AND epoch = ?", oid, r["report_epoch"])[0] >= HIDE_AT
        if hidden:
            con.execute("UPDATE spring_options SET hidden = 1 WHERE id = ?", (oid,))
        return {"reported": True, "hidden": hidden}


def _ids(value) -> list[int]:
    if not isinstance(value, list) or len(value) > MAX_SUBJECTS or any(type(x) is not int or not 1 <= x <= 2**53 - 1 for x in value) or len(set(value)) != len(value):
        raise ApiError("bad_input", "options")
    return value


def _chosen(con, term: str, subjects: list[str], ids: list[int], *, whole: bool = True) -> list[dict]:
    """A week's groups: one per subject, no clash. A saved week may lack a subject (one added with no group that fits
    yet keeps the rest); an applied one has them all."""
    if not ids:
        return []
    got = rows(con, f"SELECT * FROM spring_options WHERE term = ? AND hidden = 0 AND id IN ({','.join('?' for _ in ids)})", term, *ids)
    if len(got) != len(ids):
        raise ApiError("conflict", "unavailable_option")
    options = [_shape(r) for r in got]
    codes = {o["code"] for o in options}
    if len(codes) != len(options) or not codes <= set(subjects) or whole and codes != set(subjects):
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
    revision = body.get("revision")
    if type(revision) is not int or revision < 0:
        raise ApiError("bad_input", "revision")
    with tx(con):
        _agree(con, v, body)
        term_name(term)
        current = one(con, "SELECT revision FROM spring_plans WHERE user_id = ? AND term = ?", v.id, term)
        if revision != (current["revision"] if current else 0):
            raise ApiError("conflict", "plan_revision")
        _chosen(con, term, subjects, main, whole=False)
        _chosen(con, term, subjects, spare, whole=False)
        con.execute("""INSERT INTO spring_plans (user_id, term, subjects, main, spare, updated_at) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT (user_id, term) DO UPDATE SET subjects = excluded.subjects, main = excluded.main,
                spare = excluded.spare, updated_at = excluded.updated_at, revision = spring_plans.revision + 1""", (v.id, term, _json(subjects), _json(main), _json(spare), core.now()))
        return plan(con, v, term)


def _replacement(con, uid: int) -> str | None:
    saved = [dict(r) for r in rows(con, "SELECT * FROM schedule_classes WHERE user_id = ? ORDER BY id", uid)]
    return hashlib.sha256(_json(saved).encode()).hexdigest() if saved else None


def _review(term: str, subjects: list, main: list, options: list) -> str:
    available = {o["id"]: o for o in options}
    return hashlib.sha256(_json([term, subjects, main, [available.get(oid) for oid in main]]).encode()).hexdigest()


def plan(con, v: Viewer, term) -> dict:
    need_student(con, v)
    term = term_name(term)
    with tx(con, write=False):
        r = one(con, "SELECT * FROM spring_plans WHERE user_id = ? AND term = ?", v.id, term)
        got = {key: json.loads(r[key]) if r else [] for key in ("subjects", "main", "spare")}
        ids = set(got["main"] + got["spare"])
        options = [_shape(x) for x in rows(con, f"SELECT * FROM spring_options WHERE hidden = 0 AND id IN ({','.join('?' for _ in ids)})", *ids)] if ids else []
        return {"term": term, **got, "options": options, "invalid": sorted(ids - {o["id"] for o in options}),
                "revision": r["revision"] if r else 0, "review": _review(term, got["subjects"], got["main"], options),
                "replace": _replacement(con, v.id), "from": _starts(con, v, term), "consent": bool(one(con, "SELECT 1 FROM spring_consents WHERE user_id = ? AND version = ?", v.id, CONSENT))}


def apply(con, v: Viewer, term, body: dict, *, subjects_file: str = "") -> dict:
    from .account.schedules import my_term
    term = term_name(term)
    replacement = body.get("replace")
    if replacement is not None and (not isinstance(replacement, str) or not re.fullmatch(r"[0-9a-f]{64}", replacement)):
        raise ApiError("bad_input", "replace")
    with tx(con):
        _agree(con, v, body)
        term_name(term)
        if my_term(con, v.id) != term:
            if starts := _starts(con, v, term):
                raise ApiError("spring_not_started", extra={"from": starts})
            raise ApiError("conflict", "term")
        p = one(con, "SELECT * FROM spring_plans WHERE user_id = ? AND term = ?", v.id, term)
        if not p or not json.loads(p["main"]):
            raise ApiError("bad_input", "main")
        options = _chosen(con, term, json.loads(p["subjects"]), json.loads(p["main"]))
        if body.get("review") != _review(term, json.loads(p["subjects"]), json.loads(p["main"]), options):
            raise ApiError("conflict", "review_plan")
        actual = _replacement(con, v.id)
        if replacement != actual:
            raise ApiError("conflict", "replace_week", {"replace": actual})
        try:  # each class keeps its names in every language the catalogue has, as a week from the portal does
            names = {code.upper(): item["names"] for item in subjects.catalogue(subjects_file).values() for code in item["codes"]}
        except ApiError:
            names = {}
        lessons = [(v.id, m["weekday"], m["begins"], m["ends"], o["subject"], o["code"], m["kind"], m["room"], m.get("teacher"),
                    json.dumps(names[o["code"]], ensure_ascii=False) if names.get(o["code"]) else None, term)
                   for o in options for m in o["meetings"]]
        con.execute("DELETE FROM schedule_classes WHERE user_id = ?", (v.id,))
        applied_at = core.now()
        con.executemany("""INSERT INTO schedule_classes (user_id, weekday, begins, ends, subject, code, kind, room, teacher, names, term, exact_end, applied_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)""", [(*lesson, applied_at) for lesson in lessons])
        return {"applied": True, "term": term, "classes": len(lessons)}


def export_account(con, uid: int) -> dict:
    """All four tables for the account export, also callable by an operator while the feature is off.
    No author/reporter identifiers, identities or other students' reports are included.
    """
    today = dt.datetime.fromtimestamp(core.now() + core.TZ, dt.timezone.utc).date().isoformat()
    with tx(con, write=False):
        return {"options": [_shape(r) | {"hidden": bool(r["hidden"]), "createdAt": r["created_at"]}
                            for r in rows(con, "SELECT * FROM spring_options WHERE author_id = ? AND substr(term, 1, 4) || '-07-15' > ?", uid, today)],
                "reports": [dict(r) for r in rows(con, """SELECT r.option_id, r.created_at FROM spring_reports r JOIN spring_options o ON o.id = r.option_id
                    WHERE r.user_id = ? AND substr(o.term, 1, 4) || '-07-15' > ?""", uid, today)],
                "plans": [{"term": r["term"], **{k: json.loads(r[k]) for k in ("subjects", "main", "spare")}, "revision": r["revision"], "updatedAt": r["updated_at"]}
                          for r in rows(con, "SELECT * FROM spring_plans WHERE user_id = ? AND substr(term, 1, 4) || '-07-15' > ?", uid, today)],
                "consent": dict(r) if (r := one(con, "SELECT version, at FROM spring_consents WHERE user_id = ?", uid)) else None}


def _group(value: dict) -> tuple:
    return value["term"], value["code"], value["group"], tuple(sorted({m["kind"] for m in value["meetings"]}))


def import_official(con, document, *, dry_run: bool, subjects_file: str = "") -> dict:
    """Only official records can conflict; student rows and their saved references stay untouched."""
    if not isinstance(document, list) or not 1 <= len(document) <= 5000:
        raise ApiError("bad_input", "file")
    from .fchannel import _linky
    values, labels = {}, {}
    for item in document:
        if not isinstance(item, dict):
            raise ApiError("bad_input", "file")
        value = validate(item, official=True)
        identity, label = _identity(value), _group(value)
        if identity in values and values[identity] != value or label in labels and labels[label] != value:
            raise ApiError("bad_input", "conflicting_groups")
        values[identity] = labels[label] = value
    create = update = 0
    names = _subject_names(subjects_file)
    with tx(con, write=not dry_run):
        prepared = []
        for identity, value in values.items():
            term_name(value["term"])
            value = {**value, "subject": names.get(value["code"], value["subject"])}
            # Bare Node.js is a technology name; keep checking it inside URLs and domains.
            title = re.sub(r"(?i)(?<![\w./@-])node\.js(?![\w./-])", "NodeJS", value["subject"])
            if "@" in title or _linky(title) or re.search(r"\d(?:[\s().-]*\d){9,}", title):
                raise ApiError("bad_input", f"subject: {value['subject']}")
            candidates = rows(con, """SELECT * FROM spring_options WHERE official = 1
                AND (identity IN (?, ?) OR (term = ? AND code = ? AND group_name = ?))""",
                              identity, "official:" + identity, value["term"], value["code"], value["group"])
            matches = [r for r in candidates if _group(_shape(r)) == _group(value)]
            if len(matches) > 1 or any(_identity(_shape(r)) == identity and _group(_shape(r)) != _group(value) for r in candidates):
                raise ApiError("bad_input", "conflicting_groups")
            prepared.append(("official:" + identity, value, matches[0]["id"] if matches else None))
            create += not matches
            update += bool(matches)
        if not dry_run:
            for identity, value, oid in prepared:
                term_name(value["term"])
                if oid is None:
                    oid, _ = _insert(con, value, None, official=True)
                # Keep moderation, attribution, reports and quotas; only account erasure clears attribution.
                con.execute("""UPDATE spring_options SET subject = ?, meetings = ?, identity = ?, official = 1 WHERE id = ?""",
                            (value["subject"], _json(value["meetings"]), identity, oid))
    return {"dryRun": dry_run, "read": len(document), "create": create, "update": update, "duplicate": len(document) - len(values)}


def moderation(con, oid: int | None = None, *, hidden: bool = False) -> dict:
    """Host-only review, hide and restore; reports remain for quotas and review, never auto-replay."""
    sweep(con)
    with tx(con):
        if oid is not None:
            if not con.execute("UPDATE spring_options SET hidden = ?, report_epoch = report_epoch + ? WHERE id = ?", (int(hidden), int(not hidden), oid)).rowcount:
                raise ApiError("not_found")
            return {"id": oid, "hidden": hidden}
        return {"options": [_shape(r) | {"hidden": bool(r["hidden"]), "official": bool(r["official"]), "reports": r["reports"]}
                            for r in rows(con, """SELECT o.*, (SELECT COUNT(*) FROM spring_reports r WHERE r.option_id = o.id) AS reports
                                FROM spring_options o WHERE hidden = 1 OR EXISTS (SELECT 1 FROM spring_reports r WHERE r.option_id = o.id)
                                ORDER BY o.id""")]}


def sweep(con) -> None:
    today = dt.datetime.fromtimestamp(core.now() + core.TZ, dt.timezone.utc).date().isoformat()
    with tx(con):
        con.execute("DELETE FROM spring_options WHERE substr(term, 1, 4) || '-07-15' <= ?", (today,))
        con.execute("DELETE FROM spring_plans WHERE substr(term, 1, 4) || '-07-15' <= ?", (today,))
