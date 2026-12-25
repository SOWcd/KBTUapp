"""The clubs' rosters from DMP's Student Union sheet: DMP gave it and allowed its use; every
row waits in roster_pending for its student and stays theirs (the city hidden or deleted any time). A one-off until
everyone has signed up: the table is dropped by hand then.

Listed under my Telegram username but not signed in with Microsoft yet: a welcome with the clubs and positions only,
and the way to sign in. A verified university email and matching name identify a student's row. Other candidate rows
require confirmation by the club President, or DMP when there is no President. No student removes a row: a wrong one is for support.

The file never enters the repo: tools/roster_convert.py turns it into JSON beside it, `admin roster load` loads that."""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
import sqlite3

from .logic import academic_year, kz_phone, now, one, rows, set_role, tx

# Cyrillic (Russian and Kazakh) to plain Latin, the way names are spelled both ways; escapes keep the code ASCII
TRANSLIT = {"\u0430": "a", "\u0431": "b", "\u0432": "v", "\u0433": "g", "\u0434": "d", "\u0435": "e", "\u0437": "z",
            "\u0438": "i", "\u043a": "k", "\u043b": "l", "\u043c": "m", "\u043d": "n", "\u043e": "o", "\u043f": "p",
            "\u0440": "r", "\u0441": "s", "\u0442": "t", "\u0443": "u", "\u0444": "f", "\u0451": "e", "\u0436": "zh",
            "\u0439": "i", "\u0445": "h", "\u0446": "ts", "\u0447": "ch", "\u0448": "sh", "\u0449": "sh",
            "\u044a": "", "\u044b": "i", "\u044c": "", "\u044d": "e", "\u044e": "iu", "\u044f": "ia", "\u04d9": "a",
            "\u0493": "g", "\u049b": "k", "\u04a3": "n", "\u04e9": "o", "\u04b1": "u", "\u04af": "u", "\u04bb": "h",
            "\u0456": "i"}


def latin(s: str) -> str:
    return "".join(TRANSLIT.get(c, c) for c in s.lower())


def _words(name: str | None) -> set[str]:
    """A name's words as one spelling: Latin, lowercase, accents off (Ä, Ğ, ı), a hyphen inside a name dropped
    (Aru-Zhan for the list's one word), the usual both-ways spellings made one (Yerlan/Erlan, Zhanna/Janna, Akhmet/Ahmet, Qasym/Kasym, Shchukin/Shukin,
    Toktarbayev for the list's -aev), doubled letters single."""
    s = unicodedata.normalize("NFKD", latin(name or "").replace("\u0131", "i"))
    s = re.sub(r"(?<=\w)-(?=\w)", "", "".join(c for c in s if not unicodedata.combining(c)))
    out = set()
    for w in re.findall(r"[^\W\d_]+", s):
        for a, b in (("shch", "sh"), ("dzh", "zh"), ("kh", "h"), ("q", "k"), ("y", "i"), ("j", "zh")):
            w = w.replace(a, b)
        w = re.sub(r"([aeiou])ie", r"\1e", w)  # passport Latin "aye"/"iye" for the Cyrillic "ae"/"ie" (Abayeva, Aliyeva)
        out.add(re.sub(r"(.)\1+", r"\1", re.sub(r"^ie", "e", w)))
    return out


def same_person(sheet_name: str | None, first: str, last: str) -> bool:
    """The sheet's full name is this KBTU account's: two words shared, in any order (a one-off, keep it simple)."""
    return len(_words(sheet_name) & _words(f"{first} {last}")) >= 2


def expected_name(sheet, ms_oid, profile, manual, first, last) -> bool:
    """Corroborate a typed number with directory names, or the former portal's verified names."""
    if manual is None or manual:
        return False
    if ms_oid:
        ms = json.loads(profile or "{}")
        first, last = ms.get("givenName"), ms.get("surname")
    return bool(first and last and same_person(sheet, first, last))


# ------------------------------------------------------------ a sheet row, read (tools/roster_convert.py, tests)

PLAIN = {"", "member", "uchastnik", "chlen"}      # latin(): member in English, Russian or the sheets' Russian spelling
OFFICIAL = re.compile(r"^(?:vice|vitse)[\s-]*(?:president|prezident|predsedatel|leader)?$|^(?:president|prezident|predsedatel|leader)$")
NOT_DEPT = {"member", "president", "vice-president", "-", "—"}


def _dept(x: str | None) -> str | None:
    d = " ".join(str(x or "").split())
    d = re.sub(r"\s+depart?ament$|\s+department$", "", d, flags=re.I)
    return d if d and d.lower() not in NOT_DEPT and len(d) <= 40 else None  # a sentence typed into the column isn't one


def classify(position: str | None, dept_col: str | None = None) -> tuple[str, str | None, str | None]:
    """(role, title, department) from a sheet's position: president / vice / head / member; a head "of X" (or "X head")
    leads department X; a position that isn't a plain member or an official title is kept as the club role's name
    (HR, a dancer, Head of SMM). A former president ("ex ...") is a member who keeps the title."""
    raw = " ".join(str(position or "").split())
    p = latin(raw).strip(" .")
    dept = _dept(dept_col)
    if p in PLAIN:
        return "member", None, dept
    if re.match(r"^ex[\s.-]", p):
        return "member", raw, dept
    if re.match(r"^vi[ct]s?e[\s-]*head", p):  # the head's deputy: a member of that department
        m = re.search(r"head(?:\s+of)?\s+(.+)$", raw, re.I)
        return "member", raw, dept or (_dept(m.group(1)) if m else None)
    if OFFICIAL.match(p):
        return ("vice" if p.startswith("vi") else "president"), None, dept
    if re.match(r"^vi[ct]s?e\b|^vice", p):
        return "vice", raw, dept
    if p == "head" or re.match(r"^head\b", p) or p.endswith(" head"):
        m = re.match(r"(?i)^head(?:\s+of)?\s+(.+)$", raw) or re.match(r"(?i)^(.+?)\s+head$", raw)
        x = _dept(m.group(1)) if m else None
        return "head", (raw if p != "head" else None), dept or (x if x and x.lower() not in ("department", "departament") else None)
    m = re.match(r"(?i)^manager\s+of\s+(.+)$", raw)  # a department's manager: a member of it
    return "member", raw, dept or (_dept(m.group(1)) if m else None)


def course_of(year: str | None, ay: int | None = None) -> int | None:
    """The year of study from what the sheet says: 2, "3rd year", or the intake (23BD: entered in 2023)."""
    y = str(year or "").strip().upper()
    if m := re.match(r"^(\d{2})(?:B|M)", y):
        n = (ay or academic_year()) % 100 - int(m.group(1)) + 1
        return n if 1 <= n <= 6 else None
    m = re.match(r"^([1-6])(?:\D|$)", y)
    return int(m.group(1)) if m else None


def tg_of(x: str | None) -> str | None:
    t = re.sub(r"^(?:https?://)?(?:t|telegram)\.me/|^@", "", str(x or "").strip(), flags=re.I).strip().lstrip("@").lower()
    return t if re.fullmatch(r"[a-z][a-z0-9_]{3,31}", t) else None


def email_of(x: str | None) -> str | None:
    e = str(x or "").strip().lower()
    return e if re.fullmatch(r"[^@\s]{1,64}@[a-z0-9.-]{3,190}\.[a-z]{2,}", e) else None


def row_key(r: dict) -> str:
    return hashlib.sha1("|".join(str(r.get(k) or "") for k in ("sheet", "full_name", "tg", "email", "position")).encode()).hexdigest()


# ------------------------------------------------------------ loading (admin roster load)

COLS = ("sheet", "position", "title", "role", "dept", "full_name", "school", "year", "course", "city", "phone", "tg", "email")


def load(con, items: list[dict], orgmap: dict) -> dict:
    """The converter's rows, each sheet into the org the map names (a slug, or {"new": {name, short, emoji}}: created
    official). Again with the same file: nothing more. Then everyone already in the app whose row it is joins."""
    from .logic import create_org, org_name
    missing = sorted({r["sheet"] for r in items} - set(orgmap))
    if missing:
        raise ValueError(f"sheets without an org in the map: {missing}")
    added, made = 0, []
    with tx(con):
        org = {}
        for sheet, to in orgmap.items():
            if isinstance(to, str):
                o = one(con, "SELECT id FROM orgs WHERE slug = ?", to)
                if not o:
                    raise ValueError(f"{sheet}: no org {to}")
                org[sheet] = o["id"]
            else:
                new = to["new"]
                o = one(con, "SELECT id FROM orgs WHERE lower(name) = lower(?) AND status != 'archived'", org_name(new["name"])[0])  # as create_org names it
                if not o:
                    made.append(new["name"])
                org[sheet] = o["id"] if o else create_org(con, None, new["name"], new["short"], new.get("emoji", "sparkles_3d"), True)
        for r in items:
            if one(con, "SELECT 1 FROM meta WHERE key = ?", f"roster_done:{row_key(r)}"):
                continue
            v = {k: r.get(k) for k in COLS}
            v["phone"] = kz_phone(v["phone"]) if v["phone"] else None
            if con.execute(f"""UPDATE roster_pending SET {', '.join(k + ' = ?' for k in COLS)} WHERE key = ?""",
                           (*v.values(), row_key(r))).rowcount:
                continue  # keep the claim, door key and hand marks while correcting the pending row
            added += con.execute(f"""INSERT OR IGNORE INTO roster_pending (key, org_id, {', '.join(COLS)}, created_at)
                VALUES (?, ?, {', '.join('?' * len(COLS))}, ?)""", (row_key(r), org[r["sheet"]], *v.values(), now())).rowcount
    joined, as_vice = 0, 0
    for (uid,) in rows(con, """SELECT DISTINCT u.id FROM users u LEFT JOIN students s ON s.user_id = u.id
            WHERE lower(u.tg_username) IN (SELECT tg FROM roster_pending) OR lower(s.email) IN (SELECT email FROM roster_pending)"""):
        got = match(con, uid)
        joined += len(got)
        as_vice += sum(v for _, v in got)
    return {"rows": len(items), "added": added, "orgs_made": made, "joined": joined, "president_as_vice": as_vice}


# ------------------------------------------------------------ claiming

def _mine(con, uid: int) -> tuple[sqlite3.Row | None, list[sqlite3.Row]]:
    """The student's KBTU account and the rows that may be theirs (their username or e-mail; none they said aren't)."""
    s = one(con, """SELECT s.first_name, s.last_name, s.email, s.ms_oid, s.ms_profile, s.manual, u.tg_username FROM users u JOIN students s ON s.user_id = u.id
        WHERE u.id = ? AND s.manual = 0""", uid)
    if not s:
        return None, []
    found = rows(con, """SELECT * FROM roster_pending WHERE ((tg IS NOT NULL AND tg = lower(?)) OR (email IS NOT NULL AND email = lower(?)))
        AND NOT EXISTS (SELECT 1 FROM roster_rejections x WHERE x.row_id = roster_pending.id AND x.user_id = ?)
        AND NOT EXISTS (SELECT 1 FROM org_bans b WHERE b.org_id = roster_pending.org_id AND b.user_id = ?) ORDER BY id""",
                 s["tg_username"] or "", s["email"] or "", uid, uid)  # a club's ban outranks the sheet (join): not theirs to match or claim
    return s, found


def due(con, uid: int) -> bool:
    """A row match would join (a read, so /api/me takes the write lock only then, never on every open for a row
    that waits for a claim)."""
    s, found = _mine(con, uid)
    return any(_verified(con, r, s) for r in found)


def _verified(con, r, s) -> bool:
    """...and never a role that opens other people's data: a KBTU password alone would take it (signin.guarded), so a person confirms the claim."""
    return bool(r["email"] and r["email"] == (s["email"] or "").lower()
                and expected_name(r["full_name"], s["ms_oid"], s["ms_profile"], s["manual"], s["first_name"], s["last_name"])
                and not _guarded(con, r))


def _guarded(con, r) -> bool:
    from .logic.account.signin import leads_guarded
    return r["role"] != "member" and one(con, f"SELECT 1 FROM roster_pending m JOIN orgs o ON o.id = m.org_id WHERE m.id = ? AND {leads_guarded(con)}", r["id"]) is not None


def match(con, uid: int) -> list[tuple[int, bool]]:
    """Only a verified university email and directory name may grant the row's role and private fields."""
    with tx(con):
        s, found = _mine(con, uid)
        out = []
        for r in found:
            if _verified(con, r, s) and (vice := join(con, uid, r)) is not None:
                out.append((r["org_id"], vice))
        return out


def asks(con, uid: int) -> list[sqlite3.Row]:
    """Candidate rows that require the President's or DMP's confirmation."""
    return _asks_from(con, uid, *_mine(con, uid))


def _asks_from(con, uid: int, s: sqlite3.Row | None, found: list[sqlite3.Row]) -> list[sqlite3.Row]:
    return [r for r in found if r["claimed_by"] != uid and not _verified(con, r, s)]


def join(con, uid: int, r: sqlite3.Row, trusted: bool = True, promote: bool = False) -> bool | None:
    """The row made real; what the app already has wins: a membership held keeps its role, a missing one
    is added (a President on the sheet where the club already has another in the app: Vice), and the position as the
    club role's name, the department, the city, the year and the phone fill only what's empty. Then the row goes.
    trusted=False (a claim confirmed by a person): never the row's city, year or phone (maybe someone else's).
    promote: a member who claimed an officer's row, now confirmed, takes the row's role. True when a President on the
    sheet came in as Vice."""
    oid = r["org_id"]
    vice = False
    with tx(con):
        m = one(con, "SELECT role, role_id FROM org_members WHERE org_id = ? AND user_id = ?", oid, uid)
        if not m and one(con, "SELECT 1 FROM org_bans WHERE org_id = ? AND user_id = ?", oid, uid):
            return None  # the club's ban outranks the sheet (a match, a claim, a yes on one): the row stays
        if m and promote and m["role"] == "member" and r["role"] != "member":
            m = None  # set below like a new one: a President's row where the club has one becomes Vice
        role = m["role"] if m else r["role"]
        if not m:
            if role == "president" and one(con, "SELECT 1 FROM org_members WHERE org_id = ? AND role = 'president'", oid):
                role, vice = "vice", True
            set_role(con, None, uid, oid, role, "roster")
        if r["title"] and role != "president":
            mine = one(con, "SELECT role_id FROM org_members WHERE org_id = ? AND user_id = ?", oid, uid)["role_id"]
            fixed = mine is None or one(con, "SELECT fixed FROM org_roles WHERE id = ?", mine)["fixed"]
            if fixed:  # a role name the club gave in the app stays
                t = one(con, "SELECT id, level FROM org_roles WHERE org_id = ? AND lower(name) = lower(?)", oid, r["title"][:40])
                # a club's own role may carry rights: a claim without a verified match never takes one, nor anyone one of
                # another level than the row's (else a member's row titled as the club's Vice-level "HR" gets its rights)
                if t and (not trusted or t["level"] != role):
                    tid = None
                else:
                    tid = t["id"] if t else con.execute("""INSERT INTO org_roles (org_id, name, color, level, created_at) VALUES (?, ?, ?, ?, ?)""",
                                                        (oid, r["title"][:40], {"vice": "#7C4DFF", "head": "#3B6BFF"}.get(role, "#8E8E93"), role, now())).lastrowid
                if tid:
                    con.execute("UPDATE org_members SET role_id = ? WHERE org_id = ? AND user_id = ?", (tid, oid, uid))
        if r["dept"] and not one(con, """SELECT 1 FROM member_tags mt JOIN org_tags g ON g.id = mt.tag_id
                WHERE g.org_id = ? AND mt.user_id = ? AND g.department = 1""", oid, uid):
            g = one(con, "SELECT id, department FROM org_tags WHERE org_id = ? AND lower(name) = lower(?)", oid, r["dept"][:40])
            gid = g["id"] if g else con.execute("INSERT INTO org_tags (org_id, name, color, department, created_at) VALUES (?, ?, '#3B6BFF', 1, ?)",
                                                (oid, r["dept"][:40], now())).lastrowid
            if g and not g["department"]:
                con.execute("UPDATE org_tags SET department = 1 WHERE id = ?", (gid,))
            con.execute("INSERT OR IGNORE INTO member_tags (tag_id, user_id) VALUES (?, ?)", (gid, uid))
        if r["city"] and trusted:
            con.execute("UPDATE users SET city = COALESCE(city, ?) WHERE id = ?", (r["city"][:60], uid))
        if trusted:
            con.execute("""UPDATE students SET course_year = CASE WHEN course IS NULL AND ? IS NOT NULL THEN ? ELSE course_year END,
                course = COALESCE(course, ?), phone = COALESCE(phone, ?) WHERE user_id = ?""", (r["course"], academic_year(), r["course"], r["phone"], uid))
        con.execute("INSERT INTO roster_toasts (user_id, org_id, title, at) VALUES (?, ?, ?, ?)", (uid, oid, r["title"], now()))
        # marked by hand at a door before they had the app (the old team list): the mark is theirs now, still a hand one
        con.execute("""INSERT INTO qr_marks (session_id, user_id, scanned_at, done_at, marked_by, hand)
            SELECT h.session_id, ?, h.at, h.at, h.marked_by, 1 FROM qr_hand_marks h JOIN qr_sessions s ON s.id = h.session_id AND s.org_id = ?
            WHERE h.who = ?
            ON CONFLICT (session_id, user_id) DO UPDATE SET done_at = excluded.done_at, marked_by = excluded.marked_by, hand = 2
            WHERE qr_marks.done_at IS NULL""", (uid, oid, f"r{r['door_key']}"))
        con.execute("DELETE FROM roster_pending WHERE id = ?", (r["id"],))  # its hand marks with it (trigger qr_hand_roster_gone)
        con.execute("INSERT OR IGNORE INTO meta (key, value) VALUES (?, ?)", (f"roster_done:{r['key']}", str(now())))  # a reload skips it
    return vice


def claim(con, uid: int, rid: int) -> None:
    """Request approval for a candidate row before granting membership or assigning attendance."""
    from .logic import ApiError, notify
    with tx(con):
        r = next((x for x in asks(con, uid) if x["id"] == rid), None)
        if r is None:
            raise ApiError("not_found")
        if r["claimed_by"]:  # another student's claim on it waits: never overwritten
            raise ApiError("conflict")
        con.execute("UPDATE roster_pending SET claimed_by = ? WHERE id = ?", (uid, rid))
        for (aid,) in _approvers(con, r["org_id"]):
            notify(con, aid, "roster_claim", f"rq:{rid}:{uid}")


def _approvers(con, oid: int) -> list:
    """Who confirms a claim: the club's President; with none, DMP's leads (an overseeing org's non-members)."""
    p = rows(con, "SELECT user_id FROM org_members WHERE org_id = ? AND role = 'president'", oid)
    return p or rows(con, """SELECT DISTINCT m.user_id FROM org_members m JOIN orgs o ON o.id = m.org_id
        WHERE o.can_oversee = 1 AND m.role != 'member'""")


def _approves(con, v, oid: int) -> bool:
    from .logic import overseer
    pres = one(con, "SELECT user_id FROM org_members WHERE org_id = ? AND role = 'president'", oid)
    return (pres and pres["user_id"] == v.id and v.student) or (not pres and overseer(con, v))


def requests(con, v, org: int | None = None) -> list[dict]:
    """The claims I confirm: the student's KBTU name beside the sheet's (the President knows their people), the
    position and department; for DMP, the clubs with no President. org: that club's alone (its Studio; an admin's
    DMP fallback lives in the Admin sheet, never in a club's Studio)."""
    out, allowed = [], {}
    for r in rows(con, """SELECT r.*, s.first_name, s.last_name FROM roster_pending r JOIN students s ON s.user_id = r.claimed_by
            WHERE r.claimed_by IS NOT NULL AND (? IS NULL OR r.org_id = ?) ORDER BY r.id""", org, org):
        if r["org_id"] not in allowed:
            allowed[r["org_id"]] = _approves(con, v, r["org_id"])
        if allowed[r["org_id"]]:
            out.append({"id": r["id"], "org": r["org_id"], "title": r["title"], "role": r["role"], "dept": r["dept"],
                        "sheetName": r["full_name"], "name": f"{r['first_name']} {r['last_name']}".strip(), "user": r["claimed_by"]})
    return out


def decide(con, v, rid: int, ok: bool) -> None:
    """The President (or DMP) on a claim: it's them (joined with the row's data, a toast on their next open) or not
    (the row stays for the right person, flagged). Audited by the club, never the sheet's name."""
    from .logic import ApiError, decided, log_action
    from .logic.account.signin import just_moved
    with tx(con):  # read and decided in one: a second tap (or a second DMP person) finds it decided
        r = one(con, "SELECT * FROM roster_pending WHERE id = ?", rid)
        done = one(con, "SELECT data FROM audit_log WHERE target = ? AND action IN ('roster_ok', 'roster_no') ORDER BY id DESC LIMIT 1", f"roster:{rid}")
        org = r["org_id"] if r else json.loads(done["data"]).get("org") if done else None
        if org is None:
            raise ApiError("not_found")
        if not _approves(con, v, org):  # before saying who decided: that's only the club's own business
            raise ApiError("forbidden")
        if not r or r["claimed_by"] is None:  # confirmed (the row went) or turned down (unclaimed) a moment ago
            raise decided(con, f"roster:{rid}") if done else ApiError("not_found")
        if ok:
            if _guarded(con, r) and just_moved(con, r["claimed_by"]):  # the approver sees the right name either way
                raise ApiError("conflict", "just_moved")
            if join(con, r["claimed_by"], r, trusted=False, promote=True) is None:
                raise ApiError("forbidden", "banned")
        else:
            con.execute("INSERT INTO roster_rejections (row_id, user_id) VALUES (?, ?)", (rid, r["claimed_by"]))
            con.execute("UPDATE roster_pending SET claimed_by = NULL WHERE id = ?", (rid,))
        log_action(con, v.id, "roster_ok" if ok else "roster_no", f"roster:{rid}", json.dumps({"org": org}))



def mine(con, uid: int) -> dict | None:
    """For /api/me. Not signed in with Microsoft yet but listed under my Telegram username: the welcome (the way in), only the clubs and positions, nothing more before Microsoft says who I am. Signed in: the clubs just
    joined (a toast each, until seen) and the rows to ask about (no phone, no city: maybe someone else's)."""
    s, found = _mine(con, uid)
    if not s:
        u = one(con, "SELECT tg_username FROM users WHERE id = ?", uid)
        found = rows(con, """SELECT DISTINCT org_id, title, role FROM roster_pending WHERE tg = lower(?)
            AND NOT EXISTS (SELECT 1 FROM roster_rejections WHERE row_id = roster_pending.id) ORDER BY id""",
                     u["tg_username"] or "") if u and u["tg_username"] else []
        return {"welcome": [{"org": r["org_id"], "title": r["title"], "role": r["role"]} for r in found]} if found else None
    joined = rows(con, "SELECT org_id, title FROM roster_toasts WHERE user_id = ? ORDER BY at", uid)
    ask = _asks_from(con, uid, s, found)
    if not joined and not ask:
        return None
    return {"joined": [{"org": r["org_id"], "title": r["title"]} for r in joined],
            "ask": [{"id": r["id"], "org": r["org_id"], "title": r["title"], "role": r["role"], "dept": r["dept"]} for r in ask]}


def seen(con, uid: int) -> None:
    con.execute("DELETE FROM roster_toasts WHERE user_id = ?", (uid,))
