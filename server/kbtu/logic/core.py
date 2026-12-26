"""The ground every rule stands on: the caller, errors, the clock, queries, rights; and the shapes the app gets (web/src/lib/api/types.ts)."""
from __future__ import annotations

import calendar
import json
import logging
import re
import secrets
import sqlite3
import threading
import time
import unicodedata
from contextvars import ContextVar
from dataclasses import dataclass, field

from ..db import tx


HOLD = 30 * 60          # an unpaid seat waits 30 min for the receipt
log = logging.getLogger("kbtu.logic")
DOOR_AUTO = 30 * 60     # the door (check-in) opens by itself 30 min before the start …
DOOR_EARLY = 4 * 3600   # … or earlier, from 4 h before, when the club's President or a Vice opens it (organizing.open_door) …
DOOR_LATE = 6 * 3600    # … and, without an end, closes 6 h after the start
NO_END = DOOR_LATE      # the event and its door use the same fallback end
RANK = {"member": 1, "head": 2, "vice": 3, "president": 4}
# A club role's rights: the toggles of its editor. Each needs a level; the
# highest one a role has is its level, which ranks it for the rank rule (whom it acts on). A level without a club role,
# and a role made before the toggles, has its level's rights; the President has them all.
RIGHTS = {"door": "member", "events": "head", "posts": "head", "people": "head", "casting": "head", "team": "head", "money": "vice", "memo": "vice", "profile": "vice",
          "reports": "member"}
# Roster and reports come with Vice and President by default. A club can give them to a Head and a Member respectively.
OWN_FROM = {"team": "vice", "reports": "vice"}
LEVEL_RIGHTS = {lv: frozenset(r for r, need in RIGHTS.items() if RANK[OWN_FROM.get(r, need)] <= RANK[lv]) for lv in RANK}
PROFILE_QR = re.compile(r"\bu_(\d+)_([A-Z2-7]{10})\b")  # a badge QR: …?startapp=u_<id>_<code>
TWO_GIS = re.compile(r"^https://(?:[a-z]+\.)?2gis\.(?:kz|ru|com)/", re.I)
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


SEASON_MONTHS = (2, 8)  # a season starts in February and in August
# typed in by the student: a name in any alphabet (hyphen, apostrophe, space), and a student ID like 24B031234 or a
# master's 26MD1234 (year, a degree letter and 5-7 digits, or two letters and 4-7: the registrar's masters); ASCII digits only
NAME = re.compile(r"[^\W\d_](?:[^\W\d_]|[-' ]){0,39}")
_LAT = "A-Za-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f"  # Latin letters, accented too (U+00D7 and U+00F7 are signs)
LATIN_NAME = re.compile(f"[{_LAT}](?:[{_LAT}]|[-' ]){{0,39}}")  # the Latin name columns (My data)
STUDENT_ID = re.compile(r"\d{2}(?:[A-Z]\d{5,7}|[A-Z]{2}\d{4,7})", re.ASCII)  # a fullwidth digit would clone a real ID


class ApiError(Exception):
    STATUS = {"unauthorized": 401, "need_student": 401, "forbidden": 403, "not_found": 404, "full": 409, "closed": 409,
              "conflict": 409, "guest_list": 403, "rate_limited": 429, "bad_input": 400, "unavailable": 503}

    def __init__(self, code: str, message: str = "", extra: dict | None = None):
        super().__init__(code)
        self.code, self.message, self.extra = code, message, extra or {}

    @property
    def status(self) -> int:
        return self.STATUS[self.code]


@dataclass(frozen=True)
class Viewer:
    id: int
    role: str                   # platform role: user / moderator / admin
    student: bool               # signed in with KBTU (only students act)
    # Admin → an event (app.viewer, X-Staff-Event): the app's admin acting as that event's organizers, in this one request
    # on that event's own routes; `used` collects the rights lent, and the request's audit line names them
    staff_org: int = 0
    # the creator (users.is_founder) from Admin: a President's rights on that club's new event and on any of its events
    # (app.viewer; can, role_in), never its reports; never set for another admin
    lent_full: bool = False
    # his "view as" in that club's Studio (X-Staff-Role, app.viewer): the level and a club role's toggles he acts with
    # instead of the President's, so what he sees there is exactly what works for that role
    lent_role: str = "president"
    lent_rights: str | None = None
    used: list = field(default_factory=list, compare=False, hash=False)
    student_since: int | None = None  # reject writes from before account erasure and re-verification


def viewer_of(con, uid: int) -> Viewer:
    """Whoever a signed download link was made for, with the rights they have now: a ban, a demotion or leaving stops it."""
    u = one(con, """SELECT u.id, u.role, s.user_id IS NOT NULL AS student FROM users u LEFT JOIN students s ON s.user_id = u.id AND s.manual = 0
        WHERE u.id = ? AND u.banned_at IS NULL""", uid) if 0 < uid < 2**63 else None
    if not u:
        raise ApiError("forbidden")
    return Viewer(u["id"], u["role"], bool(u["student"]))


def titled(r, key: str = "title") -> dict:
    """A club role's name and its Kazakh and English ones (the app picks by its language, roleName), from a row
    with `{key}`, `{key}_kk`, `{key}_en`."""
    return {key: r[key], f"{key}Kk": r[f"{key}_kk"], f"{key}En": r[f"{key}_en"]}


TITLES = "t.name AS title, t.name_kk AS title_kk, t.name_en AS title_en"


TZ = 5 * 3600  # Almaty is UTC+5 all year


def now() -> int:
    return int(time.time())


def day_of(ts: int) -> int:
    """The Almaty day number of a moment."""
    return (ts + TZ) // 86400


def day_start(ts: int) -> int:
    """The moment the Almaty day of `ts` began."""
    return (ts + TZ) // 86400 * 86400 - TZ


def night(ts: int) -> int:
    """Quiet hours, 23:00-09:00 Almaty: the moment they end when `ts` falls inside them, else 0."""
    s = (ts + TZ) % 86400
    return ts + (9 * 3600 - s) % 86400 if s >= 23 * 3600 or s < 9 * 3600 else 0


def at(date: str, hm: str) -> int:
    """A form's 'YYYY-MM-DD' and 'HH:MM' in Almaty as a timestamp."""
    y, m, d = (int(x) for x in date.split("-"))
    h, mi = (int(x) for x in hm.split(":"))
    return calendar.timegm((y, m, d, h, mi, 0)) - TZ


def one(con: sqlite3.Connection, sql: str, *args) -> sqlite3.Row | None:
    return con.execute(sql, args).fetchone()


def next_id(con, table: str, *, floor: int = 0) -> int:
    """A new row's id that no row ever had (asks, contacts: SQLite gives a deleted newest row's id to the next insert,
    and a stale button, report or verdict then lands on someone else's). A high-water mark in meta, moved inside the
    caller's transaction; table: a name from our code only."""
    key = f"seq:{table}"
    n = max(floor, int((one(con, "SELECT value FROM meta WHERE key = ?", key) or [0])[0]),
            one(con, f"SELECT COALESCE(MAX(id), 0) FROM {table}")[0]) + 1
    con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, str(n)))
    return n


def chat_owners(con, tg_chat: int) -> set[int]:
    """The clubs holding a Telegram chat by any of its three ways: a sync link, a card on the page, an event's group.
    Every claim checks them all: another club's chat stays theirs."""
    return {r[0] for r in rows(con, """SELECT org_id FROM chat_sync WHERE chat_id = ?1
        UNION SELECT org_id FROM chats WHERE tg_chat_id = ?1 AND org_id IS NOT NULL
        UNION SELECT org_id FROM events WHERE chat_id = ?1 AND org_id IS NOT NULL""", tg_chat)}


def rows(con: sqlite3.Connection, sql: str, *args) -> list[sqlite3.Row]:
    return con.execute(sql, args).fetchall()


def log_action(con, actor: int | None, action: str, target: str, data: str = "{}") -> None:
    """A line of the audit log, now: who (None: the app itself), what, on what ('user:5'), the details as JSON."""
    con.execute("INSERT INTO audit_log (actor_id, action, target, data, at) VALUES (?, ?, ?, ?, ?)", (actor, action, target, data, now()))


def evdel(e: str = "e") -> str:
    """SQL: the event `e` (its alias) is under the admin's delete (organizing.admin_delete_event): gone for everyone at
    once, its club's team too; only Admin's Undo still names it until events_gone purges it."""
    return f"EXISTS (SELECT 1 FROM meta WHERE key = 'evdel:' || {e}.id)"


def deleting(con, eid: int) -> bool:
    return bool(one(con, "SELECT 1 FROM meta WHERE key = ?", f"evdel:{eid}"))


# an orgs row with an official club's tools: official, KBTU's own office or school, or a club at the Ascent's top (clubs.py)
FULL_TOOLS = "(official = 1 OR kind != 'club' OR top_at IS NOT NULL)"
# an event (its id: {e}) whose guests friends may see: never one hosted or co-hosted by an org with org_flags.guests_private (a
# psychological service: who goes there is nobody's business); the organizers' own list is not this
GUESTS_SEEN = """(NOT EXISTS (SELECT 1 FROM events gx JOIN org_flags gf ON gf.org_id IN (gx.org_id, gx.co_org_id) AND gf.guests_private = 1 WHERE gx.id = {e})
    AND NOT EXISTS (SELECT 1 FROM event_cohosts gc JOIN org_flags gf ON gf.org_id = gc.org_id AND gf.guests_private = 1 WHERE gc.event_id = {e}))"""


# the staff's decisions on what waits (Admin → Inbox), and their undos: the audit lines Done shows and decided() reads
MOD_DONE = ("subject_lift", "report_remove", "report_keep", "tg_confirm", "tg_keep", "tg_restore", "post_hide", "fchan_hide", "fchan_release", "fchan_keep",
            "fchan_reply_hide", "fchan_reply_release", "fchan_reply_keep", "fchan_edit_release", "fchan_edit_decline", "chat_approve", "chat_decline", "chat_remove")
ADMIN_DONE = ("capp_yes", "capp_no", "opath_yes", "opath_no", "roster_ok", "roster_no", "event_delete", "tg_report_close")
UNDOES = ("subject_unlift", "restore", "fchan_undo", "fchan_restore", "fchan_reply_undo", "fchan_reply_restore", "capp_undo", "opath_undo", "chat_undo", "event_undo",
          "tg_report_open")
DECISIONS = MOD_DONE + ADMIN_DONE + UNDOES


def same_targets(target: str) -> tuple[str, ...]:
    """One thing's audit targets: a forum channel post is fpost:N for its reports and fchan:N for its moderation."""
    kind, _, ref = target.partition(":")
    return (f"fpost:{ref}", f"fchan:{ref}") if kind in ("fpost", "fchan") else (target,)


def decided(con, target: str) -> ApiError:
    """Two staff on one item: the second decision is a conflict that names who came first, from the audit log's
    decision lines only (never another kind of line: a look-up or a ban is nobody's business here). No line: the thing
    went by itself, its author deleted it."""
    ts = same_targets(target)
    a = one(con, f"""SELECT actor_id, action, at FROM audit_log WHERE target IN ({','.join('?' * len(ts))})
        AND action IN ({','.join('?' * len(DECISIONS))}) ORDER BY id DESC LIMIT 1""", *ts, *DECISIONS)
    p = one(con, PERSON + " WHERE u.id = ?", a["actor_id"]) if a and a["actor_id"] else None
    return ApiError("conflict", "decided", {"by": shown_name(p) if p else None, "action": a["action"] if a else None, "at": a["at"] if a else None})


# staff, not students: typed in by the creator (kbtu.admin staff: consent 'staff', a real ID kept when a
# student turned staff) or signed in on his staff-ok (a placeholder ID `staff<id>`, a policy version accepted). No
# student ID can start with "staff" (STUDENT_ID: two digits first), and a staff row never changes its own ID
# (account.fix_identity). The one rule for every count, card number, comment and chat sync that leaves staff out.
def is_staff(s) -> bool:
    return s["student_id"].startswith("staff") or s["consent_version"] == "staff"


def staff_sql(a: str = "s") -> str:
    """is_staff in SQL, for the students row aliased `a`."""
    return f"({a}.student_id GLOB 'staff*' OR {a}.consent_version = 'staff')"


def need_student(v: Viewer) -> None:
    if not v.student:
        raise ApiError("need_student")


def _admin(v: Viewer) -> None:
    if v.role != "admin":
        raise ApiError("forbidden")


def per_minute(asks: dict[int, list[float]], uid: int, cap: int, t: float) -> None:
    """A worker's own sliding minute (mirror's videos, stars' invoices): past `cap` asks of this person in the last 60 s
    of `t` (time.monotonic), rate_limited; past 5,000 people the ones quiet for a minute are dropped first."""
    if len(asks) > 5000:
        for k in [k for k, x in asks.items() if x[-1] <= t - 60]:
            del asks[k]
    recent = [x for x in asks.get(uid, ()) if x > t - 60]
    if len(recent) >= cap:
        raise ApiError("rate_limited")
    asks[uid] = [*recent, t]


def need_current_student(con, v: Viewer) -> None:
    """Recheck a verified account inside a write that may follow an account erasure."""
    s = one(con, "SELECT verified_at FROM students WHERE user_id = ? AND manual = 0", v.id)
    if not s or (v.student_since is not None and s[0] != v.student_since):
        raise ApiError("need_student")


def role_in(con, v: Viewer, org: int) -> str | None:
    """My role in an org. Only students can be members (a guest's old rows don't count)."""
    if v.lent_full and org == v.staff_org:  # the creator from Admin, on that one event's club (app.viewer)
        return v.lent_role
    if not v.student:
        return None
    r = one(con, "SELECT role FROM org_members WHERE org_id = ? AND user_id = ?", org, v.id)
    return r["role"] if r else None


def at_least(role: str | None, least: str) -> bool:
    return role is not None and RANK[role] >= RANK[least]


def overseer(con, v: Viewer) -> bool:
    """DMP Head+ (an org with can_oversee) or the admin."""
    return v.student and (v.role == "admin" or one(con, """SELECT 1 FROM org_members m JOIN orgs o ON o.id = m.org_id
        WHERE m.user_id = ? AND o.can_oversee = 1 AND m.role != 'member'""", v.id) is not None)


PERSON_COLS = ("u.id, u.tg_first_name, u.tg_last_name, u.tg_photo_url, u.tg_photo_path, u.tg_photo_src, u.is_founder, u.mark, u.show_going, s.first_name, s.last_name, s.first_lat, s.last_lat, u.nick, u.birth_date,"
               " u.role AS platform_role,"  # aliased: lists join a club role as `role`
               " CASE WHEN u.avatar_tg = 0 THEN (SELECT path FROM files WHERE id = u.avatar_file_id) END AS own_photo")
PERSON = f"SELECT {PERSON_COLS} FROM users u LEFT JOIN students s ON s.user_id = u.id"


def _once(con, key: str, value: str) -> bool:
    """True the first time a periodic job runs for `value` (a week, a day): the bot's rounds come every few seconds."""
    if one(con, "SELECT 1 FROM meta WHERE key = ? AND value = ?", key, value):
        return False
    con.execute("INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value", (key, value))
    return True


SHARE_TTL = 3600   # a card handed from the browser to the bot (share_hold): an hour to open Telegram and pick the chats
SHARE_AN_HOUR = 30  # cards one person may hand over an hour (each may mint a link: an award's, a club's)


def share_hold(con, uid: int, tg: int, card: dict) -> str:
    """Outside the Mini App (a browser, the phone apps) there is no shareMessage: the card the server built waits here
    for the bot under a one-time secret in its start link (t.me/<bot>?start=sh_<secret>). The secret carries nothing
    itself; only the Telegram account signed in here gets the card, within SHARE_TTL (bot._share_start, inline_answer)."""
    with tx(con):
        if one(con, """SELECT COUNT(*) FROM meta WHERE key >= 'share:' AND key < 'share;'
                AND json_extract(value, '$.uid') = ? AND json_extract(value, '$.at') >= ?""", uid, now() - SHARE_TTL)[0] >= SHARE_AN_HOUR:
            raise ApiError("rate_limited", "share")
        secret = secrets.token_urlsafe(16)
        con.execute("INSERT INTO meta (key, value) VALUES (?, ?)", (f"share:{secret}", json.dumps({"uid": uid, "tg": tg, "at": now(), "card": card})))
    return secret


def share_card(con, tg: int, secret: str, start: bool = False, *, forum: bool = True) -> dict | None:
    """The card held for this Telegram account, or None (unknown, expired, someone else's: one answer for all).
    start: the bot's /start, once per secret; the Share button's inline query may ask again until SHARE_TTL."""
    if not re.fullmatch(r"[\w-]{22}", secret):
        return None
    r = one(con, "SELECT value FROM meta WHERE key = ?", f"share:{secret}")
    held = json.loads(r[0]) if r else None
    if not held or held["tg"] != tg or held["at"] < now() - SHARE_TTL:
        return None
    if not forum and held["card"]["id"].startswith("fp-"):
        return None
    if held["card"]["id"].startswith("recap-") and not one(con, "SELECT 1 FROM meta WHERE key = 'recap'"):  # recap.SWITCH: off since
        return None
    if start and not con.execute("UPDATE meta SET value = json_set(value, '$.started', 1) WHERE key = ? AND json_extract(value, '$.started') IS NULL",
                                 (f"share:{secret}",)).rowcount:
        return None
    return held["card"]




# ---------------------------------------------------------------- shapes

# the Student Government: a mark "Student Government" and first in lists, no rights beyond any club's
GOV_SLUG = "studentgovernment"


def org_ref(con, o: sqlite3.Row, files: dict | None = None) -> dict:
    """A club wherever it shows: its mark is its uploaded logo, or else its emoji on its cover. `files`: the logos
    already read (_by_id), when building a list."""
    logo = media_shape(files[o["logo_file_id"]]) if files and o["logo_file_id"] in files else photo(con, o["logo_file_id"])
    return {"id": o["id"], "slug": o["slug"], "name": o["name"], "short": o["short"], "abbr": o["abbr"],
            "emoji": o["emoji"], "cover": o["cover"], "kind": o["kind"], "official": bool(o["official"]), "logo": logo["thumb"] if logo else None,
            **({"gov": True} if o["slug"] == GOV_SLUG else {}),
            # the app shows the viewer's language (api/client.ts); a club's description only where it shows (org_shape)
            **({"i18n": {k: {a: b for a, b in x.items() if a != "description"} for k, x in json.loads(o["i18n"]).items()}} if o["i18n"] else {})}


def _org(con, oid: int) -> sqlite3.Row:
    return one(con, "SELECT * FROM orgs WHERE id = ?", oid)


def _qs(ids) -> str:
    return ",".join("?" * len(ids))


def _by_id(con, table: str, ids) -> dict[int, sqlite3.Row]:
    """Rows of `table` by id, in one query: a list of cards reads its clubs and files this way, not one by one."""
    ids = list({i for i in ids if i is not None})
    return {r["id"]: r for r in rows(con, f"SELECT * FROM {table} WHERE id IN ({_qs(ids)})", *ids)} if ids else {}


def _rights_from(role: str, rights: str | None) -> frozenset[str]:
    """A club role's toggles, else its level's; the door is every member's, not a toggle."""
    return LEVEL_RIGHTS[role] if role == "president" or rights is None else frozenset(filter(None, rights.split(","))) | {"door"}


def club_rights(role: str, rights: str | None, o) -> frozenset[str]:
    """_rights_from in that club: memos to DMP are a recognised club's alone (official, or the Ascent's top:
    a club DMP has not accepted yet may not write to it as an organization)."""
    r = _rights_from(role, rights)
    return r if o["official"] or o["top_at"] else r - {"memo"}


def rights_of(con, uid: int, oid: int) -> frozenset[str]:
    """What someone may do in a club: their club role's toggles, else their level's."""
    m = one(con, """SELECT m.role, t.rights, o.official, o.top_at FROM org_members m JOIN orgs o ON o.id = m.org_id
        LEFT JOIN org_roles t ON t.id = m.role_id WHERE m.org_id = ? AND m.user_id = ?""", oid, uid)
    return club_rights(m["role"], m["rights"], m) if m else frozenset()


# what the admin may do on another club's event from Admin: run it (edit, updates, attendees, cancel); never its money
# (prices, receipts) nor its door (who came is the organizers' at the door)
STAFF_RIGHTS = frozenset({"events"})


def can(con, v: Viewer, oid: int | None, right: str) -> bool:
    """I may do this in this club (students only act); or, from Admin, the admin on that one event (STAFF_RIGHTS),
    the creator with a President's but its reports (lent_full). Receipts stay the club's: their routes never take the staff headers."""
    if v.student and oid and right in rights_of(con, v.id, oid):
        return True
    # reports are the club team's own, with their own consent (evreports.py): never lent, not even to the creator
    if oid and oid == v.staff_org and (not v.lent_full and right in STAFF_RIGHTS or v.lent_full and right != "reports" and right in club_rights(
            v.lent_role, v.lent_rights, one(con, "SELECT official, top_at FROM orgs WHERE id = ?", oid))):
        v.used.append(right)
        return True
    return False


def _may(con, v: Viewer, oid: int, right: str) -> None:
    if not can(con, v, oid, right):
        raise ApiError("forbidden")


def can_vice_team(con, v: Viewer, oid: int) -> bool:
    """Roster operations reserved for Vice or above, including the creator's rank when acting from Admin."""
    return at_least(role_in(con, v, oid), "vice") and can(con, v, oid, "team")


def _rights(con, v: Viewer) -> dict[int, frozenset[str]]:
    """My rights in each club I'm in, read once for a list."""
    return {r["org_id"]: _rights_from(r["role"], r["rights"]) for r in rows(con, """SELECT m.org_id, m.role, t.rights FROM org_members m
        LEFT JOIN org_roles t ON t.id = m.role_id WHERE m.user_id = ?""", v.id)} if v.student else {}


def organizes(con, v: Viewer) -> bool:
    """In some club's team: may upload covers, photos and videos (any member makes a draft, organizing.create_event). Or
    the admin for a club's event (X-Staff-Org)."""
    return bool(v.staff_org) or bool(_rights(con, v))


def may_cover(con, v: Viewer) -> bool:
    """A picture for a cover: an organizer's, or the admin's for an outside event (outside.py); a video stays the club's."""
    return v.role == "admin" or organizes(con, v)


def _roles(con, v: Viewer) -> dict[int, str]:
    """My role in each org I'm in (students only: a guest's old rows don't count)."""
    out = {r[0]: r[1] for r in rows(con, "SELECT org_id, role FROM org_members WHERE user_id = ?", v.id)} if v.student else {}
    if v.lent_full and v.staff_org:  # the creator from Admin, that club's President (app.viewer), as role_in
        out[v.staff_org] = v.lent_role
    return out


def short_name(p: sqlite3.Row) -> str:
    """"Alikhan S" for students (no dot), the Telegram first name otherwise."""
    if p["first_name"]:
        return f"{p['first_name']} {p['last_name'][:1] if p['last_name'] else ''}".strip()
    return p["tg_first_name"] or GONE["ru"]  # Telegram never has an empty first name: a deleted account's


# a deleted account's name where its posts and comments stay: content stays, the person goes
GONE = {"ru": "\u0423\u0434\u0430\u043b\u0451\u043d\u043d\u044b\u0439 \u0430\u043a\u043a\u0430\u0443\u043d\u0442",
        "kk": "\u0416\u043e\u0439\u044b\u043b\u0493\u0430\u043d \u0430\u043a\u043a\u0430\u0443\u043d\u0442", "en": "Deleted account"}


def shown_name(p: sqlite3.Row) -> str:
    """The name lists, cards and feeds show: the nickname when there is one. A nick is a display name, not a mask:
    the profile shows the real short name too (person_ref's `realName`)."""
    return p["nick"] or short_name(p)


def name_i18n(p) -> dict:
    """The short name in the English UI: the Latin one where KBTU's directory, the freshmen list or the student gave it
    (the client's localize() swaps it in, `name` unless a nick stands there, and `realName`); no Latin name: as in every
    language. ponytail: never a generated transliteration (a spelling is personal); a display-only
    one needs its own title-cased table."""
    if "first_lat" not in p.keys() or not p["first_lat"]:
        return {}
    lat = f"{p['first_lat']} {p['last_lat'][:1] if p['last_lat'] else ''}".strip()
    return {"i18n": {"en": {"realName": lat} if p["nick"] else {"name": lat, "realName": lat}}}


def avatar_of(p: sqlite3.Row) -> str | None:
    """My own photo while the "Photo from Telegram" switch is off, else Telegram's (refreshed on every open): our copy
    once the bot has made it, t.me until then."""
    copy = p["tg_photo_path"] if p["tg_photo_src"] == p["tg_photo_url"] else None  # a new t.me photo: t.me till copied
    return f"media/{p['own_photo'] or copy}.t.webp" if p["own_photo"] or copy else p["tg_photo_url"]


# the request's caller (app.conn makes it, app.viewer fills it): {"student": bool}; None outside a request (the bot, jobs).
# ponytail: a request-wide holder, not a Viewer passed to person_ref's 60-odd callers; pass it if one ever needs another rule
CALLER: ContextVar[dict | None] = ContextVar("caller", default=None)


def in_ios() -> bool:
    """The request comes from the iPhone app: App Store rules that hold there alone (a guest's deletion)."""
    return bool((CALLER.get() or {}).get("ios"))


# SQL: AND the author ({u}) isn't someone I blocked; one value: my id. Signed words only, never an anonymous
# row: one that vanished once its author was blocked would tell whose it is
NOT_BLOCKED = "NOT EXISTS (SELECT 1 FROM blocks b WHERE b.user_id = ? AND b.blocked_id = {u})"


def birthday_today(birth_date: str | None) -> bool:
    """Only this flag leaves another person's row; February 29 matches only on that date."""
    return bool(birth_date and birth_date[5:] == time.strftime("%m-%d", time.gmtime(now() + TZ)))


def person_ref(p: sqlite3.Row) -> dict:
    # the app's moderators and admins carry a badge everyone sees, like the founder's
    staff = p["platform_role"] if "platform_role" in p.keys() and p["platform_role"] in ("admin", "moderator") else None
    # a nick never hides the name from students; anyone else sees the nick alone (link_card's rule)
    real = p["nick"] and (CALLER.get() or {}).get("student") is not False
    return {"id": p["id"], "name": shown_name(p), "nick": p["nick"], "avatar": avatar_of(p), "founder": bool(p["is_founder"]), "mark": p["mark"], "staff": staff,
            "birthdayToday": birthday_today(p["birth_date"]),
            **({"realName": short_name(p)} if real else {}),
            **({"i18n": {k: {"name": x} for k, x in GONE.items()}} if not p["first_name"] and not p["tg_first_name"] else name_i18n(p) if real or not p["nick"] else {})}


def end_of(e: sqlite3.Row) -> int:
    end = e["ends_at"]
    return end if end is not None else e["starts_at"] + DOOR_LATE


def door_at(e) -> int:
    """When the event's door opens: the early opening, unless the event moved since (more than 4 h off), else T-30."""
    early = e["door_open_at"]
    return early if early is not None and e["starts_at"] - DOOR_EARLY <= early < e["starts_at"] - DOOR_AUTO else e["starts_at"] - DOOR_AUTO


def door_shut(e, t: int) -> str | None:
    """Why the door is shut now: "not_open" (before it opens), "closed" (after the end), None when open."""
    return "not_open" if t < door_at(e) else "closed" if t > end_of(e) else None


def _door_ref(p: sqlite3.Row) -> dict:
    """The door checks the real short name beside a nick, and without one."""
    return {**person_ref(p), "realName": short_name(p)}


def clean_nick(val: object) -> str | None:
    """2-24 characters, spaces squeezed, nothing invisible; no @handles or links (a nick is a name, not an ad). Empty
    clears it."""
    s = _one_line(val)
    if not s:
        return None
    from .fchannel import anon_mark
    if not 2 <= len(s) <= 24 or _AD.search(s) or anon_mark(s):  # nor an anonymous author's mark
        raise ApiError("bad_input", "nick")
    return s


def clean_bio(val: object) -> str:
    """My profile's line under the name, by the nick's rule: one line, nothing invisible, no @handles or links; 150
    characters at most. Empty clears it. A line break is a space; the emoji joiner stays (one emoji, not its parts)."""
    if val is not None and not isinstance(val, str):
        raise ApiError("bad_input", "bio")
    s = " ".join("".join(ch for ch in " ".join((val or "").split()) if ch == "‍" or unicodedata.category(ch)[0] != "C").split())
    s = s.strip("‍ ")[:150]
    if _AD.search(s):
        raise ApiError("bad_input", "bio")
    return s


_AD = re.compile(r"@|https?:|t\.me/|www\.", re.I)
def _one_line(val: object) -> str:
    return " ".join("".join(ch for ch in str(val or "") if unicodedata.category(ch)[0] != "C").split())


def taken(con, eid: int) -> int:
    """Seats not free: held, going, and whoever is in the hall already, their receipt rejected after they came in."""
    return one(con, "SELECT COUNT(*) FROM registrations WHERE event_id = ? AND (status IN ('hold','going') OR checked_in_at IS NOT NULL)", eid)[0]


def free_taken(con, eid: int) -> int:
    """A paid event's free seats for 1st-year students already given."""
    return one(con, "SELECT COUNT(*) FROM registrations WHERE event_id = ? AND status = 'going' AND free = 1", eid)[0]


def course_of(sid: str | None, t: int | None = None) -> int | None:
    """The year of study from the student ID: 24B031234 entered in 2024, the academic year turning on September 1
    (Almaty); 1 to 6 (an ID handed out in August for the coming intake is a 1st year already). None for an ID without
    that shape (staff, an admin's own marks)."""
    m = re.match(r"(\d{2})[A-Z]", sid or "")
    if not m:
        return None
    n = academic_year(t) - (2000 + int(m.group(1))) + 1
    return None if n < 0 else max(1, min(course_cap(sid), n))  # an ID from a year still ahead is made up (the coming intake's: 0 -> 1)


def course_cap(sid: str | None) -> int:
    """The last year of the degree the ID's letter names: B bachelor 4, M master 2; any other letter 6.
    Nobody is ever marked graduated: the app can't know (repeaters, leave), so the year stops at the last one."""
    m = re.match(r"\d{2}([A-Z])", sid or "")
    return {"B": 4, "M": 2}.get(m.group(1) if m else "", 6)


def academic_year(t: int | None = None) -> int:
    """2026 from September 1, 2026 to August 31, 2027 (Almaty)."""
    d = time.gmtime((now() if t is None else t) + TZ)
    return d.tm_year if d.tm_mon >= 9 else d.tm_year - 1


def course_day(con) -> None:
    """Daily, so on September 1 (Almaty): every year of study a year on, up to the degree's last (course_cap; a
    stored year already past it, the portal's, is never lowered). A course was right for
    course_year, or else for the academic year it was written in (synced_at; an August ID of the coming intake: its own
    year). Moved on, not re-read from the ID: the portal's years stay (a repeater's ID is older than their year)."""
    if not _once(con, "course_day", str(day_of(now()))):
        return
    ay = academic_year()
    for r in rows(con, "SELECT user_id, student_id, course, course_year, synced_at FROM students WHERE course IS NOT NULL"):
        m = re.match(r"(\d{2})[A-Z]", r["student_id"])
        since = r["course_year"] or max(academic_year(r["synced_at"]), 2000 + int(m.group(1)) if m else 0)
        if since < ay:
            con.execute("UPDATE students SET course = ?, course_year = ? WHERE user_id = ?", (min(max(course_cap(r["student_id"]), r["course"]), r["course"] + ay - since), ay, r["user_id"]))


# KBTU may configure an intake date when its account issuance dates reliably distinguish first years.
MS_AGE_CUTOFF: str | None = None


def first_year_free(con, uid: int) -> bool:
    """A first-year bachelor needs directory evidence before a paid seat can be issued for free. The ID names this
    academic year's intake, or the coming one's (handed out in August, before the year turns on September 1); the
    intake date, if configured, is read in the ID's own year."""
    ay = academic_year() % 100
    return bool(one(con, """SELECT 1 FROM students WHERE user_id = ? AND manual = 0 AND ms_oid IS NOT NULL
        AND course = 1 AND (student_id GLOB ? OR student_id GLOB ?) AND
        (upper(json_extract(ms_profile, '$.employeeId')) = student_id OR
         date(json_extract(ms_profile, '$.createdDateTime')) >= '20' || substr(student_id, 1, 2) || '-' || ?)""",
        uid, f"{ay:02d}B*", f"{(ay + 1) % 100:02d}B*", MS_AGE_CUTOFF))


def _free_seat(con, e: sqlite3.Row, uid: int) -> bool:
    """Whether this person gets one of the event's free seats: first_year_free, while some are left."""
    return bool(e["price"] and e["free_first"] and free_taken(con, e["id"]) < e["free_first"] and first_year_free(con, uid))


def friend_ids(con, uid: int) -> list[int]:
    return [r[0] for r in rows(con, "SELECT b FROM friendships WHERE a = ? UNION SELECT a FROM friendships WHERE b = ?", uid, uid)]


def media_shape(f: sqlite3.Row) -> dict:
    """types.ts Media. Relative URLs: the app resolves them against its own address (routes/pages.py serves /media/)."""
    return {"id": f["id"], "url": f"media/{f['path']}.webp", "thumb": f"media/{f['path']}.t.webp", "w": f["width"], "h": f["height"], "blur": "", "color": f["color"]}


def photo(con, file_id: int | None) -> dict | None:
    f = one(con, "SELECT * FROM files WHERE id = ?", file_id) if file_id else None
    return media_shape(f) if f else None


def _focus_of(s: str | None) -> list[float] | None:
    return [float(c) for c in s.split(",")] if s else None


def _event_cover(con, e: sqlite3.Row, files: dict | None = None, by: list | None = None) -> dict | None:
    """types.ts Media with its focus, and `formats`: those that have their own crop ({focus}) or their own photo (a whole
    Media) over it (event_covers). by: that event's rows when a list read them once for all its events."""
    cover = media_shape(files[e["cover_file_id"]]) if files and e["cover_file_id"] in files else photo(con, e["cover_file_id"])
    if cover:
        cover["focus"] = _focus_of(e["cover_focus"])
        own = {}
        for r in rows(con, "SELECT * FROM event_covers WHERE event_id = ?", e["id"]) if by is None else by:
            f = files[r["file_id"]] if files and r["file_id"] in files else one(con, "SELECT * FROM files WHERE id = ?", r["file_id"]) if r["file_id"] else None
            own[r["format"]] = {**(media_shape(f) if f else {}), "focus": _focus_of(r["focus"])}
        if own:
            cover["formats"] = own
    return cover


UPLOAD_LIMIT = {"receipt": 8, "avatar": 8, "cover": 24, "album": 40, "document": 8, "cert_template": 12, "video": 4}
UPLOAD_WINDOW = 600


def upload_attempt(con, v: Viewer, kind: str) -> None:
    """Reserve processing before decoding. One small counter per person and kind across workers and transports."""
    _rate_attempt(con, f"upload:{v.id}:{kind}", UPLOAD_LIMIT[kind], UPLOAD_WINDOW)


def rate_attempt(con, uid: int, action: str, cap: int, window: int = 600) -> None:
    """Reserve a short burst slot across workers. Call before external work or inside the write it protects."""
    _rate_attempt(con, f"rate:{uid}:{action}", cap, window)


def export_attempt(con, v: Viewer) -> None:
    """Share the Telegram file budget across rosters and reports before building or auditing a file."""
    rate_attempt(con, v.id, "telegram_file", 30)


def forum_report_attempt(con, uid: int) -> None:
    rate_attempt(con, uid, "forum_comment_report", 20)


def _rate_attempt(con, key: str, cap: int, window: int) -> None:
    with tx(con):
        t = now()
        row = one(con, "SELECT value FROM meta WHERE key = ?", key)
        start, count = map(int, row[0].split(":")) if row else (t, 0)
        if t >= start + window:
            start, count = t, 0
        if count >= cap:
            raise ApiError("rate_limited")
        con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, f"{start}:{count + 1}"))


def add_photo(con, v: Viewer, saved: dict) -> dict:
    """A processed upload (media.save) becomes a file the uploader can put on an event. Organizers only (Head+), and the admin."""
    if not may_cover(con, v):
        raise ApiError("forbidden")
    f = one(con, "SELECT * FROM files WHERE sha256 = ? AND kind = 'event_cover' AND owner_id = ?", saved["sha256"], v.id)
    if not f:
        cur = con.execute("""INSERT INTO files (sha256, kind, mime, bytes, width, height, path, owner_id, created_at, color)
            VALUES (?, 'event_cover', 'image/webp', ?, ?, ?, ?, ?, ?, ?)""", (saved["sha256"], saved["bytes"], saved["width"], saved["height"],
                                                                        saved["path"], v.id, now(), saved["color"]))
        f = one(con, "SELECT * FROM files WHERE id = ?", cur.lastrowid)
    return media_shape(f)


def card(con, v: Viewer, e: sqlite3.Row) -> dict:
    return cards(con, v, [e])[0]


_SHARED: dict = {}  # (kind, id) -> (until, the row it was made from, its part that is the same for every viewer)
_SHARED_LOCK = threading.Lock()  # build() only reads: it never waits for the write lock while holding this
SHARED_TTL = 15


def shared(kind: str, found: list[sqlite3.Row], build) -> dict[int, dict]:
    """The viewer-independent part of each row's shape (build(rows) -> {id: part}), kept per worker SHARED_TTL seconds
    (~100 ms CPU per app open otherwise). Keyed by the whole row: an edit of it is seen at once, in every worker;
    what is counted around it (seats taken, an org's logo) may lag up to SHARED_TTL. Only rows the viewer may see are
    passed in: who sees what is decided per request, before this, never cached."""
    def kept() -> dict[int, dict]:
        t = time.monotonic()
        return {x["id"]: hit[2] for x in found if (hit := _SHARED.get((kind, x["id"]))) and hit[0] > t and hit[1] == tuple(x)}
    out = kept()
    if len(out) < len(found):
        with _SHARED_LOCK:  # all expire at once: one thread builds, the others wait for its answer instead of building it too
            t, out = time.monotonic(), kept()
            if miss := [x for x in found if x["id"] not in out]:
                if len(_SHARED) > 5000:  # ponytail: drop all at a size cap, an LRU if lists ever outgrow it
                    _SHARED.clear()
                building = (0.0, None, None)  # until 0: never served
                _SHARED.update({(kind, x["id"]): building for x in miss})
                made = build(miss)
                for x in miss:
                    if _SHARED.get((kind, x["id"])) is building:  # else an edit dropped it meanwhile: this answer may be from before it
                        _SHARED[(kind, x["id"])] = (t + SHARED_TTL, tuple(x), made[x["id"]])
                out |= made
    return out


def cards(con, v: Viewer, evs: list[sqlite3.Row], share: bool = False) -> list[dict]:
    """Event cards (types.ts EventCard). A list asks each thing once for all its events: card by card, the Afisha of a
    few hundred events is 1200 queries and the slowest call of the app's start. share: the lists everyone
    opens (Afisha) take the part that is the same for all from shared(); a single card is always read fresh."""
    if not evs:
        return []
    ids = [e["id"] for e in evs]
    q = _qs(ids)
    part = shared("event", evs, lambda found: _event_parts(con, found)) if share else _event_parts(con, evs)
    mine = {r["event_id"]: r for r in rows(con, f"SELECT * FROM registrations WHERE user_id = ? AND event_id IN ({q})", v.id, *ids)}
    regs = [r["id"] for r in mine.values()]
    receipts = {c["registration_id"]: c for c in rows(con, f"""SELECT c.registration_id, c.status, c.flags, c.reviewed_at FROM receipts c JOIN registrations r ON r.id = c.registration_id
        WHERE c.registration_id IN ({_qs(regs)}) AND c.created_at >= r.created_at ORDER BY c.id""", *regs)}  # the last one of this seat wins
    rated = dict(rows(con, f"SELECT event_id, score FROM event_ratings WHERE user_id = ? AND event_id IN ({q})", v.id, *ids))
    saved = {r[0] for r in rows(con, f"SELECT event_id FROM saved_events WHERE user_id = ? AND event_id IN ({q})", v.id, *ids)}
    asks = dict(rows(con, f"SELECT event_id, status FROM team_asks WHERE user_id = ? AND event_id IN ({q})", v.id, *ids))  # seats.team_ask
    friends: dict[int, list] = {}
    if v.student:  # friends see where you go only if you allow it; guests see nobody; nobody at a private-guests org's (GUESTS_SEEN)
        for p in rows(con, f"""SELECT {PERSON_COLS}, r.event_id AS ev FROM registrations r JOIN users u ON u.id = r.user_id
                LEFT JOIN students s ON s.user_id = u.id WHERE r.event_id IN ({q}) AND r.status = 'going' AND u.show_going = 1 AND {GUESTS_SEEN.format(e='r.event_id')}
                AND r.user_id IN (SELECT b FROM friendships WHERE a = ? UNION SELECT a FROM friendships WHERE b = ?) ORDER BY r.id""", *ids, v.id, v.id):
            friends.setdefault(p["ev"], []).append(person_ref(p))
    out = []
    for e in evs:
        reg, my = mine.get(e["id"]), None
        if reg:
            my = {"status": reg["status"], "cancelReason": reg["cancel_reason"], "ticketCode": reg["ticket_code"].partition("-")[2] if reg["status"] == "going" else None,
                  "holdUntil": reg["hold_until"], "checkedInAt": reg["checked_in_at"], "receipt": c["status"] if (c := receipts.get(reg["id"])) else "none",
                  "receiptFlags": [x for x in c["flags"].split(",") if x and x not in ("spot", "partial", "resent")] if c and c["status"] == "accepted" and c["reviewed_at"] is None else [],
                  "free": bool(reg["free"]),
                  "ics": f"/api/events/{e['id']}/ics?k={ics_sig(e['id'])}" if reg["status"] == "going" and e["visibility"] == "public" and not e["school"] else None,
                  "rating": rated.get(e["id"]) if reg["checked_in_at"] is not None else None,
                  "ratingDismissed": bool(reg["rating_dismissed"]), "note": reg["note"]}
        out.append({**part[e["id"]], "my": my, "saved": e["id"] in saved, "friends": friends.get(e["id"], []),
                    **({"teamAsk": a} if (a := asks.get(e["id"])) else {})})
    return out


def _event_parts(con, evs: list[sqlite3.Row]) -> dict[int, dict]:
    """The part of each event's card that is the same for every viewer."""
    ids = [e["id"] for e in evs]
    q = _qs(ids)
    taken = dict(rows(con, f"SELECT event_id, COUNT(*) FROM registrations WHERE event_id IN ({q}) AND (status IN ('hold','going') OR checked_in_at IS NOT NULL) GROUP BY event_id", *ids))
    paid = [e["id"] for e in evs if e["price"] and e["free_first"]]  # free seats for 1st-years are counted only where there are some
    free = dict(rows(con, f"SELECT event_id, COUNT(*) FROM registrations WHERE event_id IN ({_qs(paid)}) AND status = 'going' AND free = 1 GROUP BY event_id",
                     *paid)) if paid else {}
    orgs = _by_id(con, "orgs", (e["org_id"] for e in evs))
    co = cohosts_of(con, ids)  # the accepted co-host club, shown beside the host ("Crystal × JCC")
    slides: dict[int, list] = {}
    for r in rows(con, f"SELECT event_id, file_id FROM event_slides WHERE event_id IN ({q}) ORDER BY pos", *ids):
        slides.setdefault(r["event_id"], []).append(r["file_id"])
    covers: dict[int, list] = {}  # a format's own crop or photo (event_covers)
    for r in rows(con, f"SELECT * FROM event_covers WHERE event_id IN ({q})", *ids):
        covers.setdefault(r["event_id"], []).append(r)
    files = _by_id(con, "files", [*(e["cover_file_id"] for e in evs), *(o["logo_file_id"] for o in [*orgs.values(), *co.values()]),
                                  *(i for s in slides.values() for i in s), *(r["file_id"] for c in covers.values() for r in c)])
    videos = _by_id(con, "videos", (e["video_id"] for e in evs))
    santas = santa.parts(con, ids)  # Secret Santa is on: sign-up asks a wishlist (santa.py)
    return {e["id"]: (lend if e["hidden_at"] or orgs[e["org_id"]]["status"] == "hidden" else dict)({
        "id": e["id"], "org": org_ref(con, orgs[e["org_id"]], files), "coHost": org_ref(con, co[e["id"]], files) if e["id"] in co else None,
        "status": e["status"], "title": e["title"],
        "startsAt": e["starts_at"], "endsAt": e["ends_at"], "publishedAt": e["published_at"], "place": e["place"], "placeUrl": e["place_url"],
        "online": e["online"] is not None, "onlineUrl": e["online"] or None,  # validated when saved (online_url)
        "cover": _event_cover(con, e, files, covers.get(e["id"], [])),
        "slides": [media_shape(files[i]) for i in slides.get(e["id"], []) if i in files],
        "emoji": e["emoji"], "color": e["color"], "tint": e["tint"] or "#3B6BFF", "seats": e["seats"], "taken": taken.get(e["id"], 0),
        "firstYear": bool(e["first_year"]), "needsPhone": bool(e["needs_phone"]), "needsVolunteers": e["volunteers"], "externalUrl": e["external_url"], "guestHost": e["guest_host"],
        # its own questions at sign-up ("questions" is Studio's count)
        "form": json.loads(e["questions"]) if e["questions"] else None, "price": e["price"], "visibility": e["visibility"],
        "regUntil": e["reg_until"], "doorAt": door_at(e) if e["starts_at"] else None, "lateSignup": bool(e["late_signup"]), "freeFirst": e["free_first"] if e["price"] else None,
        "guestList": bool(e["guest_list"]), "ageCheck": bool(e["age_check"]),
        "freeLeft": max(0, e["free_first"] - free.get(e["id"], 0)) if e["price"] and e["free_first"] else None,
        "leadersFrom": e["leaders_from"], "meeting": bool(e["meeting"]),
        **({"school": e["school"]} if e["school"] else {}),  # only its students see it (seats.school_ok): their label
        **({"teamMin": e["team_min"], "teamMax": e["team_max"], "teamCap": e["team_cap"]} if e["team_max"] is not None else {}),  # a team event (evteams.py)
        "video": video_shape(x) if (x := videos.get(e["video_id"])) and x["status"] == "ready" else None,
        **({"santa": santas[e["id"]]} if e["id"] in santas else {}),
        **({"i18n": {k: {"title": x["title"]} for k, x in json.loads(e["i18n"]).items()}} if e["i18n"] else {}),
    }) for e in evs}


def full(con, v: Viewer, e: sqlite3.Row) -> dict:
    head = can(con, v, e["org_id"], "events")  # the club's team only: the app's admin sees the event as a student does
    c = card(con, v, e)
    # the treasurer's Kaspi name and phone: only to who pays (a held or taken seat) and the club's team, never to all;
    # the admin from Admin (staff_org) runs the event but gets none of the club's own: no Kaspi details, no DMP memo,
    # no rating comments
    lent = v.staff_org == e["org_id"] and not v.lent_full  # the creator sees it as its President does
    pay = head and not lent or can(con, v, e["org_id"], "money") or (c["my"] or {}).get("status") in ("hold", "going")
    out = _full(con, v, e, c, head, pay)
    if e["status"] == "draft":  # a member's draft and its way to the club's yes (organizing.submit_event)
        r = one(con, "SELECT asked_at, reason FROM event_reviews WHERE event_id = ?", e["id"])
        out["review"] = {"mine": e["created_by"] == v.id, "askedAt": r["asked_at"] if r else None, "reason": r["reason"] if r else None}
    if v.lent_full and v.staff_org == e["org_id"]:
        out["lentFull"] = True  # the editor shows him its President's rows (app.viewer decided)
    if lent:
        out["memo"] = None
        if out["ratings"]:
            out["ratings"]["comments"] = []
    return lend(out) if e["hidden_at"] else out


def _full(con, v: Viewer, e: sqlite3.Row, c: dict, head: bool, pay: bool) -> dict:
    return {**c, **({"i18n": json.loads(e["i18n"])} if e["i18n"] else {}), "description": e["description"],
            "payToName": e["pay_to_name"] if pay else None, "payPhone": e["pay_phone"] if pay else None, "meetingTag": e["meeting_tag"], "forBoard": bool(e["for_board"]),
            "memo": json.loads(e["memo"]) if head and e["memo"] else None, "cohost": cohost_view(con, e) if head else None,
            "crew": crew_view(con, v, e), "myCrew": crew_kind(con, v, e),  # the door helpers (crew.py): theirs to give, mine to use
            "badgeName": e["badge_name"], **_album_view(con, v, e), "commentsOn": bool(e["comments_on"]),
            "doc": _doc_view(con, e["id"]),
            "discuss": e["channel_link"] if e["comments_on"] else None,  # its post's comments in Telegram (the talk is there)
            "comments": one(con, "SELECT COUNT(*) FROM comments WHERE event_id = ? AND deleted_at IS NULL", e["id"])[0],
            "updates": [{"id": u["id"], "body": u["body"], "at": u["created_at"], "canDelete": head}
                        for u in rows(con, """SELECT * FROM event_updates WHERE event_id = ? AND body != ?
                            ORDER BY created_at DESC, id DESC LIMIT 10""", e["id"], REMOVED_UPDATE)],
            **_rating_view(con, v, e, head), "volunteers": _volunteers_view(con, v, e, head), "teams": evteams.view(con, v, e, head),
            **santa.view(con, v, e, head),
            "chat": e["chat_link"] if e["chat_link"] and (head or _chat_ok(con, e, v.id)) else None, "chatLinked": bool(e["chat_id"]) if head else None,
            # no video, no query (most events): `id = NULL` matches nothing, yet it would still be asked on every sheet opened
            "wideVideo": video_shape(x) if e["wide_video_id"] and (x := one(con, "SELECT * FROM videos WHERE id = ?", e["wide_video_id"])) and (head or x["status"] == "ready") else None,
            # the editor sees its video while it is still being compressed (or why it failed)
            **({"video": video_shape(x)} if head and e["video_id"] and (x := one(con, "SELECT * FROM videos WHERE id = ?", e["video_id"])) else {})}


REMOVED_UPDATE = "  "  # the body CHECK requires two characters, and validated posts cannot be all whitespace


def next_update_id(con) -> int:
    floor = 0
    if not one(con, "SELECT 1 FROM meta WHERE key = 'seq:event_updates'"):
        # A deleted update from before the high-water mark can still have a queued notice.
        floor = one(con, """SELECT COALESCE(MAX(CAST(substr(ref, 5) AS INTEGER)), 0)
            FROM bot_outbox WHERE kind = 'event_update' AND ref LIKE 'upd:%'""")[0]
    return next_id(con, "event_updates", floor=floor)


def _doc_view(con, eid: int) -> dict | None:
    """types.ts EventDoc: the event's rules as its pages' pictures (organizing.put_doc); title None: the app says "Rules"."""
    r = one(con, "SELECT title, pages FROM event_docs WHERE event_id = ?", eid)
    return {"title": r["title"], "pages": [{"url": f"media/{p['path']}.webp", "thumb": f"media/{p['path']}.t.webp", "w": p["w"], "h": p["h"],
            "blur": "", "color": p["color"]} for p in json.loads(r["pages"])]} if r else None


# Staff work items (to admins, moderators): each may mute one for themselves (Admin -> My notifications); the value
# is the switch (both backup messages are one). Moderators get the last four only (the callers pick who).
STAFF_KINDS = {"club_application": "club_application", "club_path": "club_path", "backup_failed": "backup", "backup_ok": "backup",
               "chat_suggested": "chat_suggested", "tgc_queue": "tgc_queue", "fch_appeal": "fch_appeal", "fch_reply_queue": "fch_reply_queue",
               "event_reported": "event_reported", "santa_reported": "event_reported", "penpal_reported": "event_reported", "tgc_delete_failed": "tgc_queue"}


# the other domains', imported last: they import this one too, and each needs the other's names only
# when a function runs
from .cohosts import cohost_view, cohosts_of  # noqa: E402
from . import evteams, santa  # noqa: E402
from .crew import kind as crew_kind, view as crew_view  # noqa: E402
from .evextras import _album_view, _rating_view  # noqa: E402
from .held import lend  # noqa: E402
from .queues import video_shape  # noqa: E402
from .seats import _chat_ok, _volunteers_view, ics_sig  # noqa: E402
