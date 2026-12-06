"""The creator's contacts: a student may let the app's creator see their KBTU name (and, through Telegram's own
requestContact, their phone) so he can save them in his phone. Its own consent (CONSENT, as appeals.CONSENT; the policy's
section 2 "Name for the creator's contacts"), asked at the first "write to the creator" and switched in Settings → Privacy.
A no is kept so it is never asked again; off clears the phone. The name is never copied: `admin name-share list` reads
it live from the KBTU sign-in, so a withdrawal or a deleted account is gone from the list at once."""
from __future__ import annotations

import json
import re

from .. import auth
from ..db import tx
from . import core
from .core import ApiError, Viewer, need_student, one

CONSENT = "ns1"  # the sheet's and switch's words (web: ns.*); a reworded one is a new version, old answers ask again


def summary(con, uid: int) -> dict | None:
    """/api/me's `nameShare`: None: not answered (the first "write to the creator" asks); else on, and whether a phone is kept."""
    r = one(con, "SELECT shared, phone FROM name_share WHERE user_id = ? AND version = ?", uid, CONSENT)
    return {"on": bool(r["shared"]), "phone": r["phone"] is not None} if r else None


def answer(con, v: Viewer, bot_token: str, body: dict) -> None:
    """Yes (with the version shown and, if Telegram's dialog said yes, its signed contact), no, or off later. Off is open
    to anyone: a former student withdraws too."""
    if not isinstance(body, dict) or type(body.get("on")) is not bool:
        raise ApiError("bad_input")
    on, phone = body["on"], None
    if on:
        need_student(v)
    if on and body.get("consent") != CONSENT:
        raise ApiError("bad_input")
    if on and body.get("contact") is not None:
        c = auth.check_contact(body["contact"], bot_token) if isinstance(body["contact"], str) else None
        digits = re.sub(r"\D", "", c["phone_number"]) if c else ""
        mine = c and c["user_id"] == one(con, "SELECT tg_id FROM users WHERE id = ?", v.id)[0]
        if not mine or not 7 <= len(digits) <= 15:  # someone else's contact, or no phone in it
            raise ApiError("bad_input", "contact")
        phone = "+" + digits
    with tx(con):
        was = summary(con, v.id)
        con.execute("INSERT OR REPLACE INTO name_share (user_id, version, shared, phone, at) VALUES (?, ?, ?, ?, ?)",
                    (v.id, CONSENT, int(on), phone, core.now()))
        now = {"on": on, "phone": phone is not None}
        if now != was:  # never the phone itself
            core.log_action(con, v.id, "name_share", f"user:{v.id}", json.dumps({**now, "v": CONSENT}))


def forget(con, uid: int) -> None:
    """`admin unlink` and `admin move`: the KBTU sign-in or the Telegram the answer was given with is gone; asked afresh."""
    con.execute("DELETE FROM name_share WHERE user_id = ?", (uid,))


def listing(con) -> list[tuple[int, str, str, str]]:
    """`admin name-share list`: (Telegram id, first, last, phone or "") of the students who said yes to this text, by
    their KBTU sign-in; nobody leaving or banned."""
    return [tuple(r) for r in con.execute("""SELECT u.tg_id, s.first_name, s.last_name, COALESCE(n.phone, '')
        FROM name_share n JOIN users u ON u.id = n.user_id JOIN students s ON s.user_id = u.id AND s.manual = 0
        WHERE n.shared = 1 AND n.version = ? AND u.tg_id > 0 AND u.delete_at IS NULL AND u.banned_at IS NULL
        ORDER BY s.last_name, s.first_name""", (CONSENT,))]
