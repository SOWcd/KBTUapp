import { afterEach, describe, expect, it, vi } from 'vitest';
import { DEADLINE, NEWER_DEADLINE, deadline, FONTS, firstOf, hash, keepsAsset, keepsPage, LAZY, ofBuild, PREFIX, PUBLIC, route, shellOf, stale, type Chunk } from './shell';

const SCOPE = 'https://kbtu.sow.kz/';
const get = (url: string, mode = 'no-cors', extra: { method?: string; range?: boolean } = {}) => ({ url, mode, method: 'GET', ...extra });

describe('route', () => {
  it('sends the app\'s own pages network-first, any query or deep path, /show too', () => {
    expect(route(get(SCOPE, 'navigate'), SCOPE)).toBe('page');
    expect(route(get(SCOPE + '?tgWebAppStartParam=ev_5#tgWebAppData=x', 'navigate'), SCOPE)).toBe('page');
    expect(route(get(SCOPE + 'show', 'navigate'), SCOPE)).toBe('page');
  });

  it('leaves the server\'s own files and pages to the network, even offline', () => {
    for (const p of ['install.html', 'privacy.html', '.well-known/assetlinks.json', 'manifest.json', 'privacy', 'terms', 'f/club-form', 'cal/abc', 'exit', 'old/', 'demo', 'jcc', 'pitch'])
      expect(route(get(SCOPE + p, 'navigate'), SCOPE)).toBeNull();
    expect(route(get(SCOPE + 'screen/', 'navigate'), SCOPE)).toBe('page');
  });

  it('never touches the API, media, other origins, writes or a video\'s range', () => {
    expect(route(get(SCOPE + 'api/me', 'cors'), SCOPE)).toBeNull();
    expect(route(get(SCOPE + 'api/events'), SCOPE)).toBeNull();
    expect(route(get(SCOPE + 'api/', 'navigate'), SCOPE)).toBeNull();
    expect(route(get(SCOPE + 'media/ab/cd.webp'), SCOPE)).toBeNull();
    expect(route(get(SCOPE + 'emoji/party_popper_3d.webp'), SCOPE)).toBeNull();
    expect(route(get('https://example.com/assets/a.js'), SCOPE)).toBeNull();
    expect(route(get(SCOPE + 'assets/a.js', 'cors', { method: 'POST' }), SCOPE)).toBeNull();
    expect(route(get(SCOPE + 'assets/howto-1.mp4', 'no-cors', { range: true }), SCOPE)).toBeNull();
  });

  it('hashed files cache-first, the named public files and Telegram\'s SDK from the kept copy', () => {
    expect(route(get(SCOPE + 'assets/index-Bvlj7STC.js', 'cors'), SCOPE)).toBe('asset');
    for (const p of PUBLIC) expect(route(get(SCOPE + p), SCOPE)).toBe('copy');
    expect(route(get('https://telegram.org/js/telegram-web-app.js?59'), SCOPE)).toBe('copy');
  });

  it('stays inside a sub-path scope (the same build under /next/)', () => {
    const next = 'https://kbtu.sow.kz/next/';
    expect(route(get(next + 'assets/a.js'), next)).toBe('asset');
    expect(route(get(SCOPE + 'assets/a.js'), next)).toBeNull();
    expect(route(get(SCOPE, 'navigate'), next)).toBeNull();
    expect(route(get(next + 'api/me'), next)).toBeNull();
  });
});

describe('keepsPage', () => {
  const ok = { ok: true, type: 'basic', redirected: false };
  it('keeps only the root page, as sent, never an error or a redirect', () => {
    expect(keepsPage(SCOPE + '?startapp=x', SCOPE, ok)).toBe(true);
    expect(keepsPage(SCOPE + 'show', SCOPE, ok)).toBe(false);
    expect(keepsPage(SCOPE, SCOPE, { ...ok, ok: false })).toBe(false);
    expect(keepsPage(SCOPE, SCOPE, { ...ok, redirected: true })).toBe(false);
    expect(keepsPage(SCOPE, SCOPE, { ...ok, type: 'opaqueredirect' })).toBe(false);
  });
});

describe('deadline', () => {
  it('falls back past DEADLINE while no newer build has been seen, much later (never never) once one has', () => {
    expect(deadline(false)).toBe(DEADLINE);
    expect(deadline(true)).toBe(NEWER_DEADLINE);
    expect(NEWER_DEADLINE).toBeGreaterThan(DEADLINE * 3);
  });
});

describe('Telegram, the home-screen app and the TWA launch URLs', () => {
  it('any launch parameters land on the one kept page', () => {
    const ok = { ok: true, type: 'basic', redirected: false };
    for (const u of [
      SCOPE + '#tgWebAppData=user%3D1&tgWebAppVersion=9.1&tgWebAppPlatform=android', // Telegram: in the hash, never sent
      SCOPE + '?tgWebAppStartParam=ev_12#tgWebAppData=x', // a deep link
      SCOPE + '?startapp=tk_5', SCOPE + '?utm_source=homescreen', // the PWA's or the TWA's start_url with a query
    ]) {
      expect(route(get(u, 'navigate'), SCOPE)).toBe('page');
      expect(keepsPage(u, SCOPE, ok)).toBe(true);
    }
  });
  it('the TWA\'s asset links and the server\'s own entry points stay on the network', () => {
    expect(route(get(SCOPE + '.well-known/assetlinks.json'), SCOPE)).toBeNull();
    expect(route(get(SCOPE + 'play-demo?k=x', 'navigate'), SCOPE)).toBeNull();
    expect(route(get(SCOPE + 'sw.js'), SCOPE)).toBeNull(); // the worker's own update check is never served from a cache
  });
});

describe('ofBuild and keepsAsset', () => {
  const r = (ok: boolean, type: string | null) => ({ ok, headers: { get: (k: string) => (k === 'content-type' ? type : null) } });
  it('keeps a page only of this worker\'s build', () => {
    expect(ofBuild('<script type="module" src="./assets/index-A.js"></script>', 'assets/index-A.js')).toBe(true);
    expect(ofBuild('<script type="module" src="./assets/index-B.js"></script>', 'assets/index-A.js')).toBe(false); // a newer deploy's
  });
  it('never keeps the server\'s page answering a missing hashed file', () => {
    expect(keepsAsset(r(true, 'text/javascript; charset=utf-8'))).toBe(true);
    expect(keepsAsset(r(true, null))).toBe(true);
    expect(keepsAsset(r(true, 'text/html; charset=utf-8'))).toBe(false);
    expect(keepsAsset(r(false, 'text/javascript'))).toBe(false);
  });
});

describe('stale', () => {
  it('deletes the other builds\' shells and nothing that isn\'t ours', () => {
    expect(stale([PREFIX + 'a', PREFIX + 'b', 'other-lib', 'kb-something'], PREFIX + 'b')).toEqual([PREFIX + 'a']);
    expect(stale([PREFIX + 'b'], PREFIX + 'b')).toEqual([]);
  });
});

describe('shellOf', () => {
  const html = `<!doctype html><head>
<link rel="preload" as="font" type="font/woff2" href="./assets/inter-latin-opsz-normal-AAA.woff2" crossorigin>
<script defer src="https://telegram.org/js/telegram-web-app.js?59"></script>
<script type="module" crossorigin src="./assets/index-ENTRY.js"></script>
<link rel="modulepreload" crossorigin href="./assets/ui-UI.js">
<link rel="stylesheet" crossorigin href="./assets/index-CSS.css">
<link rel="manifest" href="/manifest.json"></head>`;
  const chunks: Chunk[] = [
    { fileName: 'assets/index-ENTRY.js', name: 'index', imports: ['assets/ui-UI.js'], css: ['assets/index-CSS.css'] },
    { fileName: 'assets/ui-UI.js', name: 'ui', imports: [] },
    { fileName: 'assets/App-A.js', name: 'App', imports: ['assets/ui-UI.js'], css: ['assets/App-A.css'] },
    { fileName: 'assets/StandaloneBar-B.js', name: 'StandaloneBar', imports: ['assets/ui-UI.js'] },
    { fileName: 'assets/ListHero-H.js', name: 'ListHero', imports: ['assets/ui-UI.js'] },
    { fileName: 'assets/ru-R.js', name: 'ru' }, { fileName: 'assets/kk-K.js', name: 'kk' }, { fileName: 'assets/en-E.js', name: 'en' },
    { fileName: 'assets/WebEntrance-W.js', name: 'WebEntrance', imports: ['assets/ui-UI.js'] },
    { fileName: 'assets/TicketView-T.js', name: 'TicketView', imports: ['assets/qr-Q.js'], css: ['assets/TicketView-T.css'] },
    { fileName: 'assets/OfflineTickets-O.js', name: 'OfflineTickets', imports: ['assets/qr-Q.js'] },
    { fileName: 'assets/Menu-N.js', name: 'Menu', imports: ['assets/ui-UI.js'] },
    { fileName: 'assets/Everything-S.js', name: 'Everything', imports: ['assets/ui-UI.js'], css: ['assets/Everything-S.css'] },
    { fileName: 'assets/Today26-D.js', name: 'Today26', imports: ['assets/ui-UI.js'] },
    { fileName: 'assets/offlineTickets-S.js', name: 'offlineTickets', imports: ['assets/awards-A.js'] },
    { fileName: 'assets/awards-A.js', name: 'awards' },
    { fileName: 'assets/qr-Q.js', name: 'qr' },
    { fileName: 'assets/EventSheet-S.js', name: 'EventSheet', imports: ['assets/maplibre-M.js'] },
    { fileName: 'assets/maplibre-M.js', name: 'maplibre' },
  ];
  const names = [...chunks.map((c) => c.fileName), 'assets/inter-cyrillic-opsz-normal-C.woff2', 'assets/inter-cyrillic-ext-opsz-normal-X.woff2',
    'assets/inter-greek-opsz-normal-G.woff2', 'assets/inter-latin-opsz-italic-I.woff2', 'index.html', 'sw.js'];

  it('takes the page\'s files, the offline screens with all they import, the three fonts and the public files', () => {
    const s = shellOf(html, chunks, names);
    expect(s.entry).toBe('assets/index-ENTRY.js');
    expect(s.sdk).toBe('https://telegram.org/js/telegram-web-app.js?59');
    expect(s.files).toEqual([
      'assets/App-A.css', 'assets/App-A.js',
      'assets/Everything-S.css', 'assets/Everything-S.js',
      'assets/ListHero-H.js', 'assets/Menu-N.js', 'assets/OfflineTickets-O.js', 'assets/StandaloneBar-B.js', 'assets/TicketView-T.css', 'assets/TicketView-T.js', 'assets/Today26-D.js', 'assets/WebEntrance-W.js', 'assets/awards-A.js', 'assets/en-E.js',
      'assets/index-CSS.css', 'assets/index-ENTRY.js', 'assets/inter-cyrillic-ext-opsz-normal-X.woff2',
      'assets/inter-cyrillic-opsz-normal-C.woff2', 'assets/inter-latin-opsz-normal-AAA.woff2', 'assets/kk-K.js', 'assets/offlineTickets-S.js', 'assets/qr-Q.js', 'assets/ru-R.js', 'assets/ui-UI.js',
      ...PUBLIC,
    ]);
  });

  it('leaves out what the offline start never needs: other screens, the map, other font subsets', () => {
    const { files } = shellOf(html, chunks, names);
    for (const f of ['assets/EventSheet-S.js', 'assets/maplibre-M.js', 'assets/inter-greek-opsz-normal-G.woff2', 'assets/inter-latin-opsz-italic-I.woff2', 'sw.js', 'index.html'])
      expect(files).not.toContain(f);
  });

  it('names the cache by the build: the same build the same name, any change of the page or a file a new one', () => {
    const a = shellOf(html, chunks, names);
    expect(a.cache.startsWith(PREFIX)).toBe(true);
    expect(shellOf(html, chunks, names).cache).toBe(a.cache);
    expect(shellOf(html.replace('index-ENTRY', 'index-ENTRY2'), chunks.map((c) => c.name === 'index' ? { ...c, fileName: 'assets/index-ENTRY2.js' } : c), names).cache).not.toBe(a.cache);
    expect(shellOf(html, chunks.map((c) => c.name === 'kk' ? { ...c, fileName: 'assets/kk-K2.js' } : c), names).cache).not.toBe(a.cache);
  });

  it('fails the build rather than ship a shell without its entry or an offline screen', () => {
    expect(() => shellOf(html.replace(/<script type="module"[^>]+><\/script>/, ''), chunks, names)).toThrow(/entry/);
    expect(() => shellOf(html, chunks.filter((c) => c.name !== 'TicketView'), names)).toThrow(/TicketView/);
  });

  it('copes with a page without Telegram\'s SDK', () => {
    expect(shellOf(html.replace(/<script defer[^>]+><\/script>/, ''), chunks, names).sdk).toBeNull();
  });

  it('knows the chunks and fonts it must carry', () => {
    expect(LAZY).toEqual(expect.arrayContaining(['WebEntrance', 'TicketView', 'OfflineTickets', 'offlineTickets', 'Menu', 'Everything', 'Today26', 'ru', 'kk', 'en']));
    expect(FONTS.test('assets/inter-cyrillic-ext-opsz-normal-BwkfbSeq.woff2')).toBe(true);
    expect(FONTS.test('assets/inter-vietnamese-opsz-normal-BwkfbSeq.woff2')).toBe(false);
  });
});

describe('hash', () => {
  it('is stable and short', () => {
    expect(hash('abc')).toBe(hash('abc'));
    expect(hash('abc')).not.toBe(hash('abd'));
    expect(hash('x'.repeat(10_000))).toMatch(/^[0-9a-z]{1,7}$/);
  });
});

describe('firstOf', () => {
  afterEach(() => vi.useRealTimers());
  const savedPage = new Response('saved page'), networkPage = new Response('network page');
  const later = <T,>() => { let res!: (v: T) => void, rej!: (e: unknown) => void; const p = new Promise<T>((a, b) => { res = a; rej = b; }); return { p, res, rej }; };

  it('gives the network\'s answer when it comes in time', async () => {
    vi.useFakeTimers();
    const kept = vi.fn(async () => savedPage);
    const r = firstOf(Promise.resolve(networkPage), kept, DEADLINE);
    await expect(r).resolves.toBe(networkPage);
    vi.advanceTimersByTime(DEADLINE * 2);
    expect(kept).not.toHaveBeenCalled();
  });

  it.each([500, 502, 503, 504, 520, 522, 524, 530])('serves the kept page on HTTP %i, or the original response without a copy', async (status) => {
    const outage = new Response('server restarting', { status });
    await expect(firstOf(Promise.resolve(outage), async () => savedPage, Infinity)).resolves.toBe(savedPage);
    await expect(firstOf(Promise.resolve(outage), async () => undefined, Infinity)).resolves.toBe(outage);
  });

  it('opens the kept copy past the deadline on a network that holds the request', async () => {
    vi.useFakeTimers();
    const net = later<Response>();
    const r = firstOf(net.p, async () => savedPage, DEADLINE);
    await vi.advanceTimersByTimeAsync(DEADLINE);
    await expect(r).resolves.toBe(savedPage);
    net.res(networkPage); // lands later (sw.ts keeps it for next time); the answer stays the kept one
    await expect(r).resolves.toBe(savedPage);
  });

  it('waits on past the deadline when nothing is kept (the first launch)', async () => {
    vi.useFakeTimers();
    const net = later<Response>();
    const r = firstOf(net.p, async () => undefined, DEADLINE);
    await vi.advanceTimersByTimeAsync(DEADLINE * 3);
    net.res(networkPage);
    await expect(r).resolves.toBe(networkPage);
  });

  it('a newer build seen: waits for a slow network past DEADLINE, never the old page online', async () => {
    vi.useFakeTimers();
    const net = later<Response>(), kept = vi.fn(async () => savedPage);
    const r = firstOf(net.p, kept, deadline(true));
    await vi.advanceTimersByTimeAsync(NEWER_DEADLINE - 1);
    expect(kept).not.toHaveBeenCalled();
    net.res(networkPage);
    await expect(r).resolves.toBe(networkPage);
  });

  it('a newer build seen and wifi that holds the request: the kept page after NEWER_DEADLINE, not a blank screen', async () => {
    vi.useFakeTimers();
    const net = later<Response>();
    const r = firstOf(net.p, async () => savedPage, deadline(true));
    await vi.advanceTimersByTimeAsync(NEWER_DEADLINE);
    await expect(r).resolves.toBe(savedPage);
  });

  it('a newer build seen and no network: the kept page still opens (offline beats stale)', async () => {
    await expect(firstOf(Promise.reject(new TypeError('offline')), async () => savedPage, deadline(true))).resolves.toBe(savedPage);
  });

  it('offline: the kept copy at once, or the network\'s own failure when there is none', async () => {
    await expect(firstOf(Promise.reject(new TypeError('offline')), async () => savedPage, DEADLINE)).resolves.toBe(savedPage);
    await expect(firstOf(Promise.reject(new TypeError('offline')), async () => undefined, DEADLINE)).rejects.toThrow('offline');
    await expect(firstOf(Promise.reject(new TypeError('offline')), () => Promise.reject(new Error('no cache')), DEADLINE)).rejects.toThrow('offline');
  });
});

