"""Paid seats: a Kaspi receipt in, its checks and flags, the organizer's review, a seat given by hand (seats.py is
the map)."""
from __future__ import annotations

import json
import secrets
import sqlite3
import time
from pathlib import Path

from .. import media, receipt
from ..db import tx

from .core import ApiError, Viewer, card, log_action, need_student, one, rows


RECEIPT_TRIES = 3  # another file in place of a receipt nobody looked at yet: this many times


def receipt_open(con, v: Viewer, eid: int) -> None:
    """Checked before a receipt's image is processed: the person holds a seat on this event, or has a receipt on it
    nobody looked at yet."""
    need_student(v)
    sweep_holds(con)
    with tx(con):
        _receipt_slot(con, v, eid)
        core.upload_attempt(con, v, "receipt")


def _receipt_slot(con, v: Viewer, eid: int, *, check_tries: bool = True) -> tuple[sqlite3.Row, sqlite3.Row, sqlite3.Row | None]:
    """Where a receipt goes: (registration, event, the receipt it replaces). A seat on hold takes one; a ticket takes
    another file in place of its receipt while the organizer hasn't looked at it and the event isn't over (the app
    says when a receipt looks wrong, "upload another?")."""
    r = one(con, "SELECT * FROM registrations WHERE event_id = ? AND user_id = ? AND status IN ('hold', 'going')", eid, v.id)
    e = one(con, "SELECT * FROM events WHERE id = ?", eid)
    guest = e and e["guest_list"] and (r or _visible(con, v, e))
    had_slot = bool(r and (r["status"] == "hold" or r["hold_until"] is not None
                           or one(con, "SELECT 1 FROM receipts WHERE registration_id = ? AND created_at >= ?", r["id"], r["created_at"])))
    if not r and guest:
        had_slot = bool(one(con, """SELECT 1 FROM registrations WHERE event_id = ? AND user_id = ?
            AND status = 'cancelled' AND cancel_reason IN ('hold_expired', 'receipt_rejected')""", eid, v.id))
    old = None
    if r and (e["status"] != "published" or end_of(e) <= core.now() or r["status"] == "hold" and r["hold_until"] < core.now()):
        r = None  # cancelled since, or the hold ran out while the file was read (OCR): the waitlist's seat
    if r and r["status"] == "going":
        old = one(con, """SELECT * FROM receipts WHERE id = (SELECT MAX(id) FROM receipts WHERE registration_id = ?)
            AND status = 'accepted' AND reviewed_at IS NULL AND flags != 'spot' AND created_at >= ?""", r["id"], r["created_at"])  # this seat's own  # a spot one: as final as a checked one
        if not old and not (guest and r["hold_until"] is not None and r["hold_until"] >= core.now()
                            and not one(con, "SELECT 1 FROM receipts WHERE registration_id = ? AND created_at >= ?", r["id"], r["created_at"])):
            r = None
        elif old and check_tries and _replacements_full(con, r["id"]):
            raise ApiError("rate_limited", "receipt")  # enough: the organizer looks at the last one
    if guest and not r and not had_slot:
        raise ApiError("guest_list")  # tickets paid for in the app keep their original receipt flow
    if not r:
        raise ApiError("closed")
    return r, e, old


def _replacements_full(con, rid: int) -> bool:
    return one(con, "SELECT COUNT(*) FROM receipt_replaced WHERE registration_id = ?", rid)[0] >= RECEIPT_TRIES


def add_receipt(con, v: Viewer, eid: int, saved: dict, read: dict | None = None, via: str = "app") -> tuple[dict, list[str]]:
    """The receipt is in, from the app or the bot: the seat becomes a ticket at once. What OCR read off it
    (receipt.py; None = OCR didn't run) raises flags the organizer and student see (my.receiptFlags). Only a fully
    read, matching receipt is checked by the app; the others may be replaced (_receipt_slot, RECEIPT_TRIES times).
    Returns the card and the replaced picture's path, for the caller to drop from disk once this is committed."""
    with tx(con):
        r, e, old = _receipt_slot(con, v, eid, check_tries=False)
        f = None
        if old:  # its fingerprint stays (the duplicate check, the cap); its row and picture go
            f = one(con, "SELECT sha256, path FROM files WHERE id = ?", old["file_id"])
            if f["sha256"] == saved["sha256"]:
                return card(con, v, e), [saved["path"]] if saved["path"] != f["path"] else []
            if _replacements_full(con, r["id"]):
                raise ApiError("rate_limited", "receipt")
        cid = core.next_id(con, "receipts")  # before deleting the old upload: stale reviews must never name its replacement
        if old:
            con.execute("INSERT INTO receipt_replaced (registration_id, sha256, receipt_no, at) VALUES (?, ?, ?, ?)",
                        (r["id"], f["sha256"], old["receipt_no"], core.now()))
            con.execute("DELETE FROM receipts WHERE id = ?", (old["id"],))
            con.execute("DELETE FROM files WHERE id = ? AND NOT EXISTS (SELECT 1 FROM receipts WHERE file_id = ?)", (old["file_id"], old["file_id"]))
        got = read or {}
        flags = _receipt_flags(con, e, saved["sha256"], read, r["id"])
        # a clean one is checked by the app, but 1 in AUDIT waits for the organizer flagged 'spot' (their "Check receipts"),
        # so a forgery that beats OCR gets seen. Not clean and no warning either (a field unread): 'partial'. A seat that
        # had any receipt before (a flagged one replaced, a rejected one before a new sign-up; one row per person and
        # event) is never the app's to pass, however clean the new one looks: 'partial' plus 'resent', so the organizer
        # sees a receipt came in place of another. All of these are held at the door until reviewed (organizing.flagged).
        # A payment predating this hold also needs review: deleted accounts erase duplicate evidence. Kaspi prints minutes.
        clean = _receipt_clean(con, e, saved["sha256"], read, flags) and got["paid_at"] >= r["created_at"] // 60 * 60
        if one(con, """SELECT 1 FROM receipts WHERE registration_id = ?
                UNION ALL SELECT 1 FROM receipt_replaced WHERE registration_id = ?""", r["id"], r["id"]):
            flags, clean = ",".join(x for x in (flags or PARTIAL, RESENT) if x), False
        elif clean and _audit():
            flags, clean = SPOT, False
        elif not clean and not flags:
            flags = PARTIAL
        reviewed_at = core.now() if clean else None
        fid = con.execute("""INSERT INTO files (sha256, kind, mime, bytes, width, height, path, owner_id, created_at)
            VALUES (?, 'receipt', 'image/webp', ?, ?, ?, ?, ?, ?)""", (saved["sha256"], saved["bytes"], saved["width"], saved["height"], saved["path"], v.id, core.now())).lastrowid
        con.execute("""INSERT INTO receipts (id, registration_id, file_id, via, amount, receipt_no, sender_name, recipient_name, paid_at, flags, reviewed_at, reviewed_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)""", (cid, r["id"], fid, via, got.get("amount"), got.get("no"), got.get("sender"), got.get("recipient"),
                                                                got.get("paid_at"), flags, reviewed_at, max(core.now(), r["created_at"])))
        if reviewed_at is not None:
            con.execute("INSERT INTO receipt_auto_checks (receipt_id) VALUES (?)", (cid,))
        if not old:
            con.execute("UPDATE registrations SET status = 'going', hold_until = NULL, updated_at = ? WHERE id = ?", (core.now(), r["id"]))
            evteams.paid(con, r["id"])  # the team its invite link was for, if it still has room
            _remind(con, v.id, e)
        # Older files may share a path. Drop the previous picture only after the last reference goes.
        gone = [f["path"]] if f and not one(con, "SELECT 1 FROM files WHERE path = ?", f["path"]) else []
        return card(con, v, e), gone


def sweep_orphans(con) -> None:
    """Recover private event files abandoned by a process stop. Give in-flight uploads a day to commit."""
    root = Path(one(con, "PRAGMA database_list")["file"]).resolve().parent / "receipts"
    from ..restore import receipts_kept  # it imports logic: here, not at the top
    cutoff, (since, back) = time.time() - 86400, receipts_kept(con)
    expired = set()
    for path in root.glob("[0-9a-f][0-9a-f]/*"):
        try:
            if path.is_file() and (m := path.stat().st_mtime) < cutoff and not since <= m <= back:
                expired.add(path.relative_to(root).as_posix().split(".", 1)[0])
        except FileNotFoundError:
            pass
    if expired:
        known = {r["path"] for r in rows(con, "SELECT path FROM files WHERE kind = 'receipt'")}
        media.drop(root, expired - known)


def _receipt_flags(con, e: sqlite3.Row, sha: str, read: dict | None, rid: int = 0) -> str:
    """The checks: the same file or receipt number came before, a
    smaller sum or a bigger one that isn't a whole number of tickets (else a 1 090 receipt for 164 passes), another recipient, a receipt older than the event itself (an old one reused), (nothing readable,
    not a Kaspi receipt, is refused before: receipt.NotReceipt). No sender check: parents and friends pay, the organizer just sees the name."""
    got = read or {}
    out = []
    # a receipt someone else replaced counts too, or replacing it would wash a reused one clean
    if one(con, "SELECT 1 FROM donations WHERE sha256 = ? OR receipt_no = ?", sha, got.get("no")) or \
            one(con, "SELECT 1 FROM files WHERE sha256 = ? AND kind = 'receipt'", sha) or \
            one(con, "SELECT 1 FROM receipt_replaced WHERE sha256 = ? AND registration_id != ?", sha, rid) or \
            got.get("no") and (one(con, "SELECT 1 FROM receipts WHERE receipt_no = ?", got["no"])
                               or one(con, "SELECT 1 FROM receipt_replaced WHERE receipt_no = ? AND registration_id != ?", got["no"], rid)) or \
            any(not (got.get("sender") and x["sender_name"] and got["sender"] != x["sender_name"]) for x in _same_minute(con, got)):
        # the same minute, sum and payee under another number: a used receipt with its number edited; from another
        # sender (two friends paying together) it's no warning, only not the app's to pass (_receipt_clean: 'partial')
        out.append("duplicate")
    if read is None:
        out.append("ocr_unavailable")
    elif not (got.get("no") and got.get("amount")):
        out.append("unreadable")  # no number or sum: the duplicate check couldn't run, the organizer looks
    if got.get("amount") and e["price"] and got["amount"] < e["price"]:
        out.append("amount_short")
    elif got.get("amount") and e["price"] and got["amount"] % e["price"]:
        out.append("amount_over")
    if got.get("recipient") and e["pay_to_name"] and not receipt.same_person(got["recipient"], e["pay_to_name"]):
        out.append("recipient_mismatch")
    if got.get("paid_at") and got["paid_at"] < e["created_at"]:
        out.append("too_early")
    return ",".join(out)


AUDIT = 5
SPOT = "spot"  # the only flag a clean receipt carries: picked for a person's look, nothing wrong found
PARTIAL = "partial"  # payment not fully verified: a person must check before admission
RESENT = "resent"  # the seat had a receipt before this one (replaced, or rejected before a new sign-up)
# any picture OCR reads a sum or a number off turns a hold into a ticket: with this many such tickets nobody reviewed
# (or a quarter of the seats), the event takes no new paid holds until the organizer catches up, so junk can't take
# every seat for good. Checked at the hold, never at the receipt: nobody pays into a refusal.
UNCHECKED_CAP = 20


def _unchecked(con, eid: int) -> int:
    """This event's tickets not yet at the door whose receipt warns or is read in part and nobody reviewed it (a spot
    one is clean; OCR down is our outage, not a junk picture)."""
    return one(con, """SELECT COUNT(*) FROM registrations r JOIN receipts c ON c.id = (SELECT MAX(id) FROM receipts
            WHERE registration_id = r.id AND status = 'accepted' AND created_at >= r.created_at)
        WHERE r.event_id = ? AND r.status = 'going' AND r.checked_in_at IS NULL AND c.reviewed_at IS NULL
        AND c.flags NOT IN ('', 'spot') AND c.flags NOT LIKE '%ocr_unavailable%'""", eid)[0]


def _audit() -> bool:
    return secrets.randbelow(AUDIT) == 0  # tests patch it


def _same_minute(con, got: dict) -> list[sqlite3.Row]:
    """Receipts with this one's minute, sum and payee (Kaspi prints the minute)."""
    if not (got.get("paid_at") and got.get("amount") and got.get("recipient")):
        return []
    return rows(con, """SELECT sender_name FROM receipts WHERE paid_at = ? AND amount = ? AND recipient_name = ?
        UNION ALL SELECT sender_name FROM donations WHERE paid_at = ? AND read_amount = ? AND recipient_name = ?""",
                *([got["paid_at"], got["amount"], got["recipient"]] * 2))


def _receipt_clean(con, e: sqlite3.Row, sha: str, read: dict | None, flags: str) -> bool:
    """Auto-review requires every essential field, not just no flags. Sender isn't essential (others may pay).
    The flags already check the payee and duplicates; this seat's replaced files and numbers also aren't new.
    A payee typed as a first name alone matches any namesake (receipt.same_person skips the initial): a person looks.
    Only a Kaspi issuer heading (receipt.parse) passes: any other picture with the right fields waits for a person."""
    return bool(read and flags == "" and read.get("bank") == "kaspi" and e["price"] and read.get("amount") == e["price"] and not read.get("signed")
                and read.get("recipient") and e["pay_to_name"] and len(e["pay_to_name"].split()) > 1
                and receipt.same_person(read["recipient"], e["pay_to_name"], strict=True)
                and read.get("no") and read.get("paid_at")
                and e["created_at"] <= read["paid_at"] <= core.now()
                and not one(con, "SELECT 1 FROM receipt_replaced WHERE receipt_no = ? OR sha256 = ?", read["no"], sha)
                and not _same_minute(con, read))


def receipt_path(con, v: Viewer, rid: int) -> str:
    """The sender or a verified member of the host club with its events right may open the original."""
    c = one(con, """SELECT f.path, r.user_id, e.org_id FROM receipts c JOIN files f ON f.id = c.file_id
        JOIN registrations r ON r.id = c.registration_id JOIN events e ON e.id = r.event_id WHERE c.id = ?""", rid)
    if not c or not (c["user_id"] == v.id or v.student and "events" in core.rights_of(con, v.id, c["org_id"])):
        raise ApiError("not_found")
    return c["path"]


REJECT_WHY = ("short", "other_event", "used", "unclear")  # texts.REJECT_WHY: the bot names it to the student


def review_receipt(con, v: Viewer, rid: int, reject: object, why: object = None) -> None:
    """The organizer checked a receipt against their Kaspi history: fine, or rejected — then the ticket stops
    working, the seat goes to the waitlist and the bot tells the student to talk to the club. Refunds happen outside.
    why: a rejection's reason, one of REJECT_WHY (never words), required with it (the app's menu names one)."""
    if not isinstance(reject, bool) or (why not in REJECT_WHY if reject else why is not None):
        raise ApiError("bad_input")
    with tx(con):
        c = one(con, "SELECT c.*, r.event_id, r.user_id, r.status AS reg, r.free, r.created_at AS since FROM receipts c JOIN registrations r ON r.id = c.registration_id WHERE c.id = ?", rid)
        if not c:
            raise ApiError("not_found")
        e = _staff_event(con, v, c["event_id"], "events")
        if c["status"] == "rejected":
            if not reject:
                raise ApiError("conflict")
            return
        con.execute("UPDATE receipts SET status = ?, reviewed_by = ?, reviewed_at = ? WHERE id = ?", ("rejected" if reject else "accepted", v.id, core.now(), rid))
        con.execute("DELETE FROM receipt_auto_checks WHERE receipt_id = ?", (rid,))
        if reject:
            log_action(con, v.id, "receipt_reject", f"receipt:{rid}", json.dumps({"why": why}))
            # an old receipt from before a cancel and a new sign-up (the same row) doesn't end the new ticket: not a
            # free one (1st-year seat), not one on an event free now, not one paid by a newer receipt
            if c["reg"] == "going" and not c["free"] and e["price"] and c["created_at"] >= c["since"] and rid == one(con, "SELECT MAX(id) FROM receipts WHERE registration_id = ?", c["registration_id"])[0]:
                _seat_out(con, one(con, "SELECT * FROM registrations WHERE id = ?", c["registration_id"]), "receipt_rejected")  # the captain hears it
                notify(con, c["user_id"], "receipt_rejected", f"event:{e['id']}:{rid}", as_was(con, e["id"], why=why))
        promote(con, e)  # a freed seat, or a review under the cap: the waitlist's paid holds move again


def seat_by_hand(con, uid: int, eid: int) -> str:
    """`kbtu.admin seat`: the creator seats a student on an event himself, a paid one too, with no receipt (their bank
    would not share the file; the organizer vouches for the money). Whatever the seat was (a hold, the waitlist, a
    cancelled one, none), it is a ticket now, past the cap; the team its invite link was for, the reminder and the audit
    log as after a receipt. Nothing about money is recorded: the attendee list shows the seat without a receipt."""
    with tx(con):
        e = one(con, "SELECT * FROM events WHERE id = ? AND status = 'published'", eid)
        if not e or not one(con, "SELECT 1 FROM students WHERE user_id = ?", uid):
            return "no such published event, or not a student"
        if e["guest_list"]:
            return "use guests for this event"
        r = one(con, "SELECT * FROM registrations WHERE event_id = ? AND user_id = ?", eid, uid)
        if r and r["status"] == "going":
            return "already going"
        if r:
            renew_cancelled_ticket(con, eid, r)
            # a new seat starts now, as on a sign-up: receipts from before it aren't this seat's
            # an ended seat's invite link (team_want) ended with it: only a live hold's or waitlist's goes on (evteams.paid)
            con.execute("""UPDATE registrations SET status = 'going', cancel_reason = NULL, hold_until = NULL, waitlisted_at = NULL,
                free = 0, team_want = CASE WHEN status = 'cancelled' THEN NULL ELSE team_want END, updated_at = ?, created_at = ? WHERE id = ?""",
                        (core.now(), new_seat_at(con, r["id"]), r["id"]))
            rid = r["id"]
        else:
            rid = con.execute("INSERT INTO registrations (event_id, user_id, status, ticket_code, created_at, updated_at) VALUES (?, ?, 'going', ?, ?, ?)",
                              (eid, uid, _ticket_code(con, eid), core.now(), core.now())).lastrowid
        evteams.paid(con, rid)
        _remind(con, uid, e)
        core.log_action(con, None, "seat_by_hand", f"registration:{rid}", json.dumps({"event": eid, "was": r["status"] if r else None}))
    return f"seated (was: {r['status'] if r else 'no seat'})"


# the other domains' and organizing's, imported last (as seats.py does): each needs their names only
# when a function runs
from . import core, evteams  # noqa: E402
from .organizing import _staff_event  # noqa: E402
from .seats import as_was, end_of, _visible, sweep_holds, _ticket_code, renew_cancelled_ticket, new_seat_at, notify, promote, _remind  # noqa: E402
from .signup import _seat_out  # noqa: E402
