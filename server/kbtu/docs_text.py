"""The university's documents (kbtu/docs.py): their text out of the files (PDF pages, scans through tesseract, a
curriculum's tables, .docx headings), their names and years as sources, and the text in chunks."""
from __future__ import annotations

import os
import re
import subprocess
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np

CHUNK, OVERLAP = 900, 150      # characters: a chunk holds a rule with its context; four of them fit the prompt

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_HEAD = re.compile(r"^(?:[Hh]eading ?|[Tt]itle)?[1-3]$|^[Tt]itle$")  # Word's heading styles ("1"-"3" in a Russian Word)


# ------------------------------------------------------------ text out of the files

def _runs(d: np.ndarray) -> np.ndarray:
    """Along each row: how long the run of True ending at each pixel is."""
    pos = np.arange(1, d.shape[1] + 1)
    return pos - np.maximum.accumulate(np.where(d, 0, pos), axis=1)


def _ruled_off(a: np.ndarray) -> np.ndarray:
    """A scanned table without its ruling (tesseract reads the cells' lines as letters and loses the rows): dark runs
    longer than an eighth of an inch across or down whitened, a pixel around them too."""
    d, m = a < 200, np.zeros(a.shape, bool)
    for t, back in ((d, lambda x: x), (d.T, lambda x: x.T)):
        m |= back(_runs(t) + _runs(t[:, ::-1])[:, ::-1] > 300 // 8)
    m[1:] |= m[:-1].copy()
    m[:, 1:] |= m[:, :-1].copy()
    return np.where(m, 255, a).astype(np.uint8)


def _ocr(page, *conf: str) -> str:
    """A scanned page (no text layer) through tesseract, as receipt.py reads receipts; no tesseract: nothing. With
    tesseract's "tsv": its words with their boxes, a table's ruling taken off first."""
    im = page.render(scale=300 / 72).to_pil().convert("L")
    if conf:
        from PIL import Image
        im = Image.fromarray(_ruled_off(np.asarray(im)))
    import io
    png = io.BytesIO()
    im.save(png, "PNG")
    try:
        r = subprocess.run(["tesseract", "stdin", "stdout", "-l", os.environ.get("DOCS_OCR", "rus+kaz+eng"), "--psm", "3", *conf],
                           input=png.getvalue(), capture_output=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return r.stdout.decode("utf-8", "replace")


def garbled(text: str) -> bool:
    """A text layer that's an old OCR's guess (Cyrillic read as Latin: "PFouoaucqL", "o6n0cru"): read it again."""
    ws = re.findall(r"[^\W_]{3,}", text)
    odd = sum(1 for w in ws if re.search(r"[a-z][A-Z]|[A-Za-z]\d+[a-z]|\d[a-z]", w) or re.search("[A-Za-z]", w) and re.search("[\u0400-\u04ff]", w))
    return len(ws) >= 10 and odd > 0.25 * len(ws)


def _cells(page, scan: bool) -> list[tuple]:
    """A page's text as (left, bottom, right, top, text) pieces in points: the text layer's runs (a table's cells), or a
    scan's words through tesseract glued along their line while closer than a letter's height (a cell's words)."""
    out = []
    if not scan:
        tp = page.get_textpage()
        for r in (tp.get_rect(i) for i in range(tp.count_rects())):
            s = " ".join(tp.get_text_bounded(*r).split())
            if out and min(r[3], out[-1][3]) - max(r[1], out[-1][1]) > 1 and -1 < r[0] - out[-1][2] < 1:  # a letter in another font (Kazakh's)
                p = out[-1]
                out[-1] = (p[0], min(p[1], r[1]), r[2], max(p[3], r[3]), p[4] + s)
            elif s:
                out.append((*r, s))
        return out
    k, h, line = 300 / 72, page.get_size()[1], None
    for row in _ocr(page, "tsv").splitlines()[1:]:
        f = row.split("\t")
        if len(f) < 12 or not f[11].strip():
            continue
        x, y, w, hh = (int(v) / k for v in f[6:10])
        cell = (x, h - y - hh, x + w, h - y, f[11].strip())
        if line == f[1:5] and out and x - out[-1][2] < hh:
            p = out[-1]
            out[-1] = (p[0], min(p[1], cell[1]), cell[2], max(p[3], cell[3]), f"{p[4]} {cell[4]}")
        else:
            out.append(cell)
        line = f[1:5]
    return out


# a curriculum (RUP): two tables side by side, odd semesters on the left, even on the right, each semester's rows ending
# in its total. Its rows start with a component (ru, kk, en: required, university's, elective)
_COMP = {"\u041e\u041a", "\u0412\u041a", "\u041a\u0412", "\u041c\u041a", "\u0416\u041a", "\u0422\u041a", "RC", "UC", "EC"}
_TOTAL = re.compile("^(?:\u0412\u0441\u0435\u0433\u043e|\u0418\u0442\u043e\u0433\u043e|\u0411\u0430\u0440\u043b\u044b\u0493\u044b|\u0416\u0438\u044b\u043d\u044b|Total|\\d{2,3}$)", re.I)  # or its sum alone
_SEM = re.compile("^(\\d{1,2})(?:st|nd|rd|th)?\\s*-?\\s*(?:\u0441\u0435\u043c\u0435\u0441\u0442\u0440|semester)", re.I)  # "3 semestr" as a scan reads
_PROG = re.compile("[\"\u00ab\u201c]\\s*(6[B\u0412]\\d{5}\\s*[-–]?\\s*[^\"\u00bb\u201d]{3,80})[\"\u00bb\u201d]")
RUP = re.compile("(?<![^\\W\\d_])(?:\u0440\u0443\u043f|rup)", re.I)  # a curriculum's file or folder: "RUP ..", "rupy 23bd"
CURR = "Curriculum (\u0420\u0423\u041f)"  # every curriculum chunk's first words: "RUP" as students say it
RUP_COLS = ("columns: component, code, course, cycle, credits (ECTS), contact hours a week, lectures/labs/seminars, "
            "assessment, prerequisites")


def _rows(cells: list[tuple]) -> list[str]:
    """Cells in table rows, top to bottom: cells that overlap in height are one row (a wrapped course name with its
    credits), read by column (cells overlapping in width are one, read downwards)."""
    rows, cur, low = [], [], None
    for c in sorted(cells, key=lambda c: -c[3]):
        if cur and c[3] - 0.3 <= low:
            rows.append(cur)
            cur = []
        cur.append(c)
        low = c[1] if len(cur) == 1 else min(low, c[1])
    rows.append(cur)
    out = []
    for row in filter(None, rows):
        cols, right = [], None
        for c in sorted(row):
            if cols and c[0] < right - 0.5:
                cols[-1].append(c)
                right = max(right, c[2])
            else:
                cols.append([c])
                right = c[2]
        out.append(" ".join(c[4] for col in cols for c in sorted(col, key=lambda c: -c[3])))
    return out


def rup(cells: list[tuple], head: str) -> list[str] | None:
    """A curriculum page as one text per semester, each opening with `head` and its semester ("semester 3", found
    by a question naming it), the rows one per line; the page's rest (titles, the cycles' totals) last. None: not a
    curriculum's table (no rows starting with a component)."""
    marks = sorted(c[0] for c in cells if c[4] in _COMP)
    if len(marks) < 4:
        return None
    gap, cut = max((b - a, b) for a, b in zip(marks, marks[1:]))
    cut = cut - 1 if gap > 100 else 1e9  # the right table's first column; one table across the page: no cut
    prog = next((m[1] for c in cells if (m := _PROG.search(c[4]))), "")
    sems: dict[int, list[str]] = {}
    rest: list[str] = []
    for side in (0, 1):
        n = 1 + side
        for line in _rows([c for c in cells if (c[0] >= cut) == side]):
            if m := _SEM.match(line):
                n = int(m[1])
            elif _TOTAL.match(line) and n in sems:
                sems[n].append(line)
                n += 2
            elif n in sems and not re.search(r"\d", line) and line.split(" ", 1)[0] not in _COMP:
                sems[n][-1] += f" {line}"  # a course name's wrapped end
            elif line.split(" ", 1)[0] in _COMP or n in sems:
                sems.setdefault(n, []).append(line)
            else:
                rest.append(line)
    if not sems:
        return None
    # the programme as the page names it, with its initials as students say it ("VTiPO")
    acr = "".join(w if w.isupper() else w[0].upper() if len(w) > 2 else w for w in re.findall(r"[^\W\d_]+", prog[8:]))
    top = f"{head}{' ' + prog if prog else ''}{f' ({acr})' if len(acr) > 2 else ''}"
    return [f"{top}, semester {n} ({RUP_COLS}):\n" + "\n".join(sems[n]) for n in sorted(sems)] + ([f"{top}:\n" + "\n".join(rest)] if rest else [])


def pages(path: Path, head: str = "") -> list[tuple[str, str]]:
    """(where, text) for each page of a PDF ("p. 3"), each heading's part of a .docx (its heading, or ""). With a
    curriculum's `head` (its programme and intake), its table pages come one text per semester (rup)."""
    ext = path.suffix.lower()
    if ext == ".pdf":
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(str(path))
        try:
            out = []
            for i in range(len(pdf)):
                t = pdf[i].get_textpage().get_text_range()
                scan = len(t.strip()) < 40 or garbled(t)  # a scan, or a page of pictures
                if head:  # a curriculum: its table's rows, or at least its lines in order
                    cells = _cells(pdf[i], scan)
                    sems = rup(cells, head) or [f"{head}:\n" + "\n".join(_rows(cells))] if cells else []
                    out += [(f"p. {i + 1}", s) for s in sems]
                    continue
                out.append((f"p. {i + 1}", _ocr(pdf[i]) if scan else t))
            return out
        finally:
            pdf.close()
    if ext == ".docx":
        x = ET.fromstring(zipfile.ZipFile(path).read("word/document.xml"))
        out, head, buf = [], "", []
        for p in x.iter(_W + "p"):
            line = "".join(t.text or "" for t in p.iter(_W + "t")).strip()
            style = p.find(f"{_W}pPr/{_W}pStyle")
            if line and style is not None and _HEAD.match(style.get(_W + "val", "")):
                out.append((head, "\n".join(buf)))
                head, buf = line[:80], []
            buf.append(line)
        out.append((head, "\n".join(buf)))
        return [(h, t) for h, t in out if t.strip()]
    if ext == ".txt":
        return [("", path.read_text(errors="replace"))]
    return []


# files whose name says nothing to a student: the name to cite instead
NAMES = {"Q^0A": "FAQ \u043f\u0435\u0440\u0432\u043e\u043a\u0443\u0440\u0441\u043d\u0438\u043a\u0430"}  # "first-year FAQ"


def title(path: Path) -> str:
    """A file's name as a source the student reads: no extension, no "(3)" copy marks, spaces for underscores."""
    t = re.sub(r"\s*\(\d+\)", "", path.stem).replace("_", " ")
    return NAMES.get(path.stem) or " ".join(t.split())


_SPRING = re.compile("spring|\u0432\u0435\u0441\u043d|(?<![A-Za-z])S(?=\\d\\d(?!\\d))", re.I)  # spring, vesna, S26
_FALL = re.compile("fall|autumn|\u043e\u0441\u0435\u043d|(?<![A-Za-z])F(?=\\d\\d(?!\\d))", re.I)  # fall, osen, F26


def year(name: str) -> str | None:
    """The academic year a file's name says ("2026-27"): two years, "23-24", or a year with its semester (spring
    2024 is 2023-24, F26 is 2026-27); a bare year as it is; none: None."""
    if m := re.search(r"(20\d\d)\s*[-–_ ]\s*(?:20)?(\d\d)(?!\d)", name):
        return f"{m[1]}-{m[2]}"
    if (m := re.search(r"(?<!\d)(\d\d)[-_ ](\d\d)(?!\d)", name)) and int(m[2]) == int(m[1]) + 1:
        return f"20{m[1]}-{m[2]}"
    m = re.search(r"(?<!\d)20(\d\d)(?!\d)", name) or re.search(r"(?<![A-Za-z])[FS](\d\d)(?!\d)", name)
    if not m:
        return None
    y = 2000 + int(m[1])
    return f"{y - 1}-{y % 100:02d}" if _SPRING.search(name) else f"{y}-{(y + 1) % 100:02d}" if _FALL.search(name) else str(y)


def split(text: str) -> list[str]:
    """A page in chunks of about CHUNK characters along its lines, each starting with the last OVERLAP of the one before."""
    lines = [" ".join(x.split()) for x in text.splitlines()]
    out, cur = [], ""
    for line in filter(None, lines):
        while len(line) > CHUNK:  # a table row run together
            cut = line.rfind(" ", 0, CHUNK) if " " in line[:CHUNK] else CHUNK
            cur, line = f"{cur} {line[:cut]}".strip(), line[cut:].strip()
            out.append(cur)
            cur = cur[-OVERLAP:]
        cur = f"{cur}\n{line}".strip()
        if len(cur) >= CHUNK:
            out.append(cur)
            cur = cur[-OVERLAP:]
    if cur and (not out or len(cur) > OVERLAP):
        out.append(cur)
    return out
