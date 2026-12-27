import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { ScriptTarget, transpileModule } from 'typescript';
import { expect, it, vi } from 'vitest';

// Run each screen's actual read callbacks, including the stale-response guards: the post's screen (Thread) and my
// anonymous post's replies (ChannelReply).
type Screen = 'Thread' | 'ChannelReply';
function setup(screen: Screen) {
  const source = readFileSync(new URL(`./${screen}.svelte`, import.meta.url), 'utf8');
  const flow = source.slice(source.indexOf(screen === 'Thread' ? '  const commentKey' : '  function load() {'), source.indexOf(screen === 'Thread' ? '  onMount(() => {' : '  $effect(() => { untrack(load);'));
  const read = vi.fn();
  const context = {
    pid: 1, id: 1, closed: false, loadTurn: 0, turn: 0, loadFailed: false, offline: false, again: undefined, going: 0, missed: false, loading: 0,
    mine: null as unknown[] | null, threads: {} as Record<number, unknown[]>,
    cursor: null, paging: false, depth: 1, latestCount: 0,
    api: { channelThread: async () => ({ items: await read(), cursor: null }), channelReplies: read }, learn: vi.fn(),
    setTimeout: vi.fn(), clearTimeout: vi.fn(), Date, load: () => {}, // this realm's Date: a test moves its clock
  };
  const code = transpileModule(`${flow}\nglobalThis.load = load;`, { compilerOptions: { target: ScriptTarget.ESNext } }).outputText;
  runInNewContext(code, context);
  return { source, context, read, rows: () => screen === 'Thread' ? context.threads[1] ?? null : context.mine,
    failed: () => screen === 'Thread' ? context.offline : context.loadFailed };
}
const SCREENS = ['Thread', 'ChannelReply'] as const;

it.each(SCREENS)('%s distinguishes a failed first read from a successful empty retry', async (sheet) => {
  const h = setup(sheet);
  h.read.mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce([]);
  h.context.load();
  await vi.waitFor(() => expect(h.failed()).toBe(true));
  expect(h.rows()).toBeNull();
  expect(h.source).toContain(sheet === 'Thread' ? "<button onclick={load}>{t('common.retry')}</button>" : "<EmptyState title={t('common.offline')} onretry={load} />");
  h.context.load();
  await vi.waitFor(() => expect(h.failed()).toBe(false));
  expect(h.rows()).toEqual([]);
  expect(h.read).toHaveBeenCalledTimes(2);
});

it.each(SCREENS)('%s keeps cached replies through failure and ignores stale failures', async (sheet) => {
  const h = setup(sheet);
  const rows = [{ id: 3, body: 'Test reply', state: 'sent' }];
  h.read.mockResolvedValueOnce(rows).mockRejectedValueOnce(new Error('offline'));
  h.context.load();
  await vi.waitFor(() => expect(h.rows()).toEqual(rows));
  h.context.load();
  await vi.waitFor(() => expect(h.failed()).toBe(true));
  expect(h.rows()).toEqual(rows);
  let reject!: (error: Error) => void;
  h.read.mockImplementationOnce(() => new Promise((_, no) => { reject = no; })).mockResolvedValueOnce([]);
  h.context.load(); h.context.load();
  if (sheet === 'Thread') reject(new Error('offline')); // its queued read starts only after the current one ends
  await vi.waitFor(() => expect(h.failed()).toBe(false));
  if (sheet !== 'Thread') reject(new Error('offline'));
  await Promise.resolve(); await Promise.resolve();
  expect(h.failed()).toBe(false);
  expect(h.rows()).toEqual([]);
});


it('Thread accepts each busy read and coalesces live updates into one follow-up', async () => {
  const h = setup('Thread');
  const pending: ((rows: unknown[]) => void)[] = [];
  h.read.mockImplementation(() => new Promise((done) => { pending.push(done); }));
  h.context.load();
  for (let n = 0; n < 20; n++) h.context.load();
  expect(h.read).toHaveBeenCalledTimes(1);
  const first = [{ id: 1, state: 'sent' }], second = [{ id: 2, state: 'sent' }];
  pending[0](first);
  await vi.waitFor(() => expect(h.read).toHaveBeenCalledTimes(2));
  expect(h.rows()).toEqual(first); // no placeholder starvation while the follow-up is still pending
  for (let n = 0; n < 20; n++) h.context.load();
  expect(h.read).toHaveBeenCalledTimes(2);
  pending[1](second);
  await vi.waitFor(() => expect(h.read).toHaveBeenCalledTimes(3));
  expect(h.rows()).toEqual(second);
  h.context.load();
  h.context.closed = true;
  pending[2]([]);
  await Promise.resolve(); await Promise.resolve(); await Promise.resolve();
  expect(h.rows()).toEqual(second);
  expect(h.read).toHaveBeenCalledTimes(3);
});

it('Thread leaves its follow-up pending until sending ends', async () => {
  const h = setup('Thread');
  let done!: (rows: unknown[]) => void;
  h.read.mockImplementationOnce(() => new Promise((resolve) => { done = resolve; })).mockResolvedValue([]);
  h.context.load(); h.context.load();
  h.context.going = 1;
  done([]);
  await vi.waitFor(() => expect(h.context.loading).toBe(0));
  expect(h.read).toHaveBeenCalledTimes(1);
  expect(h.context.missed).toBe(true);
  h.context.going = 0; h.context.load(); // deliver's finally resumes the deferred read
  await vi.waitFor(() => expect(h.context.loading).toBe(0));
  expect(h.read).toHaveBeenCalledTimes(2);
  expect(h.context.missed).toBe(false);
});

it('Thread replaces a read whose line went dead and drops its late answer', async () => {
  const h = setup('Thread');
  let late!: (rows: unknown[]) => void;
  const rows = [{ id: 2, state: 'sent' }];
  h.read.mockImplementationOnce(() => new Promise((done) => { late = done; })).mockResolvedValueOnce(rows);
  h.context.load();
  const clock = vi.spyOn(Date, 'now').mockReturnValue(Date.now() + 15_000);
  h.context.load();
  clock.mockRestore();
  await vi.waitFor(() => expect(h.context.loading).toBe(0));
  expect(h.read).toHaveBeenCalledTimes(2);
  late([]);
  await Promise.resolve(); await Promise.resolve(); await Promise.resolve();
  expect(h.rows()).toEqual(rows);
});
