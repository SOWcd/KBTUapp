import { expect, it, vi } from 'vitest';

vi.mock('../awards', () => ({ splitVariants: vi.fn() }));
vi.mock('../tg', () => ({ tg: { initData: '' } }));
vi.mock('../state/recovery', () => ({ accountClosed: () => false, accountRequest: () => new AbortController().signal }));
vi.mock('../state/sheets', () => ({ sheets: {} }));
vi.mock('../i18n/index.svelte', () => ({ i18n: { lang: 'en' } }));
import { server } from './client';

it('shares a map graph read, retries a failure and reuses the loaded graph', async () => {
  const graph = { n: [], e: [], ver: 0 };
  // a 500, not a dropped line or a restart's 502-504: those a read waits out itself (client.ts RESTART)
  const fetch = vi.fn().mockResolvedValueOnce(new Response('', { status: 500 })).mockResolvedValueOnce(Response.json(graph));
  vi.stubGlobal('window', {});
  vi.stubGlobal('document', Object.assign(new EventTarget(), { hidden: false }));
  vi.stubGlobal('fetch', fetch);
  try {
    const failed = server.mapGraph('kbtu');
    expect(server.mapGraph('kbtu')).toBe(failed);
    await expect(failed).rejects.toThrow('unavailable');
    const loaded = server.mapGraph('kbtu');
    expect(server.mapGraph('kbtu')).toBe(loaded);
    await expect(loaded).resolves.toEqual(graph);
    expect(server.mapGraph('kbtu')).toBe(loaded);
    expect(fetch).toHaveBeenCalledTimes(2);
  } finally { vi.unstubAllGlobals(); }
});
