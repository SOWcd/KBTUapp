"""Anonymous usage counters: what students open, what nobody opens, how long the app and each screen take to open, where
people drop out of the key flows, which errors they hit (by class only). One table of daily totals, (day, key, n), with
no person in it (no user id, Telegram id, hash, IP or session); that is what keeps it out of the privacy policy. The app
sends batches (web/src/lib/stats.ts). The owner reads the totals with `admin stats-usage`, the week's changes with
`admin stats-week` and the phones' layout numbers with `admin stats-layout`."""
from __future__ import annotations

import math
import re
import sqlite3
import time
from contextlib import suppress

from ..db import maybe
from . import core
from .core import one, rows

# no sheet.admin: with one moderator, its error count would say who hit it
# the one allowlist: anything else a client sends is ignored. web/src/lib/stats.ts has the same names (a test checks)
SCREENS = ("tab.afisha", "tab.forum", "tab.club", "tab.profile",
           "sheet.event", "sheet.club", "sheet.ticket", "sheet.person", "sheet.friends", "sheet.compose", "sheet.comments",
           "sheet.map", "sheet.week", "sheet.awards", "sheet.studio", "sheet.news", "sheet.feed", "sheet.assistant",
           "sheet.scanner", "sheet.doorpeople", "sheet.attendees", "sheet.manage", "sheet.editor", "sheet.team", "sheet.member", "sheet.joininbox",
           "sheet.pay", "sheet.people", "sheet.sponsors", "sheet.teams", "sheet.games")
# screens only a club's organizers open (the door, the guests, the editor, the team, join requests): a day's open time
# by platform could be one club head's, so they have no tti.* keys (their open counts, by class only, stay)
STAFF_SCREENS = ("sheet.scanner", "sheet.doorpeople", "sheet.attendees", "sheet.manage", "sheet.editor", "sheet.team",
                 "sheet.member", "sheet.joininbox")
# what shipped since Nov 20, each counted where it's used (the second row on): `stats-week` shows them as "new"
NEW_ACTIONS = ("do.coming", "do.heart", "do.comment", "do.research", "do.pymk", "do.pymkon", "do.share", "do.filter", "do.past",
               "do.calendar", "do.photo", "do.helpus", "do.anon", "do.chatlink", "do.kri")
# features that had no key until Dec 2, each counted where it's opened or used (Santa: a sign-up with a wish; rooms: "free now" on;
# friend: a request sent from a person's card or an invite link, Dec 8; Suggested's own is do.pymk)
FEATURES = ("do.spy", "do.library", "do.subjects", "do.reviews", "do.santa", "do.stories", "do.tournament", "do.crew", "do.cv", "do.rooms", "do.friend")
# Profile's judgement calls (Dec 10), so the next cut is by numbers: Suggested people by career (opened), the invite
# square (tapped), the term strip (tapped), the anthem (opened from the app's menu)
PROFILE = ("do.cvpeople", "do.invite", "do.term", "do.anthem")
# the semester recap: opened, seen to its last page, shared (Telegram's editor opened, a sheet accepted, a picture saved)
RECAP = ("do.recap", "do.recapend", "do.recapshare")
# the Forum's two roads to an answer (web screens/forum/Post.svelte `road`): answers sent from a post opened by the
# "Reply" button after my reaction, or by the empty field of a post nobody answered; no post and no person in it
FORUM_ROADS = ("forum.button", "forum.field")
# why I took my own post down, if I say it (web screens/forum/Post.svelte `remove`): never in the delete call itself, and
# kept under the first day of its four weeks: a day with one deleted post and one reason would tell whose it is
FORUM_DROPS = tuple(f"forum.drop.{r}" for r in ("unanswered", "changed", "recognised", "other"))
ACTIONS = ("do.signup", "do.follow", "do.forum", "do.casting", "do.qr", "do.donate", *NEW_ACTIONS, *FEATURES, *PROFILE, *RECAP)
SOURCES = ("from.none", "from.share", "from.event", "from.club", "from.friend", "from.qr", "from.other", "from.pick", "from.newcomer")  # a link's class, never its value
# the Afisha's personal hero (web/src/lib/hero.ts KINDS, the same names): its cards shown and tapped, by kind only
HERO_KINDS = ("ticket", "friends", "club", "news", "forum", "class", "next", "today", "week")
HERO = tuple(f"hero.{a}.{k}" for a in ("show", "tap") for k in HERO_KINDS)
# the Android tester's funnel: the sheet in the app (shown, tapped), then kbtu.sow.kz/android.html in the phone's
# browser (opened, each Google step's button, the "Item not found" retry); the page has no sign-in, so `page_hit`.
# Beside the chain: andr.later, the sheet closed without its button (the Google Play invite, since Dec 17);
# andr.again, the closed test's one second showing (until Dec 17); andr.row / andr.rowgo, Profile's lasting row drawn
# (once a launch) and tapped
# andr.ban / andr.bango / andr.banx, the Afisha's banner shown, tapped, closed for good
ANDROID_MORE = ("andr.later", "andr.again", "andr.row", "andr.rowgo", "andr.ban", "andr.bango", "andr.banx")
ANDROID_APP = ("andr.sheet", "andr.go", *ANDROID_MORE)
ANDROID_PAGE = ("page", "join", "optin", "play", "retry")
ANDROID = ("andr.sheet", "andr.go", *(f"andr.{k}" for k in ANDROID_PAGE))
PAGE_CAP = 5000  # a key's day ceiling for the signed-out page: far above real use, so a script can't run it up
PAGE_PER_IP = 20  # one address's hits on the page a minute (per worker): a campus NAT's real taps fit, a loop doesn't
# a newcomer's road to a confirmed student. The app counts what a guest sees (ROAD_APP); the signed-out entrance (shown, a
# sign-in finished on it) has no session, so page_hit (ENTRY); the server counts its own facts (ROAD_SERVER, bump): the
# Microsoft link asked for, Microsoft's yes, that yes taken by the app, the student's row made. Each is an attempt, not a
# person: no id, reason, link or error text is in a key
ROAD_APP = ("guest.useful", "verify.show", "verify.id_show", "verify.id_invalid", "intent.want", "intent.complete")
ENTRY = ("entry.show", "entry.collected", "entry.icon")  # icon: an iPhone's Safari got the Home Screen steps first
MC_SIGNIN = ("mc.signin.show", "mc.signin.tap")  # SMP's sign-in button: counts only
ROAD_SERVER = ("guest.first", "ms.start", "ms.finish", "ms.claim", "verify.complete")  # guest.first: from users, in week()
# the key flows, step by step (each step's key in order), then what ends one short: where people drop, counts only
FUNNELS = {
    # a free or paid event's Going. can: the opened sheet offered it (not over, closed, mine already...). can -> tap is no
    # strict conversion: the Afisha's own buttons, links and repeats raise it; a guest's tap counts only after the sign-in, which lowers it
    "signup": (("sheet.event", "signup.can", "signup.tap", "signup.done"), ("signup.fail",)),
    "paid": (("sheet.pay", "paid.file", "paid.sent"), ("paid.fail", "paid.bot")),    # the receipt, here or by the bot
    "post": (("post.open", "post.typed", "post.sent"), ("post.fail", "post.drop")),  # a new forum post
    "edit": (("edit.open", "edit.saved"), ("edit.fail",)),                           # my live post edited
    "join": (("sheet.club", "join.tap", "join.sent"), ("join.fail",)),               # applying to a club
    "android": (("andr.sheet", "andr.go", "andr.page", "andr.join", "andr.optin", "andr.play"), ("andr.retry",)),  # app, then page
    "entry": (ENTRY[:2], ENTRY[2:]),                                                            # the browser, the iPhone and Android apps
    "guest": (("guest.first", "guest.useful"), ()),                                  # new accounts; a guest's first event, club, map or person
    "verify": (("verify.show", "ms.start", "ms.finish", "ms.claim", "verify.id_show", "verify.complete"), ("verify.id_invalid",)),
    "intent": (("intent.want", "intent.complete"), ()),                              # what the guest tapped, taken up again after the sign-in
}
# the notifications ask at a moment that pays off (web data.svelte.ts askDm): Telegram's "allow messages" or the
# home-screen app's push, asked and accepted, by moment
REACH = tuple(f"reach.{c}.{a}.{m}" for c in ("tg", "web") for a in ("ask", "ok") for m in ("signup", "friend", "join", "post", "comment"))
NEWCOMER_SERVER = ("newcomer.sent",)  # delivery acknowledgments only; never accepted from client batches
STREAK = (*(f"streak.t{i}" for i in range(5)), "streak.tap")  # my flame drawn, by its tier (0..4), and tapped
# a frozen scroll found and let go (web lib/unstick.ts): a dead swipe, one within a minute of coming back to the app, a
# window left panned, a closed layer still over the page
LOCKS = ("lock.swipe", "lock.back", "lock.page", "lock.overlay")
# an uncaught error's class, never its message ("fetch": a request with no answer, a TypeError that is no bug)
JS_KINDS = ("type", "ref", "range", "syntax", "chunk", "fetch", "other")
JS_SHAPES = ("ext", "notfn", "iter", "undef", "other")  # a TypeError's shape (web stats.ts shapeOf), never its message
JS_OTHER = ("abort", "notallowed", "dom", "error", "value")  # an 'other' error's class (web stats.ts otherOf)
# where a crash was thrown (web stats.ts AT): jsat.<chunk's hashed file name>.<line>.<column>, a code location, no person.
# Not in KEYS (the build names its files), so bounded here: a few a batch, a ceiling of new ones a day
JSAT = re.compile(r"jsat\.[\w-]{1,60}\.\d{1,5}\.\d{1,7}", re.ASCII)
JSAT_IN_BATCH, JSAT_DAY = 3, 300
EXPECTED = ("consent", "expired")  # forbidden's two reasons that are no failure (the consent asked, initData expired)
API_KINDS = ("network", "away", "server", "unauthorized", "need_student", "forbidden", "not_found", "full", "closed", "conflict",
             "guest_list", "rate_limited", "bad_input", "unavailable", *EXPECTED)  # a failed call: no answer, a 5xx, or the server's code
# Telegram's three, then outside it: an iPhone's Safari tab, its home-screen app, anything else (web stats.ts platform)
PLATFORMS = ("ios", "android", "desktop", "web_ios_safari", "web_ios_standalone", "web_other")
# a screen's open time keeps one 'web': a day's tti on a platform of a few people would say what one of them opened
TTI_PLATFORMS = ("ios", "android", "desktop", "web")
BUCKETS = ("≤1", "≤2", "≤3", "≤5", "≤8", "8+")  # seconds from navigation start to the first useful paint
TTI = ("≤100ms", "≤250ms", "≤500ms", "≤1s", "≤2s", "2s+")  # a tab's or a sheet's tap to its first frame
SESSIONS = ("≤30s", "≤1m", "≤3m", "≤5m", "≤10m", "≤20m", "20m+")  # one visit's visible time, ended by 30 s or more hidden
DAY_TIMES = ("≤1m", "≤5m", "≤10m", "≤20m", "≤40m", "≤60m", "60m+")  # one device's visible time over a calendar day
# the phone's layout, once a launch (web stats.ts layout()): Telegram's safe-area insets, env(safe-area-inset-bottom),
# the window's height over Telegram's stable one, the tab bar's gap to the window bottom; by platform and Telegram's
# major version ('x': another or none), each value by its bucket only, so no exact size can name a device
LAY = ("0", "1-8", "9-16", "17-24", "25-32", "33-48", "49-64", "65+")  # px
LAY_VALUES = {"safe_b": "tg safeAreaInset.bottom", "safe_t": "tg safeAreaInset.top", "content_b": "tg contentSafeAreaInset.bottom",
              "content_t": "tg contentSafeAreaInset.top", "env_b": "env(safe-area-inset-bottom)",
              "stable": "innerHeight - viewportStableHeight", "gap": "nav bottom gap (10 by design)",
              # the window at the first useful frame, then a frame after its first resize (_r)
              "scr": "screen.height - innerHeight", "vv": "innerHeight - visualViewport.height", "app_b": "innerHeight - #app bottom",
              "scr_r": "screen.height - innerHeight, resized", "vv_r": "innerHeight - visualViewport.height, resized",
              "app_b_r": "innerHeight - #app bottom, resized"}
TG_MAJORS = ("6", "7", "8", "9", "10", "11", "12", "x")
# full: Telegram's fullscreen; bt: outside Telegram, the status bar meta black-translucent at launch (index.html)
LAY_KEYS = (*(f"lay.{p}.{v}.{m}.{b}" for p in PLATFORMS for v in TG_MAJORS for m in LAY_VALUES for b in range(len(LAY))),
            *(f"lay.{p}.{v}.{f}.{b}" for p in PLATFORMS for v in TG_MAJORS for f in ("full", "bt") for b in (0, 1)),
            # One result per observed iPhone home-screen launch; no coordinates, screen, theme or identity.
            "lay.web_ios_standalone.x.shift.0", "lay.web_ios_standalone.x.shift.1")
USES = (*SCREENS, *ACTIONS)  # uniq.<key>: at most once a day per device (a flag kept on the device), for "N% of those active used it"
FLOW_KEYS = tuple(k for steps, ends in FUNNELS.values() for k in (*steps, *ends))
KEYS = frozenset((*SCREENS, *ACTIONS, *FORUM_ROADS, *FORUM_DROPS, *SOURCES, *HERO, *ANDROID_APP, *STREAK, *REACH, *LOCKS, *MC_SIGNIN,
                  *(k for k in FLOW_KEYS if not k.startswith("andr.") and k not in (*ENTRY, *ROAD_SERVER)),  # never from the app: page_hit's and the server's own
                  *(f"err.{s}" for s in SCREENS), *(f"uniq.{k}" for k in USES),
                  *(f"js.{s}.{k}" for s in SCREENS for k in JS_KINDS), *(f"jst.{s}.{k}" for s in SCREENS for k in JS_SHAPES),
                  *(f"jso.{s}.{k}" for s in SCREENS for k in JS_OTHER),
                  *(f"api.{s}.{k}" for s in SCREENS for k in API_KINDS),
                  *(f"tti.{s}.{p}.{b}" for s in SCREENS if s not in STAFF_SCREENS for p in TTI_PLATFORMS for b in range(len(TTI))),
                  *(f"open.{p}.{b}" for p in PLATFORMS for b in range(len(BUCKETS))),
                  *(f"sess.{b}" for b in range(len(SESSIONS))), *(f"time.{b}" for b in range(len(DAY_TIMES))), *LAY_KEYS))
ONE_A_BATCH = ("open.", "uniq.", "sess.", "time.", "lay.")  # samples, not taps
# which call failed (web api/client.ts routeOf): call.<METHOD> <path with each id as N>.<kind>, so api.tab.afisha.forbidden
# names its route. Only these, every student's own (the start's loads, an event, a club, a person, signing up, applying):
# a staff or moderator route's failure would say who, and a path with a token never leaves the phone
# (web/src/lib/stats.ts CALLS, the same list; a test checks)
CALLS = ("GET /me", "GET /events", "GET /events/past", "GET /events/N", "POST /events/N/registration", "GET /orgs", "GET /orgs/N",
         "GET /orgs/N/events", "GET /orgs/N/members", "GET /orgs/N/team",
         "POST /orgs/N/join-requests", "GET /me/schedule", "GET /posts", "GET /castings", "GET /users/N", "GET /friends",
         "GET /gallery", "GET /credits", "GET /chats", "GET /donate", "GET /sponsors", "GET /library", "GET /appeals", "GET /ask",
         "GET /chess", "GET /chess/challenges", "GET /chess/games/N", "GET /rooms/N", "GET /awards/ranking", "GET /streaks/board",
         "GET /research")
CALL_KEYS = frozenset(f"call.{r}.{k}" for r in CALLS for k in API_KINDS if k not in EXPECTED)

KEEP_DAYS = 180
WINDOW = 30  # what `visits` keeps
MAX_IN_BATCH = 30   # of one key in one batch
KEY_DAY_CAP = 30    # of one key from one person in a day: batch after batch can't fake a rare key or a funnel's rate
BATCH_COST, DAY_BUDGET = 5, 1500  # one person's whole day: far above a real one, so one client can't skew the totals much
# ponytail: per worker and in memory only (user id -> counts spent today, never stored), so the ceiling is the budget
# times WEB_CONCURRENCY; a shared table would put a person into this feature's data, the one thing it must not have
_spent: dict[int, int] = {}
_spent_day = 0
# ponytail: same ceiling (per worker, in memory): who already counted a uniq.* key today; a repeat is dropped, so one client can't inflate uniques
_uniq: set[tuple[int, str]] = set()
# ponytail: same ceiling: how much of each key each person counted today (KEY_DAY_CAP); a uniq.* key is in _uniq instead
_used: dict[tuple[int, str], int] = {}
# ponytail: per worker, in memory: the signed-out page's counts today (PAGE_CAP checked before the database's write
# lock is taken) and each address's hits this minute; nothing is kept past the day or the minute
_page: dict[str, int] = {}
_page_day = 0
_ips: dict[str, int] = {}
_ips_minute = 0
# ponytail: per worker, in memory: the jsat.* keys taken today (JSAT_DAY), so junk locations can't grow the table
_jsat: set[str] = set()


def _today() -> int:
    return core.day_of(core.now())


def add(con, uid: int, body: dict) -> None:
    """One batch {key: count}: allowlisted, clamped, added in one short transaction, skipped when the budget ran out or the
    database is busy (a lost count is fine)."""
    global _spent, _spent_day
    day = _today()
    if day != _spent_day:
        _spent, _spent_day = {}, day
        _uniq.clear()
        _used.clear()
        _jsat.clear()
    at = [k for k in body if isinstance(k, str) and JSAT.fullmatch(k) and (k in _jsat or len(_jsat) < JSAT_DAY)][:JSAT_IN_BATCH]
    _jsat.update(at)
    counts = {k: min(n, 1 if k.startswith(ONE_A_BATCH) else MAX_IN_BATCH, KEY_DAY_CAP - _used.get((uid, k), 0))
              for k, n in body.items() if (k in KEYS or k in CALL_KEYS or k in at) and type(n) is int and n > 0 and (uid, k) not in _uniq}
    counts = {k: n for k, n in counts.items() if n > 0}
    cost = sum(counts.values()) + BATCH_COST
    if not counts or _spent.get(uid, 0) + cost > DAY_BUDGET:
        return
    _spent[uid] = _spent.get(uid, 0) + cost
    _uniq.update((uid, k) for k in counts if k.startswith("uniq."))
    for k, n in counts.items():
        if not k.startswith("uniq."):
            _used[uid, k] = _used.get((uid, k), 0) + n
    maybe(con, con.executemany, """INSERT INTO usage_days (day, key, n) VALUES (?, ?, ?)
        ON CONFLICT (day, key) DO UPDATE SET n = n + excluded.n""", [(day - day % 28 if k in FORUM_DROPS else day, k, n) for k, n in counts.items()])


def page_hit(con, key: str, ip: str = "") -> None:
    """One tap on android.html or a step of the entrance, signed out: one of ANDROID_PAGE or ENTRY, +1, never past PAGE_CAP a day; anything else is ignored.
    A key at its cap, or an address past PAGE_PER_IP this minute, returns before the database (a loop takes no write lock)."""
    global _page, _page_day, _ips, _ips_minute
    if key not in ANDROID_PAGE and key not in ENTRY:
        return
    t = core.now()
    day, minute = core.day_of(t), t // 60
    if day != _page_day:
        _page, _page_day = {}, day
    if minute != _ips_minute:
        _ips, _ips_minute = {}, minute
    if _page.get(key, 0) >= PAGE_CAP or _ips.get(ip, 0) >= PAGE_PER_IP:
        return
    _ips[ip] = _ips.get(ip, 0) + 1
    _page[key] = _page.get(key, 0) + 1
    maybe(con, con.execute, """INSERT INTO usage_days (day, key, n) VALUES (?, ?, 1)
        ON CONFLICT (day, key) DO UPDATE SET n = n + 1 WHERE n < ?""", (day, key if key in ENTRY else f"andr.{key}", PAGE_CAP))


def bump(con, key: str, cap: int | None = None) -> bool:
    """One of the server's own counts (grp.look, grp.draft: groupfind.py), +1 today; False: the day is at its cap."""
    return con.execute("""INSERT INTO usage_days (day, key, n) VALUES (?, ?, 1)
        ON CONFLICT (day, key) DO UPDATE SET n = n + 1 WHERE ? IS NULL OR n < ?""", (_today(), key, cap, cap)).rowcount > 0


def road(con, key: str, uid: int) -> None:
    """A step of ms.*, for someone who isn't a student yet (one confirming again is not a newcomer), PAGE_CAP a day at most."""
    if not one(con, "SELECT 1 FROM students WHERE user_id = ?", uid):
        bump(con, key, PAGE_CAP)


def mark(con, fn, *args) -> None:
    """A count in its own short transaction, never in the way: a busy database loses the count, not the request."""
    with suppress(sqlite3.Error):
        maybe(con, fn, con, *args)


def kri_unavailable(con, reason: str) -> None:
    """Count a KRI 503 by its server-assigned cause, with no request or student data."""
    mark(con, bump, f"kri.unavailable.{reason}")


def newcomers(con, lo: int, hi: int) -> tuple[int, int]:
    """Accounts made on days lo..hi-1, and how many of them were confirmed students within seven days. Totals only."""
    new, done = one(con, """SELECT COUNT(*), COALESCE(SUM(EXISTS (SELECT 1 FROM students s WHERE s.user_id = u.id
            AND s.student_id NOT LIKE 'staff%' AND s.verified_at < u.created_at + 7 * 86400)), 0)
        FROM users u WHERE u.tg_id > 0 AND u.created_at >= ? AND u.created_at < ?""", core.day_start(lo * 86400), core.day_start(hi * 86400))
    return new, done


def forget(con) -> None:
    con.execute("DELETE FROM usage_days WHERE day < ?", (_today() - KEEP_DAYS,))


def _percentile(bars: list[int], share: float, labels: tuple = BUCKETS) -> str:
    """The bucket holding that share of the samples, by its upper edge: a histogram doesn't know more."""
    need, seen = sum(bars) * share, 0
    for label, n in zip(labels, bars):
        seen += n
        if seen >= need:
            return label
    return labels[-1]


def _pct(part: int, whole: int) -> str:
    return f"{round(100 * part / whole)}%"


def _active(con, lo: int, hi: int) -> int:
    return one(con, "SELECT COUNT(DISTINCT user_id) FROM visits WHERE day >= ? AND day < ?", lo, hi)[0]


def _retention(con, upto: int) -> dict:
    """From what the privacy policy already allows, read only: `visits` (the days someone opened the app, kept 30 days,
    for statistics the creator alone sees) and users.created_at. Only totals leave this function."""
    lo = upto - WINDOW
    active = lambda days: _active(con, upto - days, upto)  # noqa: E731
    back = []
    for n in (1, 7, 30):  # of those who joined on a day whose n-th day after it is inside the window: came back on that day
        new, came = one(con, """SELECT COUNT(*), COALESCE(SUM(EXISTS (SELECT 1 FROM visits v WHERE v.user_id = u.id AND v.day = (u.created_at + 18000) / 86400 + ?)), 0)
            FROM users u WHERE u.tg_id > 0 AND u.created_at >= ? AND u.created_at < ?""", n, (lo - n) * 86400 - 18000, (upto - n) * 86400 - 18000)
        back.append(f"D{n}: {_pct(came, new)} ({came}/{new})" if new else f"D{n}: —")
    per_person = [r[0] for r in rows(con, "SELECT COUNT(*) FROM visits WHERE day >= ? AND day < ? GROUP BY user_id", lo, upto)]
    bands = (("1", 1, 1), ("2-3", 2, 3), ("4-7", 4, 7), ("8-15", 8, 15), ("16+", 16, 99))
    spread = [f"{name}: {_pct(sum(a <= n <= b for n in per_person), len(per_person))}" for name, a, b in bands] if per_person else []
    return {"dau": active(1), "wau": active(7), "mau": active(WINDOW), "retention": "\n".join(back), "spread": "\n".join(spread) or "—"}


def fields(con, days: int, upto: int | None = None) -> dict:
    """The template's fields (texts: usage_week) for `days` days before day `upto`; none given: up to and including today."""
    upto = _today() + 1 if upto is None else upto
    got = {r[0]: r[1] for r in rows(con, "SELECT key, SUM(n) FROM usage_days WHERE day >= ? AND day < ? GROUP BY key", upto - days, upto)}
    lines = lambda ks, cut=0: "\n".join(f"{k[cut:]} {got.get(k, 0)}" for k in ks) or "—"  # noqa: E731
    most = sorted(SCREENS, key=lambda k: (-got.get(k, 0), k))
    opens = []
    for p in PLATFORMS:
        bars = [got.get(f"open.{p}.{b}", 0) for b in range(len(BUCKETS))]
        if sum(bars):
            opens.append(f"{p}: {_percentile(bars, .5)} / {_percentile(bars, .75)} ({sum(bars)})")
    def spread(prefix: str, labels: tuple) -> str:
        bars = [got.get(f"{prefix}.{b}", 0) for b in range(len(labels))]
        if not sum(bars):
            return "—"
        return " · ".join(f"{a} {n}" for a, n in zip(labels, bars)) + f"\np50 {_percentile(bars, .5, labels)}, p75 {_percentile(bars, .75, labels)}"
    # uniq.* is per device and day, `visits` per person and day: the share of those active on the days of the window
    seen = upto - min(days, WINDOW)
    active_days = one(con, "SELECT COUNT(*) FROM visits WHERE day >= ? AND day < ?", seen, upto)[0]
    totals = got if days <= WINDOW else dict(rows(con, """SELECT key, SUM(n) FROM usage_days
        WHERE day >= ? AND day < ? AND key GLOB 'uniq.*' GROUP BY key""", seen, upto))
    used = {k: totals.get(f"uniq.{k}", 0) for k in USES}
    uses = "\n".join(f"{k} {_pct(used[k], active_days)}" for k in sorted(USES, key=lambda k: -used[k])) if active_days else "—"
    errors = sorted((f"err.{s}" for s in SCREENS if got.get(f"err.{s}")), key=lambda k: -got[k])
    kri = [k for k in got if k.startswith("kri.unavailable.") and got[k]]
    return {**_retention(con, upto), "sessions": spread("sess", SESSIONS), "day_times": spread("time", DAY_TIMES), "uses": uses,
            "days": days, "active": _active(con, upto - days, upto),
            "top": lines(most[:10]), "bottom": lines(most[:-11:-1]), "actions": lines(ACTIONS, 3),
            "sources": lines(sorted(SOURCES, key=lambda k: -got.get(k, 0)), 5),
            "errors": "\n".join(f"{k.removeprefix('err.')} {got[k]}" for k in errors + sorted(kri)) or "—",
            "hero": "\n".join(f"{k} {got.get(f'hero.tap.{k}', 0)}/{got.get(f'hero.show.{k}', 0)}" for k in HERO_KINDS),
            "android": " → ".join(f"{k[5:]} {got.get(k, 0)}" for k in ANDROID) + "".join(f" · {k[5:]} {got.get(k, 0)}" for k in ANDROID_MORE),
            "opens": "\n".join(opens) or "—"}


def layout(con, days: int) -> str:
    """`admin stats-layout`: per platform and Telegram version, how many launches were fullscreen, then each layout
    value's spread over the buckets (px), for `days` days up to and including today."""
    upto = _today() + 1
    got = {r[0]: r[1] for r in rows(con, """SELECT key, SUM(n) FROM usage_days WHERE day >= ? AND day < ?
        AND key GLOB 'lay.*' GROUP BY key""", upto - days, upto)}
    out = []
    for p in PLATFORMS:
        for v in TG_MAJORS:
            full, rest = got.get(f"lay.{p}.{v}.full.1", 0), got.get(f"lay.{p}.{v}.full.0", 0)
            bt, nbt = got.get(f"lay.{p}.{v}.bt.1", 0), got.get(f"lay.{p}.{v}.bt.0", 0)
            lines = [f"  status bar black-translucent {bt}/{bt + nbt}"] if bt or nbt else []
            shifted, steady = got.get(f"lay.{p}.{v}.shift.1", 0), got.get(f"lay.{p}.{v}.shift.0", 0)
            if shifted or steady:
                lines.append(f"  launch root shifted {shifted}/{shifted + steady}")
            for m, name in LAY_VALUES.items():
                bars = [(label, got.get(f"lay.{p}.{v}.{m}.{b}", 0)) for b, label in enumerate(LAY)]
                if any(n for _, n in bars):
                    lines.append(f"  {name}: " + " · ".join(f"{label} {n}" for label, n in bars if n))
            if lines or full or rest:
                out += [f"{p} tg {v}: fullscreen {full}/{full + rest}", *lines]
    return "\n".join(out) or "—"


# ---- the weekly digest (`admin stats-week`): the last 7 whole days against the 7 before ----
FLOW_MARK = {"signup": "🎟", "paid": "💳", "post": "✍️", "edit": "✏️", "join": "🤝", "android": "🤖",
             "entry": "🚪", "guest": "👀", "verify": "🎓", "intent": "🎯"}
TAPS = tuple(dict.fromkeys((*SCREENS, *ACTIONS, *SOURCES, *HERO, *FLOW_KEYS, *STREAK, *REACH, *NEWCOMER_SERVER)))  # compared week on week
MOVED_FLOOR = 10  # a key under this in both weeks is noise, not a change


def _sums(con, lo: int, hi: int) -> dict:
    return {r[0]: r[1] for r in rows(con, "SELECT key, SUM(n) FROM usage_days WHERE day >= ? AND day < ? GROUP BY key", lo, hi)}


def _vs(a: int, b: int) -> str:
    return "=" if a == b else "new" if not b else f"{'+' if a > b else '−'}{round(abs(a - b) * 100 / b)}%"


def _rates(got: dict, steps: tuple) -> list:
    """Each step's share of the step before it (None: nobody reached the one before)."""
    return [got.get(b, 0) / got[a] if got.get(a) else None for a, b in zip(steps, steps[1:])]


def week(con, upto: int | None = None) -> str:
    """Short, emoji-led lines for the owner: what moved most, each funnel's biggest drop, the slowest screens, the
    errors, and how much the newest features are used. `upto`: the day after the week (default today, so whole days)."""
    upto = _today() if upto is None else upto
    now, was = _sums(con, upto - 7, upto), _sums(con, upto - 14, upto - 7)
    cohort, confirmed = newcomers(con, upto - 14, upto - 7)  # the week before: everyone in it has had their seven days
    now["guest.first"], was["guest.first"] = newcomers(con, upto - 7, upto)[0], cohort
    date = lambda d: time.strftime("%d %b", time.gmtime(d * 86400))  # noqa: E731  (an Almaty day number's date)
    active, before = _active(con, upto - 7, upto), _active(con, upto - 14, upto - 7)
    out = [f"📊 {date(upto - 7)} – {date(upto - 1)}: {active} active ({_vs(active, before)})"]

    if now.get("grp.look"):
        out.append(f"📣 Announcements in groups: {now['grp.look']} looked at, {now.get('grp.draft', 0)} found")

    if now.get("sync.add") or now.get("sync.drop"):
        out.append(f"🔗 Clubs' groups: {now.get('sync.add', 0)} members joined, {now.get('sync.drop', 0)} left")

    moved = [k for k in TAPS if max(now.get(k, 0), was.get(k, 0)) >= MOVED_FLOOR]
    moved.sort(key=lambda k: -abs(math.log((now.get(k, 0) + 5) / (was.get(k, 0) + 5))))
    out.append("📈 Moved most")
    out += [f"  {'▲' if now.get(k, 0) >= was.get(k, 0) else '▼'} {k} {now.get(k, 0)} ({_vs(now.get(k, 0), was.get(k, 0))})" for k in moved[:6]] or ["  —"]

    out.append("🪜 Funnels (step's share of the one before; 🔻 the biggest drop, pts vs the week before)")
    short = lambda k: k.split(".", 1)[1]  # noqa: E731
    for name, (steps, ends) in FUNNELS.items():
        if not any(now.get(k) for k in steps):
            out.append(f"  {FLOW_MARK[name]} {name}: —")
            continue
        rate, old = _rates(now, steps), _rates(was, steps)
        chain = f"{short(steps[0])} {now.get(steps[0], 0)}" + "".join(
            f" → {short(s)} {now.get(s, 0)}" + (f" ({round(100 * r)}%)" if r is not None else "") for s, r in zip(steps[1:], rate))
        tail = "".join(f" · {short(k)} {now[k]}" for k in ends if now.get(k))
        seen = [(r, i) for i, r in enumerate(rate) if r is not None]
        if seen:
            r, i = min(seen)
            pts = f", {'+' if r >= old[i] else '−'}{round(abs(r - old[i]) * 100)} pts" if old[i] is not None else ""
            tail += f" · 🔻{short(steps[i])}→{short(steps[i + 1])} {round(100 * r)}%{pts}"
        out.append(f"  {FLOW_MARK[name]} {name}: {chain}{tail}")
    if cohort:
        out.append(f"  🌱 newcomers of the week before: {cohort}, confirmed within 7 days {confirmed} ({_pct(confirmed, cohort)})")
    out.append("  🔥 streak: " + " · ".join(f"{short(k)} {now.get(k, 0)}" for k in STREAK))
    if any(k in now for k in LOCKS):
        out.append("  🔒 frozen scroll: " + " · ".join(f"{short(k)} {now.get(k, 0)}" for k in LOCKS))

    drops = {k: n for k, n in _sums(con, 0, upto).items() if k in FORUM_DROPS}  # all that is kept: 180 days
    if sum(drops.values()) >= MOVED_FLOOR:
        out.append("  🗑 why posts were deleted, half a year: " + " · ".join(f"{k.rpartition('.')[2]} {drops.get(k, 0)}" for k in FORUM_DROPS))

    slow = []
    for s in SCREENS:
        for p in TTI_PLATFORMS:
            bars = [now.get(f"tti.{s}.{p}.{b}", 0) for b in range(len(TTI))]
            if sum(bars) >= 5:  # fewer samples say nothing
                old = [was.get(f"tti.{s}.{p}.{b}", 0) for b in range(len(TTI))]
                p75 = _percentile(bars, .75, TTI)
                slow.append((-TTI.index(p75), -sum(bars), s, p, p75, _percentile(old, .75, TTI) if sum(old) >= 5 else None))
    out.append("🐢 Slowest (p75, tap → first frame)")
    out += [f"  {s} {p} {p75} ({-n}{f', was {o}' if o and o != p75 else ''})" for _, n, s, p, p75, o in sorted(slow)[:6]] or ["  —"]

    fine = (*(f".{k}" for k in EXPECTED), ".fetch", ".away")  # backgrounded fetches are counted separately, never as outages
    errs = sorted((k for k in now if k.startswith(("js.", "api.", "err.")) and not k.endswith(fine)), key=lambda k: -now[k])
    out.append("💥 Errors (js: a crash, api: a failed call, err: the error toast)")
    out += [f"  {k} {now[k]} ({_vs(now[k], was.get(k, 0))})" for k in errs[:6]] or ["  —"]
    calls = sorted((k for k in now if k.startswith("call.") and not k.endswith(fine)), key=lambda k: -now[k])[:6]
    if calls:
        out.append("  calls: " + " · ".join(f"{k[5:].rpartition('.')[0]} {k.rpartition('.')[2]} {now[k]}" for k in calls))
    shapes = sorted((k for k in now if k.startswith("jst.")), key=lambda k: -now[k])[:6]
    if shapes:
        out.append("  type errors: " + " · ".join(f"{k[4:]} {now[k]}" for k in shapes))
    others = sorted((k for k in now if k.startswith("jso.")), key=lambda k: -now[k])[:6]
    if others:
        out.append("  other errors: " + " · ".join(f"{k[4:]} {now[k]}" for k in others))
    where = sorted((k for k in now if k.startswith("jsat.")), key=lambda k: -now[k])[:6]
    if where:
        out.append("  thrown at: " + " · ".join(f"{k[5:]} {now[k]}" for k in where))
    lost = sum(n for k, n in now.items() if k.startswith("js.") and k.endswith(".fetch"))
    if lost:
        out.append(f"  no answer outside api calls: {lost}")
    held = {e: sum(n for k, n in now.items() if k.startswith("api.") and k.endswith(f".{e}")) for e in EXPECTED}
    if any(held.values()):
        out.append(f"  not errors: consent asked {held['consent']} · sign-in expired {held['expired']}")

    out.append("🆕 Since Nov 20: " + " · ".join(f"{k[3:]} {now.get(k, 0)}" for k in sorted(NEW_ACTIONS, key=lambda k: -now.get(k, 0))))
    return "\n".join(out)
