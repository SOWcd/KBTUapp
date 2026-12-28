"""Spring builder: real HTTP gates, private ownership, atomic apply, and operator import. Synthetic data only."""
from __future__ import annotations

import base64
import copy
import dataclasses
import datetime as dt
import json

import pytest
from fastapi.testclient import TestClient

from kbtu import admin_spring, app, config, logic, portal
from kbtu.logic import spring
from test_core import BOT, env, login, set_clock, tma  # noqa: F401

TERM = '2027-spring'


def option(code='MATH101', group='A', *, day=1, begins='09:00', ends='10:00'):
    return {'term': TERM, 'code': code, 'subject': 'Imaginary Algebra', 'group': group, 'consent': spring.CONSENT,
            'meetings': [{'weekday': day, 'begins': begins, 'ends': ends, 'kind': 'lecture', 'room': '305', 'teacher': 'Teacher Example'}]}


@pytest.fixture
def enabled(env, monkeypatch):
    _, cfg = env
    set_clock(monkeypatch, lambda: int(dt.datetime(2026, 12, 28, tzinfo=dt.timezone.utc).timestamp()))
    cfg = dataclasses.replace(cfg, enable_spring_builder=True)
    with TestClient(app.create(cfg)) as c:
        yield c, cfg


def add(c, payload=None, user=10):
    return c.post('/api/spring/options', headers=tma(user), json=payload or option())


def save(c, ids, *, subjects=None, spare=None, user=10):
    return c.put('/api/spring/plan', params={'term': TERM}, headers=tma(user),
                 json={'subjects': subjects or ['MATH101'], 'main': ids, 'spare': spare or [], 'consent': spring.CONSENT})


def test_add_duplicate_group_and_no_author(enabled, con):
    c, _ = enabled
    first = login(c, 10, 'ali')
    login(c, 20, 'bob')
    body = option()
    body['meetings'].append({**body['meetings'][0], 'kind': 'practice', 'weekday': 3})
    r = add(c, body)
    assert r.status_code == 200, r.text
    got = r.json()
    assert got['created'] and len(got['option']['meetings']) == 2
    again = copy.deepcopy(body)
    again.update(code='math101', group=' a ', subject='Alternate wording')
    again['meetings'].reverse()
    again['meetings'][0]['teacher'] = 'teacher example'
    duplicate = add(c, again, 20).json()
    assert duplicate == {'created': False, 'option': got['option']}
    assert con.execute('SELECT author_id FROM spring_options').fetchone()[0] == first['id']
    listed = c.get('/api/spring/options', params={'term': TERM}, headers=tma(20)).json()
    assert listed == {'options': [got['option']], 'next': None}
    assert set(got['option']) == {'id', 'term', 'code', 'subject', 'group', 'meetings'}
    assert c.get('/api/spring/options', params={'term': TERM, 'code': 'OTHER'}, headers=tma(20)).json()['options'] == []


def test_wrong_distinct_people_hide_and_cannot_repost(enabled, con):
    c, _ = enabled
    for tg, name in [(10, 'ali'), (20, 'bob'), (30, 'cat'), (40, 'dan')]:
        login(c, tg, name)
    oid = add(c).json()['option']['id']
    def report(tg):
        return c.post(f'/api/spring/options/{oid}/wrong', headers=tma(tg), json={'consent': spring.CONSENT})
    assert report(10).status_code == 400
    assert report(20).json() == {'reported': True, 'hidden': False}
    assert report(20).json() == {'reported': True, 'hidden': False}
    assert report(30).json()['hidden'] is False
    assert report(40).json()['hidden'] is True
    assert con.execute('SELECT COUNT(*) FROM spring_reports').fetchone()[0] == 3
    assert c.get('/api/spring/options', params={'term': TERM}, headers=tma(10)).json()['options'] == []
    assert add(c, user=20).json() == {'error': 'conflict', 'message': 'hidden'}


def test_caps_rolling_day_and_idempotency(enabled, con, monkeypatch):
    c, _ = enabled
    login(c, 10, 'ali')
    login(c, 20, 'bob')
    monkeypatch.setattr(spring, 'ADD_DAY', 2)
    monkeypatch.setattr(spring, 'REPORT_DAY', 1)
    a, b = add(c).json()['option']['id'], add(c, option(group='B')).json()['option']['id']
    assert add(c, option(group='C')).status_code == 429
    assert add(c).json()['created'] is False
    report = lambda oid: c.post(f'/api/spring/options/{oid}/wrong', headers=tma(20), json={'consent': spring.CONSENT})
    assert report(a).status_code == 200
    assert report(a).status_code == 200
    assert report(b).status_code == 429
    con.execute('UPDATE spring_options SET created_at = created_at - 86401')
    con.execute('UPDATE spring_reports SET created_at = created_at - 86401')
    assert add(c, option(group='C')).status_code == 200
    assert report(b).status_code == 200


def test_off_absent_before_auth_or_body(env):
    c, cfg = env
    assert cfg.enable_spring_builder is False
    for method, path in [('GET', '/options'), ('POST', '/options'), ('POST', '/options/1/wrong'), ('GET', '/plan'),
                         ('PUT', '/plan'), ('POST', '/apply'), ('GET', '/export')]:
        r = c.request(method, '/api/spring' + path, content='not json', headers={'Content-Type': 'application/json'})
        assert r.status_code == 404, (path, r.text)
    assert 'springBuilder' in c.get('/api/me', headers=tma(10)).json()['off']


def test_guest_manual_student_and_consent(enabled, con):
    c, _ = enabled
    assert add(c).json()['error'] == 'need_student'
    me = login(c, 10, 'ali')
    body = option()
    del body['consent']
    assert add(c, body).json() == {'error': 'forbidden', 'message': 'consent'}
    con.execute('UPDATE students SET manual = 1 WHERE user_id = ?', (me['id'],))
    assert add(c).json()['error'] == 'need_student'
    assert c.get('/api/spring/options', params={'term': TERM}, headers=tma(10)).json()['error'] == 'need_student'
    # A Viewer authenticated before sign-in revocation is also refused under the write lock.
    with pytest.raises(logic.ApiError, match='need_student'):
        spring.add_option(con, logic.Viewer(me['id'], 'user', True), option())


@pytest.mark.parametrize('change', [
    {'term': '2026-fall'}, {'term': '2028-spring'}, {'code': 'x' * 25}, {'subject': 'x' * 121}, {'group': 'x' * 41},
    {'subject': 'Bad\nName'}, {'meetings': []}, {'meetings': [None]}, {'meetings': [option()['meetings'][0]] * 7},
])
def test_bad_fields(enabled, change):
    c, _ = enabled
    login(c, 10, 'ali')
    assert add(c, option() | change).status_code == 400


@pytest.mark.parametrize('change', [
    {'weekday': True}, {'weekday': 7}, {'begins': '24:00'}, {'ends': '09:00'}, {'kind': 'seminar'},
    {'room': 'x' * 41}, {'teacher': 'x' * 101}, {'teacher': 'teacher@example.test'}, {'teacher': 'example.com'}, {'teacher': 't.me'}, {'teacher': 'https://example.test'},
    {'teacher': '+77000000000'}, {'teacher': 'Teacher\u200bExample'}, {'teacher': None},
])
def test_bad_meeting_fields(enabled, change):
    c, _ = enabled
    login(c, 10, 'ali')
    body = option()
    body['meetings'][0].update(change)
    assert add(c, body).status_code == 400


def test_plan_main_spare_private_whole_groups_and_apply(enabled, con, monkeypatch):
    c, _ = enabled
    uid = login(c, 10, 'ali')['id']
    login(c, 20, 'bob')
    fall = [tuple(r) for r in con.execute('SELECT * FROM schedule_classes WHERE user_id = ?', (uid,))]
    body = option()
    body['meetings'].append({**body['meetings'][0], 'kind': 'practice', 'weekday': 3})
    a = add(c, body).json()['option']['id']
    b = add(c, option('CS101', begins='10:00', ends='11:00')).json()['option']['id']
    spare = add(c, option(group='B', day=2)).json()['option']['id']
    response = save(c, [a, b], subjects=['MATH101', 'CS101'], spare=[spare, b])
    assert response.status_code == 200, response.text
    assert response.json()['spare'] == [spare, b]
    assert c.get('/api/spring/plan', params={'term': TERM}, headers=tma(20)).json()['main'] == []
    apply = lambda body: c.post('/api/spring/apply', params={'term': TERM}, headers=tma(10), json={'review': response.json()['review'], **body})
    assert apply({}).json() == {'applied': True, 'term': TERM, 'classes': 3}
    assert [tuple(r) for r in con.execute("SELECT * FROM schedule_classes WHERE user_id = ? AND term = '2026-fall'", (uid,))] == fall
    assert c.get('/api/me/schedule', headers=tma(10)).json()[0]['subject'] == 'Calculus'
    conflict = apply({})
    assert conflict.status_code == 409 and conflict.json()['message'] == 'replace_spring'
    token = conflict.json()['replace']
    con.execute("UPDATE schedule_classes SET room = '306' WHERE user_id = ? AND term = ?", (uid, TERM))
    assert apply({'replace': token}).status_code == 409
    state = c.get('/api/spring/plan', params={'term': TERM}, headers=tma(10)).json()
    assert apply({'replace': state['replace']}).status_code == 200
    assert con.execute('SELECT COUNT(*) FROM schedule_classes WHERE user_id = ? AND term = ?', (uid, TERM)).fetchone()[0] == 3
    # A subsequent portal update of fall must not erase the prepared spring rows.
    logic.save_schedule(con, uid, [portal.Lesson(1, '08:00', '09:00', 'Fall update', 'lecture', '101', None)], term='2026-fall')
    assert con.execute('SELECT COUNT(*) FROM schedule_classes WHERE user_id = ? AND term = ?', (uid, TERM)).fetchone()[0] == 3
    set_clock(monkeypatch, lambda: int(dt.datetime(2027, 3, 1, tzinfo=dt.timezone.utc).timestamp()))
    week = c.get('/api/me/schedule', headers=tma(10)).json()
    assert len(week) == 3 and {x['term'] for x in week} == {TERM}
    assert next(x for x in week if x['weekday'] == 1 and x['begins'] == '09:00')['ends'] == '10:00'


def test_plan_rejects_clashes_missing_groups_and_hidden_apply(enabled, con):
    c, _ = enabled
    login(c, 10, 'ali')
    a = add(c).json()['option']['id']
    b = add(c, option('CS101')).json()['option']['id']
    r = save(c, [a, b], subjects=['MATH101', 'CS101'])
    assert r.status_code == 409 and set(r.json()['subjects']) == {'MATH101', 'CS101'}
    assert save(c, [a], subjects=['MATH101', 'CS101']).status_code == 400
    assert save(c, [a, a]).status_code == 400
    assert save(c, [999999]).status_code == 409
    assert save(c, [a]).status_code == 200
    con.execute('UPDATE spring_options SET hidden = 1 WHERE id = ?', (a,))
    assert c.get('/api/spring/plan', params={'term': TERM}, headers=tma(10)).json()['invalid'] == [a]
    r = c.post('/api/spring/apply', params={'term': TERM}, headers=tma(10), json={})
    assert r.status_code == 409 and r.json()['message'] == 'unavailable_option'


def test_account_export_erasure_and_retention(enabled, con, monkeypatch):
    c, _ = enabled
    uid = login(c, 10, 'ali')['id']
    other = login(c, 20, 'bob')['id']
    a = add(c).json()['option']['id']
    b = add(c, option('CS101', day=2), 20).json()['option']['id']
    assert save(c, [a]).status_code == 200
    assert save(c, [a], user=20).status_code == 200
    assert c.post(f'/api/spring/options/{b}/wrong', headers=tma(10), json={}).status_code == 200
    exported = c.get('/api/spring/export', headers=tma(10)).json()
    assert len(exported['options']) == len(exported['reports']) == len(exported['plans']) == 1
    assert exported['consent']['version'] == spring.CONSENT
    assert 'author_id' not in json.dumps(exported) and 'user_id' not in json.dumps(exported)
    logic.account.delete_me(con, logic.Viewer(uid, 'user', True))
    assert spring.export_account(con, uid) == {'options': [], 'reports': [], 'plans': [], 'consent': None}
    assert con.execute('SELECT id FROM spring_options').fetchone()[0] == b
    assert spring.plan(con, logic.Viewer(other, 'user', True), TERM)['invalid'] == [a]
    set_clock(monkeypatch, lambda: int(dt.datetime(2027, 7, 15, tzinfo=dt.timezone.utc).timestamp()))
    spring.sweep(con)
    assert con.execute('SELECT COUNT(*) FROM spring_options').fetchone()[0] == 0
    assert con.execute('SELECT COUNT(*) FROM spring_reports').fetchone()[0] == 0
    assert con.execute('SELECT COUNT(*) FROM spring_plans').fetchone()[0] == 0


def test_official_import_dry_run_atomic_and_same_table(enabled, con, tmp_path):
    c, cfg = enabled
    login(c, 10, 'ali')
    path = tmp_path / 'official.json'
    body = option()
    body.pop('consent')
    path.write_text(json.dumps([body, body]))
    args = ['spring', 'import', str(path)]
    assert admin_spring.run(con, cfg, args) == {'dryRun': True, 'read': 2, 'create': 1, 'duplicate': 1}
    assert con.execute('SELECT COUNT(*) FROM spring_options').fetchone()[0] == 0
    with pytest.raises(SystemExit, match='disabled'):
        admin_spring.run(con, dataclasses.replace(cfg, enable_spring_builder=False), args + ['--write'])
    assert admin_spring.run(con, cfg, args + ['--write'])['create'] == 1
    assert con.execute('SELECT author_id FROM spring_options').fetchone()[0] is None
    assert add(c).json()['created'] is False
    assert admin_spring.run(con, cfg, args + ['--write'])['create'] == 0
    path.write_text(json.dumps([option(group='B'), option(group='C') | {'meetings': []}]))
    with pytest.raises(SystemExit, match='Invalid spring file'):
        admin_spring.run(con, cfg, args + ['--write'])
    assert con.execute('SELECT COUNT(*) FROM spring_options').fetchone()[0] == 1


def test_apply_requires_the_main_plan_that_was_reviewed(enabled, con):
    c, _ = enabled
    login(c, 10, 'ali')
    a = add(c).json()['option']['id']
    b = add(c, option(group='B', day=2)).json()['option']['id']
    first = save(c, [a]).json()
    second = save(c, [b]).json()
    response = c.post('/api/spring/apply', params={'term': TERM}, headers=tma(10), json={'review': first['review']})
    assert response.status_code == 409 and response.json()['message'] == 'review_plan'
    assert not con.execute('SELECT 1 FROM schedule_classes WHERE term = ?', (TERM,)).fetchone()
    assert c.post('/api/spring/apply', params={'term': TERM}, headers=tma(10), json={'review': second['review']}).status_code == 200


def test_switch_requires_exact_opt_in(monkeypatch):
    monkeypatch.setattr(config, '_dotenv', lambda: {})
    monkeypatch.setenv('BOT_TOKEN', BOT)
    monkeypatch.setenv('TOKEN_KEY', base64.b64encode(b'0' * 32).decode())
    monkeypatch.delenv('ENABLE_SPRING_BUILDER', raising=False)
    assert config.load().enable_spring_builder is False
    for value, expected in [('true', False), ('0', False), ('1', True)]:
        monkeypatch.setenv('ENABLE_SPRING_BUILDER', value)
        assert config.load().enable_spring_builder is expected


def test_duplicate_has_one_row_under_competing_connections(enabled, con):
    # Distinct connections model the write lock used across workers, with an idempotent retry afterwards.
    from concurrent.futures import ThreadPoolExecutor
    from kbtu import db
    c, cfg = enabled
    users = [login(c, tg, name)['id'] for tg, name in [(10, 'ali'), (20, 'bob')]]
    def submit(uid):
        connection = db.connect(cfg.db_path)
        try:
            return spring.add_option(connection, logic.Viewer(uid, 'user', True), option())
        finally:
            connection.close()
    with ThreadPoolExecutor(max_workers=2) as pool:
        answers = list(pool.map(submit, users))
    assert sorted(answer['created'] for answer in answers) == [False, True]
    assert len({answer['option']['id'] for answer in answers}) == 1
    assert con.execute('SELECT COUNT(*) FROM spring_options').fetchone()[0] == 1


def test_empty_selection_and_plan_bounds(enabled):
    c, _ = enabled
    login(c, 10, 'ali')
    for subjects, main, spare in [(['A'] * 9, [], []), (['A', 'A'], [], []), (['A'], [True], []), ([], [], [1])]:
        r = c.put('/api/spring/plan', params={'term': TERM}, headers=tma(10),
                  json={'subjects': subjects, 'main': main, 'spare': spare, 'consent': spring.CONSENT})
        assert r.status_code in (400, 409)
    assert c.put('/api/spring/plan', params={'term': TERM}, headers=tma(10),
                 json={'subjects': [], 'main': [], 'spare': [], 'consent': spring.CONSENT}).status_code == 200
    assert c.post('/api/spring/apply', params={'term': TERM}, headers=tma(10), json={}).json()['message'] == 'main'


def test_undated_fall_page_matches_its_term_beside_spring(enabled, con, monkeypatch):
    c, _ = enabled
    uid = login(c, 10, 'ali')['id']
    fall = [portal.Lesson(1, '09:00', '09:50', 'Calculus', 'lecture', '305', None, 'MATH101')]
    oid = add(c, option(day=3)).json()['option']['id']
    saved = save(c, [oid]).json()
    assert c.post('/api/spring/apply', params={'term': TERM}, headers=tma(10), json={'review': saved['review']}).status_code == 200
    before = [tuple(r) for r in con.execute('SELECT * FROM schedule_classes WHERE user_id = ? AND term = ?', (uid, TERM))]
    set_clock(monkeypatch, lambda: int(dt.datetime(2027, 1, 1, tzinfo=dt.timezone.utc).timestamp()))
    of, other = logic.week_terms(con, uid, [], fall)
    assert of == '2026-fall'
    logic.save_schedule(con, uid, fall, term=of, other=other)
    assert [tuple(r) for r in con.execute('SELECT * FROM schedule_classes WHERE user_id = ? AND term = ?', (uid, TERM))] == before


def test_apply_rejects_past_term_without_writes(enabled, con, monkeypatch):
    from kbtu.logic.account import schedules
    c, _ = enabled
    uid = login(c, 10, 'ali')['id']
    oid = add(c).json()['option']['id']
    plan = save(c, [oid]).json()
    before = [tuple(r) for r in con.execute('SELECT * FROM schedule_classes WHERE user_id = ?', (uid,))]
    monkeypatch.setattr(schedules, 'my_term', lambda con, uid: '2027-summer')
    r = c.post('/api/spring/apply', params={'term': TERM}, headers=tma(10), json={'review': plan['review']})
    assert r.status_code == 409 and r.json()['message'] == 'term'
    assert [tuple(r) for r in con.execute('SELECT * FROM schedule_classes WHERE user_id = ?', (uid,))] == before
