import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { ApiErr } from './errors';

const h = vi.hoisted(() => ({ account: new AbortController(), closed: false, demo: false, call: vi.fn(), consent: vi.fn() }));
vi.mock('./client', () => ({ authHeaders: () => ({ 'X-KBTU': '1' }), inDemo: () => h.demo, call: h.call }));
vi.mock('../state/recovery', () => ({ accountRequest: () => h.account.signal, accountClosed: () => h.closed }));
vi.mock('../state/sheets', () => ({ sheets: { consent: h.consent } }));
import { library, libTable, libWall, mapRooms } from './campusRead';

beforeEach(() => { vi.useFakeTimers(); h.account = new AbortController(); h.closed = false; h.demo = false; vi.clearAllMocks(); });
afterEach(() => { vi.restoreAllMocks(); vi.useRealTimers(); vi.unstubAllGlobals(); });

it.each([
  ['library', library, 8000], ['table', () => libTable('KBTU-LIB-test'), 8000],
  ['rooms', mapRooms, 8000], ['wall', () => libWall('wall-key'), 4000],
] as const)('%s bounds stalled headers AND bodies on old webviews', async (_name, read, ms) => {
  // No AbortSignal.timeout/any is needed. Even a fetch shim that ignores abort cannot hold the caller.
  vi.spyOn(AbortSignal, 'timeout').mockImplementation(() => { throw Error('unsupported'); });
  for (const headers of [false, true]) {
    let signal: AbortSignal;
    vi.stubGlobal('fetch', vi.fn((_url, init) => {
      signal = init.signal;
      return headers ? Promise.resolve({ ok: true, json: () => new Promise(() => {}) }) : new Promise(() => {});
    }));
    const outcome = read().catch((e) => e);
    await vi.advanceTimersByTimeAsync(ms);
    expect(await outcome).toMatchObject({ code: 'unavailable' });
    expect(signal!.aborted).toBe(true);
    expect(vi.getTimerCount()).toBe(0);
  }
  vi.restoreAllMocks();
});

it.each([404, 500, 503])('wall preserves HTTP %s even for a non-JSON response', async (status) => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('proxy or not found', { status })));
  await expect(libWall('wall-key')).rejects.toMatchObject({ status });
  expect(vi.getTimerCount()).toBe(0);
});

it('wall reads are public, uncached and independent of the signed-out account', async () => {
  h.closed = true;
  const wall = { name: 'Room', free: 1, total: 1, tables: [] };
  const fetch = vi.fn().mockResolvedValue(Response.json(wall));
  vi.stubGlobal('fetch', fetch);
  await expect(libWall('key/part')).resolves.toEqual(wall);
  expect(fetch).toHaveBeenCalledWith('/api/library/screen/key%2Fpart', expect.objectContaining({ headers: {}, cache: 'no-store' }));
});

it('table lookup keeps authentication and the sticker; it never replays the POST', async () => {
  const fetch = vi.fn().mockResolvedValue(Response.json({ error: 'bad_input', message: 'table' }, { status: 400 }));
  vi.stubGlobal('fetch', fetch);
  await expect(libTable('KBTU-LIB-test')).rejects.toMatchObject({ code: 'bad_input', message: 'table', status: 400 });
  expect(fetch).toHaveBeenCalledExactlyOnceWith('/api/library/table', expect.objectContaining({
    method: 'POST', headers: { 'X-KBTU': '1', 'Content-Type': 'application/json' }, body: '{"code":"KBTU-LIB-test"}',
  }));
});

it('account cancellation rejects a pending private read, including a late body', async () => {
  let finish!: (v: unknown) => void;
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: () => new Promise((r) => { finish = r; }) }));
  const result = library().catch((e) => e);
  await vi.advanceTimersByTimeAsync(0);
  h.account.abort();
  expect(await result).toBeInstanceOf(ApiErr);
  finish({ mine: { seat: 1 } });
  expect(vi.getTimerCount()).toBe(0);
});

it('refuses a closed account before fetch and retains demo reads', async () => {
  const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
  h.closed = true;
  await expect(library()).rejects.toMatchObject({ code: 'forbidden' });
  expect(fetch).not.toHaveBeenCalled();
  h.closed = false; h.demo = true; h.call.mockResolvedValue({ rooms: {} });
  await expect(mapRooms()).resolves.toEqual({ rooms: {} });
  expect(h.call).toHaveBeenCalledWith('GET', '/map/rooms', undefined);
  expect(fetch).not.toHaveBeenCalled();
});

it.each([[401, 'web_session', 'kb:web-session-ended'], [403, 'init_data', 'kb:initExpired']] as const)('keeps recovery for %s %s', async (status, message, event) => {
  const dispatch = vi.fn(); vi.stubGlobal('dispatchEvent', dispatch);
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(Response.json({ error: 'forbidden', message }, { status })));
  await expect(library()).rejects.toBeInstanceOf(ApiErr);
  expect(dispatch.mock.calls[0][0].type).toBe(event);
});

it('asks for policy consent on the authenticated read gate', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(Response.json({ error: 'forbidden', message: 'consent' }, { status: 403 })));
  await expect(library()).rejects.toMatchObject({ message: 'consent' });
  expect(h.consent).toHaveBeenCalledOnce();
});

it.each(['account', 'timeout'] as const)('late error responses after %s cannot affect the next session', async (cancel) => {
  for (const [status, message, extra] of [[401, 'web_session', {}], [403, 'init_data', {}], [403, 'consent', {}], [403, 'banned', { reason: '', contact: '' }]] as const) {
    h.account = new AbortController(); h.consent.mockClear();
    const dispatch = vi.fn(); vi.stubGlobal('dispatchEvent', dispatch);
    let finish!: (v: unknown) => void;
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false, status, json: () => new Promise((r) => { finish = r; }) }));
    const result = library().catch((e) => e); await vi.advanceTimersByTimeAsync(0);
    if (cancel === 'account') h.account.abort(); else await vi.advanceTimersByTimeAsync(8000);
    expect(await result).toBeInstanceOf(ApiErr);
    finish({ error: 'forbidden', message, ...extra }); await vi.advanceTimersByTimeAsync(0);
    expect(dispatch).not.toHaveBeenCalled(); expect(h.consent).not.toHaveBeenCalled();
  }
});
