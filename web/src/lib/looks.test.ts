// The guard of the looks the owner approved (tools/looks.sh, e2e/approved-looks.md; CI's `looks` job).
import { execFileSync, spawnSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { afterAll, expect, it } from 'vitest';

const LIST = 'web/e2e/approved-looks.md';
const dir = mkdtempSync(join(tmpdir(), 'looks-'));
afterAll(() => rmSync(dir, { recursive: true }));
const git = (...a: string[]) => execFileSync('git', ['-c', 'user.name=t', '-c', 'user.email=t@t', '-c', 'commit.gpgsign=false', ...a], { cwd: dir, encoding: 'utf8' }).trim();
const put = (files: Record<string, string>) => { for (const [f, s] of Object.entries(files)) writeFileSync(join(dir, f), s); };
const commit = () => { git('add', '-A'); git('commit', '-qm', 'x', '--no-verify'); return git('rev-parse', 'HEAD'); };

it('a listed look changes only with the owner\'s dated words', () => {
  git('init', '-q');
  mkdirSync(join(dir, 'web/e2e/s'), { recursive: true });
  put({ [LIST]: '| Path |\n|---|\n| `web/e2e/s/menu-*.png` | #1 |\n', 'web/e2e/s/menu-dark.png': 'a', 'web/e2e/s/other.png': 'a' });
  const base = commit();
  const run = (body: string, change: () => void) => {
    git('checkout', '-q', '--detach', base);
    change();
    return spawnSync(resolve('tools/looks.sh'), [base, commit()], { cwd: dir, input: body }).status;
  };
  const edit = () => put({ 'web/e2e/s/menu-dark.png': 'b' });
  expect(run('', () => put({ 'web/e2e/s/other.png': 'b', 'web/e2e/s/menu-new.png': 'a' }))).toBe(0); // not listed; a new picture
  expect(run('A new menu.', edit)).toBe(1);
  expect(run('Owner asked: a new menu', edit)).toBe(1); // no date
  expect(run('Why.\r\nOwner asked: "a new menu" (Dec 23)\r\n', edit)).toBe(0);
  expect(run('', () => git('mv', 'web/e2e/s/menu-dark.png', 'web/e2e/s/gone.png'))).toBe(1);
  expect(run('', () => { edit(); put({ [LIST]: '| Path |\n|---|\n' }); })).toBe(1); // dropping the row doesn't help
  expect(run('', () => put({ [LIST]: '| Path |\n|---|\n' }))).toBe(1);
});

it('every listed path is a file in the repo', () => {
  const paths = [...readFileSync(resolve('..', LIST), 'utf8').matchAll(/^\| *`([^`]+)`/gm)].map((m) => m[1]);
  expect(paths.length).toBeGreaterThan(0);
  for (const p of paths) expect(execFileSync('git', ['ls-files', '--', p], { cwd: resolve('..'), encoding: 'utf8' }), p).not.toBe('');
});
