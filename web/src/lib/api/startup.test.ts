import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { afterEach, expect, it, vi } from 'vitest';

const { tg, account } = vi.hoisted(() => ({
  tg: { initData: 'signed-launch', kind: 'ios', playApp: false },
  account: { controller: new AbortController(), closed: false },
}));
vi.mock('../tg', () => ({ tg }));
vi.mock('../state/recovery', () => ({ accountClosed: () => account.closed, accountRequest: () => account.controller.signal }));
vi.mock('../state/sheets', () => ({ sheets: {} }));
vi.mock('../i18n/index.svelte', () => ({ i18n: { lang: 'en' } }));
import { onFail } from './client';
import { server } from './server';

const html = readFileSync(new URL('../../../index.html', import.meta.url), 'utf8');
const script = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].find((m) => m[1].includes('window.__kbFirst'))![1];
type First = { auth: string; at: number; r: Record<string, { promise: Promise<Response>; hidden: boolean }> };

function launch(platform = 'ios', options: { pathname?: string; stored?: boolean; legacy?: boolean; blocked?: boolean; hidden?: boolean; me?: Promise<Response>; web?: { opened: boolean; ua: string; referrer?: string } } = {}) {
  tg.kind = /^android/.test(platform) ? 'android' : platform === 'ios' ? 'ios' : /^web/.test(platform) ? 'web' : 'desktop';
  const params = { tgWebAppData: tg.initData, tgWebAppPlatform: platform };
  const fetch = vi.fn(async (url: string) => url.startsWith('/api/me?') && options.me ? options.me : Response.json(url.startsWith('/api/me?') ? { id: 7, reportLog: [] } : []));
  const window: { fetch: typeof fetch; __kbFirst?: First } = { fetch };
  const document = Object.assign(new EventTarget(), { hidden: options.hidden ?? false, referrer: options.web?.referrer ?? '' });
  vi.stubGlobal('window', window);
  vi.stubGlobal('document', document);
  vi.stubGlobal('fetch', fetch);
  runInNewContext(script, {
    window, document, fetch, URLSearchParams, Date,
    AbortSignal: options.legacy ? undefined : AbortSignal,
    location: { pathname: options.pathname ?? '/', hash: options.stored || options.web ? '' : '#' + new URLSearchParams(params) },
    localStorage: { getItem: (k: string) => (k === 'kb-open' && options.web?.opened ? '1' : null) },
    navigator: { userAgent: options.web?.ua ?? '' },
    matchMedia: () => ({ matches: false }),
    sessionStorage: { getItem: () => { if (options.blocked) throw new Error('blocked'); return options.stored ? JSON.stringify(params) : null; } },
  });
  return { fetch, first: window.__kbFirst, document };
}

afterEach(() => {
  onFail.fn = null;
  vi.unstubAllGlobals();
  tg.initData = 'signed-launch';
  tg.playApp = false;
  account.controller = new AbortController();
  account.closed = false;
});

it.each(['ios', 'android', 'android_x', 'tdesktop', 'macos', 'webk', 'unknown'])('reuses all six HTML requests on %s, including the account and report log', async (platform) => {
  const { fetch } = launch(platform);
  await expect(server.me(true)).resolves.toEqual({ id: 7, reportLog: [] });
  await Promise.all([server.events(), server.orgs(), server.schedule(), server.posts('all'), server.chats()]);
  expect(fetch).toHaveBeenCalledTimes(6);
  expect(fetch.mock.calls[0][0]).toBe(`/api/me?platform=${tg.kind}`);
  await server.me(true); // consumed once: later refreshes always reach the server
  expect(fetch).toHaveBeenCalledTimes(7);
});

it('reuses a stored Telegram launch and bounds early requests with the client timeout', async () => {
  const { fetch, first } = launch('android_x', { stored: true });
  expect(first?.auth).toBe(tg.initData);
  await server.me(true);
  expect(fetch).toHaveBeenCalledTimes(6);
  expect(fetch).toHaveBeenCalledWith('/api/me?platform=android', expect.objectContaining({
    headers: { Authorization: 'tma signed-launch' }, signal: expect.any(AbortSignal),
  }));
});

it.each([['iPhone OS 18', 'ios'], ['Linux; Android 14', 'android'], ['Macintosh', 'web']])('asks with the session cookie in a browser that opened the app before (%s)', async (ua, kind) => {
  tg.initData = '';
  const { fetch, first } = launch('web', { web: { opened: true, ua } });
  expect(first?.auth).toBe('');
  expect(fetch).toHaveBeenCalledTimes(6);
  expect(fetch).toHaveBeenCalledWith(`/api/me?platform=${kind}`, expect.objectContaining({ headers: { 'X-KBTU': '1' } }));
});

it('reuses the early account in the Google Play app (asked with &app=play, as api.me asks)', async () => {
  tg.initData = ''; tg.playApp = true;
  const { fetch } = launch('web', { web: { opened: true, ua: 'Linux; Android 14', referrer: 'android-app://kz.sow.kbtu/' } });
  tg.kind = 'android';
  expect(fetch).toHaveBeenCalledWith('/api/me?platform=android&app=play', expect.objectContaining({ headers: { 'X-KBTU': '1' } }));
  await server.me(true);
  expect(fetch).toHaveBeenCalledTimes(6); // the early answer taken, not asked again
});

it('drops the other early answers once one says the session is gone', async () => {
  tg.initData = '';
  const { fetch } = launch('web', { web: { opened: true, ua: 'Macintosh' }, me: Promise.resolve(Response.json({ error: 'unauthorized', message: 'signed_out' }, { status: 401 })) });
  await expect(server.me(true)).rejects.toMatchObject({ code: 'unauthorized' });
  await server.events(); // signed in meanwhile: asked again, never the early 401's sibling
  expect(fetch).toHaveBeenCalledTimes(7);
});

it('asks for nothing on a first visit outside Telegram', () => {
  tg.initData = '';
  const { fetch, first } = launch('web', { web: { opened: false, ua: 'iPhone' } });
  expect(first).toBeUndefined();
  expect(fetch).not.toHaveBeenCalled();
});

it('still starts on old webviews and with blocked session storage', async () => {
  const { fetch } = launch('ios', { legacy: true, blocked: true });
  await server.me(true);
  expect(fetch).toHaveBeenCalledTimes(6);
  expect(fetch).toHaveBeenCalledWith('/api/me?platform=ios', expect.objectContaining({ signal: undefined }));
});

it.each(['auth', 'age', 'path'])('does not reuse a prefetch with a different %s', async (changed) => {
  const { fetch, first } = launch();
  if (changed === 'auth') tg.initData = 'another-launch';
  if (changed === 'age') first!.at = Date.now() - 20_001;
  await server.me(changed !== 'path'); // reportLog=false is a distinct request
  expect(fetch).toHaveBeenCalledTimes(7);
});

it('keeps account cancellation and ban handling for prefetched responses', async () => {
  const { first } = launch();
  account.controller.abort();
  await expect(server.me(true)).rejects.toMatchObject({ code: 'forbidden', message: 'init_data' });
  account.controller = new AbortController();
  first!.r['/me?platform=ios'].promise = Promise.resolve(Response.json({ error: 'forbidden', message: 'banned', reason: null, contact: null }, { status: 403 })); // the platform ban's shape (app.py ban_info)
  const dispatch = vi.fn();
  vi.stubGlobal('dispatchEvent', dispatch);
  await expect(server.me(true)).rejects.toMatchObject({ code: 'forbidden', message: 'banned' });
  expect(dispatch).toHaveBeenCalledWith(expect.objectContaining({ type: 'kb:banned' }));
});

it.each(['/ako', '/ako/o/1', '/show', '/screen/'])('does not fetch unused app data on %s', (pathname) => {
  expect(launch('ios', { pathname }).fetch).not.toHaveBeenCalled();
});

it.each([false, true])('remembers backgrounding before the bundle adopts a preload (starts hidden: %s)', async (hidden) => {
  let reject!: (reason: Error) => void;
  const me = new Promise<Response>((_ok, no) => { reject = no; });
  const { fetch, first, document } = launch('ios', { me, hidden });
  document.hidden = true;
  document.dispatchEvent(new Event('visibilitychange'));
  reject(new TypeError('Load failed'));
  await first!.r['/me?platform=ios'].promise.catch(() => {});
  document.hidden = false;
  document.dispatchEvent(new Event('visibilitychange'));
  const failed = vi.fn();
  onFail.fn = failed;
  fetch.mockResolvedValueOnce(Response.json({ id: 7 }));

  await expect(server.me(true)).resolves.toEqual({ id: 7 });
  expect(fetch).toHaveBeenCalledTimes(7);
  expect(failed.mock.calls).toEqual([['away', 'GET /me']]);
});
