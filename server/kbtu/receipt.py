"""Kaspi receipts: whatever a student sends (Kaspi's PDF, a screenshot) becomes one picture, and what the
receipt says is read off that picture. Kaspi's iPhone PDF has no text in it (iOS draws the glyphs; checked on the
owner's receipts), so everything goes through OCR: Tesseract with the rus and kaz "fast" models (Debian's
tesseract-ocr-rus/-kaz), about half a second a receipt. Fields are found by their shape, not by the labels next to
them, since Kaspi may speak Kazakh. Nothing read here rejects a receipt: it only raises flags for the organizer."""
from __future__ import annotations

import difflib
import hashlib
import io
import logging
import os
import re
import subprocess
import tempfile
import threading
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PIL import Image, ImageOps, ImageStat

from . import media, pdfpages, receipt_heif

log = logging.getLogger("kbtu.receipt")

ASTANA = timezone(timedelta(hours=5))   # Kaspi prints "date and time in Astana"
SIDE = 3000                             # a PDF page is rendered at ~290 dpi, at most this many pixels long
MAX_UPLOAD_BYTES = 30 * 1024 * 1024     # a phone's original when the webview cannot shrink it (PaySheet)
RENDER_SECONDS = 10                     # wall time and CPU for a PDF or HEIF child
RENDER_MEMORY = 1 << 30                 # its address space
DONATION_DIR = "donations"
_ocr = threading.BoundedSemaphore(2)    # ponytail: two OCRs at a time; a rush of receipts waits its turn (~0.5 s each)


def picture(data: bytes, tmp: Path) -> Image.Image:
    """The upload as one upright RGB picture. The PDF or HEIF renderer runs in a child process with hard limits."""
    if receipt_heif.matches(data):
        try:
            return media.decode(receipt_heif.render(data, SIDE, RENDER_SECONDS, RENDER_MEMORY, media.MAX_PIXELS))
        except ValueError:
            raise media.BadImage("not_heif") from None
    if not data.startswith(b"%PDF-"):
        return media.decode(data)
    with tempfile.TemporaryDirectory(dir=tmp, prefix=".pdf-") as out:
        try:
            page = pdfpages.run(data, Path(out), 1, SIDE, RENDER_SECONDS, RENDER_MEMORY, cut=True)[0]
        except ValueError as exc:
            raise media.BadImage(str(exc)) from None
        return media.decode(page.read_bytes())  # the child's PNG through the photos' own checks


def ready() -> str:
    """For the start-up log: whether OCR can run here (the image installs tesseract with the rus and kaz models)."""
    try:
        langs = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True, timeout=10).stdout.split()
    except (OSError, subprocess.TimeoutExpired):
        return "no tesseract"
    return "rus+kaz" if {"rus", "kaz"} <= set(langs) else "no rus/kaz models"


class NotReceipt(Exception):
    """OCR ran and found neither a sum nor a receipt number: not a Kaspi receipt (people sent selfies)."""


def take(data: bytes, root: Path, donation_key: bytes | None = None) -> tuple[dict, dict | None]:
    """Read and store the receipt privately. Donations keep partial readings for review and use independent files."""
    im = picture(data, root.parent)
    got = read(im)
    if donation_key is None and got is not None and not got.get("amount") and not got.get("no"):
        raise NotReceipt
    # Each upload owns its files: delayed cleanup can never unlink another upload of the same bytes.
    if donation_key is None:
        saved = media.store(im, os.urandom(32), root)
        return {**saved, "sha256": hashlib.sha256(data).hexdigest()}, got
    saved = media.store(im, donation_key, root / DONATION_DIR)
    saved["path"] = f"{DONATION_DIR}/{saved['path']}"
    saved["sha256"] = hashlib.sha256(data).hexdigest()  # match reuploads even though each file has its own path
    return saved, got


def read(im: Image.Image) -> dict | None:
    """The receipt's fields, {} when nothing could be read, None when OCR could not run.
    Page segmentation 3 (automatic): of 26 variants (3 real receipts as PDF, phone screenshot and 727 px, JPEG q70,
    dark; a made-up one at 5 sizes) it read every field of 25, mode 4 of 23 (it dropped the big sum at some sizes),
    mode 6 missed the sum outright. Without the sum or the number (the two checks that matter), one more pass at 2/3
    of the size fills what's missing (Tesseract reads a line at one scale it drops at another)."""
    g = ImageOps.grayscale(im)
    if max(g.size) > SIDE:
        g.thumbnail((SIDE, SIDE), Image.Resampling.LANCZOS)
    if ImageStat.Stat(g).mean[0] < 128:  # a dark-mode screenshot: light text on black
        g = ImageOps.invert(g)
    got = _ocr_pass(g)
    if got is not None and not ("amount" in got and "no" in got):
        again = _ocr_pass(g.resize((g.width * 2 // 3, g.height * 2 // 3), Image.Resampling.LANCZOS)) or {}
        again.pop("bank", None)  # a dropped heading can make the destination look like the issuer
        got = {**again, **got}
    return got


def _ocr_pass(g: Image.Image) -> dict | None:
    # grey labels and the big green sum go black, the pale green band white (75 %: what worked on real receipts)
    png = io.BytesIO()
    g.point(lambda p: 255 if p > 191 else 0).save(png, "PNG")
    try:
        with _ocr:
            out = subprocess.run(["tesseract", "stdin", "stdout", "-l", "rus+kaz", "--psm", "3"], input=png.getvalue(),
                                 capture_output=True, timeout=30, env={**os.environ, "OMP_THREAD_LIMIT": "1"})
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.warning("ocr: %s", type(exc).__name__)
        return None
    if out.returncode:
        log.warning("ocr: exit %d", out.returncode)
        return None
    return parse(out.stdout.decode("utf-8", "replace"))


# "4 680 <tenge sign>", often read as "4680" and a Latin T or a Cyrillic capital te (U+0422) or small te (U+0442)
AMOUNT = re.compile(r"([-+\u2212\u2013]?)\s*(\d{1,3}(?:[ \u00a0\u202f]?\d{3}){0,5})(?:[.,]\d{2})?\s*[\u20b8T\u0422\u0442]")
WHEN = re.compile(r"(\d{2})[.,](\d{2})[.,](\d{4})\D{0,3}(\d{1,2})[:.](\d{2})")
NAME = re.compile(r"[^\W\d_]{2,}(?:-[^\W\d_]+)?\s+[^\W\d_]\.\s?(?:[^\W\d_]\.)?$")       # "Surname I.O." at a line's end
TO = re.compile(r"[^\W\d_]{2,}(?:-[^\W\d_]+)?\s+[^\W\d_]\.?")                          # the recipient's line: "Name S."


def parse(text: str) -> dict:
    """Fields by shape: the first "<number> ₸" line alone is the sum (the commission's line has a label), the first
    line that is only "Name S." the recipient, the first long digit run (and the digits-only line under it: Kaspi
    wraps the 18 digits) the receipt number, dd.mm.yyyy hh:mm the time, "Surname I.O." ending a line the sender."""
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    out: dict = {}
    # Only an issuer heading: another bank may name Kaspi as the destination further down.
    heading = next((x for x in lines if any(c.isalpha() for c in x)), "")
    if re.fullmatch(r"kaspi\s*(?:\.\s*kz|bank)", heading, re.I):
        out["bank"] = "kaspi"
    if m := next((m for x in lines if (m := AMOUNT.fullmatch(x)) and int(re.sub(r"\D", "", m[2])) > 0), None):
        out["amount"] = int(re.sub(r"\D", "", m[2]))
        if m[1]:
            out["signed"] = True  # a payment's receipt prints the sum bare; "+"/"-" is a history line or money coming back
    rec = next((i for i, x in enumerate(lines) if TO.fullmatch(x)), -1)
    if rec >= 0:
        out["recipient"] = lines[rec]
    for i, x in enumerate(lines):
        if m := re.search(r"\d{10,}", x):
            no = m[0] + (lines[i + 1] if i + 1 < len(lines) and re.fullmatch(r"\d{1,10}", lines[i + 1]) else "")
            if 15 <= len(no) <= 20:
                out["no"] = no
                break
    if m := WHEN.search(text):
        d, mo, y, h, mi = map(int, m.groups())
        try:
            out["paid_at"] = int(datetime(y, mo, d, h, mi, tzinfo=ASTANA).timestamp())
        except ValueError:
            pass
    for i, x in enumerate(lines):
        if i != rec and (m := NAME.search(x)):
            out["sender"] = m[0]
    return out


# Tesseract reads a Latin name with Russian shapes ("Arman A." comes out in Cyrillic letters: r, m and n as the
# italic ghe, te and pe), and an organizer may type the recipient in either alphabet: names are compared through both
# mappings. Cyrillic letters go by their Unicode names here (the repo's text is English).
_LOOK = str.maketrans({lat: unicodedata.lookup("CYRILLIC " + name) for lat, name in {
    "a": "SMALL LETTER A", "b": "SMALL LETTER SOFT SIGN", "c": "SMALL LETTER ES", "e": "SMALL LETTER IE", "h": "SMALL LETTER SHHA",
    "i": "SMALL LETTER BYELORUSSIAN-UKRAINIAN I", "k": "SMALL LETTER KA", "m": "SMALL LETTER TE", "n": "SMALL LETTER PE",
    "o": "SMALL LETTER O", "p": "SMALL LETTER ER", "r": "SMALL LETTER GHE", "u": "SMALL LETTER I", "x": "SMALL LETTER HA",
    "y": "SMALL LETTER U", "A": "CAPITAL LETTER A", "B": "CAPITAL LETTER VE", "C": "CAPITAL LETTER ES", "E": "CAPITAL LETTER IE",
    "H": "CAPITAL LETTER EN", "I": "CAPITAL LETTER BYELORUSSIAN-UKRAINIAN I", "K": "CAPITAL LETTER KA", "M": "CAPITAL LETTER EM",
    "O": "CAPITAL LETTER O", "P": "CAPITAL LETTER ER", "T": "CAPITAL LETTER TE", "X": "CAPITAL LETTER HA", "Y": "CAPITAL LETTER U"}.items()})
# Russian and Kazakh letters in Latin, as Kazakhstan's passports spell names
_LAT = {unicodedata.lookup("CYRILLIC SMALL LETTER " + name): lat for name, lat in {
    "A": "a", "SCHWA": "a", "BE": "b", "VE": "v", "GHE": "g", "GHE WITH STROKE": "g", "DE": "d", "IE": "e", "IO": "e", "ZHE": "zh",
    "ZE": "z", "I": "i", "SHORT I": "i", "BYELORUSSIAN-UKRAINIAN I": "i", "KA": "k", "KA WITH DESCENDER": "k", "EL": "l", "EM": "m",
    "EN": "n", "EN WITH DESCENDER": "n", "O": "o", "BARRED O": "o", "PE": "p", "ER": "r", "ES": "s", "TE": "t", "U": "u",
    "STRAIGHT U": "u", "STRAIGHT U WITH STROKE": "u", "EF": "f", "HA": "kh", "SHHA": "h", "TSE": "ts", "CHE": "ch", "SHA": "sh",
    "SHCHA": "sh", "HARD SIGN": "", "YERU": "y", "SOFT SIGN": "", "E": "e", "YU": "iu", "YA": "ia"}.items()}


def _letters(s: str) -> str:
    return "".join(c for c in s.lower() if c.isalpha())


def same_person(printed: str, expected: str, strict: bool = False) -> bool:
    """Whether the name read off the receipt is the one the organizer set ("Name S." as Kaspi prints it): the
    initial must match, the name may differ by a letter or two (OCR). Typed without the initial (a first name alone;
    the owner's own event), the first names are compared. `strict` (the app's own check, seats._receipt_clean): the
    same letters exactly, through the alphabets ("Arlan A." is a mismatch there, only not worth a warning)."""
    lone = len(expected.split()) == 1
    if lone:
        printed = (printed.split() or [""])[0]
    lat = lambda s: "".join(_LAT.get(c, c) for c in s.lower())  # noqa: E731
    pairs = [(printed, expected), (printed, expected.translate(_LOOK)), (printed, lat(expected).translate(_LOOK)), (lat(printed), lat(expected))]
    for a, b in ((_letters(a), _letters(b)) for a, b in pairs):
        if strict and a and a == b:
            return True
        if not strict and a and b and (lone or a[-1] == b[-1]) and difflib.SequenceMatcher(None, *((a, b) if lone else (a[:-1], b[:-1]))).ratio() >= 0.75:
            return True
    return False
