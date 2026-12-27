"""Admissions reminders out (logic/ako.py due): an applicant's interview a day and an hour before, and its invite by
e-mail once per time. The postman's round runs it (outbox.send_due), once a minute, only while AKO_REMIND=1.

A channel is one async function: (cfg, http, the send) -> None (sent), "retry" (the next round tries again inside the
window) or why it never went. Telegram: the bot, to the private chat that tapped /start ako_... (bot_dm). E-mail: SMTP,
only with AKO_MAIL_FROM and SMTP_HOST set.
ponytail: WhatsApp is the next channel: Meta's Cloud API (WHATSAPP=1, WA_TOKEN, WA_PHONE_ID from the env, never the
repo), a template Meta approved per kind and language, to the package's phone. Upgrade: a _whatsapp() beside these,
SENDERS["whatsapp"], and ako.due adding ("d1"/"h1", "whatsapp") sends for a phone; ako_sends has no CHECK to change."""
from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import make_msgid

import anyio.to_thread
import httpx

from . import logic, texts
from .bot import _stopping, _tg
from .config import Config

log = logging.getLogger("kbtu.bot")

SMTP_WAIT = 10  # seconds: a hung mail server never holds the postman


def mail_on(cfg: Config) -> bool:
    return bool(cfg.ako_mail_from and cfg.smtp_host)


async def _telegram(cfg: Config, http: httpx.AsyncClient, m: dict) -> str | None:
    text, keys = logic.ako.message(f"ako_{m['kind']}", m["lang"], m["program"], m["at"], m["teams"])
    body = {"chat_id": m["to"], "text": text, "parse_mode": "HTML", "link_preview_options": {"is_disabled": True},
            **({"reply_markup": {"inline_keyboard": keys}} if keys else {})}
    try:
        r = await _tg(cfg, http, "sendMessage", body)
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):  # never reached Telegram
        return "retry"
    except (httpx.HTTPError, ValueError):  # it may have arrived (a timed-out answer, a reply that isn't JSON): never twice
        return "lost"
    if r.status_code == 200:
        return None
    if r.status_code == 403:  # blocked the bot
        return "blocked"
    return "retry" if r.status_code == 429 or r.status_code >= 500 else f"telegram {r.status_code}"


def _mail(cfg: Config, m: dict) -> EmailMessage:
    words = texts.pick(texts.AKO_MAIL, m["lang"])
    msg = EmailMessage()
    msg["From"], msg["To"] = cfg.ako_mail_from, m["to"]
    msg["Subject"] = words[m["kind"]].format(program=m["program"])
    msg["Message-ID"] = make_msgid(domain=cfg.domain)
    msg.set_content(words["body"].format(program=m["program"], when=texts.when(m["at"], m["lang"]), teams=m["teams"] or "", org=m["org"],
                                         ics=words["ics"] if m["ics"] else ""))
    if m["ics"]:
        msg.add_attachment(m["ics"].encode(), maintype="text", subtype="calendar", filename="interview.ics", params={"method": "PUBLISH"})
    return msg


def _smtp(cfg: Config, msg: EmailMessage) -> None:
    """465 uses implicit TLS; 587 and authenticated sends require STARTTLS, other relays upgrade when offered."""
    if cfg.smtp_port == 465:
        s = smtplib.SMTP_SSL(cfg.smtp_host, cfg.smtp_port, timeout=SMTP_WAIT, context=ssl.create_default_context())
    else:
        s = smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=SMTP_WAIT)
    with s:
        if cfg.smtp_port != 465:
            s.ehlo()
            if cfg.smtp_port == 587 or cfg.smtp_user or s.has_extn("starttls"):
                s.starttls(context=ssl.create_default_context())
        if cfg.smtp_user:
            s.login(cfg.smtp_user, cfg.smtp_password)
        s.send_message(msg)


async def _email(cfg: Config, http: httpx.AsyncClient, m: dict) -> str | None:
    """Only the server unreachable retries (and holds the channel for the round); anything about this one message (an
    address refused, non-ASCII without SMTPUTF8, a header it can't take) is its own end, so it never blocks the rest."""
    try:
        await anyio.to_thread.run_sync(_smtp, cfg, _mail(cfg, m))
    except Exception as exc:  # noqa: BLE001
        # SMTPException is an OSError: the server's own answers first, then the network's (a timeout, no route)
        if isinstance(exc, (smtplib.SMTPConnectError, smtplib.SMTPServerDisconnected)) or (
                isinstance(exc, OSError) and not isinstance(exc, smtplib.SMTPException)):
            log.info("ako: mail server unreachable (%s), package %s waits", type(exc).__name__, m["app"])
            return "retry"
        return type(exc).__name__  # the class alone: a refused recipient's error carries the address
    return None


SENDERS = {"telegram": _telegram, "email": _email}


async def tick(cfg: Config, http: httpx.AsyncClient, con) -> None:
    """The round's reminders: nothing at all with AKO_REMIND off (ako.BOT empty), and at most once a minute."""
    minute = str(logic.now() // 60)
    if not logic.ako.BOT or _stopping() or await anyio.to_thread.run_sync(
        logic.one, con, "SELECT 1 FROM meta WHERE key = 'ako_minute' AND value = ?", minute
    ):
        return
    down: set[str] = set()  # a channel that failed this round waits for the next: one hung server, one timeout a round
    for m in await anyio.to_thread.run_sync(logic.ako.due, con, mail_on(cfg)):
        if _stopping():  # a deploy: the rest are the next process's
            return
        if m["channel"] in down or not await anyio.to_thread.run_sync(logic.ako.claim, con, m):
            continue
        error = await SENDERS[m["channel"]](cfg, http, m)
        if error == "retry":
            down.add(m["channel"])
        if error not in (None, "retry"):
            log.warning("ako: %s by %s for package %s: %s", m["kind"], m["channel"], m["app"], error)
        await anyio.to_thread.run_sync(logic.ako.sent, con, m, error)
    if not _stopping():
        await anyio.to_thread.run_sync(logic._once, con, "ako_minute", minute)
