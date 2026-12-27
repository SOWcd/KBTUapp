import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { ScriptTarget, transpileModule } from 'typescript';
import { afterEach, expect, it, vi } from 'vitest';

// Recruiting's actions, each run from its own file without mounting the screen around it.
function run(file: string, from: string, to: string | null, name: string, context: Record<string, unknown>) {
  const source = readFileSync(new URL(file, import.meta.url), 'utf8'), start = source.indexOf(from), end = to == null ? source.length : source.indexOf(to, start);
  if (start < 0 || end < 0) throw new Error(`${file}: ${name} not found`);
  const code = transpileModule(`${source.slice(start, end)}\nglobalThis.action = ${name};`, { compilerOptions: { target: ScriptTarget.ESNext } }).outputText;
  const all: Record<string, unknown> = { say: vi.fn(), t: (k: string) => k, cw: (k: string) => k, haptic: { ok: vi.fn(), error: vi.fn(), tap: vi.fn() }, setTimeout, ...context };
  runInNewContext(code, all);
  return all as typeof all & { action: (...a: unknown[]) => unknown };
}
afterEach(() => vi.useRealTimers());

it('finishing a round first reads who applied since the board opened', async () => {
  const fresh = [{ id: 1, stage: 'new' }], roundApps = vi.fn(async () => fresh), ask = vi.fn(async () => false), sendRound = vi.fn();
  const h = run('./RoundBoard.svelte', '  async function finish()', '  // the stages row', 'finish',
    { r: { id: 9 }, apps: [], fresh: [], busy: false, waiting: 0, api: { roundApps, sendRound }, sheets: { ask } });
  await h.action();
  expect(roundApps).toHaveBeenCalledExactlyOnceWith(9);
  expect(h.apps).toBe(fresh);
  expect(roundApps.mock.invocationCallOrder[0]!).toBeLessThan(ask.mock.invocationCallOrder[0]!);
  expect(sendRound).not.toHaveBeenCalled();
  roundApps.mockRejectedValueOnce(new Error('offline')); // not known who waits: nobody is declined
  await h.action();
  expect(ask).toHaveBeenCalledTimes(1);
});

it('a vote that cannot move an invited applicant leaves the card open', async () => {
  const cur = { id: 3, stage: 'new', invited: false, votes: [] };
  const h = run('./RoundBoard.svelte', '  async function vote(', '  async function decide(', 'vote',
    { cur, busy: false, walking: false, stars: null, note: '', review: vi.fn(), api: { voteApp: async () => ({ stage: 'next' }) }, haptic: { warn: vi.fn(), select: vi.fn(), error: vi.fn() } });
  await h.action('no');
  expect(h.cur).toBe(cur);
  expect(cur).toMatchObject({ stage: 'next', invited: true });
  await h.action('next');
  expect(h.cur).toBeNull();
});

it.each([['vice', true], ['head', false]])('"New department" by a %s: a department %s', async (role, department) => {
  const saveTag = vi.fn(async () => ({ tags: [{ id: 4, name: 'Design' }] }));
  const h = run('./RoundSetup.svelte', '  async function makeTag()', '  const tagName', 'makeTag',
    { newTag: 'Design', org: 7, tags: [], deps: [], mem: { role }, RANK: { member: 1, head: 2, vice: 3, president: 4 }, TEAM_COLORS: ['#fff'], api: { saveTag } });
  await h.action();
  expect(saveTag).toHaveBeenCalledExactlyOnceWith(7, { name: 'Design', color: '#fff', department });
  expect(h.deps).toHaveLength(1);
});

it('a sent application asks to let the bot write', async () => {
  vi.useFakeTimers();
  const askDm = vi.fn();
  const h = run('../sheets/RoundApply.svelte', '  async function send()', '  // the interview (invited', 'send', {
    setTimeout: globalThis.setTimeout, r: { id: 9 }, ready: true, tried: false, busy: false, sent: false, editing: false, saved: '', snap: '', picks: [], source: 'club', org: 7,
    round: {}, payload: () => ({}), draft: { stamp: () => 1, discard: vi.fn() }, api: { applyRound: async () => ({}) }, ApiErr: class extends Error {},
    count: vi.fn(), burst: vi.fn(), loadAfisha: vi.fn(), askMarks: async () => {}, askDm });
  await h.action();
  await vi.advanceTimersByTimeAsync(1300);
  expect(askDm).toHaveBeenCalledExactlyOnceWith(undefined, false, 'join');
});

it.each([[false, 'join_5_abc'], [true, 'pres_5_abc']])('a club invite outlives a Microsoft sign-in (president: %s)', (pres, link) => {
  const asStudent = vi.fn();
  run('../../lib/state/links.ts', 'function acceptLink(', null, 'acceptLink', { data: { orgs: [] }, asStudent }).action(5, 'abc', pres);
  expect(asStudent).toHaveBeenCalledExactlyOnceWith(expect.any(Function), link);
});

it("an event's \"join the club\" never sends a second application", () => {
  const toggleJoin = vi.fn(), sheets = { roundApply: vi.fn(), club: vi.fn() }, org = { id: 5, recruiting: true, myRequest: null, round: { applied: true } as { applied: boolean } | null };
  const h = run('../sheets/EventSheet.svelte', '  const joinClub =', '  const oops =', 'joinClub', { data: { orgs: [org], small: [] }, toggleJoin, sheets });
  h.action(5);
  expect(toggleJoin).not.toHaveBeenCalled();
  expect(sheets.club).toHaveBeenCalledExactlyOnceWith(5);
  org.round = null;
  h.action(5);
  expect(toggleJoin).toHaveBeenCalledExactlyOnceWith(5);
});
