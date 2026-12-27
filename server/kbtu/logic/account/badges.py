"""The badge's lanyard (badges as skins): clubs', schools' and the creator's looks, who may wear which, the badge QR."""
from __future__ import annotations

import secrets

from ..core import one


# the frames over a photo on the lanyard, anyone's to pick, apart from the lanyard (web: public/frames/<id>.svg)
# ponytail: one list for everyone; a club's own frame for its members alone comes with the first club that draws one
FRAMES = ("flowers", "space", "hearts", "sparkles", "laurel", "leaves", "snow", "notes", "neon", "blossom", "gold")  # web: SettingsList FRAMES, public/frames/<id>.svg (test_frames)


# the clubs with a lanyard of their own, by slug (stable, the same in prod and tests); any club may have one, official or
# not. The web's list is awards.ts `SKINS` + `CLUB_LOOKS`: tests/test_lanyards.py holds the two equal
LANYARDS = ("studex", "kbtucheerleadingclub", "kbtuknights", "moments", "faceskbtu", "mountainkingskbtu", "crystalkbtu", "spekbtu",
            "aichekbtu", "arthousekbtu", "qairymdylyqkbtu", "shadekbtu", "japanesecultureclub", "choice", "teentertainmentkbtu",
            "klubanimeshnikov", "kbtumag",  # kbtu.mag: matched by its name (SKINNED)
            "enactuskbtu", "caseclubkbtu", "knlknolimits", "literatureclub", "tumarorchestrakbtu", "web", "zhylyzhurekkbtu",
            "kbtucinema", "nisalumnikbtuchapter", "cybersportkbtu", "diceanddestinykbtu", "thebayharborsociety", "qoloner")
# the archive: looks made and not in use (owner, Nov 25), anyone's to try on in the picker (the web alone), the creator's
# to wear and theirs he grants one (look_grants, admin look-grant); stored as skin_pick 'sower' with skin_look. The web's list is awards.ts ARCHIVE_LOOKS (test_lanyards)
ARCHIVE = ("dota_ancient", "dota_clash", "dota_rune", "sigil", "autograph")
_LIST = "(" + ", ".join(f"'{x}'" for x in LANYARDS) + ")"
# a club by slug, or by its name without dots, spaces and dashes (awards.ts lookKey: "kbtu.mag" is kbtumag, made in the
# app under another slug), or by another name it goes by (awards.ts ALIASES: kbtu.mag is just "Mag")
LANYARD_NAMES = ("mag", "kbtumag", "kbtumagazine", "\u043c\u0430\u0433", "\u043a\u0431\u0442\u0443\u043c\u0430\u0433")
_NAMES = "(" + ", ".join(f"'{x}'" for x in (*LANYARDS, *LANYARD_NAMES)) + ")"
SKINNED = (f"o.status = 'active' AND (o.slug IN {_LIST} OR o.kind != 'school' AND "
           f"lower(replace(replace(replace(replace(o.name, '.', ''), ' ', ''), '-', ''), '_', '')) IN {_NAMES})")


# the schools' lanyards (their official shields and colours): each its own students' alone, by students.school,
# with no joining; web: awards.ts SCHOOL_LOOKS
SCHOOL_LANYARDS = ("site", "seogi", "geology", "business", "ise", "kma", "law", "sam", "sce", "smsgt", "sss")
# how prod's students.school writes a school beyond schools.json's names (the portal's older abbreviations)
_SCHOOL_ALIAS = {"\u0448\u044d\u0438\u043d\u0433\u0438": "seogi"}  # ShEiNGI


def _norm(s: str) -> str:
    return " ".join(s.lower().replace("\u0451", "\u0435").split())


def school_slug(school: str | None) -> str | None:
    """The school org's slug a student's school is, as the portal or Settings wrote it: its full name or abbreviation in
    any of the three languages (schools.json), its own slug or short name; None for none or not a KBTU school ("DIT")."""
    from ..clubs import SCHOOLS  # the schools' names: clubs imports this module
    k = _norm(school or "")
    if not k:
        return None
    for s in SCHOOLS:
        if k in {_norm(n) for n in (s["slug"], s["short"], *(s[lang][f] for lang in ("ru", "kk", "en") for f in ("name", "abbr") if s[lang].get(f)))}:
            return s["slug"]
    return _SCHOOL_ALIAS.get(k)


def _my_school_org(con, uid: int) -> int | None:
    """My school's org, when it has a lanyard (school_slug of students.school)."""
    s = one(con, "SELECT school FROM students WHERE user_id = ?", uid)
    slug = school_slug(s["school"] if s else None)
    if slug not in SCHOOL_LANYARDS:
        return None
    o = one(con, "SELECT id FROM orgs WHERE kind = 'school' AND status = 'active' AND slug = ?", slug)
    return o[0] if o else None


def _skin(con, uid: int) -> int | str | None:
    """The badge I show (badges as skins): a club's id, "sower" (the creator's own), None for KBTU's.
    My pick holds; a club picked holds while I'm in it. Never picked (or that club left): the creator's own for the
    creator; else the club I joined that has a badge (of several, where my role is highest, then the newest); else my
    school's; else KBTU's. A new club's badge or a school set comes by itself."""
    u = one(con, "SELECT skin_pick, skin_org, skin_look, is_founder FROM users WHERE id = ?", uid)
    if u["skin_pick"] == "kbtu":
        return None
    if u["is_founder"] and u["skin_pick"] in ("sower", None):
        return creator_look(u)
    if u["skin_pick"] == "sower" and u["skin_look"] in granted(con, uid):  # an archived look granted me; revoked, it falls through
        return u["skin_look"]
    if u["skin_pick"] == "org" and _skin_ok(con, uid, u["skin_org"]):
        return u["skin_org"]
    r = one(con, f"""SELECT o.id FROM org_members m JOIN orgs o ON o.id = m.org_id WHERE m.user_id = ? AND {SKINNED}
        ORDER BY CASE m.role WHEN 'president' THEN 4 WHEN 'vice' THEN 3 WHEN 'head' THEN 2 ELSE 1 END DESC, m.joined_at DESC LIMIT 1""", uid)
    if r:
        return r[0]
    # no club with a lanyard: my school's, once I have a school (KBTU's -> my school's -> my club's -> special)
    s = one(con, "SELECT school FROM students WHERE user_id = ?", uid)
    slug = school_slug(s["school"]) if s else None
    o = slug and one(con, "SELECT id FROM orgs WHERE slug = ? AND status = 'active'", slug)
    return o[0] if o else None


def creator_look(u) -> str:
    """The creator's own lanyard: an archived look he picked (`skin_look`, read only for him), else SOWER."""
    return u["skin_look"] if u["skin_look"] in ARCHIVE else "sower"


def granted(con, uid: int) -> list[str]:
    """The archived looks I may wear: all of them for the creator, else those granted me (look_grants)."""
    if one(con, "SELECT 1 FROM users WHERE id = ? AND is_founder = 1", uid):
        return list(ARCHIVE)
    return [r[0] for r in con.execute("SELECT look FROM look_grants WHERE user_id = ? ORDER BY look", (uid,)) if r[0] in ARCHIVE]


def _one_off(w: str, ref: set[str]) -> bool:
    """`w` is one of `ref`, or of 4+ letters and one letter added, dropped or changed from one of them."""
    def near(a: str, b: str) -> bool:  # `a` no shorter than `b`
        return (len(a) == len(b) and sum(x != y for x, y in zip(a, b)) == 1
                or len(a) == len(b) + 1 and any(a[:i] + a[i + 1:] == b for i in range(len(a))))
    return w in ref or any(min(len(w), len(r)) >= 4 and near(*sorted((w, r), key=len, reverse=True)) for r in ref)


def _skin_ok(con, uid: int, oid: int):
    """A club's lanyard is its members' alone, a school's its students' alone;
    read on every look, so a pick of a club I'm not in (or left), or of a school no longer mine, falls back by itself
    (`_skin`). The creator wears any."""
    if one(con, "SELECT 1 FROM users WHERE id = ? AND is_founder = 1", uid):
        return bool(one(con, f"SELECT 1 FROM orgs o WHERE o.id = ? AND ({SKINNED} OR o.status = 'active' AND o.kind = 'school' AND o.slug IN ("
                        + ", ".join(f"'{x}'" for x in SCHOOL_LANYARDS) + "))", oid))
    return bool(one(con, f"SELECT 1 FROM orgs o JOIN org_members m ON m.org_id = o.id AND m.user_id = ? WHERE o.id = ? AND {SKINNED}",
                    uid, oid)) or (oid is not None and oid == _my_school_org(con, uid))


def _qr_code(con, uid: int, col: str = "qr_code") -> str:
    """The secret half of my badge QR, or with "link_code" my invite link's code (r_: posted in chats, so never the
    badge's; shared cards carry seats.ev_ref instead): made on first use, random like a ticket code."""
    assert col in ("qr_code", "link_code")
    code = one(con, f"SELECT {col} FROM users WHERE id = ?", uid)[col]
    if not code:
        con.execute(f"UPDATE users SET {col} = ? WHERE id = ? AND {col} IS NULL",
                    ("".join(secrets.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ234567") for _ in range(10)), uid))
        code = one(con, f"SELECT {col} FROM users WHERE id = ?", uid)[col]
    return code
