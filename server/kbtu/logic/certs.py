"""Certificates an org issues in bulk (first: AKO's course certificates, instead of a paid Zapier flow). Studio uploads a
template (a PDF's first page or a picture) and places fields on it (name, program, date, number, the verify link, its
QR); then a list (CSV: name, program, date, number) makes one numbered certificate per row, each with a public page
/c/<code> that says it is valid and whose it is.

No certificate's PDF is kept: it is drawn again from its row, its run's field layout and its template's background
whenever the team downloads it. Who runs it: the org's head and up where the org takes AKO applications (ako._access
"manage": never the creator's lent Studio; an org whose programs are all removed loses this desk, while /c/ keeps
answering). Holders have no account; what /c/ shows is in the privacy policy (section 17).

Here: the bulk run, the team's view and moves, the downloads and the public lookups' limit. Its parts:
certs_templates.py (the templates, who runs them), certs_draw.py (drawing), certs_page.py (the public page)."""
from __future__ import annotations

import contextlib
import csv
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import sqlite3
import tempfile
import threading
import zipfile
from pathlib import Path

from .. import texts
from ..db import tx
from . import account, ako, core
from .core import ApiError, Viewer, one, rows
from .certs_draw import SAMPLE, _bg, _drawing, _pdf, draw, preview, url_of  # noqa: F401
from .certs_page import _CODE, _HTML, CSP, REVOKED_KEEP, lang_of, page  # noqa: F401
from .certs_templates import (_COLS, FIELDS, MAX_TEMPLATES, SIDE, TEMPLATE_BYTES, _of, _template, add_template,  # noqa: F401
                              drop_template, team, update_template)

CSV_BYTES = 256 * 1024
MAX_ROWS = 300              # one run; its ZIP is drawn in one request
CERTS_A_DAY = 1000          # certificates one org may issue in a rolling day (Zapier's plan was 750 a month)
LINK_TTL = 300
CONSENT = "certs-2026-11-28"
VERIFY_PER_MINUTE = 60
VERIFY_TOTAL_PER_MINUTE = 6000
COLUMNS = ("name", "program", "date", "number")
LONGEST = {"name": 120, "program": 200, "date": 40, "number": 40}
_zip = threading.BoundedSemaphore(1)  # one ZIP drawn at a time; another is refused, never waits on a thread
_HEADERS = {k: {w.casefold() for w in ws} for k, ws in json.loads(ako.DATA.read_text(encoding="utf-8"))["certColumns"].items()}
# ponytail: per worker, in memory for one minute; ceilings multiply by the worker count. Move to a shared limiter
# if workers multiply. The total cap also bounds the map, including a flood of different addresses.
_verify_lock = threading.Lock()
_verify_minute = -1
_verify_total = 0
_verify_ips: dict[str, int] = {}


def throttle(who: str) -> None:
    """Count every public lookup, including malformed and missing codes, before reading any holder's data."""
    global _verify_minute, _verify_total
    with _verify_lock:
        minute = core.now() // 60
        if minute != _verify_minute:
            _verify_ips.clear()
            _verify_minute, _verify_total = minute, 0
        count = _verify_ips.get(who, 0)
        if count >= VERIFY_PER_MINUTE or _verify_total >= VERIFY_TOTAL_PER_MINUTE:
            raise ApiError("rate_limited", "cert_verify")
        _verify_ips[who] = count + 1
        _verify_total += 1


# ---------------------------------------------------------------- the bulk run

def _decode(data: bytes) -> str:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):  # Excel's "Unicode text"
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1251", errors="replace")  # Excel's "CSV" from a Russian Windows


def parse(data: bytes) -> tuple[list[dict], list[dict]]:
    """The list's rows as {row, name, program, date, number}, and what is wrong in it as [{row, field, why}]. A first row
    naming the columns (en, ru, kk: i18n/ako.json certColumns) sets their order; one naming only some of them is refused
    (never issued as a certificate); without one, the order is name, program, date, number. Blank lines are skipped;
    row numbers are the lines a spreadsheet shows."""
    text = _decode(data)
    first = next((ln for ln in text.splitlines() if ln.strip(" ;,\t")), "")  # the header's line, as `head` below finds it
    try:
        lines = list(csv.reader(io.StringIO(text), delimiter=max(";,\t", key=first.count)))  # the first line's commonest (ties: ";")
    except csv.Error:  # an unclosed quote running past the field limit
        raise ApiError("bad_input", "bad_file") from None
    order: list[str | None] = list(COLUMNS)
    head = next((i for i, cells in enumerate(lines) if any(c.strip() for c in cells)), 0)
    start = 0
    if lines:
        named = [next((k for k, ws in _HEADERS.items() if " ".join(c.split()).casefold() in ws), None) for c in lines[head]]
        if set(COLUMNS) <= set(named):
            order, start = named, head + 1
        elif set(named) - {None}:  # one known word is enough: "Student,Course,..." must never become a certificate
            raise ApiError("bad_input", "cert_columns", {"row": head + 1, "missing": [k for k in COLUMNS if k not in named]})
    out, errors, seen = [], [], {}
    for n, cells in enumerate(lines[start:], start + 1):
        if not any(c.strip() for c in cells):
            continue
        if len(out) == MAX_ROWS:
            raise ApiError("bad_input", "cert_too_many", {"most": MAX_ROWS})
        r: dict = {"row": n}
        if not start and any(c.strip() for c in cells[len(COLUMNS):]):  # no header: a fifth column (an index?) shifts them all
            errors.append({"row": n, "field": "columns", "why": "extra"})
        for k, c in zip(order, cells):
            if k:
                r[k] = " ".join(ako._CTRL.sub(" ", c).split())
        for k in COLUMNS:
            got = r.setdefault(k, "")
            if not got or len(got) > LONGEST[k]:
                errors.append({"row": n, "field": k, "why": "empty" if not got else "long"})
        if r["number"] in seen:
            errors.append({"row": n, "field": "number", "why": "repeated", "first": seen[r["number"]]})
        elif r["number"]:
            seen[r["number"]] = n
        out.append(r)
    if not out:
        raise ApiError("bad_input", "cert_empty")
    return out, errors


def _code(con) -> str:
    while True:
        c = secrets.token_hex(16).upper()
        if not one(con, "SELECT 1 FROM certs WHERE code = ?", c):
            return c


def run(con, v: Viewer, oid: int, tid: object, data: bytes, dry: bool, consent: object = None) -> dict:
    """A list made into certificates on a template, all or none: every row is checked first (a number this org has
    issued already is an error too). dry: only the check, nothing issued (the preview before the real run)."""
    team(con, v, oid)
    t = _of(con, oid, tid)
    if not json.loads(t["fields"]):
        raise ApiError("bad_input", "cert_no_fields")
    parsed, errors = parse(data)
    nums = [r["number"] for r in parsed if r["number"]]
    taken = {r[0] for r in rows(con, f"SELECT number FROM certs WHERE org_id = ? AND number IN ({core._qs(nums)})", oid, *nums)} if nums else set()
    errors = sorted(errors + [{"row": r["row"], "field": "number", "why": "issued"} for r in parsed if r["number"] in taken],
                    key=lambda e: e["row"])
    if dry:
        return {"rows": parsed, "errors": errors[:200]}
    if consent != CONSENT:
        raise ApiError("forbidden", "cert_consent")
    if errors:
        raise ApiError("bad_input", "cert_rows", {"errors": errors[:200]})
    t0 = core.now()
    with tx(con):
        _of(con, oid, t["id"])  # not deleted meanwhile (its runs' foreign key would fail as a 500)
        if one(con, "SELECT COALESCE(SUM(count), 0) FROM cert_runs WHERE org_id = ? AND at > ?", oid, t0 - 86400)[0] + len(parsed) > CERTS_A_DAY:
            raise ApiError("rate_limited", "cert_runs")  # the runs' own rows: a certificate deleted still counts for its day
        rid = con.execute("INSERT INTO cert_runs (org_id, template_id, fields, count, by, at, consent_version) VALUES (?, ?, ?, ?, ?, ?, ?)",
                          (oid, t["id"], t["fields"], len(parsed), v.id, t0, CONSENT)).lastrowid
        for r in parsed:
            try:
                con.execute("""INSERT INTO certs (org_id, run_id, template_id, code, number, name, program, date, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""", (oid, rid, t["id"], _code(con), r["number"], r["name"], r["program"], r["date"], t0))
            except sqlite3.IntegrityError:  # the same number issued meanwhile by another run
                raise ApiError("bad_input", "cert_rows", {"errors": [{"row": r["row"], "field": "number", "why": "issued"}]}) from None
        core.log_action(con, v.id, "cert_run", f"org:{oid}", json.dumps({"run": rid, "template": t["id"], "count": len(parsed), "consent": CONSENT}))
    return {"run": rid, "count": len(parsed)}


# ---------------------------------------------------------------- the team's view and moves

def _cert(r) -> dict:
    return {"id": r["id"], "code": r["code"], "number": r["number"], "name": r["name"], "program": r["program"], "date": r["date"],
            "run": r["run_id"], "revoked": r["revoked_at"] is not None, "at": r["created_at"]}


def desk(con, v: Viewer, oid: int) -> dict:
    """Studio's certificates: the templates, the runs, the latest certificates (the client searches these)."""
    team(con, v, oid)
    counts = {r[0]: r[1] for r in rows(con, "SELECT template_id, COUNT(*) FROM certs WHERE org_id = ? GROUP BY template_id", oid)}
    return {"templates": [_template(t, counts.get(t["id"], 0)) for t in rows(con, f"SELECT {_COLS} FROM cert_templates WHERE org_id = ? ORDER BY id DESC", oid)],
            "runs": [{"id": r["id"], "template": r["template_id"], "count": r["count"], "at": r["at"]}
                     for r in rows(con, "SELECT id, template_id, count, at FROM cert_runs WHERE org_id = ? ORDER BY id DESC LIMIT 100", oid)],
            "certs": [_cert(r) for r in rows(con, "SELECT * FROM certs WHERE org_id = ? ORDER BY id DESC LIMIT 2000", oid)],
            "maxRows": MAX_ROWS, "perDay": CERTS_A_DAY,
            "consent": {"version": CONSENT, "text": texts.CERT_CONSENT}}


def _mine(con, oid: int, cid: int, code: object):
    # A saved Studio item may outlive a restored snapshot's ID sequence.
    c = (one(con, "SELECT * FROM certs WHERE id = ? AND org_id = ? AND code = ?", cid, oid, code)
         if ako._id(cid) and isinstance(code, str) and _CODE.fullmatch(code) else None)
    if not c:
        raise ApiError("not_found")
    return c


def update_cert(con, v: Viewer, oid: int, cid: int, body: dict) -> None:
    """Revoked (its page says so, without the name) or valid again: the undo."""
    team(con, v, oid)
    if not isinstance(body.get("revoked"), bool):
        raise ApiError("bad_input")
    with tx(con):
        c = _mine(con, oid, cid, body.get("code"))
        now = core.now()
        if c["revoked_at"] is not None and c["revoked_at"] <= now - REVOKED_KEEP:
            raise ApiError("not_found")
        scope = f"cert_revoke:{now}" if body["revoked"] else "cert_restore"
        dropped, at = account._certificate_log(con, c["code"], c["revoked_at"], scope)
        if dropped:  # a deletion may have reached the journal before its database transaction committed
            _delete(con, v, c)
            return
        if at == c["revoked_at"]:
            return
        con.execute("UPDATE certs SET revoked_at = ? WHERE id = ?", (at, c["id"]))
        core.log_action(con, v.id, "cert_revoke" if at is not None else "cert_restore", f"org:{oid}", json.dumps({"cert": c["id"]}))


def _delete(con, v: Viewer, c) -> None:
    con.execute("DELETE FROM certs WHERE id = ?", (c["id"],))
    core.log_action(con, v.id, "cert_drop", f"org:{c['org_id']}", json.dumps({"cert": c["id"]}))


def drop_cert(con, v: Viewer, oid: int, cid: int, code: str) -> None:
    """A certificate gone for good (its holder asked, or issued by mistake): its page says there is none."""
    team(con, v, oid)
    with tx(con):
        c = _mine(con, oid, cid, code)
        account._certificate_log(con, c["code"], c["revoked_at"], "cert_drop")
        _delete(con, v, c)


def sweep(con) -> None:
    """Nightly (daily.stats_day): certificates revoked REVOKED_KEEP ago. A ZIP a dropped download left behind lies in
    AKO's folder as `.zip-*`, which ako's own sweep (_orphans) removes after a day."""
    with tx(con):
        con.execute("DELETE FROM certs WHERE revoked_at <= ?", (core.now() - REVOKED_KEEP,))


# ---------------------------------------------------------------- downloads: signed five-minute links

def _bound(what: str, r) -> str:
    return f"f{r['id']}:{r['code']}" if what == "f" else f"z{r['id']}:{r['org_id']}:{r['at']}"


def _sig(key: bytes, bound: str, exp: int, uid: int) -> str:
    return hmac.new(key, f"cert-dl:{bound}:{exp}:{uid}".encode(), hashlib.sha256).hexdigest()[:40]


def link(con, v: Viewer, oid: int, what: str, xid: int, key: bytes, code: str = "") -> dict:
    """A link for a run's ZIP ("z") or one certificate's PDF ("f") of this org (Telegram's downloadFile and a browser tab
    send none of our headers)."""
    team(con, v, oid)
    r = (_mine(con, oid, xid, code) if what == "f"
         else one(con, "SELECT id, org_id, at FROM cert_runs WHERE id = ? AND org_id = ?", xid, oid))
    if not r:
        raise ApiError("not_found")
    if what == "f" and r["revoked_at"] is not None:
        raise ApiError("closed", "cert_revoked")  # never printed again while its page says revoked
    exp = core.now() + LINK_TTL
    core.log_action(con, v.id, "cert_download", f"org:{oid}", json.dumps({what: xid}))
    return {"url": f"/api/certs/{what}/{xid}?e={exp}&u={v.id}&s={_sig(key, _bound(what, r), exp, v.id)}"}


def _check_signature(con, what: str, r, e: str, s: str, key: bytes, uid: int) -> None:
    """The link is ours, and its asker still runs the org's certificates."""
    if not (r and len(e) < 12 and e.isascii() and e.isdigit() and int(e) >= core.now()
            and s.isascii() and hmac.compare_digest(s, _sig(key, _bound(what, r), int(e), uid))):
        raise ApiError("not_found")
    team(con, core.viewer_of(con, uid), r["org_id"])


def _filename(c) -> str:
    """A certificate's file name from its number and name, nothing but word characters, spaces, dots and dashes (never
    a path)."""
    return (re.sub(r"[^\w .-]+", "", f"{c['number']} {c['name']}").strip(" .")[:100] or f"certificate {c['id']}") + ".pdf"


def _values(c, domain: str) -> dict:
    return {"name": c["name"], "program": c["program"], "date": c["date"], "number": c["number"], "link": url_of(domain, c["code"])}


def pdf_of(con, cid: int, domain: str, key: bytes, e: str, s: str, uid: int) -> tuple[bytes, str]:
    """Render only the row whose code authorizes this download."""
    with contextlib.ExitStack() as drawing:
        with tx(con, write=False):
            c = one(con, "SELECT * FROM certs WHERE id = ? AND revoked_at IS NULL", cid)
            _check_signature(con, "f", c, e, s, key, uid)
            drawing.enter_context(_drawing())
            template = one(con, """SELECT r.fields, t.image FROM cert_runs r
                JOIN cert_templates t ON t.id = r.template_id WHERE r.id = ?""", c["run_id"])
        pdf = _pdf(draw(_bg(template["image"]), json.loads(template["fields"]), _values(c, domain)))
    core.log_action(con, None, "cert_download_redeem", f"org:{c['org_id']}", json.dumps({"f": cid}))
    return pdf, _filename(c)


def zip_of(con, rid: int, domain: str, key: bytes, e: str, s: str, uid: int) -> tuple[Path, str]:
    """A run's valid certificates as one ZIP in a temporary file (the caller removes it once sent), a PDF each."""
    with contextlib.ExitStack() as drawing:
        with tx(con, write=False):
            r = one(con, "SELECT * FROM cert_runs WHERE id = ?", rid)
            _check_signature(con, "z", r, e, s, key, uid)
            if not _zip.acquire(blocking=False):
                raise ApiError("rate_limited", "cert_busy")
            drawing.callback(_zip.release)
            template = one(con, "SELECT image FROM cert_templates WHERE id = ?", r["template_id"])
            certificates = rows(con, "SELECT * FROM certs WHERE run_id = ? AND revoked_at IS NULL ORDER BY id", rid)
        bg, fields, names = _bg(template["image"]), json.loads(r["fields"]), set()
        root = ako.root_of(con)  # beside the database, not /tmp (tmpfs, RAM): a send that dies leaves it to ako._orphans
        root.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".zip-certs-", suffix=".zip", dir=root)
        try:
            with os.fdopen(fd, "wb") as fh, zipfile.ZipFile(fh, "w", zipfile.ZIP_STORED) as z:  # JPEG inside: compressed already
                for c in certificates:
                    name = _filename(c)
                    if name in names:
                        name = f"{c['id']} {name}"
                    names.add(name)
                    z.writestr(name, _pdf(draw(bg, fields, _values(c, domain))))
            core.log_action(con, None, "cert_download_redeem", f"org:{r['org_id']}", json.dumps({"z": rid}))
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
    return Path(tmp), f"certificates {rid}.zip"
