import { afterEach, expect, it, vi } from 'vitest';
import html from '../../../index.html?raw';

vi.mock('../tg', () => ({ tg: { initData: 'launch-data', kind: 'ios', playApp: false } }));
vi.mock('../state/recovery', () => ({ accountClosed: () => false, accountRequest: () => new AbortController().signal }));
vi.mock('../state/sheets', () => ({ sheets: {} }));
vi.mock('../i18n/index.svelte', () => ({ i18n: { lang: 'en' } }));
import { server } from './client';

const preload = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].find((m) => m[1].includes('window.__kbFirst'))![1];

function launch(pathname = '/', stored = false) {
  const fetch = vi.fn((url: string) => Promise.resolve(Response.json({ url })));
  const window: { fetch: typeof fetch; __kbFirst?: { r: Record<string, unknown> } } = { fetch };
  vi.stubGlobal('window', window);
  vi.stubGlobal('fetch', fetch);
  vi.stubGlobal('location', { pathname, hash: stored ? '' : '#tgWebAppData=launch-data' });
  vi.stubGlobal('sessionStorage', { getItem: () => stored ? JSON.stringify({ tgWebAppData: 'launch-data' }) : null });
  new Function(preload)();
  return { fetch, window };
}

afterEach(() => vi.unstubAllGlobals());

it.each([false, true])('each preload is consumed by its API caller and the account is fetched once (stored launch: %s)', async (stored) => {
  const { fetch, window } = launch('/', stored);
  const callers = [
    ['/events', () => server.events()],
    ['/orgs', () => server.orgs()],
    ['/me/schedule', () => server.schedule()],
    ['/posts?scope=all', () => server.posts('all')],
    ['/chats', () => server.chats()],
  ] as const;
  expect(fetch.mock.calls.map(([url]) => url)).toEqual(callers.map(([path]) => '/api' + path));
  for (const [path, read] of callers) await expect(read()).resolves.toEqual({ url: '/api' + path });
  expect(window.__kbFirst?.r).toEqual({});
  expect(fetch).toHaveBeenCalledTimes(callers.length);

  await server.me();
  expect(fetch).toHaveBeenCalledTimes(callers.length + 1);
  expect(fetch).toHaveBeenLastCalledWith('/api/me?platform=ios&reportLog=false', expect.any(Object));
});

it.each(['/ako', '/ako/', '/ako/o/test', '/ako/o/test/form', '/show', '/show/', '/screen', '/screen/'])(
  '%s skips app preloads even with Telegram launch data', (path) => {
    for (const stored of [false, true]) {
      const { fetch, window } = launch(path, stored);
      expect(fetch).not.toHaveBeenCalled();
      expect(window.__kbFirst).toBeUndefined();
    }
  },
);

it('does not exclude paths that only start with the admissions name', () => {
  const { fetch } = launch('/akos');
  expect(fetch).toHaveBeenCalledTimes(5);
});
