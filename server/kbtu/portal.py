"""A student's week of classes from the portal's own schedule page, saved on the phone and sent to the bot: Safari's "Web Archive" (a binary plist, the page in WebMainResource) or Chrome's "Download page" (an
.mht, MIME multipart, the page's HTML part UTF-8 with no charset). The page (uninet.kbtu.kz/student/schedule) holds the
whole week in its computer layout, hidden on a phone: a column per day, each class a block placed by its top and height
in pixels (an hour a fixed height from the first hour's label), with its kind as an icon's title, the course, the
teacher, the room, and for a long one its times. The student's name sits in the top bar ("Surname I."): the caller
checks it against the Microsoft one. The student ID in the top bar is read (Week.sid) for the caller; the page itself is never kept. Only the standard library."""
from __future__ import annotations

import email
import plistlib
import re
from dataclasses import dataclass, field
from datetime import date
from email import policy
from html.parser import HTMLParser


class NotSchedule(Exception):
    """Not a saved page, or a page without the week's grid."""


@dataclass
class Lesson:
    weekday: int        # 1 = Monday
    begins: str         # 'HH:MM'
    ends: str
    subject: str
    kind: str | None    # lecture / practice / lab
    room: str | None
    teacher: str | None
    code: str | None = None


def page_html(data: bytes) -> str:
    """The page's HTML from what the phone saved: a Web Archive, an .mht, or the page itself."""
    if data.startswith(b"bplist00"):
        try:
            main = plistlib.loads(data)["WebMainResource"]
            return bytes(main["WebResourceData"]).decode(str(main.get("WebResourceTextEncodingName") or "utf-8"), "replace")
        except (plistlib.InvalidFileException, KeyError, TypeError, LookupError, ValueError) as exc:
            raise NotSchedule("webarchive") from exc
    head = data[:2048].lower()
    if b"multipart/related" in head or b"mime-version" in head:
        if data.count(b"\n--") > MAX_MIME:  # hundreds of thousands of empty parts took minutes and GBs in email's parser
            raise NotSchedule("big")
        msg = email.message_from_bytes(data, policy=policy.default)
        for part in msg.walk():
            if part.get_content_type() == "text/html":
                body = part.get_payload(decode=True) or b""
                try:
                    return body.decode(part.get_content_charset() or "utf-8", "replace")  # Chrome writes no charset: UTF-8
                except LookupError:
                    return body.decode("utf-8", "replace")
        raise NotSchedule("mht")
    if b"<html" in head or b"<!doctype" in head:
        return data.decode("utf-8", "replace")
    raise NotSchedule("format")


# ---------------------------------------------------------------- a small tree of the page (html.parser)

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr",
        "path", "circle", "rect", "line", "polyline", "polygon", "use"}
# a made-up page must not stop or stall the bot (it reads one update at a time): thousands of nested tags blow the
# recursion in Node.all() and stop it for everyone. A real page nests far less and has a few thousand tags
# and texts; every one the parser meets counts, so a page of nothing but end tags or comments stops early too
MAX_DEPTH, MAX_PARTS = 200, 100_000
# and its words (each one is read once per tag above it: 19 MB of text 195 deep took 30 s); an .mht's parts (a real
# one has a part per picture and font, a few hundred)
MAX_TEXT, MAX_MIME = 1_000_000, 2000


class Node:
    __slots__ = ("tag", "cls", "style", "kids", "text", "up")

    def __init__(self, tag: str, attrs: dict, up: Node | None):
        self.tag, self.cls, self.style = tag, (attrs.get("class") or "").split(), attrs.get("style") or ""
        self.kids: list[Node] = []
        self.text: list[str] = []
        self.up = up

    def all(self):
        yield self
        for k in self.kids:
            yield from k.all()

    def words(self) -> str:
        """Its text and its children's, in order, one space between."""
        out: list[str] = []
        def walk(n: Node):
            out.extend(n.text)
            for k in n.kids:
                walk(k)
        walk(self)
        return " ".join(" ".join(out).split())

    def has(self, *cls: str) -> bool:
        return all(c in self.cls for c in cls)


class _Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = self.at = Node("#root", {}, None)
        self.depth = self.parts = self.chars = 0
        self.open: dict[str, int] = {}  # how many of each tag are open, so a stray end tag is known at once

    def _tick(self, *_) -> None:
        self.parts += 1
        if self.parts > MAX_PARTS:
            raise NotSchedule("big")

    handle_comment = handle_decl = handle_pi = unknown_decl = _tick

    def handle_starttag(self, tag, attrs):
        self._tick()
        n = Node(tag, dict(attrs), self.at)
        self.at.kids.append(n)
        if tag not in VOID:
            self.at, self.depth = n, self.depth + 1
            self.open[tag] = self.open.get(tag, 0) + 1
            if self.depth > MAX_DEPTH:
                raise NotSchedule("deep")

    def handle_startendtag(self, tag, attrs):
        self._tick()
        self.at.kids.append(Node(tag, dict(attrs), self.at))

    def handle_endtag(self, tag):
        self._tick()
        if not self.open.get(tag):  # a stray end tag closes nothing (it walked the whole stack: quadratic on a made-up page)
            return
        while True:  # it closes its element and whatever was left open inside it
            n, self.at, self.depth = self.at, self.at.up, self.depth - 1
            self.open[n.tag] -= 1
            if n.tag == tag:
                return

    def handle_data(self, data):
        self._tick()
        if data.strip() and self.at.tag not in ("script", "style"):
            self.chars += len(data)
            if self.chars > MAX_TEXT:
                raise NotSchedule("big")
            # a text after a child goes to an empty child of its own, so words() keeps the order
            if self.at.kids:
                t = Node("#text", {}, self.at)
                t.text.append(data)
                self.at.kids.append(t)
            else:
                self.at.text.append(data)


# ---------------------------------------------------------------- the week

DAY_NAMES = {"en": ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"),
             # Russian and Kazakh (the portal's other languages)
             "ru": ("\u043f\u043e\u043d\u0435\u0434\u0435\u043b\u044c\u043d\u0438\u043a", "\u0432\u0442\u043e\u0440\u043d\u0438\u043a",
                    "\u0441\u0440\u0435\u0434\u0430", "\u0447\u0435\u0442\u0432\u0435\u0440\u0433", "\u043f\u044f\u0442\u043d\u0438\u0446\u0430",
                    "\u0441\u0443\u0431\u0431\u043e\u0442\u0430", "\u0432\u043e\u0441\u043a\u0440\u0435\u0441\u0435\u043d\u044c\u0435"),
             "kk": ("\u0434\u04af\u0439\u0441\u0435\u043d\u0431\u0456", "\u0441\u0435\u0439\u0441\u0435\u043d\u0431\u0456",
                    "\u0441\u04d9\u0440\u0441\u0435\u043d\u0431\u0456", "\u0431\u0435\u0439\u0441\u0435\u043d\u0431\u0456", "\u0436\u04b1\u043c\u0430",
                    "\u0441\u0435\u043d\u0431\u0456", "\u0436\u0435\u043a\u0441\u0435\u043d\u0431\u0456")}
DAYS = {d: (i, lang) for lang, names in DAY_NAMES.items() for i, d in enumerate(names, 1)}  # a day's name: its number, its language
# two letters: English, Russian, Kazakh (Wednesday and Saturday are the same in the last two, so they name no language)
DAYS |= {d: (i, lang if d not in ("\u0441\u0440", "\u0441\u0431") else None) for lang, names in (
    ("en", "mo tu we th fr sa su"), ("ru", "\u043f\u043d \u0432\u0442 \u0441\u0440 \u0447\u0442 \u043f\u0442 \u0441\u0431 \u0432\u0441"),
    ("kk", "\u0434\u0441 \u0441\u0441 \u0441\u0440 \u0431\u0441 \u0436\u043c \u0441\u0431 \u0436\u0441")) for i, d in enumerate(names.split(), 1)}
KINDS = {"lecture": "lecture", "practice": "practice", "lab": "lab", "laboratory": "lab",
         "\u043b\u0435\u043a\u0446\u0438\u044f": "lecture", "\u043f\u0440\u0430\u043a\u0442\u0438\u043a\u0430": "practice",
         "\u043b\u0430\u0431\u043e\u0440\u0430\u0442\u043e\u0440\u043d\u0430\u044f": "lab", "\u0434\u04d9\u0440\u0456\u0441": "lecture",
         "\u0442\u04d9\u0436\u0456\u0440\u0438\u0431\u0435": "practice", "\u0437\u0435\u0440\u0442\u0445\u0430\u043d\u0430\u043b\u044b\u049b": "lab"}
KK_ONLY = re.compile("[\u04d9\u0493\u049b\u04a3\u04e9\u04b1\u04af\u04bb\u0456]", re.I)  # Kazakh's own letters (none in Russian)
CYRILLIC, LATIN = re.compile("[\u0400-\u04ff]"), re.compile("[a-z]", re.I)
MAX_CLASSES = 120
LECTURE_OVER = 100  # minutes: a class with no label longer than this is a lecture (lectures 2 h, practices 1 h, PE 1 h 40)
HHMM = re.compile(r"(\d{1,2}):(\d{2})")
DDMM = re.compile(r"(\d{1,2})[/.](\d{1,2})")  # a column's date under its day's name


def _px(style: str, key: str) -> float | None:
    m = re.search(rf"(?:^|;)\s*{key}\s*:\s*(?:([\d.]+)px|0\s*(?:;|$))", style)  # a zero may have no unit
    return float(m[1] or 0) if m else None


def _day(title: str) -> tuple[int, str | None] | None:
    """A column's heading: its day's number and language, by the name or its first letters ("Sat")."""
    t = title.strip(" .").lower()
    return DAYS.get(t) or next((v for d, v in DAYS.items() if len(t) > 2 and d.startswith(t)), None)


def _hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


@dataclass
class Week:
    name: str | None        # as the top bar shows it, for the caller's check
    lessons: list[Lesson]
    lang: str | None = None  # the page's language (en / ru / kk) by its day names; None: names it doesn't know
    sid: str | None = None   # the student ID in the top bar, for the caller to compare with the account's
    days: list[tuple[int, int, int]] = field(default_factory=list)  # the columns' dates as written: weekday, day, month

    def dates(self, today: str) -> list[str]:
        """The days it shows (YYYY-MM-DD). The page writes no year: the one next to `today`'s where the weekday fits (one at
        most: a date moves a weekday or two a year); a date that fits none is no date."""
        out = []
        for wd, d, m in self.days:
            for y in range(int(today[:4]) - 1, int(today[:4]) + 2):
                try:
                    if (day := date(y, m, d)).isoweekday() == wd:
                        out.append(day.isoformat())
                except ValueError:
                    pass
        return sorted(out)


def parse(html: str) -> Week:
    """The week's classes from the schedule page. NotSchedule when there's no week grid on it."""
    p = _Tree()
    p.feed(html)
    p.close()
    nodes = list(p.root.all())
    name = next((n.words() for n in nodes if n.tag == "span" and n.has("text-sm", "md:block", "text-text-heading")), None)
    bar = next((n.words() for n in nodes if n.tag == "span" and n.has("hidden", "md:inline", "text-sm", "text-text-body")), "")
    sid = (re.match(r"\s*(\d{2}[A-Za-z]{1,2}\d{4,7})(?!\w)", bar[:200], re.ASCII) or [None, None])[1]
    # the computer layout: a row of columns, the hours first (the phone's own shows one day)
    grid = next((n for n in nodes if n.has("flex") and any("min-w-[800px]" in c for c in n.cls)), None)
    if not grid:
        raise NotSchedule("grid")
    cols = [k for k in grid.kids if k.tag == "div"]
    hours = [n for n in cols[0].all() if _px(n.style, "height") and HHMM.fullmatch(n.words())] if cols else []
    if not hours:
        raise NotSchedule("hours")
    m = HHMM.fullmatch(hours[0].words())
    base, per_hour = int(m[1]) * 60 + int(m[2]), _px(hours[0].style, "height") or 64.0
    out: list[Lesson] = []
    langs: list[str] = []
    days: list[tuple[int, int, int]] = []
    heads = [_day(next((n.words() for n in col.all() if n.has("text-sm", "font-medium")), "")) for col in cols[1:]]
    # a heading it doesn't know: the column's place, in a whole week only (6 or 7 days, Monday first, the known ones in theirs)
    whole = len(heads) in (6, 7) and all(h is None or h[0] == i for i, h in enumerate(heads, 1))
    for i, (col, head_day) in enumerate(zip(cols[1:], heads), 1):
        day, lang = head_day or (i if whole else None, None)
        langs += [lang] if lang else []
        if day and (m := next((m for k in col.kids[:1] for n in k.all() if (m := DDMM.fullmatch(" ".join(n.text).strip()))), None)):
            days.append((day, int(m[1]), int(m[2])))
        if day and day > 6:  # no classes on Sunday: its column is the online duplicate
            continue
        for b in col.all():
            top, height = _px(b.style, "top"), _px(b.style, "height")
            if not b.has("absolute") or top is None or height is None or not b.kids:
                continue
            head = next((n for n in b.kids if n.has("font-semibold")), None)
            if not head:
                continue
            label = next((n.words() for n in head.all() if n.tag == "title"), "")
            subject = " ".join(n.words() for n in head.kids if n.tag in ("span", "a", "#text")).strip()
            body = [n for n in b.kids if n.has("mt-0.5")]
            teacher = next((n.words() for n in body if n.has("text-text-body", "truncate")), None)
            room = next((n.words() for n in body if n.has("text-text-body") and not n.has("truncate")), None)
            shown = next((n.words() for n in body if n.has("text-text-muted")), "")
            times = HHMM.findall(shown)
            if len(times) == 2:  # its times as written beat the pixels
                begins, ends = (int(h) * 60 + int(mm) for h, mm in times)
            else:  # each block is its length less a 2 px gap
                begins = base + round(top / per_hour * 60)
                ends = begins + round((height + 2) / per_hour * 60)
            if not subject or ends <= begins:
                continue
            if not day:  # refused: a guessed day would send the student to a class on the wrong one
                raise NotSchedule("day")
            kind = KINDS.get(label.strip().lower()) or ("lecture" if ends - begins > LECTURE_OVER else "practice")
            out.append(Lesson(day, _hhmm(begins), _hhmm(ends), subject[:120], kind, (room or None) and room[:40], (teacher or None) and teacher[:80]))
            if len(out) > MAX_CLASSES:  # a real week has 20-40; thousands held the write lock in the matcher for minutes
                raise NotSchedule("many")
    if not out:
        raise NotSchedule("empty")
    return Week(name, sorted(out, key=lambda x: (x.weekday, x.begins)), max(DAY_NAMES, key=langs.count) if langs else None, sid and sid.upper(), days)


def guess_lang(names: list[str]) -> str | None:
    """The language of class names with nothing else to tell it (a week the bot saved before it kept languages, or a
    page whose day names it doesn't know): Latin letters English, Cyrillic Russian, Kazakh when a third of the names
    have Kazakh's own letters. ponytail: letters, not words: a Kazakh week of loanwords only (Fizika) reads as Russian."""
    names = list(set(names))
    cyr = [x for x in names if CYRILLIC.search(x)]
    if sum(1 for x in names if LATIN.search(x) and not CYRILLIC.search(x)) > len(cyr):
        return "en"
    return ("kk" if 3 * sum(1 for x in cyr if KK_ONLY.search(x)) >= len(cyr) else "ru") if cyr else None


def same_person(shown: str | None, first: str, last: str) -> bool:
    """The page's "Surname I." (or "Name S.", or the full name) is this student: a whole word is one of the names and an
    initial, if any, starts the other. Letters compared in Latin (a Cyrillic page against a Latin Microsoft name)."""
    from .roster import _words, latin  # one spelling for both alphabets' usual variants (Akhmetov for the Cyrillic Ahmetov, Zhanna/Janna, Yerlan/Erlan)
    norm = lambda w: "".join(sorted(_words(w)))  # noqa: E731
    words = [w for w in re.split(r"[\s,]+", shown or "") if w]
    full = [norm(w) for w in words if not w.endswith(".") and len(norm(w)) > 1]
    initials = [(norm(w)[:1], latin(w).rstrip(".")) for w in words if w.endswith(".") or len(norm(w)) == 1]
    raw = {norm(x): latin(x.strip())[:1] for x in (first, last) if norm(x)}  # a one-letter initial as spelt too: "Y." is Yerlan's, whose one spelling is "erlan"
    names = set(raw)
    if not full or not names or not set(full) & names:
        return False
    rest = names - set(full)
    if rest and set(full) - names:
        return False  # another whole first name where mine should be ("Testov Ali" for Bek Testov)
    # "Y." is Yerlan's also where only his Cyrillic name, read as "erlan", is known
    return not initials or not rest or any(i and n.startswith(i) or r == raw[n] or r == "y" and raw[n] == "e" for i, r in initials for n in rest)
