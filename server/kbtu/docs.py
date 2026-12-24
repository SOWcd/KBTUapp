"""The university's documents for the assistant: handbooks, the academic calendar, curricula, syllabi,
electives lists. Built once by hand into a SEPARATE SQLite file (DOCS_DB, never the app's database, never the repo: the
documents and their text stay off GitHub), searched locally at each question: FTS5 bm25 over trigrams (Russian and
Kazakh endings match without a stemmer). Personal contacts are cut out before anything is stored (redact).

    python -m kbtu.docs build SRC_DIR OUT_DB   # text (scanned pages through tesseract), chunks, FTS
    python -m kbtu.docs ask OUT_DB "question"  # the top chunks, to look at
    python -m kbtu.docs audit OUT_DB           # anything left that looks like a contact: read it before DOCS=1
    python -m kbtu.docs qa OUT_DB              # the students' Q&A set (kbtu-qa/, in the repo) put into a built file

The one source that IS in the repo: kbtu-qa/ (a student's public MIT dataset, its LICENSE beside it), added by every
build and by `qa` (admin docs-qa on production, where the documents' sources are gone after a build).
"""
from __future__ import annotations

import json
import logging
import re
import secrets
import sqlite3
import sys
from pathlib import Path

from .docs_search import COMMON, POOL, RRF, STOP, Index, cite, lang_of, semesters, stem  # noqa: F401
from .docs_text import CHUNK, CURR, NAMES, OVERLAP, RUP, RUP_COLS, garbled, pages, rup, split, title, year  # noqa: F401

log = logging.getLogger("kbtu.docs")

# personal contacts (documents go in without them). Every mailbox but the university offices'
# own (a person's is any other; one cut by a line break counts too), a mobile number with or without +7/8 (70x, 74x-78x;
# city lines, 71x and 72x, stay), a WhatsApp link, a Telegram handle that isn't the university's or a club's ("kbtu" in
# it), an IIN, a student ID (with the Cyrillic lookalikes OCR gives)
OFFICES = {"helpdesk", "officeregistrar", "library", "medcenter", "studentfee", "startup", "helpingstudents", "sitepge",
           "site_1course", "site_2course", "site_3course", "site_4course", "site_5-7course"}
_MAIL = re.compile(r"[\w.%+-]+@[\w-]+(?:\.[\w-]+)*")
_MOBILE = re.compile(r"(?<![\d+])(?:(?:\+7|8)[\s(-]*7[04-8]\d[\s)-]*\d{3}[\s-]*\d{2}[\s-]*\d{2}|7?7[04-8]\d{8})(?!\d)")
_WA = re.compile(r"(?:https?://)?(?:wa\.me|api\.whatsapp\.com)/\S+", re.I)
_IDS = re.compile(r"(?<!\d)\d{12}(?!\d)|\b\d{2}[Bb\u041c\u043c\u0412\u0432]\d{6}\b")
_HANDLE = re.compile(r"(?<![\w.])@[A-Za-z][\w.]{3,}")
_GLUE = re.compile(r"(@[\w-]+)\s*\n\s*(?=[\w-]*\.(?:com|ru|kz|org|net)\b)")  # "name@gmai" + line break + "l.com"


def _office(addr: str) -> bool:
    local, _, domain = addr.rpartition("@")
    return domain.lower() == "kbtu.kz" and re.sub(r"^[^A-Za-z0-9]+", "", local).lower() in OFFICES


def redact(text: str) -> tuple[str, int]:
    """The text without personal contacts, and how many were cut."""
    n = 0

    def cut(m: re.Match) -> str:
        nonlocal n
        n += 1
        return re.match(r"[^\x00-\x7f]*", m.group(0)).group(0) + "[...]"  # Cyrillic glued before an address stays
    text = _MAIL.sub(lambda m: m.group(0) if _office(m.group(0)) else cut(m), _GLUE.sub(r"\1", text))
    for rx in (_WA, _MOBILE, _IDS):
        text = rx.sub(cut, text)
    text = _HANDLE.sub(lambda m: m.group(0) if "kbtu" in m.group(0).lower() else cut(m), text)
    return text, n


def audit(path: str) -> dict:
    """What a built docs file still holds that looks like a contact (each kind's count and a few masked shapes); what
    redact keeps (office mailboxes, kbtu handles, city lines) is counted apart. For a person to read before going live."""
    looks = {"mail": _MAIL, "handle": re.compile(r"(?<![\w.])@[A-Za-z][\w.]{2,}"),
             "phone": re.compile(r"(?<![\d+])(?:(?:\+7|8)?[ (-]*7\d\d[ )-]*\d{3}[ -]*\d{2}[ -]*\d{2}|[78]?7\d{9})(?!\d)"), "whatsapp": re.compile(r"wa\.me|whatsapp\.com", re.I),
             "id": _IDS}
    out = {k: {"left": 0, "kept": 0, "shapes": []} for k in looks}
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    for (text,) in con.execute("SELECT title || ' \n' || at || ' \n' || text FROM chunks"):
        for kind, rx in looks.items():
            for m in rx.finditer(text):
                s = m.group(0)
                d = re.sub(r"\D", "", s)[-10:]
                ok = kind == "mail" and _office(s) or kind == "handle" and "kbtu" in s.lower() \
                    or kind == "phone" and d[:1] == "7" and d[1:2] in "12"  # a city line (727 Almaty, 717 Astana, ...)
                out[kind]["kept" if ok else "left"] += 1
                if not ok and len(out[kind]["shapes"]) < 5:
                    out[kind]["shapes"].append(re.sub(r"[A-Za-z]", "a", re.sub(r"\d", "0", s)))
    con.close()
    return out


SCHEMA = """
CREATE TABLE chunks (id INTEGER PRIMARY KEY, doc TEXT NOT NULL, title TEXT NOT NULL, at TEXT NOT NULL, year TEXT, text TEXT NOT NULL);
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE VIRTUAL TABLE fts USING fts5(title, text, content='chunks', content_rowid='id', tokenize='trigram remove_diacritics 1');
"""


QA = Path(__file__).with_name("kbtu-qa") / "kbtu_qa.csv"
QA_DOC, QA_TITLE, QA_YEAR = "kbtu-qa", "kbtu-qa (salyamq, MIT)", "2025-26"  # its answers name 2025-26: newer documents win


def _qa(con) -> int:
    """The Q&A set's rows into an open docs file, replacing what it held of them: a row's question and answer in Russian
    and English together (either language finds it, and one row takes one place among the hits)."""
    import csv
    con.execute("DELETE FROM chunks WHERE doc = ?", (QA_DOC,))
    n = 0
    with QA.open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            text = redact("\n".join(r[k] for k in ("question", "answer", "question_eng", "answer_eng")))[0]
            for c in split(text):
                con.execute("INSERT INTO chunks (doc, title, at, year, text) VALUES (?, ?, ?, ?, ?)",
                            (QA_DOC, QA_TITLE, f"#{r['id']}", QA_YEAR, c))
                n += 1
    return n


def _done(con, tmp: Path, out: Path) -> None:
    """The index rebuilt, a new generation, and the file swapped in whole (a running server reads the old one until then)."""
    con.execute("INSERT INTO fts (fts) VALUES ('rebuild')")
    con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('gen', ?)", (secrets.token_hex(8),))  # a search's snapshot key
    con.commit()
    con.close()
    tmp.replace(out)


def add_qa(out: Path) -> dict:
    """The Q&A set put into a built docs file (a copy, swapped in whole), its other documents as they were."""
    import shutil
    tmp = out.with_suffix(".building")
    shutil.copyfile(out, tmp)
    con = sqlite3.connect(tmp)
    n = _qa(con)
    _done(con, tmp, out)
    return {"qa": n}


def build(src: Path, out: Path) -> dict:
    """The documents under src into a new file at out (replaced whole at the end: a running server reads the old one
    until then). Returns what was read, skipped and cut."""
    tmp = out.with_suffix(".building")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    con.executescript(SCHEMA)
    report = {"docs": 0, "chunks": 0, "redacted": 0, "skipped": []}
    for f in sorted(p for p in src.rglob("*") if p.is_file()):
        rel = str(f.relative_to(src))
        name = redact(title(f))[0]  # a file's name and a heading reach citations too
        yr = year(f.stem) or year(str(Path(rel).parent))  # "2024-2025/6V04101 Management.pdf"
        # a curriculum's every chunk says whose and which intake (its year: the intake's, not the year it's in force)
        head = f"{CURR} {name}, intake {yr[:4] if yr else 'unknown'}" if RUP.search(rel) else ""
        try:
            got = pages(f, head)
        except Exception as exc:  # a broken file: the rest still builds
            got = []
            log.warning("%s: %s", rel, exc)
        n = 0
        for at, text in got:
            at, (text, cut) = redact(at)[0], redact(text)
            report["redacted"] += cut
            top, _, body = text.partition("\n") if head and text.startswith(head) else ("", "", text)
            for c in split(body):
                con.execute("INSERT INTO chunks (doc, title, at, year, text) VALUES (?, ?, ?, ?, ?)",
                            (rel, name, at, yr, f"{top}\n{c}" if top else c))
                n += 1
        if n:
            report["docs"] += 1
            report["chunks"] += n
        else:
            report["skipped"].append(rel)  # .doc, pictures, an empty scan
    report["qa"] = _qa(con)
    _done(con, tmp, out)
    return report



if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    cmd = sys.argv[1:2]
    if cmd == ["build"] and len(sys.argv) == 4:
        print(build(Path(sys.argv[2]), Path(sys.argv[3])))
    elif cmd == ["qa"] and len(sys.argv) == 3:
        print(add_qa(Path(sys.argv[2])))
    elif cmd == ["audit"] and len(sys.argv) == 3:
        print(json.dumps(audit(sys.argv[2]), indent=1))
    elif cmd == ["ask"] and len(sys.argv) == 4:
        ix = Index(sys.argv[2])
        print(cite(ix.search(sys.argv[3], k=5)))
    else:
        sys.exit(__doc__)
