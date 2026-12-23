"""Scale budget: the forum's 5-minute hot round, a feed's first page and the nightly words wipe cost the same whatever
the forum's past holds. Each runs on a forum of old posts and comments, then on twice as many, and the SQLite work it
does (VM steps, counted by a progress handler: deterministic, unlike a clock on a shared CI runner) must not grow
with them. Was: the hot round walked every live post ever and the feed snapshot held every live post's id."""
from __future__ import annotations

from kbtu import db, logic
from test_core import env, set_clock  # noqa: F401  (env: the fixture)

F = logic.fchannel
T = 2_000_000_000 + 3 * 3600  # 11:33 in Almaty: outside the quiet hours
BATCH = 5000  # old posts per batch, three comments each


def _old(con, start: int) -> None:
    """A batch of last month's live posts and their comments, older than every window the rounds look at."""
    con.execute("BEGIN")
    con.executemany("INSERT INTO fchan_posts (id, user_id, body, status, tg_msg, created_at, posted_at) VALUES (?, ?, 'Old words', 'live', ?, ?, ?)",
                    [(p, 1 + p % 50, p, T - 40 * 86400, T - 40 * 86400) for p in range(start, start + BATCH)])
    con.executemany("INSERT INTO fchan_comments (msg_id, post_id, user_id, at, body, name) VALUES (?, ?, ?, ?, 'Agree', 'N')",
                    [(p * 4 + k, p, 1 + (p + k) % 50, T - 35 * 86400) for p in range(start, start + BATCH) for k in range(3)])
    con.execute("COMMIT")
    F.tg_words_forget(con)  # last night's wipe already ran: what follows measures a night like any other


def _steps(con, fn) -> int:
    n = [0]
    con.set_progress_handler(lambda: n.__setitem__(0, n[0] + 1), 100)
    try:
        fn()
    finally:
        con.set_progress_handler(None, 0)
    return n[0] * 100


def test_forum_rounds_do_not_grow_with_its_past(env, monkeypatch):
    _, cfg = env
    con = db.connect(cfg.db_path)
    set_clock(monkeypatch, lambda: T)
    con.executemany("INSERT INTO users (id, tg_id, can_dm, created_at, seen_at) VALUES (?, ?, 1, 0, ?)", [(u, 900_000 + u, T) for u in range(1, 51)])
    me = logic.Viewer(id=1, role="user", student=True)
    clock = [T]

    def hot():
        clock[0] += 300  # the round's own once-per-5-minutes mark
        set_clock(monkeypatch, lambda: clock[0])
        F.hot_round(con)

    work = {"hot round": hot, "feed page": lambda: F.feed_page(con, me, "new"), "words wipe": lambda: F.tg_words_forget(con)}
    _old(con, 1)
    small = {k: _steps(con, fn) for k, fn in work.items()}
    _old(con, 1 + BATCH)
    big = {k: _steps(con, fn) for k, fn in work.items()}
    # the feed's snapshot stops at FEED_DEPTH posts: both sizes are past it
    assert 2 * BATCH > F.FEED_DEPTH
    for k in work:
        assert big[k] <= small[k] * 1.2 + 2000, (k, small[k], big[k])
    con.close()
