"""Load test: a big seeded database, the real server under uvicorn, many students opening the app at once.

    cd server && .venv/bin/python tools/loadtest.py [--students 5000] [--users 300] [--seconds 30] [--workers 1]

Seeds a fresh database in a temp directory (5000 students, 80 clubs, 400 events, ~30k registrations, ~20k
friendships, 75k classes, posts, comments, reads), starts `uvicorn kbtu.app:create --factory` on it with the postman
off, then runs `--users` students in parallel for `--seconds`: each one opens the app (the same calls as the web app's
start: me, events, orgs, schedule, posts, friends, my card, tickets), opens events and a club, and sometimes signs up,
leaves, comments, reacts or marks posts read. Prints requests per second and p50/p95/p99 per route. Nothing leaves
this machine: the Telegram initData is signed with a made-up bot token.

    --surge N --minutes 5 --workers 8 --output /results
                one cold opening per distinct returning student, then live polling through the arrival window
                plus at least 30 seconds. Run via .github/workflows/load.yml, never on the production host.
                Uses the production Docker image in a network-isolated container; no remote target option.
                Hashed /assets/ files come from the origin once each (production: Cloudflare caches them, immutable);
                the generator runs on a core of its own; three lone phones first measure server CPU per request.

    --rush N    instead: N students tap "Going" on one new event with N/3 seats at the same moment; then the database
                must hold exactly N/3 tickets and the rest on the waitlist, in the order they came, nobody twice."""
from __future__ import annotations

import argparse
import asyncio
import base64
import contextlib
import csv
import json
import math
import os
import random
import re
import shutil
import statistics
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import urlsplit

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from kbtu import auth, db, logic  # noqa: E402

BOT = "1:" + "loadtest" * 5
SERVER = Path(__file__).resolve().parents[1]
SCHOOLS = ["SITE", "BS", "ISE", "SAM", "SMSGT", "KMA", "SEOGI", "SCE"]


def seed(path: str, students: int, rnd: random.Random, *, surge: bool = False) -> tuple[list[int], list[int], list[int], list[int]]:
    """(user ids, upcoming event ids, org ids, post ids)."""
    db.init(path)
    con = db.connect(path)
    now, day = int(time.time()), 86400
    con.execute("BEGIN")
    users = list(range(1, students + 1))
    con.executemany("""INSERT INTO users (id, tg_id, tg_username, tg_first_name, tg_last_name, lang, can_dm, created_at, seen_at, qr_code, card_no)
        VALUES (?, ?, ?, ?, ?, 'ru', 1, ?, ?, ?, ?)""",
                    [(u, 10_000_000 + u, f"user{u}", f"Name{u}", f"Surname{u}", now - 30 * day, now, f"QR{u:08d}", u) for u in users])
    con.executemany("""INSERT INTO students (user_id, student_id, first_name, last_name, email, course, school, consent_version, consent_at, verified_at, synced_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, '2026-10-v1', ?, ?, ?)""",
                    [(u, f"24B{100000 + u}", f"Name{u}", f"Surname{u}", f"u{u}@kbtu.kz", rnd.randint(1, 4), rnd.choice(SCHOOLS), now, now, now) for u in users])
    classes = [(u, wd, f"{h:02d}:00", f"{h:02d}:50", f"Subject {rnd.randint(1, 300)}", f"CSCI{rnd.randint(1000, 4999)}", "lecture", str(rnd.randint(100, 500)), "Teacher", term)
               for u in users for term in [logic.account.my_term(con, u)] for wd in range(1, 6) for h in rnd.sample(range(8, 19), 3)]
    con.executemany("INSERT INTO schedule_classes (user_id, weekday, begins, ends, subject, code, kind, room, teacher, term) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", classes)
    orgs = list(range(1, 81))
    con.executemany("INSERT INTO orgs (id, slug, kind, name, short, description, emoji, official, created_at) VALUES (?, ?, 'club', ?, ?, ?, 'laptop_3d', ?, ?)",
                    [(o, f"club{o}", f"Club {o}", "C", "A club for load testing. " * 5, int(o % 3 == 0), now - 60 * day) for o in orgs])
    members, seen = [], set()
    for o in orgs:
        team = rnd.sample(users, 36)
        for i, u in enumerate(team):
            members.append((o, u, "president" if i == 0 else "vice" if i == 1 else "head" if i < 4 else "member", now - 30 * day))
            seen.add((o, u))
    con.executemany("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (?, ?, ?, ?)", members)
    con.executemany("INSERT OR IGNORE INTO subscriptions (user_id, org_id, created_at) VALUES (?, ?, ?)",
                    [(u, o, now) for u in users for o in rnd.sample(orgs, 3)])
    events, upcoming = [], []
    for e in range(1, 401):
        starts = now + rnd.randint(1, 30) * day + rnd.randint(9, 20) * 3600 if e % 2 else now - rnd.randint(1, 60) * day
        events.append((e, rnd.choice(orgs), f"Event {e}", "What happens there. " * 10, starts, starts + 7200, str(rnd.randint(100, 500)),
                       "laptop_3d", "#3B6BFF", rnd.choice([None, 50, 100, 300]), now - 40 * day, now - 40 * day, now - 40 * day))
        if starts > now:
            upcoming.append(e)
    con.executemany("""INSERT INTO events (id, org_id, status, title, description, starts_at, ends_at, place, emoji, color, seats, created_at, updated_at, published_at)
        VALUES (?, ?, 'published', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", events)
    regs, n = set(), 0
    while len(regs) < 30_000:
        regs.add((rnd.randint(1, 400), rnd.choice(users)))
    rows = []
    for ev, u in regs:
        n += 1
        rows.append((ev, u, f"T{n:09d}", now - 10 * day, now - 10 * day, now - day if ev % 2 == 0 and rnd.random() < 0.6 else None))
    con.executemany("INSERT INTO registrations (event_id, user_id, status, ticket_code, created_at, updated_at, checked_in_at) VALUES (?, ?, 'going', ?, ?, ?, ?)", rows)
    pairs = set()
    while len(pairs) < 20_000:
        a, b = rnd.sample(users, 2)
        pairs.add((min(a, b), max(a, b)))
    con.executemany("INSERT INTO friendships (a, b, created_at) VALUES (?, ?, ?)", [(a, b, now) for a, b in pairs])
    posts = list(range(1, 81 if surge else 2001))
    con.executemany("INSERT INTO posts (id, org_id, author_id, audience, title, body, created_at) VALUES (?, ?, NULL, ?, ?, ?, ?)",
                    [(p, rnd.choice(orgs), "clubs" if p % 10 == 0 else "public", f"Post {p}", "News from the club. " * 8, now - rnd.randint(0, 60) * day) for p in posts])
    con.executemany("INSERT INTO comments (post_id, event_id, user_id, body, created_at) VALUES (?, ?, ?, ?, ?)",
                    [(rnd.choice(posts), None, rnd.choice(users), "Nice!", now - rnd.randint(0, 30) * day) for _ in range(100 if surge else 5000)]
                    + [(None, rnd.randint(1, 400), rnd.choice(users), "When does it start?", now - rnd.randint(0, 30) * day) for _ in range(100 if surge else 5000)])
    con.executemany("INSERT OR IGNORE INTO post_reads (post_id, user_id, read_at) VALUES (?, ?, ?)", [(rnd.choice(posts), rnd.choice(users), now) for _ in range(60_000)])
    con.executemany("INSERT OR IGNORE INTO post_reactions (post_id, user_id, kind) VALUES (?, ?, 'fire')", [(rnd.choice(posts), rnd.choice(users)) for _ in range(20_000)])
    con.executemany("INSERT OR IGNORE INTO saved_events (user_id, event_id, created_at) VALUES (?, ?, ?)", [(rnd.choice(users), rnd.randint(1, 400), now) for _ in range(10_000)])
    con.executemany("INSERT OR IGNORE INTO bot_outbox (user_id, kind, ref, send_after, sent_at) VALUES (?, 'remind_2h', ?, ?, ?)",
                    [(rnd.choice(users), f"event:{i}", now - day, now - day) for i in range(50_000)])
    if surge:
        # Ordinary returning students: no staff/club preloads. Existing clubs/events remain browseable.
        from kbtu.logic.account.consents import CONSENT
        con.execute("DELETE FROM org_members")
        con.execute("UPDATE students SET consent_version = ?", (CONSENT,))
        con.execute("UPDATE users SET seen_at = ?", (now - day,))
        con.executemany("""INSERT INTO fchan_posts
            (id, user_id, body, anon, status, tg_msg, created_at, posted_at, sign, comments)
            VALUES (?, ?, ?, 0, 'live', ?, ?, ?, 'Synthetic student', 0)""",
            [(p, users[p % len(users)], f"Synthetic forum post {p}. " * 8, p,
              now - (400 - p) * 3600, now - (400 - p) * 3600) for p in range(1, 401)])
        # Half the discussion is on the linked post; the rest is spread across the feed.
        con.executemany("""INSERT INTO fchan_comments (msg_id, post_id, user_id, at, body, name)
            VALUES (?, ?, ?, ?, 'Synthetic comment for the surge fixture.', 'Synthetic student')""",
            [(10000 + i, 400 if i < 500 else 1 + i % 400, users[i % len(users)], now - i * 60)
             for i in range(1000)])
        con.execute("""UPDATE fchan_posts SET comments =
            (SELECT COUNT(*) FROM fchan_comments WHERE post_id = fchan_posts.id)""")
    con.execute("COMMIT")
    con.execute("ANALYZE")
    con.close()
    return users, upcoming, orgs, posts


def route(method: str, url: str) -> str:
    return method + " " + re.sub(r"/\d+", "/{id}", url.split("?")[0]) + ("?" + url.split("?")[1].split("=")[0] if "?" in url else "")


async def student(http: httpx.AsyncClient, uid: int, upcoming: list[int], orgs: list[int], posts: list[int], until: float, out: list, rnd: random.Random):
    head = {"Authorization": "tma " + auth.sign_init_data({"id": 10_000_000 + uid, "first_name": f"Name{uid}"}, BOT)}

    async def go(method: str, url: str, body: dict | None = None):
        t = time.perf_counter()
        try:
            r = await http.request(method, url, headers=head, json=body)
            ok = r.status_code < 500 and not (r.status_code >= 400 and r.json().get("error") in (None, "unavailable"))
        except httpx.HTTPError:
            ok = False
        out.append((route(method, url), time.perf_counter() - t, ok))

    while time.monotonic() < until:
        await go("GET", "/api/me")  # the app's start: me, then these together, then friends and my card
        await asyncio.gather(go("GET", "/api/events"), go("GET", "/api/orgs"), go("GET", "/api/me/schedule"), go("GET", "/api/posts?scope=all"))
        await asyncio.gather(go("GET", "/api/friends"), go("GET", f"/api/users/{uid}"))
        for e in rnd.sample(upcoming, 3):  # looking around
            await go("GET", f"/api/events/{e}")
        e = rnd.choice(upcoming)
        if rnd.random() < 0.3:
            await go("POST", f"/api/events/{e}/registration", {})
            await go("DELETE", f"/api/events/{e}/registration")
        if rnd.random() < 0.2:
            await go("GET", f"/api/events/{e}/comments")
            await go("POST", f"/api/events/{e}/comments", {"body": "Is there food?", "asOrg": False})
        o = rnd.choice(orgs)
        await asyncio.gather(go("GET", f"/api/orgs/{o}"), go("GET", f"/api/posts?scope=org:{o}"))
        if rnd.random() < 0.3:
            await go("PUT", f"/api/posts/{rnd.choice(posts)}/reactions/fire")
            await go("POST", "/api/posts/read", {"ids": rnd.sample(posts, 5)})


async def rush(http: httpx.AsyncClient, uids: list[int], out: list) -> None:
    heads = [{"Authorization": "tma " + auth.sign_init_data({"id": 10_000_000 + u, "first_name": f"Name{u}"}, BOT)} for u in uids]

    async def go(head: dict) -> None:
        t = time.perf_counter()
        try:
            r = await http.post("/api/events/9999/registration", headers=head, json={})
            ok = r.status_code == 200 and r.json()["my"]["status"] in ("going", "waitlist")
            if not ok:
                print("failed:", r.status_code, r.text[:200])
        except httpx.HTTPError as exc:
            print("failed:", type(exc).__name__)
            ok = False
        out.append(("rush", time.perf_counter() - t, ok))
    await asyncio.gather(*(go(h) for h in heads))


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def arrival_offset(index: int, people: int, minutes: float) -> float:
    """Open-loop arrivals: slow replies never postpone the next phone's scheduled arrival."""
    return index * minutes * 60 / people


def cohort(index: int, percent: int) -> bool:
    """Exactly floor(N * percent / 100) of the first N phones, spread across the window."""
    return (index + 1) * percent // 100 > index * percent // 100


def percentile(values: list[float], percent: int) -> float:
    """Nearest rank, including the maximum for p99 of a small sample; seconds in/out."""
    return sorted(values)[max(0, math.ceil(len(values) * percent / 100) - 1)] if values else 0.0


def summarize(samples: list[tuple[float, int, str]]) -> dict:
    """Completed attempts, including failures; planned cancellations are counted separately."""
    censored = sum(error == "censored" for _, _, error in samples)
    samples = [s for s in samples if s[2] != "censored"]
    times = [sec for sec, _, _ in samples]
    return {"count": len(samples), **{f"p{p}_ms": 1000 * percentile(times, p) for p in (50, 95, 99)},
            "errors": sum(not 200 <= status < 300 or bool(error) for _, status, error in samples),
            "429s": sum(status == 429 for _, status, _ in samples), "censored": censored}


def stat_fields(line: str) -> tuple[int, float]:
    """(parent pid, user+system CPU seconds) from a /proc/<pid>/stat line; the name in brackets may hold spaces."""
    rest = line.rsplit(")", 1)[1].split()
    return int(rest[1]), (int(rest[11]) + int(rest[12])) / os.sysconf("SC_CLK_TCK")


def capacity(cpu_s_per_opening: float, cores: int = 8, seconds: float = 300, busy: float = 0.7) -> int:
    """Openings that fit in `seconds` on `cores` kept `busy` (headroom for bursts, the bot and the nightly jobs)."""
    return int(cores * seconds * busy / cpu_s_per_opening) if cpu_s_per_opening > 0 else 0


def generator_bound(arrival_lag_p95_s: float, generator_busy: float) -> bool:
    """Late arrivals or a busy generator core: the latencies time this process's event loop, not the server."""
    return arrival_lag_p95_s > 1 or generator_busy > 0.7


def server_pids(root: int) -> list[int]:
    parents = {}
    for d in os.listdir("/proc"):
        try:
            parents[int(d)] = stat_fields(Path(f"/proc/{d}/stat").read_text())[0]
        except (ValueError, OSError):
            pass
    tree = {root}
    while grown := {p for p, pp in parents.items() if pp in tree and p not in tree}:
        tree |= grown
    return sorted(tree)


def server_cpu(root: int) -> float:
    """The server tree's total CPU seconds (exited threads included; 10 ms ticks)."""
    total = 0.0
    for pid in server_pids(root):
        with contextlib.suppress(OSError):
            total += stat_fields(Path(f"/proc/{pid}/stat").read_text())[1]
    return total


def server_cpu_ns(root: int) -> int:
    """Nanosecond CPU of the server's live threads (schedstat), precise enough for one request."""
    total = 0
    for pid in server_pids(root):
        for task in Path(f"/proc/{pid}/task").glob("*"):
            with contextlib.suppress(OSError, ValueError):
                total += int((task / "schedstat").read_text().split()[0])
    return total


async def calibrate(http: httpx.AsyncClient, root: int, uid: int, assets: dict) -> dict[str, float]:
    """One phone alone on an idle server, one request at a time: server CPU ms per request (and all assets cold)."""
    head = {"Authorization": "tma " + auth.sign_init_data(
        {"id": 10_000_000 + uid, "username": f"user{uid}", "first_name": f"Name{uid}",
         "last_name": f"Surname{uid}", "language_code": "ru", "allows_write_to_pm": True}, BOT)}
    calls = ([("GET", "/?startapp=fp_400", None)] + [("GET", u, None) for u in SURGE_EARLY + SURGE_AFISHA + SURGE_MINE]
             + [("GET", f"/api/users/{uid}", None), ("GET", SURGE_FEED, None), ("GET", "/api/forum-posts/visit", None),
                ("GET", "/api/forum-posts/400/thread", None), ("PUT", "/api/forum-posts/visit", {"msg": 400}),
                ("PUT", "/api/mc", {"nickname": f"Load{uid:06d}", "discord": f"load_{uid}", "rules": True, "consent": "mc1"}),
                ("PUT", "/api/forum-posts/400/react", {"emoji": "\U0001f44d"}), ("GET", "/api/live", None)])
    files = sorted({f for stage in assets.values() for f in stage})
    out: dict[str, float] = {}

    async def measure(name: str, todo: list) -> None:
        await asyncio.sleep(0.2)  # let the previous answer's tail (sends, thread hand-back) finish first
        before, bad = server_cpu_ns(root), set()
        for method, url, body in todo:
            r = await http.request(method, url, json=body, headers=head if url.startswith("/api/") else {}, timeout=30)
            if r.status_code >= 400:
                bad.add(r.status_code)  # named in the row: an error path's cost is not the feature's
        await asyncio.sleep(0.2)
        out[name + "".join(f" (HTTP {b})" for b in sorted(bad))] = (server_cpu_ns(root) - before) / 1e6

    for method, url, body in calls:
        await measure(surge_route(method, url), [(method, url, body)])
    await measure(f"GET /assets/* ({len(files)} files, all stages)", [("GET", f, None) for f in files])
    return out


def surge_route(method: str, url: str) -> str:
    path, _, query = url.partition("?")
    path = re.sub(r"/\d+(?=/|$)", "/{id}", path)
    # Keep launch read variants apart; only the changing live cursor is grouped.
    query = "since" if path == "/api/live" and query else query
    return method + " " + path + ("?" + query if query else "")


class Preloads(HTMLParser):
    def __init__(self):
        super().__init__()
        self.files: set[str] = set()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        value = a.get("src") if tag == "script" else a.get("href") if tag == "link" and a.get("rel") in (
            "stylesheet", "preload", "modulepreload") else None
        if value and not urlsplit(value).netloc and not urlsplit(value).scheme:
            self.files.add("/" + value.removeprefix("./").lstrip("/"))


def surge_assets(dist: Path) -> dict[str, list[str]]:
    """Use this build's Vite graph, not guessed hashes or every lazy chunk in dist."""
    manifest = json.loads((dist / ".vite/manifest.json").read_text())
    preloads = Preloads()
    preloads.feed((dist / "index.html").read_text())

    def closure(*roots):
        files, seen = set(), set()

        def visit(key):
            if key in seen:
                return
            seen.add(key)
            chunk = manifest[key]  # missing roots fail setup, never silently underload a changed client
            files.add("/" + chunk["file"])
            files.update("/" + f for f in chunk.get("css", []))
            for imported in chunk.get("imports", []):
                visit(imported)
        for root in roots:
            visit(root)
        return files

    return {"boot": sorted(preloads.files | closure("index.html", "src/lib/i18n/ru.ts")),
            # Feed imports Thread eagerly; its transitive graph includes the thread's code and CSS.
            # The helpers have an entry of their own only when Vite gives them a chunk; else they are in the boot files.
            "forum": sorted(closure("src/screens/forum/Feed.svelte", *(root for root in (
                "src/lib/state/wire.ts", "src/lib/state/medalRanking.svelte.ts", "src/lib/awards.ts") if root in manifest))),
            # App.warmNavigation/warmPages/warmChannel and tabs.prebuild on an ordinary lean phone.
            # A dynamically requested module already bundled into another root has no separate manifest entry.
            "warm": sorted(closure(*(root for root in (
                "src/screens/sheets/EventSheet.svelte", "src/screens/sheets/PersonSheet.svelte",
                "src/screens/sheets/ClubSheet.svelte", "src/screens/sheets/LoginSheet.svelte", "src/ui/Ask.svelte",
                "src/ui/Menu.svelte", "src/screens/profile/AwardsSheet.svelte", "src/screens/sheets/PaySheet.svelte",
                "src/lib/offlineTickets.ts", "src/screens/sheets/TicketView.svelte",
                "src/screens/afisha/Feed.svelte", "src/screens/afisha/News.svelte",
                "src/screens/profile/Friends.svelte", "src/screens/profile/SettingsList.svelte",
                "src/screens/profile/People.svelte", "src/screens/sheets/PhotoViewer.svelte",
                "src/screens/sheets/AlbumGrid.svelte", "src/screens/afisha/Gallery.svelte",
                "src/screens/sheets/SearchSheet.svelte", "src/screens/forum/Research.svelte",
                "src/screens/forum/ResearchForm.svelte", "src/screens/forum/ResearchPropose.svelte",
                "src/screens/afisha/Clubs.svelte", "src/screens/profile/Me.svelte", "src/lib/unstick.ts",
            ) if root in manifest))),
            "mc": sorted(closure("src/screens/sheets/McSmp.svelte"))}


# index.html:221 starts these with the scripts. App/loadAfisha adds the rest after the scripts load.
SURGE_EARLY = ("/api/me?platform=android", "/api/events", "/api/orgs", "/api/me/schedule",
               "/api/posts?scope=all", "/api/chats")
SURGE_AFISHA = ("/api/events/past?attended=1", "/api/events/past", "/api/castings")
# App + keep.loadMine, for ordinary students without a club role or optional institutional features.
SURGE_MINE = ("/api/friends", "/api/posts?scope=subs", "/api/awards/ranking", "/api/gallery",
              "/api/credits", "/api/donate", "/api/sponsors", "/api/research", "/api/mc")
SURGE_FEED = "/api/forum-posts/feed/page?order=new"


async def surge_phone(http: httpx.AsyncClient, index: int, people: int, minutes: float, start: float,
                      assets: dict, requests: list, openings: list, live_counts: dict, fetched: set) -> None:
    scheduled = start + arrival_offset(index, people, minutes)
    await asyncio.sleep(max(0, scheduled - time.monotonic()))
    arrived = time.monotonic()
    uid, rnd = index + 1, random.Random(index)
    head = {"Authorization": "tma " + auth.sign_init_data(
        {"id": 10_000_000 + uid, "username": f"user{uid}", "first_name": f"Name{uid}",
         "last_name": f"Surname{uid}", "language_code": "ru", "allows_write_to_pm": True}, BOT)}
    # Six ordinary HTTP/1.1 requests per phone, with a separate long-poll connection. No shared 200-socket cap.
    # One set for all phones: the CDN asks the origin once per hashed file (cf-cache-status HIT after that).
    slots, downloaded = asyncio.Semaphore(6), fetched
    failures = 0

    async def go(method, url, body=None, *, live=False):
        nonlocal failures
        at, status, error, payload = time.monotonic(), 0, "", None

        async def send():
            nonlocal status, error, payload
            r = await http.request(method, url, headers=head if url.startswith("/api/") else {},
                                   json=body, timeout=40 if live else 100)
            status = r.status_code
            if 200 <= status < 300 and url.startswith("/api/") and status != 204:
                try:
                    payload = r.json()
                    if live and (not isinstance(payload, dict) or type(payload.get("seq")) is not int):
                        error = "invalid_live"
                    if url == SURGE_FEED and (not isinstance(payload, dict) or not payload.get("posts")):
                        error = "empty_feed"
                    if url.startswith("/api/forum-posts/") and url.endswith("/thread") and not isinstance(payload, list):
                        error = "invalid_thread"
                    if url.startswith("/api/me?") and (not isinstance(payload, dict) or not payload.get("student")):
                        error = "not_student"
                except ValueError:
                    error = "invalid_json"
            elif 200 <= status < 300 and url.startswith("/assets/"):
                content_type = r.headers.get("content-type", "")
                if "text/html" in content_type or not r.content:
                    error = "invalid_asset"
            elif status >= 300:
                error = f"http_{status}"
                # Machine codes only, never a response's message, person, token or other payload.
                try:
                    code = r.json().get("error")
                    if code in ("closed", "not_found", "forbidden", "need_student", "bad_input", "rate_limited", "unavailable"):
                        error += ":" + code
                except (ValueError, AttributeError):
                    pass
        try:
            # Includes time spent in the phone's connection queue and a hard wall-clock deadline.
            async with asyncio.timeout(40 if live else 100):
                if live:
                    await send()
                else:
                    async with slots:
                        await send()
        except (httpx.HTTPError, TimeoutError) as exc:
            error = type(exc).__name__
        except asyncio.CancelledError:
            if live:
                live_counts["censored_polls"] += 1
            requests.append((uid, at - start, surge_route(method, url), time.monotonic() - at, status, "censored"))
            raise
        requests.append((index + 1, at - start, surge_route(method, url), time.monotonic() - at, status, error))
        if error or not 200 <= status < 300:
            failures += 1
            return None
        return payload

    async def bundles(stage):
        files = [f for f in assets[stage] if f not in downloaded]
        downloaded.update(files)
        await asyncio.gather(*(go("GET", f) for f in files))

    # One shared Forum link; no external Telegram SDK requests; assets only on the CDN's first miss.
    await go("GET", "/?startapp=fp_400")
    boot = asyncio.create_task(bundles("boot"))
    await asyncio.gather(*(go("GET", url) for url in SURGE_EARLY))
    await boot
    await asyncio.gather(*(go("GET", url) for url in SURGE_AFISHA))
    first_screen = time.monotonic() - scheduled
    await asyncio.gather(bundles("forum"), *(go("GET", url) for url in SURGE_MINE),
                         go("GET", f"/api/users/{uid}"), go("GET", SURGE_FEED),
                         go("GET", "/api/forum-posts/visit"))
    await asyncio.gather(go("GET", "/api/forum-posts/400/thread"),
                         go("PUT", "/api/forum-posts/visit", {"msg": 400}))
    if cohort(index, 20):
        await bundles("mc")  # GET /mc already came from loadMine; the sheet consumes that copy.
        await go("PUT", "/api/mc", {"nickname": f"Load{uid:06d}", "discord": f"load_{uid}",
                                   "rules": True, "consent": "mc1"})
    if cohort(index, 10):
        await go("PUT", "/api/forum-posts/400/react", {"emoji": "\U0001f44d"})
    await bundles("warm")
    opened = time.monotonic()
    openings.append({"person": uid, "scheduled_s": scheduled - start, "arrival_lag_s": arrived - scheduled,
                     "first_screen_s": first_screen, "opening_s": opened - scheduled,
                     "service_s": opened - arrived, "errors": failures,
                     "mc": cohort(index, 20), "reaction": cohort(index, 10)})
    # Every phone remains foregrounded to the window's end + 30 s; even a slow last arrival gets 30 s.
    until, since, fails = max(start + minutes * 60 + 30, opened + 30), None, 0
    live_counts["started"] += 1
    try:
        async with asyncio.timeout(max(0, until - time.monotonic())):
            while True:
                at = time.monotonic()
                live_counts["active"] += 1
                live_counts["peak"] = max(live_counts["peak"], live_counts["active"])
                try:
                    news = await go("GET", "/api/live" + (f"?since={since}" if since is not None else ""), live=True)
                finally:
                    live_counts["active"] -= 1
                if news is None:
                    await asyncio.sleep(min(30, 2 ** min(fails, 5)) * (0.5 + rnd.random() / 2))
                    fails += 1
                    continue
                since, fails = news["seq"], 0
                # wire.tell(reset) refreshes the held feed, Thread.hear refreshes the open thread.
                if news.get("reset"):
                    await asyncio.gather(go("GET", SURGE_FEED), go("GET", "/api/forum-posts/400/thread"))
                elif 400 in news.get("topics", {}).get("fc", []):
                    await go("GET", "/api/forum-posts/400/thread")
                await asyncio.sleep(max(0, 1 - (time.monotonic() - at)))
    except TimeoutError:
        live_counts["ended_at_deadline"] += 1  # planned cancellation is censored, never a successful response


def surge_report(output: Path, args, requests: list, openings: list, live_counts: dict, elapsed: float, assets: dict,
                 cpu: dict):
    from kbtu.logic.mc_smp import CLOSE
    output.mkdir(parents=True, exist_ok=True)
    by: dict[str, list] = {}
    for _, _, name, sec, status, error in requests:
        by.setdefault(name, []).append((sec, status, error))
    rows = {name: summarize(samples) for name, samples in sorted(by.items())}
    lines = ["# Link surge", "", f"{args.surge} distinct phones over {args.minutes:g} minutes; {args.workers} workers; "
             f"{os.cpu_count()} visible CPU(s); {elapsed:.1f} s including the live tail.", "",
             "The GitHub runner has fewer cores than production's eight and shares them with the load generator. "
             "Treat capacity as a lower bound in this model, not a production latency prediction.", "",
             "Each hashed asset from the origin once (the CDN serves the rest), returning Telegram students, one Wi-Fi address; 20% SMP saves, 10% reactions. "
             "No proxy/CDN, mobile radio, JavaScript execution, external services, comment moderation or bot delivery.", "",
             "SMP uses the server's real clock and season. Saves close at "
             + time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(CLOSE))
             + "; `closed` errors after that are a scenario expiry, not evidence of overload.", "",
             "Opening = scheduled arrival through all launch reads, Forum/thread and cohort actions. "
             "Failures remain in percentiles; errors include 429s. Count means completed attempts; "
             "planned cancellations are in Censored only, excluded from latency and errors. HTTP redirects are errors. "
             "Live latency includes the intentional 25 s hold and is not a page wait.", "",
             "| Route | Count | p50 ms | p95 ms | p99 ms | Errors | 429s | Censored |",
             "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for name, r in rows.items():
        lines.append(f"| `{name}` | {r['count']} | {r['p50_ms']:.1f} | {r['p95_ms']:.1f} | {r['p99_ms']:.1f} | {r['errors']} | {r['429s']} | {r['censored']} |")
    lines += ["", "| Per phone | Count | p50 ms | p95 ms | p99 ms |", "| --- | ---: | ---: | ---: | ---: |"]
    for key in ("arrival_lag_s", "first_screen_s", "opening_s", "service_s", "successful_opening_s"):
        if key == "successful_opening_s":
            values = [p["opening_s"] for p in openings if not p["errors"]]
        else:
            values = [p[key] for p in openings]
        lines.append(f"| {key} | {len(values)} | " + " | ".join(f"{percentile(values, q) * 1000:.1f}" if values else "n/a" for q in (50, 95, 99)) + " |")
    errors: dict[str, int] = {}
    failed = [r for r in requests if r[5] != "censored" and (r[4] < 200 or r[4] >= 300 or r[5])]
    for _, _, name, _, status, error in failed:
        key = f"{name}: {error or status}"
        errors[key] = errors.get(key, 0) + 1
    if failed:
        first = min(failed, key=lambda r: r[1])
        lines += ["", f"First failed request started at {first[1]:.2f} s: `{first[2]}` ({first[5] or first[4]}).",
                  "", "| Failure | Count |", "| --- | ---: |"]
        lines += [f"| `{key}` | {count} |" for key, count in sorted(errors.items())]
    lines += ["", f"Openings with errors: {sum(p['errors'] > 0 for p in openings)}/{args.surge}. "
              f"Live phones started: {live_counts['started']}; peak in-flight live polls: {live_counts['peak']}; "
              f"planned live deadlines: {live_counts['ended_at_deadline']}; "
              f"unfinished polls censored at those deadlines: {live_counts['censored_polls']}.", "",
              "Large arrival lag means the generator could not deliver the requested arrival schedule; do not claim server capacity. "
              "See requests.csv for transport/status failures and their time in the wave; openings.csv has each synthetic phone.", ""]
    calls = cpu["calibration"]
    names = dict.fromkeys(k for c in calls for k in c)
    api = {k: statistics.median(c[k] for c in calls if k in c) for k in names if not k.startswith("GET /assets/")}
    files = next(k for k in names if k.startswith("GET /assets/"))
    per_opening = cpu["server_s"] / args.surge
    # ponytail: one generator process tops out near 400 phones per 5 minutes (its core 32% busy at 300, 78% at 600); past it the CPU
    # figures still hold, the latencies don't. Upgrade: split the phones over several processes, one core each.
    if generator_bound(percentile([p["arrival_lag_s"] for p in openings], 95), cpu["generator_s"] / elapsed):
        lines += ["**Generator-bound:** the latencies above time the load generator, not the server; "
                  "only the CPU figures below hold.", ""]
    lines += ["## Server CPU", "",
              f"Generator: {cpu['generator_s']:.0f} CPU s on its own core over {elapsed:.0f} s "
              f"({100 * cpu['generator_s'] / elapsed:.0f}% busy; near 100% means the generator, not the server, set the pace). "
              f"Server: {cpu['server_s']:.0f} CPU s on {cpu['server_cores']} core(s) "
              f"({100 * cpu['server_s'] / (elapsed * cpu['server_cores']):.0f}% busy), "
              f"{1000 * per_opening:.0f} ms per phone including its live polls.", "",
              f"At that cost production's 8 workers on 8 cores, 70% busy, take about **{capacity(per_opening)} people per 5 minutes** "
              "(CPU only; one SQLite writer and the bot are not in this model).", "",
              f"One phone alone on an idle server (median of {len(calls)}): {sum(api.values()):.0f} ms of API CPU per opening; "
              f"all {files.split('(')[1].split()[0]} asset files cold from the origin cost {statistics.median(c[files] for c in calls):.0f} ms more "
              "(the CDN pays that in production).", "",
              "| Request | Server CPU ms |", "| --- | ---: |"]
    lines += [f"| `{k}` | {v:.1f} |" for k, v in sorted(api.items(), key=lambda kv: -kv[1])]
    lines.append("")
    report = "\n".join(lines)
    (output / "summary.md").write_text(report)
    (output / "routes.json").write_text(json.dumps(rows, indent=2) + "\n")
    (output / "assets.json").write_text(json.dumps(assets, indent=2) + "\n")
    with (output / "openings.csv").open("w") as f:
        writer = csv.DictWriter(f, fieldnames=list(openings[0]))
        writer.writeheader()
        writer.writerows(sorted(openings, key=lambda p: p["person"]))
    with (output / "requests.csv").open("w") as f:
        writer = csv.writer(f)
        writer.writerow(("person", "started_s", "route", "elapsed_s", "status", "error"))
        writer.writerows(requests)
    print(report, flush=True)


async def run_surge(args) -> None:
    # This mode deliberately has no base URL or database input. The workflow mounts only code and output.
    if not Path("/.dockerenv").exists() or set(os.listdir("/sys/class/net")) != {"lo"}:
        raise SystemExit("--surge requires Docker --network none; run the manual load.yml workflow")
    dist = SERVER.parent / "web/dist"
    assets = surge_assets(dist)
    requests, openings = [], []
    live_counts = dict(started=0, active=0, peak=0, ended_at_deadline=0, censored_polls=0)
    with tempfile.TemporaryDirectory(prefix="kbtu-surge-") as tmp:
        path = str(Path(tmp) / "kbtu.db")
        seed(path, max(3000, args.surge + 3), random.Random(7), surge=True)  # three more for the calibration phones
        # Do not inherit credentials, proxies or deployment integrations from the invoking environment.
        env = {k: os.environ[k] for k in ("PATH", "LANG") if k in os.environ}
        env.update(DB_PATH=path, DB_MUST_EXIST="1", BOT_TOKEN=BOT, TOKEN_KEY=base64.b64encode(os.urandom(32)).decode(),
                   BACKGROUND="0", ADMIN_TG_IDS="", WEB_DIST=str(dist), BOARD="1", FORUM_CHANNEL="-1001",
                   FORUM_GROUP="-1002", ENABLE_MC_SMP="1", MC_SMP_ORG="club1", DOMAIN="localhost",
                   SQLITE_TMPDIR=tmp, PYTHONUNBUFFERED="1", WEB_CONCURRENCY=str(args.workers))
        # Same release preparation and uvicorn options as Dockerfile, on the temporary fixture only.
        subprocess.run([sys.executable, "-m", "kbtu.releases", path, str(dist)], cwd=SERVER, env=env, check=True)
        # The generator gets one core of its own, the server (inheriting the mask at spawn) the rest: neither starves the other.
        cores = sorted(os.sched_getaffinity(0))
        mine, theirs = (set(cores[:1]), set(cores[1:])) if len(cores) > 1 else (set(cores), set(cores))
        os.sched_setaffinity(0, theirs)
        proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "kbtu.app:create", "--factory", "--host", "0.0.0.0",
                                 "--port", "8080", "--proxy-headers", "--forwarded-allow-ips",
                                 "127.0.0.1,::1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,fc00::/7", "--no-access-log"],
                                cwd=SERVER, env=env)
        os.sched_setaffinity(0, mine)
        try:
            # Every HTTP request originates at loopback: a shared university NAT, never one invented IP per user.
            async with httpx.AsyncClient(base_url="http://127.0.0.1:8080", trust_env=False, follow_redirects=False,
                                         headers={"Accept-Encoding": "gzip"},
                                         # Idle sockets dropped before uvicorn's 5 s keep-alive closes them: a browser retries a GET
                                         # that meets a just-closed socket, httpx reports RemoteProtocolError instead.
                                         limits=httpx.Limits(max_connections=None, max_keepalive_connections=2 * args.surge,
                                                             keepalive_expiry=4)) as http:
                for _ in range(600):
                    if proc.poll() is not None:
                        raise RuntimeError("server exited before readiness")
                    try:
                        if (await http.get("/healthz", timeout=1)).status_code == 200:
                            break
                    except httpx.HTTPError:
                        pass
                    await asyncio.sleep(0.2)
                else:
                    raise RuntimeError("server did not become ready")
                calibration = [await calibrate(http, proc.pid, args.surge + k, assets) for k in (1, 2, 3)]
                fetched: set[str] = set()
                server0, generator0 = server_cpu(proc.pid), time.process_time()
                start = time.monotonic()
                await asyncio.gather(*(surge_phone(http, i, args.surge, args.minutes, start, assets,
                                                   requests, openings, live_counts, fetched) for i in range(args.surge)))
                cpu = {"calibration": calibration, "server_cores": len(theirs), "server_s": server_cpu(proc.pid) - server0,
                       "generator_s": time.process_time() - generator0}
                surge_report(args.output, args, requests, openings, live_counts, time.monotonic() - start, assets, cpu)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=45)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
    if any(error != "censored" and (status < 200 or status >= 300 or error) for _, _, _, _, status, error in requests):
        raise SystemExit(1)  # table/artifacts survive; red means a measured failure, never a silent success


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--surge", type=int, metavar="PEOPLE", help="distinct phones arriving once; isolated Docker runner only")
    ap.add_argument("--minutes", type=float, default=5, help="arrival window for --surge")
    ap.add_argument("--output", type=Path, default=Path("surge-results"), help="surge tables and synthetic timing CSVs")
    ap.add_argument("--students", type=int, default=5000)
    ap.add_argument("--users", type=int, default=300, help="students using the app at the same moment")
    ap.add_argument("--seconds", type=int, default=30)
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--keep", action="store_true", help="keep the temp directory (the seeded database)")
    ap.add_argument("--rush", type=int, default=0, help="N students sign up for one event at once (see above)")
    a = ap.parse_args()
    if a.surge is not None:
        if a.rush or not 1 <= a.surge <= 10000 or not math.isfinite(a.minutes) or not 0 < a.minutes <= 30 or not 1 <= a.workers <= 32:
            ap.error("surge needs 1..10000 people, 0 < minutes <= 30, 1..32 workers, and no --rush")
        await run_surge(a)
        return
    rnd = random.Random(7)
    tmp = Path(tempfile.mkdtemp(prefix="kbtu-load-"))
    path = str(tmp / "kbtu.db")
    t = time.monotonic()
    users, upcoming, orgs, posts = seed(path, a.students, rnd)
    print(f"seeded {a.students} students in {time.monotonic() - t:.1f}s: {os.path.getsize(path) / 1e6:.0f} MB")
    seats = a.rush // 3
    if a.rush:
        con = db.connect(path)
        con.execute("""INSERT INTO events (id, org_id, status, title, starts_at, ends_at, seats, created_at, updated_at, published_at)
            VALUES (9999, 1, 'published', 'Rush', ?, ?, ?, 0, 0, 0)""", (int(time.time()) + 86400, int(time.time()) + 90000, seats))
        con.close()
    port = free_port()
    env = {**os.environ, "DB_PATH": path, "BOT_TOKEN": BOT, "TOKEN_KEY": base64.b64encode(os.urandom(32)).decode(), "BACKGROUND": "0",
           "ADMIN_TG_IDS": "", "WEB_DIST": str(SERVER.parent / "web" / "dist")}
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "kbtu.app:create", "--factory", "--port", str(port), "--workers", str(a.workers),
                             "--log-level", "warning", "--no-access-log"], cwd=SERVER, env=env)
    try:
        # ponytail: one client process; past a few hundred sockets at once the test measures this machine's TCP accept
        # queue, not the app (in production Cloudflare's tunnel reuses a handful of connections)
        conns = min(200, max(a.users, a.rush))
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", timeout=60,
                                     limits=httpx.Limits(max_connections=conns, max_keepalive_connections=conns)) as http:
            for _ in range(100):
                try:
                    if (await http.get("/healthz")).status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(0.2)
            out: list = []
            if a.rush:
                await rush(http, users[:a.rush], out)
                proc.terminate()
                proc.wait()
                con = db.connect(path)
                got = dict(con.execute("SELECT status, COUNT(*) FROM registrations WHERE event_id = 9999 GROUP BY status").fetchall())
                twice = con.execute("SELECT COUNT(*) - COUNT(DISTINCT user_id) FROM registrations WHERE event_id = 9999").fetchone()[0]
                order = [r[0] for r in con.execute("SELECT waitlisted_at FROM registrations WHERE event_id = 9999 AND status = 'waitlist' ORDER BY id")]
                lat = sorted(sec for _, sec, _ in out)
                print(f"rush: {a.rush} students at once on {a.workers} worker(s), {seats} seats: {got}, twice: {twice}, failed: "
                      f"{sum(not ok for *_, ok in out)}; p50 {lat[len(lat) // 2] * 1000:.0f} ms, max {lat[-1] * 1000:.0f} ms")
                assert got.get("going") == seats and got.get("waitlist") == a.rush - seats and not twice and order == sorted(order), "seats went wrong"
                return
            until = time.monotonic() + a.seconds
            t = time.monotonic()
            await asyncio.gather(*(student(http, rnd.choice(users), upcoming, orgs, posts, until, out, random.Random(i)) for i in range(a.users)))
            took = time.monotonic() - t
    finally:
        proc.terminate()
        proc.wait()
        if not a.keep:
            shutil.rmtree(tmp)
    by: dict[str, list] = {}
    for name, sec, ok in out:
        by.setdefault(name, []).append((sec, ok))
    print(f"\n{a.users} students, {a.workers} worker(s), {took:.0f}s: {len(out)} requests, {len(out) / took:.0f} req/s, "
          f"{sum(not ok for _, _, ok in out)} failed" + (f"; database kept in {tmp}" if a.keep else ""))
    print(f"{'route':44} {'n':>6} {'fail':>5} {'p50 ms':>7} {'p95 ms':>7} {'p99 ms':>7} {'max ms':>7}")
    for name, xs in sorted(by.items(), key=lambda kv: -sorted(s for s, _ in kv[1])[int(len(kv[1]) * 0.95)]):
        s = sorted(x for x, _ in xs)
        q = lambda p: s[min(len(s) - 1, int(len(s) * p))] * 1000  # noqa: E731
        print(f"{name:44} {len(s):>6} {sum(not ok for _, ok in xs):>5} {q(0.5):>7.0f} {q(0.95):>7.0f} {q(0.99):>7.0f} {s[-1] * 1000:>7.0f}")


if __name__ == "__main__":
    asyncio.run(main())
