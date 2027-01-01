"""SMP intake: verified students, private exports, atomic names, consent and seasonal erasure."""
import csv
import dataclasses
import io
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from kbtu import admin, app as server, config, db, logic
from kbtu.logic import mc_smp
from helpers import env, ev_row, login, new_club, set_clock, tma  # noqa: F401

PRES, ALI, BOTA, ADMIN = 71, 72, 73, 74
BODY = {"nickname": "Test_Player", "discord": "test.player", "rules": True, "consent": mc_smp.CONSENT}


def setup(env, monkeypatch):
    base, cfg = env
    clock = [mc_smp.CLOSE - 86400]
    set_clock(monkeypatch, lambda: clock[0])
    ids = {tg: login(base, tg, f"test{tg}")["id"] for tg in (PRES, ALI, BOTA, ADMIN)}
    con = db.connect(cfg.db_path)
    oid = new_club(con, "Test SMP", True, ids[PRES])
    slug = con.execute("SELECT slug FROM orgs WHERE id = ?", (oid,)).fetchone()[0]
    cfg = dataclasses.replace(cfg, enable_mc_smp=True, mc_smp_org=slug, admins=frozenset({ADMIN}))
    return TestClient(server.create(cfg)), cfg, con, ids, clock, oid


def test_apply_retry_edit_withdraw_and_profile(env, monkeypatch):
    c, cfg, con, ids, clock, oid = setup(env, monkeypatch)
    first = c.put('/api/mc', headers=tma(ALI), json=BODY)
    assert first.status_code == 200, first.text
    assert first.headers['cache-control'].endswith('no-store')
    assert c.get('/api/mc', headers=tma(ALI)).headers['cache-control'].endswith('no-store')
    mine = first.json()['mine']
    assert len(mine['code']) == 10
    assert c.put('/api/mc', headers=tma(ALI), json=BODY).json()['mine'] == mine
    assert c.get('/api/mc', headers=tma(BOTA)).json()['mine'] is None
    # Names/year never accepted from the form; current profile supplies them to the organizers.
    changed = c.put('/api/mc', headers=tma(ALI), json={**BODY, 'discord': 'new.discord', 'name': 'Injected', 'year': 99}).json()['mine']
    assert changed['code'] == mine['code']
    apps = c.get('/api/mc/apps', headers=tma(PRES)).json()
    assert apps[0]['name'] != 'Injected' and apps[0]['year'] == 2 and 'code' not in apps[0]
    changed = c.put('/api/mc', headers=tma(ALI), json={**BODY, 'nickname': 'Other_Player'}).json()['mine']
    assert changed['code'] != mine['code']
    assert c.delete('/api/mc', headers=tma(ALI)).json()['mine'] is None
    assert not con.execute('SELECT 1 FROM mc_applications').fetchone()
    assert mc_smp.whitelist(con, cfg) == ''


@pytest.mark.parametrize('field,value', [('nickname', 'ab'), ('nickname', 'a'*17), ('nickname', 'bad-name'),
    ('nickname', '\u0430bc'), ('nickname', 'abc\n'), ('nickname', None), ('discord', ''), ('discord', ' '*3),
    ('discord', 'a'*81), ('discord', 'a\nb'), ('rules', False), ('rules', 1), ('consent', 'wrong')])
def test_validation(env, monkeypatch, field, value):
    c, _, con, *_ = setup(env, monkeypatch)
    assert c.put('/api/mc', headers=tma(ALI), json={**BODY, field: value}).status_code == 400
    assert not con.execute('SELECT 1 FROM mc_applications').fetchone()


def test_student_verification_and_org_rights(env, monkeypatch):
    c, cfg, con, ids, clock, oid = setup(env, monkeypatch)
    for tg in (ALI, BOTA, ADMIN):
        assert c.get('/api/mc/apps', headers=tma(tg)).status_code == 403
        assert c.post('/api/mc/csv', headers=tma(tg)).status_code == 403
    assert c.put('/api/mc', headers=tma(999), json=BODY).status_code in (401, 403)
    con.execute('UPDATE students SET manual = 1 WHERE user_id = ?', (ids[ALI],))
    assert c.put('/api/mc', headers=tma(ALI), json=BODY).status_code in (401, 403)
    con.execute("UPDATE students SET manual = 0, consent_version = 'staff' WHERE user_id = ?", (ids[ALI],))
    assert c.put('/api/mc', headers=tma(ALI), json=BODY).status_code == 403
    # A borrowed founder role must not grant access to applications.
    with pytest.raises(logic.ApiError):
        mc_smp.applications(con, logic.Viewer(ids[ADMIN], 'admin', True, staff_org=oid, lent_full=True), cfg)


def test_event_export_links_only_the_hosts_authorized_smp_intake(env, monkeypatch):
    from kbtu.routes.shared import Setup
    from kbtu.texts.exports import SMP_APPLICATIONS

    sent = []

    async def capture(self, tg_id, name, data, caption):
        sent.append((tg_id, list(csv.reader(io.StringIO(data.decode('utf-8-sig')), delimiter=';'))))

    monkeypatch.setattr(Setup, 'send_file', capture)
    c, cfg, con, ids, clock, oid = setup(env, monkeypatch)
    ev_row(con, org=oid, by=ids[PRES], start=clock[0] + 3600)
    other = new_club(con, 'Other club', True, ids[PRES])
    ev_row(con, id=2, org=other, by=ids[PRES], start=clock[0] + 3600)
    assert c.put('/api/mc', headers=tma(ALI), json=BODY).status_code == 200
    # Two event attendees, one SMP applicant: the count must come from the separate intake.
    for tg in (ALI, BOTA):
        assert c.post('/api/events/1/registration', headers=tma(tg)).status_code == 200

    def export(eid=1, client=c):
        assert client.post(f'/api/events/{eid}/attendees/export', headers=tma(PRES)).status_code == 204
        assert sent[-1][0] == PRES
        return sent[-1][1]

    for lang in ('ru', 'kk', 'en'):
        con.execute('UPDATE users SET lang = ? WHERE id = ?', (lang, ids[PRES]))
        table = export()
        assert len(table) == 4  # header, two attendees, one link
        assert table[-1] == [SMP_APPLICATIONS[lang].format(n=1), f'https://t.me/{cfg.bot_username}?startapp=mc_apps']
        assert BODY['nickname'] not in str(table) and BODY['discord'] not in str(table)

    assert len(export(2)) == 1  # another club, even with the same organizer
    assert len(export(client=TestClient(server.create(dataclasses.replace(cfg, enable_mc_smp=False))))) == 3
    assert mc_smp.event_applications_count(con, logic.Viewer(ids[ADMIN], 'admin', True, staff_org=oid, lent_full=True), cfg, oid) is None
    # A custom events-only role can export attendees but must not see the SMP count or link.
    role = con.execute("INSERT INTO org_roles (org_id, name, color, level, rights, created_at) VALUES (?, 'Events only', '#777777', 'head', 'events', 0)", (oid,)).lastrowid
    con.execute("UPDATE org_members SET role = 'head', role_id = ? WHERE org_id = ? AND user_id = ?", (role, oid, ids[PRES]))
    assert len(export()) == 3
    assert c.get('/api/mc/apps', headers=tma(PRES)).status_code == 403
    con.execute("UPDATE org_roles SET rights = 'events,casting' WHERE id = ?", (role,))
    # The intake's eligibility/retention filters also apply to its count, including a genuine zero.
    con.execute('UPDATE users SET banned_at = ? WHERE id = ?', (clock[0], ids[ALI]))
    assert export()[-1][0] == SMP_APPLICATIONS['en'].format(n=0)
    con.execute('UPDATE users SET banned_at = NULL WHERE id = ?', (ids[ALI],))
    clock[0] = mc_smp.ERASE
    assert export()[-1][0] == SMP_APPLICATIONS['en'].format(n=0)


def test_case_insensitive_claim_is_atomic(env, monkeypatch):
    c, cfg, con, ids, clock, oid = setup(env, monkeypatch)
    def claim(tg, nick):
        connection = db.connect(cfg.db_path)
        try:
            mc_smp.save(connection, logic.Viewer(ids[tg], 'user', True), cfg, {**BODY, 'nickname': nick})
            return 'ok'
        except logic.ApiError as e:
            return e.code
        finally:
            connection.close()
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(claim, ALI, 'Same_Name'), pool.submit(claim, BOTA, 'same_name')]
        assert sorted(j.result() for j in jobs) == ['conflict', 'ok']
    assert con.execute('SELECT COUNT(*) FROM mc_applications').fetchone()[0] == 1
    # A student and the team at once: two tables, one nick.
    def let_in(nick):
        connection = db.connect(cfg.db_path)
        try:
            mc_smp.graduate_add(connection, logic.Viewer(ids[PRES], 'user', True), cfg, {'nickname': nick})
            return 'ok'
        except logic.ApiError as e:
            return e.code
        finally:
            connection.close()
    con.execute('DELETE FROM mc_applications')
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(claim, ALI, 'Next_Name'), pool.submit(let_in, 'next_name')]
        assert sorted(j.result() for j in jobs) == ['conflict', 'ok']
    assert len(mc_smp._pairs(con, cfg)) == 1


def test_dates_retention_and_deleted_account(env, monkeypatch):
    c, cfg, con, ids, clock, oid = setup(env, monkeypatch)
    assert c.put('/api/mc', headers=tma(ALI), json=BODY).status_code == 200
    clock[0] = mc_smp.CLOSE - 1
    assert c.put('/api/mc', headers=tma(ALI), json=BODY).status_code == 200
    clock[0] += 1
    assert c.put('/api/mc', headers=tma(BOTA), json={**BODY, 'nickname': 'Late_Player'}).status_code == 409
    assert c.get('/api/mc', headers=tma(ALI)).json()['mine']['code']
    assert c.put('/api/mc', headers=tma(ALI), json=BODY).status_code == 409  # edits close on Dec 31
    assert c.delete('/api/mc', headers=tma(ALI)).json()['mine'] is None  # consent withdrawal never closes
    c.put('/api/mc', headers=tma(ALI), json=BODY)
    clock[0] = mc_smp.ERASE
    assert mc_smp.whitelist(con, cfg) == ''  # never wait for the nightly job to protect exports
    assert c.get('/api/mc/apps', headers=tma(PRES)).json() == []
    mc_smp.forget(con)
    assert not con.execute('SELECT 1 FROM mc_applications').fetchone()
    clock[0] = mc_smp.CLOSE - 1
    c.put('/api/mc', headers=tma(ALI), json=BODY)
    con.execute('DELETE FROM users WHERE id = ?', (ids[ALI],))
    assert not con.execute('SELECT 1 FROM mc_applications').fetchone()


def test_switch_and_missing_org_fail_closed(env, monkeypatch):
    c, cfg, con, ids, clock, oid = setup(env, monkeypatch)
    c.put('/api/mc', headers=tma(ALI), json=BODY)
    assert c.post('/api/mc/grads', headers=tma(PRES), json={'nickname': 'Old_Miner'}).status_code == 200
    for changed in (dataclasses.replace(cfg, enable_mc_smp=False), dataclasses.replace(cfg, mc_smp_org='missing')):
        off = TestClient(server.create(changed))
        assert off.get('/api/mc', headers=tma(ALI)).status_code == 404
        assert off.put('/api/mc', headers=tma(ALI), json=BODY).status_code == 404
        assert off.get('/api/mc/apps', headers=tma(PRES)).status_code == 404
        assert off.post('/api/mc/csv', headers=tma(PRES)).status_code == 404
        assert off.get('/api/mc/grads', headers=tma(PRES)).status_code == 404
        assert off.post('/api/mc/grads', headers=tma(PRES), json={'nickname': 'New_Miner'}).status_code == 404
        assert off.delete('/api/mc/grads/1', headers=tma(PRES)).status_code == 404
        assert mc_smp.whitelist(con, changed) == ''
        if not changed.enable_mc_smp:
            assert 'mc' in off.get('/api/me', headers=tma(ALI)).json()['off']
    # Sweep has no dependency on the switch, and is on the existing nightly path.
    clock[0] = mc_smp.ERASE
    mc_smp.forget(con)
    assert not con.execute('SELECT 1 FROM mc_applications').fetchone()


def test_signed_csv_formula_escaping_expiry_and_revocation(env, monkeypatch):
    c, cfg, con, ids, clock, oid = setup(env, monkeypatch)
    c.put('/api/mc', headers=tma(ALI), json={**BODY, 'discord': '=1+1'})
    url = c.post('/api/mc/csv', headers=tma(PRES)).json()['url']
    result = c.get(url)
    assert result.status_code == 200 and result.headers['cache-control'].endswith('no-store')
    table = list(csv.reader(io.StringIO(result.text.lstrip('\ufeff'))))
    assert table[0] == ['name', 'year', 'minecraft', 'discord']
    assert table[1][-1] == "'=1+1"
    assert c.get(url[:-1] + ('a' if url[-1] != 'a' else 'b')).status_code == 403
    assert c.get(url.rsplit('k=', 1)[0] + 'k=%C3%A9').status_code == 403
    clock[0] += 61
    assert c.get(url).status_code == 403
    clock[0] -= 61
    con.execute("UPDATE org_members SET role = 'member' WHERE user_id = ? AND org_id = ?", (ids[PRES], oid))
    assert c.get(url).status_code == 403
    logs = con.execute("SELECT data FROM audit_log WHERE action LIKE 'mc_%'").fetchall()
    assert all('Test_Player' not in str(r[0]) and '=1+1' not in str(r[0]) for r in logs)


def test_whitelist_cli_filters_ineligible_and_is_headerless(env, monkeypatch, capsys):
    c, cfg, con, ids, clock, oid = setup(env, monkeypatch)
    code = c.put('/api/mc', headers=tma(ALI), json=BODY).json()['mine']['code']
    monkeypatch.setattr(config, 'load', lambda: cfg)
    admin.main(['mc', 'whitelist'])
    assert capsys.readouterr().out == f'Test_Player,{code}\n'
    con.execute('UPDATE users SET banned_at = ? WHERE id = ?', (clock[0], ids[ALI]))
    admin.main(['mc', 'whitelist'])
    assert capsys.readouterr().out == ''
    con.execute('UPDATE users SET banned_at = NULL, delete_at = ? WHERE id = ?', (clock[0], ids[ALI]))
    assert mc_smp.whitelist(con, cfg) == ''


def test_sync_token_scope_rotation_revocation_and_shape(env, monkeypatch):
    c, cfg, con, ids, clock, oid = setup(env, monkeypatch)
    code = c.put('/api/mc', headers=tma(ALI), json=BODY).json()['mine']['code']
    for tg in (ALI, BOTA, ADMIN):  # only the org's recruitment team, never global staff
        assert c.post('/api/mc/sync-token', headers=tma(tg)).status_code == 403
        assert c.delete('/api/mc/sync-token', headers=tma(tg)).status_code == 403
    assert c.get('/api/mc/sync-token', headers=tma(PRES)).json() == {'since': None, 'fetchedAt': None}
    made = c.post('/api/mc/sync-token', headers=tma(PRES)).json()
    token = made['token']
    assert made['since'] == clock[0] and c.get('/api/mc/sync-token', headers=tma(PRES)).json().get('token') is None
    assert con.execute('SELECT COUNT(*) FROM mc_sync_tokens WHERE digest = ?', (token.encode(),)).fetchone()[0] == 0  # digest only
    pull = lambda t=token: c.get('/api/mc/whitelist', headers={'Authorization': f'Bearer {t}'})
    r = pull()
    assert r.status_code == 200 and r.headers['cache-control'].endswith('no-store')
    # Exactly what whitelist.json and the join step need; no name, year, Discord or Telegram.
    assert r.json() == [{'uuid': mc_smp.offline_uuid('Test_Player'), 'name': 'Test_Player', 'code': code}]
    assert mc_smp.offline_uuid('Notch') == 'b50ad385-829d-3141-a216-7e7d7539ba7f'
    assert pull().status_code == 429
    clock[0] += mc_smp.SYNC_GAP
    for bad in ({}, {'Authorization': token}, {'Authorization': 'Bearer x'}, {'Authorization': f'Bearer {token[:-1]}A' if token[-1] != 'A' else f'Bearer {token[:-1]}B'}):
        assert c.get('/api/mc/whitelist', headers=bad).status_code in (401, 403)
    # A withdrawn application drops out; a renamed one follows with its new pair.
    renamed = c.put('/api/mc', headers=tma(ALI), json={**BODY, 'nickname': 'New_Name'}).json()['mine']['code']
    assert [(x['name'], x['code']) for x in pull().json()] == [('New_Name', renamed)]
    c.delete('/api/mc', headers=tma(ALI))
    clock[0] += mc_smp.SYNC_GAP
    assert pull().json() == []
    # Rotation kills the old token; revocation kills the new one.
    clock[0] += mc_smp.SYNC_GAP
    fresh = c.post('/api/mc/sync-token', headers=tma(PRES)).json()['token']
    assert pull().status_code == 403 and pull(fresh).status_code == 200
    assert c.delete('/api/mc/sync-token', headers=tma(PRES)).json() == {'since': None, 'fetchedAt': None}
    clock[0] += mc_smp.SYNC_GAP
    assert pull(fresh).status_code == 403
    # The issuer losing the recruitment right stops the token, as with the CSV link.
    clock[0] += mc_smp.SYNC_GAP
    third = c.post('/api/mc/sync-token', headers=tma(PRES)).json()['token']
    con.execute("UPDATE org_members SET role = 'member' WHERE user_id = ? AND org_id = ?", (ids[PRES], oid))
    assert pull(third).status_code == 403
    assert mc_smp._sync_state(con, cfg, oid)['since'] is None  # the team sees a dead token as none
    # Off switch and the seasonal erase.
    con.execute("UPDATE org_members SET role = 'president' WHERE user_id = ? AND org_id = ?", (ids[PRES], oid))
    clock[0] += mc_smp.SYNC_GAP
    assert pull(third).status_code == 200
    assert TestClient(server.create(dataclasses.replace(cfg, enable_mc_smp=False))).get(
        '/api/mc/whitelist', headers={'Authorization': f'Bearer {third}'}).status_code == 404
    clock[0] = mc_smp.ERASE - 1
    mc_smp.forget(con)
    assert con.execute('SELECT 1 FROM mc_sync_tokens').fetchone()
    assert pull(third).status_code == 200
    clock[0] = mc_smp.ERASE
    assert pull(third).status_code == 403
    assert c.get('/api/mc/sync-token', headers=tma(PRES)).json() == {'since': None, 'fetchedAt': None}
    logic.stats_day(con)
    assert not con.execute('SELECT 1 FROM mc_sync_tokens').fetchone()
    assert c.post('/api/mc/sync-token', headers=tma(PRES)).status_code == 409
    assert not con.execute('SELECT 1 FROM mc_sync_tokens').fetchone()
    logs = con.execute("SELECT action, data FROM audit_log WHERE action LIKE 'mc_sync%'").fetchall()
    assert {a for a, _ in logs} == {'mc_sync_token', 'mc_sync_revoke', 'mc_sync'}
    assert all(token not in str(d) and 'Player' not in str(d) and 'New_Name' not in str(d) for _, d in logs)


def test_graduates_added_by_the_team_reach_the_server(env, monkeypatch):
    c, cfg, con, ids, clock, oid = setup(env, monkeypatch)
    code = c.put('/api/mc', headers=tma(ALI), json=BODY).json()['mine']['code']
    add = lambda nick, tg=PRES: c.post('/api/mc/grads', headers=tma(tg), json={'nickname': nick})
    for tg in (ALI, BOTA, ADMIN):  # the right that opens the applications, nobody else, global staff included
        assert c.get('/api/mc/grads', headers=tma(tg)).status_code == 403
        assert add('Old_Miner', tg).status_code == 403
        assert c.delete('/api/mc/grads/1', headers=tma(tg)).status_code == 403
    with pytest.raises(logic.ApiError):  # nor a borrowed founder role
        mc_smp.graduate_add(con, logic.Viewer(ids[ADMIN], 'admin', True, staff_org=oid, lent_full=True), cfg, {'nickname': 'Old_Miner'})
    for bad in ('ab', 'a' * 17, 'bad-name', '\u0430bc', 'abc\n', None, 5):
        assert add(bad).status_code == 400
    # The students' deadline is not the team's.
    clock[0] = mc_smp.CLOSE + 86400
    r = add('Old_Miner')
    assert r.status_code == 200 and r.headers['cache-control'].endswith('no-store')
    [g] = r.json()
    assert set(g) == {'id', 'nickname', 'code', 'by'} and g['by'] == logic.core.short_name(con.execute(
        "SELECT s.first_name, s.last_name, u.tg_first_name FROM users u JOIN students s ON s.user_id = u.id WHERE u.id = ?", (ids[PRES],)).fetchone())
    assert c.get('/api/mc/grads', headers=tma(PRES)).json() == [g]
    # Taken in any case, by a student or a graduate: the same bare refusal both ways.
    for nick in ('test_player', 'old_miner'):
        r = add(nick)
        assert r.status_code == 409 and r.json() == add('Old_Miner').json()
    clock[0] = mc_smp.CLOSE - 1
    assert c.put('/api/mc', headers=tma(BOTA), json={**BODY, 'nickname': 'OLD_MINER'}).status_code == 409
    # Every way to the server carries both, on every sync.
    token = c.post('/api/mc/sync-token', headers=tma(PRES)).json()['token']
    want = {('Test_Player', code), ('Old_Miner', g['code'])}
    for _ in range(2):
        got = c.get('/api/mc/whitelist', headers={'Authorization': f'Bearer {token}'}).json()
        assert {(x['name'], x['code']) for x in got} == want and all(set(x) == {'uuid', 'name', 'code'} for x in got)
        assert mc_smp.offline_uuid('Old_Miner') in {x['uuid'] for x in got}
        clock[0] += mc_smp.SYNC_GAP
    assert {tuple(x) for x in csv.reader(io.StringIO(mc_smp.whitelist(con, cfg)))} == want
    table = list(csv.reader(io.StringIO(c.get(c.post('/api/mc/csv', headers=tma(PRES)).json()['url']).text)))
    assert table[-1] == ['', 'graduate', 'Old_Miner', '']
    assert 'Old_Miner' not in c.get('/api/mc/apps', headers=tma(PRES)).text
    # The adder's account gone: the graduate stays, the link to the adder does not.
    con.execute('UPDATE mc_graduates SET added_by = ?', (ids[BOTA],))
    logic.account.delete_me(con, logic.Viewer(ids[BOTA], 'user', True))
    assert c.get('/api/mc/grads', headers=tma(PRES)).json() == [{**g, 'by': None}]
    # Another club's row is out of reach; taking off does not free the nick this season.
    other = new_club(con, 'Other club', True, ids[ALI])
    con.execute('UPDATE mc_graduates SET org_id = ?', (other,))
    assert c.delete(f"/api/mc/grads/{g['id']}", headers=tma(PRES)).json() == []
    assert con.execute('SELECT COUNT(*) FROM mc_graduates').fetchone()[0] == 1
    con.execute('UPDATE mc_graduates SET org_id = ?', (oid,))
    assert c.delete(f"/api/mc/grads/{g['id']}", headers=tma(PRES)).json() == []
    assert mc_smp.whitelist(con, cfg) == f'Test_Player,{code}\n'
    assert add('Old_Miner').status_code == 409
    [again] = add('Other_Miner').json()
    assert again['id'] != g['id']
    assert c.delete(f"/api/mc/grads/{g['id']}", headers=tma(PRES)).json() == [again]
    clock[0] = mc_smp.ERASE  # shut at the date itself, erased by the nightly job
    assert c.get('/api/mc/grads', headers=tma(PRES)).json() == [] and mc_smp.whitelist(con, cfg) == ''
    assert add('Late_Miner').status_code == 409
    mc_smp.forget(con)
    assert not con.execute('SELECT 1 FROM mc_graduates').fetchone()
    r = c.get('/api/mc/whitelist', headers={'Authorization': f'Bearer {token}'})
    assert r.status_code == 403
    logs = con.execute("SELECT action, data FROM audit_log WHERE action LIKE 'mc_grad%'").fetchall()
    assert {a for a, _ in logs} == {'mc_grads', 'mc_grad_add', 'mc_grad_remove'}
    assert all('Miner' not in str(d) and g['code'] not in str(d) for _, d in logs)


@pytest.mark.parametrize('release', ['withdraw', 'rename', 'delete_account', 'graduate'])
def test_issued_nick_stays_reserved_until_season_erasure(env, monkeypatch, release):
    c, cfg, con, ids, clock, oid = setup(env, monkeypatch)
    if release == 'graduate':
        [g] = c.post('/api/mc/grads', headers=tma(PRES), json={'nickname': BODY['nickname']}).json()
        assert c.delete(f"/api/mc/grads/{g['id']}", headers=tma(PRES)).status_code == 200
    else:
        first = c.put('/api/mc', headers=tma(ALI), json=BODY).json()['mine']
        assert c.put('/api/mc', headers=tma(ALI), json=BODY).json()['mine'] == first
        if release == 'rename':
            assert c.put('/api/mc', headers=tma(ALI), json={**BODY, 'nickname': 'Fresh_Player'}).status_code == 200
        elif release == 'withdraw':
            assert c.delete('/api/mc', headers=tma(ALI)).status_code == 200
        else:
            logic.account.delete_me(con, logic.Viewer(ids[ALI], 'user', True))
    for nick in (BODY['nickname'], BODY['nickname'].lower()):
        assert c.put('/api/mc', headers=tma(BOTA), json={**BODY, 'nickname': nick}).status_code == 409
        assert c.post('/api/mc/grads', headers=tma(PRES), json={'nickname': nick}).status_code == 409
    clock[0] = mc_smp.CLOSE + 1
    assert c.post('/api/mc/grads', headers=tma(PRES), json={'nickname': BODY['nickname']}).status_code == 409
    assert con.execute('SELECT 1 FROM mc_used_nicks WHERE nickname = ?', (BODY['nickname'],)).fetchone()
    clock[0] = mc_smp.ERASE
    mc_smp.forget(con)
    assert not con.execute('SELECT 1 FROM mc_used_nicks').fetchone()


def test_graduate_ceiling_and_burst_survive_removal(env, monkeypatch):
    c, cfg, con, ids, clock, oid = setup(env, monkeypatch)
    monkeypatch.setattr(mc_smp, 'GRAD_CAP', 2)
    monkeypatch.setattr(mc_smp, 'GRAD_BURST', 3)
    add = lambda nick: c.post('/api/mc/grads', headers=tma(PRES), json={'nickname': nick})
    assert add('First_Grad').status_code == 200
    roster = add('Second_Grad').json()
    assert add('Third_Grad').status_code == 429  # ceiling, before the burst is spent
    for g in roster:
        assert c.delete(f"/api/mc/grads/{g['id']}", headers=tma(PRES)).status_code == 200
    [third] = add('Third_Grad').json()
    assert c.delete(f"/api/mc/grads/{third['id']}", headers=tma(PRES)).status_code == 200
    assert add('Fourth_Grad').status_code == 429  # an empty roster does not refund the budget
    clock[0] += 600
    assert add('Fourth_Grad').status_code == 200
    assert con.execute('SELECT COUNT(*) FROM mc_used_nicks').fetchone()[0] == 4  # failed writes reserve nothing


def test_cli_whitelist_uses_one_read_snapshot(env, monkeypatch, capsys):
    c, cfg, con, ids, clock, oid = setup(env, monkeypatch)
    code = c.put('/api/mc', headers=tma(ALI), json=BODY).json()['mine']['code']
    original = mc_smp._list

    def between_reads(reader, settings):
        students = original(reader, settings)
        # Commit on another connection between the CLI's student and graduate reads.
        with db.tx(con):
            con.execute('DELETE FROM mc_applications')
            mc_smp.graduate_add(con, logic.Viewer(ids[PRES], 'user', True), cfg, {'nickname': 'Later_Grad'})
        return students

    monkeypatch.setattr(mc_smp, '_list', between_reads)
    monkeypatch.setattr(config, 'load', lambda: cfg)
    admin.main(['mc', 'whitelist'])
    assert capsys.readouterr().out == f'Test_Player,{code}\n'
    monkeypatch.setattr(mc_smp, '_list', original)
    assert mc_smp.whitelist(con, cfg).startswith('Later_Grad,')
