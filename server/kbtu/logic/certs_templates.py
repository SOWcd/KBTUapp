"""A certificate's template (logic/certs.py): a PDF's first page or a picture as the background, and the fields placed
on it; with the check of who runs an org's certificates."""
from __future__ import annotations

import io
import json
import re
import tempfile
import threading
from pathlib import Path

from PIL import Image

from .. import media, pdfpages
from ..db import tx
from . import ako, core
from .core import ApiError, Viewer, one

TEMPLATE_BYTES = 10 * 1024 * 1024
SIDE = 2480                 # a template's background, its long side: ~210 dpi on A4, sharp in print, and a run's
                            # ZIP of 300 drawn well inside Cloudflare's 100 s
MAX_TEMPLATES = 30
FIELDS = ("name", "program", "date", "number", "link", "qr")
_COLOR = re.compile(r"#[0-9a-fA-F]{6}")
_page = threading.BoundedSemaphore(1)  # a template PDF's first page: its own child, so applicants' uploads keep ako._pdf


def team(con, v: Viewer, oid: int) -> None:
    """The org's head and up (checked before an upload's body is read, and again by each step)."""
    if ako._access(con, v, oid) != "manage":
        raise ApiError("forbidden")


_COLS = "id, org_id, name, w, h, fields, created_at"  # all but the image


def _template(r, n: int = 0) -> dict:
    return {"id": r["id"], "name": r["name"], "w": r["w"], "h": r["h"], "fields": json.loads(r["fields"]), "certs": n,
            "createdAt": r["created_at"]}


def _of(con, oid: int, tid: object, cols: str = _COLS):
    t = one(con, f"SELECT {cols} FROM cert_templates WHERE id = ? AND org_id = ?", ako._id(tid), oid) if ako._id(tid) else None
    if not t:
        raise ApiError("not_found")
    return t


def _background(data: bytes) -> Image.Image:
    """The template's look as a picture: a PDF's first page (drawn in pdfpages' child, one at a time),
    or an image upright."""
    if data[:5] == b"%PDF-":
        if not _page.acquire(blocking=False):
            raise ApiError("rate_limited", "ako_busy")
        try:
            with tempfile.TemporaryDirectory(prefix="cert-pdf-") as out:
                try:
                    page = pdfpages.run(data, Path(out), 1, SIDE, 20, 1 << 30, cut=True)[0]
                except ValueError:
                    raise ApiError("bad_input", "bad_file") from None
                with Image.open(page) as im:
                    return im.convert("RGB")
        finally:
            _page.release()
    try:
        im = media.decode(data)
    except media.BadImage:
        raise ApiError("bad_input", "bad_file") from None
    im.thumbnail((SIDE, SIDE), Image.Resampling.LANCZOS)
    return im.convert("RGB")


def add_template(con, v: Viewer, oid: int, name: object, data: bytes) -> dict:
    team(con, v, oid)
    im = _background(data)
    if min(im.size) < 300:
        raise ApiError("bad_input", "too_small")
    out = io.BytesIO()
    im.save(out, "JPEG", quality=88, optimize=True)
    with tx(con):
        if one(con, "SELECT COUNT(*) FROM cert_templates WHERE org_id = ?", oid)[0] >= MAX_TEMPLATES:
            raise ApiError("rate_limited", "cert_templates")
        tid = con.execute("""INSERT INTO cert_templates (org_id, name, image, w, h, created_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)""", (oid, ako._line(name, 80) or "Certificate", out.getvalue(), im.width, im.height,
                                              v.id, core.now())).lastrowid
        core.log_action(con, v.id, "cert_template", f"org:{oid}", json.dumps({"template": tid}))
    return _template(_of(con, oid, tid))


def _fields(x: object) -> list[dict]:
    """A layout: [{key, x, y, size, align?, color?, bold?, width?}] as fractions of the page: x, y the anchor; size the
    text's height, or the QR's side, as a share of the page's height; width the most a line may take (a longer one
    shrinks to fit)."""
    num = lambda f, lo, hi: isinstance(f, (int, float)) and not isinstance(f, bool) and lo <= f <= hi  # noqa: E731
    if not isinstance(x, list) or len(x) > 12:
        raise ApiError("bad_input", "fields")
    out = []
    for f in x:
        if not isinstance(f, dict) or f.get("key") not in FIELDS or not num(f.get("x"), 0, 1) or not num(f.get("y"), 0, 1) \
                or not num(f.get("size"), 0.005, 0.5) or f.get("align", "center") not in ("left", "center", "right") \
                or not isinstance(f.get("color", "#000000"), str) or not _COLOR.fullmatch(f.get("color", "#000000")) \
                or not isinstance(f.get("bold", False), bool) or not num(f.get("width", 1), 0.02, 1):
            raise ApiError("bad_input", "fields")
        out.append({"key": f["key"], "x": f["x"], "y": f["y"], "size": f["size"], "align": f.get("align", "center"),
                    "color": f.get("color", "#000000"), "bold": f.get("bold", False), "width": f.get("width", 1)})
    return out


def _count(con, tid: int) -> int:
    return one(con, "SELECT COUNT(*) FROM certs WHERE template_id = ?", tid)[0]


def update_template(con, v: Viewer, oid: int, tid: int, body: dict) -> dict:
    """A template's name or field layout. Certificates already issued keep their run's layout."""
    team(con, v, oid)
    with tx(con):
        _of(con, oid, tid)
        if "name" in body:
            con.execute("UPDATE cert_templates SET name = ? WHERE id = ?", (ako._line(body["name"], 80) or "Certificate", tid))
        if "fields" in body:
            con.execute("UPDATE cert_templates SET fields = ? WHERE id = ?", (json.dumps(_fields(body["fields"])), tid))
        core.log_action(con, v.id, "cert_template_edit", f"org:{oid}", json.dumps({"template": tid}))
    return _template(_of(con, oid, tid), _count(con, tid))


def drop_template(con, v: Viewer, oid: int, tid: int) -> None:
    """A template no certificate is drawn from: gone."""
    team(con, v, oid)
    with tx(con):
        _of(con, oid, tid)
        if one(con, "SELECT 1 FROM cert_runs WHERE template_id = ? LIMIT 1", tid):
            raise ApiError("conflict", "cert_template_used")
        con.execute("DELETE FROM cert_templates WHERE id = ?", (tid,))
        core.log_action(con, v.id, "cert_template_drop", f"org:{oid}", json.dumps({"template": tid}))
