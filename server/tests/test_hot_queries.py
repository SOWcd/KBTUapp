"""Hot-query equivalence and synthetic measurements. Run only in CI; no wall-time assertions."""
from __future__ import annotations

import json
import os
import sqlite3
import time
from collections import Counter
from itertools import product

import pytest

from kbtu import logic
from kbtu.logic import daily, fchannel_feed, fchannel_mod, fchannel_streak, inbox, medals, vol_ledger
from kbtu.logic.account import move
from helpers import env, set_clock  # noqa: F401

T = 2_000_000_000
DAY = 86400
INDEXES = ('vol_expected_by_vol', 'audit_by_action', 'meta_by_prefix', 'outbox_unscrubbed', 'outbox_device_old')

# These are the previous inbox predicates. NULL why/note and overlapping reports are intentional.
OLD_REPLIES = """SELECT COUNT(*) FROM fchan_replies r JOIN fchan_posts p ON p.id = r.post_id
    WHERE r.status = 'held' AND (r.why != 'check' OR r.created_at < ?)
    OR r.status = 'hidden' AND r.why IN ('reports', 'threat', 'sexual', 'private') AND p.status = 'live'
    OR r.status = 'live' AND p.status = 'live' AND (r.note IS NOT NULL AND (r.note != 'check' OR r.created_at < ?)
        OR EXISTS (SELECT 1 FROM fchan_reply_reports x WHERE x.reply_id = r.id))"""


def previous(sql):
    if sql.startswith('SELECT (SELECT COUNT(*) FROM fchan_posts'):
        return f'SELECT COUNT(*) FROM fchan_posts WHERE {fchannel_mod.WAITING} OR {fchannel_mod.NOTED}'
    if sql.startswith('SELECT (SELECT COUNT(*) FROM fchan_replies'):
        return OLD_REPLIES
    # All other changed SELECTs only disqualify status/gone from index selection.
    for col in ('status', 'r.status', 'p.status', 'c.gone'):
        sql = sql.replace('+' + col, col)
    return sql.replace("kind IN ('android_welcome', 'app_broadcast')\n        AND ", '')


class Queries:
    def __init__(self, con, legacy=False):
        self.con, self.legacy, self.seen = con, legacy, []

    def execute(self, sql, args=()):
        self.seen.append((sql, args))
        return self.con.execute(previous(sql) if self.legacy else sql, args)

    def __getattr__(self, name):
        return getattr(self.con, name)


def without_indexes(con):
    for name in INDEXES:
        con.execute(f'DROP INDEX {name}')


def compare(con, run):
    """Actual function output before/after, with the previous SQL and previous index set."""
    con.execute('SAVEPOINT old_query')
    try:
        without_indexes(con)
        before = run(Queries(con, legacy=True))
    finally:
        con.execute('ROLLBACK TO old_query')
        con.execute('RELEASE old_query')
    q = Queries(con)
    con.execute('SAVEPOINT new_query')
    try:
        assert run(q) == before
    finally:
        con.execute('ROLLBACK TO new_query')
        con.execute('RELEASE new_query')
    return q.seen


def seed(con):
    """Only invented data; uneven visibility and sparse notes among many live rows."""
    with logic.tx(con):
        con.executemany("INSERT INTO users (id, tg_id, tg_first_name, created_at, seen_at) VALUES (?, ?, 'Synthetic', 1, ?)",
                        [(10_000 + i, 100_000 + i, T) for i in range(4000)])
        con.executemany("""INSERT INTO students (user_id, student_id, first_name, last_name, email, course, school,
            consent_version, consent_at, verified_at, synced_at) VALUES (?, ?, 'Synthetic', 'Student', ?, 2, 'SITE', ?, 1, 1, 1)""",
                        [(10_000 + i, f'S{i}', f's{i}@example.invalid', logic.CONSENT) for i in range(3500)])
        con.execute("UPDATE users SET banned_at = 1 WHERE id = 10002")
        con.execute("UPDATE users SET created_at = 0 WHERE id = 10003")
        con.execute("UPDATE students SET manual = 1 WHERE user_id = 10004")
        con.execute("UPDATE students SET consent_version = 'old' WHERE user_id = 10005")
        con.execute("INSERT INTO blocks (user_id, blocked_id, created_at) VALUES (10000, 10006, 1)")
        con.execute("INSERT INTO orgs (id, slug, kind, name, short, emoji, created_at) VALUES (90000, 'synthetic', 'club', 'Synthetic', 'S', 'x', 1)")
        con.executemany("""INSERT INTO fchan_posts (id, user_id, body, status, tg_msg, created_at, posted_at, anon, topic, org_id, note, why)
            VALUES (?, ?, 'Synthetic post', ?, ?, ?, ?, ?, ?, ?, ?, ?)""", [
                (10_000 + i, 10_000 + i % 300, 'hidden' if i % 41 == 0 else 'held' if i % 43 == 0 else 'live',
                 None if i % 47 == 0 else i + 1, T - (i % 40) * DAY, None if i % 31 == 0 else T - (i % 40) * DAY,
                 int(i % 7 == 0), 'team' if i % 17 == 0 else None, 90000 if i % 19 == 0 else None,
                 'check' if i % 101 == 0 else 'review' if i % 107 == 0 else None, 'check' if i % 2 else 'threat') for i in range(2500)])
        con.executemany("""INSERT INTO fchan_comments (msg_id, post_id, user_id, at, gone, photo_hidden)
            VALUES (?, ?, ?, ?, ?, ?)""", [(100_000 + i, 10_000 + i % 2500, 10_000 + i % 4000,
                T - (i % 40) * DAY, int(i % 13 == 0), int(i % 17 == 0)) for i in range(12000)])
        con.executemany("""INSERT INTO fchan_replies (id, post_id, body, status, tg_msg, created_at, published_at, note, why)
            VALUES (?, ?, 'Synthetic reply', ?, ?, ?, ?, ?, ?)""", [(10_000 + i, 10_000 + i % 2500,
                'hidden' if i % 41 == 0 else 'held' if i % 43 == 0 else 'live', None if i % 47 == 0 else 200_000 + i,
                T - (i % 40) * DAY, None if i % 31 == 0 else T - (i % 40) * DAY,
                'check' if i % 101 == 0 else 'review' if i % 107 == 0 else None, 'check' if i % 2 else 'reports') for i in range(3000)])
        con.executemany('INSERT INTO fchan_signed (reply_id, user_id, anon, nick_a, nick_n, org_id) VALUES (?, ?, ?, ?, ?, ?)',
                        [(10_000 + i, 10_000 + i % 4000, int(i % 7 == 0), i % 3, i % 5, 90000 if i % 19 == 0 else None)
                         for i in range(3000) if i % 11])  # unsigned anonymous-author replies have no signed row
        con.executemany('INSERT INTO fchan_reply_reports (reply_id, user_id, at) VALUES (?, ?, ?)',
                        [(10_000 + i, uid, T) for i in range(0, 3000, 107) for uid in (10000, 10001)])
        con.executemany("INSERT INTO audit_log (action, target, data, at) VALUES (?, 'synthetic', ?, ?)",
                        [('reveal_anon' if i % 997 == 0 else 'appeal_reveal' if i % 991 == 0 else 'checkin_hand' if i % 101 == 0 else 'synthetic',
                          json.dumps({'anon': i % 2, 'who': 'u10000'}), T - i) for i in range(10000)])
        con.executemany('INSERT INTO meta (key, value) VALUES (?, ?)',
                        [(f'rate:99999:{i}', '1') for i in range(75000)])
        con.executemany('INSERT INTO meta (key, value) VALUES (?, ?)', [
            ('evdel:90000', json.dumps({'due': T + DAY})), ('EVDEL:90001', json.dumps({'due': T + DAY})),
            ('evdel;', 'boundary'), ('subj:10000:1', '1'), ('SUBJ:10000:2', '1'),
            ('fsearch:10000:1', '1'), ('flook:10000:bad', '1'), ('qrshow:90000:10000', '1'),
            ('rate:10000:1', '1'), ('RATE:10000:2', '1'), ('rate:100000:3', '1')])
        con.executemany("INSERT INTO vol_people (id, org_id, name, created_at) VALUES (?, 90000, 'Synthetic', 1)",
                        [(90_000 + i,) for i in range(300)])
        con.executemany("INSERT INTO qr_sessions (id, org_id, title, pin_hash, started_at, ended_at, created_at) VALUES (?, 90000, 'Synthetic', ?, ?, ?, ?)",
                        [(90_000 + i, f'synthetic{i}', T - (i + 2) * DAY, T - (i + 1) * DAY, T - 40 * DAY) for i in range(20)])
        con.executemany('INSERT INTO vol_meets (session_id, org_id, team, expected_n, created_at) VALUES (?, 90000, 1, 300, 1)',
                        [(90_000 + i,) for i in range(20)])
        con.executemany('INSERT INTO vol_expected (session_id, vol_id) VALUES (?, ?)',
                        [(90_000 + i, 90_000 + j) for i in range(20) for j in range(300)])
        con.executemany('INSERT INTO vol_shifts (session_id, vol_id, in_at, out_at) VALUES (?, ?, ?, ?)',
                        [(90_000 + i, 90_000 + j, T - (i + 2) * DAY, T - (i + 1) * DAY) for i in range(20) for j in range(100)])
        con.executemany("INSERT INTO bot_outbox (user_id, kind, ref, payload, send_after, sent_at, error) VALUES (10000, ?, ?, ?, ?, ?, ?)", [
            ('android_welcome' if i % 101 == 0 else 'app_broadcast' if i % 103 == 0 else 'synthetic', str(i),
             '{"p":1}' if i % 103 == 0 else '{"text":"synthetic"}' if i % 97 == 0 else '{}',
             T - (i % 120) * DAY, None if i % 7 == 0 else T - DAY, 'synthetic' if i % 11 == 0 else None) for i in range(200000)])


def measure(con, sql, args):
    plan = '; '.join(r[3] for r in con.execute('EXPLAIN QUERY PLAN ' + sql, args))
    samples = []
    for i in range(41):
        con.execute('SAVEPOINT timed_query')
        try:
            start = time.perf_counter_ns()
            con.execute(sql, args).fetchall()
            if i:  # first execution warms this plan; rollback is outside the measurement
                samples.append((time.perf_counter_ns() - start) / 1e6)
        finally:
            con.execute('ROLLBACK TO timed_query')
            con.execute('RELEASE timed_query')
    return plan.replace('|', '/'), sum(samples) / len(samples)


@pytest.mark.parametrize('analyzed', [False, True])
def test_results_and_plans(env, con, monkeypatch, analyzed):
    set_clock(monkeypatch, lambda: T)
    monkeypatch.setattr(inbox, 'now', lambda: T)
    monkeypatch.setattr(vol_ledger, 'now', lambda: T)
    seed(con)
    if analyzed:
        con.execute('ANALYZE')
    statements = []
    ids = list(range(10000, 10030))
    statements += [('Forum days (30 authors)', sql, args) for sql, args in compare(con,
        lambda c: [tuple(r) for r in c.execute(fchannel_streak._DAYS, {'ids': json.dumps(ids), 'consent': logic.CONSENT})])]
    statements += [('Faces (50 posts)', sql, args) for sql, args in compare(con,
        lambda c: fchannel_feed._faces(c, 10000, list(range(10000, 10050)))) if sql.startswith('WITH said')]
    statements += [('Volunteer misses (one person)', sql, args) for sql, args in compare(con,
        lambda c: [tuple(r) for r in vol_ledger._missed(c, 90000, 90100)])]
    assert vol_ledger._missed(con, 90000, 90100)
    compare(con, lambda c: [tuple(r) for r in vol_ledger._missed(c, 90000)])  # complete ledger too
    statements += [('Inbox ' + ('posts' if 'FROM fchan_posts WHERE' in sql else 'replies'), sql, args)
                   for sql, args in compare(con, lambda c: inbox.count(c, logic.Viewer(10000, 'moderator', True)))
                   if sql.startswith('SELECT (SELECT COUNT(*) FROM fchan_')]
    assert inbox.count(con, logic.Viewer(10000, 'user', True)) == 0
    compare(con, lambda c: inbox.count(c, logic.Viewer(10000, 'moderator', True), forum=False))
    statements += [('Revealed', sql, args) for sql, args in compare(con, fchannel_mod.revealed)]
    statements += [('Activist posts', sql, args) for sql, args in compare(con, lambda c: medals._activist_posts(c, 10000))]
    # Unchanged statements whose access paths change with the migration.
    for name, sql, args in [
        ('events_gone', "SELECT key, value FROM meta WHERE key LIKE 'evdel:%'", ()),
        ('sweep_counters', "SELECT key FROM meta WHERE key LIKE 'subj:%' OR key LIKE 'fsearch:%' OR key LIKE 'flook:%'", ()),
        ('delete_me prefix', 'SELECT key FROM meta WHERE key LIKE ?', ('rate:10000:%',)),
        ('delete_me QR suffix', 'SELECT key FROM meta WHERE key LIKE ?', ('qrshow:%:10000',)),
        ('delete_me audit candidates', "SELECT id FROM audit_log WHERE action IN ('checkin_hand', 'checkin_unhand') AND json_extract(data, '$.who') = ?", ('u10000',)),
    ]:
        compare(con, lambda c: Counter(tuple(r) for r in c.execute(sql, args)))
        statements.append((name, sql, args))
    # Compare every surviving outbox field after the real cleanup, not only row counts.
    def retained(c):
        daily._forget_old(c)
        return [tuple(r) for r in c.execute('SELECT * FROM bot_outbox ORDER BY id')]
    statements += [('Outbox scrub' if sql.startswith('UPDATE') else 'Device retention', sql, args)
                   for sql, args in compare(con, retained)
                   if sql.startswith('UPDATE bot_outbox SET payload') or sql.startswith('DELETE FROM bot_outbox WHERE kind IN')]
    counts = {table: con.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0] for table in (
        'users', 'students', 'fchan_posts', 'fchan_comments', 'fchan_replies', 'fchan_signed', 'audit_log', 'meta',
        'vol_people', 'vol_meets', 'vol_expected', 'vol_shifts', 'bot_outbox')}
    report = [f'\nHot queries: SQLite {sqlite3.sqlite_version}; ANALYZE={analyzed}; mean of 40 warm runs, invented rows only.',
              'Rows used: ' + json.dumps(counts, sort_keys=True),
              '| Query | Plan before | ms before | Plan after | ms after |', '| --- | --- | ---: | --- | ---: |']
    for name, sql, args in statements:
        con.execute('SAVEPOINT old_plan')
        try:
            without_indexes(con)
            bp, bt = measure(con, previous(sql), args)
        finally:
            con.execute('ROLLBACK TO old_plan')
            con.execute('RELEASE old_plan')
        ap, at = measure(con, sql, args)
        report.append(f'| {name} | {bp} | {bt:.3f} | {ap} | {at:.3f} |')
    # xdist captures stdout on success; a job summary keeps the evidence accessible without another workflow.
    if dest := os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(dest, 'a') as out:
            out.write('\n'.join(report) + '\n')
    print('\n'.join(report))


def test_old_meetup_scans_still_guard_account_moves(env, con, monkeypatch):
    """No retention promise makes old scans disposable: account recovery still reads their existence."""
    set_clock(monkeypatch, lambda: T)
    uid = con.execute('INSERT INTO users (tg_id, created_at, seen_at) VALUES (987654, 1, 1)').lastrowid
    sid = con.execute("INSERT INTO qr_sessions (title, pin_hash, started_at, ended_at, created_at, meetup) VALUES ('Synthetic', 'old-meetup', ?, ?, ?, 1)",
                      (T - 200 * DAY, T - 199 * DAY, T - 201 * DAY)).lastrowid
    con.execute("INSERT INTO qr_meet_scans (session_id, user_id, scanned_at, phase) VALUES (?, ?, ?, 'out')", (sid, uid, T - 200 * DAY))
    assert move.holds(con, uid, fold=False) == 'qr_meet_scans'
    daily._forget_old(con)
    assert move.holds(con, uid, fold=False) == 'qr_meet_scans'
    assert move.holds(con, uid, fold=True) is None


def test_device_index_accepts_malformed_historical_payload(env, con):
    """An index migration must not parse JSON; the outbox handles malformed messages itself."""
    uid = con.execute('INSERT INTO users (tg_id, created_at, seen_at) VALUES (987654, 1, 1)').lastrowid
    con.execute('DROP INDEX outbox_device_old')
    for payload in ('{', '[]', 'null'):
        con.execute("INSERT INTO bot_outbox (user_id, kind, ref, payload, send_after) VALUES (?, 'app_broadcast', ?, ?, 1)",
                    (uid, payload, payload))
    from kbtu.migrations import MIGRATIONS
    sql = next(sql for _, sql in MIGRATIONS if 'CREATE INDEX outbox_device_old ' in sql)
    statement = next(s for s in sql.split(';') if 'CREATE INDEX outbox_device_old ' in s)
    con.execute(statement)
    assert con.execute("SELECT COUNT(*) FROM bot_outbox WHERE kind = 'app_broadcast'").fetchone()[0] == 3


def test_inbox_nulls_duplicate_reports_and_cutoff(env, con, monkeypatch):
    monkeypatch.setattr(inbox, 'now', lambda: T)
    uid = con.execute('INSERT INTO users (tg_id, created_at, seen_at) VALUES (987654, 1, 1)').lastrowid
    other = con.execute('INSERT INTO users (tg_id, created_at, seen_at) VALUES (987655, 1, 1)').lastrowid
    with logic.tx(con):
        parents = [con.execute("INSERT INTO fchan_posts (user_id, body, status, created_at) VALUES (?, 'Synthetic parent', ?, 1)",
                               (uid, status)).lastrowid for status in ('live', 'hidden', 'gone')]
        for status, why, note, delta in product(('held', 'hidden', 'live', 'gone'), (None, 'queue', 'check', 'reports', 'threat'), (None, 'check', 'review'), (-1, 0, 1)):
            at = T - logic.fchannel.CHECK_OVER + delta
            pid = con.execute('''INSERT INTO fchan_posts (user_id, body, status, why, note, created_at, tg_msg)
                VALUES (?, 'Synthetic', ?, ?, ?, ?, 1)''', (uid, status, why, note, at)).lastrowid
            for parent in parents:
                rid = con.execute('''INSERT INTO fchan_replies (post_id, body, status, why, note, created_at, tg_msg)
                    VALUES (?, 'Synthetic', ?, ?, ?, ?, 1)''', (parent, status, why, note, at)).lastrowid
                if note == 'review':
                    con.executemany('INSERT INTO fchan_reply_reports (reply_id, user_id, at) VALUES (?, ?, ?)', [(rid, u, T) for u in (uid, other)])
            if note == 'review':
                con.execute("INSERT INTO reports (reporter_id, target, target_id, reason, created_at) VALUES (?, 'fpost', ?, 'spam', ?)", (other, pid, T))
    assert inbox.count(con, logic.Viewer(uid, 'moderator', True)) > 0
    compare(con, lambda c: inbox.count(c, logic.Viewer(uid, 'moderator', True)))
