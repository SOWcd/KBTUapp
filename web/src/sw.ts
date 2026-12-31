// The service worker (dist/sw.js, built by vite.config.ts serviceWorker(); main.ts registers it in production only).
// Its rules are lib/shell.ts. The API, media and other pages never pass through it: a student's data is never kept here.
// ponytail: no kill switch in the app. To take the worker off phones, deploy a sw.js that only deletes the kb-shell-*
// caches and calls self.registration.unregister() (a 404 for sw.js stops updates but leaves the installed worker running).
import { deadline, firstOf, keepsAsset, keepsPage, ofBuild, route, stale, type Shell } from './lib/shell';

// this build's shell, written in by vite.config.ts
const SHELL = '__KB_SHELL__' as unknown as Shell;

// the parts of the worker's scope this file uses (the app's tsconfig has the DOM's types, not the worker's)
interface Ext extends Event { waitUntil(p: Promise<unknown>): void }
interface Fetch extends Ext { request: Request; preloadResponse: Promise<Response | undefined>; respondWith(r: Promise<Response>): void }
interface Push extends Ext { data: { json(): unknown } | null }
interface Click extends Ext { notification: Notification }
interface WindowClient { url: string; frameType: string; focus(): Promise<WindowClient>; postMessage(data: unknown): void }
const sw = self as unknown as {
  registration: { scope: string; navigationPreload?: { enable(): Promise<void> }; showNotification(title: string, options: NotificationOptions): Promise<void> };
  clients: { claim(): Promise<void>; matchAll(options: { type: 'window' }): Promise<WindowClient[]>; openWindow(url: string): Promise<WindowClient | null> };
  skipWaiting(): Promise<void>;
  addEventListener(type: 'install' | 'activate', fn: (e: Ext) => void): void;
  addEventListener(type: 'fetch', fn: (e: Fetch) => void): void;
  addEventListener(type: 'push', fn: (e: Push) => void): void;
  addEventListener(type: 'notificationclick', fn: (e: Click) => void): void;
  addEventListener(type: 'message', fn: (e: Ext & { data: unknown }) => void): void;
};
const scope = () => sw.registration.scope;

sw.addEventListener('push', (e) => {
  let payload: unknown;
  try { payload = e.data?.json(); } catch { return; }
  if (!payload || typeof payload !== 'object' || !('body' in payload) || typeof payload.body !== 'string') return;
  const start = 'start' in payload && typeof payload.start === 'string' ? payload.start : '';
  const title = 'title' in payload && typeof payload.title === 'string' && payload.title ? payload.title : __APP_NAME__;
  e.waitUntil(sw.registration.showNotification(title, {
    body: payload.body, icon: new URL('icon-192.png', scope()).href, data: { start },
  }));
});

sw.addEventListener('notificationclick', (e) => {
  e.notification.close();
  const start: unknown = e.notification.data?.start;
  e.waitUntil((async () => {
    const windows = await sw.clients.matchAll({ type: 'window' });
    const app = windows.find((w) => w.frameType === 'top-level' && w.url.split(/[?#]/, 1)[0] === scope());
    const client = await app?.focus().catch(() => null) ?? await sw.clients.openWindow(scope());
    if (typeof start === 'string' && start) client?.postMessage({ pushStart: start });
  })());
});
const got = async (url: string, init: RequestInit) => {
  const r = await fetch(url, init);
  if (!r.ok || url.includes('/assets/') && !keepsAsset(r)) throw new Error(`kb-sw: ${r.status} ${url}`);
  return r;
};

// A new deploy's worker takes over at once (skipWaiting, claim): its shell is complete before it does, the old ones go.
sw.addEventListener('install', (e) => {
  void sw.skipWaiting();
  e.waitUntil((async () => {
    const cache = await caches.open(SHELL.cache);
    // a sw.js of another build than the page the server sends now (a CDN's copy): no install, tried again next launch
    const page = await got(scope(), { cache: 'reload' });
    if (!ofBuild(await page.clone().text(), SHELL.entry)) throw new Error('kb-sw: the page is of another build');
    await Promise.all(SHELL.files.map(async (f) => {
      const url = new URL(f, scope()).href;
      // a hashed file never changes: the last build's copy is this one (30 deploys a day re-download only what changed)
      const had = f.startsWith('assets/') ? await caches.match(url) : undefined;
      await cache.put(url, had && keepsAsset(had) ? had : await got(url, { cache: 'no-cache' }));
    }));
    await cache.put(scope(), page);
    // An update may still be controlled by the old worker when main sends its message. Carry its bridge forward.
    const sdk = SHELL.sdk && await caches.match(SHELL.sdk);
    if (sdk) await cache.put(SHELL.sdk!, sdk);
  })());
});

// Only a Telegram launch asks to keep its bridge. Browser sessions never download the SDK for the offline cache.
sw.addEventListener('message', (e) => {
  const sdk = SHELL.sdk;
  if (e.data !== 'kb:telegram-sdk' || !sdk) return;
  e.waitUntil(caches.open(SHELL.cache).then(async (cache) => {
    if (!await cache.match(sdk)) await cache.put(sdk, await fetch(sdk, { mode: 'no-cors' }));
  }).catch(() => {}));
});

sw.addEventListener('activate', (e) => e.waitUntil((async () => {
  // the page's request starts while the worker wakes up, not after: the worker never delays the first paint
  await sw.registration.navigationPreload?.enable().catch(() => {});
  await Promise.all(stale(await caches.keys(), SHELL.cache).map((k) => caches.delete(k)));
  await sw.clients.claim();
})()));

sw.addEventListener('fetch', (e) => {
  const r = e.request, how = route({ url: r.url, method: r.method, mode: r.mode, range: r.headers.has('range') }, scope());
  if (how === 'page') e.respondWith(page(e));
  else if (how === 'asset') e.respondWith(asset(e));
  else if (how === 'copy') e.respondWith(copy(e));
});

// (no preloadResponse before Safari 15.4: the worker's own fetch, started before anything else)
// a newer build's page came from the network (lib/shell deadline): kept as a mark in this build's cache, gone with it
const newer = () => new URL('kb-newer-build', scope()).href;
function page(e: Fetch): Promise<Response> {
  const net = Promise.resolve(e.preloadResponse).then((r) => r ?? fetch(e.request)).then((r) => {
    if (keepsPage(e.request.url, scope(), r)) {
      const copy = r.clone();
      e.waitUntil(copy.clone().text().then(async (html) => {
        const c = await caches.open(SHELL.cache);
        await (ofBuild(html, SHELL.entry) ? c.put(scope(), copy) : c.put(newer(), new Response('')));
      }));
    }
    return r;
  });
  e.waitUntil(net.catch(() => {}));
  return caches.open(SHELL.cache).then(async (c) => firstOf(net, () => c.match(scope()), deadline(!!(await c.match(newer())))));
}

async function asset(e: Fetch): Promise<Response> {
  const cache = await caches.open(SHELL.cache), had = await cache.match(e.request);
  if (had) return had;
  const r = await fetch(e.request);
  // a lazy screen opened once is there offline too (until the next build's worker)
  if (keepsAsset(r)) e.waitUntil(cache.put(e.request, r.clone()));
  return r;
}

async function copy(e: Fetch): Promise<Response> {
  const cache = await caches.open(SHELL.cache), had = await cache.match(e.request);
  const net = fetch(e.request).then((r) => {
    if (r.ok || r.type === 'opaque') e.waitUntil(cache.put(e.request, r.clone()));
    return r;
  });
  if (!had) return net;
  e.waitUntil(net.catch(() => {}));
  return had;
}
