import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import type { Me } from './types';

vi.mock('../tg', () => ({ inTelegram: false, tg: { initData: '', user: null, kind: 'web' } }));
vi.mock('../i18n/index.svelte', () => ({ i18n: { lang: 'en' } }));
const askTerms = vi.hoisted(() => vi.fn());
vi.mock('../state/terms', () => ({ askTerms }));
vi.mock('../state/sheets', () => ({ sheets: { consent: vi.fn() } }));

const values = new Map<string, string>();
const fetcher = vi.fn(), onBan = vi.fn();

beforeEach(() => {
  vi.resetModules();
  values.clear(); fetcher.mockReset(); onBan.mockClear();
  const events = new EventTarget();
  events.addEventListener('kb:banned', onBan);
  vi.stubGlobal('window', {});
  vi.stubGlobal('document', Object.assign(new EventTarget(), { hidden: false }));
  vi.stubGlobal('addEventListener', events.addEventListener.bind(events));
  vi.stubGlobal('dispatchEvent', events.dispatchEvent.bind(events));
  vi.stubGlobal('fetch', fetcher);
  vi.stubGlobal('localStorage', {
    get length() { return values.size; },
    key: (i: number) => [...values.keys()][i] ?? null,
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => { values.set(key, value); },
    removeItem: (key: string) => { values.delete(key); },
  });
});
afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

async function signedIn() {
  const { loadMe, session } = await import('../state/session.svelte');
  const { recovery, accountRequest } = await import('../state/recovery');
  const { server } = await import('./server');
  await loadMe(false, false, { id: 7, tg: { id: 17 }, settings: {} } as Me);
  for (const key of ['snapshot', 'tickets', 'kb-round-1']) recovery.write(recovery.scope(), key, '["saved"]');
  return { loadMe, session, recovery, server, request: accountRequest() };
}

const refusal = { error: 'forbidden', message: 'banned' };
const application = { departments: [], answers: {} };
function reply(details: Record<string, unknown>) {
  fetcher.mockResolvedValueOnce(new Response(JSON.stringify({ ...refusal, ...details }), { status: 403 }));
}

it.each([{}, { reason: 'Club refusal' }, { contact: 'club_help' }])('a club refusal preserves the account and saved tickets: %j', async (details) => {
  const { session, server, request } = await signedIn();
  const saved = [...values];
  reply(details);

  await expect(server.applyRound(1, application)).rejects.toMatchObject({ code: 'forbidden', message: 'banned' });
  expect(onBan).not.toHaveBeenCalled();
  expect(session.banned).toBeNull();
  expect(session.verified).toBe(true);
  expect(request.aborted).toBe(false);
  expect([...values]).toEqual(saved);
});

for (const from of ['application', 'me'] as const) {
  it.each([
    { reason: 'Platform refusal', contact: 'app_help' },
    { reason: '', contact: '' },
    { reason: null, contact: null },
  ])(`a platform ban from ${from} clears recovery even with empty details: %j`, async (details) => {
    const { loadMe, session, recovery, server, request } = await signedIn();
    reply(details);

    if (from === 'me') await loadMe();
    else await expect(server.applyRound(1, application)).rejects.toMatchObject({ code: 'forbidden', message: 'banned' });
    expect(onBan).toHaveBeenCalledOnce();
    expect((onBan.mock.calls[0][0] as CustomEvent).detail).toEqual({ ...refusal, ...details });
    expect(session.banned).toEqual(details);
    expect(session.verified).toBe(false);
    expect(request.aborted).toBe(true);
    expect(recovery.scope()).toBeNull();
    expect([...values]).toEqual([[recovery.accountKey, 'null']]);
  });
}

it('loadMe does not turn a refusal without platform details into a global ban', async () => {
  const { loadMe, session, request } = await signedIn();
  const saved = [...values];
  reply({});

  await loadMe();
  expect(session.failed).toBe(true);
  expect(session.banned).toBeNull();
  expect(onBan).not.toHaveBeenCalled();
  expect(request.aborted).toBe(false);
  expect([...values]).toEqual(saved);
});

it('a read waits out a deploy restart; a write is never sent twice', async () => {
  const { server } = await signedIn();
  fetcher.mockRejectedValueOnce(new TypeError('Load failed'))
    .mockResolvedValueOnce(new Response('', { status: 502 }))
    .mockResolvedValueOnce(new Response('[]', { status: 200 }));
  await expect(server.castings()).resolves.toEqual([]);
  expect(fetcher).toHaveBeenCalledTimes(3);

  fetcher.mockReset();
  fetcher.mockResolvedValueOnce(new Response('', { status: 502 }));
  await expect(server.applyRound(1, application)).rejects.toMatchObject({ code: 'unavailable' });
  expect(fetcher).toHaveBeenCalledOnce();
});

it.each([
  ['/chess/games/5/move', { version: 3, ply: 2, move: 'e2e4' }],
  ['/chess/games/5/resign', { version: 3, ply: 2 }],
  ['/rooms/9', { id: 'action-0001', v: 4, type: 'confirm' }],
])('a write the server takes once waits out a restart, sent again as it was: %s', async (path, body) => {
  await signedIn();
  const { call } = await import('./client');
  fetcher.mockRejectedValueOnce(new TypeError('Load failed'))
    .mockResolvedValueOnce(new Response('', { status: 502 }))
    .mockResolvedValueOnce(new Response('{"ok":1}', { status: 200 }));
  await expect(call('POST', path, body)).resolves.toEqual({ ok: 1 });
  expect(fetcher.mock.calls.map(([u]) => u)).toEqual(Array(3).fill('/api' + path));
  expect(new Set(fetcher.mock.calls.map(([, init]) => init.body)).size).toBe(1); // the same ply, the same action id
});

it('a draw offer names a version the first try may have moved: never sent twice', async () => {
  await signedIn();
  const { call } = await import('./client');
  fetcher.mockResolvedValueOnce(new Response('', { status: 502 }));
  await expect(call('POST', '/chess/games/5/draw', { version: 3, ply: 2 })).rejects.toMatchObject({ code: 'unavailable' });
  expect(fetcher).toHaveBeenCalledOnce();
});

function hide(hidden: boolean) {
  Object.assign(document, { hidden });
  document.dispatchEvent(new Event('visibilitychange'));
}

function pendingFetch() {
  let resolve!: (response: Response) => void, reject!: (error: Error) => void;
  fetcher.mockReturnValueOnce(new Promise<Response>((ok, no) => { resolve = ok; reject = no; }));
  return { resolve, reject };
}

async function networkClient() {
  const client = await signedIn();
  const { onFail } = await import('./client');
  const failed = vi.fn();
  onFail.fn = failed;
  vi.spyOn(Math, 'random').mockReturnValue(0); // the retries' shortest waits
  vi.useFakeTimers();
  return { ...client, failed };
}

it.each(['starts hidden', 'hides during fetch', 'returns before rejection'])('a backgrounded read retries once: %s', async (when) => {
  const { server, failed } = await networkClient();
  const pending = pendingFetch();
  fetcher.mockResolvedValueOnce(new Response('[]'));
  if (when === 'starts hidden') hide(true);
  const settled = vi.fn();
  const result = server.castings().then((data) => { settled(); return data; });
  hide(true);
  if (when === 'returns before rejection') hide(false);
  pending.reject(new TypeError('Load failed'));
  await vi.advanceTimersByTimeAsync(8000);
  expect(failed.mock.calls).toEqual([['away', 'GET /castings']]);
  if (document.hidden) {
    expect(fetcher).toHaveBeenCalledOnce();
    expect(settled).not.toHaveBeenCalled();
    hide(false);
  }
  await expect(result).resolves.toEqual([]);
  hide(true); hide(false);
  expect(fetcher).toHaveBeenCalledTimes(2);
});

it('a failed call to the psychologist is never counted, any other is', async () => {
  const { server, failed } = await networkClient();
  const no = () => Promise.resolve(new Response('{"error":"full","message":"taken"}', { status: 409 }));
  fetcher.mockImplementation(no);
  await expect(server.bookHour({})).rejects.toMatchObject({ code: 'full' });
  await expect(server.forgetSlot()).rejects.toMatchObject({ code: 'full' });
  expect(failed).not.toHaveBeenCalled();
  await expect(server.applyRound(1, application)).rejects.toMatchObject({ code: 'full' });
  expect(failed).toHaveBeenCalledOnce();
});

it.each([false, true])('a write is never replayed after a fetch failure (hidden: %s)', async (hidden) => {
  const { server, failed } = await networkClient();
  const pending = pendingFetch();
  const result = expect(server.applyRound(1, application)).rejects.toMatchObject({ code: 'unavailable', message: 'network' });
  hide(hidden);
  pending.reject(new TypeError('Load failed'));
  await result;
  hide(false);
  await vi.advanceTimersByTimeAsync(8000);
  expect(fetcher).toHaveBeenCalledOnce();
  expect(failed.mock.calls).toEqual([[hidden ? 'away' : 'network', 'POST /rounds/N/apply']]);
});

it('a visible outage keeps the restart retries and counts one network failure', async () => {
  const { server, failed } = await networkClient();
  fetcher.mockRejectedValue(new TypeError('Load failed'));
  const result = expect(server.castings()).rejects.toMatchObject({ code: 'unavailable', message: 'network' });
  await vi.advanceTimersByTimeAsync(8000);
  await result;
  expect(fetcher).toHaveBeenCalledTimes(5);
  expect(failed.mock.calls).toEqual([['network', 'GET /castings']]);
});

it('offline: a read fails at once, no restart retries', async () => {
  const { server } = await networkClient();
  vi.stubGlobal('navigator', { onLine: false });
  fetcher.mockRejectedValue(new TypeError('Load failed'));
  await expect(server.castings()).rejects.toMatchObject({ code: 'unavailable', message: 'network' });
  expect(fetcher).toHaveBeenCalledTimes(1);
});

it.each(['desk', 'application', 'calendar'])('stalled admissions reads stop at eight seconds: %s', async (reader) => {
  await networkClient();
  const { akoTeam } = await import('./akoTeam');
  const { ako } = await import('./ako');
  fetcher.mockImplementation((_url, { signal }: RequestInit) => {
    const stalled = () => new Promise<never>((_ok, reject) => {
      signal?.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')), { once: true });
    });
    return reader === 'desk' ? stalled() : Promise.resolve({ status: 200, ok: true, json: stalled, blob: stalled });
  });
  const read = reader === 'desk' ? akoTeam.akoDesk(1) : reader === 'application' ? ako.view('sample') : ako.ics('sample');
  const result = expect(read).rejects.toMatchObject({ code: 'unavailable', message: 'network' });
  await vi.advanceTimersByTimeAsync(8000);
  await result;
  expect(fetcher).toHaveBeenCalledOnce();
});

it.each([false, true])('a failed resumed read is final and uses its own visibility (hidden: %s)', async (hidden) => {
  const { server, failed } = await networkClient();
  const first = pendingFetch(), second = pendingFetch();
  const result = expect(server.castings()).rejects.toMatchObject({ code: 'unavailable' });
  hide(true);
  first.reject(new TypeError('Load failed'));
  await vi.advanceTimersByTimeAsync(0);
  hide(false);
  await vi.advanceTimersByTimeAsync(0);
  expect(fetcher).toHaveBeenCalledTimes(2);
  hide(hidden);
  second.reject(new TypeError('Load failed'));
  await result;
  hide(false);
  await vi.advanceTimersByTimeAsync(8000);
  expect(fetcher).toHaveBeenCalledTimes(2);
  expect(failed.mock.calls).toEqual([['away', 'GET /castings'], [hidden ? 'away' : 'network', 'GET /castings']]);
});

it.each([false, true])('a resumed read gets a fresh timeout (older webview: %s)', async (older) => {
  const { server, failed } = await networkClient();
  if (older) vi.stubGlobal('AbortSignal', { timeout: AbortSignal.timeout.bind(AbortSignal) });
  const old = new AbortController(), fresh = new AbortController();
  vi.spyOn(AbortSignal, 'timeout').mockReturnValueOnce(old.signal).mockReturnValueOnce(fresh.signal);
  fetcher.mockImplementationOnce((_url, init: RequestInit) => new Promise((_ok, no) => {
    init.signal!.addEventListener('abort', () => no(new DOMException('Timed out', 'TimeoutError')), { once: true });
  })).mockImplementationOnce((_url, init: RequestInit) => {
    expect(init.signal!.aborted).toBe(false);
    return Promise.resolve(new Response('[]'));
  });
  const result = server.castings();
  hide(true);
  old.abort();
  await vi.advanceTimersByTimeAsync(100_000);
  expect(fetcher).toHaveBeenCalledOnce();
  hide(false);
  await expect(result).resolves.toEqual([]);
  expect(fetcher).toHaveBeenCalledTimes(2);
  expect(failed.mock.calls).toEqual([['away', 'GET /castings']]);
});

it('account cancellation ends a hidden wait without replaying the read', async () => {
  const { server, failed } = await networkClient();
  const { cancelAccountRequests } = await import('../state/recovery');
  const pending = pendingFetch();
  const result = expect(server.castings()).rejects.toMatchObject({ code: 'forbidden', message: 'init_data' });
  hide(true);
  pending.reject(new TypeError('Load failed'));
  await vi.advanceTimersByTimeAsync(0);
  cancelAccountRequests();
  await result;
  hide(false);
  await vi.advanceTimersByTimeAsync(8000);
  expect(fetcher).toHaveBeenCalledOnce();
  expect(failed.mock.calls).toEqual([['away', 'GET /castings']]);
});

it('a cancelled account request never counts a fetch failure, even while hidden', async () => {
  const { server, failed } = await networkClient();
  const { cancelAccountRequests } = await import('../state/recovery');
  const pending = pendingFetch();
  const result = expect(server.castings()).rejects.toMatchObject({ code: 'unavailable' });
  hide(true);
  cancelAccountRequests();
  pending.reject(new DOMException('Aborted', 'AbortError'));
  await result;
  hide(false);
  expect(fetcher).toHaveBeenCalledOnce();
  expect(failed).not.toHaveBeenCalled();
});

it('HTTP failures still count as server errors while hidden', async () => {
  const { server, failed } = await networkClient();
  fetcher.mockImplementation(() => Promise.resolve(new Response('', { status: 503 })));
  hide(true);
  const result = expect(server.castings()).rejects.toMatchObject({ code: 'unavailable' });
  await vi.advanceTimersByTimeAsync(8000);
  await result;
  expect(fetcher).toHaveBeenCalledTimes(5);
  expect(failed.mock.calls).toEqual([['server', 'GET /castings']]);
});

it('the borrowed Studio lends its club to requests and recruitment, never to his own application', async () => {
  const { server } = await import('./server');
  const { staffOrg } = await import('./client');
  Object.assign(staffOrg, { id: 1, full: true });
  fetcher.mockImplementation(() => Promise.resolve(new Response('{}', { status: 200 })));
  const lent = async (go: () => Promise<unknown>) => { await go(); return new Headers(fetcher.mock.lastCall![1].headers).get('X-Staff-Org'); };
  expect(await lent(() => server.decideJoin(5, true))).toBe('1');
  expect(await lent(() => server.decideRemoval(8, true))).toBe('1');
  expect(await lent(() => server.roundApps(7))).toBe('1');
  expect(await lent(() => server.dropSlot(5))).toBe('1');
  expect(await lent(() => server.cohostAnswer(2, false))).toBe('1');
  expect(await lent(() => server.applyRound(7, application))).toBeNull();
  expect(await lent(() => server.bookSlot(7, 5))).toBeNull();
  staffOrg.full = false;
  expect(await lent(() => server.roundApps(7))).toBeNull();
});

it('a write refused for the Terms asks once and goes again after the yes; after a no it fails', async () => {
  const { server } = await signedIn();
  const terms = () => new Response(JSON.stringify({ error: 'forbidden', message: 'terms' }), { status: 403 });
  askTerms.mockResolvedValueOnce(true).mockResolvedValueOnce(false);
  fetcher.mockResolvedValueOnce(terms()).mockResolvedValueOnce(new Response('{"id":1}', { status: 200 }));
  await expect(server.applyRound(1, application)).resolves.toEqual({ id: 1 });
  expect(fetcher.mock.calls[0][1].body).toBe(fetcher.mock.calls[1][1].body);
  fetcher.mockResolvedValueOnce(terms());
  await expect(server.applyRound(1, application)).rejects.toMatchObject({ message: 'terms' });
  expect(askTerms).toHaveBeenCalledTimes(2);
});
