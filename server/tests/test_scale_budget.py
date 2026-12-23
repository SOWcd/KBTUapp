"""Scale budget: the forum's 5-minute hot round, a feed's first page and the nightly words wipe cost the same whatever
the forum's past holds, and a Gallery page whatever the Gallery holds. Each runs on its rows, then on twice as many,
and the SQLite work it does (VM steps, counted by a progress handler: deterministic, unlike a clock on a shared CI
runner) must not grow with them. Was: the hot round walked every live post ever, the feed snapshot held every live
post's id and a Gallery page read every photo."""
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


PHOTOS = 3000  # album photos per batch, and as many Gallery posts of no event


def _photos(con, oid: int, start: int) -> None:
    """A batch of uploads, newer than the last: album photos (one in each ten also in a second album) and plain posts."""
    con.execute("BEGIN")
    events = [con.execute("""INSERT INTO events (org_id, status, title, place, emoji, color, starts_at, created_at, updated_at)
        VALUES (?, 'published', 'Open', 'Hall', 'crown_3d', '#123456', ?, 0, 0)""", (oid, T - 86400)).lastrowid for _ in range(PHOTOS // 50)]
    fids = range(start, start + 2 * PHOTOS)
    con.executemany("""INSERT INTO files (id, sha256, kind, mime, bytes, path, owner_id, created_at)
        VALUES (?, ?, 'event_photo', 'image/webp', 1, ?, ?, ?)""", [(f, f"s{f}", f"p{f}", 1 + f % 50, T) for f in fids])
    album, plain = fids[::2], fids[1::2]
    con.executemany("INSERT INTO event_photos (event_id, file_id, sort, added_by) VALUES (?, ?, 1, ?)",
                    [(events[i // 50], f, 1 + f % 50) for i, f in enumerate(album)]
                    + [(events[(i // 50 + 1) % len(events)], f, 1 + f % 50) for i, f in enumerate(album) if i % 10 == 0])
    con.executemany("INSERT INTO gallery_photos (file_id, user_id, created_at, topic) VALUES (?, ?, ?, ?)",
                    [(f, 1 + f % 50, T, logic.gallery.TOPICS[f % 4]) for f in plain])
    con.execute("COMMIT")


def test_gallery_page_does_not_grow_with_the_gallery(env, monkeypatch):
    """A page past the first reads about a page of each kind, not every photo. Was: both kinds whole, then the page mark."""
    _, cfg = env
    con = db.connect(cfg.db_path)
    set_clock(monkeypatch, lambda: T)
    monkeypatch.setattr(logic.gallery, "MODE", "all")
    con.executemany("INSERT INTO users (id, tg_id, can_dm, created_at, seen_at) VALUES (?, ?, 1, 0, ?)", [(u, 900_000 + u, T) for u in range(1, 51)])
    con.execute("INSERT INTO blocks (user_id, blocked_id, created_at) VALUES (1, 2, 0)")
    oid = logic.create_org(con, None, "Chess Club", "CC", "crown_3d", True)
    me = logic.Viewer(id=1, role="user", student=True)
    mark = [0]

    def page(topic):
        return lambda: logic.gallery.feed(con, me, before=mark[0], topic=topic)

    work = {t or "all": page(t) for t in (None, "events", "campus")}
    _photos(con, oid, 1)
    mark[0] = 1 + 2 * PHOTOS  # the next page down from the newest
    assert len(logic.gallery.feed(con, me, before=mark[0])["photos"]) == logic.gallery.PAGE
    small = {k: _steps(con, fn) for k, fn in work.items()}
    _photos(con, oid, 1 + 2 * PHOTOS)
    mark[0] = 1 + 4 * PHOTOS
    big = {k: _steps(con, fn) for k, fn in work.items()}
    for k in work:
        assert big[k] <= small[k] * 1.2 + 2000, (k, small[k], big[k])
    con.close()
