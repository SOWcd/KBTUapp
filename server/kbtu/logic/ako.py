"""Admissions to an org's programs: the first is KBTU's Academy of Corporate Education (AKO). An applicant (40 to 60,
often without Telegram) opens one link, picks a program, attaches the documents it asks for, books an online interview
when the program has one, and sends. The same link opens the package later to add what came after (a medical
certificate, a signed application) or to move the interview.

The link is the credential: /ako#<secret> (a fragment: browsers never send it, so no access log holds it), 256 bits, kept here only as its SHA-256 (ako_apps.token). With it one adds
and replaces files and never downloads them; the files go only to the org's own people (org_members: head and up
manage, a member reads: the Academic Programs department reviewing a package). No account, no Telegram.

A public start link (/ako/o/<org slug>, for the org's website) makes a draft on the first real step, never on a GET
(WhatsApp's link previews fetch every link). Drafts never sent go after DRAFT_KEEP; sent packages after KEEP.

Shared settings and helpers live here; the cohesive parts beside this module are re-exported below.
ako_applicant.py: Applicant answers, submission and the public start page.
ako_files.py: Applicant document uploads and private downloads for the admissions team.
ako_interviews.py: Interview availability, booking and the admissions team's schedule.
ako_reminders.py: Interview calendar invites, Telegram binding and reminder delivery claims.
ako_team.py: Admissions access, the team's desk and package management.
ako_retention.py: Admissions catalogue seeding and nightly retention of packages and private files.

Parts read settings through ako so app.create and callers always update the live values."""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import ipaddress
import secrets
import threading
from pathlib import Path
from .core import ApiError, one, rows
from .organizing import kz_phone

CONSENT = "ako-2"        # the applicant's own notice (web i18n ako.consent*): a new wording, a new version
DOCS = ("cv", "diploma", "application", "id", "photo", "med", "fluoro", "work", "extra")
MAX_FILES = 24              # an application's files: ~9 documents, a few with several pages
# uploads a day (ako_uploads): tries, counted before the body is read (a refused or failed rebuild counts too, so a
# slow PDF can't be posted in a loop), and bytes kept. Per address (an IPv6 /48) first: one address can't spend the org's
UPLOADS_A_DAY = 60          # tries by one link, replaced pages too
ADDR_UPLOADS_A_DAY = 150    # tries from one address (a shared office: several applicants)
ADDR_BYTES_A_DAY = 300 << 20  # bytes kept from one address: several whole packages
ORG_BYTES_A_DAY = 20 << 30  # bytes kept for one org, everyone together, far above a real day: lower, and a few strangers'
                            # addresses would close admissions till tomorrow; the disk's own guard is DISK_FREE
DISK_FREE = 5 << 30         # under this much left on the disk (the database's own) applicants' files are refused: many
                            # addresses over many days can't fill it
FILE_BYTES = 10 * 1024 * 1024
SIDE = 2400                 # a photographed page is kept at most this long: a diploma's small print stays readable
STARTS_A_DAY = 20           # drafts one address (an IPv6 /48) may start from the public link in a day
PDF_PAGES, PDF_SIDE = 15, 1700  # a PDF is rebuilt from its pages' pictures: nothing of the upload but what it shows
_pdf = threading.BoundedSemaphore(2)  # two PDFs at a time (a child each, up to 1 GB); a third is refused, never
                                      # waits: a parked thread is one fewer for every route of the app
_zip = threading.BoundedSemaphore(1)  # one package's ZIP (a few hundred MB) written at a time; another is refused, as certs._zip
BIG = 1 << 53
CUTOFF = 6 * 3600           # a slot closes for booking this long before it starts
DRAFT_KEEP = 7 * 86400      # a draft nobody sent, from its last change
DRAFT_HOLD = 2 * 3600       # a public draft's interview seat, from its last change: after it the seat is anyone's (sent ones
                            # and the team's own drafts keep theirs)
_IDLE = "status = 'draft' AND created_by IS NULL AND updated_at < ?"  # a seat holder past DRAFT_HOLD (bind now - DRAFT_HOLD)
KEEP = 365 * 86400          # a sent package, from sending: ponytail, a year flat; the upgrade is N months after the intake starts
IP_KEEP = 86400
STATUSES = ("draft", "sent", "review", "accepted", "declined")
LANGS = ("ru", "kk", "en")
_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
_DAY = re.compile(r"20[2-9][0-9]-[01][0-9]-[0-3][0-9]")
_HM = re.compile(r"[0-2][0-9]:[0-5][0-9]")
_CTRL = re.compile(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")
_EMAIL = re.compile(r"[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s.]{2,24}")
_MEET = re.compile(r"https://(?:teams\.microsoft\.com|teams\.live\.com)/\S{1,600}")
DATA = Path(__file__).resolve().parents[1] / "i18n" / "ako.json"
# The interview's reminders (due, kbtu/akosend.py). app.create sets both: KEY from TOKEN_KEY (like seats.ICS_KEY), BOT
# the bot's username while AKO_REMIND=1. BOT empty: no Telegram link offered, nothing sent anywhere
KEY = secrets.token_bytes(32)
BOT = ""
D1, H1 = (24 * 3600, 20 * 3600), (3600, 300)  # a reminder's window, seconds before the start: from, until (a missed one is skipped)
INVITES_A_DAY = 3           # "booked" e-mails to one package in a day: an applicant moving their time can't spam an address
LINK_TTL = 300  # a download link the team opens at once: five minutes


def _line(x: object, most: int) -> str:
    return " ".join(_CTRL.sub(" ", x).split())[:most] if isinstance(x, str) else ""


def _id(x: object) -> int | None:
    """A JSON id: an int in SQLite's range, never a bool."""
    return x if isinstance(x, int) and not isinstance(x, bool) and 0 < x < BIG else None


def _key(x: object) -> str | None:
    return x if isinstance(x, str) and len(x) <= 40 else None


def _digest(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def new_token() -> tuple[str, bytes]:
    t = secrets.token_urlsafe(32)
    return t, _digest(t)


def root_of(con) -> Path:
    """The private folder for documents: beside the database, never under /media (served only through the API)."""
    return Path(one(con, "PRAGMA database_list")["file"]).resolve().parent / "ako"


def _unlink(root: Path, paths) -> None:
    for p in paths:
        (root / p).unlink(missing_ok=True)


def _keys(csv: str) -> list[str]:
    return [k for k in csv.split(",") if k]


def _program(r) -> dict:
    return {"id": r["id"], "key": r["key"], "kind": r["kind"], "info": json.loads(r["info"]), "url": r["url"],
            "interview": bool(r["interview"]), "first": _keys(r["first"]), "later": _keys(r["later"]), "optional": _keys(r["optional"])}


def _programs(con, oid: int, all_: bool = False) -> list[dict]:
    return [_program(r) for r in rows(con, f"""SELECT * FROM ako_programs WHERE org_id = ? {'' if all_ else 'AND open = 1'}
        ORDER BY sort, id""", oid)]


def _org(con, oid: int) -> dict:
    o = one(con, "SELECT id, slug, name, i18n FROM orgs WHERE id = ?", oid)
    tr = json.loads(o["i18n"]) if o["i18n"] else {}
    return {"slug": o["slug"], "name": {"ru": o["name"], **{k: x["name"] for k, x in tr.items() if x.get("name")}}}


def _found(r, why: str = ""):
    """The row, or not_found."""
    if not r:
        raise ApiError("not_found", why)
    return r


def _phone(x: object) -> str:
    """A phone as typed: "" for none, a Kazakhstan number normalized, else a plausible number kept as is."""
    ph = str(x or "").strip()
    out = kz_phone(ph) or (_line(ph, 24) if re.fullmatch(r"\+?[0-9 ()-]{7,24}", ph) else "") if ph else ""
    if ph and not out:
        raise ApiError("bad_input", "phone")
    return out


def _app(con, token: object):
    return _found(one(con, "SELECT * FROM ako_apps WHERE token = ?", _digest(token)) if isinstance(token, str) and _TOKEN.fullmatch(token) else None)


def _needs(con, a) -> dict | None:
    p = one(con, "SELECT * FROM ako_programs WHERE id = ?", a["program_id"]) if a["program_id"] else None
    return _program(p) if p else None


def who_of(ip: str, key: bytes) -> str:
    """An address for the daily caps, as a keyed hash (kept a day): an IPv6 address by its /48, as one host's
    allocation holds 2^16 /64s (counted by /64, one /48 would fill the org's and the certificates' shared caps)."""
    try:
        a = ipaddress.ip_address(ip)
        ip = str(ipaddress.ip_network(f"{a}/48", strict=False).network_address) if a.version == 6 else str(a)
    except ValueError:
        pass
    return hmac.new(key, f"ako-ip:{ip}".encode(), hashlib.sha256).hexdigest()[:24]


def _editable(a):
    if a["status"] in ("accepted", "declined"):
        raise ApiError("closed", "ako_decided")
    return a


# Import last: the parts use shared helpers and settings only when a function runs.
from .ako_applicant import (  # noqa: E402,F401
    public, start, view, patch, book,
    submit,
)
from .ako_files import (  # noqa: E402,F401
    _base, _picture, _room, _may, may_add,
    add_file, drop_file, _sig, _bound, link,
    signed, file_for, zip_of,
)
from .ako_interviews import (  # noqa: E402,F401
    _teams, _booked, _release, _free, _take,
    add_slots, _meet, set_day, update_slot, drop_slot,
)
from .ako_reminders import (  # noqa: E402,F401
    ics, _title, _invite, _mac, _reach,
    signed_ics, bind, message, due, claim, sent,
    preview,
)
from .ako_team import (  # noqa: E402,F401
    _access, _team, desks, manages, _row,
    desk, _of, package, new_app, update_app,
    drop_app, Desks,
)
from .ako_retention import (  # noqa: E402,F401
    seed, sweep, _orphans,
)
