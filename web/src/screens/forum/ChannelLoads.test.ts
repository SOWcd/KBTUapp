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
    pid: 1, id: 1, closed: false, loadTurn: 0, turn: 0, loadFailed: false, offline: false, again: undefined, going: 0, missed: false,
    mine: null as unknown[] | null, threads: {} as Record<number, unknown[]>,
    cursor: null, paging: false, depth: 1, latestCount: 0,
    api: { channelThread: async () => ({ items: await read(), cursor: null }), channelReplies: read }, learn: vi.fn(),
    setTimeout: vi.fn(), clearTimeout: vi.fn(), load: () => {},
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
  await vi.waitFor(() => expect(h.failed()).toBe(false));
  reject(new Error('offline'));
  await Promise.resolve(); await Promise.resolve();
  expect(h.failed()).toBe(false);
  expect(h.rows()).toEqual([]);
});
