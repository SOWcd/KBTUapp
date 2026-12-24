import type { ChatFill } from '../eventFill';
// The real server. Calls use signed initData or the browser session; errors come back as
// { error, message } and become ApiErr.
import type { ResearchAnswers, ResearchSurvey, ResearchImport, ResearchInput, ResearchRequest, ResearchResults, Support, Sponsor, DonationReview, ApiError, Credits, ClubApplication, Id, OfficialPath, PersonCard, Video, AdminOrg, AdminEvent, OrgRole, TeamMember, Member, TeamSetup, MemberPatch, Friends, Friendship, FoundStudent, LinkCard, PersonRef, Media, GalleryPage, AlbumPhoto, Attendee, DoorPerson, EventUpdate, PostInput, CheckinResult, ClassItem, JoinRequest, CohostInvite, CrewKind, CrewMember, EventReport, ReportPatch, EventCard, EventFull, EventInput, Me, Org, Post, Settings, Ts, FriendInvite, CommentThread, ReportReason, ReportItem, RegistryOrg, SentMemo, RosterMember, RegistryHit, Chat, ChatSection, Chats, ClubApplicationInput, OfficialRequest, LeadersAnswer, MeetingAnswer, OrgPatch, PostPatch, OrgRef, TakenDown, Staff, StaffRow, LentStudio, AuditRow, PlatformRole, Right, MemoDraft, MemoSign, GrantItem, AdminStats, DeckStats, AdminDay, AdminAi, Round, RoundInput, RoundApp, AppStage, RoundSlot, VolunteerApp, TeamAsk, TeamPick, TeamInvite, TeamsBoard, ShortLink, StudioChat, ChatTree, WaitingChat, SwearRow, ChatRoles, RosterRequest, Skill, ForumMe, ForumCard, Ask, AskInput, Contact, ForumMod, AssistReply, Fixable, TgComment, TgcRule, VolLedger, VolPerson, VolDoor, Appeal, AppealHelp, AppealTopic, AppealStatus, SgQueue, Solved, Subjects, SubjectCard, RejectWhy } from './types';
import type { BracketMatch, BracketSeed, EventBracket, EventGroups, EventMatch, MatchScore } from './types';
import type { Archived, Penpal, PenpalReport, ReportLogEntry, ReportMarkPatch, ReviewReason, SantaChats, SantaMsg, SantaReport } from './types';
import type { LibAct, LibRoom, LibState, LibTable, LibWall } from './types';
import type { MedalRank, StreakBoard } from './types';
import type { OutsideEvent, OutsidePatch } from './types';
import type { MyMarks, Quality } from './types';
import type { AssistEvent } from './types';
import type { Room, RoomMove } from './types';
import type { Graph } from '../route';
import type { Fix } from '../locate';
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
type ApplePass = { token: string; nonce: string; consent: string; lang?: string };

async function changeWebSession(path: '/web/demo' | '/web/apple' | '/web/logout' | '/web/logout-all' | '/me/logins/telegram', body?: unknown): Promise<void> {
  await call('POST', path, body);
  delete (window as { __kbFirst?: First }).__kbFirst; // asked as the session before this one (index.html): never this one's answers
  if (!tg.initData && (path === '/web/logout' || path === '/web/logout-all')) {
    await import('../webpush.svelte').then((m) => m.endWebPush()).catch(() => {});
    dispatchEvent(new Event('kb:signedOut'));
  }
  webSessionChanged();
}

function webSessionChanged(): void {
  try { localStorage.setItem(WEB_SESSION_CHANGE, crypto.randomUUID()); } catch { /* storage may be blocked */ }
}

// the start's first answers, asked for by index.html with the page: each taken once, in the first seconds, and only when
// signed with the initData this app holds (else the call goes out as usual)
type FirstCall = { promise: Promise<Response>; hidden: boolean };
type First = { auth: string; at: number; r: Record<string, FirstCall | undefined> };
function first(path: string): FirstCall | undefined {
  const f = (window as { __kbFirst?: First }).__kbFirst, p = f?.r[path];
  if (!f || !p) return undefined;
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
  if (/^\/events\/\d+\/(?:registration|receipt|comments|saved|team|team-ask|volunteer|decline|rating|invites|santa\/wish|santa\/chat)(?:[/?]|$)/.test(path)) return {};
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
const failed = (kind: ApiKind, route: string): void => { lastFail.kind = kind; lastFail.at = Date.now(); onFail.fn?.(kind, route); };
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

// Enabled only by a fresh authenticated /me answer, never a cache or a query parameter.
let demo: import('./demo').Demo | undefined;
const demoRead = (path: string) => {
  const p = path.split('?')[0];
  return ['/me', '/events', '/events/past', '/orgs', '/posts', '/castings', '/map/graph', '/map/rooms'].includes(p)
    || /^\/(events|orgs)\/\d+$/.test(p);
};
const clearDemo = () => { demo?.dispose(); demo = undefined; };
if (typeof window !== 'undefined') for (const event of ['kb:signedOut', 'kb:web-session-ended', 'kb:banned']) addEventListener(event, clearDemo);

/** KRI's answer as it is written (POST /api/assistant/stream: one event a `data:` line, a blank line after each;
 *  `: ping` lines keep a quiet stream open). signal: Stop. The demo and a webview that can't read a stream take the
 *  plain call, and so does a refusal before the first event (call's own road for the error). A lost line or a server
 *  error may have used the question already: it throws, the question is never asked a second time. After Stop or the
 *  account's end nothing more of it reaches `on`; `done` is the last thing read. */
async function assistantStream(body: unknown, on: (e: AssistEvent) => void, signal: AbortSignal): Promise<void> {
  if (accountClosed()) throw new ApiErr('forbidden', 'init_data');
  const account = accountRequest(), own = new AbortController(), cut = () => own.abort();
  const why = () => signal.aborted ? new ApiErr('unavailable', 'stopped') : account.aborted ? new ApiErr('forbidden', 'init_data') : new ApiErr('unavailable', 'network');
  // the server pings every 10 s: a line quiet for 30 (a phone asleep, the network gone) is a lost one, not a spinner forever
  let idle: ReturnType<typeof setTimeout> | undefined;
  const wake = () => { clearTimeout(idle); idle = setTimeout(cut, 30_000); };
  const emit = (e: AssistEvent) => { if (own.signal.aborted) throw why(); on(e); if (own.signal.aborted) throw why(); };
  signal.addEventListener('abort', cut); account.addEventListener('abort', cut);
  try {
    const plain = !!demo || !('body' in Response.prototype);
    if (!plain) wake();
    const r = plain ? null : await fetch('/api/assistant/stream', { method: 'POST', headers: { ...authHeaders(), 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal: own.signal }).catch(() => null);
    if (own.signal.aborted) throw why();
    if (plain || r && !r.ok && r.status < 500) {
      clearTimeout(idle); // call has its own limit; Stop still ends the wait at once
      const stop = new Promise<never>((_, no) => own.signal.addEventListener('abort', () => no(why()), { once: true }));
      return emit({ type: 'done', answer: await Promise.race([call<AssistReply>('POST', '/assistant', body), stop]) });
    }
    if (!r?.ok || !r.body) throw new ApiErr('unavailable', 'network');
    const reader = r.body.getReader(), utf8 = new TextDecoder();
    let buf = '';
    for (;;) {
      const { done, value } = await reader.read();
      if (done) throw new ApiErr('unavailable', 'network'); // ended with no `done`: the line dropped
      wake();
      buf += utf8.decode(value, { stream: true });
      for (let i; (i = buf.indexOf('\n\n')) >= 0; buf = buf.slice(i + 2)) {
        if (!buf.startsWith('data:')) continue;
        const e = JSON.parse(buf.slice(5, i)) as AssistEvent | { type: 'error'; error: ApiErr['code']; message?: string };
        if (e.type === 'error') throw new ApiErr(e.error, e.message);
        emit(e);
        if (e.type === 'done') { void reader.cancel().catch(() => {}); return; } // a reset after it can't undo the answer
      }
    }
  } catch (e) {
    throw own.signal.aborted ? why() : e;
  } finally {
    clearTimeout(idle); signal.removeEventListener('abort', cut); account.removeEventListener('abort', cut);
  }
}

// exported for lib/api/akoTeam.ts, the admissions desk's calls: kept out of the start bundle
export async function call<T>(method: string, path: string, body?: unknown, staffEvent?: Id): Promise<T> {
  if (accountClosed()) throw new ApiErr('forbidden', 'init_data');
  const account = accountRequest();
  if (demo && !(method === 'GET' && demoRead(path)) && path !== '/web/logout') {
    const active = demo;
    const data = await active.call(method, path, body, <R>(path: string) => call<R>('GET', path));
    if (account.aborted || accountClosed() || demo !== active) throw new ApiErr('forbidden', 'init_data');
    return data as T;
  }
  let r: Response, data: unknown;
  const raw = body instanceof Blob; // a file goes as the body itself (POST /api/photos)
  const replay = method === 'GET' || (method === 'POST' && REPEATABLE.test(path));
  for (let resumed = false; ; resumed = true) {
    if (resumed) await visible(account);
    if (account.aborted || accountClosed()) throw new ApiErr('forbidden', 'init_data');
    let hidden = document.hidden;
    // A login poll must not hold up the next foreground check, including on older iOS without AbortSignal.timeout.
    const poll = path === '/web/bot/finish' ? new AbortController() : null;
    const pollTimer = poll ? setTimeout(() => poll.abort(), 8000) : undefined;
    const changed = () => { hidden ||= document.hidden; if (document.hidden) poll?.abort(); };
    document.addEventListener('visibilitychange', changed);
    // A resumed read gets a fresh timeout; the old one may have expired while the app was away.
    // Use a separate timeout on older webviews that cannot combine abort signals.
    const timeout = !raw && (poll?.signal ?? AbortSignal.timeout?.(100_000));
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
      // a deploy's restart (the proxy's 502-504, or a dropped line for a few seconds) is waited out, ~8 s in all, instead
      // of a failure: /me decides whether the app opens at all, and the launch's other reads (posts, past events, chats,
      // clubs) failed without it: /posts 8x as often as /me (stats, Nov 29-Dec 4). Reads only, so a repeat is harmless
      if (replay && !resumed) for (const ms of RESTART) {
        const x = await p.catch(() => null);
        // (no network at all: no restart to wait out; the kept tickets show at once, not 8 s later)
        if (x && !RESTARTING.has(x.status) || !x && (hidden || document.hidden || globalThis.navigator?.onLine === false) || account.aborted) break;
        await new Promise((ok) => setTimeout(ok, ms));
        p = send();
      }
      r = await p;
      // asked with a session that no longer works (expired, then a sign-in of any kind): none of its answers is this one's
      if (early && !r.ok) delete (window as { __kbFirst?: First }).__kbFirst;
      if (r.status !== 204) data = await r.json().catch(() => null);
      break;
    } catch {
      hidden ||= document.hidden;
      if (!account.aborted) failed(hidden ? 'away' : 'network', routeOf(method, path));
      // Only reads and REPEATABLE writes are replayed, once, when visible. Remember a hide/show even if rejection arrived after it.
      if (account.aborted || !hidden || !replay || resumed) throw new ApiErr('unavailable', 'network');
    } finally {
      document.removeEventListener('visibilitychange', changed);
      clearTimeout(pollTimer);
      if (fallback && timeout) {
        account.removeEventListener('abort', cancel);
        timeout.removeEventListener('abort', cancel);
      }
    }
  }
  if (account.aborted || accountClosed()) throw new ApiErr('forbidden', 'init_data');
  if (r.status === 204) return undefined as T;
  if (r.status === 403 && (data as ApiError | null)?.message === 'init_data') dispatchEvent(new Event('kb:initExpired'));
  if (r.status === 401 && (data as ApiError | null)?.message === 'web_session') dispatchEvent(new Event('kb:web-session-ended'));
  const why = r.status === 403 ? (data as ApiError | null)?.message : undefined; // a 400's 'consent' is a stale version sent: an error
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
      clearDemo(); demo = new Demo(me);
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

const query = (q: Record<string, number | string | undefined>) => {
  const s = Object.entries(q).filter(([, v]) => v != null).map(([k, v]) => `${k}=${encodeURIComponent(v!)}`).join('&');
  return s ? '?' + s : '';
};

// an event's video in 8 MB pieces (Cloudflare refuses a request over 100 MB; a dropped connection resends one piece):
// a piece whose answer got lost is answered with where the file stands, and the next one starts there
const PIECE = 8 * 1024 * 1024;
// signal: the editor closed; stops before the next piece (the server drops an unfinished upload by itself)
async function uploadVideo(file: Blob, progress: (done: number) => void, wide = false, signal?: AbortSignal): Promise<Video> {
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

async function receiptImage(path: string): Promise<string> {
  if (accountClosed()) throw new ApiErr('forbidden', 'init_data');
  const account = accountRequest();
  const r = await fetch(path, { headers: authHeaders(), signal: account }).catch(() => null);
  if (r?.status === 401) dispatchEvent(new Event('kb:web-session-ended'));
  if (!r?.ok) throw new ApiErr(r?.status === 404 ? 'not_found' : 'unavailable');
  const blob = await r.blob();
  if (account.aborted || accountClosed()) throw new ApiErr('forbidden', 'init_data');
  return URL.createObjectURL(blob);
}

function uploadForumCommentPhoto(file: Blob, progress: (value: number) => void, signal: AbortSignal): Promise<{ id: string }> {
  if (accountClosed() || signal.aborted) return Promise.reject(new ApiErr('forbidden', 'init_data'));
  const account = accountRequest();
  return new Promise((resolve, reject) => {
    const req = new XMLHttpRequest();
    const cancel = () => req.abort();
    req.open('POST', '/api/forum-comment-photos');
    req.responseType = 'json';
    req.setRequestHeader('Content-Type', file.type || 'application/octet-stream');
    for (const [name, value] of Object.entries(authHeaders())) req.setRequestHeader(name, value);
    req.upload.onprogress = (event) => { if (event.lengthComputable) progress(event.loaded / event.total); };
    req.onload = () => {
      if (req.status === 401) dispatchEvent(new Event('kb:web-session-ended'));
      if (req.status >= 200 && req.status < 300 && typeof req.response?.id === 'string') resolve(req.response);
      else reject(new ApiErr(req.response?.error || 'unavailable', req.response?.message));
    };
    req.onerror = req.onabort = () => reject(new ApiErr('unavailable'));
    req.onloadend = () => {
      signal.removeEventListener('abort', cancel);
      account.removeEventListener('abort', cancel);
    };
    signal.addEventListener('abort', cancel, { once: true });
    account.addEventListener('abort', cancel, { once: true });
    req.send(file);
  });
}

let graphRead: Promise<Graph> | undefined;

export const server = {
  mc: (): Promise<import('./types').McState> => call('GET', '/mc'),
  mcSave: (nickname: string, discord: string): Promise<import('./types').McState> => call('PUT', '/mc', { nickname, discord, rules: true, consent: 'mc1' }),
  mcWithdraw: (): Promise<import('./types').McState> => call('DELETE', '/mc'),
  mcApps: (): Promise<import('./types').McApplicant[]> => call('GET', '/mc/apps'),
  mcCsv: (): Promise<{ url: string; name: string }> => call('POST', '/mc/csv'),
  mcSync: (): Promise<import('./types').McSync> => call('GET', '/mc/sync-token'),
  mcSyncRotate: (): Promise<import('./types').McSync> => call('POST', '/mc/sync-token'),
  mcSyncRevoke: (): Promise<import('./types').McSync> => call('DELETE', '/mc/sync-token'),
  support: (): Promise<Support> => call('GET', '/donate'),
  sponsors: (): Promise<Sponsor[]> => call('GET', '/sponsors'),
  sponsorConsent: (show: boolean, consent: string, rev: number | null): Promise<Support> => call('PUT', '/donate/consent', { show, consent, rev }),
  sponsorAmount: (show: boolean, consent: string, rev: number | null): Promise<Support> => call('PUT', '/donate/amount', { show, consent, rev }),
  donationReceipt: (file: Blob, consent: string): Promise<Support> => call('POST', `/donate/receipt?consent=${encodeURIComponent(consent)}`, file),
  donationQueue: (): Promise<DonationReview[]> => call('GET', '/admin/donations'),
  reviewDonation: (id: Id, revision: number, action: 'confirm' | 'reject' | 'undo', amount?: number): Promise<void> => call('POST', `/admin/donations/${id}/review`, { revision, action, amount }),
  donationImage: (id: Id): Promise<string> => receiptImage(`/api/donate/receipts/${id}/image`),
  // the device kind rides along (the server keeps it at most once a day, for a broadcast to one platform)
  me: (withReportLog = false): Promise<Me & { reportLog?: ReportLogEntry[] }> => call('GET', `/me?platform=${tg.kind}${tg.playApp ? '&app=play' : ''}${withReportLog ? '' : '&reportLog=false'}`),
  webBotStart: (): Promise<{ nonce: string; url: string }> => call('POST', '/web/bot/start'),
  webBotFinish: async (nonce: string): Promise<boolean> => {
    const pending = await call<{ pending: true } | undefined>('POST', '/web/bot/finish', { nonce });
    if (pending) return false;
    delete (window as { __kbFirst?: First }).__kbFirst;
    webSessionChanged();
    return true;
  },
  webDemo: (code: string): Promise<void> => changeWebSession('/web/demo', { code }), // the stores' reviewers (android/README.md)
  webLogout: (): Promise<void> => changeWebSession('/web/logout'),
  webLogoutAll: (): Promise<void> => changeWebSession('/web/logout-all'),
  // the iPhone app (logic/apple.py): Apple's identity token for this tap's nonce, with the consent of the policy's clause
  appleLogin: (p: ApplePass): Promise<void> => changeWebSession('/web/apple', p),
  linkApple: (p: ApplePass): Promise<void> => call('POST', '/me/logins/apple', p),
  unlinkApple: (): Promise<void> => call('DELETE', '/me/logins/apple'),
  // Telegram's sign-in page, back with #tgAuthResult (app: to the iPhone app's sign-in sheet through /tg-back)
  telegramLinkStart: (state: string, app?: boolean): Promise<{ url: string }> => call('GET', '/me/logins/telegram' + query({ state, ios: app ? 1 : undefined })),
  linkTelegram: (widget: unknown): Promise<void> => changeWebSession('/me/logins/telegram', widget), // a new session: the old one ends
  pushDevice: (token: string, consent: string): Promise<void> => call('POST', '/me/devices', { token, consent }),
  dropPushDevice: (): Promise<void> => call('DELETE', '/me/devices'), // notifications off on this device
  webPush: (): Promise<{ key: string; on: boolean }> => call('GET', '/me/webpush'),
  subscribeWebPush: (subscription: PushSubscriptionJSON): Promise<void> => call('POST', '/me/webpush', { subscription, consent: 'push1' }),
  msStart: (): Promise<{ url: string }> => call('POST', '/ms/start'), // the KBTU Microsoft sign-in link, opened outside Telegram
  dmpHi: (): Promise<void> => call('POST', '/me/dmp-hi'), // DMP's one-time hello left (me.dmpHi): never again
  msMove: (token: string): Promise<void> => call('POST', '/ms/move', { token }), // the rebind screen's red button, with that offer's token
  msMoveCancel: (): Promise<void> => call('DELETE', '/ms/move'), // its "Not now": the offer goes
  msClaim: (claim: string): Promise<{ ok: true }> => call('POST', '/ms/claim', { claim }), // back from /ms.html (startapp=ms_<claim>): only the Telegram that started it takes it
  manualLogin: (i: { firstName: string; lastName: string; studentId: string; course: number }, consentVersion: string): Promise<Me> => call('POST', '/kbtu/manual', { ...i, consentVersion }), // only while it isn't
  updateMe: (patch: Partial<Settings> & { birthDate?: string | null; birthDateConsent?: boolean; birthdayNotify?: boolean; bio?: string; showcase?: string[]; nick?: string | null; avatarTg?: boolean; skin?: Id | 'sower' | Archived | null; frame?: string | null; phone?: string | null; school?: string | null; course?: number; city?: string | null; cityHidden?: boolean; notifyVia?: 'app' | 'telegram' }
    & { [k in Exclude<Fixable, 'course' | 'school'>]?: string }): Promise<Me> => call('PATCH', '/me', patch), // phone, city: null deletes it; a Fixable: once each (the server says `fixed` after)
  uploadMyPhoto: (file: Blob): Promise<Me> => call('POST', '/me/photo', file), // my own photo: "Photo from Telegram" goes off
  deleteMyPhoto: (): Promise<Me> => call('DELETE', '/me/photo'), // gone from the server too; Telegram's is back
  /** Deleting my account, with the KBTU login and password again; a wrong or another student's one: bad_input/'credentials';
   *  a President: conflict/'president'. */
  deleteMe: (photos: boolean = false): Promise<Me> => call('POST', '/me/delete', { photos }), // in 7 days (Me.deleteAt); photos: my album photos go too
  deleteInfo: (): Promise<{ photos: number; paid: boolean }> => call('GET', '/me/delete'), // what the delete sheet says first
  consent: (version: string): Promise<Me> => call('POST', '/me/consent', { version }), // agree to a new policy version
  keepMe: (): Promise<Me> => call('POST', '/me/keep'),
  /** an organisation's list, "is this you?": yes saves exactly the fields shown (consent: the server's claims.CONSENT), not_me deletes the row */
  answerClaim: (id: Id, answer: 'yes' | 'no' | 'not_me', fields: string[]): Promise<Me> =>
    call('POST', '/me/claims', answer === 'yes' ? { id, answer, fields, consent: 'claims1' } : { id, answer }),
  starsInvoice: (amount: number): Promise<{ url: string }> => call('POST', '/donate/stars', { amount }), // Support the app in Telegram Stars: a link for openInvoice
  dmOn: (event?: Id): Promise<Me> => call('POST', '/me/dm', { event }),

  events: (q: { from?: Ts; to?: Ts; org?: Id } = {}): Promise<EventCard[]> => call('GET', '/events' + query({ from: q.from, to: q.to, org: q.org })),
  gallery: (before?: Id): Promise<GalleryPage> => call('GET', '/gallery' + query({ before })), // every photo I may see, newest first (students; before: the last id I have)
  postGalleryPhoto: (file: Blob, place?: AlbumPhoto['place'], consent?: string): Promise<AlbumPhoto> => call('POST', '/gallery' + query({ place, consent }), file),
  deleteGalleryPhoto: (id: Id): Promise<void> => call('DELETE', `/gallery/${id}`), // mine: from the Gallery and the albums I put it in
  pastEvents: (org?: Id, mine?: boolean): Promise<EventCard[]> => call('GET', '/events/past' + query({ org, mine: mine ? 1 : undefined })), // org: a club's latest few; mine: the ones I was signed up for or came to
  attendedEvents: (): Promise<EventCard[]> => call('GET', '/events/past?attended=1'), // my check-ins in the last month
  event: (id: Id): Promise<EventFull> => call('GET', `/events/${id}`),
  addSeats: (id: Id, add: number): Promise<EventFull> => call('POST', `/events/${id}/seats`, { add }),
  changePlace: (id: Id, place: string): Promise<EventFull> => call('POST', `/events/${id}/place`, { place }), // Studio's "Change room" during the event (Head+)          // "+N seats", the club's Head+: the waitlist moves in
  decline: (id: Id, note?: string): Promise<EventCard> => call('POST', `/events/${id}/decline`, note ? { note } : {}), // a leaders meeting or a club meeting: "Can't make it" (why, required)
  leadersAnswers: (id: Id): Promise<LeadersAnswer[]> => call('GET', `/events/${id}/leaders`), // DMP: the answers per club
  meetingAnswers: (id: Id): Promise<MeetingAnswer[]> => call('GET', `/events/${id}/meeting`), // a club meeting's Head+: everyone expected
  register: (id: Id, ref?: string, phone?: string, answers?: { q: string; a: string }[], team?: TeamPick, wish?: string, teamConsent?: string): Promise<EventCard> => call('POST', `/events/${id}/registration`, { ...(ref ? { ref } : {}), ...(phone ? { phone } : {}), ...(answers ? { answers } : {}), ...(team ? { team } : {}), ...(wish ? { wish } : {}), ...(teamConsent ? { teamConsent } : {}) }), // teamConsent: the version of the line the sign-up button showed (signing up is the teams consent) // wish: Secret Santa's wishlist // team: a team event's choice (create, join by link) // answers: each with its question's words // ref: a member's code from their link; phone: asked at the sign-up, kept (needsPhone)
  unregister: (id: Id): Promise<EventCard> => call('DELETE', `/events/${id}/registration`),
  setSaved: (id: Id, on: boolean): Promise<void> => call(on ? 'PUT' : 'DELETE', `/events/${id}/saved`),

  orgs: (): Promise<Org[]> => call('GET', '/orgs'),
  // admin (pilot): clubs and their teams; who = @username or a Telegram ID of someone who opened the app once
  adminOrgs: (): Promise<AdminOrg[]> => call('GET', '/admin/orgs'),
  adminOrgEvents: (org: Id): Promise<AdminEvent[]> => call('GET', `/admin/orgs/${org}/events`),
  setRegUntil: (id: Id, until: Ts | 'now' | null): Promise<EventFull> => call('PUT', `/events/${id}/reg-until`, { until }), // registration closes now / then / at the start
  // game rooms (server logic/rooms.py): errors rate_limited rooms (a day's) / codes (wrong codes, an hour's), not_found
  // code, closed started, full; a move made on another version comes back applied: false with the room as it is
  roomCreate: (game: 'spy'): Promise<Room> => call('POST', '/rooms', { game }),
  roomJoin: (code: string): Promise<Room> => call('POST', '/rooms/join', { code }),
  room: (id: Id, v?: number): Promise<Room | undefined> => call('GET', `/rooms/${id}${v === undefined ? '' : `?v=${v}`}`), // undefined: still version v
  roomMove: (id: Id, v: number, move: RoomMove, actionId: string = Math.random().toString(36).slice(2) + Date.now().toString(36)): Promise<{ applied: boolean; room: Room | null }> =>
    call('POST', `/rooms/${id}`, { id: actionId, v, ...move }),
  santaStart: (org: Id, title: string, startsAt: Ts, budget: number, regUntil: Ts): Promise<EventFull> => call('POST', `/orgs/${org}/santa`, { title, startsAt, budget, regUntil }), // Studio's one button: the club's game made and published, or the running one (errors bad_input budget (none or out of bounds) / until)
  santaSettings: (id: Id, s: { budget?: number; regUntil?: Ts }): Promise<EventFull> => call('PUT', `/events/${id}/santa`, s), // the game's budget and deadline, until the draw
  santaWish: (id: Id, wish: string): Promise<{ wish: string }> => call('PUT', `/events/${id}/santa/wish`, { wish }), // my own wishlist changed while I'm in (errors bad_input wish, closed after the gifts day began)
  santaChat: (id: Id): Promise<SantaChats> => call('GET', `/events/${id}/santa/chat`), // my two threads of a drawn game (error not_found: none)
  santaWrite: (id: Id, side: 'to' | 'from', text: string): Promise<SantaMsg> => call('POST', `/events/${id}/santa/chat`, { side, text }), // errors rate_limited, closed (reported)
  santaReport: (id: Id, side: 'to' | 'from'): Promise<void> => call('POST', `/events/${id}/santa/chat/report`, { side }), // the thread is closed for both and goes to the app's staff
  santaReports: (): Promise<SantaReport[]> => call('GET', '/admin/santa-reports'), // the staff: reported threads, whole
  santaReportDone: (id: Id): Promise<void> => call('POST', `/admin/santa-reports/${id}/done`),
  penpal: (version?: string): Promise<Penpal | undefined> => call('GET', version ? `/penpal?v=${version}` : '/penpal'),
  penpalJoin: (consent: string): Promise<Penpal> => call('POST', '/penpal/join', { consent, adult: true }), // errors forbidden <why>, conflict paired, rate_limited penpal_joins, closed
  penpalLeave: (waiting = false): Promise<Penpal> => call('POST', '/penpal/leave', { waiting }), // waiting: the queue alone; else out of the queue or the pair, or done with an ended one
  penpalWrite: (text: string): Promise<SantaMsg> => call('POST', '/penpal/msgs', { text }), // the server cuts links, handles and phone numbers; errors rate_limited, closed
  penpalReport: (): Promise<Penpal> => call('POST', '/penpal/report'),
  penpalReveal: (yes: boolean): Promise<Penpal> => call('POST', '/penpal/reveal', { yes }), // until the deadline; errors closed
  penpalReports: (): Promise<PenpalReport[]> => call('GET', '/admin/penpal-reports'), // the staff: reported threads, whole
  penpalReportDone: (id: Id): Promise<void> => call('POST', `/admin/penpal-reports/${id}/done`),
  penpalBan: (id: Id, side: 'a' | 'b', on: boolean): Promise<void> => call('POST', `/admin/penpal-reports/${id}/ban`, { side, on }),
  santaRemind: (id: Id): Promise<{ n: number; nudgeAt: Ts | null }> => call('POST', `/events/${id}/santa/remind`), // "Remind those not in yet", once a day (error conflict soon)
  santaDraw: (id: Id): Promise<EventFull> => call('POST', `/events/${id}/santa/draw`), // Secret Santa: the one draw (errors conflict few / drawn)
  openDoor: (id: Id): Promise<EventFull> => call('POST', `/events/${id}/door-open`), // the President or a Vice opens check-in early (from 4 h before the start)
  // the club's own team (the rank rule): Vice+ manage people below them, the President hands the club over
  team: (org: Id): Promise<TeamMember[]> => call('GET', `/orgs/${org}/members`),
  /** everyone in a club or school, as anyone sees them (403 when the club hides the list) */
  people: (org: Id): Promise<Member[]> => call('GET', `/orgs/${org}/people`),
  // the club's invite link (Vice+): the same token until replaced; a student who opens it is a Member at once
  invite: (org: Id, dept?: Id): Promise<{ token: string }> => call('POST', `/orgs/${org}/invites`, dept ? { dept } : {}), // dept: the newcomer lands in that department
  acceptInvite: (token: string): Promise<Org> => call('POST', `/invites/${token}`),
  teamLink: (org: Id): Promise<{ token: string; expiresAt: Ts }> => call('POST', `/orgs/${org}/team-link`), // the link for the whole team, 7 days: the live one, else a new one
  teamLinkOff: (org: Id): Promise<void> => call('DELETE', `/orgs/${org}/team-link`),
  teamLinkBack: (org: Id): Promise<{ expiresAt: Ts }> => call('POST', `/orgs/${org}/team-link/back`), // Undo of off: the same link
  removeMember: (org: Id, user: Id): Promise<void> => call('DELETE', `/orgs/${org}/members/${user}`), // my own id = leave; a President: conflict/'president'
  transfer: (org: Id, user: Id): Promise<TeamMember[]> => call('POST', `/orgs/${org}/transfer`, { userId: user }),
  // Team 2.0: the club's own roles (Vice+) and tags (Head+), probation, removal by request, bans
  addBack: (org: Id, person: Id): Promise<void> => call('POST', `/orgs/${org}/members/${person}/back`), // still in the club's group: a member again
  teamSetup: (org: Id): Promise<TeamSetup> => call('GET', `/orgs/${org}/team`),
  saveRole: (org: Id, input: { name: string; tr?: Partial<Record<'ru' | 'kk' | 'en', string>>; color: string; rights: Right[] }, id?: Id): Promise<TeamSetup> => (id == null ? call('POST', `/orgs/${org}/roles`, input) : call('PATCH', `/orgs/${org}/roles/${id}`, input)), // conflict/'taken'
  deleteRole: (org: Id, id: Id): Promise<TeamSetup> => call('DELETE', `/orgs/${org}/roles/${id}`),
  assignRole: (org: Id, id: Id, users: Id[]): Promise<{ team: TeamMember[]; setup: TeamSetup; skipped: number }> => call('PUT', `/orgs/${org}/roles/${id}/people`, { users }), // ticked get it, the rest lose it
  saveTag: (org: Id, input: { name: string; color: string; department?: boolean }, id?: Id): Promise<TeamSetup> => (id == null ? call('POST', `/orgs/${org}/tags`, input) : call('PATCH', `/orgs/${org}/tags/${id}`, input)),
  deleteTag: (org: Id, id: Id): Promise<TeamSetup> => call('DELETE', `/orgs/${org}/tags/${id}`),
  updateMember: (org: Id, user: Id, patch: MemberPatch): Promise<TeamMember[]> => call('PATCH', `/orgs/${org}/members/${user}`, patch),
  removeFromClub: (org: Id, user: Id, ban: boolean, note: string): Promise<{ done: boolean }> => call('POST', `/orgs/${org}/members/${user}/remove`, { ban, note }), // a Head's: a request (done: false)
  decideRemoval: (id: Id, approve: boolean): Promise<void> => call('POST', `/removals/${id}`, { approve }),
  unban: (org: Id, user: Id): Promise<void> => call('DELETE', `/orgs/${org}/bans/${user}`),
  adminCreateOrg: (i: { name: string; short: string; emoji: string; official: boolean }): Promise<AdminOrg> => call('POST', '/admin/orgs', i),
  // who: an @username or Telegram ID typed by hand; { userId }: a row of the club's team (the app's id never moves to someone else)
  adminSetRole: (org: Id, who: string | { userId: Id }, role: OrgRole | 'none'): Promise<AdminOrg> => call('PUT', `/admin/orgs/${org}/role`, typeof who === 'string' ? { who, role } : { ...who, role }),
  adminSetAward: (org: Id, year: number, title: string, on: boolean): Promise<AdminOrg> => call('PUT', `/admin/orgs/${org}/award`, { year, title, on }),
  adminHideOrg: (org: Id, hidden: boolean): Promise<AdminOrg> => call('PUT', `/admin/orgs/${org}/hidden`, { hidden }), // hide, never delete
  adminPresLink: (org: Id): Promise<{ token: string; expiresAt: Ts }> => call('POST', `/admin/orgs/${org}/president-link`), // the President's one-time link, shown as a QR
  org: (id: Id): Promise<Org> => call('GET', `/orgs/${id}`),
  subscribe: (id: Id, on: boolean): Promise<Org> => call(on ? 'PUT' : 'DELETE', `/orgs/${id}/subscription`),
  apply: (org: Id, answers?: Record<string, string | string[]>): Promise<Org> => call('POST', `/orgs/${org}/join-requests`, answers ? { answers } : undefined), // join application
  withdraw: (org: Id): Promise<Org> => call('DELETE', `/orgs/${org}/join-requests/mine`),

  schedule: (): Promise<ClassItem[]> => call('GET', '/me/schedule'),
  deleteSchedule: (): Promise<void> => call('DELETE', '/me/schedule'), // my week gone from the server (the Week sheet)

  posts: (scope: 'all' | 'subs' | 'clubs' | { org: Id }): Promise<Post[]> => call('GET', '/posts?scope=' + encodeURIComponent(typeof scope === 'string' ? scope : `org:${scope.org}`)),
  react: (postId: Id, kind: 'fire' | 'heart', on: boolean): Promise<Post> => call(on ? 'PUT' : 'DELETE', `/posts/${postId}/reactions/${kind}`),
  createPost: (org: Id, input: PostInput): Promise<Post> => call('POST', `/orgs/${org}/posts`, input), // Head+; a broadcast tells every club member
  updatePost: (id: Id, patch: PostPatch): Promise<Post> => call('PATCH', `/posts/${id}`, patch), // the club's Head+: text, label, photo ("edited"), the pin
  castings: (): Promise<Post[]> => call('GET', '/castings'), // the Clubs tab's strip: not over yet, soonest first
  cancelCasting: (id: Id): Promise<Post> => call('POST', `/posts/${id}/casting/cancel`), // the club's Head+
  hidePost: (id: Id): Promise<void> => call('DELETE', `/posts/${id}`), // the club's Head+ or the admin
  readPosts: (ids: Id[]): Promise<void> => call('POST', '/posts/read', { ids }), // seen in News: unread marks go
  postVideo: (id: Id): Promise<{ src: string; poster: string | null }> => call('GET', `/posts/${id}/video`), // a channel's video: its CDN file (expires); 404 → the widget

  // a badge held in several variants (a performer who also volunteered): each shows (awards: a chunk every card's sheet
  // loads anyway, out of the start: fetched beside the call)
  person: (id: Id): Promise<PersonCard> => Promise.all([call<PersonCard>('GET', `/users/${id}`), import('../awards')]).then(([p, { splitVariants }]) => (p?.awards ? { ...p, awards: { ...p.awards, achievements: splitVariants(p.awards.achievements) } } : p)),

  // friends: a request the other one answers, or my one invite link (r_<code>) whose landing makes friends in one tap
  friends: (): Promise<Friends> => call('GET', '/friends'),
  streakBoard: (): Promise<StreakBoard> => call('GET', '/streaks/board'),
  medalRanking: (): Promise<MedalRank[]> => call('GET', '/awards/ranking'),
  findFriend: (username: string): Promise<FoundStudent> => call('GET', '/friends/find?username=' + encodeURIComponent(username)), // not_found: no student with that @username
  askFriend: (user: Id): Promise<{ person: PersonRef; friendship: Friendship }> => call('POST', '/friends/requests', { userId: user }), // 'friends' when they had asked me
  answerFriend: (user: Id, accept: boolean): Promise<Friends> => call('POST', `/friends/requests/${user}/${accept ? 'accept' : 'decline'}`),
  takeBackRequest: (user: Id): Promise<void> => call('DELETE', `/friends/requests/${user}`),
  unfriend: (user: Id): Promise<void> => call('DELETE', `/friends/${user}`),
  dismissSuggestion: (user: Id): Promise<void> => call('POST', '/pymk/dismiss', { id: user }), // People you may know's x: never suggested to each other again
  linkCard: (code: string): Promise<LinkCard> => call('GET', `/invite/${code}`), // whose invite link it is (adds nobody; guests too)
  addByLink: (code: string): Promise<{ person: PersonRef; friendship: Friendship; created: boolean }> => call('POST', `/invite/${code}`), // friends at once ('requested': they quietly declined me)
  friendJoined: (since: Ts): Promise<{ usedBy: PersonRef | null; at: Ts }> => call('GET', `/friends/joined?since=${since}`), // my invite QR on screen: the newest friend since

  // Studio (own org): Member+ reads and scans, Head+ creates, edits and sees attendees
  orgEvents: (org: Id): Promise<EventCard[]> => call('GET', `/orgs/${org}/events`),
  /** the creator's Studio of a club he isn't in (Admin; X-Staff-Org): its President's membership and every role to view it as */
  lentStudio: (org: Id): Promise<LentStudio> => call('GET', `/orgs/${org}/lent`),
  /** next week's memo to DMP, signed by me (Head+) */
  memo: (org: Id, later?: boolean): Promise<MemoDraft> => call('GET', `/orgs/${org}/memo${later ? '?later=true' : ''}`),
  /** "Open in Outlook" / "Copy": the others see it */
  memoOpened: (org: Id): Promise<void> => call('POST', `/orgs/${org}/memo/opened`),
  /** "Sent it to DMP?" -> Yes: these events leave the next memos */
  memoSent: (org: Id, ids: Id[]): Promise<void> => call('POST', `/orgs/${org}/memo/sent`, { ids }),
  memoAgain: (org: Id, event: Id): Promise<void> => call('POST', `/orgs/${org}/memo/again/${event}`),
  // The route graph is static. The map, keypad and route panel share it, and a failed read can be retried.
  mapGraph: (): Promise<Graph> => (graphRead ??= call<Graph>('GET', '/map/graph?map=kbtu').catch((error) => {
    graphRead = undefined;
    throw error;
  })),
  mapRooms: (): Promise<{ updated: string; rooms: Record<string, Record<string, number[]>> }> => call('GET', '/map/rooms'), // "free now" on the map; 404 when off (ROOMS_FILE)
  /** one memo item written from the sheet's small form (no event needed) */
  memoItem: (org: Id, item: { kind: string; fields: object; place: string; startsAt: Ts; endsAt: Ts | null }): Promise<string> => call<{ text: string }>('POST', `/orgs/${org}/memo/item`, item).then((r) => r.text),
  /** my Latin name and positions, fixed once; empty = computed */
  memoSign: (org: Id, sign: MemoSign): Promise<MemoDraft> => call('PUT', `/orgs/${org}/memo/sign`, sign),
  // casting (a club's recruitment round): the team opens and runs it, students apply
  round: (org: Id): Promise<Round | null> => call('GET', `/orgs/${org}/round`),
  openRound: (org: Id, input: RoundInput): Promise<Round> => call('POST', `/orgs/${org}/round`, input),
  updateRound: (id: Id, patch: Partial<RoundInput> & { close?: boolean }): Promise<Round> => call('PATCH', `/rounds/${id}`, patch),
  applyRound: (id: Id, body: { departments: Id[]; answers: Record<string, string | string[]>; source?: string }): Promise<Round> => call('POST', `/rounds/${id}/apply`, body),
  withdrawRound: (id: Id): Promise<Round | null> => call('DELETE', `/rounds/${id}/apply`),
  roundApps: (id: Id): Promise<RoundApp[]> => call('GET', `/rounds/${id}/apps`),
  voteApp: (id: Id, body: { verdict: 'no' | 'maybe' | 'next'; stars?: number | null; note?: string }): Promise<{ stage: AppStage }> => call('POST', `/round-apps/${id}/vote`, body),
  decideApp: (id: Id, body: { stage: AppStage; tagId?: Id | null }): Promise<{ stage: AppStage; takenTag: Id | null }> => call('POST', `/round-apps/${id}/decide`, body),
  /** the results decided so far (the round goes on); final: the undecided get a no and the round ends */
  sendRound: (id: Id, final: boolean): Promise<{ accepted: number; declined: number }> => call('POST', `/rounds/${id}/send`, { final }),
  // interviews: the team's slots and invitations, an invited applicant's time
  roundSlots: (id: Id): Promise<RoundSlot[]> => call('GET', `/rounds/${id}/slots`),
  addSlots: (id: Id, body: { date: string; from: string; to: string; minutes: number; capacity: number; place: string }): Promise<RoundSlot[]> => call('POST', `/rounds/${id}/slots`, body),
  dropSlot: (id: Id): Promise<RoundSlot[]> => call('DELETE', `/round-slots/${id}`),
  // the venue moved: the shortlisted it concerns hear it once ('limit': the round's three notices today are used up, saved quietly)
  callSlot: (id: Id): Promise<{ queued: number; slots: RoundSlot[] }> => call('POST', `/round-slots/${id}/call`),
  slotPlace: (id: Id, place: string): Promise<{ slots: RoundSlot[]; notice: 'sent' | 'limit' | 'none' }> => call('PATCH', `/round-slots/${id}`, { place }),
  inviteRound: (id: Id): Promise<{ invited: number }> => call('POST', `/rounds/${id}/invite`),
  bookSlot: (id: Id, slotId: Id | null): Promise<RoundSlot[]> => call('POST', `/rounds/${id}/book`, { slotId }),
  markShowed: (app: Id, came: boolean | null): Promise<{ showed: boolean | null }> => call('POST', `/round-apps/${app}/came`, { came }),
  createEvent: (org: Id, input: EventInput): Promise<EventFull> => call('POST', `/orgs/${org}/events`, input), // a draft
  updateEvent: (id: Id, input: EventInput): Promise<EventFull> => call('PATCH', `/events/${id}`, input),
  publishEvent: (id: Id): Promise<EventFull & { told?: boolean; tellAfter?: number | null }> => call('POST', `/events/${id}/publish`), // told: the followers heard (a public event); else from when they may
  submitEvent: (id: Id): Promise<EventFull> => call('POST', `/events/${id}/submit`), // a member's own draft to the club's President and Vices
  reviewEvent: (id: Id, ok: boolean, reason?: ReviewReason): Promise<EventFull & { told?: boolean; tellAfter?: number | null }> => call('POST', `/events/${id}/review`, { ok, reason }), // their answer: yes publishes it
  cancelEvent: (id: Id): Promise<EventFull> => call('POST', `/events/${id}/cancel`),
  deleteEvent: (id: Id): Promise<void> => call('DELETE', `/events/${id}`), // drafts only
  attendees: (id: Id): Promise<Attendee[]> => call('GET', `/events/${id}/attendees`), // the co-host's event team too, without receipts
  /** a co-host club (server logic/cohosts.py): the host's Head+ invites one or ends it; the co-host's Vice+ answers in
   *  Studio (its invites) or leaves */
  cohostInvite: (id: Id, org: Id): Promise<EventFull> => call('PUT', `/events/${id}/cohost`, { orgId: org }),
  cohostEnd: (id: Id): Promise<void> => call('DELETE', `/events/${id}/cohost`),
  /** the co-host's event team moves the event: its place alone (a room, a venue and its 2GIS link, online and its link, or none yet) */
  cohostPlace: (id: Id, body: { place: string; placeUrl: string | null; online: boolean; onlineUrl: string | null }): Promise<EventFull> => call('PUT', `/events/${id}/cohost/place`, body),
  /** the event's rules (a PDF, 5 MB and 30 pages at most): its pages come back as pictures in `doc`; replaces the old one */
  putEventDoc: (id: Id, file: Blob, title: string): Promise<EventFull> => call('PUT', `/events/${id}/doc?title=${encodeURIComponent(title)}`, file),
  dropEventDoc: (id: Id): Promise<void> => call('DELETE', `/events/${id}/doc`),
  cohostAnswer: (id: Id, yes: boolean, mute: boolean = false): Promise<CohostInvite[]> => call('POST', `/events/${id}/cohost/answer`, { yes, mute }), // mute: "don't suggest again" (that host club)
  cohostUnmute: (org: Id, host: Id): Promise<void> => call('DELETE', `/orgs/${org}/mutes/${host}`),
  /** the volunteers ledger (server logic/vol.py): readers the list, a volunteer their own; edits the President's, each with a reason */
  /** appeals to the Student Government (server logic/appeals.py); consent: the section's version, on the first send or AI help */
  appeals: (): Promise<{ items: Appeal[]; solved: Solved[] }> => call('GET', '/appeals'), // solved: the public feed (students: from 3 entries)
  sendAppeal: (a: { text: string; topic: AppealTopic | null; anon: boolean; key: string; consent?: string }): Promise<Appeal> => call('POST', '/appeals', a),
  dropAppeal: (id: Id): Promise<void> => call('DELETE', `/appeals/${id}`),
  appealHelp: (text: string, lang: string, aiConsent: 'apl-ai1'): Promise<AppealHelp> => call('POST', '/appeals/help', { text, lang, aiConsent }),
  sgQueue: (): Promise<SgQueue> => call('GET', '/sg/appeals'),
  /** the help desk (the same appeals, desk "help"): KRI's question handed to a person; its own consent version */
  myAsks: (): Promise<{ items: Appeal[] }> => call('GET', '/ask'),
  sendAsk: (a: { text: string; anon: boolean; key: string; consent?: string }): Promise<Appeal> => call('POST', '/ask', a),
  dropAsk: (id: Id): Promise<void> => call('DELETE', `/ask/${id}`),
  helpQueue: (): Promise<SgQueue> => call('GET', '/help/appeals'),
  helpAppeal: (id: Id): Promise<Appeal> => call('GET', `/help/appeals/${id}`),
  helpAct: (id: Id, change: { status?: AppealStatus; answer?: string }): Promise<Appeal> => call('POST', `/help/appeals/${id}`, change),
  sgAppeal: (id: Id): Promise<Appeal> => call('GET', `/sg/appeals/${id}`),
  sgAct: (id: Id, change: { status?: AppealStatus; answer?: string }): Promise<Appeal> => call('POST', `/sg/appeals/${id}`, change),
  solvedAdd: (e: { raised: string; changed: string; topic: AppealTopic | null }): Promise<Solved> => call('POST', '/sg/solved', e),
  solvedDrop: (id: Id): Promise<void> => call('DELETE', `/sg/solved/${id}`),
  solvedRestore: (id: Id): Promise<Solved> => call('POST', `/sg/solved/${id}/restore`), // the delete's Undo (a day)
  volLedger: (): Promise<VolLedger> => call('GET', '/vol'),
  volMine: (): Promise<VolPerson> => call('GET', '/vol/mine'),
  volPerson: (id: Id): Promise<VolPerson> => call('GET', `/vol/people/${id}`),
  volLink: (id: Id, user: Id | null): Promise<VolPerson> => call('POST', `/vol/people/${id}/link`, { user }),
  volShiftGone: (id: Id, gone: boolean, reason: string): Promise<VolPerson> => call('PATCH', `/vol/shifts/${id}`, { gone, reason }), // taken out or back; nobody types hours or times
  volDoor: (session: Id): Promise<VolDoor> => call('GET', `/vol/meets/${session}/door`),
  volResolve: (shift: Id, left: Ts | null): Promise<VolDoor> => call('POST', `/vol/shifts/${shift}/resolve`, { left }), // left null: "was here until the end"
  volHand: (session: Id): Promise<VolDoor & { token: string }> => call('POST', `/vol/meets/${session}/hand`), // the one-time link's token, given once
  volUnhand: (session: Id): Promise<VolDoor> => call('DELETE', `/vol/meets/${session}/hand`),
  volTake: (token: string): Promise<import('./types').ScreenSession> => call('POST', '/vol/hand', { token }), // the link opened: that session, mine to run
  volAddMiss: (id: Id, n: 1 | -1, reason: string): Promise<VolPerson> => call('POST', `/vol/people/${id}/misses`, { n, reason }),
  volDropMiss: (id: Id, reason: string): Promise<VolPerson> => call('POST', `/vol/misses/${id}/drop`, { reason }),
  volTeam: (session: Id, team: boolean): Promise<VolLedger> => call('POST', `/vol/meets/${session}`, { team }),
  volAccess: (user: Id, on: boolean): Promise<VolLedger> => call('POST', '/vol/access', { user, on }),
  /** door helpers (server logic/crew.py): a running club's President or Vice gives a student the scanner or the door */
  crewPut: (id: Id, user: Id, kind: CrewKind): Promise<CrewMember[]> => call('PUT', `/events/${id}/crew`, { userId: user, kind }),
  crewDrop: (id: Id, user: Id): Promise<CrewMember[]> => call('DELETE', `/events/${id}/crew/${user}`),
  /** a club's report after its event (server logic/evreports.py): read, its fields, one person's mark (null: off) */
  eventReport: (id: Id, org?: Id): Promise<EventReport> => call('GET', `/events/${id}/report${org ? `?org=${org}` : ''}`), // org: the co-host's own report (the host's without it)
  eventReportSave: (id: Id, patch: ReportPatch, org?: Id): Promise<EventReport> => call('PATCH', `/events/${id}/report${org ? `?org=${org}` : ''}`, patch),
  eventReportMark: (id: Id, user: Id, patch: ReportMarkPatch, org?: Id): Promise<EventReport> => call('PUT', `/events/${id}/report/marks/${user}${org ? `?org=${org}` : ''}`, patch),
  /** the feature's own consent, mine: given (the version shown) or withdrawn (my marks and author links go) */
  reportConsent: (version: string | null): Promise<{ consent: boolean; reportLog?: ReportLogEntry[] }> => (version ? call('POST', '/reports/consent', { consent: version }) : call('DELETE', '/reports/consent')),
  exportTeamLog: (oid: Id): Promise<void> => call('POST', `/orgs/${oid}/reports/export`),
  cohostInvites: (org: Id): Promise<CohostInvite[]> => call('GET', `/orgs/${org}/cohosts`),
  /** volunteers: I apply (a short "why") or take it back; the organizers list them and say yes or no */
  /** "Create chat": Telegram's add-the-bot-to-a-group link for this event */
  chatStart: (id: Id): Promise<string> => call<{ url: string }>('POST', `/events/${id}/chat`).then((r) => r.url),
  /** "Paste the group's link": any t.me or invite link (bad_input otherwise), null removes it; the link as saved */
  chatSet: (id: Id, link: string | null): Promise<{ chat: string | null }> => call('PUT', `/events/${id}/chat`, { link }),
  volunteer: (id: Id, note: string): Promise<EventFull> => call('POST', `/events/${id}/volunteer`, { note }),
  volunteerLeave: (id: Id): Promise<EventFull> => call('DELETE', `/events/${id}/volunteer`),
  volunteers: (id: Id): Promise<VolunteerApp[]> => call('GET', `/events/${id}/volunteers`),
  volunteerDecide: (id: Id, user: Id, yes: boolean): Promise<VolunteerApp[]> => call('PUT', `/events/${id}/volunteers/${user}`, { yes }),
  /** team events (server evteams.py): mine (make, join by link, leave; the captain's name, "find us teammates", remove),
   *  an invite link's team, and the organizer's list, Form teams and moves (team null: no team) */
  teamCreate: (id: Id, name: string): Promise<EventFull> => call('POST', `/events/${id}/team`, { name }),
  teamJoin: (id: Id, token: string): Promise<EventFull> => call('POST', `/events/${id}/team/join`, { token }),
  teamLeave: (id: Id): Promise<EventFull> => call('DELETE', `/events/${id}/team`),
  teamEdit: (id: Id, change: { name?: string; open?: boolean }): Promise<EventFull> => call('PATCH', `/events/${id}/team`, change),
  teamNewLink: (id: Id): Promise<EventFull> => call('POST', `/events/${id}/team/link`),
  teamConsent: (version: string | null): Promise<{ consent: boolean }> => (version ? call('POST', '/teams/consent', { consent: version }) : call('DELETE', '/teams/consent')), // teams' own consent: given (its version) or taken back (null)                  // the captain's: a fresh token, the old link stops working
  teamRemove: (id: Id, user: Id): Promise<EventFull> => call('DELETE', `/events/${id}/team/members/${user}`),
  teamInvite: (token: string): Promise<TeamInvite> => call('GET', `/team-invites/${encodeURIComponent(token)}`),
  teams: (id: Id): Promise<TeamsBoard> => call('GET', `/events/${id}/teams`),
  teamsForm: (id: Id, all = false): Promise<TeamsBoard> => call('POST', `/events/${id}/teams/form`, all ? { all } : {}), // all: short teams not looking for people too
  teamsMove: (id: Id, user: Id, team: Id | null): Promise<TeamsBoard> => call('PUT', `/events/${id}/teams/people/${user}`, { team }),
  eventGroups: (id: Id): Promise<EventGroups> => call('GET', `/events/${id}/groups`),
  drawGroups: (id: Id, size: number, advance = 2): Promise<EventGroups> => call('POST', `/events/${id}/groups`, { size, advance }),
  moveGroupTeams: (id: Id, group: Id, team_ids: Id[]): Promise<EventGroups> => call('PUT', `/events/${id}/groups/${group}/teams`, { team_ids }),
  scoreMatch: (event: Id, match: Id, score: MatchScore | null): Promise<EventMatch | BracketMatch> => call('PUT', `/matches/${match}`, score, event),
  removeGroups: (id: Id): Promise<void> => call('DELETE', `/events/${id}/groups`),
  eventBracket: (id: Id): Promise<EventBracket> => call('GET', `/events/${id}/bracket`),
  drawBracket: (id: Id, seed: BracketSeed): Promise<EventBracket> => call('POST', `/events/${id}/bracket`, { seed }),
  // one attendee's @username, asked on a tap (never in the list): the host's organizer, audited and capped
  attendeeContact: (id: Id, user: Id): Promise<{ username: string | null; asked?: boolean }> => call('GET', `/events/${id}/people/${user}/contact`),
  // none: the bot asks them to write to the organizer (a template, his Telegram on its button), once
  askToWrite: (id: Id, user: Id): Promise<{ asked: boolean }> => call('POST', `/events/${id}/people/${user}/ask`),
  removePerson: (id: Id, user: Id): Promise<void> => call('DELETE', `/events/${id}/people/${user}`), // the organizer's, before the start; the bot tells them
  removeTeam: (id: Id, team: Id, people: Id[]): Promise<void> => call('DELETE', `/events/${id}/teams/${team}`, { people }), // the roster the confirm showed: changed since, refused
  teamsRemind: (id: Id, user: Id): Promise<{ queued: boolean; consent: boolean; off?: boolean }> => call('POST', `/events/${id}/teams/people/${user}/remind`), // the bot's "agree to teams", once a day
  /** the host club's members' asks to come as guests (server seats.team_ask): its President and Vices list and answer */
  teamAsks: (id: Id): Promise<TeamAsk[]> => call('GET', `/events/${id}/team-asks`),
  teamDecide: (id: Id, user: Id, yes: boolean): Promise<void> => call('PUT', `/events/${id}/team-asks/${user}`, { yes }),
  /** the bot sends the attendee list as a CSV to my chat; forbidden/'no_dm' when it can't write to me */
  exportAttendees: (id: Id): Promise<void> => call('POST', `/events/${id}/attendees/export`),
  exportMembers: (oid: Id): Promise<void> => call('POST', `/orgs/${oid}/members/export`),
  guardJoin: (t: string): Promise<{ ok: boolean }> => call('POST', '/guard', { t }),
  pickOrgChat: (oid: Id, kind: 'group' | 'channel'): Promise<{ url: string }> => call('POST', `/orgs/${oid}/chats/pick`, { kind }),
  checkin: (id: Id, code: string, admit?: boolean): Promise<CheckinResult> => call('POST', `/events/${id}/checkin`, { code, admit }), // admit: a flagged receipt let in after a look
  // no QR at the door (a dead phone): the door list and a check-in by name, taken back within 10 min
  door: (id: Id): Promise<DoorPerson[]> => call('GET', `/events/${id}/door`),
  // the organizer's updates (Head+, three a day): pinned on the event, the bot pings the people going
  postUpdate: (id: Id, body: string): Promise<EventUpdate[]> => call('POST', `/events/${id}/updates`, { body }),
  rate: (id: Id, score: number, comment?: string): Promise<EventFull> => call('PUT', `/events/${id}/rating`, { score, comment: comment ?? '' }), // one tap after the event (checked-in people)
  dismissRating: (id: Id): Promise<void> => call('PUT', `/events/${id}/rating/dismiss`),
  deleteUpdate: (id: Id, update: Id): Promise<void> => call('DELETE', `/events/${id}/updates/${update}`),
  checkinPerson: (id: Id, user: Id, admit?: boolean): Promise<CheckinResult> => call('POST', `/events/${id}/checkin`, { userId: user, admit }),
  undoCheckin: (id: Id, user: Id): Promise<void> => call('DELETE', `/events/${id}/checkin/${user}`),
  /** an age_check event's door (server organizing.mark_age): a ticket holder 18+ or not, after a look at the ID */
  doorPending: (id: Id): Promise<{ pending: number; pendingCame: number; list?: import('./types').ListGuest[] }> => call('GET', `/events/${id}/door-pending`),
  tickPending: (id: Id, key: string, came = true, adult?: boolean): Promise<{ pending: number; pendingCame: number }> => call('POST', `/events/${id}/door-pending/tick`, { key, came, adult }),
  /** someone not on the list let in at the door (server guests.walk_in): checked in at once, kept by a corrected list */
  walkIn: (id: Id, name: string, team?: string, adult?: boolean): Promise<import('./types').ListGuest & { pending: number; pendingCame: number }> => call('POST', `/events/${id}/door-pending/walk-in`, { name, team, adult }),
  /** the organizers' own guest list from Studio (server organizing.guest_list): rows [name, student ID, 18+, username, team]; save false: a preview, nothing written */
  guestList: (id: Id, rows: string[][], save: boolean): Promise<import('./types').GuestListResult> => call('POST', `/events/${id}/guest-list`, { rows, save }),
  /** the bot sends the door's list as a CSV to my chat (came / not, walk-ins, teams); forbidden/'no_dm' as the attendees' */
  exportGuestList: (id: Id): Promise<void> => call('POST', `/events/${id}/guest-list/export`),
  markAge: (id: Id, user: Id, adult: boolean): Promise<{ adult: boolean }> => call('POST', `/events/${id}/age`, { user_id: user, adult }),
  /** the bot asks the checked-in guests marked under 18 to leave (once in 10 min: rate_limited); count = messaged */
  notifyMinors: (id: Id): Promise<{ count: number }> => call('POST', `/events/${id}/age/notify`),
  // Head+; re-encoded by the server, use its id as coverId; logo: a club's logo, its dark frame cut off (media.trim_frame)
  uploadPhoto: (file: Blob, logo = false): Promise<Media> => call('POST', logo ? '/photos?logo=1' : '/photos', file),
  uploadVideo, // Head+; in pieces, then compressed: its id as videoId (wide: wideVideoId)
  video: (id: Id): Promise<Video> => call('GET', `/videos/${id}`), // my upload, while it is compressed
  /** Paid events: my receipt for the seat I hold → the ticket at once (Kaspi's PDF or an image; the server reads it). */
  uploadReceipt: (event: Id, file: Blob): Promise<EventCard> => call('POST', `/events/${event}/receipt`, file),
  /** A receipt's image (its sender, the event's Head+, the admin), as an object URL to show. */
  receiptImage: (id: Id): Promise<string> => receiptImage(`/api/receipts/${id}/image`),
  /** Head+: the receipt is fine, or rejected (the ticket stops working, the seat goes on, the bot tells the student). */
  // why: a rejection's reason, which the bot names to the student (server seats.REJECT_WHY)
  reviewReceipt: (id: Id, reject: boolean, why?: RejectWhy): Promise<void> => call('POST', `/receipts/${id}/review`, why ? { reject, why } : { reject }),
  comments: (kind: 'post' | 'event', id: Id): Promise<CommentThread> => call('GET', `/${kind}s/${id}/comments`), // students
  addComment: (kind: 'post' | 'event', id: Id, body: string, asOrg?: boolean, replyTo?: Id | null): Promise<CommentThread> => call('POST', `/${kind}s/${id}/comments`, { body, asOrg: !!asOrg, ...(replyTo ? { replyTo } : {}) }), // 500 chars, 10 a minute
  setComments: (kind: 'post' | 'event', id: Id, on: boolean): Promise<CommentThread> => call('PATCH', `/${kind}s/${id}/comments`, { on }), // the club's Head+
  deleteComment: (id: Id): Promise<void> => call('DELETE', `/comments/${id}`), // mine, or as the club's Head+
  report: (target: 'comment' | 'post' | 'event' | 'user' | 'photo' | 'ask' | 'fpost', id: Id, reason: ReportReason, note?: string): Promise<void> => call('POST', '/reports', { target, id, reason, note }), // → the moderators' queue
  // the forum (F1 find people): 404 with the server's flag off, 403 for students while it's tried out
  forumMe: (): Promise<ForumMe> => call('GET', '/forum/me'),
  setForumMe: (patch: Partial<{ skills: Id[]; open: boolean; pings: boolean }>): Promise<ForumMe> => call('PUT', '/forum/me', patch),
  skills: (q: string): Promise<Skill[]> => call('GET', `/forum/skills?q=${encodeURIComponent(q)}`),
  newSkill: (name: string, force?: boolean): Promise<{ skill?: Skill; didYouMean?: Skill[] }> => call('POST', '/forum/skills', { name, force }),
  asks: (skill?: Id | null): Promise<Ask[]> => call('GET', `/forum/asks${skill ? `?skill=${skill}` : ''}`),
  newAsk: (a: AskInput): Promise<Ask> => call('POST', '/forum/asks', a),
  closeAsk: (id: Id, found: boolean | null): Promise<Ask> => call('POST', `/forum/asks/${id}/close`, { found }),
  askPeople: (id: Id): Promise<ForumCard[]> => call('GET', `/forum/asks/${id}/people`),
  findPeople: (q: string, skill?: Id | null): Promise<ForumCard[]> => call('GET', `/forum/people?q=${encodeURIComponent(q)}${skill ? `&skill=${skill}` : ''}`),
  contacts: (): Promise<Contact[]> => call('GET', '/forum/contacts'),
  offer: (to: { ask?: Id; to?: Id }): Promise<{ status: 'pending' }> => call('POST', '/forum/contacts', to),
  answerOffer: (id: Id, yes: boolean, token?: string | null): Promise<Contact[]> => call('POST', `/forum/contacts/${id}`, { yes, token }), // token: the offer's own
  block: (user: Id, on: boolean = true): Promise<void> => call('POST', '/blocks', { user, on }),
  forumMod: (): Promise<ForumMod> => call('GET', '/forum/mod'), // moderators: held requests, new skills
  // the subjects' cards: 404 without the server's file
  subjects: (): Promise<Subjects> => call('GET', '/subjects'),
  subject: (id: string): Promise<SubjectCard> => call('GET', `/subjects/${encodeURIComponent(id)}`),
  subjectReviews: (q: string): Promise<import('./types').ChannelFeedPost[]> => call('GET', '/subjects/reviews' + query({ q })),  // reviews whose words have q
  joinSubject: (id: string, note: string): Promise<SubjectCard> => call('PUT', `/subjects/${encodeURIComponent(id)}/me`, { note }),
  leaveSubject: (id: string): Promise<void> => call('DELETE', `/subjects/${encodeURIComponent(id)}/me`),
  subjectOffer: (ask: Id): Promise<{ id: Id; status: 'pending' | 'accepted' | 'declined' }> => call('POST', '/subjects/offer', { ask }),
  withdrawSubjectOffer: (id: Id): Promise<void> => call('DELETE', `/subjects/offer/${id}`),
  releaseAsk: (id: Id): Promise<Ask> => call('POST', `/forum/asks/${id}/release`),
  hideAsk: (id: Id): Promise<void> => call('POST', `/forum/asks/${id}/hide`),
  liftHold: (id: Id): Promise<void> => call('POST', `/forum/holds/${id}`), // a subject take-down lifted (Done's Undo makes it again)
  skillMod: (id: Id, change: { approve?: true; name?: string; into?: Id; delete?: true }): Promise<Skill | null> => call('PATCH', `/forum/skills/${id}`, change),
  // opened by someone's invite link or shared card; link: which one (ev_12, r, ...), each counted for them once a day
  refer: (code: string, link: string): Promise<void> => call('POST', '/referral', { code, link }),
  channelRevealed: (): Promise<{ revealed: number; next: number | null /* when I may post again (the pace); null: now */ }> => call('GET', '/forum-posts/revealed'), // how many anonymous authors were ever revealed (a count)
  channelFeed: (order: import('./types').ChannelOrder, cursor?: string, tag?: import('./types').ForumTag): Promise<import('./types').ChannelFeedPage> =>
    call('GET', '/forum-posts/feed/page' + query({ order, cursor, tag })),
  channelPost: (id: number): Promise<import('./types').ChannelFeedPost> => call('GET', `/forum-posts/feed/post/${id}`),
  channelVisit: (): Promise<import('./types').ChannelVisit> => call('GET', '/forum-posts/visit'),
  markChannelSeen: (msg: number): Promise<void> => call('PUT', '/forum-posts/visit', { msg }),
  setChannelHeart: (id: Id, hearted: boolean): Promise<import('./types').ChannelHeart> => call('PUT', `/forum-posts/${id}/heart`, { hearted }),
  setChannelReaction: (id: Id, emoji: string | null): Promise<import('./types').ChannelReactions> => call('PUT', `/forum-posts/${id}/react`, { emoji }),
  voteChannelPoll: (id: Id, choice: number): Promise<import('./types').ChannelPoll> => call('PUT', `/forum-posts/${id}/vote`, { choice }),
  setChannelComing: (id: Id, coming: boolean): Promise<{ coming: number; me: boolean }> => call('PUT', `/forum-posts/${id}/coming`, { coming }), // an ask for help: "I'm coming"
  newChannelPost: (body: string, anon: boolean, photos: Id[] = [], topic: string | null = null, poll: import('./types').ChannelPollDraft | null = null): Promise<import('./types').ChannelPost> => call('POST', '/forum-posts', { body, anon, photos, ...(topic ? { topic } : {}), ...(poll ? { poll } : {}) }), // a post with photos cannot be a poll
  uploadChannelPhoto: (file: Blob): Promise<Media & { id: Id }> => call('POST', '/forum-posts/photos', file), // a photo for my next post, re-encoded (no EXIF); unposted ones go in an hour
  appealChannelPost: (id: Id, body = '', photos: Id[] = []): Promise<import('./types').ChannelPost> => call('POST', `/forum-posts/${id}/appeal`, { body, photos }), // hidden by the AI: to a moderator (3 a day)
  channelPostWhy: (id: Id, body: string): Promise<{ explain: import('./types').ForumWhy | null }> => call('POST', `/forum-posts/${id}/why`, { body }), // the AI's reason for my refused or held post, once
  channelReplyWhy: (id: Id): Promise<{ explain: import('./types').ForumWhy | null }> => call('POST', `/forum-replies/${id}/why`), // the same for my held reply
  deleteChannelPost: (id: Id): Promise<void> => call('DELETE', `/forum-posts/${id}`), // mine: the bot takes it out of the channel
  // mine, live: the same AI look as a new post; done: changed (the bot edits the channel message in place), held: a moderator first
  editChannelPost: (id: Id, body: string, photos: Id[] = []): Promise<{ id: Id; post: Id; state: 'done' | 'held' | 'gone' }> => call('POST', `/forum-posts/${id}/edit`, { body, photos }),
  channelEditDecide: (id: Id, ok: boolean): Promise<void> => call('POST', `/forum-edits/${id}/mod`, { ok }), // moderators: a waiting edit out, or declined (the post as it was)
  channelMod: (): Promise<import('./types').ChannelMod> => call('GET', '/forum-posts/mod'), // moderators: held, and this week's live
  channelModDecide: (id: Id, ok: boolean, again: boolean = false): Promise<void> => call('POST', `/forum-posts/${id}/mod`, { ok, again }), // held: out or removed; live: only removed; again: a lost send, re-sent
  channelModRestore: (id: Id): Promise<void> => call('POST', `/forum-posts/${id}/restore`), // a moderator's take-down undone: published anew
  channelModRepublish: (id: Id): Promise<void> => call('POST', `/forum-posts/${id}/republish`), // a live post sent anew (its message lost in Telegram)
  uploadForumCommentPhoto,
  forumCommentPhoto: (path: string): Promise<string> => /^\/api\/forum-comment-photos\/[0-9a-f]{64}(?:\?thumb=1)?$/.test(path)
    ? receiptImage(path) : Promise.reject(new ApiErr('not_found')),
  discardForumCommentPhoto: (id: string): Promise<void> => call('DELETE', `/forum-comment-photos/${id}`),
  channelReplies: (post: Id): Promise<import('./types').ChannelReply[]> => call('GET', `/forum-posts/${post}/replies`), // my replies under my anonymous post
  newChannelReply: (post: Id, body: string, link: string, to?: { id: Id; tg: boolean }, photos?: string[]): Promise<import('./types').ChannelReply> => call('POST', `/forum-posts/${post}/replies`, { body, link, to, photos }), // the AI first; the bot sends it seconds later
  channelThread: (post: Id): Promise<import('./types').ChannelComment[]> => call('GET', `/forum-posts/${post}/thread`), // the post's comments, the app's and Telegram's
  setChannelSensitive: (post: Id, sensitive: boolean): Promise<void> => call('PUT', `/forum-posts/${post}/sensitive`, { sensitive }),
  newChannelComment: (post: Id, body: string, anon = false, to?: { id: Id; tg: boolean }, photos?: string[]): Promise<import('./types').ChannelReply> => call('POST', `/forum-posts/${post}/thread`, { body, anon, to, photos }), // to: Reply, as a reply to that comment in the group
  newPrivateChannelAnswer: (post: Id, body: string, anon: boolean): Promise<import('./types').ChannelReply> =>
    call('POST', `/forum-posts/${post}/private`, { body, anon, consent: 'fpa1' }),
  reportChannelComment: (post: Id, c: { id: Id; tg: boolean }): Promise<void> => call('POST', c.tg ? `/forum-posts/${post}/tg/${c.id}/report` : `/forum-replies/${c.id}/report`), // as a /report in the group
  deleteChannelReply: (id: Id): Promise<void> => call('DELETE', `/forum-replies/${id}`), // mine: out of the group
  deleteChannelComment: (post: Id, c: { id: Id; tg: boolean; private?: boolean }): Promise<void> => call('DELETE', c.private ? `/forum-posts/private/${c.id}` : c.tg ? `/forum-posts/${post}/tg/${c.id}` : `/forum-replies/${c.id}`), // mine, from the thread: out of the group
  channelReplyMod: (id: Id, ok: boolean, again: boolean = false): Promise<void> => call('POST', `/forum-replies/${id}/mod`, { ok, again }), // held: out or removed; live: kept or taken down; again: a lost send, re-sent
  channelReplyRestore: (id: Id): Promise<void> => call('POST', `/forum-replies/${id}/restore`), // a take-down undone
  mapFlaw: (f: { ver: string; floor: number; u: number; v: number; px: number; py: number; body: string }): Promise<void> => call('POST', '/map/flaws', f), // a long press on the map
  mapFlaws: (): Promise<{ id: Id; ver: string; floor: number; u: number; v: number; px: number | null; py: number | null; body: string; at: Ts; done: Ts | null }[]> => call('GET', '/map/flaws'), // the admin
  // KBTU's psychologist (server bookings.py): never counted, never kept on the phone
  slots: (): Promise<import('./types').Slots> => call('GET', '/slots'),
  bookHour: (body: Record<string, unknown>): Promise<{ booked: Ts }> => call('POST', '/slots', body),
  forgetSlot: (): Promise<void> => call('DELETE', '/slots'),
  // library seats (server logic/library.py): a scanned sticker's code goes with every seat action (I'm at the table)
  library: (): Promise<LibState> => call('GET', '/library'),
  libTable: (code: string): Promise<LibTable> => call('POST', '/library/table', { code }),
  libSit: (code: string, seat: number, consent?: string): Promise<LibAct> => call('POST', '/library/sit', { code, seat, consent }),
  libReport: (code: string, seat: number, consent?: string): Promise<LibAct> => call('POST', '/library/report', { code, seat, consent }),
  libStill: (code: string, report: Id): Promise<LibAct> => call('POST', '/library/still', { code, report }),
  libHere: (): Promise<LibState> => call('POST', '/library/here'),
  libLeave: (): Promise<LibState> => call('POST', '/library/leave'),
  libWithdraw: (): Promise<void> => call('DELETE', '/library/consent'),
  libRooms: (): Promise<LibRoom[]> => call('GET', '/admin/library'),
  libAddRoom: (name: string): Promise<LibRoom[]> => call('POST', '/admin/library/rooms', { name }),
  libEditRoom: (id: Id, patch: { name?: string; gone?: boolean }): Promise<LibRoom[]> => call('PATCH', `/admin/library/rooms/${id}`, patch),
  libAddTables: (room: Id, seats: number, n: number): Promise<LibRoom[]> => call('POST', `/admin/library/rooms/${room}/tables`, { seats, n }),
  libEditTable: (id: Id, patch: { label?: string; seats?: number; gone?: boolean }): Promise<LibRoom[]> => call('PATCH', `/admin/library/tables/${id}`, patch),
  libStickers: (room: Id, pages: string[]): Promise<void> => call('POST', `/admin/library/rooms/${room}/stickers`, { pages }), // the PDF comes in the bot's chat
  libWall: async (key: string): Promise<LibWall | null> => { // the big screen: no sign-in, the room's key is all it needs
    const r = await fetch(`/api/library/screen/${encodeURIComponent(key)}`).catch(() => null);
    return r?.ok ? r.json() : null;
  },
  mapFlawsMine: (): Promise<{ id: Id; ver: string; floor: number; u: number; v: number; px: number | null; py: number | null; body: string }[]> => call('GET', '/map/flaws/mine'), // my own open ones, pins on the map
  mapFlawDone: (id: Id, done: boolean): Promise<void> => call('POST', `/map/flaws/${id}/done`, { done }),
  research: (): Promise<ResearchSurvey[]> => call('GET', '/research'),
  answerResearch: (slug: string, answers: ResearchAnswers, anonymous: boolean, consent: string): Promise<void> => call('POST', `/research/${encodeURIComponent(slug)}/answers`, { answers, anonymous, consent }),
  proposeResearch: (body: ResearchInput): Promise<void> => call('POST', '/research/requests', body),
  importResearch: (url: string): Promise<ResearchImport> => call('POST', '/research/import', { url }),
  researchResults: (slug: string): Promise<ResearchResults> => call('GET', `/research/${encodeURIComponent(slug)}/results`),
  exportResearch: (slug: string): Promise<void> => call('POST', `/research/${encodeURIComponent(slug)}/export`), // a CSV into my chat with the bot
  closeResearch: (slug: string): Promise<void> => call('POST', `/research/${encodeURIComponent(slug)}/close`),
  researchRequests: (): Promise<ResearchRequest[]> => call('GET', '/admin/research'),
  approveResearch: (id: Id, approved: boolean): Promise<void> => call('POST', `/admin/research/${id}`, { approved }),

  // to the creator (server logic/helpus.py): an anonymous line, a signed offer to help; the admin's list of both
  helpAnon: (body: string): Promise<void> => call('POST', '/helpus/anon', { body }),
  helpOffer: (kinds: string[], note: string, consent: string): Promise<void> => call('POST', '/helpus/offer', { kinds, note, consent }),
  helpList: (): Promise<{ anon: { body: string; day: number; new: boolean }[]; offers: { id: Id; person: PersonRef; username: string | null; kinds: ('code' | 'design' | 'ideas' | 'partner' | 'lang' | 'test')[]; note: string | null; at: Ts; new: boolean }[] }> => call('GET', '/helpus'),
  helpSeen: (day: number, offer: Id): Promise<void> => call('POST', '/helpus/seen', { day, offer }), // read up to what the list showed
  assistantStream: (q: string, history: { role: 'user' | 'assistant'; text: string }[], context: { kind: 'event' | 'club'; id: Id } | undefined, supportOffered: boolean, on: (e: AssistEvent) => void, signal: AbortSignal): Promise<void> => assistantStream({ q, history, context, supportOffered }, on, signal), // the same question, its answer as it is written
  kriGoogle: (on: boolean): Promise<{ yes: boolean }> => (on ? call('POST', '/assistant/google', { consent: 'kri-g1' }) : call('DELETE', '/assistant/google')), // the assistant's own yes to Google (server assistant.GOOGLE_YES: the card's version), given or taken back
  kriVoice: (audio: Blob, yes: boolean): Promise<{ text: string }> => call('POST', '/assistant/voice' + (yes ? '?consent=kri-v1' : ''), audio), // a recording into text for the field (server assistant.VOICE_YES: my yes goes with the first one); nothing of it is kept
  kriVoiceOff: (): Promise<{ yes: boolean }> => call('DELETE', '/me/voice'), // that yes taken back
  kriDislikeOff: (): Promise<{ yes: boolean }> => call('DELETE', '/me/dislike'), // the 👎 choice forgotten: the next one asks again
  assistantVote: (mark: string, vote: 'up' | 'down', qa: { pair?: string; q?: string; a?: string; consent?: 'kri-d1'; send?: boolean }): Promise<{ sent: boolean }> => call('POST', '/assistant/vote', { mark, vote, ...qa }), // 👍/👎 on an answer's signed topic; a 👎 sends its signed question and answer, no name, on my own yes
  eventFill: (org: Id, text: string, have?: ChatFill, question?: string): Promise<ChatFill> => call('POST', `/orgs/${org}/events/fill`, { text, have, question }),
  qrCheckin: (p: string): Promise<{ title: string; done: boolean; left: boolean; again: boolean }> => call('POST', '/checkin', { p }), // a scan of a check-in QR (ci_…): done = counted, else waits for my sign-up
  screens: (): Promise<import('./types').ScreenSession[]> => call('GET', '/screens'), // the check-in sessions I run
  screenAct: (id: Id, act: 'start' | 'finish' | 'out' | 'in' | 'show'): Promise<import('./types').ScreenSession> => call('POST', `/screens/${id}/${act}`), // out/in: the QR marks leaving or arriving; show: this phone is showing it (the lease, checkin.py)
  clubScreen: (org: Id, title: string, who: 'club' | 'all' | Id): Promise<import('./types').ScreenSession> => call('POST', `/orgs/${org}/screens`, { title, who }), // a club's own session, no event (who runs its sessions; capped); who: the expected list frozen now (a tag's id: its people)
  screenBadge: (id: Id, qr: string): Promise<{ person: string; done: boolean }> => call('POST', `/screens/${id}/badge`, { qr }), // marked by hand: a student's badge QR scanned by who runs it
  screenPeople: (id: Id): Promise<{ came: string[]; other: string[]; absent: string[] }> => call('GET', `/screens/${id}/people`), // the host's three lists: the members who came, who came not on the list, the members who haven't
  screenCsv: (id: Id): Promise<{ url: string; name: string }> => call('POST', `/screens/${id}/csv`), // a short-lived link for Telegram's download
  screenGrant: (id: Id, code: string): Promise<{ granted: number; batch: string }> => call('POST', `/screens/${id}/grant`, { code }), // the owner: an award to everyone counted (Admin → Awards); undoBatch(batch)
  restore: (target: TakenDown['target'], id: Id): Promise<void> => call('POST', `/admin/taken-down/${target}/${id}/restore`), // admin: undo one
  resolveReport: (target: ReportItem['target'], id: Id, remove: boolean, abuse?: boolean, rule?: TgcRule): Promise<void> => call('POST', `/admin/reports/${target}/${id}`, { remove, abuse, rule }), // admin: take it down or leave it (a Telegram comment: the terms clause it broke, or the reports were abuse)
  tgComment: (): Promise<TgComment | null> => call('POST', '/me/tg-comment'), // my own deleted Telegram comment, to me alone
  myClubApplication: (): Promise<ClubApplication | null> => call<{ application: ClubApplication | null }>('GET', '/club-applications/mine').then((r) => r.application), // starting a club: my latest application
  applyClub: (input: ClubApplicationInput): Promise<ClubApplication> => call('POST', '/club-applications', input),
  decideClubApplication: (id: Id, approve: boolean, reason?: string): Promise<ClubApplication> => call('POST', `/admin/club-applications/${id}`, { approve, reason: reason ?? '' }),
  officialPath: (org: Id): Promise<OfficialPath | null> => call<{ path: OfficialPath | null }>('GET', `/orgs/${org}/official-path`).then((r) => r.path), // the club's team: the Ascent's checklist (null: official already)
  askOfficial: (org: Id): Promise<OfficialPath | null> => call<{ path: OfficialPath | null }>('POST', `/orgs/${org}/official-path`).then((r) => r.path), // its President or a Vice, at the top: asks DMP for the ✓
  decideOfficial: (id: Id, approve: boolean, reason?: string): Promise<OfficialRequest> => call('POST', `/admin/official-requests/${id}`, { approve, reason: reason ?? '' }), // admin
  /** Admin → Awards: give a person a manual award (the bot sends them its card); undo: ungrant(its id) */
  giveGrant: (userId: Id, code: GrantItem['code'], orgId?: Id, reason?: string): Promise<GrantItem> => call('POST', '/admin/grants', { userId, code, orgId, reason }), // orgId: Club founder's club
  /** the scanner: a person's card QR is one grant; `run` names this opening of the camera for undoBatch('s_' + run) */
  grantScan: (qr: string, code: GrantItem['code'], run?: string): Promise<GrantItem> => call('POST', '/admin/grants/scan', { qr, code, run }),
  /** undo a scanner run ('s_…'), a link's people ('l_' + token), a check-in session's (screenGrant's batch) */
  undoBatch: (batch: string): Promise<{ undone: number }> => call('POST', '/admin/grants/undo', { batch }),
  /** Admin → Awards' rows: how many hold each award (a badge once a person); who holds one, newest first */
  awardCounts: (): Promise<Record<string, number>> => call('GET', '/admin/awards'),
  awardPeople: (award: string): Promise<GrantItem[]> => call('GET', `/admin/awards/${award}/people`),
  /** one person's manual awards (the chips) */
  awardsOf: (userId: Id): Promise<import('./types').BadgeHolder> => call('GET', `/admin/grants/of/${userId}`),
  /** my award links of the last 30 days, live first, with who used each; revoke stops one now */
  grantLinks: (): Promise<import('./types').GrantLink[]> => call('GET', '/admin/grant-links'),
  revokeLink: (token: string): Promise<void> => call('DELETE', `/admin/grant-links/${token}`),
  /** undo one of my grants, at any time */
  ungrant: (id: Id): Promise<void> => call('DELETE', `/admin/grants/${id}`),
  /** a manual award back off a person, at any time (a mistake): every grant of it */
  takeBackGrant: (userId: Id, code: GrantItem['code']): Promise<import('./types').BadgeHolder & { reason?: string | null }> => call('POST', '/admin/grants/take-back', { userId, code }),
  useGrantLink: (token: string): Promise<{ code: string }> => call('POST', `/grant-links/${token}`),
  /** Admin → Awards → Show QR: open one for an award, its current code (closing it: revokeLink); a student's scan of it */
  openBadgeQr: (code: GrantItem['code']): Promise<import('./types').BadgeQr> => call('POST', '/admin/badge-qr', { code }),
  badgeQr: (token: string): Promise<import('./types').BadgeQr> => call('GET', `/admin/badge-qr/${token}`),
  claimBadgeQr: (p: string): Promise<{ code: string }> => call('POST', '/badge-qr', { p }),
  /** find a student with their manual awards; the owner's check-in sessions */
  badgeSessions: (): Promise<import('./types').BadgeSession[]> => call('GET', '/admin/badges/sessions'),
  staff: (): Promise<Staff> => call('GET', '/admin/staff'), // admin: the app's team and the banned
  staffSearch: (q: string): Promise<StaffRow[]> => call('GET', '/admin/people?q=' + encodeURIComponent(q)),
  search: (q: string): Promise<{ events: EventCard[]; clubs: OrgRef[] }> => call('GET', '/search?q=' + encodeURIComponent(q)), // the one search: by any name, what I may see (the admin: all)
  searchMore: (q: string): Promise<import('./types').SearchMore> => call('GET', '/search/more?q=' + encodeURIComponent(q)), // the global search: what the app doesn't hold
  staffMutes: (): Promise<import('./types').StaffMute[]> => call('GET', '/admin/notifications'), // staff: my work-item notifications
  setStaffMute: (kind: string, on: boolean): Promise<import('./types').StaffMute[]> => call('PUT', `/admin/notifications/${kind}`, { on }), // admin → People: by name, @username, student ID or id
  inbox: (): Promise<import('./types').Inbox> => call('GET', '/admin/inbox'), // staff: everything waiting, and what was done lately
  undoDone: (id: Id): Promise<void> => call('POST', `/admin/done/${id}/undo`), // a Done row taken back (each undo keeps its own rules)
  adminDeleteEvent: (id: Id): Promise<void> => call('DELETE', `/admin/events/${id}`), // admin: hidden now, gone in a day (Undo till then)
  setStaff: (userId: Id, role: PlatformRole): Promise<Staff> => call('POST', '/admin/staff', { userId, role }), // admin role: the owner only
  ban: (userId: Id, on: boolean, reason?: string): Promise<Staff> => call('POST', '/admin/ban', { userId, on, reason: reason ?? null }), // a reason to ban (he sees it)
  audit: (): Promise<AuditRow[]> => call('GET', '/admin/audit'), // the owner: the last 200 actions done with power
  adminStats: (): Promise<AdminStats> => call('GET', '/admin/stats'),
  deckStats: (): Promise<DeckStats> => call('GET', '/smp'),
  adminDay: (day: number): Promise<AdminDay> => call('GET', `/admin/stats/${day}`),
  adminAi: (): Promise<AdminAi> => call('GET', '/admin/ai'),
  aiRetry: (): Promise<void> => call('POST', '/admin/ai/retry'),
  /** the people of the app: the whole screen in one read; my answer to "name me?" (the text's version, and the latest answer the app saw: a yes on top of anything newer is refused) */
  credits: (): Promise<Credits> => call('GET', '/credits'),
  creditsConsent: (show: boolean, version: string, rev: number | null): Promise<unknown> => call('PUT', '/credits/consent', { show, consent: version, rev }),
  chats: (): Promise<Chats> => call('GET', '/chats'), // the chats directory
  /** any chat suggested from the app: @name, a t.me link or an invite link */
  suggestChat: (link: string): Promise<{ status: 'sent' | 'waiting' | 'exists' | 'org' | 'limit' | 'later' | 'slow' | 'notchat' | 'bad'; title: string }> => call('POST', '/chats/suggest', { link }),
  chatOpened: (id: Id): Promise<void> => call('POST', `/chats/${id}/opened`), // the tick
  addChat: (input: { title: string; url: string; kind: Chat['kind']; school: string | null; course: number | null }): Promise<Chat> => call('POST', '/admin/chats', input), // moderators, admin
  outsideQueue: (): Promise<OutsideEvent[]> => call('GET', '/admin/outside'), // the admin: events outside KBTU, drafts first
  outsideImport: (url: string): Promise<{ made: number; over: number; had: number }> => call('POST', '/admin/outside/import', { url }),
  outsideSave: (id: Id, patch: OutsidePatch): Promise<OutsideEvent> => call('PUT', `/admin/outside/${id}`, patch),
  readGroups: (): Promise<{ id: number; title: string; name: string; on: boolean }[]> => call('GET', '/admin/groups'), // the admin: the group chats read for announcements
  readGroup: (id: number, on: boolean): Promise<void> => call('PUT', `/admin/groups/${id}`, { on }),
  foundOrg: (id: Id, org: Id): Promise<{ event: Id; org: OrgRef }> => call('POST', `/admin/found/${id}/org`, { orgId: org }), // an event found in a group: whose it is, its draft
  foundDrop: (id: Id, dropped: boolean): Promise<void> => call('PUT', `/admin/found/${id}`, { dropped }), // dismissed, or the Undo
  setChatOrg: (id: Id, org: Id | null): Promise<Chat> => call('PUT', `/admin/chats/${id}/org`, { orgId: org }), // the admin: whose a catalog chat is
  setChatSection: (id: Id, section: ChatSection): Promise<Chat> => call('PUT', `/admin/chats/${id}/section`, { section }), // staff: what a chat is for (the AI's mark goes)
  chatTree: (org: Id): Promise<ChatTree> => call('GET', `/orgs/${org}/chats/tree`), // the club's groups as a tree (Vice+)
  placeChat: (org: Id, chat: Id, place: 'main' | 'dept' | 'other' | null, tag?: Id): Promise<ChatTree> => call('PUT', `/orgs/${org}/chats/${chat}/place`, { place, tag }), // a label only
  followChat: (org: Id, chat: Id, on: boolean): Promise<ChatTree> => call('PUT', `/orgs/${org}/chats/${chat}/follow`, { on }), // the club's members follow this group
  orgChats: (org: Id): Promise<StudioChat[]> => call('GET', `/orgs/${org}/chats`), // Vice+ (and the admin): the org's chats in Studio
  addOrgChat: (org: Id, link: string): Promise<StudioChat[]> => call('POST', `/orgs/${org}/chats`, { link }), // @name, t.me link or invite link; bad_input notchat, conflict taken / limit, unavailable
  mainOrgChat: (org: Id, chat: Id): Promise<StudioChat[]> => call('PUT', `/orgs/${org}/chats/${chat}/main`), // a public channel only
  dropOrgChat: (org: Id, chat: Id): Promise<StudioChat[]> => call('DELETE', `/orgs/${org}/chats/${chat}`),
  waitingChats: (org: Id): Promise<WaitingChat[]> => call('GET', `/orgs/${org}/chats/waiting`), // chats I made our bot an admin in, mine to link here
  linkWaitingChat: (org: Id, wait: Id): Promise<StudioChat[]> => call('POST', `/orgs/${org}/chats/waiting/${wait}`), // conflict rights: the bot or I no longer its admin; taken / not_found
  rosterSeen: (): Promise<void> => call('POST', '/roster/seen'), // the join toasts shown
  rosterClaim: (row: Id): Promise<void> => call('POST', `/roster/${row}/claim`), // "Yes, it's me" on a row under another name
  rosterRequests: (org?: Id): Promise<RosterRequest[]> => call('GET', org ? `/roster/requests?org=${org}` : '/roster/requests'), // the claims I confirm (President; DMP for a club without one)
  rosterDecide: (row: Id, ok: boolean): Promise<void> => call('POST', `/roster/requests/${row}`, { ok }), // the main channel's posts in the club's news
  mirrorOrgChat: (org: Id, chat: Id, on: boolean): Promise<StudioChat[]> => call('PUT', `/orgs/${org}/chats/${chat}/mirror`, { on }),
  newsOrgChat: (org: Id, chat: Id, topic: number | null): Promise<StudioChat[]> => call('PUT', `/orgs/${org}/chats/${chat}/news`, { topic }),
  swearOrgChat: (org: Id, chat: Id, on: boolean): Promise<StudioChat[]> => call('PUT', `/orgs/${org}/chats/${chat}/swear`, { on }), // President or Vice; conflict rights: the bot can't delete and restrict there
  swearReport: (org: Id): Promise<SwearRow[]> => call('GET', `/orgs/${org}/chats/swear`), // President, Vice, Heads
  chatRoles: (org: Id, chat: Id): Promise<ChatRoles> => call('GET', `/orgs/${org}/chats/${chat}/roles`), // the group's admins against the club's roles, asked of Telegram now
  deleteChat: (id: Id): Promise<void> => call('DELETE', `/admin/chats/${id}`), // a suggestion declined too
  approveChat: (id: Id): Promise<Chat> => call('POST', `/admin/chats/${id}/approve`), // a suggested chat into the catalog
  registry: (back: number = 0): Promise<RegistryOrg[]> => call('GET', `/registry/orgs?back=${back}`), // DMP Head+ and the admin; a month `back` months ago (0–12)
  registryRoster: (org: Id): Promise<RosterMember[]> => call('GET', `/registry/orgs/${org}/members`),
  /** DMP Head+ (and the admin) give a club the ✓ or take it back; its President hears it from the bot */
  setOfficial: (org: Id, on: boolean): Promise<OrgRef> => call('POST', `/registry/orgs/${org}/official`, { on }),
  registryChats: (): Promise<ChatTree[]> => call('GET', '/registry/chats'), // every organisation's groups as trees (DMP Head+, the admin)
  registryMemos: (): Promise<SentMemo[]> => call('GET', '/registry/memos'), // the memos clubs marked sent in the last 7 days
  registrySearch: (q: string): Promise<RegistryHit[]> => call('GET', `/registry/search?q=${encodeURIComponent(q)}`), // a club member by name or student ID
  registryExport: (): Promise<void> => call('POST', '/registry/export'), // every roster as a CSV into my chat with the bot
  markUnlocked: (code: string, level: number): Promise<{ unlocked: Me['unlocked'] }> => call('POST', '/me/unlocked', { code, level }), // the unlock moment was shown
  anthemHeard: (): Promise<{ unlocked: Me['unlocked'] }> => call('POST', '/me/anthem'), // the anthem heard start to finish without skipping: its award (once)
  sundayHere: (fix: Fix): Promise<{ unlocked: Me['unlocked'] }> => call('POST', '/me/sunday', { ...fix, consent: 'geo1' }), // "I'm at KBTU": checked, never kept (server sunday.CONSENT)
  calendarFeed: (): Promise<{ page: string; feed: string }> => call('POST', '/me/calendar'), // my events in the phone's calendar (a kept secret address)
  resetCalendar: (): Promise<void> => call('DELETE', '/me/calendar'), // the old address stops; the next calendarFeed() makes a new one
  eventInvites: (id: Id): Promise<FriendInvite[]> => call('GET', `/events/${id}/invites`), // "Bring a friend": my friends and where they stand
  inviteFriend: (id: Id, userId: Id): Promise<FriendInvite[]> => call('POST', `/events/${id}/invites`, { userId }), // the bot brings them our card; once per friend and event
  addAlbumPhoto: (id: Id, file: Blob): Promise<EventFull> => call('POST', `/events/${id}/photos`, file), // the guests' album (canAddPhotos); re-encoded like a cover
  removeAlbumPhoto: (id: Id, photo: Id): Promise<EventFull> => call('DELETE', `/events/${id}/photos/${photo}`), // mine, or any as the club's Head+
  // Vice+: applications and whether the club takes them
  joinRequests: (org: Id): Promise<JoinRequest[]> => call('GET', `/orgs/${org}/join-requests`),
  decideJoin: (id: Id, accept: boolean): Promise<void> => call('POST', `/join-requests/${id}/${accept ? 'accept' : 'reject'}`),
  memberMarks: (org: Id, user: Id): Promise<{ marks: Quality[] }> => call('GET', `/orgs/${org}/members/${user}/marks`),
  setMark: (org: Id, user: Id, q: Quality, on: boolean): Promise<{ marks: Quality[] }> => call(on ? 'PUT' : 'DELETE', `/orgs/${org}/members/${user}/marks/${q}`),
  myMarks: (): Promise<MyMarks> => call('GET', '/me/marks'),
  hideMark: (org: Id, quality: Quality, hidden: boolean): Promise<MyMarks> => call('PATCH', '/me/marks', { org, quality, hidden }),
  showMarks: (shown: boolean): Promise<MyMarks> => call('PATCH', '/me/marks', { shown }),
  setRecruiting: (org: Id, on: boolean): Promise<Org> => call('PATCH', `/orgs/${org}`, { recruiting: on }),
  /** the club's profile (Vice+): name, letters, emoji, cover, about, links */
  updateOrg: (org: Id, patch: OrgPatch): Promise<Org> => call('PATCH', `/orgs/${org}`, patch),
  deleteOrg: async (org: Id): Promise<void> => { await call('DELETE', `/orgs/${org}`); }, // the President's own empty club (made by mistake)
  shortLinks: (org: Id): Promise<ShortLink[]> => call('GET', `/orgs/${org}/links`), // Vice+
  addShortLink: (org: Id, link: { slug: string; kind: ShortLink['kind']; eventId?: Id }): Promise<ShortLink[]> => call('POST', `/orgs/${org}/links`, link), // conflict 'taken' / 'limit'
  dropShortLink: (slug: string): Promise<void> => call('DELETE', `/links/${slug}`), // the club's Vice+, or the admin revoking it

};
