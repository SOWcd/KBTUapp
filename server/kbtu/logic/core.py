"""The ground every rule stands on: the caller, errors, the clock, queries, rights; and the shapes the app gets (web/src/lib/api/types.ts)."""
from __future__ import annotations

import calendar
import json
import logging
import re
import sqlite3
import threading
import time
from contextvars import ContextVar
from dataclasses import dataclass, field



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


SEASON_MONTHS = (2, 8)  # a season starts in February and in August
# typed in by the student: a name in any alphabet (hyphen, apostrophe, space), and a student ID like 24B031234 or a
# master's 26MD1234 (year, a degree letter and 5-7 digits, or two letters and 4-7: the registrar's masters); ASCII digits only
NAME = re.compile(r"[^\W\d_](?:[^\W\d_]|[-' ]){0,39}")
_LAT = "A-Za-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f"  # Latin letters, accented too (U+00D7 and U+00F7 are signs)
LATIN_NAME = re.compile(f"[{_LAT}](?:[{_LAT}]|[-' ]){{0,39}}")  # the Latin name columns (My data)
STUDENT_ID = re.compile(r"\d{2}(?:[A-Z]\d{5,7}|[A-Z]{2}\d{4,7})", re.ASCII)  # a fullwidth digit would clone a real ID


class ApiError(Exception):
    STATUS = {"unauthorized": 401, "need_student": 401, "forbidden": 403, "not_found": 404, "full": 409, "closed": 409,
              "spring_not_started": 409, "conflict": 409, "guest_list": 403, "rate_limited": 429, "bad_input": 400, "unavailable": 503}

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


# the request's caller (app.conn makes it, app.viewer fills it): {"student": bool}; None outside a request (the bot, jobs).
# ponytail: a request-wide holder, not a Viewer passed to person_ref's 60-odd callers; pass it if one ever needs another rule
CALLER: ContextVar[dict | None] = ContextVar("caller", default=None)


def in_ios() -> bool:
    """The request comes from the iPhone app: App Store rules that hold there alone (a guest's deletion)."""
    return bool((CALLER.get() or {}).get("ios"))


# SQL: AND the author ({u}) isn't someone I blocked; one value: my id. Signed words only, never an anonymous
# row: one that vanished once its author was blocked would tell whose it is
NOT_BLOCKED = "NOT EXISTS (SELECT 1 FROM blocks b WHERE b.user_id = ? AND b.blocked_id = {u})"


# KBTU may configure an intake date when its account issuance dates reliably distinguish first years.
MS_AGE_CUTOFF: str | None = None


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


# Staff work items (to admins, moderators): each may mute one for themselves (Admin -> My notifications); the value
# is the switch (both backup messages are one). Moderators get the last four only (the callers pick who).
STAFF_KINDS = {"club_application": "club_application", "club_path": "club_path", "backup_failed": "backup", "backup_ok": "backup",
               "chat_suggested": "chat_suggested", "tgc_queue": "tgc_queue", "fch_appeal": "fch_appeal", "fch_reply_queue": "fch_reply_queue",
               "event_reported": "event_reported", "santa_reported": "event_reported", "penpal_reported": "event_reported", "tgc_delete_failed": "tgc_queue"}


# split out by topic (the same names, reached here as before); imported last: each imports this one
from .core_links import meet_link, online_url, share_card, share_hold, share_other, ONLINE_MAX, _HOST  # noqa: E402,F401
from .core_people import GONE, _door_ref, _free_seat, academic_year, avatar_of, birthday_today  # noqa: E402,F401
from .core_people import clean_bio, clean_nick, course_day, course_of, door_at, door_shut, end_of  # noqa: E402,F401
from .core_people import first_year_free, friend_ids, name_i18n, person_ref, short_name, shown_name  # noqa: E402,F401
from .core_people import taken  # noqa: E402,F401
from .core_cards import UPLOAD_LIMIT, UPLOAD_WINDOW, _event_cover, add_photo, card, cards, full  # noqa: E402,F401
from .core_cards import media_shape, photo, upload_attempt, rate_attempt, REMOVED_UPDATE  # noqa: E402,F401
from .core_cards import export_attempt, next_update_id, forum_report_attempt  # noqa: E402,F401
# the other domains' (core_cards reads them through this module), imported last: they import this one too, and
# each needs the other's names only when a function runs
from .cohosts import cohost_view, cohosts_of  # noqa: E402,F401
from . import evteams, santa  # noqa: E402,F401
from .crew import kind as crew_kind, view as crew_view  # noqa: E402,F401
from .evextras import _album_view, _rating_view  # noqa: E402,F401
from .queues import video_shape  # noqa: E402,F401
from .seats import _chat_ok, _volunteers_view, ics_sig  # noqa: E402,F401
from .held import lend  # noqa: E402,F401
