"""Applicant document uploads and private downloads for the admissions team."""
from __future__ import annotations

import hashlib
import hmac
import io
import re
import secrets
import shutil
import tempfile
import zipfile
from pathlib import Path
from PIL import Image
from .. import media, pdfpages
from ..db import tx
from . import core
from .core import ApiError, Viewer, one, rows
from . import ako


def _base(name: str | None, aid: int) -> str:
    """A download's name from the applicant's: letters, digits, spaces, dots and dashes."""
    return re.sub(r"[^\w .-]+", "", name or "").strip()[:60] or f"applicant {aid}"


def _picture(data: bytes) -> tuple[bytes, str]:
    """A document as kept: a photo upright as a JPEG (no other bytes of the upload survive), or a PDF that opens."""
    if data[:5] == b"%PDF-":  # rebuilt from its pages' pictures (a child with limits): no script, action or attachment survives
        if not ako._pdf.acquire(blocking=False):
            raise ApiError("rate_limited", "ako_busy")  # the page tries again in a moment
        try:
            with tempfile.TemporaryDirectory(prefix="ako-pdf-") as out:
                try:
                    pages = pdfpages.run(data, Path(out), ako.PDF_PAGES, ako.PDF_SIDE, 20, 1 << 30)
                except ValueError as exc:
                    raise ApiError("bad_input", "too_many_pages" if str(exc) == "too_many_pages" else "bad_file") from None
                ims = [Image.open(p).convert("RGB") for p in pages]
                if not ims:
                    raise ApiError("bad_input", "bad_file")
                buf = io.BytesIO()
                ims[0].save(buf, "PDF", save_all=True, append_images=ims[1:], resolution=150)
        finally:
            ako._pdf.release()
        return buf.getvalue(), "application/pdf"
    try:
        im = media.decode(data)
    except media.BadImage:
        raise ApiError("bad_input", "bad_file") from None
    im.thumbnail((ako.SIDE, ako.SIDE), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    im.save(out, "JPEG", quality=86, optimize=True)
    return out.getvalue(), "image/jpeg"


def _room(con, a, who: str, trying: bool) -> None:
    """Room for one more page: the package's files; with trying, the tries today of this link (since it was made: an id
    used again starts afresh) and of this address; and the bytes kept today from this address and for the org."""
    t = core.now() - 86400
    if one(con, "SELECT COUNT(*) FROM ako_files WHERE app_id = ?", a["id"])[0] >= ako.MAX_FILES:
        raise ApiError("rate_limited", "ako_files")
    if trying and (one(con, "SELECT COUNT(*) FROM ako_uploads WHERE app_id = ? AND at > ? AND at >= ?", a["id"], t, a["created_at"])[0] >= ako.UPLOADS_A_DAY
                   or one(con, "SELECT COUNT(*) FROM ako_uploads WHERE ip = ? AND at > ?", who, t)[0] >= ako.ADDR_UPLOADS_A_DAY):
        raise ApiError("rate_limited", "ako_uploads")
    if one(con, "SELECT COALESCE(SUM(bytes), 0) FROM ako_uploads WHERE ip = ? AND at > ?", who, t)[0] >= ako.ADDR_BYTES_A_DAY \
            or one(con, "SELECT COALESCE(SUM(bytes), 0) FROM ako_uploads WHERE org_id = ? AND at > ?", a["org_id"], t)[0] >= ako.ORG_BYTES_A_DAY:
        raise ApiError("rate_limited", "ako_uploads")
    if shutil.disk_usage(ako.root_of(con).parent).free < ako.DISK_FREE:
        core.log.error("admissions: uploads refused, the disk is nearly full")
        raise ApiError("rate_limited", "ako_uploads")


def _may(con, token: str, doc: str):
    if doc not in ako.DOCS:
        raise ApiError("bad_input", "doc")
    a = ako._app(con, token)
    if a["consent"] != ako.CONSENT:
        raise ApiError("forbidden", "ako_consent")
    return ako._editable(a)


def may_add(con, token: str, doc: str, who: str) -> int:
    """Before an upload's body is read: the link, its document, the notice agreed to, room for one more page; then the
    try is counted (its row, bytes 0 until a page is kept). Returns the try's id for add_file."""
    with tx(con):
        a = _may(con, token, doc)
        _room(con, a, who, trying=True)
        return con.execute("INSERT INTO ako_uploads (org_id, app_id, ip, at) VALUES (?, ?, ?, ?)",
                           (a["org_id"], a["id"], who, core.now())).lastrowid


def add_file(con, token: str, doc: str, data: bytes, who: str, tried: int) -> dict:
    """One page or file of a document, its try counted by may_add. The page is converted before the write lock; a
    refused write leaves no file."""
    _may(con, token, doc)
    body, mime = _picture(data)
    root = ako.root_of(con)
    name = secrets.token_hex(16)
    rel = f"{name[:2]}/{name}.{'pdf' if mime == 'application/pdf' else 'jpg'}"
    (root / name[:2]).mkdir(parents=True, exist_ok=True)
    (root / rel).write_bytes(body)
    try:
        with tx(con):
            a = ako._editable(ako._app(con, token))
            _room(con, a, who, trying=False)
            fid = con.execute("INSERT INTO ako_files (app_id, doc, path, mime, bytes, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                              (a["id"], doc, rel, mime, len(body), core.now())).lastrowid
            con.execute("UPDATE ako_uploads SET bytes = ? WHERE id = ? AND app_id = ?", (len(body), tried, a["id"]))
            con.execute("UPDATE ako_apps SET updated_at = ? WHERE id = ?", (core.now(), a["id"]))
    except BaseException:
        ako._unlink(root, [rel])
        raise
    return {"id": fid, "doc": doc, "mime": mime, "bytes": len(body), "at": core.now()}


def drop_file(con, token: str, fid: int) -> None:
    """A page taken back (a blurry photo): the applicant replaces, never reads."""
    with tx(con):
        a = ako._editable(ako._app(con, token))
        f = ako._found(one(con, "SELECT path, created_at FROM ako_files WHERE id = ? AND app_id = ?", ako._id(fid), a["id"]))
        if a["sent_at"] is not None and f["created_at"] <= a["sent_at"]:
            raise ApiError("closed", "ako_sent")  # what was sent stays for the team; a page added since may be replaced
        con.execute("DELETE FROM ako_files WHERE id = ?", (fid,))
        con.execute("UPDATE ako_apps SET updated_at = ? WHERE id = ?", (core.now(), a["id"]))
    ako._unlink(ako.root_of(con), [f["path"]])


def _sig(key: bytes, what: str, exp: int, uid: int) -> str:
    return hmac.new(key, f"ako-dl:{what}:{exp}:{uid}".encode(), hashlib.sha256).hexdigest()[:40]


def _bound(con, what: str, xid: int) -> str | None:
    """What a link names besides the id: the file's own path, the package's birth (an id reused later is another thing)."""
    r = one(con, "SELECT path FROM ako_files WHERE id = ?", xid) if what == "f" else one(con, "SELECT created_at FROM ako_apps WHERE id = ?", xid)
    return f"{what}{xid}:{r[0]}" if r else None


def link(con, v: Viewer, oid: int, what: str, xid: int, key: bytes) -> dict:
    """A download link for one file ("f") or a whole package ("z") of this org: signed, five minutes, no session in it
    (Telegram's webview and a browser tab can't send our headers on a download); it opens only while its asker may still
    read them (signed)."""
    ako._team(con, v, oid)
    ako._found(one(con, "SELECT 1 FROM ako_files f JOIN ako_apps a ON a.id = f.app_id WHERE f.id = ? AND a.org_id = ?", xid, oid) if what == "f"
           else one(con, "SELECT 1 FROM ako_apps WHERE id = ? AND org_id = ?", xid, oid))
    exp = core.now() + ako.LINK_TTL
    core.log_action(con, v.id, "ako_download", f"ako:{what}{xid}")
    return {"url": f"/api/ako/{what}/{xid}?e={exp}&u={v.id}&s={_sig(key, _bound(con, what, xid), exp, v.id)}"}


def signed(con, what: str, xid: int, e: object, s: object, key: bytes, uid: int) -> None:
    b = _bound(con, what, xid)
    if not (b and isinstance(e, str) and e.isascii() and e.isdigit() and len(e) < 12 and isinstance(s, str) and s.isascii()
            and hmac.compare_digest(s, _sig(key, b, int(e), uid)) and int(e) >= core.now()):
        raise ApiError("not_found")
    org = one(con, "SELECT a.org_id FROM ako_files f JOIN ako_apps a ON a.id = f.app_id WHERE f.id = ?" if what == "f"
              else "SELECT org_id FROM ako_apps WHERE id = ?", xid)
    ako._team(con, core.viewer_of(con, uid), org[0])


def file_for(con, fid: int) -> tuple[Path, str, str]:
    """A document's file (its link checked by signed()), as an attachment: (path, media type, download name)."""
    f = ako._found(one(con, "SELECT f.*, a.org_id, a.name, a.id AS aid FROM ako_files f JOIN ako_apps a ON a.id = f.app_id WHERE f.id = ?", fid))
    n = one(con, "SELECT COUNT(*) FROM ako_files WHERE app_id = ? AND doc = ? AND id <= ?", f["aid"], f["doc"], fid)[0]
    return ako.root_of(con) / f["path"], f["mime"], f"{_base(f['name'], f['aid'])} - {f['doc']}-{n}.{'pdf' if f['mime'] == 'application/pdf' else 'jpg'}"


def zip_of(con, aid: int) -> tuple[Path, str]:
    """The whole package (its link checked by signed()) as one ZIP in a temporary file (the caller removes it once
    sent: a full package is a few hundred MB, never in memory), each file named by its document and page."""
    a = ako._found(one(con, "SELECT name FROM ako_apps WHERE id = ?", aid))
    root, seen = ako.root_of(con), {}
    root.mkdir(parents=True, exist_ok=True)
    if not ako._zip.acquire(blocking=False):
        raise ApiError("rate_limited", "ako_busy")
    try:
        fd, tmp = tempfile.mkstemp(prefix=".zip-", dir=root)
        out = Path(tmp)
        try:
            with open(fd, "wb") as fh, zipfile.ZipFile(fh, "w", zipfile.ZIP_STORED) as z:  # JPEGs and PDFs are compressed already
                for f in rows(con, "SELECT doc, path, mime FROM ako_files WHERE app_id = ? ORDER BY doc, id", aid):
                    seen[f["doc"]] = seen.get(f["doc"], 0) + 1
                    try:
                        z.write(root / f["path"], f"{f['doc']}-{seen[f['doc']]}.{'pdf' if f['mime'] == 'application/pdf' else 'jpg'}")
                    except FileNotFoundError:
                        continue
        except BaseException:  # the disk filled: no half of it left there
            out.unlink(missing_ok=True)
            raise
    finally:
        ako._zip.release()
    return out, f"{_base(a['name'], aid)}.zip"
