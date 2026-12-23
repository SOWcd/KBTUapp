import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { ScriptTarget, transpileModule } from 'typescript';
import { expect, it, vi } from 'vitest';

// Run each sheet's actual read callbacks, including the stale-response guards.
function setup(sheet: 'ChannelThread' | 'ChannelReply') {
  const source = readFileSync(new URL(`./${sheet}.svelte`, import.meta.url), 'utf8');
  const flow = source.slice(source.indexOf('  function load() {'), source.indexOf('  $effect(() => { untrack(load);'));
  const read = vi.fn();
  const context = {
    pid: 1, closed: false, loadTurn: 0, loadFailed: false, again: undefined, going: 0, missed: false,
    items: null as unknown[] | null, mine: null as unknown[] | null,
    api: { channelThread: read, channelReplies: read }, learn: vi.fn(),
    setTimeout: vi.fn(), clearTimeout: vi.fn(), load: () => {},
  };
  const code = transpileModule(`${flow}\nglobalThis.load = load;`, { compilerOptions: { target: ScriptTarget.ESNext } }).outputText;
  runInNewContext(code, context);
  return { source, context, read, rows: () => sheet === 'ChannelThread' ? context.items : context.mine };
}

it.each(['ChannelThread', 'ChannelReply'] as const)('%s distinguishes a failed first read from a successful empty retry', async (sheet) => {
  const h = setup(sheet);
  h.read.mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce([]);
  h.context.load();
  await vi.waitFor(() => expect(h.context.loadFailed).toBe(true));
  expect(h.rows()).toBeNull();
  expect(h.source).toContain("<EmptyState title={t('common.offline')} onretry={load} />");
  h.context.load();
  await vi.waitFor(() => expect(h.context.loadFailed).toBe(false));
  expect(h.rows()).toEqual([]);
  expect(h.read).toHaveBeenCalledTimes(2);
});

it.each(['ChannelThread', 'ChannelReply'] as const)('%s keeps cached replies through failure and ignores stale failures', async (sheet) => {
  const h = setup(sheet);
  const rows = [{ id: 3, body: 'Test reply', state: 'sent' }];
  h.read.mockResolvedValueOnce(rows).mockRejectedValueOnce(new Error('offline'));
  h.context.load();
  await vi.waitFor(() => expect(h.rows()).toEqual(rows));
  h.context.load();
  await vi.waitFor(() => expect(h.context.loadFailed).toBe(true));
  expect(h.rows()).toEqual(rows);
  let reject!: (error: Error) => void;
  h.read.mockImplementationOnce(() => new Promise((_, no) => { reject = no; })).mockResolvedValueOnce([]);
  h.context.load(); h.context.load();
  await vi.waitFor(() => expect(h.context.loadFailed).toBe(false));
  reject(new Error('offline'));
  await Promise.resolve(); await Promise.resolve();
  expect(h.context.loadFailed).toBe(false);
  expect(h.rows()).toEqual([]);
});
