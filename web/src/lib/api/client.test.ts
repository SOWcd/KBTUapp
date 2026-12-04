import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import type { Me } from './types';

vi.mock('../tg', () => ({ inTelegram: false, tg: { initData: '', user: null, kind: 'web' } }));
vi.mock('../i18n/index.svelte', () => ({ i18n: { lang: 'en' } }));
vi.mock('../state/sheets', () => ({ sheets: { consent: vi.fn() } }));

const values = new Map<string, string>();
const fetcher = vi.fn(), onBan = vi.fn();

beforeEach(() => {
  vi.resetModules();
  values.clear(); fetcher.mockReset(); onBan.mockClear();
  const events = new EventTarget();
  events.addEventListener('kb:banned', onBan);
  vi.stubGlobal('window', {});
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
afterEach(() => vi.unstubAllGlobals());

async function signedIn() {
  const { loadMe, session } = await import('../state/session.svelte');
  const { recovery, accountRequest } = await import('../state/recovery');
  const { server } = await import('./client');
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
