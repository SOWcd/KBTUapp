"""The spring screen's reads: the term and catalogue, a friend's week by ids, and the plan's own start day. Invented data."""
from __future__ import annotations

import datetime as dt

from kbtu import logic
from test_core import env, set_clock, tma  # noqa: F401
from test_spring import TERM, add, enabled, login, option  # noqa: F401


def test_courses_give_the_term_and_one_row_per_code(enabled, monkeypatch):
    c, _ = enabled
    login(c, 10, 'student10')
    got = c.get('/api/spring/courses', headers=tma(10)).json()
    assert got['term'] == TERM
    assert sorted(x['code'] for x in got['courses']) == ['CS101', 'MATH101']
    assert {x['code']: x['names']['en'] for x in got['courses']}['MATH101'] == 'Catalogue Algebra'
    set_clock(monkeypatch, lambda: int(dt.datetime(2027, 8, 1, tzinfo=dt.timezone.utc).timestamp()))
    assert c.get('/api/spring/courses', headers=tma(10)).json()['term'] is None
    set_clock(monkeypatch, lambda: int(dt.datetime(2026, 11, 2, tzinfo=dt.timezone.utc).timestamp()))
    assert c.get('/api/spring/courses', headers=tma(10)).json()['term'] == TERM


def test_options_by_ids_skip_hidden_and_refuse_junk(enabled, con):
    c, _ = enabled
    login(c, 10, 'student10')
    login(c, 20, 'student20')
    a = add(c).json()['option']['id']
    b = add(c, option('CS101', 'B', day=2)).json()['option']['id']
    got = c.get('/api/spring/options', params={'term': TERM, 'ids': f'{b},{a},999'}, headers=tma(20)).json()
    assert [o['id'] for o in got['options']] == [a, b] and got['next'] is None
    con.execute('UPDATE spring_options SET hidden = 1 WHERE id = ?', (a,))
    assert [o['id'] for o in c.get('/api/spring/options', params={'term': TERM, 'ids': f'{a},{b}'}, headers=tma(20)).json()['options']] == [b]
    for junk in ['1,x', ','.join(['1'] * 9), '0', '1;2']:
        assert c.get('/api/spring/options', params={'term': TERM, 'ids': junk}, headers=tma(20)).status_code == 400


def test_plan_says_its_start_day_until_it_comes(enabled, con, monkeypatch):
    c, _ = enabled
    clock = lambda day: int(dt.datetime.combine(day, dt.time(), dt.timezone.utc).timestamp()) - logic.core.TZ
    set_clock(monkeypatch, lambda: clock(dt.date(2027, 1, 7)))
    uid = login(c, 10, 'student')['id']
    con.execute("UPDATE students SET school = 'SITE', student_id = '24B000001' WHERE user_id = ?", (uid,))
    assert c.get('/api/spring/plan', params={'term': TERM}, headers=tma(10)).json()['from'] == '2027-01-08'
    set_clock(monkeypatch, lambda: clock(dt.date(2027, 1, 8)))
    assert c.get('/api/spring/plan', params={'term': TERM}, headers=tma(10)).json()['from'] is None
