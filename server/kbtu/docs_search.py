"""The university's documents (kbtu/docs.py): the search at each question (FTS5 bm25 over trigrams, a curriculum's
semesters ranked apart) and the hits as the assistant's brief cites them."""
from __future__ import annotations

import re
import sqlite3
from contextlib import closing

from .docs_text import CURR

POOL, RRF = 30, 60             # candidates per FTS list; rank weighting for general and curriculum matches
COMMON = 0.2                   # a question's word in more than this share of chunks says nothing ("how", "can I")


# ------------------------------------------------------------ search

_WORD = re.compile(r"\w{3,}")
# a question's own words ("when", "where", "can I", ...: Russian, Kazakh, English): the documents are mostly English
# tables, so these are rare there and bm25 would take any FAQ line that asks "when ..." for the answer
STOP = set((
    "\u043a\u043e\u0433\u0434\u0430 \u0433\u0434\u0435 \u043a\u0430\u043a \u043a\u0430\u043a\u043e\u0439 \u043a\u0430\u043a\u0430\u044f "
    "\u043a\u0430\u043a\u0438\u0435 \u043a\u0430\u043a\u0438\u0445 \u043a\u0430\u043a\u0443\u044e \u0447\u0442\u043e \u0447\u0435\u043c "
    "\u043a\u0442\u043e \u043c\u043e\u0436\u043d\u043e \u043d\u0443\u0436\u043d\u043e \u043d\u0430\u0434\u043e \u0441\u043a\u043e\u043b\u044c\u043a\u043e "
    "\u0431\u0443\u0434\u0435\u0442 \u0431\u0443\u0434\u0443\u0442 \u0435\u0441\u0442\u044c \u044d\u0442\u043e \u0434\u043b\u044f \u043f\u0440\u0438 "
    "\u0435\u0441\u043b\u0438 \u043c\u0435\u043d\u044f \u043c\u043d\u0435 \u0437\u0430\u0447\u0435\u043c \u043f\u043e\u0447\u0435\u043c\u0443 "
    "\u0447\u0435\u0440\u0435\u0437 \u043f\u043e\u0441\u043b\u0435 \u0438\u043b\u0438 \u0431\u044b\u043b \u0431\u044b\u043b\u0430 \u044d\u0442\u043e\u043c "
    "\u044d\u0442\u043e\u0442 \u0433\u043e\u0434\u0443 \u043d\u0430\u0441 \u043d\u0430\u043c \u0432\u0430\u0441 \u0432\u0430\u043c \u0441\u0432\u043e\u0439 "
    "\u043c\u043e\u0439 \u043c\u043e\u044f \u043c\u043e\u0438\u0445 \u0442\u043e\u0436\u0435 \u0443\u0436\u0435 \u0435\u0449\u0435 "
    "\u0431\u044b\u0432\u0430\u0435\u0442 \u0434\u0435\u043b\u0430\u0442\u044c \u0441\u0434\u0435\u043b\u0430\u0442\u044c "
    "\u049b\u0430\u0448\u0430\u043d \u049b\u0430\u0439\u0434\u0430 \u049b\u0430\u043b\u0430\u0439 \u049b\u0430\u043d\u0434\u0430\u0439 "
    "\u0434\u0435\u0433\u0435\u043d \u0436\u04d9\u043d\u0435 \u043c\u0435\u043d \u04af\u0448\u0456\u043d \u043a\u0435\u0440\u0435\u043a \u049b\u0430\u0439 \u0431\u0430\u0440 "
    "when where how what which who can the and for does need there are with this that from about you your"
).split())


def stem(w: str) -> str:
    """A light stemmer for trigram search: a long word loses its last two or three letters (a case or plural ending in
    Russian, a suffix in Kazakh), so "stipendiyu" finds "stipendiya"; short words and codes stay whole."""
    if w.isdigit() or not w.isalpha() or len(w) <= 5:
        return w
    return w[:-3] if len(w) > 8 else w[:-2]


class Index:
    """A docs file, opened read-only per search; its chunk count cached per build's generation (meta.gen, read from
    the very connection that searches): a rebuild swapped in mid-search is seen by the next search."""

    def __init__(self, path: str):
        self.path = path
        self._snap: tuple = (None, 0)  # (generation, chunks)

    def _con(self) -> sqlite3.Connection:
        con = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True, check_same_thread=False)
        con.row_factory = sqlite3.Row
        return con

    def _load(self, con) -> int:
        """This connection's chunk count, cached for its build's generation."""
        gen = con.execute("SELECT value FROM meta WHERE key = 'gen'").fetchone()[0]
        snap = self._snap
        if snap[0] != gen:
            self._snap = snap = (gen, con.execute("SELECT COUNT(*) FROM chunks").fetchone()[0])
        return snap[1]

    def ready(self) -> bool:
        try:
            with closing(self._con()) as con:
                self._load(con)
            return True
        except (OSError, sqlite3.Error, TypeError):  # no file, or not a docs file
            return False

    def _fts(self, con, q: str, n: int, intake: int | None = None) -> list[list[int]]:
        q = q.lower().replace("\u0451", "\u0435")
        terms = list(dict.fromkeys(stem(w) for w in _WORD.findall(q) if w not in STOP))
        # a question about a curriculum: its semester and intake as the chunks say them (a year is too common a word
        # alone), the question's year, else the student's intake
        sems, cur = semesters(q), _CURQ.search(q)
        years = (re.findall(r"(?<!\d)20\d\d(?!\d)", q) or ([intake] if intake else [])) if cur or sems else []
        keep = [f'"semester {s}"' for s in sems] + [f'"intake {y}"' for y in dict.fromkeys(years)]
        for t in terms:  # the index's own common words drop out: no stop-word lists to keep in three languages
            m = '"' + t.replace('"', "") + '"'
            if con.execute("SELECT COUNT(*) FROM fts WHERE fts MATCH ?", (m,)).fetchone()[0] <= max(COMMON * n, 3):
                keep.append(m)
        if not keep:
            return []
        ask = lambda m: [r[0] for r in con.execute("SELECT rowid FROM fts WHERE fts MATCH ? ORDER BY bm25(fts, 0.5, 1) LIMIT ?", (m, POOL))]  # noqa: E731
        # a question about a curriculum: the curricula's semesters ranked on their own beside the whole index (a FAQ's
        # "subjects" and "intake" outrank a table's rows); both FTS lists contribute to the final rank
        # (there every word of the question counts: "information systems" is common in the index, not among curricula)
        every = " OR ".join(dict.fromkeys(keep + ['"' + t.replace('"', "") + '"' for t in terms]))
        return [ask(" OR ".join(keep))] + ([ask(f'"{CURR}" AND "(columns:" AND ({every})')] if cur or sems else [])

    def search(self, q: str, k: int = 4, intake: int | None = None) -> list[dict]:
        """The k best chunks for a question, ranked by the general and curriculum bm25 lists.
        One edition per handbook (the question's language when it has hits there): the three say the same.
        `intake`: the student's year of entry, its curricula first when the question names no year."""
        with closing(self._con()) as con:
            n = self._load(con)
            lists = self._fts(con, q, n, intake)
            score: dict[int, float] = {}
            for got in lists:
                for rank, cid in enumerate(got):
                    score[cid] = score.get(cid, 0) + 1 / (RRF + rank + 1)
            ranked = sorted(score, key=score.get, reverse=True)
            by = {r["id"]: dict(r) for r in con.execute(
                f"SELECT id, doc, title, at, year, text FROM chunks WHERE id IN ({','.join('?' * len(ranked))})", ranked)} if ranked else {}
        hits = [by[i] for i in ranked if i in by]
        mine, keep = _EDITION[lang_of(q)], {}
        for h in hits:
            if e := _ED.match(h["title"]):
                keep[e[2]] = mine if e[1] == mine else keep.get(e[2], e[1])  # the question's edition, else the best-ranked
        return [h for h in hits if not (e := _ED.match(h["title"])) or keep[e[2]] == e[1]][:k]


# ordinals 1-8 (en, ru, kk); "N semester" or "N year of study" ("kurs": its two semesters)
_ORD = ("first|\u043f\u0435\u0440\u0432|\u0431\u0456\u0440\u0456\u043d\u0448\u0456", "second|\u0432\u0442\u043e\u0440|\u0435\u043a\u0456\u043d\u0448\u0456",
        "third|\u0442\u0440\u0435\u0442|\u04af\u0448\u0456\u043d\u0448\u0456", "fourth|\u0447\u0435\u0442\u0432\u0435\u0440\u0442|\u0442\u04e9\u0440\u0442\u0456\u043d\u0448\u0456",
        "fifth|\u043f\u044f\u0442|\u0431\u0435\u0441\u0456\u043d\u0448\u0456", "sixth|\u0448\u0435\u0441\u0442|\u0430\u043b\u0442\u044b\u043d\u0448\u044b",
        "seventh|\u0441\u0435\u0434\u044c\u043c|\u0436\u0435\u0442\u0456\u043d\u0448\u0456", "eighth|\u0432\u043e\u0441\u044c\u043c|\u0441\u0435\u0433\u0456\u0437\u0456\u043d\u0448\u0456")
_SEMQ = re.compile("(?<!\\w)(?:(\\d{1,2})(?:-?[^\\W\\d]{0,3})?|" + "|".join(f"({o})[^\\W\\d]*" for o in _ORD)
                   + ")[\\s-]*(\u0441\u0435\u043c\u0435\u0441\u0442\u0440|semester|\u043a\u0443\u0440\u0441|year)"
                   "|(?:\u0441\u0435\u043c\u0435\u0441\u0442\u0440|semester)\\s*(\\d{1,2})(?!\\d)")


# a question about a curriculum (ru, kk, en): a semester, a year of study, the plan itself, credits, prerequisites, a code
_CURQ = re.compile("\u0441\u0435\u043c\u0435\u0441\u0442\u0440|semester|\u043a\u0443\u0440\u0441|year of study|\u0440\u0443\u043f|rup\\b|curricul"
                   "|\u0443\u0447\u0435\u0431\u043d\\w* \u043f\u043b\u0430\u043d|\u043e\u049b\u0443 \u0436\u043e\u0441\u043f\u0430\u0440|\u043a\u0440\u0435\u0434\u0438\u0442|credit|\u043f\u0440\u0435\u0440\u0435\u043a\u0432\u0438\u0437\u0438\u0442|prerequisit"
                   "|\\b[a-z]{3,4}\\d{3,4}\\b")


def semesters(q: str) -> list[int]:
    """The semesters a question names: "3rd semester", "semestr 3", "tretiy semestr", "2 kurs" (3 and 4)."""
    out = []
    for m in _SEMQ.finditer(q.lower()):
        n = int(m[1] or m[11] or next(i for i in range(1, 9) if m[i + 1]))
        out += [n] if m[11] or m[10] in ("semester", "\u0441\u0435\u043c\u0435\u0441\u0442\u0440") else [2 * n - 1, 2 * n]
    return [n for n in dict.fromkeys(out) if 1 <= n <= 12]


_ED = re.compile(r"^(RUS|KAZ|ENG) (.+)$")      # a handbook's three editions: "RUS Handbook 2026-2027"
_EDITION = {"ru": "RUS", "kk": "KAZ", "en": "ENG"}


def lang_of(q: str) -> str:
    """kk with a Kazakh letter, ru with any other Cyrillic, else en."""
    if re.search("[\u04d9\u0493\u049b\u04a3\u04e9\u04b1\u04af\u04bb\u0456]", q.lower()):
        return "kk"
    return "ru" if re.search("[\u0400-\u04ff]", q) else "en"


def cite(hits: list[dict]) -> str:
    """The chunks as the assistant's brief reads them: each with its source to cite."""
    def body(h: dict) -> str:  # a curriculum's rows stay one a line; its intake is in its text, not a year in force
        rows = [" ".join(x.split()) for x in h["text"].splitlines()]
        return "\n".join(filter(None, rows)) if h["text"].startswith(CURR) else " ".join(rows).strip()
    return "\n".join(f"[{h['title']}{', ' + h['at'] if h['at'] else ''}]"
                     f"{' (academic year ' + h['year'] + ')' if h.get('year') and not h['text'].startswith(CURR) else ''} {body(h)}"
                     for h in hits)
