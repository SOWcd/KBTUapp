import sqlite3

import pytest

from kbtu import db
from kbtu.logic.seats import notify_many
from kbtu.migrations import MIGRATIONS
from helpers import env, login  # noqa: F401  (env: the fixture)

# Statements that run under the write lock (sweeps, cancels, account deletion): each must read an index, not the table.
HOT = [
    "SELECT COUNT(*) FROM bot_outbox WHERE kind = ? AND ref = ?",
    "SELECT COUNT(*) FROM bot_outbox WHERE kind = ? AND send_after > ?",
    "DELETE FROM bot_outbox WHERE kind = 'remind_2h' AND ref LIKE ? AND sent_at IS NULL",
    """DELETE FROM bot_outbox WHERE (kind IN ('tgc_removed', 'tgc_confirmed', 'tgc_back', 'tgc_delete_failed') OR kind = 'tgc_report_ok' AND ref LIKE 'ro:%')
        AND CAST(substr(ref, 4) AS INTEGER) NOT IN (SELECT id FROM tgc_comments)""",
    "DELETE FROM tgc_comments WHERE created_at < ? AND status != 'deleting'",
    "SELECT 1 FROM tgc_comments WHERE (status IN ('open', 'queued') OR review = 1) AND (status = 'queued' OR review = 1) AND decided_at > ?",
    "SELECT COUNT(*) FROM tgc_comments WHERE (status IN ('open', 'queued') OR review = 1) AND (status = 'queued' OR review = 1)",
    "DELETE FROM post_reads WHERE user_id = ?",
    "UPDATE registrations SET checked_in_by = NULL WHERE checked_in_by = ?",
]


def test_hot_statements_use_an_index(tmp_path):
    """bot_outbox and tgc_comments are never pruned whole: a table scan under the write lock grows with every message."""
    path = str(tmp_path / "s.db")
    db.init(path)
    con = sqlite3.connect(path)
    for q in HOT:
        plan = [r[3] for r in con.execute("EXPLAIN QUERY PLAN " + q, (1,) * q.count("?"))]
        assert not [p for p in plan if p.startswith("SCAN ") and "USING" not in p], (q, plan)


def test_failing_migration_keeps_one_copy(tmp_path, monkeypatch):
    """A failing step makes the worker restart and migrate again: the copy before it is replaced, never piled up."""
    path = str(tmp_path / "s.db")
    db.init(path)
    version = MIGRATIONS[-1][0]
    monkeypatch.setattr(db, "MIGRATIONS", [*MIGRATIONS, (version + 1, "SELECT no_such_function();")])
    for _ in range(3):
        with pytest.raises(sqlite3.OperationalError):
            db.init(path)
    assert [p.name for p in tmp_path.glob("s.db.v*.bak")] == [f"s.db.v{version}.bak"]
    assert sqlite3.connect(path).execute("PRAGMA user_version").fetchone()[0] == version  # the live file as it was


def test_notify_many(env, con):
    """One statement queues a message per selected person, once each (the outbox's unique key), with the payload."""
    c, _ = env
    a, b = login(c, 61, "ann"), login(c, 62, "bob")
    sel = "SELECT id AS user_id FROM users WHERE id IN (?, ?)"
    notify_many(con, "broadcast", "post:1", sel, a["id"], b["id"], payload='{"x": 1}')
    notify_many(con, "broadcast", "post:1", sel, a["id"], b["id"])
    assert sorted(tuple(r) for r in con.execute("SELECT user_id, payload FROM bot_outbox WHERE kind = 'broadcast'")) == \
        [(a["id"], '{"x": 1}'), (b["id"], '{"x": 1}')]
