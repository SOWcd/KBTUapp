"""The performance review's fixes (Nov 2): each one's guard, as small as it can be."""
from __future__ import annotations

import asyncio
import io
import sqlite3
import threading
import time

import httpx
from PIL import Image

from kbtu import chores, db, live, logic, outbox, releases
from helpers import it_club, uid_of
from test_core import env, login, tma  # noqa: F401  (env: the fixture)


def test_outbox_due_uses_its_index(env, con):
    """5: the postman's due query walks only waiting rows (the partial index), never the failed ones."""
    _, cfg = env
    q = []
    con.set_trace_callback(q.append)
    outbox._due(con)  # the postman's own query (INDEXED BY fails loudly if it ever stops fitting the index)
    con.set_trace_callback(None)
    plan = " ".join(r[3] for r in con.execute("EXPLAIN QUERY PLAN " + q[-1]))
    assert "outbox_todo" in plan and "TEMP B-TREE" not in plan, plan


def test_meta_ranges_use_the_key(env, con):
    """12: a prefix as a key range searches meta's primary key; LIKE would scan (and `_` would match any letter)."""
    _, cfg = env
    plan = " ".join(r[3] for r in con.execute("EXPLAIN QUERY PLAN SELECT key FROM meta WHERE key >= 'tgcdel:' AND key < 'tgcdel;'"))
    assert "SEARCH" in plan, plan
    con.execute("INSERT INTO meta (key, value) VALUES ('channel_gone:5', 'x'), ('channel_gonf:6', 'y'), ('channel_gone;', 'z')")
    assert logic.channel_gone(con) == [(5, "x")]


def test_best_effort_write_skips_a_busy_lock(env, con):
    """11: a GET's own write waits 200 ms for the lock, not 15 s; skipped meanwhile, and the GET still answers."""
    c, cfg = env
    assert c.get("/api/me", headers=tma(7)).status_code == 200
    con.execute("UPDATE users SET seen_at = 0")  # the next seen_at check is due
    holder = sqlite3.connect(cfg.db_path, isolation_level=None)
    holder.execute("BEGIN IMMEDIATE")  # a burst holding the write lock
    ran = []
    assert db.maybe(con, lambda: (con.execute("UPDATE users SET seen_at = 1"), ran.append(1))) is None
    assert not ran and con.execute("PRAGMA busy_timeout").fetchone()[0] == db.BUSY_MS
    t = threading.Thread(target=lambda: c.get("/api/me", headers=tma(7)))
    t.start()
    t.join(5)
    alive = t.is_alive()
    holder.execute("ROLLBACK")
    t.join()
    assert not alive  # answered with the lock still held
    assert db.maybe(con, lambda: 5) == 5


def test_public_files_cache_and_304(env):
    """4 and 9: emoji are kept a day and revalidate to a 304; the page and the service worker are never cached (a deploy
    reaches the next launch); big JSON goes gzipped."""
    c, _ = env
    r = c.get("/emoji/party_popper_3d.webp")
    assert r.headers["cache-control"] == "public, max-age=300, stale-while-revalidate=86400"
    assert c.get("/emoji/party_popper_3d.webp", headers={"If-None-Match": r.headers["etag"]}).status_code == 304
    assert c.get("/", headers={"If-None-Match": r.headers["etag"]}).headers["cache-control"] == "no-cache"
    assert c.get("/assets/a.js").headers["cache-control"].endswith("immutable")
    assert c.get("/sw.js").headers["cache-control"] == "no-cache"
    gone = c.get("/assets/gone-Ab12.js")
    assert (gone.status_code, gone.headers["cache-control"]) == (404, "no-store")  # a past deploy's chunk: never the page under its name, never kept by the CDN
    assert c.get("/x/assets/gone.js").status_code == 200  # (a deep path still gets the page: the app routes itself)
    me = c.get("/api/me", headers={**tma(8), "Accept-Encoding": "gzip"})
    assert me.status_code == 200 and (me.headers.get("content-encoding") == "gzip") == (len(me.content) >= 1024)


def test_assets_go_precompressed(env):
    """The build's .br / .gz are sent as they are (no gzip on the loop per client); without them, the file itself."""
    import gzip
    from pathlib import Path
    c, cfg = env
    js = Path(cfg.web_dist) / "assets" / "b.js"
    body = b"export const x = 1;\n" * 200
    js.write_bytes(body)
    js.with_name("b.js.gz").write_bytes(gzip.compress(body))
    js.with_name("b.js.br").write_bytes(b"not-really-brotli")  # its bytes, untouched, tell it apart
    # streamed: the fake .br is never decoded (httpx decodes br once a brotli package is installed, yt-dlp brings one)
    with c.stream("GET", "/assets/b.js", headers={"Accept-Encoding": "br"}) as br:
        assert br.headers["content-encoding"] == "br" and br.headers["vary"] == "Accept-Encoding"
        assert br.headers["content-type"].startswith("text/javascript") and br.headers["cache-control"].endswith("immutable")
        assert b"".join(br.iter_raw()) == b"not-really-brotli"
    gz = c.get("/assets/b.js", headers={"Accept-Encoding": "gzip"})
    assert gz.headers["content-encoding"] == "gzip" and gz.content == body  # the client inflates the ready .gz
    plain = c.get("/assets/b.js", headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in plain.headers and plain.content == body
    assert c.get("/assets/b.js", headers={"Accept-Encoding": "br", "If-None-Match": br.headers["etag"]}).status_code == 304


def test_two_builds_answer_for_each_others_scripts(env):
    """A deploy: for some seconds the proxy sends a page of one build to the container of the other. Both have both
    builds' scripts (releases.share); the last build's stay however long ago it came, older ones go."""
    import gzip
    import os
    from pathlib import Path
    c, cfg = env
    out = releases.shared(cfg.db_path) / "assets"
    ago = lambda f, s: os.utime(f, (time.time() - s,) * 2)  # noqa: E731

    def build(name: str) -> str:
        d = Path(cfg.db_path).parent / name
        (d / "assets").mkdir(parents=True)
        (d / "assets" / f"index-{name}.js").write_text(name)
        (d / "assets" / f"index-{name}.js.gz").write_bytes(gzip.compress(name.encode()))
        releases.share(cfg.db_path, str(d))
        return f"/assets/index-{name}.js"
    first = build("one")
    r = c.get(first, headers={"Accept-Encoding": "identity"})  # the running server's own dist has never seen it
    assert r.text == "one" and r.headers["cache-control"].endswith("immutable") and r.headers["content-type"].startswith("text/javascript")
    for f in out.iterdir():
        ago(f, 5 * 86400)  # no deploy for five days
    second = build("two")
    assert c.get(first).status_code == c.get(second).status_code == 200
    for f in out.glob("*one*"):
        ago(f, releases.KEEP + 60)
    third = build("three")
    assert [c.get(p).status_code for p in (first, second, third)] == [404, 200, 200]
    assert c.get("/assets/..%2f..%2ft.db").status_code == 404  # nothing beside the folder


def test_two_containers_share_one_build_at_once(tmp_path, monkeypatch):
    """Both start together and copy the same file: each into its own part, so neither fails nor leaves half a script."""
    import shutil
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "assets" / "index.js").write_text("whole")
    db_path, real, inside = str(tmp_path / "t.db"), shutil.copyfile, []

    def copy(src, dst):
        real(src, dst)
        if not inside:  # the other container does all of it between this one's copy and its rename
            inside.append(1)
            releases.share(db_path, str(dist))
    monkeypatch.setattr(releases.shutil, "copyfile", copy)
    releases.share(db_path, str(dist))
    assert [(f.name, f.read_text()) for f in (releases.shared(db_path) / "assets").iterdir()] == [("index.js", "whole")]


def test_optimize_runs_once_a_night(env, con, monkeypatch):
    _, cfg = env
    assert con.execute("PRAGMA mmap_size").fetchone()[0] > 0
    monkeypatch.setattr(time, "time", lambda: 86400 * 100 + 3600)  # 06:00 Almaty
    q: list[str] = []
    con.set_trace_callback(q.append)
    chores.optimize_day(con)
    chores.optimize_day(con)
    assert sum(s.startswith("PRAGMA optimize") for s in q) == 1


def _plans(con, fn) -> list[tuple[str, str]]:
    q: list[str] = []
    con.set_trace_callback(q.append)
    fn()
    con.set_trace_callback(None)
    return [(s, " | ".join(r[3] for r in con.execute("EXPLAIN QUERY PLAN " + s))) for s in q if s.lstrip().upper().startswith("SELECT")]


def test_hot_reads_use_indexes(env, con):
    """12: the Afisha, the news feed, a club list's join requests and a check-in's achievement scan search an index:
    no SCAN of the table, no TEMP B-TREE for the order."""
    c, cfg = env
    login(c, 7, "Ali")
    con.execute("INSERT INTO orgs (slug, kind, name, short, emoji, created_at) VALUES ('oo', 'club', 'O', 'O', 'x', 0)")
    uid = con.execute("SELECT id FROM users WHERE tg_id = 7").fetchone()[0]
    v = logic.Viewer(uid, "user", True)
    login(c, 8, "B")  # two members: a listed club
    con.executemany("INSERT INTO org_members (org_id, user_id, role, joined_at) SELECT id, ?, 'member', 0 FROM orgs WHERE slug = 'oo'",
                    [(uid,), (con.execute("SELECT id FROM users WHERE tg_id = 8").fetchone()[0],)])
    plans = _plans(con, lambda: (logic.events(con, v), logic.posts(con, v, "all"), logic.orgs(con, v), logic.profiles._counts(con, uid)))
    for table, sql in [("e", "FROM events e WHERE starts_at >"), ("posts", "FROM posts WHERE"), ("join_requests", "FROM join_requests WHERE user_id")]:
        found = [p for s, p in plans if sql in s]
        assert found, sql
        assert f"SCAN {table}" not in found[-1] and f"SEARCH {table} USING" in found[-1] and "TEMP B-TREE" not in found[-1], found[-1]


def test_streak_scans_only_my_weeks(env, con):
    """7: the streak reads public events from my first check-in's week on (an index range), and counts the same as
    reading every event ever: a busy week before my first check-in changes nothing, one after it breaks the run."""
    c, cfg = env
    login(c, 7, "Ali")
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (900, 'oo', 'club', 'O', 'O', 'x', 0)")
    uid = con.execute("SELECT id FROM users WHERE tg_id = 7").fetchone()[0]
    week = 7 * 86400
    base = logic.core.day_start((logic.profiles._week(logic.now()) - 20) * week - 2 * 86400)  # a Tuesday, 20 weeks ago
    starts = [base - 30 * week, base - week, base, base + week, base + 3 * week, base + 4 * week, base + 6 * week, base + 7 * week, base + 8 * week]
    mine = {base, base + week, base + 4 * week, base + 7 * week, base + 8 * week}
    for i, s in enumerate(starts):
        e = con.execute("INSERT INTO events (org_id, status, title, starts_at, created_at, updated_at) VALUES (900, 'published', 't', ?, 0, 0)", (s,)).lastrowid
        if s in mine:
            con.execute("""INSERT INTO registrations (event_id, user_id, status, ticket_code, checked_in_at, created_at, updated_at)
                VALUES (?, ?, 'going', ?, ?, 0, 0)""", (e, uid, f"tk{i}", s + 3600))
    every = {logic.profiles._week(r[0]) for r in con.execute("SELECT starts_at FROM events WHERE status = 'published' AND visibility = 'public' AND guest_host IS NULL")}
    want = logic.profiles._streak({logic.profiles._week(t) for t in logic.profiles.attended(con, uid)}, every, logic.profiles._week(logic.core.now()))
    plans = _plans(con, lambda: logic.profiles._counts(con, uid))
    got = logic.profiles._counts(con, uid)
    assert (got["streak"], got["streak_now"]) == want == (2, 2)  # weeks 3 and 6 broke it; the empty weeks since break nothing
    busy = [p for s, p in plans if "SELECT starts_at FROM events" in s]
    assert busy and "SEARCH events USING INDEX" in busy[0] and "starts_at>?" in busy[0], busy


def test_expired_holds_promote_once(env, monkeypatch):
    """11: a GET that saw an expired hold but finds it swept once it holds the lock moves no waitlist again."""
    _, cfg = env
    con = db.connect(cfg.db_path)
    calls = []
    monkeypatch.setattr(logic.seats, "promote", lambda con, e: calls.append(e))
    monkeypatch.setattr(logic.seats, "one", lambda *a: (1,))  # the lock-free look saw an expiry another request swept since
    logic.seats.sweep_holds(con)
    assert not calls and not con.in_transaction


def test_find_people_reads_a_page_together(env, con):
    c, cfg = env
    me, peer, blocked = [login(c, tg, name)["id"] for tg, name in ((7, "A"), (8, "B"), (9, "C"))]
    v = logic.Viewer(me, "user", True)
    with db.tx(con):
        skills = [r[0] for r in con.execute("SELECT id FROM skills ORDER BY id LIMIT 2")]
        for uid in (me, peer, blocked):
            logic.set_my_forum(con, logic.Viewer(uid, "user", True), {"open": True, "skills": skills})
        logic.block(con, v, blocked)
        con.executemany("""INSERT INTO asks (id, user_id, kind, title, status, created_at, expires_at)
            VALUES (?, ?, 'project', 'Project', 'live', 0, ?)""", [(i, me if i == 1 else peer, logic.now() + 3600) for i in range(1, 101)])
        con.executemany("INSERT INTO ask_skills VALUES (?, ?)", [(i, s) for i in range(1, 101) for s in skills])
        con.executemany("INSERT INTO contacts (from_id, to_id, ask_id, status, created_at) VALUES (?, ?, ?, ?, 0)",
                        [(peer, me, 1, "pending"), (blocked, me, 1, "declined"), (me, peer, 2, "declined")])
    page = logic.asks(con, v)
    assert [a["id"] for a in page] == [1, *range(100, 1, -1)]
    assert all(a["matches"] == 1 and a["author"]["skills"] == [] and len(a["skills"]) == 2 for a in page)
    assert [offer["person"]["id"] for offer in page[0]["offers"]] == [peer]
    assert all("offers" not in a and a["offered"] is None for a in page[1:-1])
    assert page[-1]["offered"] == "declined"
    assert len(_plans(con, lambda: logic.asks(con, v))) <= 8
    con.close()


def test_studio_questions_are_counted_once_for_the_list(env, con):
    """Batch counts preserve lead/club answers, deleted comments, per-reader cutoffs and the host's ownership."""
    c, cfg = env
    users = [login(c, i, name)["id"] for i, name in ((7, "Lead"), (8, "Member"), (9, "Other"))]
    with db.tx(con):
        con.executemany("""INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at)
            VALUES (?, ?, 'club', 'Synthetic club', 'S', 'x', 0)""", [(901, "perf1"), (902, "perf2")])
        con.executemany("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (?, ?, ?, 0)",
                        [(901, users[0], "head"), (901, users[1], "member"), (902, users[2], "president")])
        for i in range(21):
            eid = con.execute("""INSERT INTO events (org_id, status, title, starts_at, created_at, updated_at)
                VALUES (?, 'published', 'Synthetic event', 1, 0, 0)""", (901 if i < 20 else 902,)).lastrowid
            comments = []
            for uid, as_org, deleted in [(users[1], 0, False), (users[2], 0, False), (users[0], 0, i % 2 == 0),
                                         (users[1], int(i % 3 == 0), i % 5 == 0), (users[2], 0, False),
                                         (users[0] if i % 4 == 0 else users[1], 0, i % 7 == 0)]:
                comments.append(con.execute("""INSERT INTO comments (event_id, user_id, body, as_org, deleted_at, created_at)
                    VALUES (?, ?, 'Synthetic comment', ?, ?, 0)""", (eid, uid, as_org, 1 if deleted else None)).lastrowid)
            if i % 3:
                con.execute("INSERT INTO comment_reads (event_id, user_id, last_id) VALUES (?, ?, ?)",
                            (eid, users[0], comments[1 if i % 2 else 4]))
            if i == 20:
                cohost = eid
                con.execute("INSERT INTO event_cohosts (event_id, org_id, status, created_at) VALUES (?, 901, 'accepted', 0)", (eid,))
    v = logic.Viewer(users[0], "user", True)
    want = {r[0]: len(logic.organizing._asking(con, r[0], v.id)) for r in con.execute("SELECT id FROM events WHERE org_id = 901")}
    want[cohost] = 0
    queries = []
    con.set_trace_callback(queries.append)
    got = logic.org_events(con, v, 901)
    con.set_trace_callback(None)
    assert {e["id"]: e["questions"] for e in got} == want
    assert any(want.values())
    assert sum(s.startswith("WITH leads AS") for s in queries) == 1
    assert all(e["questions"] == 0 for e in logic.org_events(con, logic.Viewer(users[1], "user", True), 901))
    con.close()


def test_upload_waits_off_the_loop(env, con, monkeypatch):
    c, cfg = env
    login(c, 20, "pres")
    it_club(con, uid_of(con, 20))
    raw = io.BytesIO()
    Image.new("RGB", (40, 30), (200, 40, 40)).save(raw, "PNG")
    head = tma(20)
    c.get("/api/me", headers=head)  # seen_at fresh: the request's own maybe() write stays out of the way

    async def run() -> float:
        loop = asyncio.get_running_loop()
        at_write = asyncio.Event()
        release = threading.Event()
        attempt = logic.core.upload_attempt

        def upload_attempt(*args):
            loop.call_soon_threadsafe(at_write.set)
            return attempt(*args)

        def unlock():
            release.wait(1.5)  # let an event-loop regression finish so the timing assertion can report it
            con.execute("COMMIT")

        monkeypatch.setattr(logic.core, "upload_attempt", upload_attempt)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=c.app), base_url="http://t") as h:
            con.execute("BEGIN IMMEDIATE")
            holder = threading.Thread(target=unlock)
            holder.start()
            up = asyncio.create_task(h.post("/api/photos", headers=head, content=raw.getvalue()))
            t = time.monotonic()
            try:
                await asyncio.wait_for(at_write.wait(), 2)
                assert (await h.get("/healthz")).status_code == 200
                took = time.monotonic() - t
                assert con.in_transaction and not up.done()
            finally:
                release.set()
                holder.join()
                assert (await up).status_code == 200
            return took
    assert asyncio.run(run()) < 1.2  # on the loop: /healthz came only after the lock went, 1.5 s


def _steps(con, run) -> int:
    """SQLite's VM steps (in thousands) while `run` runs: rows walked, not wall time, so CI's speed doesn't matter."""
    n = [0]

    def tick():
        n[0] += 1
        return 0
    con.set_progress_handler(tick, 1000)
    try:
        run()
    finally:
        con.set_progress_handler(None, 0)
    return n[0]


def test_list_imports_seek_each_row(env, con):
    """A list import looks up each of its rows; with an index the work per row stays the same however many students
    and guests there are (it walked them all per row: 4000 rows took 2-4 s holding the write lock)."""
    _, cfg = env
    t = logic.now()
    v = logic.Viewer(con.execute("INSERT INTO users (tg_id, created_at, seen_at) VALUES (69999, 0, 0)").lastrowid, "admin", True)
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (900, 'imp', 'club', 'Imp', 'I', 'trophy_3d', 0)")
    con.execute("""INSERT INTO events (id, org_id, status, title, place, starts_at, ends_at, created_by, created_at, updated_at, published_at)
        VALUES (900, 900, 'published', 'Ball', 'Hall', ?, ?, NULL, 0, 0, 0)""", (t + 86400, t + 90000))

    def students(first: int, n: int) -> None:
        with db.tx(con):
            con.executemany("INSERT INTO users (id, tg_id, tg_first_name, created_at, seen_at) VALUES (?, ?, 'S', 0, 0)", [(i, 70000 + i) for i in range(first, first + n)])
            con.executemany("""INSERT INTO students (user_id, student_id, first_name, last_name, email, course, school, consent_version,
                consent_at, verified_at, synced_at) VALUES (?, ?, 'A', 'B', ?, 1, 'SITE', 'x', 0, 0, 0)""",
                            [(i, f"25B{100000 + i}", f"S{i}@kbtu.kz") for i in range(first, first + n)])

    def imports(k: int) -> None:
        rows = range(k * 1000, k * 1000 + 200)
        logic.memberlist.load(con, v, [["Last First", f"M{i}", f"m{i}@uni.example"] for i in rows])
        got = [{"email": f"f{i}@kbtu.kz", "student_id": f"26B{300000 + i}", "last": "B", "first": "A"} for i in rows]
        logic.account.prefill_import(con, got, f"list{k}")
        logic.account.prefill_rest_import(con, [{"email": f"o{i}@kbtu.kz", "student_id": f"26B{300000 + i}"} for i in rows], f"list{k}")
        logic.guests.door_names(con, 900, [f",Guest {k} {i}," for i in rows])

    students(10_000, 100)
    small = _steps(con, lambda: imports(1))
    students(20_000, 4000)  # forty times the students; a walk per row would be ~40 times the work
    big = _steps(con, lambda: imports(2))
    assert big < 2 * small, (small, big)


def test_a_woken_phone_never_walks_every_user(env, con):
    """One heart on a hot post wakes every open phone: what each then reads (and the credits every launch reads) stays
    the same however many people the app has. Was: the card's faces walked all users, for every phone."""
    from kbtu.logic.account import CONSENT
    t = logic.now()

    def people(first: int, n: int) -> None:
        with db.tx(con):
            con.executemany("INSERT INTO users (id, tg_id, tg_first_name, created_at, seen_at) VALUES (?, ?, 'S', 0, 0)", [(i, 70000 + i) for i in range(first, first + n)])
            con.executemany("""INSERT INTO students (user_id, student_id, first_name, last_name, email, course, school, consent_version,
                consent_at, verified_at, synced_at) VALUES (?, ?, 'A', 'B', ?, 1, 'SITE', ?, 0, 0, 0)""",
                            [(i, f"25B{100000 + i}", f"S{i}@kbtu.kz", CONSENT) for i in range(first, first + n)])
    people(10_000, 50)
    con.execute("UPDATE users SET banned_at = 1 WHERE id = 10049")
    con.execute("""INSERT INTO fchan_posts (id, user_id, body, status, tg_msg, comments, created_at, posted_at)
        VALUES (1, 10000, 'Hot words', 'live', 1, 40, ?, ?)""", (t, t))
    con.executemany("INSERT INTO fchan_comments (msg_id, post_id, user_id, at) VALUES (?, 1, ?, ?)", [(i, 10_010 + i, t - 100 + i) for i in range(40)])
    seq = live.head(con)
    con.execute("INSERT INTO fchan_hearts (post_id, user_id) VALUES (1, 10001)")
    v, got = logic.Viewer(10_002, "user", True), []
    work = {"live": lambda: got.append(live.news(con, v, seq, forum=True)), "credits": lambda: logic.credits.listing(con, v)}
    small = {k: _steps(con, lambda: [fn() for _ in range(20)]) for k, fn in work.items()}
    people(20_000, 4000)
    big = {k: _steps(con, lambda: [fn() for _ in range(20)]) for k, fn in work.items()}
    assert len(got[-1]["posts"][0]["faces"]) == logic.fchannel.FACES and got[-1] == got[0]
    assert big["live"] < 1.5 * small["live"] + 5, (small, big)
    assert big["credits"] < 4000 * 20 * 30 / 1000, (small, big)  # one plain read of users, not four lookups for each


def test_shared_cards_are_built_once_when_they_expire(monkeypatch):
    """Every card expires in the same second: one thread makes them again, the worker's others wait for that answer."""
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    found = con.execute("SELECT 1 AS id, 'a' AS title").fetchall()
    monkeypatch.setattr(logic.core, "_SHARED", {})
    built, out, gate = [], [], threading.Barrier(8)

    def build(miss):
        built.append(1)
        time.sleep(0.2)
        return {x["id"]: {"title": x["title"]} for x in miss}

    def ask():
        gate.wait()
        out.append(logic.core.shared("event", found, build))
    ts = [threading.Thread(target=ask) for _ in range(8)]
    [x.start() for x in ts]
    [x.join() for x in ts]
    assert len(built) == 1 and out == [{1: {"title": "a"}}] * 8


def test_an_edit_during_the_rebuild_is_not_lost(monkeypatch):
    """A club's new name lands while its old card is being made: that card is not kept for the next reader."""
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    found = con.execute("SELECT 1 AS id UNION SELECT 2").fetchall()
    monkeypatch.setattr(logic.core, "_SHARED", {})
    name = ["old"]

    def build(miss):
        made = {x["id"]: {"org": name[0]} for x in miss}
        if name[0] == "old":
            name[0] = "new"
            logic.core._SHARED.pop(("event", 1), None)  # what an edit does (or clear())
        return made
    logic.core.shared("event", found, build)
    assert logic.core.shared("event", found, build) == {1: {"org": "new"}, 2: {"org": "old"}}


def test_afisha_does_not_wait_to_sweep_an_expired_hold(env, con):
    """A paid event's holds run out while sign-ups keep the write lock busy: the Afisha answers at once and the hold goes
    with a later look."""
    c, cfg = env
    uid, t = login(c, 7, "Ali")["id"], logic.now()
    con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (900, 'oo', 'club', 'O', 'O', 'x', 0)")
    con.execute("""INSERT INTO events (id, org_id, status, title, place, starts_at, price, pay_to_name, pay_phone, seats, created_at, updated_at, published_at)
        VALUES (900, 900, 'published', 'Ball', 'Hall', ?, 1000, 'A B.', '+70000000000', 5, 0, 0, 0)""", (t + 86400,))
    con.execute("""INSERT INTO registrations (event_id, user_id, status, ticket_code, hold_until, created_at, updated_at)
        VALUES (900, ?, 'hold', 'tk', ?, 0, 0)""", (uid, t - 5))
    status = lambda: con.execute("SELECT status FROM registrations").fetchone()[0]  # noqa: E731
    v, other = logic.Viewer(uid, "user", True), db.connect(cfg.db_path)
    guest = logic.Viewer(login(c, 8, "Bob")["id"], "user", True)
    con.execute("BEGIN IMMEDIATE")
    began = time.monotonic()
    logic.events(other, v)
    logic.event(other, guest, 900)
    took = time.monotonic() - began
    con.execute("ROLLBACK")
    assert took < 5 < db.BUSY_MS / 1000 and status() == "hold"
    con.execute("BEGIN IMMEDIATE")
    holder = threading.Timer(0.6, lambda: con.execute("COMMIT"))  # past maybe()'s 200 ms
    holder.start()
    logic.event(other, v, 900)  # my own hold: its sheet asks once, so this look waits and tells me it's over
    holder.join()
    assert status() == "cancelled"
    other.close()
