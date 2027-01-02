import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { ScriptTarget, transpileModule } from 'typescript';
import { afterEach, expect, it, vi } from 'vitest';
import { ApiErr } from '../../lib/api/errors';

const source = readFileSync(new URL('./Library.svelte', import.meta.url), 'utf8');
const deferred = () => { let resolve!: (v: any) => void, reject!: (e: unknown) => void; const promise = new Promise<any>((a, b) => { resolve = a; reject = b; }); return { promise, resolve, reject }; };
const state = () => ({ mine: { seat: 1, tableId: 1, asked: 600, until: 1000 }, consent: true, rooms: [{ id: 1, free: 2, total: 3 }] });
const table = () => ({ id: 1, label: 'A', room: 'Room', seats: ['mine', 'free'] });

// Exercise the actual component functions without a DOM, as askReplies.test.ts does for the writers.
function harness(proxied = false) {
  const account = new AbortController(), data = { library: state() as any }, window = new EventTarget();
  if (proxied) {
    let value = data.library;
    const proxies = new WeakMap<object, object>();
    Object.defineProperty(data, 'library', { get: () => value, set: (v) => {
      if (v && !proxies.has(v)) { const proxy = new Proxy(v, {}); proxies.set(v, proxy); proxies.set(proxy, proxy); }
      value = v ? proxies.get(v) : v;
    } });
  }
  const api = { libHere: vi.fn(), libLeave: vi.fn(), libSit: vi.fn(), libReport: vi.fn(), libStill: vi.fn(), libWithdraw: vi.fn() };
  const libTable = vi.fn().mockRejectedValue(new Error('offline')), library = vi.fn().mockRejectedValue(new Error('offline'));
  let mount!: () => () => void;
  const scope: any = { data, api, library, libTable, window, ApiErr, session: { me: { library: { consent: true } } },
    $state: (v: unknown) => v, $derived: (v: unknown) => v, onMount: (fn: typeof mount) => { mount = fn; },
    accountRequest: () => account.signal, accountClosed: () => false, nowTs: () => 1, countdown: () => '', time: () => '', dayMonth: () => '',
    haptic: { ok: vi.fn(), tap: vi.fn(), error: vi.fn() }, say: vi.fn(), t: (key: string) => key,
    sheets: { ask: vi.fn().mockResolvedValue(true) }, scanQr: vi.fn().mockReturnValue(true), closeScanner: vi.fn(),
    setInterval, clearInterval, PREFIX: 'KBTU-LIB-', CONSENT: 'lib2',
  };
  Object.defineProperty(scope, 'lib', { get: () => data.library });
  const script = source.slice(source.indexOf('  let table ='), source.indexOf('  const pct ='));
  runInNewContext(transpileModule(script + `\nglobalThis.screen = { here, leave, opened, tap, sit, still, withdraw, refresh, scan,
    get table() { return table; }, get code() { return code; }, get busy() { return busy; }, get loading() { return loading; }, get loadError() { return loadError; },
    seed(t, c) { table = t; code = c; } };`, { compilerOptions: { target: ScriptTarget.ESNext } }).outputText, scope);
  return { ...scope, data, api, account, libTable, library, screen: scope.screen, mount: () => mount() };
}
afterEach(() => { vi.useRealTimers(); });

it.each(['here', 'leave'] as const)('%s rolls back its immutable seat and table, and can be retried', async (action) => {
  const h = harness(), was = h.data.library, wasTable = table(), pending = deferred();
  h.screen.seed(wasTable, 'KBTU-LIB-A'); h.api[action === 'here' ? 'libHere' : 'libLeave'].mockReturnValue(pending.promise);
  const sent = h.screen[action]();
  expect(was.mine.asked).toBe(600); expect(was.mine.seat).toBe(1);
  if (action === 'leave') { expect(h.data.library.mine).toBeNull(); expect(h.screen.table.seats[0]).toBe('free'); }
  else expect(h.data.library.mine.asked).toBeNull();
  await h.screen[action](); await h.screen.opened('KBTU-LIB-B'); await h.screen.tap(2, 'free');
  expect(h.api[action === 'here' ? 'libHere' : 'libLeave']).toHaveBeenCalledOnce();
  expect(h.api.libSit).not.toHaveBeenCalled();
  pending.reject(new Error('offline')); await sent;
  expect(h.data.library).toBe(was); expect(h.screen.table).toBe(wasTable); expect(h.screen.busy).toBe(false);
  const fresh = { ...state(), mine: action === 'leave' ? null : { ...was.mine, asked: null } };
  h.api[action === 'here' ? 'libHere' : 'libLeave'].mockResolvedValue(fresh);
  await h.screen[action](); expect(h.data.library).toBe(fresh);
});

it('a failed replacement scan retains a working table/code pair, discards its continuation, and unlocks retry', async () => {
  const h = harness(), was = table(); h.screen.seed(was, 'KBTU-LIB-A');
  const next = vi.fn(); h.screen.scan(next);
  await h.screen.opened('KBTU-LIB-B');
  expect(h.screen.table).toBe(was); expect(h.screen.code).toBe('KBTU-LIB-A'); expect(h.screen.busy).toBe(false);
  h.api.libSit.mockResolvedValue({ table: was, state: state() });
  await h.screen.tap(2, 'free');
  expect(h.api.libSit).toHaveBeenCalledWith('KBTU-LIB-A', 2, undefined);
  h.libTable.mockResolvedValue({ ...was, id: 2 }); await h.screen.opened('KBTU-LIB-C');
  expect(h.screen.code).toBe('KBTU-LIB-C'); expect(next).not.toHaveBeenCalled();
});

it.each([true, false])('failed refresh is retryable with launch data: %s', async (cached) => {
  const h = harness(); if (!cached) h.data.library = null;
  const before = h.data.library;
  await h.screen.refresh(); expect(h.screen.loadError).toBe(true); expect(h.data.library).toBe(before);
  const fresh = state(); h.library.mockResolvedValue(fresh);
  await h.screen.refresh(); expect(h.screen.loadError).toBe(false); expect(h.data.library).toBe(fresh);
  expect(source).toContain("title={t(lib ? 'lib.stale' : 'common.offline')} onretry={refresh}");
});

it('shows refresh progress immediately, retries on reconnect, and removes its listener on close', async () => {
  vi.useFakeTimers(); const h = harness(), pending = deferred(); h.library.mockReturnValueOnce(pending.promise);
  const stop = h.mount(); expect(h.screen.loading).toBe(true);
  expect(source).toContain('{:else if loading}');
  pending.reject(new Error('offline')); await vi.advanceTimersByTimeAsync(0);
  h.library.mockResolvedValue(state()); h.window.dispatchEvent(new Event('online')); await vi.advanceTimersByTimeAsync(0);
  expect(h.library).toHaveBeenCalledTimes(2); expect(h.screen.loadError).toBe(false);
  stop(); h.window.dispatchEvent(new Event('online')); expect(h.library).toHaveBeenCalledTimes(2); expect(vi.getTimerCount()).toBe(0);
});

it('a refresh started before an action cannot undo that action', async () => {
  const h = harness(), pending = deferred(); h.library.mockReturnValue(pending.promise);
  const read = h.screen.refresh(), fresh = { ...state(), mine: null }; h.api.libLeave.mockResolvedValue(fresh);
  await h.screen.leave(); pending.resolve(state()); await read;
  expect(h.data.library).toBe(fresh);
});

it('a late corrective table read cannot replace a newer scan', async () => {
  const h = harness(), pending = deferred(); h.screen.seed(table(), 'KBTU-LIB-A');
  h.api.libHere.mockRejectedValue(new Error('offline')); h.libTable.mockReturnValueOnce(pending.promise);
  await h.screen.here(); const newer = { ...table(), id: 2 }; h.libTable.mockResolvedValue(newer);
  await h.screen.opened('KBTU-LIB-B'); pending.resolve(table()); await Promise.resolve();
  expect(h.screen.table).toBe(newer);
});

it('account loss never restores a private seat from a failed action', async () => {
  const h = harness(), pending = deferred(); h.api.libLeave.mockReturnValue(pending.promise);
  const sent = h.screen.leave(); h.account.abort(); h.data.library = null; pending.reject(new Error('signed out')); await sent;
  expect(h.data.library).toBeNull();
});

it('a scan continuation can act after the scan releases its lock', async () => {
  const h = harness(); h.libTable.mockResolvedValue(table()); h.api.libSit.mockResolvedValue({ table: table(), state: state() });
  h.screen.scan(() => void h.screen.sit(2)); await h.screen.opened('KBTU-LIB-A'); await Promise.resolve();
  expect(h.api.libSit).toHaveBeenCalledWith('KBTU-LIB-A', 2, undefined);
});

it.each(['here', 'leave'] as const)('closing the sheet still settles or rolls back shared %s state', async (action) => {
  vi.useFakeTimers();
  for (const ok of [false, true]) {
    const h = harness(), was = h.data.library, pending = deferred();
    const stop = h.mount(); await vi.advanceTimersByTimeAsync(0);
    h.api[action === 'here' ? 'libHere' : 'libLeave'].mockReturnValue(pending.promise);
    const sent = h.screen[action](); stop();
    const fresh = { ...state(), mine: null };
    if (ok) pending.resolve(fresh); else pending.reject(new Error('offline'));
    await sent; expect(h.data.library).toBe(ok ? fresh : was);
  }
});

it('an old rollback never replaces a newer sheet\u2019s library state', async () => {
  const h = harness(), pending = deferred(); h.api.libLeave.mockReturnValue(pending.promise);
  const sent = h.screen.leave(), newer = state(); h.data.library = newer;
  pending.reject(new Error('offline')); await sent; expect(h.data.library).toBe(newer);
});

it.each([false, true])('a canceled consent cannot hide a superseded refresh (success: %s)', async (ok) => {
  const h = harness(), pending = deferred(); h.data.library.consent = false;
  h.library.mockReturnValue(pending.promise); h.sheets.ask.mockResolvedValue(false);
  const read = h.screen.refresh(); await h.screen.sit(1);
  if (ok) pending.resolve(state()); else pending.reject(new Error('offline'));
  await read; expect(h.screen.loadError).toBe(true); expect(h.api.libSit).not.toHaveBeenCalled(); expect(h.screen.busy).toBe(false);
});


it.each(['here', 'leave'] as const)('%s rollback compares the stored proxy, not its unwrapped input', async (action) => {
  const h = harness(true), was = h.data.library;
  h.api[action === 'here' ? 'libHere' : 'libLeave'].mockRejectedValue(new Error('offline'));
  await h.screen[action](); expect(h.data.library.mine).toEqual(was.mine); expect(h.data.library.mine.asked).toBe(600);
});

it('closing during successful withdrawal still clears shared consent and the seat', async () => {
  vi.useFakeTimers(); const h = harness(), pending = deferred(), stop = h.mount(); await vi.advanceTimersByTimeAsync(0);
  h.api.libWithdraw.mockReturnValue(pending.promise);
  const sent = h.screen.withdraw(); await Promise.resolve(); stop(); pending.resolve(undefined); await sent;
  expect(h.data.library.consent).toBe(false); expect(h.data.library.mine).toBeNull(); expect(h.session.me.library.consent).toBe(false);
});

it.each(['sit', 'report', 'withdraw'] as const)('%s confirmation serializes other seat actions and releases the lock on cancel', async (action) => {
  const h = harness(), pending = deferred(); h.screen.seed(table(), 'KBTU-LIB-A'); h.data.library.consent = false;
  h.sheets.ask.mockReturnValue(pending.promise);
  const sent = action === 'report' ? h.screen.tap(2, 'taken') : action === 'sit' ? h.screen.sit(2) : h.screen.withdraw();
  expect(h.screen.busy).toBe(true); await h.screen.leave(); expect(h.api.libLeave).not.toHaveBeenCalled();
  pending.resolve(false); await sent; expect(h.screen.busy).toBe(false);
  expect(h.api.libSit).not.toHaveBeenCalled(); expect(h.api.libReport).not.toHaveBeenCalled(); expect(h.api.libWithdraw).not.toHaveBeenCalled();
});
