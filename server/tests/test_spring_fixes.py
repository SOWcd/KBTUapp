"""Pre-enable regressions, using invented classes and accounts only."""
from __future__ import annotations

import asyncio
import dataclasses
import datetime as dt
import json
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from kbtu import admin_spring, app, bot_dm, logic, portal, texts
from kbtu.logic import assistant, assistant_quota, assistant_votes, spring
from kbtu.logic.account import consents, schedules
from test_core import env, set_clock, tma  # noqa: F401
from test_spring import TERM, add, enabled, login, option, save  # noqa: F401


def applied(c):
    oid = add(c).json()['option']['id']
    state = save(c, [oid]).json()
    response = c.post('/api/spring/apply', params={'term': TERM}, headers=tma(10),
                      json={'review': state['review'], 'replace': state['replace']})
    assert response.status_code == 200
    return state


@pytest.mark.parametrize('claim', ['variants', 'different_label', 'same_slots'])
def test_student_claim_cannot_block_official_import(enabled, con, claim):
    c, cfg = enabled
    uid = login(c, 10, 'student10')['id']
    login(c, 20, 'student20')
    oid = add(c).json()['option']['id']
    if claim == 'variants':
        add(c, option(day=2))
    assert c.post(f'/api/spring/options/{oid}/wrong', headers=tma(20), json={'consent': spring.CONSENT}).status_code == 200
    # A plan saved before moderation must retain the same unavailable ID too.
    saved = save(c, [oid], spare=[oid]).json()
    spring.moderation(con, oid, hidden=True)
    tables = ('spring_options', 'spring_reports', 'spring_plans')
    before = {t: [tuple(r) for r in con.execute(f'SELECT * FROM {t}')] for t in tables}
    document = [option(group='B' if claim == 'different_label' else 'A', day=2 if claim == 'variants' else 1)]
    for dry in (True, False):
        result = spring.import_official(con, document, dry_run=dry, subjects_file=cfg.subjects_file)
        assert result['create'] == 1 and result['update'] == 0
        assert [tuple(r) for r in con.execute('SELECT * FROM spring_options WHERE official = 0')] == before['spring_options']
        for t in tables[1:]:
            assert [tuple(r) for r in con.execute(f'SELECT * FROM {t}')] == before[t]
    published = con.execute('SELECT * FROM spring_options WHERE official = 1').fetchone()
    assert published['id'] != oid and published['author_id'] is None and not published['hidden']
    assert con.execute('SELECT COUNT(*) FROM spring_options WHERE author_id = ?', (uid,)).fetchone()[0] == len(before['spring_options'])
    current = c.get('/api/spring/plan', params={'term': TERM}, headers=tma(10)).json()
    assert current['main'] == current['spare'] == saved['main'] == [oid]
    assert current['invalid'] == [oid]
    assert spring.import_official(con, document, dry_run=False, subjects_file=cfg.subjects_file)['update'] == 1


@pytest.mark.parametrize('switch', [False, True])
@pytest.mark.parametrize('action', ['old_button', 'same_second', 'new_button', 'fresh_page'])
def test_bot_correction_respects_apply_time(enabled, con, monkeypatch, switch, action):
    c, cfg = enabled
    uid = login(c, 10, 'student10')['id']
    applied(c)
    before = [tuple(r) for r in con.execute('SELECT * FROM schedule_classes WHERE user_id = ?', (uid,))]
    at = logic.core.now()
    lessons = [portal.Lesson(2, '11:00', '12:00', 'New course', 'lecture', '401', None)]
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
    cfg = dataclasses.replace(cfg, enable_spring_builder=switch)
    file = {'message_id': 7, 'from': {'id': 10}, 'chat': {'id': 10, 'type': 'private'},
            'document': {'file_id': 'F', 'file_name': 'page.html'}}
    if action == 'fresh_page':
        page.dates = lambda today: ['2027-03-01']
        assert asyncio.run(bot_dm._schedule(cfg, Http(), con, file))
    else:
        date = at + {'old_button': -1, 'same_second': 0, 'new_button': 1}[action]
        asyncio.run(bot_dm._tapped(cfg, Http(), con, {'id': 'q', 'from': {'id': 10}, 'data': 'st:2027-spring',
                     'message': {'message_id': 8, 'date': date, 'chat': file['chat'], 'reply_to_message': file}}))
        assert sent
    after = [tuple(r) for r in con.execute('SELECT * FROM schedule_classes WHERE user_id = ?', (uid,))]
    if action in ('old_button', 'same_second'):
        assert after == before
    else:
        assert after != before
        row = con.execute('SELECT subject, exact_end FROM schedule_classes WHERE user_id = ?', (uid,)).fetchone()
        assert tuple(row) == ('New course', 0)


@pytest.mark.parametrize('legacy', [False, True])
def test_old_correction_keeps_builder_week_after_term_rollover(enabled, con, monkeypatch, legacy):
    c, _ = enabled
    at = lambda day: int(dt.datetime.fromisoformat(day).replace(tzinfo=dt.timezone.utc).timestamp())
    set_clock(monkeypatch, lambda: at('2027-05-21'))
    uid = login(c, 10, 'student10')['id']
    applied(c)
    if legacy:
        con.execute('UPDATE schedule_classes SET applied_at = NULL WHERE user_id = ?', (uid,))
    before = [tuple(r) for r in con.execute('SELECT * FROM schedule_classes WHERE user_id = ?', (uid,))]
    set_clock(monkeypatch, lambda: at('2027-06-07'))
    assert schedules.my_week(con, uid) == ('2027-summer', [])
    lessons = [portal.Lesson(2, '11:00', '12:00', 'New course', 'lecture', '401', None)]
    result = schedules.save_schedule(con, uid, lessons, 'en', term='2027-summer',
                                     pick=True, pick_at=at('2027-05-20'))
    assert result == {'old': True}
    assert [tuple(r) for r in con.execute('SELECT * FROM schedule_classes WHERE user_id = ?', (uid,))] == before


@pytest.mark.parametrize('builder,old_end,page_end,moved', [
    (True, '10:00', '10:00', 1), (True, '09:50', '10:00', 0),
    (False, '10:00', '10:00', 0), (False, '09:50', '10:00', 1),
])
def test_bot_counts_effective_end_only_for_builder(enabled, con, monkeypatch, builder, old_end, page_end, moved):
    c, cfg = enabled
    uid = login(c, 10, 'student10')['id']
    con.execute('UPDATE schedule_classes SET ends = ?, exact_end = ?, term = ? WHERE user_id = ?',
                (old_end, int(builder), TERM, uid))
    lesson = portal.Lesson(1, '09:00', page_end, 'Calculus', 'lecture', '305', None)
    saved = schedules.my_week(con, uid)[1]
    assert schedules._merge(saved, [lesson], 'en')[0]['moved'] == moved
    page = SimpleNamespace(name='', sid=None, lang='en', lessons=[lesson], dates=lambda today: ['2027-03-01'])
    monkeypatch.setattr(portal, 'page_html', lambda data: '')
    monkeypatch.setattr(portal, 'parse', lambda html: page)
    monkeypatch.setattr(portal, 'same_person', lambda *args: True)
    monkeypatch.setattr(bot_dm, '_bot_room', lambda *args: True)
    class Http:
        async def get(self, *args, **kwargs):
            return SimpleNamespace(content=b'', json=lambda: {'result': {'file_path': 'F'}})
    file = {'message_id': 7, 'chat': {'id': 10, 'type': 'private'}, 'document': {'file_id': 'F', 'file_name': 'page.html'}}
    got = asyncio.run(bot_dm._schedule(cfg, Http(), con, file))
    lang = con.execute('SELECT lang FROM users WHERE id = ?', (uid,)).fetchone()[0]
    expected = texts.bot_message(lang, 'sched_changed' if moved else 'sched_nochange', n=moved)[0]
    assert expected in got['text']


def test_restore_starts_new_report_round_without_resetting_quotas(enabled, con, monkeypatch):
    c, _ = enabled
    for tg in (10, 20, 30, 40, 50, 60, 70):
        login(c, tg, f'student{tg}')
    oid = add(c).json()['option']['id']
    other = add(c, option(day=2)).json()['option']['id']
    def report(tg, target=oid):
        return c.post(f'/api/spring/options/{target}/wrong', headers=tma(tg), json={'consent': spring.CONSENT})
    for tg in (20, 30, 40):
        assert report(tg).status_code == 200
    assert con.execute('SELECT hidden FROM spring_options WHERE id = ?', (oid,)).fetchone()[0] == 1
    spring.moderation(con, oid, hidden=False)
    # Clock deliberately does not advance: a timestamp-only reset loses same-second reports.
    assert report(20).json()['hidden'] is False
    assert report(50).json()['hidden'] is False
    assert report(60).json()['hidden'] is False
    assert report(70).json()['hidden'] is True
    assert con.execute('SELECT COUNT(*) FROM spring_reports WHERE option_id = ?', (oid,)).fetchone()[0] == 6
    monkeypatch.setattr(spring, 'REPORT_DAY', 1)
    assert report(20, other).status_code == 429


@pytest.mark.parametrize('change', ['unchanged', 'portal', 'builder', 'delete', 'update', 'same_upload', 'during_answer', 'legacy'])
def test_feedback_never_keeps_text_from_replaced_week(enabled, con, change):
    c, cfg = enabled
    c.app.state.cfg = dataclasses.replace(cfg, board='all')
    assistant_quota._HITS.clear()  # the per-person limit lives in memory: a fresh one per case
    uid = login(c, 10, 'student10')['id']
    v = logic.Viewer(uid, 'user', True)
    question = 'Where is my class and the gym?'
    def replace_week():
        lessons = [portal.Lesson(2, '11:00', '12:00', 'New course', 'lecture', '401', None)]
        return schedules.save_schedule(con, uid, lessons, 'en', term=TERM)
    _, allowed = assistant.prompt(con, v, {'q': question}, 'en')
    if change == 'during_answer':
        replace_week()
    answer = assistant.reply(con, json.dumps({'text': 'Calculus at 09:00 in 305.', 'actions': [],
                                             'known': True, 'topic': 'class and gym'}), allowed, 'en', question)
    if change == 'portal':
        replace_week()
    elif change == 'builder':
        applied(c)
    elif change == 'delete':
        schedules.drop_my_schedule(con, v)
    elif change == 'update':
        con.execute("UPDATE schedule_classes SET subject = 'Changed class', room = '401' WHERE user_id = ?", (uid,))
    elif change == 'same_upload':
        schedules.save_schedule(con, uid, [portal.Lesson(1, '09:00', '09:50', 'Calculus', 'lecture', '305', None, 'MATH101')], 'en', term=TERM)
    elif change == 'legacy':
        nonce = answer['mark'].rsplit('.', 3)[2]
        answer['pair'] = assistant_votes._sign('pair', nonce, question, answer['text'])
    response = c.post('/api/assistant/vote', headers=tma(10), json={
        'mark': answer['mark'], 'pair': answer['pair'], 'q': question, 'a': answer['text'],
        'vote': 'down', 'send': True, 'consent': assistant.DISLIKE_YES})
    assert response.status_code == 200
    assert response.json() == {'sent': change == 'unchanged'}
    kept = con.execute('SELECT q, a FROM assist_sent').fetchall()
    if change == 'unchanged':
        assert [tuple(r) for r in kept] == [(question, '[class] at [time] in [room].')]
    else:
        assert not kept
    assert con.execute("SELECT COUNT(*) FROM assist_marks WHERE kind = 'down'").fetchone()[0] == 1


@pytest.mark.parametrize('title', ['Contact @sample', 'Write sample@example.edu', 'example.edu', 'example.dev',
                                  'https://example.test/course', 'example\u3002edu', 'example[.]com', '+7 (700) 000-00-00', '\uff20sample',
                                  'Contact (700) 000-00-00', 'Node.js (700) 000-00-00', 'https://node.js', 'node.js.example.com'])
def test_official_unknown_title_refuses_contacts_atomically(enabled, con, title):
    _, cfg = enabled
    bad = option('UNKNOWN') | {'subject': title}
    for dry in (True, False):
        with pytest.raises(logic.ApiError, match='bad_input'):
            spring.import_official(con, [option(), bad], dry_run=dry, subjects_file=cfg.subjects_file)
        assert con.execute('SELECT COUNT(*) FROM spring_options').fetchone()[0] == 0


@pytest.mark.parametrize('title', ['University Algebra II', 'Physics 2026-2027', 'Web Development with Node.js'])
def test_official_unknown_title_keeps_university_title(enabled, con, title):
    _, cfg = enabled
    spring.import_official(con, [option('UNKNOWN') | {'subject': title}], dry_run=False, subjects_file=cfg.subjects_file)
    assert con.execute('SELECT subject FROM spring_options').fetchone()[0] == title


def test_official_import_error_names_rejected_title(enabled, con, tmp_path):
    _, cfg = enabled
    title = 'Contact (700) 000-00-00'
    path = tmp_path / 'official.json'
    path.write_text(json.dumps([option(), option('UNKNOWN') | {'subject': title}]))
    for mode in ('--dry-run', '--write'):
        with pytest.raises(SystemExit) as caught:
            admin_spring.run(con, cfg, ['spring', 'import', str(path), mode])
        assert str(caught.value) == f'Invalid spring file: subject: {title}'
        assert con.execute('SELECT COUNT(*) FROM spring_options').fetchone()[0] == 0


@pytest.mark.parametrize('banned', [False, True])
def test_account_erasure_resets_timetable_counter_on_kept_row(enabled, con, banned):
    c, _ = enabled
    uid = login(c, 10, 'student10')['id']
    applied(c)
    other = login(c, 20, 'student20')['id']
    other_revision = con.execute('SELECT schedule_revision FROM users WHERE id = ?', (other,)).fetchone()[0]
    assert con.execute('SELECT schedule_revision FROM users WHERE id = ?', (uid,)).fetchone()[0] > 0
    if banned:
        con.execute('UPDATE users SET banned_at = ? WHERE id = ?', (logic.core.now(), uid))
    logic.account.delete_me(con, logic.Viewer(uid, 'user', True))
    row = con.execute('SELECT tg_id, schedule_revision FROM users WHERE id = ?', (uid,)).fetchone()
    assert row is not None and row['schedule_revision'] == 0
    assert row['tg_id'] == 10 if banned else row['tg_id'] < 0
    assert con.execute('SELECT COUNT(*) FROM schedule_classes WHERE user_id = ?', (uid,)).fetchone()[0] == 0
    assert con.execute('SELECT schedule_revision FROM users WHERE id = ?', (other,)).fetchone()[0] == other_revision


def test_forum_off_keeps_builder_catalogue_but_hides_subject_cards(enabled):
    c, cfg = enabled
    login(c, 10, 'student10')
    off = dataclasses.replace(cfg, enable_forum=False)
    with TestClient(app.create(off)) as client:
        response = add(client)
        assert response.status_code == 200
        assert response.json()['option']['subject'] == 'Catalogue Algebra'
        assert client.get('/api/subjects', headers=tma(10)).status_code == 404
        assert not client.get('/api/me', headers=tma(10)).json().get('subjects')


@pytest.mark.parametrize('operation', ['add', 'plan', 'report', 'apply'])
@pytest.mark.parametrize('feature_consent', [False, True])
def test_builder_writes_require_current_policy_under_lock(enabled, con, monkeypatch, operation, feature_consent):
    c, cfg = enabled
    uid = login(c, 10, 'student10')['id']
    login(c, 20, 'student20')
    oid = add(c, user=20).json()['option']['id']
    state = save(c, [oid]).json()
    if not feature_consent:
        con.execute('DELETE FROM spring_consents WHERE user_id = ?', (uid,))
    original = spring.tx
    @contextmanager
    def old_policy(connection, **kwargs):
        # Simulate acceptance becoming stale between authentication and acquiring the write lock.
        connection.execute('UPDATE users SET policy_version = ? WHERE id = ?', (consents.PREVIOUS, uid))
        connection.execute('UPDATE students SET consent_version = ? WHERE user_id = ?', (consents.PREVIOUS, uid))
        with original(connection, **kwargs):
            yield
    monkeypatch.setattr(spring, 'tx', old_policy)
    tables = ('spring_options', 'spring_reports', 'spring_plans', 'spring_consents', 'schedule_classes')
    before = {t: [tuple(r) for r in con.execute(f'SELECT * FROM {t}')] for t in tables}
    v = logic.Viewer(uid, 'user', True)
    operations = {
        'add': lambda: spring.add_option(con, v, option(day=3), subjects_file=cfg.subjects_file),
        'plan': lambda: spring.save_plan(con, v, TERM, state),
        'report': lambda: spring.wrong(con, v, oid, {'consent': spring.CONSENT}),
        'apply': lambda: spring.apply(con, v, TERM, state | {'consent': spring.CONSENT}),
    }
    with pytest.raises(logic.ApiError) as caught:
        operations[operation]()
    assert caught.value.code == 'forbidden' and caught.value.message == 'consent'
    assert {t: [tuple(r) for r in con.execute(f'SELECT * FROM {t}')] for t in tables} == before
    monkeypatch.setattr(spring, 'tx', original)
    assert add(c, option(day=3)).json() == {'error': 'forbidden', 'message': 'consent'}
    consents.consent(con, v, consents.CONSENT)
    assert add(c, option(day=3)).status_code == 200
