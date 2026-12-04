"""The freshmen list (admin prefill-import, prefill-rest) and names in Latin from KBTU's directory."""
from __future__ import annotations

import contextlib
import json
import re
from collections import Counter

from ...db import tx
from ..core import _LAT, LATIN_NAME, STUDENT_ID, one, rows


SID_LOOKS = str.maketrans({"\u0412": "B", "\u0418": "B", "\u041c": "M"})  # Cyrillic Ve, I, Em typed for Latin B, B, M (I is B's key on the Russian layout)
_ZERO = str.maketrans("O\u041e", "00")  # an O, Latin or Cyrillic, where a digit goes
SID_SHAPE = re.compile("([0-9O\u041e]{2})([A-NP-Z]{1,2})([0-9O\u041e]{4,7})")  # core.STUDENT_ID, an O in a digit's place allowed (so never a letter)


def norm_sid(raw: object) -> str | None:
    """A list's student ID as the app writes it, or None: no guessing beyond the fixed table."""
    m = SID_SHAPE.fullmatch("".join(str(raw or "").split()).upper().translate(SID_LOOKS))
    sid = m and m[1].translate(_ZERO) + m[2] + m[3].translate(_ZERO)
    return sid if sid and STUDENT_ID.fullmatch(sid) and isinstance(c := core.course_of(sid), int) and 1 <= c <= 6 else None  # 4 digits: two letters only


def prefill_mine(p, first: str | None, last: str | None) -> bool:
    """The freshmen list's row is this KBTU account's: its name matches too, as a club roster's row (roster.same_person:
    Cyrillic or Latin, two words shared)."""
    from ... import roster  # imports logic: here, not at the top
    return roster.same_person(f"{p['last_name'] or ''} {p['first_name'] or ''} {p['middle_name'] or ''}", first or "", last or "")


def _from_list(con, uid: int, p) -> dict:
    """A freshmen list's row that is mine (ms_link): what my row lacks, the initiation badge if I came. Returns its names
    that are in Latin, for _fill_lat: a Latin middle name goes to middle_lat, never into the Cyrillic column."""
    lat = {c: p[k] for c, k in (("last_lat", "last_name"), ("first_lat", "first_name"), ("middle_lat", "middle_name"))
           if p[k] and LATIN_NAME.fullmatch(p[k])}
    con.execute("""UPDATE students SET middle_name = COALESCE(NULLIF(middle_name, ''), ?), school = COALESCE(NULLIF(school, ''), ?),
        phone = COALESCE(NULLIF(phone, ''), ?) WHERE user_id = ?""", (None if "middle_lat" in lat else p["middle_name"], p["school"], p["phone"], uid))
    if p["came"] and not one(con, "SELECT 1 FROM achievement_grants WHERE user_id = ? AND code = 'init26f'", uid):
        profiles._grant(con, None, uid, "init26f")
    return lat


LAT_COLS = ("last_lat", "first_lat", "middle_lat")
_LAT_WORD = re.compile(f"[{_LAT}]+(?:[-'][{_LAT}]+)*")


def latin_from_ms(profile: dict, middle: str | None = None) -> tuple[dict | None, str]:
    """My name in Latin from Microsoft's displayName, read word by word against its givenName and surname (Cyrillic in
    KBTU's directory): every word Latin letters only (no login, mail, initial, digits or
    note), each word one side's alone, both sides whole; one word more is the middle name only when it is my known one,
    else dropped; two more: nothing. A wrong Latin name would reach the university's lists, a missing one shows blank.
    (columns or None, why)"""
    from ... import roster  # imports logic: here, not at the top
    toks = str(profile.get("displayName") or "").split()
    given, sur = roster._words(profile.get("givenName")), roster._words(profile.get("surname"))
    if not toks or not given or not sur:
        return None, "empty"
    if not all(_LAT_WORD.fullmatch(t) for t in toks):
        return None, "script"
    side: dict[str, list[str]] = {"first": [], "last": [], "rest": []}
    for t in toks:
        w = roster._words(t)
        if w <= given and w <= sur:
            return None, "ambiguous"
        side["first" if w <= given else "last" if w <= sur else "rest"].append(t)
    if roster._words(" ".join(side["first"])) != given or roster._words(" ".join(side["last"])) != sur \
            or any(len(side[k]) != len({frozenset(roster._words(t)) for t in side[k]}) for k in ("first", "last")):
        return None, "side"  # a side missing, or a word written twice (Aidos Aidos)
    if len(side["rest"]) > 1:
        return None, "rest"
    mid = side["rest"][0] if side["rest"] and middle and roster._words(side["rest"][0]) == roster._words(middle) else None
    return {"first_lat": " ".join(side["first"]), "last_lat": " ".join(side["last"]), "middle_lat": mid}, "ok"


def _fill_lat(con, uid: int, profile: dict, listed: dict) -> int:
    """The Latin name columns still empty that I never corrected: from KBTU's directory, else my freshmen list row's.
    Never over a value or a fix of mine (a relink, the backfill). Returns how many columns it filled."""
    s = one(con, "SELECT middle_name, last_lat, first_lat, middle_lat, fixed FROM students WHERE user_id = ?", uid)
    ms = latin_from_ms(profile, s["middle_name"])[0] or {}
    sets = {c: v for c in LAT_COLS if (v := ms.get(c) or listed.get(c)) and s[c] is None and c not in s["fixed"].split(",")}
    if sets:
        con.execute(f"UPDATE students SET {', '.join(c + ' = ?' for c in sets)} WHERE user_id = ?", (*sets.values(), uid))
    return len(sets)


def latin_names(con, apply: bool = False) -> Counter:
    """admin latin-names: the shape of what KBTU's directory gives (counts only, never a value), and with
    `apply` the backfill of the students linked before the Latin columns, in one transaction (idempotent: empty columns only)."""
    from ... import roster
    n: Counter = Counter()
    cyr = re.compile("[\u0400-\u04ff]")
    with tx(con) if apply else contextlib.nullcontext():
        for s in rows(con, f"SELECT * FROM students s WHERE NOT {core.staff_sql()}"):
            n["students"] += 1
            ms = json.loads(s["ms_profile"] or "{}")
            n["ms_profile"] += bool(ms)
            n["middle_name_latin"] += bool(s["middle_name"] and LATIN_NAME.fullmatch(s["middle_name"]))
            n["name_cols_latin"] += any(s[c] and LATIN_NAME.fullmatch(s[c]) for c in ("first_name", "last_name"))
            for c in s["fixed"].split(","):
                n[f"fixed_{c}"] += bool(c)
            dn = str(ms.get("displayName") or "")
            if not dn.strip():
                continue
            n["display_name"] += 1
            toks = dn.split()
            n["script_" + ("junk" if re.search(r"[@_\d.]", dn) else "mixed" if cyr.search(dn) and re.search("[A-Za-z]", dn)
                           else "cyrillic" if cyr.search(dn) else "latin")] += 1
            n[f"tokens_{min(len(toks), 4)}"] += 1
            w0 = roster._words(toks[0])
            n["first_token_" + ("surname" if w0 and w0 <= roster._words(ms.get("surname")) else
                                "given" if w0 and w0 <= roster._words(ms.get("givenName")) else "neither")] += 1
            n["hyphen"] += "-" in dn
            n["apostrophe"] += "'" in dn
            n["accent"] += any(ord(ch) > 127 and not cyr.match(ch) for ch in dn)
            got, why = latin_from_ms(ms, s["middle_name"])
            n[f"parse_{why}"] += 1
            if got:
                n["parse_with_middle"] += bool(got["middle_lat"])
                n["would_fill"] += s["first_lat"] is None and "first_lat" not in s["fixed"].split(",")
            if apply:
                n["filled_columns"] += _fill_lat(con, s["user_id"], ms, {})
        for p in rows(con, "SELECT last_name, first_name, middle_name FROM prefill"):
            lat = [bool(p[k] and LATIN_NAME.fullmatch(p[k])) for k in ("last_name", "first_name")]
            n["prefill_" + ("latin" if all(lat) else "mixed" if any(lat) else "other")] += 1
            n["prefill_middle_latin"] += bool(p["middle_name"] and LATIN_NAME.fullmatch(p["middle_name"]))
    return n


PREFILL_COLS = ("email", "student_id", "last", "first", "middle", "school", "phone", "came")
PREFILL_KEEP = 180 * 86400  # one intake period, from the main list's load
_text = lambda x, k: " ".join(str(x or "").split())[:k] or None  # noqa: E731


def _prefill_sort(got: list[dict]) -> tuple[Counter, dict[str, dict], list[dict]]:
    """The freshmen list's rows sorted: the good ones by KBTU mail (one ID each, the ID one mail's), and the rest, each
    with its parsed mail (or "") and ID (or None)."""
    n = Counter(rows=len(got))
    good: dict[str, dict] = {}
    rest: list[dict] = []
    by_email: dict[str, list[dict]] = {}
    for r in got:  # each row lands in exactly one count: they add up to `rows` (bad_phone aside: the row stays)
        email, sid = "".join(str(r.get("email") or "").split()).lower(), norm_sid(r.get("student_id"))
        x = {**r, "raw_id": r.get("student_id"), "email": email, "student_id": sid, "came": int(str(r.get("came") or "").strip() == "1")}
        if not re.fullmatch(r"[a-z0-9._%+-]+@kbtu\.kz", email):
            n["bad_email"] += 1
            rest.append(x)
        elif not sid:
            n["bad_id"] += 1
            rest.append(x)
        else:
            by_email.setdefault(email, []).append(x)
            n["same"] += email in good  # the same mail again: one row, "came" if any of them says so
            good.setdefault(email, {**x, "came": 0})["came"] |= x["came"]
    for e in [e for e, xs in by_email.items() if len({x["student_id"] for x in xs}) > 1]:  # one mail, two IDs: which one is it
        n["dup_email"] += len(by_email[e])
        n["same"] -= len(by_email[e]) - 1
        rest += by_email[e]
        del good[e]
    ids = Counter(r["student_id"] for r in good.values())
    for e in [e for e, r in good.items() if ids[r["student_id"]] > 1]:  # one ID, two mails: a typo somewhere
        n["dup_id"] += 1
        rest.append(good.pop(e))
    return n, good, rest


def prefill_rest_import(con, got: list[dict], name: str) -> dict[str, int]:
    """The rest of a freshmen list (admin prefill-rest, the same CSV as prefill-import): the rows the main import didn't
    keep. A confirmed student whose KBTU mail or student ID the row has, and
    whose name it is: the badge if they came, nothing else (their profile is theirs: a phone they deleted must not
    come back), nothing stored. Otherwise the row waits in
    prefill_rest for ms_link: a KBTU mail only (else NULL), the ID only when it is valid and the list's one person's,
    the phone only well-formed; the ID as typed stays for the owner (never shown, never matched). A row with neither
    mail nor ID waits for the same intake period. Rows still in prefill, or kept once and gone since (used, or an
    account deleted: no student has its mail, and its ID wasn't held when the main import ran), are skipped. Each
    `name` once, after prefill-import ran it. Counts only. ValueError: ran already, or the main import never did."""
    _, good, rest = _prefill_sort(got)
    n = Counter(rows=len(got))
    # an ID given to two mails, or a mail given two IDs: which person is it? Those rows match by their mail only
    same = {(x["email"], x["student_id"], _text(x.get("last"), 40), _text(x.get("first"), 40)) for x in [*good.values(), *rest] if x["student_id"]}
    per_sid = Counter(sid for _, sid, *_ in same)
    per_mail = Counter(e for e, _ in {(e, sid) for e, sid, *_ in same} if e)
    shared = {sid for e, sid, *_ in same if per_sid[sid] > 1 or e and per_mail[e] > 1}
    with tx(con):
        main = one(con, "SELECT value FROM meta WHERE key = ?", f"prefill_list:{name}")
        if not main or int(main[0]) <= core.now() - PREFILL_KEEP or one(con, "SELECT 1 FROM meta WHERE key = ?", f"prefill_rest:{name}"):
            raise ValueError(name)  # a typo'd name would count every kept row gone, or store it again
        con.execute("INSERT INTO meta (key, value) VALUES (?, ?)", (f"prefill_rest:{name}", str(core.now())))
        for x in [*good.values(), *rest]:
            kbtu = x["email"] if re.fullmatch(r"[a-z0-9._%+-]+@kbtu\.kz", x["email"]) else None
            sid = x["student_id"] if x["student_id"] not in shared else None
            p = {"last_name": _text(x.get("last"), 40), "first_name": _text(x.get("first"), 40), "middle_name": _text(x.get("middle"), 40),
                 "school": _text(x.get("school"), 120), "phone": kz_phone(x.get("phone")), "came": x["came"]}
            s = kbtu and one(con, "SELECT * FROM students WHERE lower(email) = ? AND ms_oid IS NOT NULL", kbtu) \
                or sid and one(con, "SELECT * FROM students WHERE student_id = ? AND ms_oid IS NOT NULL", sid)
            if x["email"] in good and one(con, "SELECT 1 FROM prefill WHERE email = ?", x["email"]):
                n["in_prefill"] += 1
            elif s and prefill_mine(p, s["first_name"], s["last_name"]):
                if p["came"] and not one(con, "SELECT 1 FROM achievement_grants WHERE user_id = ? AND code = 'init26f'", s["user_id"]):
                    profiles._grant(con, None, s["user_id"], "init26f")
                    n["badged"] += 1
                n["matched"] += 1
            elif x["email"] in good and not one(con, "SELECT 1 FROM students WHERE lower(email) = ?", x["email"]) \
                    and not one(con, """SELECT 1 FROM students WHERE student_id = ? AND verified_at <= ?
                        UNION ALL SELECT 1 FROM prefill WHERE student_id = ? AND email != ?""", x["student_id"], int(main[0]), x["student_id"], x["email"]):
                n["gone"] += 1  # kept by the main import (its ID free then), used or deleted since: never back
            else:
                con.execute("""INSERT INTO prefill_rest (email, student_id, raw_id, last_name, first_name, middle_name, school, phone, came, loaded_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", (kbtu, sid, _text(x.get("raw_id"), 40), p["last_name"], p["first_name"],
                                                         p["middle_name"], p["school"], p["phone"], p["came"], int(main[0])))
                n["stored"] += 1
                n["sits"] += not kbtu and not sid
    return dict(n)


def prefill_import(con, got: list[dict], name: str) -> dict[str, int]:
    """The freshmen list (admin prefill-import): one row per KBTU mail. Each list `name` runs once (meta), so a row
    whose account was deleted never comes back. Dropped: a bad mail or ID, an ID given to two mails, a mail given two
    IDs, a mail or ID a student already has; a student already confirmed with the row's ID and name who came gets the badge
    now (badged). Counts only: the caller prints them, never a value. ValueError: this list ran already."""
    n, good, _ = _prefill_sort(got)
    with tx(con):
        if one(con, "SELECT 1 FROM meta WHERE key = ?", f"prefill_list:{name}"):
            raise ValueError(name)
        con.execute("INSERT INTO meta (key, value) VALUES (?, ?)", (f"prefill_list:{name}", str(core.now())))
        for r in good.values():
            s = one(con, "SELECT user_id, student_id, ms_oid, first_name, last_name FROM students WHERE lower(email) = ?", r["email"])
            if s and r["came"] and s["ms_oid"] and s["student_id"] == r["student_id"] \
                    and prefill_mine({"last_name": r.get("last"), "first_name": r.get("first"), "middle_name": r.get("middle")}, s["first_name"], s["last_name"]) \
                    and not one(con, "SELECT 1 FROM achievement_grants WHERE user_id = ? AND code = 'init26f'", s["user_id"]):
                profiles._grant(con, None, s["user_id"], "init26f")  # signed up before the list came: the badge, not the row
                n["badged"] += 1
            elif s:
                n["signed_up"] += 1
            elif one(con, "SELECT 1 FROM students WHERE student_id = ? UNION ALL SELECT 1 FROM prefill WHERE student_id = ? AND email != ?",
                     r["student_id"], r["student_id"], r["email"]):
                n["id_held"] += 1
            else:
                phone = kz_phone(r.get("phone"))
                n["bad_phone"] += bool(_text(r.get("phone"), 40) and not phone)  # kept without it: a bad export shows here
                # Correcting a pending row does not renew its original intake window.
                con.execute("""INSERT INTO prefill (email, student_id, last_name, first_name, middle_name, school, phone, came, loaded_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (email) DO UPDATE SET student_id = excluded.student_id,
                    last_name = excluded.last_name, first_name = excluded.first_name, middle_name = excluded.middle_name,
                    school = excluded.school, phone = excluded.phone, came = excluded.came""",
                            (r["email"], r["student_id"], _text(r.get("last"), 40), _text(r.get("first"), 40), _text(r.get("middle"), 40),
                             _text(r.get("school"), 120), phone, r["came"], core.now()))
                n["kept"] += 1
    return dict(n)


# Last: the package's other areas first, so all its names exist before any other domain loads (as when it
# was one module), then the other domains: they import this package too, and each needs the other's names
# only when a function runs
from . import badges, consents, deletion, journal, me_page, schedules, settings, signin  # noqa: E402,F401
from .. import core, profiles  # noqa: E402
from ..organizing import kz_phone  # noqa: E402
