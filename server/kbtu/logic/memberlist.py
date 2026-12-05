"""A client deployment's own verification (no KBTU sign-in there): the organiser's member list (name, ID, e-mail), and a
member confirming themselves by a one-time code sent to the listed e-mail. What it proves is what the Microsoft
sign-in proves at KBTU, control of the organisation's mailbox; the name and ID come from the list, never typed."""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
from email.message import EmailMessage
from email.utils import make_msgid

from ..db import tx
from . import core
from .core import ApiError, Viewer, _admin, one

CODE_TTL = 600     # a code works this long
RESEND = 60        # between two codes for one person
A_DAY = 5          # codes one person may ask for in a day
EMAIL_A_DAY = 10   # codes one address gets in a day, whoever asks (no mail-bombing a member from many accounts)
TRIES = 5          # wrong guesses a code takes
MAIL_A_DAY = 2000  # codes mailed in a day by the whole deployment: the sender's reputation outlives a flood of accounts
KEEP = 180 * 86400  # a listed member who never confirmed, from the list's load
MAX_ROWS = 20000
EMAIL = re.compile(r"[^@\s]{1,64}@[^@\s.]{1,63}(?:\.[^@\s.]{1,63}){1,8}")
MEMBER_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,31}", re.ASCII)
MARK = "list:"     # students.ms_oid of a member confirmed here: the app reads "confirmed" from that column


def on(cfg) -> bool:
    return not cfg.enable_kbtu_signin and bool(cfg.members_mail_from and cfg.smtp_host)


def _digest(key: bytes, uid: int, email: str, code: str) -> str:
    return hmac.new(key, f"member:{uid}:{email}:{code}".encode(), hashlib.sha256).hexdigest()


def counts(con, v: Viewer) -> dict:
    _admin(v)
    return {"waiting": one(con, "SELECT COUNT(*) FROM member_list")[0],
            "confirmed": one(con, "SELECT COUNT(*) FROM students WHERE ms_oid >= 'list:' AND ms_oid < 'list;'")[0]}


def load(con, v: Viewer, table: object) -> dict:
    """The organiser's list, rows of [full name (family name first), ID, e-mail]: new rows join, known ones take the
    file's name and ID, a confirmed member stays as they are. Nothing is removed. A row is refused (counted, never
    echoed) without a usable name or e-mail, with a staff-looking ID, or with an ID someone else has."""
    _admin(v)
    if not isinstance(table, list) or len(table) > MAX_ROWS:
        raise ApiError("bad_input", "rows")
    n = {"added": 0, "updated": 0, "known": 0, "bad": 0}
    t = core.now()
    with tx(con):
        for r in table:
            cells = [" ".join(str(x).split()) for x in r] if isinstance(r, list) and len(r) == 3 else ["", "", ""]
            name, mid, email = cells[0].split(" ", 1), cells[1], cells[2].lower()
            last, first = name[0], name[1] if len(name) > 1 else ""
            mid = mid or email
            if not (EMAIL.fullmatch(email) and len(email) <= 254 and core.NAME.fullmatch(last) and (not first or core.NAME.fullmatch(first))
                    and (mid == email or MEMBER_ID.fullmatch(mid)) and not mid.lower().startswith("staff")):
                n["bad"] += 1
            elif one(con, "SELECT 1 FROM students WHERE lower(email) = ?", email):
                n["known"] += 1
            elif (one(con, "SELECT 1 FROM students WHERE student_id = ?", mid)
                  or one(con, "SELECT 1 FROM member_list WHERE member_id = ? AND email != ?", mid, email)):
                n["bad"] += 1
            else:
                known = one(con, "SELECT 1 FROM member_list WHERE email = ?", email)
                con.execute("""INSERT INTO member_list (email, member_id, first_name, last_name, loaded_at) VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT (email) DO UPDATE SET member_id = excluded.member_id, first_name = excluded.first_name,
                    last_name = excluded.last_name, loaded_at = excluded.loaded_at""", (email, mid, first, last, t))
                n["updated" if known else "added"] += 1
        core.log_action(con, v.id, "member_list", "members", json.dumps(n))  # the numbers only
    return n | counts(con, v)


def clear(con, v: Viewer) -> dict:
    """The waiting list emptied (a wrong file, people who left): only rows nobody confirmed, and their codes with them.
    Confirmed members stay; the same file uploaded again brings the list back."""
    _admin(v)
    with tx(con):
        n = con.execute("DELETE FROM member_list").rowcount
        con.execute("DELETE FROM member_codes")
        core.log_action(con, v.id, "member_list_clear", "members", json.dumps({"removed": n}))
    return counts(con, v)


def ask(con, v: Viewer, raw: object, key: bytes) -> tuple[str, str] | None:
    """A code for this e-mail: (e-mail, code) to send, or None when nothing goes (not on the list, or the address's
    or the deployment's daily cap). The caller answers the same either way, so the list can't be read by asking."""
    email = str(raw or "").strip().lower()
    if not EMAIL.fullmatch(email) or len(email) > 254:
        raise ApiError("bad_input", "email")
    t = core.now()
    with tx(con):
        if one(con, "SELECT 1 FROM students WHERE user_id = ?", v.id):
            raise ApiError("conflict", "verified")
        mine = one(con, "SELECT COUNT(*), MAX(sent_at) FROM member_codes WHERE user_id = ? AND sent_at > ?", v.id, t - 86400)
        if mine[0] >= A_DAY or (mine[1] or 0) > t - RESEND:
            raise ApiError("rate_limited", "member_code")
        send = bool(one(con, "SELECT 1 FROM member_list WHERE email = ?", email)) and one(
            con, "SELECT COUNT(*) FROM member_codes WHERE email = ? AND code_hash != '' AND sent_at > ?", email, t - 86400)[0] < EMAIL_A_DAY and one(
            con, "SELECT COUNT(*) FROM member_codes WHERE code_hash != '' AND sent_at > ?", t - 86400)[0] < MAIL_A_DAY
        code = f"{secrets.randbelow(10**6):06d}"
        con.execute("INSERT INTO member_codes (user_id, email, code_hash, sent_at) VALUES (?, ?, ?, ?)",
                    (v.id, email, _digest(key, v.id, email, code) if send else "", t))
    return (email, code) if send else None


def confirm(con, v: Viewer, raw: object, consent: str, key: bytes) -> None:
    """The code from the e-mail: my account becomes that listed member (the list's name and ID), the row leaves the
    list. Only my newest code counts, for CODE_TTL and TRIES wrong guesses (a wrong one is counted even though the
    request fails)."""
    from .. import checkin  # imports logic: here, not at the top
    from . import chatsync, guests
    from .organizing import link_door_guests
    code = str(raw or "").strip()
    t = core.now()
    with tx(con):
        r = one(con, "SELECT * FROM member_codes WHERE user_id = ? ORDER BY id DESC LIMIT 1", v.id)
        ok = bool(r and r["code_hash"] and r["sent_at"] > t - CODE_TTL and r["tries"] < TRIES
                  and hmac.compare_digest(r["code_hash"], _digest(key, v.id, r["email"], code)))
        m = one(con, "SELECT * FROM member_list WHERE email = ?", r["email"]) if ok else None
        if r and not ok:
            con.execute("UPDATE member_codes SET tries = tries + 1 WHERE id = ?", (r["id"],))
        if m:
            if one(con, "SELECT 1 FROM students WHERE user_id = ?", v.id):
                raise ApiError("conflict", "verified")
            if one(con, "SELECT 1 FROM students WHERE student_id = ?", m["member_id"]):
                raise ApiError("conflict", "sid_taken")
            con.execute("""INSERT INTO students (user_id, student_id, first_name, last_name, email, consent_version, consent_at,
                verified_at, synced_at, manual, ms_oid, ms_profile) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)""",
                        (v.id, m["member_id"], m["first_name"], m["last_name"], m["email"], consent, t, t, t, MARK + m["email"],
                         # the names a club's roster or a door list is matched against (roster.expected_name)
                         json.dumps({"givenName": m["first_name"], "surname": m["last_name"]}, ensure_ascii=False)))
            con.execute("DELETE FROM member_list WHERE email = ?", (m["email"],))
            con.execute("DELETE FROM member_codes WHERE user_id = ? OR email = ?", (v.id, m["email"]))
            core.log_action(con, v.id, "member_sign_in", f"user:{v.id}")
            chatsync.check_later(con, v.id)
            guests.claim(con, v.id)
            link_door_guests(con, v.id)
            checkin.became_student(con, v.id)
    if not m:
        raise ApiError("bad_input", "code")  # wrong, late, spent, or the member was confirmed by someone else meanwhile


def mail(cfg, lang: str, email: str, code: str) -> EmailMessage:
    from .. import texts
    words = texts.pick(texts.MEMBER_MAIL, lang)
    msg = EmailMessage()
    msg["From"], msg["To"] = cfg.members_mail_from, email
    msg["Subject"] = words["subject"].format(site=cfg.domain)  # never the code: a lock screen shows subjects
    msg["Message-ID"] = make_msgid(domain=cfg.domain)
    msg.set_content(words["body"].format(code=code, site=cfg.domain))
    return msg
