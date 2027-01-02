import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { ScriptTarget, transpileModule } from 'typescript';
import { expect, it, vi } from 'vitest';
import { ApiErr, failKey, kindOf } from '../../lib/api/errors';
import type { LibState, LibTable } from '../../lib/api';

const source = readFileSync(new URL('./Library.svelte', import.meta.url), 'utf8');
const script = source.slice(source.indexOf('  let current ='), source.indexOf('  const pct ='))
  .replace('const lib = $derived(current ?? data.library);', "Object.defineProperty(globalThis, 'lib', { get: () => current ?? data.library });");
const code = transpileModule(`${script}
  globalThis.screen = { answer, opened, refresh, tap, get lib() { return lib; }, get table() { return table; }, get error() { return loadError; } };`,
  { compilerOptions: { target: ScriptTarget.ESNext } }).outputText;
const offline = new ApiErr('unavailable', 'network');
const sticker = 'KBTU-LIB-A';
const seated = (): LibState => ({ consent: true, hold: 10800, confirm: 300, blockedUntil: null, report: null,
  rooms: [{ id: 1, name: 'Room', free: 0, total: 1 }], mine: { table: 'A', room: 'Room', seat: 1, since: 1, until: 900, asked: 600 } });
const occupied: LibTable = { id: 1, label: 'A', room: 'Room', seats: ['mine'] };
const free: LibTable = { ...occupied, seats: ['free'] };
function deferred<T>() {
  let resolve!: (value: T) => void, reject!: (reason: unknown) => void;
  const promise = new Promise<T>((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
}

function library(initial: LibState | null = seated()) {
  const data = { library: initial };
  const api = { library: vi.fn<() => Promise<LibState>>(), libTable: vi.fn<(code: string) => Promise<LibTable>>(),
    libHere: vi.fn<() => Promise<LibState>>(), libLeave: vi.fn<() => Promise<LibState>>(), libReport: vi.fn() };
  const identity = (v: unknown) => v;
  const screen = runInNewContext(`${code}\nglobalThis.screen`, {
    data, api, ApiErr, failKey, kindOf, PREFIX: 'KBTU-LIB-', overlay: {}, session: {},
    $state: Object.assign(identity, { raw: identity }), $derived: identity, onMount: vi.fn(),
    accountRequest: () => new AbortController().signal, nowTs: () => 1, t: identity, say: vi.fn(),
    haptic: { tap: vi.fn(), ok: vi.fn(), error: vi.fn() }, sheets: { ask: async () => true },
  }) as { answer: (leave: boolean) => Promise<void>; opened: (code: string, next?: () => void) => Promise<void>;
    refresh: () => Promise<void>; tap: (n: number, seat: string) => Promise<void>;
    lib: LibState | null; table: LibTable | null; error: string | null };
  return { api, data, screen };
}

it.each([true, false])('restores both views after a lost seat reply and requires both reads to recover (leave: %s)', async (leave) => {
  const was = seated(), { api, screen } = library(was);
  api.libTable.mockResolvedValueOnce(occupied);
  await screen.opened(sticker);
  const write = deferred<LibState>(), corrective = deferred<LibState>();
  (leave ? api.libLeave : api.libHere).mockReturnValueOnce(write.promise);
  const fresh = { ...was, mine: leave ? null : { ...was.mine!, asked: null } };
  api.library.mockReturnValueOnce(corrective.promise).mockResolvedValueOnce(fresh);
  api.libTable.mockRejectedValueOnce(offline).mockResolvedValueOnce(leave ? free : occupied);

  const answer = screen.answer(leave);
  expect(screen.lib?.mine).toEqual(leave ? null : { ...was.mine, asked: null });
  expect(screen.table?.seats[0]).toBe(leave ? 'free' : 'mine');
  expect(was.mine?.asked).toBe(600);
  write.reject(offline);
  await answer;
  expect(screen.lib).toBe(was);
  expect(screen.table).toBe(occupied);
  corrective.resolve(fresh);
  await vi.waitFor(() => expect(screen.lib).toBe(fresh));
  expect(screen.error).toBe('common.offline');
  expect(api.library).toHaveBeenCalledTimes(1);
  expect(api.libTable).toHaveBeenCalledTimes(2);

  await screen.refresh();
  expect(screen.table).toBe(leave ? free : occupied);
  expect(screen.error).toBeNull();
  expect(api.libTable.mock.calls).toEqual([[sticker], [sticker], [sticker]]);
});

it('keeps aggregate and scan replies independent and keeps a table when a replacement fails', async () => {
  const { api, screen } = library(null);
  api.library.mockRejectedValueOnce(new ApiErr('need_student'));
  await screen.refresh();
  expect(screen.error).toBe('common.studentsOnly');
  const read = deferred<LibState>(), fresh = seated();
  api.library.mockReturnValueOnce(read.promise);
  const retry = screen.refresh();
  api.libTable.mockResolvedValueOnce(occupied).mockRejectedValueOnce(offline);
  await screen.opened(sticker);
  const continuation = vi.fn();
  await screen.opened('KBTU-LIB-B', continuation);
  expect(screen.table).toBe(occupied);
  expect(continuation).not.toHaveBeenCalled();
  expect(api.libTable).toHaveBeenCalledTimes(2);
  read.resolve(fresh);
  await retry;
  expect(screen.lib).toBe(fresh);
  expect(screen.error).toBeNull();
});

it('confirms while a report is stalled and accepts the reply after older reads arrive', async () => {
  const { api, data, screen } = library();
  api.libTable.mockResolvedValueOnce({ ...occupied, seats: ['mine', 'taken'] });
  await screen.opened(sticker);
  api.libReport.mockReturnValueOnce(new Promise(() => {}));
  void screen.tap(2, 'taken');
  await vi.waitFor(() => expect(api.libReport).toHaveBeenCalledOnce());
  const answer = deferred<LibState>(), read = deferred<LibState>();
  api.libHere.mockReturnValueOnce(answer.promise);
  api.library.mockReturnValueOnce(read.promise);
  api.libTable.mockResolvedValueOnce(occupied);
  const refresh = screen.refresh(), confirmed = screen.answer(false);
  expect(api.libHere).toHaveBeenCalledOnce();
  data.library = seated();
  read.resolve(seated());
  await refresh;
  expect(screen.lib?.mine?.asked).toBeNull();
  const fresh = seated();
  fresh.mine!.asked = null;
  answer.resolve(fresh);
  await confirmed;
  expect(screen.lib).toBe(fresh);
  expect(data.library).toBe(fresh);
});
