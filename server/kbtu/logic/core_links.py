"""Links: an online event's meeting link (a trust boundary: what may show as a button), and a share card held for the
bot outside the Mini App."""
from __future__ import annotations

import json
import re
import secrets

from ..db import tx
from .core import ApiError, one
from . import core


# An online event's meeting link: a button every student sees, so a trust boundary. The well-known meeting
# hosts below are the only ones the AI or the finder may fill in; an organizer typing it by hand may use any https host
# (the page shows the host). ASCII only: an IDN host shows as xn--, never as a look-alike.
MEET_HOSTS = (r"(?:meet\.google\.com|(?:[a-z0-9-]+\.)*zoom\.us|teams\.microsoft\.com|teams\.live\.com|(?:[a-z0-9-]+\.)*webex\.com"
              r"|meet\.jit\.si|whereby\.com|telemost\.yandex\.(?:ru|kz))")
# Discord: a server's invite only, its bare path (no other page of discord.com, no subdomain)
_DISCORD = re.compile(r"discord\.gg/[A-Za-z0-9-]{2,32}/?|discord\.com/invite/[A-Za-z0-9-]{2,32}/?")
# Telegram's own hosts open inside Telegram as deep links (tg.openTelegramLink): never a meeting link
_TELEGRAM = re.compile(r"(?:[a-z0-9-]+\.)*(?:t\.me|telegram\.me|telegram\.dog)")
ONLINE_MAX = 500  # a Teams link with its context runs ~300
_HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]")
_EDGE = "<>\"'`\u00ab\u00bb()[]{}"  # what wraps a link in a sentence (quotes, brackets), never its own


def online_url(raw: object, typed: bool = False) -> str | None:
    """The link if it may be shown: https, a plain host (no user:pass@, no port, no IP, at most 253 characters, never
    Telegram's own), printable ASCII, at most ONLINE_MAX; a known meeting (MEET_HOSTS, a Discord invite) unless the
    organizer typed it (`typed`). None: refused (or empty)."""
    s = raw.strip() if isinstance(raw, str) else ""
    if not s or len(s) > ONLINE_MAX or not re.fullmatch(r"[\x21-\x7e]+", s) or "\\" in s or not s[:8].lower() == "https://":
        return None
    netloc = s[8:].split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
    host, rest = netloc.lower(), s[8 + len(netloc):]
    if len(host) > 253 or not _HOST.fullmatch(host) or _TELEGRAM.fullmatch(host):
        return None
    if not (typed or re.fullmatch(MEET_HOSTS, host) or _DISCORD.fullmatch(host + rest)):
        return None
    return "https://" + host + rest


def meet_link(text: str) -> str | None:
    """The first meeting link in an announcement (no model, no tokens): a whole word of the text that is a known
    meeting's link, with or without its scheme (http made https); never one inside another link. None: none there."""
    for word in (text or "").split():
        w = word.strip(_EDGE).rstrip(".,;:!?").rstrip(_EDGE)
        low = w.lower()
        if low.startswith("http://"):
            w = "https://" + w[7:]
        elif not low.startswith("https://"):
            w = "https://" + w
        if (url := online_url(w, typed=False)) and url.split("/", 3)[3:] not in ([], [""]):  # a meeting, not the bare site
            return url
    return None


def share_hold(con, uid: int, tg: int, card: dict) -> str:
    """Outside the Mini App (a browser, the phone apps) there is no shareMessage: the card the server built waits here
    for the bot under a one-time secret in its start link (t.me/<bot>?start=sh_<secret>). The secret carries nothing
    itself; the Telegram account signed in here gets the card, within SHARE_TTL (bot._share_start, inline_answer), and one
    of PUBLIC_CARDS whichever account opens the link first."""
    with tx(con):
        if one(con, """SELECT COUNT(*) FROM meta WHERE key >= 'share:' AND key < 'share;'
                AND json_extract(value, '$.uid') = ? AND json_extract(value, '$.at') >= ?""", uid, core.now() - core.SHARE_TTL)[0] >= core.SHARE_AN_HOUR:
            raise ApiError("rate_limited", "share")
        secret = secrets.token_urlsafe(16)
        con.execute("INSERT INTO meta (key, value) VALUES (?, ?)", (f"share:{secret}", json.dumps({"uid": uid, "tg": tg, "at": core.now(), "card": card})))
    return secret


# Cards anyone may pass on, each a link that is public anyway: Telegram on the phone may be open on another account than the
# app's (the owner's friend invite, Dec 30). A card that mints a right (gl, join, pres) or is the person's own (recap) stays theirs.
PUBLIC_CARDS = ("ev", "rc", "cht", "rf", "aw", "fp")


def share_other(con, tg: int, secret: str) -> bool:
    """Whether the card held under this secret waits for another Telegram account (only the link's holder can ask)."""
    r = one(con, "SELECT value FROM meta WHERE key = ?", f"share:{secret}")
    held = json.loads(r[0]) if r else None
    return bool(held) and held["tg"] != tg and held["at"] >= core.now() - core.SHARE_TTL and "started" not in held


def share_card(con, tg: int, secret: str, start: bool = False, *, forum: bool = True) -> dict | None:
    """The card held for this Telegram account, or None (unknown, expired, someone else's: one answer for all).
    start: the bot's /start, once per secret, and a public card becomes this account's; the Share button's inline query may
    ask again until SHARE_TTL."""
    if not re.fullmatch(r"[\w-]{22}", secret):
        return None
    r = one(con, "SELECT value FROM meta WHERE key = ?", f"share:{secret}")
    held = json.loads(r[0]) if r else None
    if not held or held["tg"] != tg and not (start and held["card"]["id"].split("-")[0] in PUBLIC_CARDS) or held["at"] < core.now() - core.SHARE_TTL:
        return None
    if not forum and held["card"]["id"].startswith("fp-"):
        return None
    if held["card"]["id"].startswith("recap-") and not one(con, "SELECT 1 FROM meta WHERE key = 'recap'"):  # recap.SWITCH: off since
        return None
    if start and not con.execute("UPDATE meta SET value = json_set(value, '$.started', 1, '$.tg', ?) WHERE key = ? AND json_extract(value, '$.started') IS NULL",
                                 (tg, f"share:{secret}")).rowcount:
        return None
    return held["card"]
