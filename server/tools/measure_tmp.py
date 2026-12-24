"""Temporary: rows walked, time and plans of the busiest hour's reads (removed before merge)."""
import random, sys, tempfile, threading, time
from pathlib import Path
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import loadtest
from kbtu import db, live, logic
from kbtu.logic import chess, core, fchannel_hot, medals_board, receipts, web_auth  # noqa
from kbtu.logic.account import CONSENT

path = str(Path(tempfile.mkdtemp()) / "m.db")
rnd, now = random.Random(7), int(time.time())
users, upcoming, orgs, posts = loadtest.seed(path, 5000, rnd)
con = db.connect(path)
print("sqlite", __import__("sqlite3").sqlite_version)
with db.tx(con):
    con.execute("UPDATE students SET consent_version = ?", (CONSENT,))
    con.execute("UPDATE users SET show_board = 1")
    con.executemany("INSERT INTO fchan_posts (id, user_id, body, status, tg_msg, comments, created_at, posted_at) VALUES (?, ?, 'Words', 'live', ?, ?, ?, ?)",
                    [(p, p, p, 200 if p == 300 else 5, now - 86400, now - 86400) for p in range(1, 301)])
    n = 0
    for p in range(1, 301):
        for _ in range(200 if p == 300 else 5):
            n += 1
            con.execute("INSERT INTO fchan_comments (msg_id, post_id, user_id, at, body, name) VALUES (?, ?, ?, ?, 'x', 'n')", (n, p, rnd.choice(users), now - rnd.randint(0, 3000) - (0 if p == 300 else 2 * 86400)))
    con.executemany("INSERT INTO fchan_hearts (post_id, user_id) VALUES (300, ?)", [(u,) for u in users[:300]])
    for i in range(200):
        r = con.execute("INSERT INTO fchan_replies (post_id, body, status, created_at) VALUES (300, 'reply', 'live', ?)", (now - 100,)).lastrowid
        con.execute("INSERT INTO fchan_signed (reply_id, user_id) VALUES (?, ?)", (r, rnd.choice(users)))
    codes = [c for c, *_ in logic.profiles.ACHIEVEMENTS if c != "sponsor"]
    con.executemany("INSERT INTO achievement_levels (user_id, code, level, reached_at) VALUES (?, ?, 1, ?)", [(u, c, now) for u in users for c in rnd.sample(codes, 5)])
    con.executemany("INSERT INTO achievement_levels (user_id, code, level, reached_at) VALUES (?, 'sponsor', 1, ?)", [(u, now) for u in users[:20]])
    con.executemany("INSERT INTO donations (user_id, source, status, amount, consent, created_at) VALUES (?, 'receipt', 'confirmed', 1000, 'dn2', ?)", [(u, now) for u in users[:20]])
    con.executemany("INSERT INTO credits (tg_id, kind, ru, kk, en, shipped_on, created_at) VALUES (?, 'idea', 'a', 'a', 'a', '2026-12-01', 0)", [(10_000_000 + u,) for u in users[:200]])
    con.executemany("INSERT INTO credit_consents (user_id, show, version, at) VALUES (?, 1, ?, 0)", [(u, logic.credits.CONSENT) for u in users[:200]])
    con.executemany("INSERT OR IGNORE INTO friend_invites (from_id, to_id, event_id, created_at) VALUES (?, ?, ?, 0)", [(rnd.choice(users), rnd.choice(users), rnd.randint(1, 400)) for _ in range(5000)])
    f = con.execute("INSERT INTO files (sha256, kind, mime, bytes, path, created_at) VALUES ('x', 'receipt', 'image/webp', 1, 'x', 0)").lastrowid
    con.executemany("INSERT INTO receipts (registration_id, file_id, via, amount, recipient_name, paid_at, created_at) VALUES (?, ?, 'app', 1000, 'A B.', ?, 0)", [(i, f, now - i) for i in range(1, 3001)])
con.execute("ANALYZE")
core.CALLER.set({"student": True})
V = lambda u: logic.Viewer(u, "user", True)  # noqa: E731


def measure(name, fn, times=15, plans=True):
    q = []
    con.set_trace_callback(q.append)
    fn()
    con.set_trace_callback(None)
    n = [0]
    con.set_progress_handler(lambda: n.__setitem__(0, n[0] + 1), 100)
    fn()
    con.set_progress_handler(None, 0)
    took = []
    for _ in range(times):
        t = time.perf_counter()
        fn()
        took.append(time.perf_counter() - t)
    writes = sum(s.lstrip().startswith("BEGIN IMMEDIATE") for s in q)
    print(f"MEASURE {name}: {n[0] * 100} steps, {sorted(took)[times // 2] * 1000:.2f} ms, {len(q)} statements, {writes} write tx")
    for s in q if plans else []:
        if s.lstrip().upper().startswith(("SELECT", "WITH", "INSERT OR IGNORE INTO BOT_OUTBOX")):
            p = [r[3] for r in con.execute("EXPLAIN QUERY PLAN " + s)]
            if bad := [x for x in p if x.startswith("SCAN") and "json_each" not in x and "CONSTANT" not in x]:
                print("   ", bad, "|", " ".join(s.split())[:130])


seq = live.head(con)
con.execute("INSERT INTO fchan_hearts (post_id, user_id) VALUES (300, 4000)")
k = [0]
def who():
    k[0] += 1
    return V(1000 + k[0])
measure("live wake after one heart (one phone)", lambda: live.news(con, who(), seq, forum=True), 200)
measure("live nothing new", lambda: live.news(con, who(), live.head(con), forum=True), 200)
measure("feed page, first open", lambda: logic.fchannel.feed_page(con, who(), "new"), 50)
measure("awards ranking", lambda: logic.profiles.medal_ranking(con, V(5)))
measure("credits", lambda: logic.credits.listing(con, V(5)))
measure("sponsors", lambda: logic.donations.listing(con))
measure("rarity (once a minute)", lambda: (logic.profiles._RARITY.__setitem__(0, 0), logic.profiles._rarity(con)))
measure("streak board (every 3 min)", lambda: (medals_board.board_changed(), medals_board._ranked(con)))
measure("friend invite lookup", lambda: con.execute("SELECT from_id FROM friend_invites WHERE event_id = 5 AND to_id = 7 ORDER BY created_at LIMIT 1").fetchone(), 200)
measure("same minute", lambda: receipts._same_minute(con, {"paid_at": now, "amount": 1000, "recipient": "A B."}), 200)
measure("userpics scan", lambda: con.execute("""SELECT id FROM users WHERE tg_photo_url IS NOT NULL AND (tg_photo_src IS NOT tg_photo_url
    OR (seen_at >= ? AND (tg_photo_at IS NULL OR tg_photo_at < ?))) ORDER BY tg_photo_src IS NOT tg_photo_url DESC LIMIT 5""", (now, now)).fetchall(), 100)
def hot():
    with db.tx(con):
        con.execute("DELETE FROM bot_outbox WHERE kind LIKE 'fch%'")
        fchannel_hot._queue(con, now)
measure("hot round under the write lock", hot, 5)
def cold(fn):
    return lambda: (core._SHARED.clear(), fn())
measure("events, cache cold", cold(lambda: logic.events(con, V(5))), plans=False)
measure("events, cache warm", lambda: logic.events(con, V(5)), plans=False)
measure("orgs, cache cold", cold(lambda: logic.orgs(con, V(5))), plans=False)
measure("orgs, cache warm", lambda: logic.orgs(con, V(5)), plans=False)

# a worker's 16 threads at the moment its shared cards expire
made, real = [0], core._event_parts
def counted(*a):
    made[0] += 1
    return real(*a)
core._event_parts = counted
cons = [db.connect(path) for _ in range(16)]
for c in cons:
    logic.events(c, V(5))
def burst():
    core._SHARED.clear(); made[0] = 0
    gate = threading.Barrier(16)
    def one(c):
        core.CALLER.set({"student": True}); gate.wait(); logic.events(c, V(5))
    ts = [threading.Thread(target=one, args=(c,)) for c in cons]
    t = time.perf_counter()
    [x.start() for x in ts]; [x.join() for x in ts]
    return time.perf_counter() - t
took = sorted(burst() for _ in range(7))[3]
warm = []
for _ in range(7):
    made[0] = 0
    ts = [threading.Thread(target=lambda c=c: (core.CALLER.set({'student': True}), logic.events(c, V(5)))) for c in cons]
    t = time.perf_counter(); [x.start() for x in ts]; [x.join() for x in ts]; warm.append(time.perf_counter() - t)
burst()
print(f"MEASURE the same 16 with the cache warm: {sorted(warm)[3] * 1000:.0f} ms")
print(f"MEASURE 16 threads open the Afisha as its cache expires: {took * 1000:.0f} ms, built {made[0]} times")
