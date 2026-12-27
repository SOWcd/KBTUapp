"""Signing in with the KBTU Microsoft account and what it confirms: a pending sign-in, its claim from the Mini App, the
student ID that someone else holds, KBTU staff, DMP's list, invite links."""
from __future__ import annotations

import hmac
import json
import re
import secrets
import sqlite3
from collections.abc import Callable

from ...db import tx
from ..core import ApiError, Viewer, one, rows


def ms_link(con, uid: int, who: dict) -> None:
    """A student signed in with the KBTU Microsoft account (msauth.py): confirmed, with that account's email, and its
    names over typed ones (otherwise "confirmed" proved nothing about who it is); the old portal's
    names stay (they came from KBTU already). Whoever's invite link brought them now counts it (awards.brought)."""
    from ... import checkin  # imports logic: here, not at the top
    by = one(con, """SELECT u.referred_by FROM users u JOIN students s ON s.user_id = u.id AND s.manual = 1 WHERE u.id = ?""", uid)
    before = _levels(con, by[0]) if by and by[0] else None
    con.execute("""UPDATE students SET ms_oid = ?, email = ?, manual = 0, verified_at = ?, ms_profile = ?,
        first_name = CASE WHEN manual = 1 THEN COALESCE(NULLIF(?, ''), first_name) ELSE first_name END,
        last_name = CASE WHEN manual = 1 THEN COALESCE(NULLIF(?, ''), last_name) ELSE last_name END WHERE user_id = ?""",
                (who["oid"], who["email"], core.now(), json.dumps(who.get("profile") or {}, ensure_ascii=False), who["first"], who["last"], uid))
    con.execute("DELETE FROM meta WHERE key = ?", (f"ms:{uid}",))
    chatsync.check_later(con, uid)  # verified: a club chat they're in already counts (once they agree to the policy in force)
    # the freshmen list's row for this mail (typed at registration, so a classmate's by mistake is possible): mine only
    # when the name matches too. Mine: what my row lacks, the initiation badge, then gone. Not mine: nothing, it stays.
    # Mine, the owner hears (ids only) what to check: another ID than the row's, the row's ID held. Not mine, silence: nothing
    # was used, and an alert he can't act on is noise
    p = one(con, "SELECT * FROM prefill WHERE email = ?", str(who["email"] or "").lower())
    s = one(con, "SELECT first_name, last_name, student_id FROM students WHERE user_id = ?", uid)
    if p:
        mine = prefill_mine(p, s["first_name"], s["last_name"])
        held = one(con, "SELECT user_id FROM students WHERE student_id = ? AND user_id != ?", p["student_id"], uid)
        alert = (None if not mine else ("prefill_id_held", f"ph:{uid}:{held[0]}") if held
                 else ("prefill_other_id", f"pf:{uid}") if s["student_id"] != p["student_id"] else None)
        for (owner,) in rows(con, "SELECT id FROM users WHERE is_founder = 1 AND role = 'admin' AND tg_id > 0") if alert else []:
            notify(con, owner, *alert)
    listed = {}
    if p and mine:
        con.execute("DELETE FROM prefill WHERE email = ?", (p["email"],))
        listed = _from_list(con, uid, p)
    # the rest of that list (prefill_rest_import): a row with my KBTU mail or my student ID, and my name. Never the ID
    # (it is mine already); what my row lacks, the badge; then gone. No alert: nothing of it is used unchecked
    for r in rows(con, "SELECT * FROM prefill_rest WHERE email = ? OR student_id = ?", str(who["email"] or "").lower(), s["student_id"]):
        if prefill_mine(r, s["first_name"], s["last_name"]):
            con.execute("DELETE FROM prefill_rest WHERE id = ?", (r["id"],))
            listed = {**_from_list(con, uid, r), **listed}  # the main list's row first
    _fill_lat(con, uid, who.get("profile") or {}, listed)
    guests.claim(con, uid)
    checkin.became_student(con, uid)  # a QR scan waiting for the sign-up counts now (the form's and the relink's path)
    if before is not None:
        _celebrate(con, by[0], before)



CARD = re.compile(r"fp|(?:ev|fp)_\d{1,12}|aw_[a-z0-9_]{1,40}")  # which shared card was opened: the deep link's kind and id
LINKS_A_DAY = 5  # opens one opener can add to one sharer a day: cycling through every event's card is no way up


def refer(con, v: Viewer, code: object, link: object = "") -> None:
    """Opened by someone's invite link (r_<their link code>, never a user ID), a card they shared (ev_, fp_, aw_ with
    their share code, seats.ev_ref: it names nobody and adds no friend) or their profile QR (u_<id>_<badge code>, the
    same QR the invite sheet shows; both halves must match), or by a link the owner named (l_, named_link): the first link
    wins, and only before I signed in with KBTU; it counts for them once I have (ms_link). Any open, signed in or not, adds
    to their opens: once per opener per link per day (raw taps are a game), at most LINKS_A_DAY from one opener a day. Which
    link it was follows from whose code matched; the caller's word (link) only tells one shared card from another. A banned
    person's codes match nothing."""
    m = re.fullmatch(r"(?:(\d{1,12})_)?([A-Z2-7]{10})", code) if isinstance(code, str) else None
    if not m:
        raise ApiError("bad_input")
    if m[1]:
        by = one(con, "SELECT id, 'u' AS link FROM users WHERE id = ? AND qr_code = ? AND id != ? AND banned_at IS NULL", int(m[1]), m[2], v.id)
    else:
        by = one(con, """SELECT id, 'r' AS link FROM users WHERE link_code = ? AND id != ? AND banned_at IS NULL
            UNION ALL SELECT user_id, 'l' FROM named_links WHERE code = ?""", m[2], v.id, m[2])
    link = by["link"] if by else link if isinstance(link, str) and CARD.fullmatch(link) else ""  # an older app's or an odd one: one key, the referral still counts
    if not by and not m[1]:  # a shared card's code: only students' cards carry one
        # ponytail: one HMAC per student (microseconds each) per shared card opened; a stored code at 100k
        by = next((s for s in rows(con, "SELECT s.user_id AS id FROM students s JOIN users u ON u.id = s.user_id AND u.banned_at IS NULL WHERE s.user_id != ?", v.id)
                   if hmac.compare_digest(ev_ref(s["id"]), m[2])), None)
    if not by:
        return
    day = core.day_of(core.now())
    with tx(con):
        if not one(con, "SELECT 1 FROM students WHERE user_id = ? AND manual = 0", v.id):  # signed in with KBTU: too late
            con.execute("UPDATE users SET referred_by = ? WHERE id = ? AND referred_by IS NULL", (by["id"], v.id))
        if one(con, "SELECT COUNT(*) FROM link_opens WHERE sharer_id = ? AND opener_id = ? AND day = ?", by["id"], v.id, day)[0] < LINKS_A_DAY \
                and con.execute("INSERT OR IGNORE INTO link_opens (sharer_id, opener_id, day, link) VALUES (?, ?, ?, ?)",
                                (by["id"], v.id, day, link)).rowcount:
            con.execute("UPDATE users SET link_opens = link_opens + 1 WHERE id = ?", (by["id"],))


def named_link(con, name: str) -> str:
    """The code of the owner's invite link with this name (a contact, a channel, a poster), made on first use: opened as
    l_<code>, it counts by refer's rules, as a student's own r_ does (daily._links compares them)."""
    name = " ".join(name.split())
    if not 1 <= len(name) <= 60:
        raise ApiError("bad_input", "name")
    with tx(con):
        if r := one(con, "SELECT code FROM named_links WHERE name = ?", name):
            return r[0]
        code = "".join(secrets.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ234567") for _ in range(10))  # as badges._qr_code's
        con.execute("INSERT INTO named_links (user_id, name, code, created_at) VALUES (?, ?, ?, ?)", (deletion._placeholder(con), name, code, core.now()))
        return code


def forget_opens(con) -> None:
    """Who opened whose link is kept for the once-a-day check only: the counts stay, the pairs go at the nightly
    sweep (the encrypted backups hold them for their own 30 days, as every table)."""
    con.execute("DELETE FROM link_opens WHERE day < ?", (core.day_of(core.now()),))


def ms_remember(con, uid: int, who: dict) -> None:
    """Signed in with Microsoft before typing the student ID and year: kept a week (MS_KEEP) for kbtu_manual"""
    con.execute("INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                (f"ms:{uid}", json.dumps({**who, "at": core.now()})))


MS_KEEP = 7 * 86400  # a Microsoft sign-in waits a week for the student ID and year (a day is too short)


def ms_pending(con, uid: int) -> dict | None:
    who = json.loads(r[0]) if (r := one(con, "SELECT value FROM meta WHERE key = ?", f"ms:{uid}")) else None
    return who if who and who["at"] > core.now() - MS_KEEP else None


def ms_check(con, uid: int, who: dict):
    """Whether this Microsoft account may go on this Telegram (raises why not); my student row, if any."""
    other = one(con, "SELECT user_id FROM students WHERE ms_oid = ?", who["oid"])
    if other and other[0] != uid:
        raise ApiError("conflict", "linked")  # this Microsoft account is someone else's student already
    mine = one(con, "SELECT ms_oid FROM students WHERE user_id = ?", uid)
    if mine and mine[0] and mine[0] != who["oid"]:
        raise ApiError("conflict", "other_ms")  # already confirmed with another KBTU account: no silent swap
    return mine


MS_CLAIM_TTL = 15 * 60  # the browser's way back into the Mini App (msauth.TTL, the link's own life)


def ms_hold(con, uid: int, who: dict, app: str = "") -> str:
    """A Microsoft sign-in done in a browser waits for the Mini App of the Telegram that started it: the browser gets a
    one-time secret for the app's start link, so a sign-in link sent to someone else can't tie their account to the
    sender's Telegram (only their own app opens, and it is not his). app: the iPhone app's session that asked (its signed
    mark in the link, msauth.from_app): it alone takes it, never a Telegram, and never without the secret."""
    try:
        ms_check(con, uid, who)  # the browser hears "linked" / "other_ms" at once
    except ApiError as e:
        if not _movable(con, uid, e):
            raise
    secret = secrets.token_urlsafe(18)
    con.execute("INSERT INTO meta (key, value) VALUES (?, ?)", (f"ms_claim:{secret}", json.dumps({"uid": uid, "who": who, "at": core.now(), "app": app})))
    return secret


def ms_release(con, secret: str) -> None:
    """The browser's "it didn't open": the start link never reached the Mini App (Telegram's own browser on Android shows
    t.me as a web page), so the one who signed in agrees, seeing the Telegram's name, that its app may take the sign-in
    by itself (ms_claim with no secret). The same guard the page's "Link to <name>?" tap was: a forwarded link still
    binds nothing unseen."""
    if not re.fullmatch(r"[\w-]{24}", secret) or not con.execute(
            "UPDATE meta SET value = json_set(value, '$.open', 1) WHERE key = ? AND json_extract(value, '$.at') >= ? AND COALESCE(json_extract(value, '$.app'), '') = ''",
            (f"ms_claim:{secret}", core.now() - MS_CLAIM_TTL)).rowcount:
        raise ApiError("forbidden", "ms")


def ms_claim(con, v: Viewer, secret: str, session: Callable[[], str] = lambda: "") -> bool:
    """The Mini App's own step after the browser: only the Telegram that started the sign-in takes it (ms_apply's bool).
    No secret: my newest sign-in the browser released (ms_release), when the start link didn't bring it. The secret from
    another Telegram proves the link was forwarded: the hold is gone for good (were it kept, the page's
    "Doesn't open?" would lead the one who signed in to release it to the link's sender). session: which session of
    the iPhone app calls, read again under the write lock (a sign-out meanwhile wins); it takes only what its own sheet brought (and a Mini App never takes that)."""
    if session() and not secret:
        raise ApiError("forbidden", "ms")
    released = not secret  # a move needs the start link's secret: a release is one tap on a page a phisher can forward
    if not secret:  # read first: no write lock for the usual "nothing waits"
        mine = one(con, """SELECT key FROM meta WHERE key >= 'ms_claim:' AND key < 'ms_claim;' AND json_extract(value, '$.uid') = ?
            AND json_extract(value, '$.open') = 1 ORDER BY json_extract(value, '$.at') DESC LIMIT 1""", v.id)
        secret = mine[0][len("ms_claim:"):] if mine else ""
    with tx(con):
        app = session()
        row = one(con, "DELETE FROM meta WHERE key = ? RETURNING value", f"ms_claim:{secret}") if re.fullmatch(r"[\w-]{24}", secret) else None
        held = json.loads(row[0]) if row else None
        if held and held["uid"] == v.id and held["at"] >= core.now() - MS_CLAIM_TTL and held.get("app", "") == app:
            return ms_apply(con, v.id, held["who"], move_ok=not released, app=app)
    raise ApiError("forbidden", "ms")


def staff_row(con, uid: int, first: str, last: str, school: str | None = None, consent: str = "staff") -> None:
    """A KBTU staff member acts as a student: no student ID of theirs exists, so a placeholder no real one can
    match (`staff<id>`). The 'staff' admission marker is set by the creator (kbtu.admin staff). A Microsoft sign-in
    via staff_ok supplies the accepted policy version instead."""
    t = core.now()
    con.execute("""INSERT INTO students (user_id, student_id, first_name, last_name, school, consent_version, consent_at,
        verified_at, synced_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""", (uid, f"staff{uid}", first, last, school, consent, t, t, t))


def staff_ok(con, uid: int, who: dict | None) -> bool:
    """The creator said this account is KBTU staff (kbtu.admin staff-ok), and Microsoft doesn't call it a student: its
    sign-in asks no student ID; DMP's list (kbtu.admin dmp) is the same word given ahead. Office membership, roles,
    audit lines: never a reason."""
    if not one(con, "SELECT 1 FROM staff_ok WHERE user_id = ?", uid) and not dmp_listed(con, uid):
        return False
    # ponytail: KBTU's directory field read as is; "student" anywhere in it wins (exact values unmeasured)
    return "student" not in str(((who or {}).get("profile") or {}).get("companyName") or "").lower()


_DMP_MINE = "FROM dmp_list d JOIN users u ON u.id = ? AND d.tg_id = u.tg_id"  # the id alone: a stored username can be stale


def dmp_listed(con, uid: int):
    """This Telegram on DMP's list (kbtu.admin dmp), by its id (a username row binds to one first: dmp_bind)."""
    return one(con, "SELECT d.* " + _DMP_MINE, uid)


def dmp_bind(con, tg: dict) -> None:
    """A username on DMP's list binds to the Telegram whose own signed data (a Mini App open, never a browser session's
    stored name) shows it first; from then on only that id counts, whoever holds the name next. The same person listed
    by id too: one row."""
    name = tg.get("username")
    if not isinstance(name, str) or not name or not one(con, "SELECT 1 FROM dmp_list WHERE tg_username = ? AND tg_id IS NULL", name):
        return  # the usual open: one indexed read
    # ponytail: a handle given away before its owner's first open binds to its new holder; `dmp list` shows whom
    with tx(con):
        if one(con, "SELECT 1 FROM dmp_list WHERE tg_id = ?", tg["id"]):
            con.execute("DELETE FROM dmp_list WHERE tg_username = ? AND tg_id IS NULL", (name,))
            con.execute("UPDATE dmp_list SET tg_username = ? WHERE tg_id = ? AND tg_username IS NULL", (name, tg["id"]))
        else:
            con.execute("UPDATE dmp_list SET tg_id = ? WHERE tg_username = ? AND tg_id IS NULL", (tg["id"], name))


def dmp_greeted(con, v: Viewer) -> None:
    """The one-time "Hi, DMP" left for Microsoft: never shown again to this Telegram."""
    with tx(con):
        con.execute(f"UPDATE dmp_list SET greeted_at = ? WHERE greeted_at IS NULL AND id IN (SELECT d.id {_DMP_MINE})", (core.now(), v.id))


def dmp_ids(row) -> list[str]:
    """A grant's names in the deletion journal: a restored copy can hold it by id, or still as the invitation's username."""
    return ([f"dmp:{row['tg_id']}"] if row["tg_id"] else []) + ([f"dmp:@{row['tg_username'].lower()}"] if row["tg_username"] else [])


def list_ids(con, uid: int) -> list[str]:
    """A person's names in the deletion journal as an imported list has them: a copy from before their first open holds
    the list's row and no account to match."""
    mails = rows(con, """SELECT lower(email) FROM students WHERE user_id = ? AND email != ''
        UNION SELECT lower(json_extract(value, '$.email')) FROM meta WHERE key = ? AND json_valid(value)""", uid, f"ms:{uid}")
    sid = one(con, "SELECT student_id FROM students WHERE user_id = ?", uid)
    return [f"mail:{m}" for (m,) in mails if m] + ([f"sid:{sid[0]}"] if sid and sid[0] else [])


def ms_apply(con, uid: int, who: dict, move_ok: bool = False, app: str = "") -> bool:
    """The Microsoft account on this Telegram: a student already confirmed (True), or remembered for the form, or, on
    another Telegram already, offered to move here (ms_move). app: in the iPhone app the account never moves off its
    Telegram: an Apple-made account is offered to join it (ms_join), one with a Telegram of its own is refused."""
    try:
        mine = ms_check(con, uid, who)
    except ApiError as e:
        if not move_ok or not _movable(con, uid, e) or app and apple.telegram_linked(con, uid):
            raise
        con.execute("DELETE FROM meta WHERE key = ?", (f"ms:{uid}",))
        # the offer is bound to both Telegrams as they are now and to a one-time token the screen sends back (ms_move)
        old = one(con, "SELECT u.tg_id FROM users u JOIN students s ON s.user_id = u.id WHERE s.ms_oid = ?", who["oid"])
        new = one(con, "SELECT tg_id FROM users WHERE id = ?", uid)
        con.execute("INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                    (f"ms_move:{uid}", json.dumps({"oid": who["oid"], "at": core.now(), "old_tg": old[0], "new_tg": new[0],
                                                   "token": secrets.token_urlsafe(18), "join": app})))
        return False
    con.execute("DELETE FROM meta WHERE key = ?", (f"ms_move:{uid}",))  # only the latest accepted sign-in may move an account
    if mine:
        ms_link(con, uid, who)
        return True
    ms_remember(con, uid, who)
    return False


def ms_sweep(con, admins: frozenset[int] = frozenset()) -> None:
    """Every 5 minutes (the bot's round): Microsoft sign-ins never finished (they hold the Graph profile), the used-link
    marks, and share cards past their hour (core.share_hold). Key ranges, not LIKE: LIKE (case-blind, `_` a wildcard)
    can't use meta's primary key."""
    if not core._once(con, "ms_sweep", str(core.now() // 300)):
        return
    for (key,) in rows(con, "SELECT key FROM meta WHERE key >= 'ms_joined:' AND key < 'ms_joined;'"):
        outgrown(con, int(key.partition(":")[2]), admins)
    con.execute("DELETE FROM meta WHERE key >= 'ms:' AND key < 'ms;' AND (NOT json_valid(value) OR json_extract(value, '$.at') < ?)", (core.now() - MS_KEEP,))
    con.execute("DELETE FROM meta WHERE key >= 'ms_used:' AND key < 'ms_used;' AND CAST(value AS INTEGER) < ?", (core.now() - 86400,))
    con.execute("DELETE FROM meta WHERE key >= 'ms_claim:' AND key < 'ms_claim;' AND json_extract(value, '$.at') < ?", (core.now() - MS_CLAIM_TTL,))
    con.execute("DELETE FROM meta WHERE key >= 'ms_move:' AND key < 'ms_move;' AND json_extract(value, '$.at') < ?", (core.now() - MS_CLAIM_TTL,))
    con.execute("DELETE FROM meta WHERE key >= 'chpick:' AND key < 'chpick;' AND CAST(substr(value, instr(value, ':') + 1) AS INTEGER) < ?", (core.now(),))
    con.execute("DELETE FROM chat_waits WHERE until < ?", (core.now(),))
    con.execute("DELETE FROM meta WHERE key >= 'share:' AND key < 'share;' AND json_extract(value, '$.at') < ?", (core.now() - core.SHARE_TTL,))


def _movable(con, uid: int, e: ApiError) -> bool:
    """A student who lost their old Telegram signs in with Microsoft on a new one: no student row here, the KBTU
    account on another Telegram ("linked"); ms_move offers to bring the account over."""
    return e.message == "linked" and not one(con, "SELECT 1 FROM students WHERE user_id = ?", uid)


MOVE_GAP = 30 * 86400  # one move of one's own a month: a stolen Microsoft password can't bounce an account around
MOVE_BACK = 3 * 86400  # plus one move back within three days of it: the owner undoes a thief's move, not a thief the owner's


def ms_move_pending(con, uid: int) -> dict | None:
    who = json.loads(r[0]) if (r := one(con, "SELECT value FROM meta WHERE key = ?", f"ms_move:{uid}")) else None
    return who if who and who["at"] >= core.now() - MS_CLAIM_TTL else None


def ms_move_offer(con, uid: int) -> dict | None:
    """What the rebind screen shows: whose KBTU account it is (the name and a masked mail of the Microsoft account just
    signed in with, so nothing the signer can't see already) and the offer's one-time token."""
    who = ms_move_pending(con, uid)
    if who and bool(who.get("join")) != core.in_ios():
        return None  # made on the other side (the app, or Telegram): this screen can't take it
    s = who and one(con, "SELECT first_name, last_name, email FROM students WHERE ms_oid = ?", who["oid"])
    if not s:
        return None
    name, _, domain = str(s["email"] or "").partition("@")
    mail = f"{name[:1]}{'*' * max(len(name) - 2, 1)}{name[-1:] if len(name) > 1 else ''}@{domain}" if domain else ""
    return {"name": " ".join(x for x in (s["first_name"], s["last_name"]) if x), "mail": mail, "token": who.get("token", ""), "join": bool(who.get("join")), "apple": who.get("old_tg", 0) >= apple.SYNTH}


def ms_move_cancel(con, uid: int) -> None:
    con.execute("DELETE FROM meta WHERE key = ?", (f"ms_move:{uid}",))


def leads_guarded(con) -> str:
    """SQL: this role (`m`: a member, or a row that would make one) in this club (`o`) opens guarded's things by itself."""
    mc = mc_smp.ORG and one(con, "SELECT id FROM orgs WHERE slug = ?", mc_smp.ORG)
    return f"""(m.role != 'member' AND (o.can_oversee = 1 OR o.can_broadcast = 1 OR o.id = {mc[0] if mc else 0} OR EXISTS (SELECT 1 FROM ako_programs p WHERE p.org_id = o.id))
        OR m.role IN ('president', 'vice') AND o.id = {vol.org_id(con) or 0})"""


def guarded(con, uid: int) -> bool:
    """This account opens other people's data or speaks for the university: the app's staff, KBTU's, DMP (its Heads and up, its
    list), appeals and the help desk, AKO's papers, the volunteers' ledger, the Minecraft applications, a club that writes to everyone. A KBTU password
    alone never opens it on another sign-in: the support moves it by hand. A new right over other people's data goes here."""
    return con.execute(f"""SELECT 1 FROM users u LEFT JOIN students s ON s.user_id = u.id WHERE u.id = :u AND (u.role != 'user' OR u.is_founder = 1 OR {core.staff_sql()}
            OR EXISTS (SELECT 1 FROM dmp_list d WHERE d.tg_id = u.tg_id OR d.tg_id IS NULL AND d.tg_username = u.tg_username))
        UNION ALL SELECT 1 FROM staff_ok WHERE user_id = :u
        UNION ALL SELECT 1 FROM appeal_staff WHERE user_id = :u
        UNION ALL SELECT 1 FROM help_staff WHERE user_id = :u
        UNION ALL SELECT 1 FROM ako_reviewers WHERE user_id = :u  -- `admin ako-review` may come before the membership
        UNION ALL SELECT 1 FROM vol_access WHERE user_id = :u
        UNION ALL SELECT 1 FROM org_members m JOIN orgs o ON o.id = m.org_id WHERE m.user_id = :u AND {leads_guarded(con)}""", {"u": uid}).fetchone() is not None


def just_moved(con, uid: int) -> bool:
    """A KBTU password moved this account to another Telegram within the month, and neither its owner nor the
    support (`admin move`) moved it since: maybe a thief's"""
    last = one(con, "SELECT action = 'account_move' OR json_extract(data, '$.undo') FROM audit_log WHERE action IN ('account_self_move', 'account_move') AND target = ? AND at > ? ORDER BY id DESC LIMIT 1",
               f"user:{uid}", core.now() - MOVE_GAP)
    return last is not None and not last[0]


def held_back(con, uid: int, oid: int = 0, role: str = "") -> bool:
    """This role in this club (no club: a right by itself) opens other people's data, and the account was just moved: whoever
    gives it sees the right name either way."""
    return just_moved(con, uid) and (not oid or one(
        con, f"SELECT 1 FROM (SELECT ? AS role) m JOIN orgs o ON o.id = ? WHERE {leads_guarded(con)}", role, oid) is not None)


def hold_rights(con, uid: int, oid: int = 0, role: str = "") -> None:
    """Asked by every way the app gives such a right, inside its write; only the support gives it meanwhile, by hand (the CLI)."""
    if held_back(con, uid, oid, role):
        raise ApiError("conflict", "just_moved")


def _offered(con, v: Viewer, token: object, join: str = "") -> tuple[dict, sqlite3.Row, sqlite3.Row]:
    """The offer this screen holds (its Microsoft account, the account it confirms, mine), checked inside the write. join: the
    iPhone app's session it was made for."""
    who = ms_move_pending(con, v.id)
    a = who and one(con, "SELECT u.* FROM users u JOIN students s ON s.user_id = u.id WHERE s.ms_oid = ?", who["oid"])
    b = one(con, "SELECT * FROM users WHERE id = ?", v.id)
    if not a or (who.get("join") or "") != join or one(con, "SELECT 1 FROM students WHERE user_id = ?", v.id):
        raise ApiError("forbidden", "ms")  # stale, or the account moved, or mine got its own meanwhile
    if not (isinstance(token, str) and who.get("token") and hmac.compare_digest(token, who["token"])
            and a["tg_id"] == who.get("old_tg") and b["tg_id"] == who.get("new_tg")):
        raise ApiError("forbidden", "ms")  # another offer's screen, or either Telegram changed since the sign-in
    return who, a, b


def _added_later(con, uid: int) -> None:
    """The Apple ID counts as linked after the account was made, so "Sign out of all browsers" in its Telegram takes it off
    (routes/signin.py web_logout_all)"""
    con.execute("UPDATE identities SET created_at = MAX(?, (SELECT created_at + 1 FROM users WHERE id = user_id)) WHERE user_id = ?", (core.now(), uid))


def end_tokens(con, uid: int) -> None:
    """What reads on with no session and never runs out: the calendar link, a club's Minecraft server token (its team makes a new one)"""
    con.execute("DELETE FROM mc_sync_tokens WHERE created_by = ?", (uid,))
    con.execute("UPDATE users SET cal_token = NULL WHERE id = ?", (uid,))


def new_codes(con, uid: int) -> None:
    """Every reusable credential someone else signed in here could have made or copied: those tokens, club invite links, the
    link to a volunteers' door, the Minecraft code, the badge, the tickets. Not the graduates' Minecraft codes a team member sees: a new one would lock
    a playing graduate out with nobody to tell them, and a used code opens nothing; the team removes and adds one again."""
    end_tokens(con, uid)
    for t, by in (("org_invites", "created_by"), ("vol_hands", "made_by")):
        con.execute(f"UPDATE {t} SET revoked_at = ? WHERE {by} = ? AND revoked_at IS NULL", (core.now(), uid))
    con.execute("UPDATE mc_applications SET join_code = ? WHERE user_id = ?", (mc_smp.new_code(), uid))
    con.execute("UPDATE users SET qr_code = NULL WHERE id = ?", (uid,))
    for r in rows(con, "SELECT id, event_id, ticket_code FROM registrations WHERE user_id = ? AND status != 'cancelled'", uid):
        con.execute("INSERT INTO retired_tickets (ticket_code, event_id) VALUES (?, ?)", (r["ticket_code"], r["event_id"]))
        con.execute("UPDATE registrations SET ticket_code = ? WHERE id = ?", (_ticket_code(con, r["event_id"]), r["id"]))


def end_access(con, uid: int) -> None:
    """A moved account keeps nothing its old Telegram's holder could have linked or copied (its sessions: move.move)"""
    apple.drop_links(con, uid)
    con.execute("DELETE FROM meta WHERE key = ?", (f"ms_joined:{uid}",))
    new_codes(con, uid)


def shut_out(con, uid: int) -> None:
    """In a restored copy: the account's sign-in there was taken back since, and its new one is not known. Nothing opens
    it until its owner confirms KBTU on a Telegram (ms_move) or the support moves it (`admin move`). A DMP grant on the old
    Telegram goes: added again by hand."""
    con.execute("DELETE FROM dmp_list WHERE tg_id = (SELECT tg_id FROM users WHERE id = ?)", (uid,))
    con.execute("UPDATE users SET tg_id = ?, tg_username = NULL, can_dm = 0 WHERE id = ?", (deletion._no_tg(con), uid))  # its sessions: a trigger
    con.execute("DELETE FROM meta WHERE key = ?", (f"ms_joined:{uid}",))
    new_codes(con, uid)


def end_joined(con, uid: int) -> bool:
    """The phone a KBTU password joined (ms_join) goes out with the caller's sign-out: its mark, and what it could have copied."""
    if not con.execute("DELETE FROM meta WHERE key = ?", (f"ms_joined:{uid}",)).rowcount:
        return False
    new_codes(con, uid)
    return True


def outgrown(con, uid: int, admins: frozenset[int] = frozenset()) -> bool:
    """An account joined by a KBTU password (ms_join) that has got guarded's rights since: the joined Apple ID and every
    session go at once, before a request is answered (deps.py) or anything is pushed there (outbox.py); ms_sweep ends the rest.
    Its Telegram stays, and links an Apple ID anew. admins: ADMIN_TG_IDS, one not promoted yet too."""
    if not one(con, "SELECT 1 FROM meta WHERE key = ?", f"ms_joined:{uid}") \
            or not guarded(con, uid) and one(con, "SELECT tg_id FROM users WHERE id = ?", uid)[0] not in admins:
        return False
    with tx(con):
        if end_joined(con, uid):
            apple.drop_links(con, uid)
            web_auth.revoke_all(con, uid)
            core.log_action(con, uid, "login_unlink", f"user:{uid}", '{"provider": "apple", "by": "rights"}')
    return True


def _joined_lately(con, uid: int) -> bool:
    """A KBTU password joined an iPhone to this account within the month (ms_join)"""
    return one(con, "SELECT 1 FROM audit_log WHERE action = 'login_link' AND target = ? AND at > ? AND json_extract(data, '$.by') = 'microsoft'",
               f"user:{uid}", core.now() - MOVE_GAP) is not None


def ms_join(con, v: Viewer, token: object, now: int, session: str, admins: frozenset[int] = frozenset()) -> int:
    """The iPhone app's offer taken, inside the caller's transaction (which issues the session anew): my Apple-made account
    joins the one its owner already has, both proved a moment ago: Apple by the session, KBTU by a fresh Microsoft
    sign-in. My Apple sign-in goes over to it; its Telegram stays, hears of it, and can take it off (Settings, or "Sign
    out of all browsers"). My emptied row is left with no way in. Returns the account.
    Refused: rights over other people's data (guarded; ADMIN_TG_IDS not promoted yet too); a ban, a deletion under way, an
    account that has an Apple ID (so a stolen KBTU password never replaces one, above all where Apple is the only way in),
    one the bot can't write to (its owner would never hear of a thief's join), mine with things of its own; one that a KBTU
    password joined, or that moved, within the month: put out once, a thief doesn't walk back in. Its Telegram signs in here too, and
    links the Apple ID in Settings."""
    _, a, b = _offered(con, v, token, session)
    if guarded(con, a["id"]) or a["tg_id"] in admins or a["banned_at"] is not None or a["delete_at"] is not None or a["tg_id"] <= 0 \
            or b["role"] != "user" or b["is_founder"] or b["delete_at"] is not None or apple.telegram_linked(con, b["id"]) \
            or move.holds(con, b["id"], True, ("identities",)):
        raise ApiError("conflict", "move_refused")
    if one(con, "SELECT 1 FROM identities WHERE user_id = ? AND provider = 'apple'", a["id"]):
        raise ApiError("conflict", "apple_linked")
    if not a["can_dm"]:
        raise ApiError("conflict", "join_bot")
    if _joined_lately(con, a["id"]) or one(con, "SELECT 1 FROM audit_log WHERE action IN ('account_self_move', 'account_move') AND target = ? AND at > ?",
                                           f"user:{a['id']}", core.now() - MOVE_GAP):
        raise ApiError("conflict", "move_refused")
    if not one(con, "SELECT 1 FROM push_devices WHERE user_id = ? AND dead_at IS NULL", a["id"]):
        # its notices went to Telegram: they stay there, not on the phone just let in, till Settings say otherwise
        con.execute("UPDATE users SET notify_via = 'telegram' WHERE id = ?", (a["id"],))
    move.fold_into(con, a["id"], b["id"])
    con.execute("UPDATE identities SET user_id = ? WHERE user_id = ? AND provider = 'apple'", (a["id"], b["id"]))
    con.execute("INSERT OR IGNORE INTO meta (key, value) VALUES (?, '1')", (f"ms_joined:{a['id']}",))
    _added_later(con, a["id"])
    move.drop_offers(con, b["id"])
    web_auth.revoke_all(con, b["id"])
    core.log_action(con, a["id"], "login_link", f"user:{a['id']}", '{"provider": "apple", "by": "microsoft"}')
    notify(con, a["id"], "apple_linked", f"al:{now}")
    return a["id"]


def ms_move(con, v: Viewer, token: object = "", admins: frozenset[int] = frozenset()) -> None:
    """The offer taken (the rebind screen's red button, right after a Microsoft sign-in on this Telegram, ms_apply): the
    KBTU account that Microsoft account confirms moves onto this Telegram (move.py), with the token of that very offer
    (single use: move.move drops it) while both Telegrams are still the ones it was made for; the old Telegram hears it
    from the bot, the audit log keeps who, when, both Telegram ids and the Microsoft account."""
    with tx(con):
        who, a, b = _offered(con, v, token)
        # The account back, soon, to the Telegram the month's only move took it from (a stolen password's move undone)
        # and the support hasn't moved it since
        log = rows(con, "SELECT action, data, at FROM audit_log WHERE action IN ('account_self_move', 'account_move') AND target = ? AND at > ? ORDER BY id",
                   f"user:{a['id']}", core.now() - MOVE_GAP)
        moves = [{**json.loads(r["data"] or "{}"), "at": r["at"]} for r in log if r["action"] == "account_self_move"]
        undo = len(moves) == 1 and log[-1]["action"] == "account_self_move" and moves[0].get("old_tg") == b["tg_id"] and moves[0].get("ms_oid") == who["oid"] and moves[0]["at"] > core.now() - MOVE_BACK
        # a deletion pending (unless asked where a thief took it: the undo ends it below); rights over others (the undo takes
        # back those a thief got meanwhile: it needs the account's own Telegram, not the password alone); a DMP grant
        # would go to the lost Telegram; made on an iPhone: its phone gives it a Telegram (Settings, apple.link_telegram),
        # never a KBTU password alone, which can't tell its owner from a thief
        if a["delete_at"] is not None and not undo or guarded(con, a["id"]) and not undo or a["tg_id"] in admins or dmp_listed(con, v.id) or a["tg_id"] >= apple.SYNTH:
            raise ApiError("conflict", "move_refused")
        shut = a["tg_id"] < 0  # shut_out: no Telegram holds it, so nobody loses it and the month's limits are not for it
        if not undo and not shut and _joined_lately(con, a["id"]) and not one(con, "SELECT 1 FROM meta WHERE key = ?", f"ms_joined:{a['id']}"):
            raise ApiError("conflict", "move_refused")  # a phone the password joined was put out: nor does it come back this way
        if log and not undo and not shut:  # the support's move counts too: the password doesn't take the account from where they put it
            raise ApiError("rate_limited", "move_wait")
        try:
            move.move(con, a, b, fold=True, back=undo)
        except ValueError:
            raise ApiError("conflict", "move_refused") from None  # staff, a ban, this Telegram's own data: the support's
        for uid in (a["id"], b["id"]):  # the emptied row's too: asked for before the move, it would erase the way back (the undo reads the audit line)
            if one(con, "SELECT delete_at FROM users WHERE id = ?", uid)[0] is not None:
                journal.wait_log(con, uid, " dmp")  # called off in a restored copy too
            con.execute("UPDATE users SET delete_at = NULL WHERE id = ?", (uid,))
            con.execute("DELETE FROM meta WHERE key = ?", (f"delphotos:{uid}",))
        # Recovery ends every reusable credential the old Telegram's holder could have obtained or linked.
        end_access(con, a["id"])
        notify(con, b["id"], "account_moved", f"am:{core.now()}")  # b holds the old Telegram now
        core.log_action(con, a["id"], "account_self_move", f"user:{a['id']}",
                        json.dumps({"other": b["id"], "old_tg": a["tg_id"], "new_tg": b["tg_id"], "ms_oid": who["oid"], **({"undo": True} if undo else {})}))


SID_WAIT = 30 * 86400  # how long the one turned away waits to hear the ID is free (then the parked message lapses)


def id_clash(con, sid: str, new: int, old: int) -> None:
    """Someone signed in with Microsoft gave a student ID another student holds (no hand work on IDs:
    two people can be one digit apart, the holder with the typo). No admin: the holder is asked to check
    theirs (once per ID), and the newcomer gets a parked message that migration 127's triggers send the moment the ID
    is freed, however (a fix, an unlink, a deleted account); unfreed, it lapses unsent. Three IDs per newcomer, so
    nobody can ping every holder by trying numbers. The rare real dispute (a holder keeping someone else's ID) stays
    the support's: both sides are real KBTU Microsoft accounts."""
    if one(con, "SELECT COUNT(*) FROM bot_outbox WHERE user_id = ? AND kind = 'sid_free' AND sent_at IS NULL", new)[0] >= 3:
        return
    notify(con, old, "sid_check", f"sc:{sid}")
    notify(con, new, "sid_free", f"sf:{sid}", after=core.now() + SID_WAIT)


# Last: the package's other areas first, so all its names exist before any other domain loads (as when it
# was one module), then the other domains: they import this package too, and each needs the other's names
# only when a function runs
from . import badges, consents, deletion, journal, me_page, move, prefill, schedules, settings  # noqa: E402,F401
from .. import apple, chatsync, core, guests, mc_smp, vol, web_auth  # noqa: E402
from ..profiles import _celebrate, _levels  # noqa: E402
from ..seats import _ticket_code, ev_ref, notify  # noqa: E402
from .prefill import _fill_lat, _from_list, prefill_mine  # noqa: E402
