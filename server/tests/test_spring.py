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
from test_core import BOT, env, login, set_clock, tma  # noqa: F401

TERM = '2027-spring'


def option(code='MATH101', group='A', *, day=1, begins='09:00', ends='10:00'):
    return {'term': TERM, 'code': code, 'subject': 'Imaginary Algebra', 'group': group, 'consent': spring.CONSENT,
            'meetings': [{'weekday': day, 'begins': begins, 'ends': ends, 'kind': 'lecture', 'room': '305', 'teacher': 'Teacher Example'}]}


@pytest.fixture
def enabled(env, monkeypatch):
    _, cfg = env
    set_clock(monkeypatch, lambda: int(dt.datetime(2026, 12, 28, tzinfo=dt.timezone.utc).timestamp()))
    path = Path(cfg.db_path).with_name('subjects.json')
    path.write_text(json.dumps({'subjects': [{'id': code, 'codes': [code], 'names': {'en': title}}
                                           for code, title in [('MATH101', 'Catalogue Algebra'), ('CS101', 'Catalogue Computing')]]}))
    cfg = dataclasses.replace(cfg, enable_spring_builder=True, subjects_file=str(path))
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
    me = login(c, 10, 'ali')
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
    # An explicitly selected fall update must replace fall and preserve the prepared spring rows.
    result = logic.save_schedule(con, uid, [portal.Lesson(1, '08:00', '09:00', 'Fall update', 'lecture', '101', None)], term='2026-fall', pick=True)
    assert not result.get('old')
    assert con.execute("SELECT subject FROM schedule_classes WHERE user_id = ? AND term = '2026-fall'", (uid,)).fetchone()[0] == 'Fall update'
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
    login(c, 10, 'ali')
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


@pytest.mark.parametrize('dates', [[], ['2026-12-28'], ['2027-01-11']])
def test_changed_autumn_page_in_january_preserves_both_terms_with_switch_off(enabled, con, monkeypatch, dates):
    c, cfg = enabled
    uid = login(c, 10, 'student')['id']
    oid = add(c, option(day=3)).json()['option']['id']
    state = save(c, [oid]).json()
    assert c.post('/api/spring/apply', params={'term': TERM}, headers=tma(10), json={'review': state['review']}).status_code == 200
    before = [tuple(r) for r in con.execute('SELECT * FROM schedule_classes ORDER BY id')]
    set_clock(monkeypatch, lambda: int(dt.datetime(2027, 1, 2, tzinfo=dt.timezone.utc).timestamp()))
    changed = [portal.Lesson(1, '09:00', '09:50', 'Calculus', 'lecture', '306', None, 'MATH101')]
    with TestClient(app.create(dataclasses.replace(cfg, enable_spring_builder=False))) as off:
        assert off.get('/api/spring/plan', headers=tma(10)).status_code == 404
        term, other = logic.week_terms(con, uid, dates, changed)
        assert other is not None
        assert logic.save_schedule(con, uid, changed, term=term, other=other) == {'old': True}
        assert [tuple(r) for r in con.execute('SELECT * FROM schedule_classes ORDER BY id')] == before
        assert not logic.save_schedule(con, uid, changed, term='2026-fall', other=TERM, pick=True).get('old')
        assert [tuple(r) for r in con.execute('SELECT * FROM schedule_classes WHERE term = ?', (TERM,))] == [r for r in before if r[-2] == TERM]


def test_legacy_match_never_overrides_dated_spring_page(env, con, monkeypatch):
    c, _ = env
    set_clock(monkeypatch, lambda: int(dt.datetime(2027, 1, 2, tzinfo=dt.timezone.utc).timestamp()))
    uid = login(c, 10, 'student')['id']
    con.execute('UPDATE schedule_classes SET term = NULL WHERE user_id = ?', (uid,))
    page = [portal.Lesson(1, '09:00', '09:50', 'Calculus', 'lecture', '305', None, 'MATH101')]
    assert logic.week_terms(con, uid, ['2027-01-18'], page) == (TERM, None)
    assert not logic.save_schedule(con, uid, page, term=TERM).get('old')
    assert {r[0] for r in con.execute('SELECT term FROM schedule_classes WHERE user_id = ?', (uid,))} == {TERM}


@pytest.mark.parametrize('other', [None, '2026-fall'])
def test_upload_rechecks_both_terms_under_write_lock(enabled, con, monkeypatch, other):
    from contextlib import contextmanager
    from kbtu.logic.account import schedules
    c, _ = enabled
    uid = login(c, 10, 'student')['id']
    set_clock(monkeypatch, lambda: int(dt.datetime(2027, 1, 2, tzinfo=dt.timezone.utc).timestamp()))
    real_tx = schedules.tx
    @contextmanager
    def concurrent_save(connection):
        connection.execute("INSERT INTO schedule_classes (user_id, weekday, begins, ends, subject, term, exact_end) VALUES (?, 3, '11:00', '12:00', 'Prepared', ?, 1)", (uid, TERM))
        with real_tx(connection):
            yield
    monkeypatch.setattr(schedules, 'tx', concurrent_save)
    changed = [portal.Lesson(1, '09:00', '09:50', 'Calculus', 'lecture', '306', None)]
    assert schedules.save_schedule(con, uid, changed, term=TERM, other=other) == {'old': True}
    assert {(r['term'], r['room']) for r in con.execute('SELECT * FROM schedule_classes')} == {('2026-fall', '305'), (TERM, None)}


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
    assert apply(None).json()['message'] == 'replace_spring'
    con.execute("UPDATE schedule_classes SET room = '307' WHERE user_id = ?", (uid,))
    assert apply(state['replace']).status_code == 409
    state = c.get('/api/spring/plan', params={'term': TERM}, headers=tma(10)).json()
    assert apply(state['replace']).status_code == 200
    logic.account.forget_past_weeks(con)
    week = c.get('/api/me/schedule', headers=tma(10)).json()
    assert len(week) == 1 and week[0]['weekday'] == 3 and week[0]['ends'] == '10:00'
    assert con.execute('SELECT COUNT(*) FROM schedule_classes WHERE term IS NULL').fetchone()[0] == 0


def test_official_corrects_wording_keeps_plan_and_survives_author_deletion(enabled, con):
    c, cfg = enabled
    author = login(c, 10, 'author')['id']
    login(c, 20, 'reader')
    body = option() | {'subject': 'Misleading wording'}
    oid = add(c, body).json()['option']['id']
    assert save(c, [oid], user=20).status_code == 200
    before = c.get('/api/spring/plan', params={'term': TERM}, headers=tma(20)).json()
    official = option(group='OFFICIAL')
    official['group'] = 'G-1'
    official['meetings'][0].update(room='401', teacher='University Teacher')
    result = spring.import_official(con, [official], dry_run=False, subjects_file=cfg.subjects_file)
    assert result['update'] == 1 and result['create'] == 0
    row = con.execute('SELECT * FROM spring_options WHERE id = ?', (oid,)).fetchone()
    assert row['official'] == 1 and row['author_id'] is None
    assert add(c, option(group='G-1', day=5), user=20).json()['option']['id'] == oid
    assert row['subject'] == 'Catalogue Algebra' and row['group_name'] == 'G-1'
    assert json.loads(row['meetings'])[0]['room'] == '401'
    logic.account.delete_me(con, logic.Viewer(author, 'user', True))
    state = c.get('/api/spring/plan', params={'term': TERM}, headers=tma(20)).json()
    assert state['main'] == [oid] and state['invalid'] == [] and state['review'] != before['review']
    assert c.post('/api/spring/apply', params={'term': TERM}, headers=tma(20), json={'review': before['review']}).json()['message'] == 'review_plan'
    assert c.post('/api/spring/apply', params={'term': TERM}, headers=tma(20), json={'review': state['review']}).status_code == 200
    assert add(c, body, user=20).json()['option']['group'] == 'G-1'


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


@pytest.mark.parametrize('field,value', [('group', '@contact'), ('group', 'bad words here'), ('room', 'example.com'), ('room', '+77000000000')])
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
def test_overdue_erasure_before_export_or_startup_with_switch_off(enabled, con, monkeypatch, startup):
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
    assert con.execute('SELECT COUNT(*) FROM spring_reports').fetchone()[0] == 0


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
        'plan': lambda: spring.save_plan(con, stale, TERM, {'subjects': ['MATH101'], 'main': [oid], 'spare': [], 'consent': spring.CONSENT}),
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
                 json={'subjects': [], 'main': [], 'spare': [], 'consent': spring.CONSENT}).status_code == 200
    assert con.execute('SELECT COUNT(*) FROM spring_options').fetchone()[0] == 0
    snapshot = Path(cfg.db_path).with_name('before-delete.db')  # beside deletions.log, as a restore puts it
    con.execute('VACUUM INTO ?', (str(snapshot),))
    off_cfg = dataclasses.replace(cfg, enable_spring_builder=False)
    with TestClient(app.create(off_cfg)) as off:
        assert off.get('/api/spring/export', headers=tma(10)).status_code == 404
        logic.account.delete_me(con, logic.Viewer(uid, 'user', True))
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


def test_import_joins_student_variants_and_keeps_both_saved_selections(enabled, con):
    c, cfg = enabled
    login(c, 10, 'student')
    a = add(c).json()['option']['id']
    b = add(c, option(day=2)).json()['option']['id']
    assert save(c, [a], spare=[b]).status_code == 200
    spring.import_official(con, [option(day=2)], dry_run=False, subjects_file=cfg.subjects_file)
    state = c.get('/api/spring/plan', params={'term': TERM}, headers=tma(10)).json()
    assert state['main'] == state['spare'] == [a] and state['invalid'] == []
    assert state['options'][0]['meetings'][0]['weekday'] == 2
    assert c.post('/api/spring/apply', params={'term': TERM}, headers=tma(10), json={'review': state['review']}).status_code == 200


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


@pytest.mark.parametrize('no_calendar', [False, True])
def test_undated_page_with_two_terms_stays_ambiguous_without_adjacent_calendar(enabled, con, monkeypatch, no_calendar):
    from kbtu.logic import assistant_campus
    c, _ = enabled
    uid = login(c, 10, 'student')['id']
    oid = add(c, option(day=3)).json()['option']['id']
    state = save(c, [oid]).json()
    assert c.post('/api/spring/apply', params={'term': TERM}, headers=tma(10), json={'review': state['review']}).status_code == 200
    set_clock(monkeypatch, lambda: int(dt.datetime(2026, 11, 20, tzinfo=dt.timezone.utc).timestamp()))
    if no_calendar:
        monkeypatch.setattr(assistant_campus, 'my_terms', lambda s: [])
    before = [tuple(r) for r in con.execute('SELECT * FROM schedule_classes ORDER BY id')]
    changed = [portal.Lesson(3, '09:00', '10:00', 'Catalogue Algebra', 'lecture', '306', None, 'MATH101')]
    term, other = logic.week_terms(con, uid, [], changed)
    assert other is not None
    assert logic.save_schedule(con, uid, changed, term=term, other=other) == {'old': True}
    assert [tuple(r) for r in con.execute('SELECT * FROM schedule_classes ORDER BY id')] == before


def test_official_batch_slot_claims_win_over_student_labels(enabled, con):
    c, cfg = enabled
    login(c, 10, 'student')
    a = add(c, option(group='A')).json()['option']['id']
    b = add(c, option(group='B', day=2)).json()['option']['id']
    state = save(c, [a], spare=[b]).json()
    batch = [option(group='A', day=2), option(group='B')]
    dry = spring.import_official(con, batch, dry_run=True, subjects_file=cfg.subjects_file)
    done = spring.import_official(con, batch, dry_run=False, subjects_file=cfg.subjects_file)
    assert dry | {'dryRun': False} == done
    after = c.get('/api/spring/plan', params={'term': TERM}, headers=tma(10)).json()
    assert after['main'] == [a] and after['spare'] == [b] and after['invalid'] == []
    groups = {o['id']: o for o in after['options']}
    assert groups[a]['group'] == 'B' and groups[a]['meetings'][0]['weekday'] == 1
    assert groups[b]['group'] == 'A' and groups[b]['meetings'][0]['weekday'] == 2
    assert after['review'] != state['review']


def test_student_variant_cannot_block_official_correction(enabled, con):
    c, cfg = enabled
    author = login(c, 10, 'author')['id']
    login(c, 20, 'reader')
    student = add(c, option(group='B', day=2)).json()['option']['id']
    spring.import_official(con, [option(group='A')], dry_run=False, subjects_file=cfg.subjects_file)
    official = con.execute('SELECT id FROM spring_options WHERE official = 1').fetchone()[0]
    before = save(c, [official], spare=[student], user=20).json()
    correction = [option(group='A', day=2)]
    dry = spring.import_official(con, correction, dry_run=True, subjects_file=cfg.subjects_file)
    done = spring.import_official(con, correction, dry_run=False, subjects_file=cfg.subjects_file)
    assert dry | {'dryRun': False} == done
    assert done['update'] == 1 and done['create'] == 0
    after = c.get('/api/spring/plan', params={'term': TERM}, headers=tma(20)).json()
    assert after['main'] == after['spare'] == [official] and after['invalid'] == []
    assert after['review'] != before['review']
    logic.account.delete_me(con, logic.Viewer(author, 'user', True))
    assert c.post('/api/spring/apply', params={'term': TERM}, headers=tma(20), json={'review': after['review']}).status_code == 200
    assert con.execute('SELECT COUNT(*) FROM spring_options').fetchone()[0] == 1
