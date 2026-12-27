from kbtu.migrations import BASE, MIGRATIONS


def test_numbers_run_one_by_one():
    """A gap or repeat would make different histories possible for the same user_version."""
    nums = [n for n, _ in MIGRATIONS]
    assert nums == list(range(BASE + 1, BASE + 1 + len(nums))), nums


def test_timetable_migrates_after_both_forum_steps(tmp_path, monkeypatch):
    from kbtu import db

    path = str(tmp_path / "upgrade.db")
    main = [(n, sql) for n, sql in MIGRATIONS if n <= 361]
    monkeypatch.setattr(db, "MIGRATIONS", main)
    db.init(path)
    con = db.connect(path)
    try:
        before = con.execute("SELECT sql FROM sqlite_master WHERE name IN ('forum_notice_state', 'fchan_posts', 'fchan_signed') ORDER BY name").fetchall()
        assert con.execute("PRAGMA user_version").fetchone()[0] == 361
        monkeypatch.setattr(db, "MIGRATIONS", MIGRATIONS)
        db.init(path)
        after = con.execute("SELECT sql FROM sqlite_master WHERE name IN ('forum_notice_state', 'fchan_posts', 'fchan_signed') ORDER BY name").fetchall()
        assert before == after
        assert con.execute("PRAGMA user_version").fetchone()[0] == MIGRATIONS[-1][0]
        assert con.execute("SELECT pending, draft FROM timetable_reads").fetchall() == []
        assert con.execute("SELECT version FROM timetable_yes").fetchall() == []
    finally:
        con.close()
