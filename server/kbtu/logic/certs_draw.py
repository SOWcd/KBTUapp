"""A certificate drawn (logic/certs.py): each field's value and the verify link's QR on the template's background, as a
picture or a PDF, and the preview with made-up values."""
from __future__ import annotations

import contextlib
import io
import json
import threading
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .core import ApiError, Viewer
from .certs_templates import _of, team

_FONTS = {False: ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/TTF/DejaVuSans.ttf",
                  "/usr/share/fonts/noto/NotoSans-Regular.ttf"),
          True: ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
                 "/usr/share/fonts/noto/NotoSans-Bold.ttf")}
# ponytail: one system font (the Dockerfile's fonts-dejavu-core: Latin, Cyrillic, Kazakh); the upgrade is an OFL font
# the designer picks, kept in the repository, or the template's own font uploaded beside it
_draw = threading.BoundedSemaphore(2)  # one PDF or preview is ~50 MB in flight: two at a time, the rest refused


def url_of(domain: str, code: str) -> str:
    return f"https://{domain}/c/{code}"


def _font(bold: bool, px: int) -> ImageFont.FreeTypeFont:
    for p in _FONTS[bold]:
        if Path(p).is_file():
            return ImageFont.truetype(p, px)
    raise RuntimeError("no font for certificates: install fonts-dejavu-core")


def _qr(d: ImageDraw.ImageDraw, text: str, x: int, y: int, side: int, align: str, color: str) -> None:
    import segno  # only where a certificate is drawn
    m = segno.make_qr(text, error="m").matrix
    n = len(m) + 4  # a light quiet zone of two modules, whatever the background
    unit = max(1, side // n)
    side = unit * n
    left, top = x - (side // 2 if align == "center" else side if align == "right" else 0), y - side // 2
    d.rectangle((left, top, left + side - 1, top + side - 1), fill="#ffffff")
    for r, line in enumerate(m):
        for c, dark in enumerate(line):
            if dark:
                d.rectangle((left + (c + 2) * unit, top + (r + 2) * unit, left + (c + 3) * unit - 1, top + (r + 3) * unit - 1), fill=color)


def draw(background: Image.Image, fields: list[dict], values: dict) -> Image.Image:
    """One certificate: the background with each field's value on it."""
    im = background.copy()
    d = ImageDraw.Draw(im)
    w, h = im.size
    for f in fields:
        x, y = round(f["x"] * w), round(f["y"] * h)
        if f["key"] == "qr":
            _qr(d, values["link"], x, y, round(f["size"] * h), f["align"], f["color"])
            continue
        text = values.get(f["key"]) or ""
        if not text:
            continue
        px = max(8, round(f["size"] * h))
        font = _font(f["bold"], px)
        while px > 8 and d.textlength(text, font=font) > f["width"] * w:
            px = max(8, int(px * 0.92))
            font = _font(f["bold"], px)
        d.text((x, y), text, font=font, fill=f["color"], anchor={"left": "lm", "center": "mm", "right": "rm"}[f["align"]])
    return im


def _pdf(im: Image.Image) -> bytes:
    out = io.BytesIO()
    im.save(out, "PDF", resolution=round(max(im.size) / 11.69), quality=86)  # the long side as A4's 11.69 inches
    return out.getvalue()


def _bg(blob: bytes) -> Image.Image:
    with Image.open(io.BytesIO(blob)) as im:
        return im.convert("RGB")


SAMPLE = {"name": "Aigerim Nurlanovna Seitkali", "program": "Executive MBA: Business Administration for Executives",
          "date": "28.11.2026", "number": "AKO-2026-0001"}


@contextlib.contextmanager
def _drawing():
    if not _draw.acquire(blocking=False):
        raise ApiError("rate_limited", "cert_busy")  # the app tries again in a moment
    try:
        yield
    finally:
        _draw.release()


def preview(con, v: Viewer, oid: int, tid: int, domain: str) -> bytes:
    """The template with made-up values as a JPEG: what its certificates will look like (the server's font, not the
    browser's)."""
    team(con, v, oid)
    t = _of(con, oid, tid, "image, fields")
    with _drawing():
        im = draw(_bg(t["image"]), json.loads(t["fields"]), {**SAMPLE, "link": url_of(domain, "ABCDEFGHJK")})
        im.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        im.save(out, "JPEG", quality=82)
        return out.getvalue()
