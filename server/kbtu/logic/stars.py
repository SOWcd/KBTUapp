"""Telegram Stars support: Telegram confirms the charge; its replay guard and private ledger commit together."""
from __future__ import annotations

import asyncio
import hmac
import logging
import time

import httpx

from .. import texts
from ..config import Config
from ..db import tx
from . import donations, profiles
from .core import ApiError, now, one, per_minute

log = logging.getLogger(__name__)
LEAST, MOST = 1, 10000
ASKS_A_MINUTE = 10
CONSENT = "ds1"  # The invoice explains the linked private total before Telegram asks for payment.
_asks: dict[int, list[float]] = {}  # ponytail: per worker and lost on restart (a row per user would be a payer trail); it only spares Telegram's rate limit


def _ok(amount: object) -> bool:
    return isinstance(amount, int) and not isinstance(amount, bool) and LEAST <= amount <= MOST


def _payload(token: str, payer: int, amount: int) -> str:
    # A forwarded link cannot charge a different account; the payload need not carry the Telegram ID.
    prefix = f"don:{CONSENT}:{amount}"
    proof = hmac.digest(token.encode(), f"{prefix}:{payer}".encode(), "sha256").hex()[:32]
    return f"{prefix}:{proof}"


async def invoice(cfg: Config, http: httpx.AsyncClient, payer: int, lang: str, amount: object) -> str:
    """A Telegram invoice for the person who requested it."""
    if not _ok(amount):
        raise ApiError("bad_input")
    per_minute(_asks, payer, ASKS_A_MINUTE, time.monotonic())
    title, text = texts.pick(texts.STARS_INVOICE, lang)
    try:
        r = (await http.post(f"https://api.telegram.org/bot{cfg.bot_token}/createInvoiceLink", timeout=10, json={
            "title": title, "description": text, "payload": _payload(cfg.bot_token, payer, amount), "provider_token": "", "currency": "XTR",
            "prices": [{"label": title, "amount": amount}]})).json()
    except (httpx.HTTPError, ValueError) as exc:  # the type only: the URL holds the token
        log.warning("stars invoice: %s", type(exc).__name__)
        raise ApiError("unavailable", "telegram") from None
    if not r.get("ok"):
        log.warning("stars invoice: %s", str(r.get("description"))[:200])
        raise ApiError("unavailable", "telegram")
    return r["result"]


def checkout_ok(token: str, q: dict, payer: object) -> bool:
    """Check the payer and amount against the invoice without a database round trip."""
    payload = str(q.get("invoice_payload"))
    amount = q.get("total_amount")
    return (type(payer) is int and q.get("currency") == "XTR" and _ok(amount)
            and payload.isascii() and hmac.compare_digest(payload, _payload(token, payer, amount)))


def paid(con, payment: dict, payer: object, token: str, at: int | None = None) -> int:
    """Only called for Telegram's successful_payment. Never trust the client invoice callback.
    The anonymous charge guard survives account deletion; old unlinked gifts are not backfilled. Returns 1 for a new one."""
    charge, amount = payment.get("telegram_payment_charge_id"), payment.get("total_amount")
    if not (payment.get("currency") == "XTR" and isinstance(charge, str) and charge and type(amount) is int and amount > 0):
        return 0
    at = at or now()  # when it was paid, if its row comes late (again)
    with tx(con):
        day = (at + 5 * 3600) // 86400 * 86400 - 5 * 3600  # Almaty's
        new = con.execute("INSERT OR IGNORE INTO star_gifts (charge_id, amount, created_at) VALUES (?, ?, ?)", (charge, amount, day)).rowcount
        u = one(con, "SELECT id FROM users WHERE tg_id = ?", payer) if new and type(payer) is int else None
        if u and checkout_ok(token, payment, payer):
            con.execute("""INSERT INTO donations (user_id, source, status, amount, stars, star_rate, charge_id, consent, created_at, reviewed_at)
                VALUES (?, 'stars', 'confirmed', ?, ?, ?, ?, ?, ?, ?)""",
                        (u[0], amount * donations.STAR_KZT, amount, donations.STAR_KZT, charge, CONSENT, at, at))
            donations.sync_medal(con, u[0])
        if u and one(con, "SELECT 1 FROM students WHERE user_id = ?", u[0]) and not one(con, "SELECT 1 FROM achievement_grants WHERE user_id = ? AND code = 'supporter'", u[0]):
            profiles._grant(con, None, u[0], "supporter", log=False)  # no audit row either: it would say who gave
    return new


DAY = 86400
WAITS = 30 * DAY  # a payment whose payer has no account here (made after the copy that was restored) waits this long for them to come back


def due(con) -> bool:
    """Once a day, and at once after a restore. meta stars_since: every payment before it was looked at."""
    r = one(con, "SELECT value FROM meta WHERE key = 'stars_since'")
    return not r or now() - int(r[0]) >= DAY


async def again(cfg: Config, http: httpx.AsyncClient, con) -> None:
    """The payments nobody wrote down, from Telegram's own list: their updates come once and wait a day at most, less than
    a long outage or a full disk, and a restored copy lacks those since it was made. paid skips what is here already; one
    given back is no payment."""
    from .account.journal import payer_id, written_at  # the package imports this one's neighbours: here, not at the top
    r, start = one(con, "SELECT value FROM meta WHERE key = 'stars_since'"), now()
    if not r:  # the first look: from here on
        con.execute("INSERT OR IGNORE INTO meta (key, value) VALUES ('stars_since', ?)", (str(start),))
        return
    since, got, back, offset = min(int(r[0]) - DAY, start - WAITS - 2 * DAY), [], set(), 0
    while True:
        try:
            r = (await http.get(f"https://api.telegram.org/bot{cfg.bot_token}/getStarTransactions", params={"offset": offset, "limit": 100}, timeout=20)).json()
            page = r["result"]["transactions"] if r.get("ok") else None
        except (httpx.HTTPError, ValueError, KeyError) as exc:  # the type only: the URL holds the token
            log.warning("stars again: %s", type(exc).__name__)
            return
        if page is None:
            log.warning("stars again: %s", str(r.get("description"))[:200])
            return
        for t in page:
            if t.get("receiver"):
                back.add(t["id"])
            elif t["date"] >= since and (t.get("source") or {}).get("type") == "user" and t["source"].get("invoice_payload"):
                got.append(t)
        offset += len(page)
        if len(page) < 100:
            break
    with tx(con):
        changed = set()
        for charge in back:
            changed.update(r[0] for r in con.execute("""UPDATE donations SET status = 'rejected', revision = revision + 1
                WHERE source = 'stars' AND status = 'confirmed' AND charge_id = ? RETURNING user_id""", (charge,)))
        for uid in changed:
            donations.sync_medal(con, uid, quiet=True)
        # star_gifts stays: a late successful-payment update must not credit a returned charge again.
    new = waiting = 0
    for t in got:
        if t["id"] in back:
            continue
        payer = t["source"]["user"]["id"]
        if t["date"] < written_at(con, payer_id(payer)) + DAY:
            payer = None  # they deleted their account since: the Stars count, a new account of theirs doesn't get them
        elif t["date"] > start - WAITS and not one(con, "SELECT 1 FROM users WHERE tg_id = ?", payer):
            waiting += not one(con, "SELECT 1 FROM star_gifts WHERE charge_id = ?", t["id"])
            continue
        new += await asyncio.to_thread(paid, con, {"currency": "XTR", "total_amount": t["amount"], "telegram_payment_charge_id": t["id"],
                                                   "invoice_payload": t["source"]["invoice_payload"]}, payer, cfg.bot_token, t["date"])
    con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('stars_since', ?)", (str(start),))
    if new or waiting:
        log.warning("stars again: %d payments written down late, %d wait for their payer to open the app", new, waiting)
