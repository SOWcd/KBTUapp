"""Spring builder: real HTTP gates, private ownership, atomic apply, and operator import. Synthetic data only."""
from __future__ import annotations

import base64
import copy
import dataclasses
import datetime as dt
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from kbtu import admin_spring, app, config, logic, portal
from kbtu.logic import spring
from helpers import delete_now
from test_core import BOT, env, login as login_student, set_clock, tma  # noqa: F401

TERM = '2027-spring'


def login(c, uid, name):
    login_student(c, uid, name)
    response = c.post('/api/me/consent', headers=tma(uid), json={'version': logic.CONSENT})
    assert response.status_code == 200
    return response.json()


def option(code='MATH101', group='A', *, day=1, begins='09:00', ends='10:00'):
    return {'term': TERM, 'code': code, 'subject': 'Imaginary Algebra', 'group': group, 'consent': spring.CONSENT,
            'meetings': [{'weekday': day, 'begins': begins, 'ends': ends, 'kind': 'lecture', 'room': '305'}]}


@pytest.fixture
def enabled(env, monkeypatch):
    _, cfg = env
    set_clock(monkeypatch, lambda: int(dt.datetime(2027, 3, 1, tzinfo=dt.timezone.utc).timestamp()))
    path = Path(cfg.db_path).with_name('subjects.json')
    path.write_text(json.dumps({'subjects': [{'id': code, 'codes': [code], 'names': {'en': title}}
                                           for code, title in [('MATH101', 'Catalogue Algebra'), ('CS101', 'Catalogue Computing')]]}))
    cfg = dataclasses.replace(cfg, enable_spring_builder=True, subjects_file=str(path))
    with TestClient(app.create(cfg)) as c:
        yield c, cfg


def add(c, payload=None, user=10):
    return c.post('/api/spring/options', headers=tma(user), json=payload or option())


def save(c, ids, *, subjects=None, spare=None, user=10):
    revision = c.get('/api/spring/plan', params={'term': TERM}, headers=tma(user)).json()['revision']
    return c.put('/api/spring/plan', params={'term': TERM}, headers=tma(user),
                 json={'revision': revision, 'subjects': subjects or ['MATH101'], 'main': ids, 'spare': spare or [], 'consent': spring.CONSENT})


def test_add_duplicate_group_and_no_author(enabled, con):
    c, _ = enabled
    first = login(c, 10, 'student10')
    login(c, 20, 'student20')
    body = option()
    body['meetings'].append({**body['meetings'][0], 'kind': 'practice', 'weekday': 3})
    r = add(c, body)
    assert r.status_code == 200, r.text
    got = r.json()
    assert got['created'] and len(got['option']['meetings']) == 2
    again = copy.deepcopy(body)
    again.update(code='math101', group=' a ', subject='Alternate wording')
    again['meetings'].reverse()
    duplicate = add(c, again, 20).json()
    assert duplicate == {'created': False, 'option': got['option']}
    assert con.execute('SELECT author_id FROM spring_options').fetchone()[0] == first['id']
    listed = c.get('/api/spring/options', params={'term': TERM}, headers=tma(20)).json()
    assert listed == {'options': [got['option']], 'next': None}
    assert set(got['option']) == {'id', 'term', 'code', 'subject', 'group', 'meetings', 'official'}
    assert c.get('/api/spring/options', params={'term': TERM, 'code': 'OTHER'}, headers=tma(20)).json()['options'] == []


def test_wrong_distinct_people_hide_and_cannot_repost(enabled, con):
    c, _ = enabled
    for tg, name in [(10, 'student10'), (20, 'student20'), (30, 'student30'), (40, 'student40')]:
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
    login(c, 10, 'student10')
    login(c, 20, 'student20')
    monkeypatch.setattr(spring, 'ADD_DAY', 2)
    monkeypatch.setattr(spring, 'REPORT_DAY', 1)
    a, b = add(c).json()['option']['id'], add(c, option(group='B', day=2)).json()['option']['id']
    assert add(c, option(group='C', day=3)).status_code == 429
    assert add(c).json()['created'] is False
    report = lambda oid: c.post(f'/api/spring/options/{oid}/wrong', headers=tma(20), json={'consent': spring.CONSENT})
    assert report(a).status_code == 200
    assert report(a).status_code == 200
    assert report(b).status_code == 429
    con.execute('UPDATE spring_options SET created_at = created_at - 86401')
    con.execute('UPDATE spring_reports SET created_at = created_at - 86401')
    assert add(c, option(group='C', day=3)).status_code == 200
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
    me = login(c, 10, 'student10')
    body = option()
    del body['consent']
    assert add(c, body).json() == {'error': 'forbidden', 'message': 'spring_consent'}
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
    login(c, 10, 'student10')
    assert add(c, option() | change).status_code == 400


@pytest.mark.parametrize('change', [
    {'weekday': True}, {'weekday': 7}, {'begins': '24:00'}, {'ends': '09:00'}, {'kind': 'seminar'},
    {'room': 'x' * 41}, {'teacher': 'Official instructor'}, {'teacher': ''}, {'teacher': None},
])
def test_bad_meeting_fields(enabled, change):
    c, _ = enabled
    login(c, 10, 'student10')
    body = option()
    body['meetings'][0].update(change)
    assert add(c, body).status_code == 400


def test_plan_main_spare_private_whole_groups_and_apply(enabled, con):
    c, _ = enabled
    uid = login(c, 10, 'student10')['id']
    login(c, 20, 'student20')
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
    conflict = apply({})
    assert conflict.status_code == 409 and conflict.json()['message'] == 'replace_week'
    token = conflict.json()['replace']
    con.execute("UPDATE schedule_classes SET room = '306' WHERE user_id = ?", (uid,))
    assert apply({'replace': token}).status_code == 409
    state = c.get('/api/spring/plan', params={'term': TERM}, headers=tma(10)).json()
    assert apply({'replace': state['replace']}).json() == {'applied': True, 'term': TERM, 'classes': 3}
    assert con.execute('SELECT COUNT(*) FROM schedule_classes WHERE user_id = ?', (uid,)).fetchone()[0] == 3
    week = c.get('/api/me/schedule', headers=tma(10)).json()
    assert len(week) == 3 and {x['term'] for x in week} == {TERM}
    assert next(x for x in week if x['weekday'] == 1 and x['begins'] == '09:00')['ends'] == '10:00'


def test_plan_rejects_clashes_missing_groups_and_hidden_apply(enabled, con):
    c, _ = enabled
    login(c, 10, 'student10')
    a = add(c).json()['option']['id']
    b = add(c, option('CS101')).json()['option']['id']
    r = save(c, [a, b], subjects=['MATH101', 'CS101'])
    assert r.status_code == 409 and set(r.json()['subjects']) == {'MATH101', 'CS101'}
    # a week that lacks a subject is kept (a subject added with no stream yet), but never applied
    assert save(c, [a], subjects=['MATH101', 'CS101']).status_code == 200
    r = c.post('/api/spring/apply', params={'term': TERM}, headers=tma(10), json={})
    assert r.status_code == 400 and r.json()['message'] == 'subjects'
    assert save(c, [a], subjects=['CS101']).status_code == 400
    assert save(c, [a, a]).status_code == 400
    assert save(c, [999999]).status_code == 409
    assert save(c, [a]).status_code == 200
    con.execute('UPDATE spring_options SET hidden = 1 WHERE id = ?', (a,))
    assert c.get('/api/spring/plan', params={'term': TERM}, headers=tma(10)).json()['invalid'] == [a]
    r = c.post('/api/spring/apply', params={'term': TERM}, headers=tma(10), json={})
    assert r.status_code == 409 and r.json()['message'] == 'unavailable_option'


def test_account_export_erasure_and_retention(enabled, con, monkeypatch):
    c, _ = enabled
    uid = login(c, 10, 'student10')['id']
    other = login(c, 20, 'student20')['id']
    a = add(c).json()['option']['id']
    b = add(c, option('CS101', day=2), 20).json()['option']['id']
    assert save(c, [a]).status_code == 200
    before = save(c, [a], user=20).json()
    assert c.post(f'/api/spring/options/{b}/wrong', headers=tma(10), json={}).status_code == 200
    exported = c.get('/api/spring/export', headers=tma(10)).json()
    assert len(exported['options']) == len(exported['reports']) == len(exported['plans']) == 1
    assert exported['consent']['version'] == spring.CONSENT
    assert 'author_id' not in json.dumps(exported) and 'user_id' not in json.dumps(exported)
    logic.account.delete_me(con, logic.Viewer(uid, 'user', True))
    assert spring.export_account(con, uid) == {'options': [], 'reports': [], 'plans': [], 'consent': None}
    assert con.execute('SELECT author_id FROM spring_options WHERE id = ?', (a,)).fetchone()[0] is None
    assert con.execute('SELECT COUNT(*) FROM spring_options').fetchone()[0] == 2
    after = spring.plan(con, logic.Viewer(other, 'user', True), TERM)
    assert after['invalid'] == [] and after['review'] == before['review']
    set_clock(monkeypatch, lambda: int(dt.datetime(2027, 7, 15, tzinfo=dt.timezone.utc).timestamp()))
    spring.sweep(con)
    assert con.execute('SELECT COUNT(*) FROM spring_options').fetchone()[0] == 0
    assert con.execute('SELECT COUNT(*) FROM spring_reports').fetchone()[0] == 0
    assert con.execute('SELECT COUNT(*) FROM spring_plans').fetchone()[0] == 0


def test_official_import_dry_run_atomic_and_same_table(enabled, con, tmp_path):
    c, cfg = enabled
    login(c, 10, 'student10')
    path = tmp_path / 'official.json'
    body = option()
    body.pop('consent')
    path.write_text(json.dumps([body, body]))
    args = ['spring', 'import', str(path)]
    assert admin_spring.run(con, cfg, args) == {'dryRun': True, 'read': 2, 'create': 1, 'update': 0, 'duplicate': 1}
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
    login(c, 10, 'student10')
    a = add(c).json()['option']['id']
    b = add(c, option(group='B', day=2)).json()['option']['id']
    first = save(c, [a]).json()
    second = save(c, [b]).json()
    response = c.post('/api/spring/apply', params={'term': TERM}, headers=tma(10), json={'review': first['review']})
    assert response.status_code == 409 and response.json()['message'] == 'review_plan'
    assert con.execute('SELECT subject FROM schedule_classes').fetchone()[0] == 'Calculus'
    assert c.post('/api/spring/apply', params={'term': TERM}, headers=tma(10), json={'review': second['review'], 'replace': second['replace']}).status_code == 200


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
    users = [login(c, tg, name)['id'] for tg, name in [(10, 'student10'), (20, 'student20')]]
    def submit(uid):
        connection = db.connect(cfg.db_path)
        try:
            return spring.add_option(connection, logic.Viewer(uid, 'user', True), option(), subjects_file=cfg.subjects_file)
        finally:
            connection.close()
    with ThreadPoolExecutor(max_workers=2) as pool:
        answers = list(pool.map(submit, users))
    assert sorted(answer['created'] for answer in answers) == [False, True]
    assert len({answer['option']['id'] for answer in answers}) == 1
    assert con.execute('SELECT COUNT(*) FROM spring_options').fetchone()[0] == 1


def test_empty_selection_and_plan_bounds(enabled):
    c, _ = enabled
    login(c, 10, 'student10')
    for subjects, main, spare in [(['A'] * 9, [], []), (['A', 'A'], [], []), (['A'], [True], []), ([], [], [1])]:
        r = c.put('/api/spring/plan', params={'term': TERM}, headers=tma(10),
                  json={'subjects': subjects, 'main': main, 'spare': spare, 'consent': spring.CONSENT, 'revision': 0})
        assert r.status_code in (400, 409)
    assert c.put('/api/spring/plan', params={'term': TERM}, headers=tma(10),
                 json={'subjects': [], 'main': [], 'spare': [], 'consent': spring.CONSENT, 'revision': 0}).status_code == 200
    assert c.post('/api/spring/apply', params={'term': TERM}, headers=tma(10), json={}).json()['message'] == 'main'


def test_apply_rejects_past_term_without_writes(enabled, con, monkeypatch):
    from kbtu.logic.account import schedules
    c, _ = enabled
    uid = login(c, 10, 'student10')['id']
    oid = add(c).json()['option']['id']
    plan = save(c, [oid]).json()
    before = [tuple(r) for r in con.execute('SELECT * FROM schedule_classes WHERE user_id = ?', (uid,))]
    monkeypatch.setattr(schedules, 'my_term', lambda con, uid: '2027-summer')
    r = c.post('/api/spring/apply', params={'term': TERM}, headers=tma(10), json={'review': plan['review']})
    assert r.status_code == 409 and r.json()['message'] == 'term'
    assert [tuple(r) for r in con.execute('SELECT * FROM schedule_classes WHERE user_id = ?', (uid,))] == before


def test_legacy_match_never_overrides_dated_spring_page(env, con, monkeypatch):
    c, _ = env
    set_clock(monkeypatch, lambda: int(dt.datetime(2027, 1, 2, tzinfo=dt.timezone.utc).timestamp()))
    uid = login(c, 10, 'student')['id']
    con.execute('UPDATE schedule_classes SET term = NULL WHERE user_id = ?', (uid,))
    page = [portal.Lesson(1, '09:00', '09:50', 'Calculus', 'lecture', '305', None, 'MATH101')]
    assert logic.week_terms(con, uid, ['2027-01-18'], page) == (TERM, None)
    assert not logic.save_schedule(con, uid, page, term=TERM).get('old')
    assert {r[0] for r in con.execute('SELECT term FROM schedule_classes WHERE user_id = ?', (uid,))} == {TERM}


def test_legacy_destination_requires_confirmation_and_is_replaced(enabled, con, monkeypatch):
    c, _ = enabled
    uid = login(c, 10, 'student')['id']
    oid = add(c, option(day=3)).json()['option']['id']
    save(c, [oid])
    set_clock(monkeypatch, lambda: int(dt.datetime(2027, 3, 1, tzinfo=dt.timezone.utc).timestamp()))
    con.execute('UPDATE schedule_classes SET term = NULL WHERE user_id = ?', (uid,))
    state = c.get('/api/spring/plan', params={'term': TERM}, headers=tma(10)).json()
    assert state['replace']
    apply = lambda token: c.post('/api/spring/apply', params={'term': TERM}, headers=tma(10), json={'review': state['review'], 'replace': token})
    assert apply(None).json()['message'] == 'replace_week'
    con.execute("UPDATE schedule_classes SET room = '307' WHERE user_id = ?", (uid,))
    assert apply(state['replace']).status_code == 409
    state = c.get('/api/spring/plan', params={'term': TERM}, headers=tma(10)).json()
    assert apply(state['replace']).status_code == 200
    logic.account.forget_past_weeks(con)
    week = c.get('/api/me/schedule', headers=tma(10)).json()
    assert len(week) == 1 and week[0]['weekday'] == 3 and week[0]['ends'] == '10:00'
    assert con.execute('SELECT COUNT(*) FROM schedule_classes WHERE term IS NULL').fetchone()[0] == 0


def test_official_keeps_student_plan_and_survives_author_deletion(enabled, con):
    c, cfg = enabled
    author = login(c, 10, 'author')['id']
    login(c, 20, 'reader')
    oid = add(c).json()['option']['id']
    before = save(c, [oid], user=20).json()
    official = option()
    official['meetings'][0].update(room='401', teacher='Official instructor')
    result = spring.import_official(con, [official], dry_run=False, subjects_file=cfg.subjects_file)
    assert result['update'] == 0 and result['create'] == 1
    row = con.execute('SELECT * FROM spring_options WHERE id = ?', (oid,)).fetchone()
    assert row['official'] == 0 and row['author_id'] == author
    assert json.loads(row['meetings'])[0]['room'] == '305'
    published = add(c, option(day=5), user=20).json()['option']
    assert published['id'] != oid and published['official']
    assert published['subject'] == 'Catalogue Algebra' and published['meetings'][0]['room'] == '401'
    assert c.get('/api/spring/plan', params={'term': TERM}, headers=tma(20)).json() == before
    logic.account.delete_me(con, logic.Viewer(author, 'user', True))
    state = c.get('/api/spring/plan', params={'term': TERM}, headers=tma(20)).json()
    assert state == before
    assert con.execute('SELECT author_id FROM spring_options WHERE id = ?', (oid,)).fetchone()[0] is None
    assert c.post('/api/spring/apply', params={'term': TERM}, headers=tma(20),
                  json={'review': state['review'], 'replace': state['replace']}).status_code == 200


def test_reports_spare_official_and_cli_restores_student_entries(enabled, con):
    c, cfg = enabled
    for tg in (10, 20, 30, 40):
        login(c, tg, f'student{tg}')
    student = add(c).json()['option']['id']
    assert save(c, [student], user=20).status_code == 200
    spring.import_official(con, [option(day=2, group='B')], dry_run=False, subjects_file=cfg.subjects_file)
    official = con.execute('SELECT id FROM spring_options WHERE official = 1').fetchone()[0]
    for oid in (student, official):
        for tg in (20, 30, 40):
            r = c.post(f'/api/spring/options/{oid}/wrong', headers=tma(tg), json={'consent': spring.CONSENT})
            assert r.status_code == 200
        assert r.json()['hidden'] == (oid == student)
    off = dataclasses.replace(cfg, enable_spring_builder=False)
    review = admin_spring.run(con, off, ['spring', 'review'])['options']
    assert {r['id'] for r in review} == {student, official}
    assert all(r['reports'] == 3 for r in review)
    assert admin_spring.run(con, off, ['spring', 'restore', str(student)])['hidden'] is False
    assert c.get('/api/spring/plan', params={'term': TERM}, headers=tma(20)).json()['invalid'] == []
    assert admin_spring.run(con, off, ['spring', 'hide', str(student)])['hidden'] is True
    assert admin_spring.run(con, off, ['spring', 'restore', str(student)])['hidden'] is False
    assert con.execute('SELECT COUNT(*) FROM spring_reports').fetchone()[0] == 6


@pytest.mark.parametrize('field,value', [('group', '@contact'), ('group', 'bad words here'), ('group', '123456-78901'), ('group', '123456-7'), ('room', 'example.com'), ('room', '+77000000000')])
def test_public_labels_are_short_strict(enabled, field, value):
    c, _ = enabled
    login(c, 10, 'student')
    body = option()
    if field == 'group':
        body[field] = value
    else:
        body['meetings'][0][field] = value
    assert add(c, body).status_code == 400


def test_subject_must_be_known_and_uses_own_catalogue(enabled, con):
    c, _ = enabled
    login(c, 10, 'student')
    assert add(c, option() | {'subject': '@contact'}).json()['option']['subject'] == 'Catalogue Algebra'
    assert add(c, option('UNKNOWN')).json()['message'] == 'unknown_code'
    assert con.execute('SELECT COUNT(*) FROM spring_options').fetchone()[0] == 1


def test_timetable_switch_blocks_destination_and_apply(enabled, con):
    c, cfg = enabled
    login(c, 10, 'student')
    oid = add(c).json()['option']['id']
    state = save(c, [oid]).json()
    before = [tuple(r) for r in con.execute('SELECT * FROM schedule_classes')]
    with TestClient(app.create(dataclasses.replace(cfg, enable_timetable=False))) as off:
        for method, path in [('GET', '/plan'), ('PUT', '/plan'), ('POST', '/apply')]:
            assert off.request(method, '/api/spring' + path, params={'term': TERM}, headers=tma(10), json={'review': state['review']}).status_code == 404
        assert off.get('/api/spring/options', params={'term': TERM}, headers=tma(10)).status_code == 200
        assert off.get('/api/spring/export', headers=tma(10)).status_code == 200
    assert [tuple(r) for r in con.execute('SELECT * FROM schedule_classes')] == before


@pytest.mark.parametrize('startup', [False, True])
def test_export_is_read_only_and_startup_erases_overdue_with_switch_off(enabled, con, monkeypatch, startup):
    c, cfg = enabled
    uid = login(c, 10, 'student')['id']
    login(c, 20, 'reader')
    oid = add(c).json()['option']['id']
    save(c, [oid])
    c.post(f'/api/spring/options/{oid}/wrong', headers=tma(20), json={'consent': spring.CONSENT})
    set_clock(monkeypatch, lambda: int(dt.datetime(2027, 7, 15, 7, tzinfo=dt.timezone.utc).timestamp()))
    if startup:
        app.create(dataclasses.replace(cfg, enable_spring_builder=False))
        assert con.execute('SELECT COUNT(*) FROM spring_plans').fetchone()[0] == 0
    exported = admin_spring.run(con, cfg, ['spring', 'export', str(uid)])
    assert exported['options'] == exported['reports'] == exported['plans'] == []
    assert exported['consent']['version'] == spring.CONSENT
    assert con.execute('SELECT COUNT(*) FROM spring_reports').fetchone()[0] == (0 if startup else 1)
    assert con.execute('SELECT COUNT(*) FROM spring_plans').fetchone()[0] == (0 if startup else 1)


@pytest.mark.parametrize('write', ['add', 'report', 'plan', 'apply'])
def test_stale_verification_cannot_write_or_record_consent(enabled, con, write):
    c, cfg = enabled
    uid = login(c, 10, 'student')['id']
    login(c, 20, 'reader')
    oid = add(c, user=20).json()['option']['id']
    stale = logic.Viewer(uid, 'user', True, student_since=con.execute('SELECT verified_at FROM students WHERE user_id = ?', (uid,)).fetchone()[0])
    con.execute('UPDATE students SET verified_at = verified_at + 1 WHERE user_id = ?', (uid,))
    operations = {
        'add': lambda: spring.add_option(con, stale, option(), subjects_file=cfg.subjects_file),
        'report': lambda: spring.wrong(con, stale, oid, {'consent': spring.CONSENT}),
        'plan': lambda: spring.save_plan(con, stale, TERM, {'subjects': ['MATH101'], 'main': [oid], 'spare': [], 'consent': spring.CONSENT, 'revision': 0}),
        'apply': lambda: spring.apply(con, stale, TERM, {'consent': spring.CONSENT}),
    }
    with pytest.raises(logic.ApiError, match='need_student'):
        operations[write]()
    assert spring.export_account(con, uid)['consent'] is None


def test_staff_placeholders_and_first_post_terms(enabled, con, monkeypatch):
    c, _ = enabled
    uid = login(c, 10, 'student')['id']
    con.execute("UPDATE students SET student_id = 'staff10' WHERE user_id = ?", (uid,))
    assert add(c).json()['error'] == 'need_student'
    con.execute("UPDATE students SET student_id = '24Bstudent', consent_version = 'staff' WHERE user_id = ?", (uid,))
    assert add(c).json()['error'] == 'need_student'
    con.execute("UPDATE students SET consent_version = '1' WHERE user_id = ?", (uid,))
    created = con.execute('SELECT created_at FROM users WHERE id = ?', (uid,)).fetchone()[0]
    con.execute("INSERT INTO identities (provider, subject, user_id, consent, created_at) VALUES ('apple', 'synthetic-subject', ?, '1', ?)", (uid, created))
    monkeypatch.setattr(logic.core, 'in_ios', lambda: True)
    assert add(c).json() == {'error': 'forbidden', 'message': 'terms'}
    assert spring.export_account(con, uid)['consent'] is None
    con.execute("INSERT INTO meta (key, value) VALUES (?, '1 0')", (f'terms:{uid}',))
    assert add(c).status_code == 200


@pytest.mark.parametrize('kind', ['keys', 'wording', 'meetings'])
def test_import_rejects_conflicting_duplicates_atomically(enabled, con, tmp_path, kind):
    _, cfg = enabled
    body = option()
    if kind == 'keys':
        data = '[' + json.dumps(body)[:-1] + ', "code": "CS101"}]'
    else:
        other = copy.deepcopy(body)
        if kind == 'wording':
            other['subject'] = 'Conflicting title'
        else:
            other['meetings'][0]['weekday'] = 2
        data = json.dumps([body, other])
    path = tmp_path / 'groups.json'
    path.write_text(data)
    for flag in ('--dry-run', '--write'):
        with pytest.raises(SystemExit, match='Invalid spring file'):
            admin_spring.run(con, cfg, ['spring', 'import', str(path), flag])
    assert con.execute('SELECT COUNT(*) FROM spring_options').fetchone()[0] == 0


def test_first_personal_plan_write_deletes_and_replays_with_switch_off(enabled, con):
    from kbtu import db
    c, cfg = enabled
    uid = login(c, 10, 'student')['id']
    assert c.put('/api/spring/plan', params={'term': TERM}, headers=tma(10),
                 json={'subjects': [], 'main': [], 'spare': [], 'consent': spring.CONSENT, 'revision': 0}).status_code == 200
    assert con.execute('SELECT COUNT(*) FROM spring_options').fetchone()[0] == 0
    created = con.execute('SELECT created_at FROM users WHERE id = ?', (uid,)).fetchone()[0]
    snapshot = Path(cfg.db_path).with_name('before-delete.db')  # beside deletions.log, as a restore puts it
    con.execute('VACUUM INTO ?', (str(snapshot),))
    off_cfg = dataclasses.replace(cfg, enable_spring_builder=False)
    with TestClient(app.create(off_cfg)) as off:
        assert off.get('/api/spring/export', headers=tma(10)).status_code == 404
        delete_now(off, off_cfg, tma(10))
        from kbtu.logic.account.journal import _deletion_hash, written_at
        journal = Path(cfg.db_path).with_name('deletions.log')
        key = _deletion_hash(journal.with_suffix('.salt').read_text().strip(), f'user:{uid}:{created}')
        assert key in journal.read_text() and written_at(con, f'user:{uid}:{created}') > 0
        assert spring.export_account(con, uid) == {'options': [], 'reports': [], 'plans': [], 'consent': None}
    # Startup on a pre-deletion copy must replay that deletion even though nothing was ever applied.
    app.create(dataclasses.replace(off_cfg, db_path=str(snapshot)))
    restored = db.connect(str(snapshot))
    try:
        assert not restored.execute('SELECT 1 FROM students WHERE user_id = ?', (uid,)).fetchone()
        assert spring.export_account(restored, uid) == {'options': [], 'reports': [], 'plans': [], 'consent': None}
    finally:
        restored.close()


def test_import_refuses_to_merge_different_official_groups(enabled, con):
    c, cfg = enabled
    login(c, 10, 'student')
    first, second = option(group='A'), option(group='B', day=2)
    spring.import_official(con, [first, second], dry_run=False, subjects_file=cfg.subjects_file)
    ids = [r[0] for r in con.execute('SELECT id FROM spring_options ORDER BY id')]
    assert save(c, [ids[1]]).status_code == 200
    before = [tuple(r) for r in con.execute('SELECT * FROM spring_options ORDER BY id')]
    swapped = [option(group='A', day=2), option(group='B')]
    for dry in (True, False):
        with pytest.raises(logic.ApiError, match='bad_input'):
            spring.import_official(con, swapped, dry_run=dry, subjects_file=cfg.subjects_file)
    assert [tuple(r) for r in con.execute('SELECT * FROM spring_options ORDER BY id')] == before
    assert c.get('/api/spring/plan', params={'term': TERM}, headers=tma(10)).json()['main'] == [ids[1]]


def test_catalogue_filtered_and_unfiltered_paging(enabled, con):
    c, cfg = enabled
    login(c, 10, 'student')
    # Distinct synthetic course codes cover pagination and a rare code after a full page.
    records = [option(f'CS{i:03}', group='A') for i in range(102)]
    spring.import_official(con, records, dry_run=False, subjects_file=cfg.subjects_file)
    first = c.get('/api/spring/options', params={'term': TERM}, headers=tma(10)).json()
    assert len(first['options']) == 100 and first['next']
    last = c.get('/api/spring/options', params={'term': TERM, 'after': first['next']}, headers=tma(10)).json()
    assert len(last['options']) == 2 and last['next'] is None
    rare = c.get('/api/spring/options', params={'term': TERM, 'code': 'CS101'}, headers=tma(10)).json()
    assert len(rare['options']) == 1 and rare['options'][0]['code'] == 'CS101'
    assert c.get('/api/spring/options', params={'term': TERM, 'code': 'MISSING'}, headers=tma(10)).json()['options'] == []




@pytest.mark.parametrize('school,student_id,starts', [('SITE', '24B000001', '2027-01-08'), ('ISE', '24B000001', '2027-01-04'), ('ISE', '24M000001', '2027-01-11')])
def test_apply_waits_for_own_term_and_replaces_legacy_week(enabled, con, monkeypatch, school, student_id, starts):
    c, _ = enabled
    before_day = dt.date.fromisoformat(starts) - dt.timedelta(days=1)
    clock = lambda day: int(dt.datetime.combine(day, dt.time(), dt.timezone.utc).timestamp()) - logic.core.TZ
    set_clock(monkeypatch, lambda: clock(before_day))
    uid = login(c, 10, 'student')['id']
    con.execute('UPDATE students SET school = ?, student_id = ? WHERE user_id = ?', (school, student_id, uid))
    con.execute('UPDATE schedule_classes SET term = NULL WHERE user_id = ?', (uid,))
    oid = add(c).json()['option']['id']
    state = save(c, [oid]).json()
    before = [tuple(r) for r in con.execute('SELECT * FROM schedule_classes WHERE user_id = ?', (uid,))]
    apply = lambda: c.post('/api/spring/apply', params={'term': TERM}, headers=tma(10), json={'review': state['review'], 'replace': state['replace']})
    assert apply().json() == {'error': 'spring_not_started', 'message': '', 'from': starts}
    assert c.get('/api/spring/plan', params={'term': TERM}, headers=tma(10)).json() == state
    assert [tuple(r) for r in con.execute('SELECT * FROM schedule_classes WHERE user_id = ?', (uid,))] == before
    set_clock(monkeypatch, lambda: clock(dt.date.fromisoformat(starts)))
    assert apply().status_code == 200
    assert [(r['term'], r['subject']) for r in con.execute('SELECT * FROM schedule_classes WHERE user_id = ?', (uid,))] == [(TERM, 'Catalogue Algebra')]


@pytest.mark.parametrize('switch', [False, True])
def test_stale_bot_correction_cannot_remove_builder_week(enabled, con, monkeypatch, switch):
    import asyncio
    from types import SimpleNamespace
    from kbtu import bot_dm
    c, cfg = enabled
    uid = login(c, 10, 'student')['id']
    # Same place and instructor as the old course, but a different course title must start clean.
    old_title = '\u0421\u0442\u0430\u0440\u044b\u0439'
    con.execute("UPDATE schedule_classes SET subject = ?, names = ?, teacher = 'Official instructor' WHERE user_id = ?", (old_title, json.dumps({'ru': old_title}), uid))
    official = option(ends='09:50')
    official['meetings'][0]['teacher'] = 'Official instructor'
    spring.import_official(con, [official], dry_run=False, subjects_file=cfg.subjects_file)
    oid = con.execute('SELECT id FROM spring_options').fetchone()[0]
    state = save(c, [oid]).json()
    assert c.post('/api/spring/apply', params={'term': TERM}, headers=tma(10), json={'review': state['review'], 'replace': state['replace']}).status_code == 200
    before = [tuple(r) for r in con.execute('SELECT * FROM schedule_classes WHERE user_id = ?', (uid,))]
    assert json.loads(con.execute('SELECT names FROM schedule_classes WHERE user_id = ?', (uid,)).fetchone()[0]) == {'en': 'Catalogue Algebra'}
    lessons = [portal.Lesson(1, '09:00', '09:50', 'Old course', 'lecture', '305', None)]
    page = SimpleNamespace(name='', sid=None, lang='en', lessons=lessons, dates=lambda today: ['2026-11-02'])
    monkeypatch.setattr(portal, 'page_html', lambda data: '')
    monkeypatch.setattr(portal, 'parse', lambda html: page)
    monkeypatch.setattr(portal, 'same_person', lambda *args: True)
    monkeypatch.setattr(bot_dm, '_bot_room', lambda *args: True)
    sent = []
    class Http:
        async def get(self, *args, **kwargs):
            return SimpleNamespace(content=b'', json=lambda: {'result': {'file_path': 'F'}})
    async def answer(cfg, http, body, *args):
        sent.append(body)
    async def quiet(*args, **kwargs):
        return None
    monkeypatch.setattr(bot_dm, '_tg', quiet)
    monkeypatch.setattr(bot_dm, '_answer', answer)
    file = {'message_id': 7, 'from': {'id': 10}, 'chat': {'id': 10, 'type': 'private'}, 'document': {'file_id': 'F', 'file_name': 'page.html'}}
    asyncio.run(bot_dm._tapped(dataclasses.replace(cfg, enable_spring_builder=switch), Http(), con,
                              {'id': 'q', 'from': {'id': 10}, 'data': 'st:2026-fall',
                               'message': {'message_id': 8, 'chat': file['chat'], 'reply_to_message': file}}))
    assert sent
    assert [tuple(r) for r in con.execute('SELECT * FROM schedule_classes WHERE user_id = ?', (uid,))] == before


def test_plan_save_rejects_stale_main_spare_and_subjects(enabled):
    c, _ = enabled
    login(c, 10, 'student')
    a = add(c).json()['option']['id']
    b = add(c, option(group='B', day=2)).json()['option']['id']
    first = save(c, [a], spare=[b]).json()
    newest = save(c, [b], spare=[a]).json()
    response = c.put('/api/spring/plan', params={'term': TERM}, headers=tma(10),
                     json={'subjects': [], 'main': [], 'spare': [], 'revision': first['revision']})
    assert response.status_code == 409 and response.json()['message'] == 'plan_revision'
    assert c.get('/api/spring/plan', params={'term': TERM}, headers=tma(10)).json() == newest


def test_official_import_preserves_hidden_reports_and_course_quota(enabled, con):
    c, cfg = enabled
    uid = login(c, 10, 'student')['id']
    login(c, 20, 'reader')
    ids = [add(c, option(group=chr(65 + i), day=i + 1)).json()['option']['id'] for i in range(3)]
    assert 'teacher' not in json.loads(con.execute('SELECT meetings FROM spring_options WHERE id = ?', (ids[0],)).fetchone()[0])[0]
    assert c.post(f'/api/spring/options/{ids[0]}/wrong', headers=tma(20), json={'consent': spring.CONSENT}).status_code == 200
    spring.moderation(con, ids[0], hidden=True)
    official = option()
    official['meetings'][0]['teacher'] = 'Official instructor'
    spring.import_official(con, [official, option(group='B', day=2)], dry_run=False, subjects_file=cfg.subjects_file)
    r = con.execute('SELECT * FROM spring_options WHERE id = ?', (ids[0],)).fetchone()
    assert r['hidden'] and not r['official'] and r['author_id'] == uid
    assert con.execute('SELECT COUNT(*) FROM spring_reports').fetchone()[0] == 1
    assert add(c, option(group='D', day=4)).status_code == 429
    assert add(c, option('CS101', day=4)).status_code == 200
    listed = c.get('/api/spring/options', params={'term': TERM}, headers=tma(10)).json()['options']
    assert [o['official'] for o in listed] == [True, True, False, False, False]
    spring.moderation(con, ids[0], hidden=False)
    assert add(c).json()['option']['meetings'][0]['teacher'] == 'Official instructor'


@pytest.mark.parametrize('variant', ['single_official', 'different_label'])
def test_ambiguous_official_file_leaves_ids_and_plans_unchanged(enabled, con, variant):
    c, cfg = enabled
    login(c, 10, 'student')
    spring.import_official(con, [option()], dry_run=False, subjects_file=cfg.subjects_file)
    oid = con.execute('SELECT id FROM spring_options').fetchone()[0]
    batch = [option(day=2), option(group='B')] if variant == 'single_official' else [option(group='B')]
    saved = save(c, [oid]).json()
    before = [tuple(r) for r in con.execute('SELECT * FROM spring_options ORDER BY id')]
    for dry in (True, False):
        with pytest.raises(logic.ApiError, match='bad_input'):
            spring.import_official(con, batch, dry_run=dry, subjects_file=cfg.subjects_file)
    assert [tuple(r) for r in con.execute('SELECT * FROM spring_options ORDER BY id')] == before
    assert c.get('/api/spring/plan', params={'term': TERM}, headers=tma(10)).json() == saved


@pytest.mark.parametrize('operation', ['add', 'plan', 'apply', 'import'])
def test_cutoff_rechecked_after_waiting_for_writer(enabled, con, monkeypatch, operation):
    from contextlib import contextmanager
    c, cfg = enabled
    uid = login(c, 10, 'student')['id']
    oid = add(c).json()['option']['id']
    state = save(c, [oid]).json()
    before = {table: [tuple(r) for r in con.execute(f'SELECT * FROM {table}')] for table in ('spring_options', 'spring_plans', 'spring_consents', 'schedule_classes')}
    deadline = int(dt.datetime(2027, 7, 15, tzinfo=dt.timezone.utc).timestamp()) - logic.core.TZ
    set_clock(monkeypatch, lambda: deadline - 1)
    original = spring.tx
    @contextmanager
    def delayed(connection, **kwargs):
        set_clock(monkeypatch, lambda: deadline)
        with original(connection, **kwargs):
            yield
    monkeypatch.setattr(spring, 'tx', delayed)
    viewer = logic.Viewer(uid, 'user', True)
    operations = {
        'add': lambda: spring.add_option(con, viewer, option(day=2), subjects_file=cfg.subjects_file),
        'plan': lambda: spring.save_plan(con, viewer, TERM, state),
        'apply': lambda: spring.apply(con, viewer, TERM, state),
        'import': lambda: spring.import_official(con, [option(day=2)], dry_run=False, subjects_file=cfg.subjects_file),
    }
    with pytest.raises(logic.ApiError, match='bad_input'):
        operations[operation]()
    assert {table: [tuple(r) for r in con.execute(f'SELECT * FROM {table}')] for table in before} == before


def test_official_id_and_precedence_require_same_kinds(enabled, con):
    c, cfg = enabled
    login(c, 10, 'student')
    lecture, practice = option(), option()
    practice['meetings'][0]['kind'] = 'practice'
    spring.import_official(con, [lecture], dry_run=False, subjects_file=cfg.subjects_file)
    first = add(c).json()['option']['id']
    saved = save(c, [first]).json()
    spring.import_official(con, [practice], dry_run=False, subjects_file=cfg.subjects_file)
    second = add(c, practice).json()['option']['id']
    assert second != first
    state = c.get('/api/spring/plan', params={'term': TERM}, headers=tma(10)).json()
    assert state == saved and state['options'][0]['meetings'][0]['kind'] == 'lecture'
