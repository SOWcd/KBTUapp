"""Exercise the shipped sync script with local responses and a controlled clock; no network or game server."""
import json
import os
from pathlib import Path
import shutil
import subprocess

from kbtu.logic import mc_smp


def test_sync_expires_app_entries_and_erases_consumed_codes(tmp_path):
    script = tmp_path / 'mc-sync.sh'
    shutil.copyfile(Path(__file__).resolve().parents[2] / 'tools/mc-sync/mc-sync.sh', script)
    (tmp_path / 'mc-sync.env').write_text(f"TOKEN=test\nSERVER_DIR='{tmp_path}'\nRELOAD_CMD=reload\n")
    bins = tmp_path / 'bin'
    bins.mkdir()
    for name, body in {
        'date': 'printf "%s\\n" "$SYNC_NOW"',
        'curl': '''cat >/dev/null
echo pull >>"$PULL_LOG"
[ "$PULL_FAIL" = 0 ] || exit 22
while [ "$#" -gt 0 ]; do
  if [ "$1" = -o ]; then shift; cp "$PULL_FILE" "$1"; exit; fi
  shift
done
exit 1''',
        'reload': '[ "$RELOAD_FAIL" = 0 ] || exit 1\necho reload >>"$RELOAD_LOG"',
    }.items():
        tool = bins / name
        tool.write_text('#!/bin/sh\nset -eu\n' + body + '\n')
        tool.chmod(0o700)
    extra = {'uuid': mc_smp.offline_uuid('Extra_Admin'), 'name': 'Extra_Admin'}
    players = [{'uuid': mc_smp.offline_uuid(n), 'name': n, 'code': code} for n, code in
               [('Used_Player', 'AAAAAAAAAA'), ('New_Player', 'BBBBBBBBBB')]]
    (tmp_path / 'extra.json').write_text(json.dumps([extra]))
    payload = tmp_path / 'response.json'
    payload.write_text(json.dumps(players))
    consumed = tmp_path / 'consumed-codes.csv'
    consumed.write_text('Used_Player,AAAAAAAAAA\r\n')
    start = mc_smp.ERASE - 7200
    env = {**os.environ, 'PATH': f'{bins}:{os.environ["PATH"]}', 'SYNC_NOW': str(start),
           'PULL_FILE': str(payload), 'PULL_FAIL': '0', 'PULL_LOG': str(tmp_path / 'pulls'),
           'RELOAD_FAIL': '0', 'RELOAD_LOG': str(tmp_path / 'reloads')}

    def run(at, fail='0', reload_fail='0'):
        env.update(SYNC_NOW=str(at), PULL_FAIL=fail, RELOAD_FAIL=reload_fail)
        result = subprocess.run(['sh', str(script)], env=env, capture_output=True, text=True, timeout=10)
        assert result.returncode == int(reload_fail), result.stderr
        return json.loads((tmp_path / 'whitelist.json').read_text()), (tmp_path / 'join-codes.csv').read_text()

    initial = run(start)
    assert {r['name'] for r in initial[0]} == {'Used_Player', 'New_Player', 'Extra_Admin'}
    assert initial[1] == 'New_Player,BBBBBBBBBB\n'
    assert run(start + 3599, fail='1') == initial
    assert run(start + 3600, fail='1', reload_fail='1') == ([extra], '')
    assert (tmp_path / '.reload').exists()
    assert run(start + 3601, fail='1') == ([extra], '')
    assert not (tmp_path / '.reload').exists()  # failed reload retries even without a successful pull
    assert consumed.read_text() == 'Used_Player,AAAAAAAAAA\n'
    assert run(start + 3602) == initial  # recovery cannot revive a consumed code
    payload.write_text('{}')  # a malformed 200 must not refresh the successful-pull timestamp
    assert run(start + 3603) == initial
    assert (tmp_path / '.mc-sync-last-pull').read_text().strip() == str(start + 3602)
    payload.write_text('[]')
    assert run(start + 3604) == ([extra], '')
    assert consumed.read_text()  # an empty mid-season pull cannot erase consumption history
    pulls = (tmp_path / 'pulls').read_text()
    for failure in ('1', '0'):
        consumed.write_text('Used_Player,AAAAAAAAAA\n')
        assert run(mc_smp.ERASE, fail=failure) == ([extra], '')
        assert consumed.read_text() == ''
    assert (tmp_path / 'pulls').read_text() == pulls  # erasure needs no pull, empty or otherwise
