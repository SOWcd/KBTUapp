"""Org names and slugs: how a typed name becomes a club's name, abbr and kbtu.sow.kz/<slug>, and which names are
refused (look-alikes, "Club", emoji, another org's). The checks read the caller's connection: inside its transaction."""
from __future__ import annotations

import re
import unicodedata

from .core import ApiError, _org, one, rows


# short links kbtu.sow.kz/<slug>: the name in Latin letters, the app's own paths never
# Cyrillic a..ya (U+0430..U+044F) in order, then yo and the Kazakh letters (code points: the code stays ASCII)
TRANSLIT = str.maketrans({**dict(zip(range(0x430, 0x450), "a b v g d e zh z i i k l m n o p r s t u f h c ch sh sch _ y _ e yu ya".split())),
    0x451: "e", 0x4D9: "a", 0x493: "g", 0x49B: "k", 0x4A3: "n", 0x4E9: "o", 0x4B1: "u", 0x4AF: "u", 0x4BB: "h", 0x456: "i", 0x44A: "", 0x44C: ""})
SLUG = re.compile(r"[a-z0-9]{2,24}")
RESERVED = {"api", "cal", "healthz", "exit", "privacy", "terms", "og", "media", "demo", "old", "assets", "emoji", "map", "admin",
            "app", "kbtu", "help", "login", "ms", "static", "www", "bot", "support", "settings", "outlook", "club", "clubs", "events",
            # and for the clubs' own links: what a phishing page would like to be
            "favicon", "apple-touch-icon", "robots", "sitemap", "auth", "oauth", "logout", "signin", "signup", "register", "account",
            "me", "profile", "dmp", "pay", "kaspi", "telegram", "tg", "security", "official", "news", "about", "wp-admin"}
# a club's own short link: a club slug, or words joined by single hyphens, 2-32 characters
SHORT = re.compile(r"(?=.{2,32}$)[a-z0-9]+(?:-[a-z0-9]+)*")


def slug_for(con, name: str, oid: int | None = None) -> str:
    """A free slug from a name: "Open Mic Club" -> openmicclub, then openmicclub2, ..."""
    base = re.sub(r"[^a-z0-9]", "", name.lower().translate(TRANSLIT))[:22]
    base = base if len(base) >= 2 else f"club{base}"
    return next(s for s in (base if n == 1 else f"{base}{n}" for n in range(1, 10_000))
                if _slug_free(con, s, oid))


def _slug_free(con, s: str, oid: int | None) -> bool:
    """Not the app's, nobody's now, nobody's before (a changed slug keeps leading to its club: the old bios)."""
    held = one(con, "SELECT value FROM meta WHERE key = ?", f"slug:{s}")
    return s not in RESERVED and not one(con, "SELECT 1 FROM orgs WHERE slug = ? AND id IS NOT ?", s, oid) and (not held or held[0] == str(oid)) \
        and not one(con, "SELECT 1 FROM short_links WHERE slug = ?", s)


# words a club's initials leave out: "Club of Film and Theatre" is CFT; Russian and Kazakh ones as code
# points (the code stays ASCII)
LINK_WORDS = {*"\u0438 \u0432 \u0432\u043e \u043d\u0430 \u043f\u043e \u0434\u043b\u044f \u0441 \u0441\u043e \u043e \u043e\u0431 \u043e\u0442 \u043f\u0440\u0438 \u0437\u0430 \u0438\u0437 \u043a \u0436\u04d9\u043d\u0435 \u043c\u0435\u043d \u043f\u0435\u043d \u0431\u0435\u043d".split(),
              "and", "of", "the", "for", "in", "on", "at", "a", "an", "to", "by"}


def initials(name: str) -> str:
    """A club's short name until it types its own: the first letters of its words, uppercase; one word stays whole
    (the first three letters of a long one). "KBTU" is no letter of it."""
    words = re.findall(r"[^\W_]+", name)
    words = [w for w in words if w.lower() not in LINK_WORDS and w.upper() not in KBTU] or words
    if len(words) == 1:
        return (words[0] if len(words[0]) <= 8 else words[0][:3]).upper()
    return "".join(w[0] for w in words).upper()[:8]


# Org names, one style: no "KBTU" in a name (the whole app is KBTU's), and no "short + long": the short
# one is kept in abbr so the display name need not repeat it.
KBTU = {"KBTU", "\u041a\u0411\u0422\u0423", "\u049a\u0411\u0422\u0423"}  # and in Russian and Kazakh
_KB = r"(?:kbtu|\u043a\u0431\u0442\u0443|\u049b\u0431\u0442\u0443)"
_SEP = r"[\s\-\u2013\u2014|:,.]"
_HEAD = re.compile(rf"^{_KB}(?:['\u2019]s)?\b{_SEP}*", re.I)
# "... in KBTU", "... at KBTU", "... \u0432 / \u043f\u0440\u0438 \u041a\u0411\u0422\u0423": the little word goes too
_TAIL = re.compile(rf"(?:\s+(?:in|at|of|\u0432|\u043f\u0440\u0438))?{_SEP}*\(?\b{_KB}(?:\s+chapter)?\)?$", re.I)
# no "Club" either, the Clubs tab says it: "Chess Club", Kazakh "\u0428\u0430\u0445\u043c\u0430\u0442 \u043a\u043b\u0443\u0431\u044b", Russian
# \u041a\u043b\u0443\u0431 \u00abX\u00bb. A Russian "\u0428\u0430\u0445\u043c\u0430\u0442\u043d\u044b\u0439 \u043a\u043b\u0443\u0431" or "\u041a\u043b\u0443\u0431 \u0434\u0435\u0431\u0430\u0442\u043e\u0432" keeps it: an adjective or a genitive alone isn't a name
_CLUB_TAIL = re.compile(rf"{_SEP}+(?:club|\u043a\u043b\u0443\u0431\u044b)$", re.I)
_CLUB_QUOTED = re.compile(r"^(?:club|\u043a\u043b\u0443\u0431)\s*[\u00ab\"\u201c\u201e'](.+)[\u00bb\"\u201d']$", re.I)


def _acronym(w: str) -> bool:
    """One word of 2-8 capitals (digits too, "3D" no: a letter first), and not KBTU."""
    return 2 <= len(w) <= 8 and bool(re.fullmatch(r"[^\W\d_][^\W_]*", w)) and w.isupper() and w not in KBTU


def org_name(name: str, club: bool = True) -> tuple[str, str | None]:
    """A name as typed -> (the name, the acronym it carried, for the abbr): "KBTU" off either end ("KBTU Open Mic",
    "Debate Club | KBTU", "IEEE KBTU Chapter"), and "Club" (club=False keeps it, for the initials); "Society of
    Petroleum Engineers (SPE)" and "SPE \u2013 Society of ..." give SPE and keep the long name. A name that would be left
    under 2 characters stays as typed."""
    typed = " ".join(name.split())
    def bare(n: str) -> str:
        for _ in range(3):
            n = _TAIL.sub("", _HEAD.sub("", n)).strip()
            if club and len(c := _CLUB_QUOTED.sub(r"\1", _CLUB_TAIL.sub("", n)).strip()) >= 2:
                n = c
        return n
    n, acro = bare(typed), None
    if (m := re.fullmatch(r"(.+?)\s*\(\s*([^\s()]+)\s*\)", n)) and _acronym(m[2]):
        n, acro = bare(m[1]), m[2]
    elif (m := re.fullmatch(r"(\S+)(?:\s*[\u2013\u2014]\s*|\s+[-|:]\s+)(.+)", n)) and _acronym(m[1]):
        acro, n = m[1], bare(m[2])
    return (n, acro) if len(n) >= 2 else (typed, None)


# letters that read as Latin ones (Cyrillic, Greek): with NFKC and case folded, a Cyrillic KBTU, fullwidth or dotted
# KBTU read as KBTU, a "Chess" with a Cyrillic C as "Chess". ponytail: the common look-alikes only; Unicode's confusables.txt if one slips by
_LOOK = str.maketrans(dict(zip("\u0451\u0430\u0431\u0432\u0435\u043a\u043c\u043d\u043e\u0440\u0441\u0442\u0443\u0445\u0456\u0458\u049b\u04af\u04b1\u03b1\u03b2\u03b5\u03b9\u03ba\u03bd\u03bf\u03c1\u03c4\u03c5\u03c7",
                                 "eabbekmhopctyxijkyyabeikvoptux")))  # yo as ye: people type one for the other
_FILL = dict.fromkeys(map(ord, "\u115f\u1160\u3164\uffa0"))  # Hangul fillers: letters to Python, blank on screen
_TICKS = set("✓✔☑✅\U0001f5f8\U0001f5f9")  # the official badge's look, typed into a name


def _skeleton(name: str) -> str:
    s = unicodedata.normalize("NFKC", name).casefold().translate(_LOOK).translate(_FILL)
    return "".join(c for c in s if c.isalnum() or c in "+#&")


def _looks_ok(name: str) -> None:
    """No KBTU in look-alike letters (org_name took the plain one off a name's ends), no check mark posing as the
    official one: a club's name, short name and abbr."""
    if re.search("kbt[uy]", _skeleton(name)) or _TICKS & set(name):
        raise ApiError("bad_input", "name")


# what a name may not carry: "Club" as a word ("\u041a\u043b\u0443\u0431 \u0434\u0435\u0431\u0430\u0442\u043e\u0432" can't be cut to a genitive, so it's refused), and
# emoji (the logo is the picture; they break lists and initials)
_CLUB_WORD = re.compile(r"(?<![^\W_])(?:club|\u043a\u043b\u0443\u0431(?:\u044b|\u0430|\u0443)?)(?![^\W_])", re.I)
_PAIR = re.compile("[×✕✖⨯⨉⨰⤫╳]|\\s[x\u0445]\\s", re.I)  # a times sign, or x (Latin, Cyrillic) between words; on the NFKC form


def _emoji(c: str) -> bool:
    return unicodedata.category(c) == "So" or 0x1F000 <= ord(c) <= 0x1FAFF or c in "\u200d\ufe0f\u20e3"


def no_emoji(name: str) -> None:
    """Every org name (create, rename, application, the admin's create)."""
    if any(map(_emoji, name)):
        raise ApiError("bad_input", "emoji")


def _rename_ok(con, oid: int | None, name: str) -> None:
    """A club's name, at application, approval and rename (the admin's create_org is the admin's): _looks_ok, no "Club"
    word, no emoji, and not another org's in any letters or case (oid: the club itself, None before it exists). Lanyards go
    by slug: a rename neither gains nor loses one. Names already there stay till they're changed."""
    _looks_ok(name)
    if _CLUB_WORD.search(name):
        raise ApiError("bad_input", "club_word")
    no_emoji(name)
    if _PAIR.search(unicodedata.normalize("NFKC", name)):  # "JCC × Crystal" would pose as a collab's signature in the channel
        raise ApiError("bad_input", "pair")
    skel = _skeleton(name)
    if any(_skeleton(r[0]) == skel for r in rows(con, "SELECT name FROM orgs WHERE status != 'archived' AND id IS NOT ?", oid)):
        raise ApiError("conflict", "taken")
    if oid is None or not _org(con, oid)["official"]:  # an initiative can't wear an official club's name or abbr
        words = [_skeleton(w) for w in re.split(r"[\W_]+", name) if w]
        runs = {"".join(words[i:j]) for i in range(len(words)) for j in range(i + 1, len(words) + 1)}
        for o in rows(con, "SELECT name, abbr FROM orgs WHERE official = 1 AND status = 'active' AND id IS NOT ?", oid):
            if _skeleton(o["name"]) in runs or o["abbr"] and len(_skeleton(o["abbr"])) >= 3 and _skeleton(o["abbr"]) in words:
                raise ApiError("conflict", "taken")


def _new_club_ok(con, name: str, short: str) -> None:
    """An application's name as the club will be named (org_name), its short name and the abbr it would get."""
    _rename_ok(con, None, org_name(name)[0])
    _looks_ok(short)
    _looks_ok(guess_abbr(name))


def guess_abbr(name: str) -> str:
    """The short name an org starts with: the acronym its name carried, else its initials."""
    n, acro = org_name(name, club=False)  # "Debate Club": DC, not DEBATE
    return acro or initials(n)
