"""What an organisation's list has about someone (a phone, a school, a year): the app asks "is this you?" and nothing
reaches the profile before that person's yes. The creator loads a list (`admin claims-import`); a row waits, with no end
date, for the account it names. Yes writes what was shown, with its own consent; no writes nothing and keeps only that
it was answered; "not me" deletes the row.
Whose a row is: its Telegram id's, or an account with its @username, phone or student ID AND its name: those three are
typed, recycled or changed, so alone they would show a stranger's row to whoever holds them today."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re

from .. import db
from ..db import tx
from . import core
from .core import ApiError, Viewer, log_action, one, rows

CONSENT = "claims1"  # the card's words (web i18n/claims.ts) and the privacy policy's Profile clause
COLS = {"telegram_id", "username", "phone", "student_id", "first_name", "last_name", "school", "course",
        "team", "instagram"}  # the last two are allowed in a file and never kept: the profile has no place for them
IDS = ("tg_id", "username", "phone", "student_id")
MAX_ROWS, A_DAY, MINE, SHOWN = 2000, 3, 10, 3


# ---- a list, in

def _num(x: str) -> str:
    """Excel keeps a long number as 87010000001.0 or 8.7010000001E10: its digits again."""
    if re.fullmatch(r"[0-9]{1,15}(\.[0-9]{1,15})?([Ee]\+?[0-9]{1,2})?", x) and not x.isdigit():
        n = float(x)
        return str(int(n)) if n.is_integer() and n < 1e15 else x
    return x


def _grid(data: bytes) -> tuple[str, list[list[str]]]:
    """(the sheet's name, its rows): an .xlsx with one filled sheet, or a UTF-8 CSV."""
    from .. import xlsx
    if data[:2] == b"PK":
        try:
            sheets = [(name, grid) for name, grid in xlsx.read(data)[0].items() if any(any(r) for r in grid)]
        except xlsx.Bad as exc:
            raise ApiError("bad_input", str(exc)) from None
        if len(sheets) != 1:
            raise ApiError("bad_input", f"one filled sheet expected, {len(sheets)} found")
        return sheets[0]
    if len(data) > xlsx.MAX_FILE:
        raise ApiError("bad_input", "file too big")
    try:
        return "csv", [[x.strip() for x in r] for r in csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)]
    except (UnicodeError, csv.Error):
        raise ApiError("bad_input", "not an .xlsx or a UTF-8 CSV") from None


def _parse(con, data: bytes) -> tuple[str, list[dict], list[tuple[int, str]]]:
    """(the sheet's name, the good rows, the bad ones as (row number, why): never a value)."""
    from ..roster import tg_of
    from .account import school_slug
    from .organizing import kz_phone
    sheet, grid = _grid(data)
    head = [re.sub(r"[\s_]+", "_", x.lower()) for x in grid[0]] if grid else []
    while head and not head[-1]:
        head.pop()
    if not head or len(set(head)) != len(head) or not set(head) <= COLS:
        raise ApiError("bad_input", f"the first row must name columns, each once, only of: {', '.join(sorted(COLS))}")
    if sum(any(r) for r in grid[1:]) > MAX_ROWS:
        raise ApiError("bad_input", f"more than {MAX_ROWS} rows")
    schools = {r["slug"]: r["name"] for r in rows(con, "SELECT slug, name FROM orgs WHERE kind = 'school' AND status = 'active'")}
    read: list[dict] = []
    bad: list[tuple[int, str]] = []
    for n, cells in enumerate(grid[1:], 2):
        if not any(cells):
            continue
        if any(cells[len(head):]):
            bad.append((n, "more cells than columns"))
            continue
        x = dict(zip(head, cells))
        tg, sid, course = _num(x.get("telegram_id", "")), x.get("student_id", "").upper(), _num(x.get("course", ""))
        phone, school = kz_phone(_num(x.get("phone", ""))), schools.get(school_slug(x.get("school")))
        fields = {"phone": phone, "school": school, "course": int(course) if course in tuple("123456") else None}
        read.append({"n": n, "tg_id": int(tg) if re.fullmatch(r"[1-9][0-9]{0,17}", tg) else None, "username": tg_of(x.get("username")),
                     "phone": phone, "student_id": sid if core.STUDENT_ID.fullmatch(sid) else None,
                     "first_name": x.get("first_name", "")[:80], "last_name": x.get("last_name", "")[:80],
                     "fields": {k: v for k, v in fields.items() if v}})
    # an identifier under two names is a club's or a shared account: nobody's
    for k in IDS:
        names: dict = {}
        for r in read:
            names.setdefault(r[k], set()).add((r["first_name"].casefold(), r["last_name"].casefold()))
        for r in read:
            if len(names[r[k]]) > 1:
                r[k] = None
                if k == "phone":
                    r["fields"].pop("phone", None)  # nor offered: a yes would save someone else's number
    kept: dict[tuple, dict] = {}
    for r in read:
        if not any(r[k] for k in IDS):
            bad.append((r["n"], "no identifier of one person"))
        elif not r["tg_id"] and not (r["first_name"] and r["last_name"]):
            bad.append((r["n"], "no first and last name"))
        # a phone that is also the only way to match is on the profile already
        elif not set(r["fields"]) - ({"phone"} if not (r["tg_id"] or r["username"] or r["student_id"]) else set()):
            bad.append((r["n"], "nothing to add"))
        else:
            kept[tuple(r[k] for k in IDS)] = r  # the same person twice: the later row
    return sheet, list(kept.values()), sorted(bad)


def load(con, actor: int, slug: str, data: bytes) -> tuple[int, int, list[tuple[int, str]]]:
    """An org's list saved for asking: (the batch, rows saved, bad rows). What comes back never depends on who has an
    account: a list must not be a way to find out."""
    org = one(con, "SELECT id FROM orgs WHERE slug = ? AND status = 'active'", slug)
    if not org:
        raise ApiError("not_found", "no such org")
    sheet, good, bad = _parse(con, data)
    if not good:
        raise ApiError("bad_input", "no good rows" + "".join(f"; row {n}: {why}" for n, why in bad[:20]))
    digest, at = hashlib.sha256(data).digest(), core.now()
    with tx(con):
        if one(con, "SELECT 1 FROM import_batches WHERE sha256 = ?", digest):
            raise ApiError("conflict", "this file is loaded already")
        if one(con, "SELECT COUNT(*) FROM import_batches WHERE org_id = ? AND created_at > ?", org[0], at - 86400)[0] >= A_DAY:
            raise ApiError("rate_limited", f"{A_DAY} files a day for one org")
        batch = con.execute("INSERT INTO import_batches (org_id, admin_id, sheet, sha256, n_rows, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                            (org[0], actor, sheet, digest, len(good), at)).lastrowid
        con.executemany("""INSERT INTO pending_claims (batch_id, tg_id, username, phone, student_id, first_name, last_name, fields, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        [(batch, *(r[k] for k in IDS), r["first_name"] or None, r["last_name"] or None, json.dumps(r["fields"]), at) for r in good])
        log_action(con, actor, "claims_upload", f"org:{org[0]}", json.dumps({"batch": batch, "rows": len(good)}))
    return batch, len(good), bad


def undo(con, actor: int, batch: int) -> None:
    """A list loaded by mistake: its rows go with the batch (they'd wait for good). What a yes saved stays."""
    with tx(con):
        b = one(con, "SELECT org_id FROM import_batches WHERE id = ?", batch)
        if not b:
            raise ApiError("not_found", "no such batch")
        con.execute("DELETE FROM import_batches WHERE id = ?", (batch,))
        log_action(con, actor, "claims_undo", f"org:{b[0]}", json.dumps({"batch": batch}))


def forget(con, actor: int, who: str) -> int:
    """Someone asked us to delete what lists say about them (they may have no account): the unanswered rows with that
    @username, phone, student ID or Telegram id, read every way it can be (11 digits may be a phone or an id)."""
    from ..roster import tg_of
    from .organizing import kz_phone
    who = who.strip()
    tg = int(who) if re.fullmatch(r"[0-9]{1,18}", who) else None
    with tx(con):
        n = con.execute("DELETE FROM pending_claims WHERE status = 'pending' AND (tg_id = ? OR username = ? OR phone = ? OR student_id = ?)",
                        (tg, tg_of(who), kz_phone(who), who.upper())).rowcount
        log_action(con, actor, "claims_forget", "claims", json.dumps({"rows": n}))
    return n


# ---- the person's side

def _named(r, s) -> bool:
    """The row's name is this account's; a row without a full one can only be a Telegram id's."""
    from .account import prefill_mine
    if not (r["first_name"] and r["last_name"]):
        return r["tg_id"] is not None
    return prefill_mine({"last_name": r["last_name"], "first_name": r["first_name"], "middle_name": None}, s["first_name"], s["last_name"])


def _waiting(con, s, u) -> list[int]:
    """The rows nobody has yet that are this account's and would ask something: one with nothing to add stays unbound
    (no write on every open for it) and asks only if the profile changes."""
    # +user_id: by the identifiers' indexes, never a walk over every row still waiting
    found = rows(con, """SELECT * FROM pending_claims WHERE +user_id IS NULL AND status = 'pending'
        AND (tg_id = ? OR username = ? OR phone = ? OR student_id = ?) ORDER BY id""",
                 u["tg_id"], (u["tg_username"] or "").lower(), s["phone"], s["student_id"])
    # a named row needs the name even with its Telegram id: an org's typo in the id must not show it to a stranger
    return [r["id"] for r in found if r["tg_id"] in (None, u["tg_id"]) and _named(r, s) and _offer(s, r)]


def _bind(con, uid: int, ids: list[int]) -> None:
    """Theirs from now on: a @username or a phone that changes hands later carries nothing."""
    con.executemany("UPDATE pending_claims SET user_id = ? WHERE id = ? AND user_id IS NULL", [(uid, i) for i in ids])


def _done(con, status: str, ids: list[int]) -> None:
    """Answered: the row keeps only that, nothing of the person."""
    con.executemany("""UPDATE pending_claims SET status = ?, answered_at = ?, fields = '{}', tg_id = NULL, username = NULL, phone = NULL,
        student_id = NULL, first_name = NULL, last_name = NULL WHERE id = ?""", [(status, core.now(), i) for i in ids])


def _offer(s, r) -> dict:
    """What of the row isn't on my profile already. A phone only fills an empty one: its middle digits are hidden on the
    card, so a typo there must never replace a right number. The year by Settings' own rule: never below the student ID's."""
    from .account import school_slug
    f, lo = json.loads(r["fields"]), core.course_of(s["student_id"])
    phone, school, course = f.get("phone"), f.get("school"), f.get("course")
    same = school == s["school"] or s["school"] and school_slug(school) == school_slug(s["school"])
    return {**({"phone": phone} if phone and not s["phone"] else {}),
            **({"school": school} if school and not same else {}),
            **({"course": course} if course and course != s["course"] and lo and lo <= course and not core.is_staff(s) else {})}


def mine(con, s, u) -> list[dict]:
    """The cards on my Profile, oldest first. The phone's middle digits are hidden: enough to know one's own number."""
    bound = rows(con, """SELECT c.id, c.fields, o.name FROM pending_claims c JOIN import_batches b ON b.id = c.batch_id
        JOIN orgs o ON o.id = b.org_id WHERE c.user_id = ? AND c.status = 'pending' ORDER BY c.id""", u["id"])
    # mine with nothing left to ask (the profile has it all now): answered by the profile itself, kept no longer
    stale = [r["id"] for r in bound if not _offer(s, r)]
    # a read first: the write lock only when a row is mine and MINE leaves room (skipped in a burst: the next open);
    # past MINE a row stays unbound until some are answered
    ids = _waiting(con, s, u)[:MINE - len(bound) + len(stale)] if len(bound) - len(stale) < MINE else []
    if stale or ids:
        def write():
            _done(con, "declined", stale)
            _bind(con, u["id"], ids)
        db.maybe(con, write)
        bound = rows(con, """SELECT c.id, c.fields, o.name FROM pending_claims c JOIN import_batches b ON b.id = c.batch_id
            JOIN orgs o ON o.id = b.org_id WHERE c.user_id = ? AND c.status = 'pending' ORDER BY c.id""", u["id"])
    out = []
    for r in bound:
        if offer := _offer(s, r):
            if p := offer.get("phone"):
                offer["phone"] = f"+7 ({p[2:5]}) ••• {p[8:10]} {p[10:]}"
            out.append({"id": r["id"], "org": r["name"], **offer})
    return out[:SHOWN]


def answer(con, v: Viewer, body: dict) -> None:
    """yes: what the card showed (its `fields`, so nothing unseen is ever written) goes to the profile and the consent
    is recorded; no: the row keeps only that it was answered; not_me: deleted."""
    core.need_student(v)
    what = body.get("answer")
    if what not in ("yes", "no", "not_me") or type(body.get("id")) is not int or what == "yes" and body.get("consent") != CONSENT:
        raise ApiError("bad_input")
    with tx(con):
        s = one(con, "SELECT * FROM students WHERE user_id = ? AND manual = 0", v.id)
        r = s and one(con, "SELECT * FROM pending_claims WHERE id = ? AND user_id = ? AND status = 'pending'", body["id"], v.id)
        if not r:
            raise ApiError("not_found")
        if what == "not_me":
            con.execute("DELETE FROM pending_claims WHERE id = ?", (r["id"],))
            return
        if what == "yes":
            offer = _offer(s, r)
            if not offer or body.get("fields") != sorted(offer):
                raise ApiError("conflict")  # the profile changed under the card: the app shows it afresh
            sets = offer | ({"course_year": core.academic_year()} if "course" in offer else {})
            con.execute(f"UPDATE students SET {', '.join(c + ' = ?' for c in sets)} WHERE user_id = ?", (*sets.values(), v.id))
            con.execute("INSERT INTO suggestion_consents (user_id, version, batch_id, fields, at) VALUES (?, ?, ?, ?, ?)",
                        (v.id, CONSENT, r["batch_id"], json.dumps(sorted(offer)), core.now()))
        _done(con, "accepted" if what == "yes" else "declined", [r["id"]])
