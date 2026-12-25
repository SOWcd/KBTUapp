"""Support: a private ledger, receipt decisions and a public name, tier and total on the Sponsors list.

Shown by default (the owner, Nov 26): no answer is shown, name and total; only the donor's own switch hides (the
latest `sponsor_consents` row: show 0 hides all, show 1 with amount NULL hides the total). Receipts and single
payments stay private. By default only for a donor who gave under a text that says so (BY_DEFAULT): a receipt under
dn1 said the name is published only on a separate yes, and the Stars invoice and Support page (stars.CONSENT ds1,
sp.starsData) still say it; those donors stay hidden until their own switch shows them.

Amounts never enter achievement counts: those carry only the tier. Stars' anonymous
charge table remains the replay guard even after an account and its ledger are erased.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .. import media, receipt
from ..db import tx
from . import core, seats
from .core import ApiError, Viewer, one, rows, shown_name
from .medals import PATRON_THRESHOLDS as TIERS

CONSENT = "sp1"         # recorded on each answer row; any version: only a no hides
AMOUNT_CONSENT = "sa1"  # the total beside the name: hidden by its own switch, and with the name
RECEIPT_CONSENT = "dn2"  # dn1 said a name is published only on a separate yes
STAR_KZT = 10  # A fixed recognition rate, not a market price; owner confirms before rollout.
RECEIPTS_A_DAY = 5
FRESH = 7 * 86400
KEEP = 30 * 86400
PENDING_KEEP = 90 * 86400
MAX_AMOUNT = 100_000_000
PUBLIC_JOIN = "LEFT JOIN sponsor_consents c ON c.id = (SELECT id FROM sponsor_consents WHERE user_id = u.id ORDER BY id DESC LIMIT 1)"
_NAMES = "u.nick, u.tg_first_name, s.first_name, s.last_name"
# the donation texts that say the name is shown unless hidden (dn2's receipt consent; the creator's own manual rows):
# a reworded Stars invoice that says so too adds its version here
BY_DEFAULT = ("dn2", "manual")
_DEFAULT = f"EXISTS (SELECT 1 FROM donations d WHERE d.user_id = u.id AND d.consent IN ({', '.join(repr(x) for x in BY_DEFAULT)}))"
PUBLIC_NAME = f"(u.tg_id > 0 AND ((c.id IS NULL AND {_DEFAULT}) OR c.show = 1))"  # over PUBLIC_JOIN


def tier(amount: int) -> int:
    return sum(amount >= n for n in TIERS)


def total(con, uid: int) -> int:
    return one(con, "SELECT COALESCE(SUM(amount), 0) FROM donations WHERE user_id = ? AND status = 'confirmed'", uid)[0]


def public(con, uid: int) -> bool:
    return bool(one(con, f"""SELECT 1 FROM users u {PUBLIC_JOIN} WHERE u.id = ?
        AND u.banned_at IS NULL AND {PUBLIC_NAME}""", uid))


def _named(con, uid: int, last) -> bool:
    """The name on the list as things stand: the latest answer, else the default its donations' texts gave."""
    return bool(last["show"]) if last else bool(one(con, f"SELECT {_DEFAULT} FROM users u WHERE u.id = ?", uid)[0])


def owner(con, v: Viewer) -> bool:
    return bool(one(con, "SELECT 1 FROM users WHERE id = ? AND role = 'admin' AND is_founder = 1 AND banned_at IS NULL AND tg_id > 0", v.id))


def _owner(con, v: Viewer) -> None:
    if not owner(con, v):
        raise ApiError("forbidden")


def sync_medal(con, uid: int, *, quiet: bool = False) -> None:
    """Inside the payment/review transaction, including a correction or Undo. No public bot award card."""
    confirmed = rows(con, """SELECT amount, COALESCE(reviewed_at, created_at) AS confirmed_at
        FROM donations WHERE user_id = ? AND status = 'confirmed' ORDER BY confirmed_at, id""", uid)
    level = tier(sum(amount for amount, _ in confirmed))
    if not level:
        con.execute("DELETE FROM achievement_grants WHERE user_id = ? AND code = 'sponsor'", (uid,))
        con.execute("DELETE FROM achievement_levels WHERE user_id = ? AND code = 'sponsor'", (uid,))
        return
    # Corrections and historical tiers use the confirmation that first filled the current tier in the retained ledger.
    need = TIERS[level - 1]
    for amount, at in confirmed:
        need -= amount
        if need <= 0:
            break
    con.execute("""INSERT INTO achievement_grants (user_id, code, created_at)
        SELECT ?, 'sponsor', ? WHERE NOT EXISTS (SELECT 1 FROM achievement_grants WHERE user_id = ? AND code = 'sponsor')""", (uid, core.now(), uid))
    con.execute("""INSERT INTO achievement_levels (user_id, code, level, reached_at, seen) VALUES (?, 'sponsor', ?, ?, ?)
        ON CONFLICT (user_id, code) DO UPDATE SET level = excluded.level, reached_at = excluded.reached_at,
        seen = CASE WHEN achievement_levels.level != excluded.level THEN MAX(achievement_levels.seen, excluded.seen)
            ELSE achievement_levels.seen END
        WHERE achievement_levels.level != excluded.level OR achievement_levels.reached_at != excluded.reached_at""",
        (uid, level, at, level if quiet else 0))


def mine(con, v: Viewer) -> dict:
    with tx(con, write=False):
        amount = total(con, v.id)
        consent = one(con, "SELECT * FROM sponsor_consents WHERE user_id = ? ORDER BY id DESC LIMIT 1", v.id)
        show = _named(con, v.id, consent)
        return {"total": amount, "tier": tier(amount), "thresholds": TIERS, "starRate": STAR_KZT,
                "version": CONSENT, "amountVersion": AMOUNT_CONSENT, "receiptConsent": RECEIPT_CONSENT,
                "show": show, "showAmount": show and (not consent or consent["amount"] is not None),
                "rev": consent["id"] if consent else None,
                "receipts": [{"id": r["id"], "status": r["status"], "amount": r["amount"], "at": r["created_at"]}
                             for r in rows(con, "SELECT * FROM donations WHERE user_id = ? AND source = 'receipt' ORDER BY id DESC LIMIT 30", v.id)]}


def listing(con) -> list[dict]:
    """The honour board. Tier first, then the shown totals, largest first; a hidden total sorts after the shown ones
    of its tier by name, so a place never hints at an amount someone hid."""
    return [{"name": shown_name(r), "tier": r["level"], **({"amount": r["shown"]} if r["shown"] is not None else {})}
            for r in rows(con, f"""SELECT {_NAMES}, l.level, CASE WHEN c.id IS NULL OR c.amount IS NOT NULL THEN
              (SELECT SUM(amount) FROM donations WHERE user_id = u.id AND status = 'confirmed') END AS shown
        FROM achievement_levels l JOIN users u ON u.id = l.user_id AND l.code = 'sponsor'
        LEFT JOIN students s ON s.user_id = u.id {PUBLIC_JOIN}
        WHERE u.banned_at IS NULL AND {PUBLIC_NAME}
        ORDER BY l.level DESC, shown IS NULL, shown DESC, COALESCE(u.nick, s.first_name, u.tg_first_name), u.id""")]


def answer(con, v: Viewer, payer: int, body: dict, field: str = "show") -> dict:
    """One switch: field 'show' (the name) or 'amount' (the total beside it). Each row holds both. Shown until the
    first answer; turning one back on after a hide needs the current revision."""
    if type(body.get("show")) is not bool:
        raise ApiError("bad_input")
    on, version = body["show"], (CONSENT if field == "show" else AMOUNT_CONSENT)
    with tx(con):
        if not one(con, "SELECT 1 FROM users WHERE id = ? AND tg_id = ? AND banned_at IS NULL", v.id, payer):
            raise ApiError("forbidden")
        last = one(con, "SELECT * FROM sponsor_consents WHERE user_id = ? ORDER BY id DESC LIMIT 1", v.id)
        named = _named(con, v.id, last)
        if on:
            if body.get("consent") != version or not (body.get("rev") is None or type(body["rev"]) is int):
                raise ApiError("bad_input", "consent")
            # The amount needs the name on: a figure beside nobody would be no honour, only a leak.
            if body.get("rev") != (last["id"] if last else None) or not total(con, v.id) or (field == "amount" and not named):
                raise ApiError("conflict")
        # A late hide always wins; a late show must name the current revision. Hiding the name hides the amount
        # too, so showing the name again later never brings the figure back unasked.
        if field == "show":
            show, amount = on, ((last["amount"] if last else AMOUNT_CONSENT) if on and named else None)
        else:
            show, amount = named, (AMOUNT_CONSENT if on else None)
        con.execute("INSERT INTO sponsor_consents (user_id, version, show, amount, at) VALUES (?, ?, ?, ?, ?)",
                    (v.id, CONSENT, int(show), amount, core.now()))
    return mine(con, v)


def receipt_open(con, v: Viewer, payer: int, cfg, consent: str) -> None:
    with tx(con):
        _receipt_slot(con, v, payer, cfg, consent)
        core.upload_attempt(con, v, "receipt")


def _receipt_slot(con, v: Viewer, payer: int, cfg, consent: str) -> None:
    if not cfg.donate_phone:
        raise ApiError("not_found")
    if consent != RECEIPT_CONSENT:
        raise ApiError("forbidden", "donation_consent")
    if not one(con, "SELECT 1 FROM users WHERE id = ? AND tg_id = ? AND banned_at IS NULL AND delete_at IS NULL", v.id, payer):
        raise ApiError("forbidden")
    # Count every submitted row, even one already decided: decisions must not refund the daily limit.
    if one(con, "SELECT COUNT(*) FROM donations WHERE user_id = ? AND source = 'receipt' AND flags != 'manual' AND created_at > ?", v.id, core.now() - 86400)[0] >= RECEIPTS_A_DAY:
        raise ApiError("rate_limited", "donation_receipts")


RESENT = 600  # seconds: the same file again within this is the same receipt sent twice


def add_receipt(con, v: Viewer, payer: int, cfg, saved: dict, read: dict | None, consent: str) -> dict:
    with tx(con):
        # the same file from me again soon (its first answer lost on a bad network): already in, not a second receipt
        # that reads as a reused one in the review queue (nor the day's cap spent on it). A rejected one may be sent again.
        if one(con, """SELECT 1 FROM donations WHERE user_id = ? AND source = 'receipt' AND sha256 = ? AND status != 'rejected'
                AND created_at > ?""", v.id, saved["sha256"], core.now() - RESENT):
            return mine(con, v)
        _receipt_slot(con, v, payer, cfg, consent)
        got = read or {}
        amount = got.get("amount")
        # Reuse the event reader's amount, payee, freshness, reuse checks and strict clean check.
        expected = {"price": amount if type(amount) is int and 0 < amount <= MAX_AMOUNT else 0,
                    "pay_to_name": cfg.donate_recipient, "created_at": core.now() - FRESH}
        flags = seats._receipt_flags(con, expected, saved["sha256"], read)
        # An image proves little (an edited sum, a friend's receipt): it may earn only the first tier, which one Star
        # also buys. A receipt that would lift the total to a higher tier waits for the creator.
        clean = bool(expected["price"] and got.get("bank") == "kaspi"
                     and tier(total(con, v.id) + expected["price"]) <= 1
                     and seats._receipt_clean(con, expected, saved["sha256"], read, flags))
        if clean and seats._audit():
            flags, clean = seats.SPOT, False
        elif not clean and not flags:
            flags = seats.PARTIAL
        fid = con.execute("""INSERT INTO files (sha256, kind, mime, bytes, width, height, path, owner_id, created_at)
            VALUES (?, 'receipt', 'image/webp', ?, ?, ?, ?, ?, ?)""",
                          (saved["sha256"], saved["bytes"], saved["width"], saved["height"], saved["path"], v.id, core.now())).lastrowid
        did = con.execute("""INSERT INTO donations (user_id, source, status, amount, file_id, sha256, receipt_no,
            read_amount, recipient_name, sender_name, paid_at, flags, auto, consent, created_at, reviewed_at, purge_at)
            VALUES (?, 'receipt', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                          (v.id, "confirmed" if clean else "pending", amount if clean else None, fid, saved["sha256"],
                           got.get("no"), amount, got.get("recipient"), got.get("sender"), got.get("paid_at"), flags, int(clean),
                           RECEIPT_CONSENT, core.now(), core.now() if clean else None, core.now() + KEEP if clean else None)).lastrowid
        if clean:
            sync_medal(con, v.id)
            _notify(con, v.id, did, 0, "confirmed")
    return mine(con, v)


def add_manual(con, uid: int, amount: int, day: str | None = None, again: bool = False) -> int:
    """`admin donation add`: a transfer the creator checked by hand (Kaspi, outside the app), confirmed at once.
    The CHECK on source can't be altered, so it is a receipt row with no file and flags 'manual': the queue, review
    and sweep skip it (no file), the daily receipt cap doesn't count it. It never touches the donor's switches."""
    if not 0 < amount <= 10_000_000:
        raise ApiError("bad_input", "amount")
    at = core.now()
    if day:
        at = int(datetime.strptime(day, "%Y-%m-%d").replace(hour=12, tzinfo=timezone(timedelta(hours=5))).timestamp())
        if at > core.now() + 86400:
            raise ApiError("bad_input", "date")
    start = at - (at + 5 * 3600) % 86400  # the Almaty day it falls on
    with tx(con):
        if not again and one(con, """SELECT 1 FROM donations WHERE user_id = ? AND flags = 'manual' AND amount = ?
                AND created_at >= ? AND created_at < ?""", uid, amount, start, start + 86400):
            raise ApiError("conflict", "the same amount that day already: --again to add it anyway")
        did = con.execute("""INSERT INTO donations (user_id, source, status, amount, flags, consent, created_at, reviewed_at)
            VALUES (?, 'receipt', 'confirmed', ?, 'manual', 'manual', ?, ?)""", (uid, amount, at, core.now())).lastrowid
        sync_medal(con, uid)
        core.log_action(con, None, "donation_by_hand", f"user:{uid}", json.dumps({"donation": did, "amount": amount}))
    return did


def remove_manual(con, did: int) -> int:
    """`admin donation remove`: a hand-added row typed wrong; the medal follows. Only manual rows."""
    with tx(con):
        d = one(con, "SELECT user_id, amount FROM donations WHERE id = ? AND flags = 'manual'", did)
        if not d:
            raise ApiError("not_found")
        con.execute("DELETE FROM donations WHERE id = ?", (did,))
        sync_medal(con, d["user_id"])
        core.log_action(con, None, "donation_by_hand_undo", f"user:{d['user_id']}", json.dumps({"donation": did, "amount": d["amount"]}))
    return d["user_id"]


def _notify(con, uid: int, did: int, revision: int, status: str) -> None:
    # Give the creator time to Undo. The bot rechecks the revision and decision before delivery.
    seats.notify(con, uid, "donation_" + status, f"dn:{did}:{revision}", after=core.now() + 45)


def queue(con, v: Viewer) -> list[dict]:
    _owner(con, v)
    return [{"id": r["id"], "userId": r["user_id"], "name": shown_name(r), "status": r["status"], "amount": r["amount"],
             "readAmount": r["read_amount"], "recipient": r["recipient_name"], "sender": r["sender_name"],
             "no": r["receipt_no"], "paidAt": r["paid_at"], "flags": r["flags"].split(",") if r["flags"] else [],
             "auto": bool(r["auto"]), "image": r["file_id"] is not None, "at": r["created_at"],
             "revision": r["revision"], "undo": bool(r["undo"])} for r in rows(con, f"""SELECT d.*, {_NAMES}
        FROM donations d JOIN users u ON u.id = d.user_id LEFT JOIN students s ON s.user_id = u.id
        WHERE d.source = 'receipt' AND d.file_id IS NOT NULL AND COALESCE(d.purge_at, d.created_at + ?) > ?
        ORDER BY d.status != 'pending', d.created_at, d.id LIMIT 200""", PENDING_KEEP, core.now())]


def review(con, v: Viewer, did: int, body: dict) -> None:
    action, amount = body.get("action"), body.get("amount")
    if action not in ("confirm", "reject", "undo") or type(body.get("revision")) is not int:
        raise ApiError("bad_input")
    if action == "confirm" and (type(amount) is not int or not 0 < amount <= MAX_AMOUNT):
        raise ApiError("bad_input", "amount")
    with tx(con):
        _owner(con, v)
        d = one(con, "SELECT * FROM donations WHERE id = ? AND source = 'receipt'", did)
        if not d:
            raise ApiError("not_found")
        if d["revision"] != body["revision"]:
            raise ApiError("conflict")
        at = core.now()
        if not d["file_id"] or (d["purge_at"] or d["created_at"] + PENDING_KEEP) <= at:
            raise ApiError("conflict", "expired")
        if action == "undo":
            if not d["undo"]:
                raise ApiError("conflict")
            old = json.loads(d["undo"])
            status, amount, auto, reviewed_at, purge_at = (old[k] for k in ("status", "amount", "auto", "reviewed_at", "purge_at"))
            undo = None
        else:
            status, auto, reviewed_at = ("confirmed" if action == "confirm" else "rejected"), 0, at
            purge_at = d["purge_at"] or at + KEEP
            undo = json.dumps({k: d[k] for k in ("status", "amount", "auto", "reviewed_at", "purge_at")})
            if action == "reject":
                amount = None
        con.execute("""UPDATE donations SET status = ?, amount = ?, auto = ?, reviewed_at = ?, reviewed_by = ?,
            revision = revision + 1, undo = ?, purge_at = ? WHERE id = ?""",
                    (status, amount, auto, reviewed_at, v.id, undo, purge_at, did))
        sync_medal(con, d["user_id"])
        core.log_action(con, v.id, f"donation_{action}", f"user:{d['user_id']}", json.dumps({"donation": did, "amount": amount}))
        if status != "pending":
            _notify(con, d["user_id"], did, d["revision"] + 1, status)


def image_path(con, v: Viewer, did: int) -> str:
    d = one(con, """SELECT d.user_id, f.path FROM donations d JOIN files f ON f.id = d.file_id
        WHERE d.id = ? AND COALESCE(d.purge_at, d.created_at + ?) > ?""", did, PENDING_KEEP, core.now())
    if not d or not (d["user_id"] == v.id or owner(con, v)):
        raise ApiError("not_found")
    return d["path"]


def sweep(con) -> None:
    """Nightly: release the private files, preserving only the ledger and reuse fingerprints."""
    from .account import _drop_unused
    root = Path(one(con, "PRAGMA database_list")["file"]).resolve().parent / "receipts"
    at = core.now()
    with tx(con):
        due = rows(con, """SELECT id, file_id, user_id, status, revision FROM donations WHERE source = 'receipt' AND file_id IS NOT NULL
            AND (purge_at <= ? OR (purge_at IS NULL AND created_at <= ?))""", at, at - PENDING_KEEP)
        for d in due:
            con.execute("""UPDATE donations SET file_id = NULL, recipient_name = NULL, sender_name = NULL, paid_at = NULL, undo = NULL,
                status = CASE WHEN status = 'pending' THEN 'rejected' ELSE status END WHERE id = ?""", (d["id"],))
            # Erase before dropping the file row: an interrupted unlink can be retried tomorrow.
            f = one(con, "SELECT path FROM files WHERE id = ?", d["file_id"])
            if f and not one(con, "SELECT 1 FROM files WHERE path = ? AND kind = 'receipt' AND id != ?", f["path"], d["file_id"]):
                media.drop(root, [f["path"]])
            _drop_unused(con, d["file_id"])
            if d["status"] == "pending":
                _notify(con, d["user_id"], d["id"], d["revision"], "rejected")
    # A worker can exit between writing an image and committing its row. Give in-flight uploads a day to finish.
    from ..restore import receipts_kept  # it imports logic: here, not at the top
    since, back = receipts_kept(con)
    paths = {r[0] for r in rows(con, "SELECT f.path FROM donations d JOIN files f ON f.id = d.file_id")}
    for f in (root / receipt.DONATION_DIR).glob("*/*.*"):
        path = str(f.relative_to(root)).split(".", 1)[0]
        if path not in paths:
            try:
                if (m := f.stat().st_mtime) < at - 86400 and not since <= m <= back:
                    f.unlink(missing_ok=True)
            except FileNotFoundError:
                pass
