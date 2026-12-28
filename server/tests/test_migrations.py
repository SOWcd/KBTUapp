from kbtu.migrations import BASE, MIGRATIONS


def test_numbers_run_one_by_one():
    """A gap or repeat would make different histories possible for the same user_version."""
    nums = [n for n, _ in MIGRATIONS]
    assert nums == list(range(BASE + 1, BASE + 1 + len(nums))), nums


def test_spring_migration_preserves_two_hundred_timetables():
    """CI-only functional coverage on 6,000 synthetic rows; this is not a production timing benchmark."""
    import sqlite3
    from kbtu.db import SCHEMA
    con = sqlite3.connect(':memory:')
    try:
        con.execute('PRAGMA foreign_keys = ON')
        con.executescript(SCHEMA)
        for version, sql in MIGRATIONS:
            if version < 368:
                con.executescript(sql)
        con.executemany('INSERT INTO users (id, tg_id, created_at, seen_at) VALUES (?, ?, 0, 0)',
                        [(i, i) for i in range(1, 201)])
        con.executemany("""INSERT INTO schedule_classes (user_id, weekday, begins, ends, subject, term)
            VALUES (?, ?, ?, ?, 'Synthetic course', '2026-fall')""",
                        [(i, day, f'{hour:02}:00', f'{hour:02}:50') for i in range(1, 201) for day in range(1, 7) for hour in range(9, 14)])
        before = con.execute('SELECT * FROM schedule_classes ORDER BY id').fetchall()
        con.executescript('BEGIN;\n' + dict(MIGRATIONS)[368] + '\nCOMMIT;')
        after = con.execute('SELECT * FROM schedule_classes ORDER BY id').fetchall()
        assert len(after) == 6000 and [r[:-1] for r in after] == before
        assert {r[-1] for r in after} == {0}
        assert con.execute("SELECT 1 FROM sqlite_master WHERE name = 'schedule_classes_term'").fetchone()
        assert not con.execute('PRAGMA foreign_key_check').fetchall()
    finally:
        con.close()
