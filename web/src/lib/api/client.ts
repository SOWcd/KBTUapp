// The real server. Calls use signed initData or the browser session; errors come back as
// { error, message } and become ApiErr.
import type { ApiError, Id, Video, Me } from './types';
import { ApiErr, lastFail } from './errors';
import type { ApiKind } from '../stats';
import { sheets } from '../state/sheets';
import { tg } from '../tg';
import { accountClosed, accountRequest } from '../state/recovery';
import { i18n } from '../i18n/index.svelte';

export const authHeaders = (webWrite = false): Record<string, string> => ({
  ...(tg.initData ? { Authorization: `tma ${tg.initData}` } : {}),
  ...(!tg.initData || webWrite ? { 'X-KBTU': '1' } : {}),
});
export const WEB_SESSION_CHANGE = 'kb-web-session-change';
export type ApplePass = { token: string; nonce: string; consent: string; lang?: string };

export async function changeWebSession(path: '/web/demo' | '/web/login' | '/web/apple' | '/web/logout' | '/web/logout-all' | '/me/logins/telegram' | '/ms/join', body?: unknown): Promise<void> {
  await call('POST', path, body);
  delete (window as { __kbFirst?: First }).__kbFirst; // asked as the session before this one (index.html): never this one's answers
  if (!tg.initData && (path === '/web/logout' || path === '/web/logout-all')) {
    await import('../webpush.svelte').then((m) => m.endWebPush()).catch(() => {});
    dispatchEvent(new Event('kb:signedOut'));
  }
  webSessionChanged();
}

export function webSessionChanged(): void {
  try { localStorage.setItem(WEB_SESSION_CHANGE, crypto.randomUUID()); } catch { /* storage may be blocked */ }
}

// the start's first answers, asked for by index.html with the page: each taken once, in the first seconds, and only when
// signed with the initData or browser session mark this app holds (else the call goes out as usual)
type FirstCall = { promise: Promise<Response>; hidden: boolean };
export type First = { auth: string; web?: string | null; at: number; r: Record<string, FirstCall | undefined> };
function first(path: string): FirstCall | undefined {
  const f = (window as { __kbFirst?: First }).__kbFirst, p = f?.r[path];
  if (!f) return undefined;
  if (!f.auth) {
    let same = false;
    try { same = f.web === localStorage.getItem(WEB_SESSION_CHANGE); } catch { /* unreadable means unverifiable */ }
    if (!same) { delete (window as { __kbFirst?: First }).__kbFirst; return undefined; }
  }
  if (!p) return undefined;
  delete f.r[path];
  return f.auth === tg.initData && Date.now() - f.at < 20_000 ? p : undefined;
}

// the waits between tries of /me while the server restarts (call), and the answers that mean it is restarting
const RESTART = [500, 1000, 2000, 4000];
const RESTARTING = new Set([502, 503, 504]);
// writes the server takes once however often they come, so they are waited out and replayed like reads: a chess move
// names its ply and a resign stands once (server chess.play), a game room's move carries its own action id (rooms.act)
const REPEATABLE = /^\/(chess\/games\/\d+\/(move|resign)|rooms\/\d+)$/;

/** Events the admin opened from Admin: their own routes go as their organizers' (server app.viewer, X-Staff-Event),
 *  each write in the owner's log. Only Admin adds to it. */
export const staffEvents = new Set<Id>();
/** Admin → "an event for a club": while that editor is open, the new event and its cover go as the admin's for this club
 *  (server app.viewer, X-Staff-Org: those routes alone; a video the creator's alone). Only that editor sets it.
 *  full: the creator's whole Studio of this club from Admin (lib/state/creator): every route of the club and of its own
 *  events (`events`) goes as its President, or as the role he views it as (`role`, X-Staff-Role). */
export const staffOrg = { id: 0 as Id, full: false, role: 'president', events: new Set<Id>() };
const orgHead = (): Record<string, string> => ({ 'X-Staff-Org': String(staffOrg.id), ...(staffOrg.full && staffOrg.role !== 'president' ? { 'X-Staff-Role': staffOrg.role } : {}) });
const staffOf = (method: string, path: string, event?: Id): Record<string, string> => {
  const o = staffOrg.id;
  if (o && method === 'POST' && (path === '/photos' || path === '/photos?logo=1' || path === '/videos' || path === `/orgs/${o}/events` || path === `/orgs/${o}/events/fill`)) return orgHead();
  const id = event === undefined ? /^\/events\/(\d+)(?:[/?]|$)/.exec(path)?.[1] : String(event);
  // A personal action always uses the student's own authority, even while Admin has the event open.
  if (/^\/events\/\d+\/(?:registration|receipt|comments|saved|team|volunteer|decline|rating|invites|santa\/wish|santa\/chat)(?:[/?]|$)/.test(path)) return {};
  // the borrowed Studio's requests and recruitment go by their own id, a co-host invite by the other club's event (server deps.py)
  if (o && staffOrg.full && (/^\/(?:rounds|round-apps|round-slots|join-requests|removals)\/\d+(?:[/?]|$)/.test(path) && !/^\/rounds\/\d+\/(?:apply|book)$/.test(path)
    || /^\/events\/\d+\/cohost\/answer$/.test(path))) return orgHead();
  if (id && staffEvents.has(+id)) return { 'X-Staff-Event': id };
  if (o && staffOrg.full && (/^\/orgs\/(\d+)(?:[/?]|$)/.exec(path)?.[1] === String(o) || id && staffOrg.events.has(+id)
    && path !== `/events/${id}/seats`)) return orgHead();
  return {};
};

/** told of each failed call by its class and its route, each id as N (App counts it against the screen in front and
 *  the route, lib/stats.ts) */
export const onFail: { fn: ((kind: ApiKind, route: string) => void) | null } = { fn: null };
const failed = (kind: ApiKind, route: string): void => { lastFail.kind = kind; lastFail.at = Date.now(); if (!route.endsWith(' /slots')) onFail.fn?.(kind, route); }; // the psychologist: never counted
export const routeOf = (method: string, path: string): string => `${method} ${path.split('?')[0].replace(/\/\d+(?=\/|$)/g, '/N')}`;

async function visible(account: AbortSignal): Promise<void> {
  while (document.hidden && !account.aborted) await new Promise<void>((resolve) => {
    const changed = () => {
      if (document.hidden && !account.aborted) return;
      document.removeEventListener('visibilitychange', changed);
      account.removeEventListener('abort', changed);
      resolve();
    };
    document.addEventListener('visibilitychange', changed);
    account.addEventListener('abort', changed, { once: true });
  });
}

// The store reviewer's made-up world (demo.ts). Enabled only by a fresh authenticated /me answer, never a cache or a query parameter.
let demo: import('./demo').Demo | undefined;
const demoRead = (path: string) => {
  const p = path.split('?')[0];
  return p === '/me' || p === '/map/graph' || p === '/map/rooms';
};
export const inDemo = (): boolean => !!demo;
const clearDemo = () => { demo?.dispose(); demo = undefined; };
// the Forum's face (screens/forum/shared.svelte.ts who) goes with the session, its code loaded or not: the next person
// on this phone never writes under a name, or a mask, they did not choose
const clearFace = () => { try { localStorage.removeItem('kbtu.fb.anon'); localStorage.removeItem('kbtu.fb.face'); } catch { /* blocked: nothing was kept */ } };
if (typeof window !== 'undefined') for (const event of ['kb:signedOut', 'kb:web-session-ended', 'kb:banned']) { addEventListener(event, clearDemo); addEventListener(event, clearFace); }

// exported for the calls kept out of the start bundle: akoTeam.ts (the admissions desk), assistantStream.ts
export async function call<T>(method: string, path: string, body?: unknown, staffEvent?: Id): Promise<T> {
  if (accountClosed()) throw new ApiErr('forbidden', 'init_data');
  const account = accountRequest();
  if (demo && path === '/web/logout-all') path = '/web/logout'; // others may be reviewing by the same code
  if (demo && !(method === 'GET' && demoRead(path)) && path !== '/web/logout') {
    const active = demo;
    const data = await active.call(method, path, body);
    if (account.aborted || accountClosed() || demo !== active) throw new ApiErr('forbidden', 'init_data');
    return data as T;
  }
  let r: Response, data: unknown;
  const raw = body instanceof Blob; // a file goes as the body itself (POST /api/photos)
  const replay = method === 'GET' || (method === 'POST' && REPEATABLE.test(path));
  const akoRead = method === 'GET' && /^\/orgs\/\d+\/ako(?:[/?]|$)/.test(path);
  const loginPoll = path === '/web/bot/finish';
  for (let resumed = false; ; resumed = true) {
    if (resumed) await visible(account);
    if (account.aborted || accountClosed()) throw new ApiErr('forbidden', 'init_data');
    let hidden = document.hidden;
    // Login polls and admissions reads need a short deadline even on older iOS without AbortSignal.timeout.
    const short = loginPoll || akoRead ? new AbortController() : null;
    const shortMs = 8000;
    const deadline = akoRead ? Date.now() + shortMs : 0;
    const timer = short ? setTimeout(() => short.abort(), shortMs) : undefined;
    const changed = () => { hidden ||= document.hidden; if (loginPoll && document.hidden) short?.abort(); };
    document.addEventListener('visibilitychange', changed);
    // A resumed read gets a fresh timeout; the old one may have expired while the app was away.
    // Use a separate timeout on older webviews that cannot combine abort signals.
    const timeout = !raw && (short?.signal ?? AbortSignal.timeout?.(100_000));
    const fallback = timeout && !AbortSignal.any ? new AbortController() : null;
    const cancel = () => fallback?.abort();
    if (fallback && timeout) {
      account.addEventListener('abort', cancel, { once: true });
      timeout.addEventListener('abort', cancel, { once: true });
    }
    const send = () => fetch('/api' + path, {
      method,
      headers: { ...authHeaders(path.startsWith('/web/')), ...staffOf(method, path, staffEvent), ...(body === undefined ? {} : { 'Content-Type': raw ? body.type || 'application/octet-stream' : 'application/json' }) },
      body: body === undefined ? undefined : raw ? body : JSON.stringify(body),
      // a lost answer (a deploy's restart, iOS backgrounding the app) would spin forever: Cloudflare gives up at 100 s
      // anyway; files are spared (a slow upload takes longer). No AbortSignal.timeout before iOS 16: no limit there
      signal: timeout ? (fallback?.signal ?? AbortSignal.any([account, timeout])) : account,
    });
    try {
      const early = !resumed && method === 'GET' && body === undefined && first(path);
      hidden ||= !!early && early.hidden;
      let p = early ? early.promise : send();
      // a deploy's restart (the proxy's 502-504, or a dropped line for a few seconds) is waited out, 8-11 s in all, instead
      // of a failure: /me decides whether the app opens at all, and the launch's other reads (posts, past events, chats,
      // clubs) failed without it: /posts 8x as often as /me (stats, Nov 29-Dec 4). Reads only, so a repeat is harmless
      if (replay && !resumed) for (const ms of RESTART) {
        const x = await p.catch(() => null);
        // (no network at all: no restart to wait out; the kept tickets show at once, not 8 s later)
        if (x && !RESTARTING.has(x.status) || !x && (hidden || document.hidden || globalThis.navigator?.onLine === false) || account.aborted) break;
        const delay = ms * (1 + Math.random() / 2); // never all phones in the same second
        if (akoRead && (short?.signal.aborted || Date.now() + delay >= deadline)) break;
        await new Promise((ok) => setTimeout(ok, delay));
        p = send();
      }
      r = await p;
      // asked with a session that no longer works (expired, then a sign-in of any kind): none of its answers is this one's
      if (early && !r.ok) delete (window as { __kbFirst?: First }).__kbFirst;
      if (r.status !== 204) data = await r.json().catch((e) => {
        if (akoRead && short?.signal.aborted) throw e;
        return null;
      });
      break;
    } catch {
      hidden ||= document.hidden;
      if (!account.aborted) failed(hidden ? 'away' : 'network', routeOf(method, path));
      // Only reads and REPEATABLE writes are replayed, once, when visible. Remember a hide/show even if rejection arrived after it.
      if (account.aborted || !hidden || !replay || resumed) throw new ApiErr('unavailable', 'network');
    } finally {
      document.removeEventListener('visibilitychange', changed);
      clearTimeout(timer);
      if (fallback && timeout) {
        account.removeEventListener('abort', cancel);
        timeout.removeEventListener('abort', cancel);
      }
    }
  }
  if (account.aborted || accountClosed()) throw new ApiErr('forbidden', 'init_data');
  if (r.status === 204) return undefined as T;
  // the store reviewer, asked before /me said so (the launch's first lists): the made-up world answers instead
  if (r.status === 403 && (data as ApiError | null)?.message === 'demo' && !demo) {
    await call('GET', '/me');
    if (demo) return call(method, path, body, staffEvent);
  }
  if (r.status === 403 && (data as ApiError | null)?.message === 'init_data') dispatchEvent(new Event('kb:initExpired'));
  if (r.status === 401 && (data as ApiError | null)?.message === 'web_session') dispatchEvent(new Event('kb:web-session-ended'));
  const why = r.status === 403 ? (data as ApiError | null)?.message : undefined; // a 400's 'consent' is a stale version sent: an error
  // the iPhone app's Terms not accepted yet (server apple.need_terms): asked over whatever was sending, then the same write again
  if (why === 'terms' && await (await import('../state/terms')).askTerms()) return call(method, path, body, staffEvent);
  // Only the platform ban includes both fields, even when empty. A club can refuse just its own application.
  if (why === 'banned' && data && typeof data === 'object' && 'reason' in data && 'contact' in data) dispatchEvent(new CustomEvent('kb:banned', { detail: data }));
  // held for the policy in force: the gate asks now, in place (App: sheets.consent), never on opening the app
  if (!r.ok && (data as ApiError | null)?.error === 'forbidden' && (data as ApiError | null)?.message === 'consent') sheets.consent();
  // the launch's "did a browser sign-in wait for me?" (no secret): the usual "no" is a 403, not a failure
  const noClaim = why === 'ms' && path === '/ms/claim' && !(body as { claim: string }).claim;
  if (!r.ok && !noClaim) failed(r.status >= 500 ? 'server' : why === 'consent' ? 'consent' : why === 'init_data' ? 'expired' : (data as ApiError | null)?.error ?? 'unavailable', routeOf(method, path));
  if (!r.ok) throw new ApiErr((data as ApiError | null)?.error ?? 'unavailable', (data as ApiError | null)?.message || undefined, (data as Record<string, unknown> | null) ?? {}, r.status);
  // an event the creator made in the Studio: its routes go as the club's from here on
  if (staffOrg.full && method === 'POST' && path === `/orgs/${staffOrg.id}/events`) staffOrg.events.add((data as { id: Id }).id);
  if (method === 'GET' && /^\/me(?:\?|$)/.test(path)) {
    const me = data as Me;
    if (!me.demo || tg.initData) clearDemo();
    else if (!demo || demo.owner !== me.id) {
      const { Demo } = await import('./demo');
      if (account.aborted || accountClosed()) throw new ApiErr('forbidden', 'init_data');
      if (demo?.owner !== me.id) { clearDemo(); demo = new Demo(me); } // two /me at once: one world
    }
  }
  return localize(demo ? demo.decorate(path, data) : data) as T;
}

// what the server has in the viewer's language: a school's name, description and short name (kbtu.edu.kz), a
// club's description and an event's title and description (ai.py). The text as typed stays in `orig`, so a second pass
// (another language, a copy from the cache) starts from it and the editors save it, never a translation.
const SHOWN = ['name', 'realName', 'title', 'description', 'body'] as const; // body: a channel's post; realName: a person's Latin short name
const POST_FORMAT = [['title', 'titleFmt'], ['body', 'fmt']] as const;
export function localize(x: unknown): unknown {
  if (Array.isArray(x)) x.forEach(localize);
  else if (x && typeof x === 'object') {
    const o = x as Record<string, unknown>;
    if (o.i18n && typeof o.i18n === 'object') {
      const orig = (o.orig ??= Object.fromEntries(SHOWN.filter((k) => typeof o[k] === 'string').map((k) => [k, o[k]]))) as Record<string, unknown>;
      const tr = (o.i18n as Record<string, Record<string, unknown> | undefined>)[i18n.lang] ?? {};
      for (const k of SHOWN) if (k in orig) o[k] = tr[k] || orig[k];
      if (o.tg) for (const [field, fmt] of POST_FORMAT) {
        if (!(fmt in orig)) orig[fmt] = o[fmt] ?? null;
        o[fmt] = tr[field] ? tr[fmt] : orig[fmt] ?? undefined;
      }
      if (tr.abbr) o.abbr = tr.abbr;
    }
    for (const [k, v] of Object.entries(o)) if (k !== 'orig' && k !== 'i18n' && k !== 'fmt' && k !== 'titleFmt' && v && typeof v === 'object') localize(v);
  }
  return x;
}

/** The object as its author typed it (an editor's starting point). */
export const original = <T extends object>(x: T): T => ({ ...x, ...((x as { orig?: object }).orig ?? {}) });

/** Whether the viewer sees this field translated by AI (the "Show original" line). */
export const translated = (x: { orig?: Record<string, string>; title?: string; description?: string | null }, k: 'title' | 'description'): boolean =>
  !!x.orig && typeof x.orig[k] === 'string' && x[k] !== x.orig[k];

export const query = (q: Record<string, number | string | undefined>) => {
  const s = Object.entries(q).filter(([, v]) => v != null).map(([k, v]) => `${k}=${encodeURIComponent(v!)}`).join('&');
  return s ? '?' + s : '';
};

// an event's video in 8 MB pieces (Cloudflare refuses a request over 100 MB; a dropped connection resends one piece):
// a piece whose answer got lost is answered with where the file stands, and the next one starts there
const PIECE = 8 * 1024 * 1024;
// signal: the editor closed; stops before the next piece (the server drops an unfinished upload by itself)
export async function uploadVideo(file: Blob, progress: (done: number) => void, wide = false, signal?: AbortSignal): Promise<Video> {
  const { id } = await call<{ id: Id }>('POST', '/videos', wide ? { size: file.size, wide } : { size: file.size });
  let at = 0, fails = 0;
  while (at < file.size) {
    if (signal?.aborted) throw new ApiErr('unavailable', 'aborted');
    try {
      at = (await call<{ at: number }>('PUT', `/videos/${id}?at=${at}`, file.slice(at, at + PIECE))).at;
      fails = 0;
      progress(at / file.size);
    } catch (x) {
      // the network: wait and send it again (the phone may have locked or switched networks); anything else is final
      if (!(x instanceof ApiErr && x.code === 'unavailable') || ++fails > 6) throw x;
      await new Promise((r) => setTimeout(r, 1500 * fails));
    }
  }
  return call('POST', `/videos/${id}/done`);
}

export async function receiptImage(path: string): Promise<string> {
  if (accountClosed()) throw new ApiErr('forbidden', 'init_data');
  const account = accountRequest();
  const r = await fetch(path, { headers: authHeaders(), signal: account }).catch(() => null);
  if (r?.status === 401) dispatchEvent(new Event('kb:web-session-ended'));
  if (!r?.ok) throw new ApiErr(r?.status === 404 ? 'not_found' : 'unavailable');
  const blob = await r.blob();
  if (account.aborted || accountClosed()) throw new ApiErr('forbidden', 'init_data');
  return URL.createObjectURL(blob);
}
