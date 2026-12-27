// Anonymous usage counters (server logic/stats.py, which keeps the same names): today's totals of each key, no person
// in them. Batched here, sent at most every 60 s and when the page hides; a failure is dropped. Never awaited: a tap
// costs one Map write.
import { inTelegram, on, onAndroid, onIos, tg } from './tg';
import { USEFUL } from './play';
import { watchLaunchLayout } from './launchLayout';
import type { Kind as HeroKind } from './hero'; // the Afisha hero's cards by kind (server stats.HERO)

export type Screen = 'tab.afisha' | 'tab.forum' | 'tab.club' | 'tab.profile'
  | 'sheet.event' | 'sheet.club' | 'sheet.ticket' | 'sheet.person' | 'sheet.friends' | 'sheet.compose' | 'sheet.comments'
  | 'sheet.map' | 'sheet.week' | 'sheet.awards' | 'sheet.studio' | 'sheet.news' | 'sheet.feed' | 'sheet.assistant'
  | 'sheet.scanner' | 'sheet.doorpeople' | 'sheet.attendees' | 'sheet.manage' | 'sheet.editor' | 'sheet.team' | 'sheet.member' | 'sheet.joininbox'
  | 'sheet.pay' | 'sheet.people' | 'sheet.sponsors' | 'sheet.teams' | 'sheet.games';
// the second line: what shipped since Nov 20, each counted where it's used; the third: features that had no key before Dec 2;
// the fourth: Profile's judgement calls (Dec 10), so the next cut is by numbers
type Action = 'do.signup' | 'do.follow' | 'do.forum' | 'do.casting' | 'do.qr' | 'do.donate'
  | 'do.coming' | 'do.heart' | 'do.comment' | 'do.research' | 'do.pymk' | 'do.pymkon' | 'do.share' | 'do.filter' | 'do.past'
  | 'do.calendar' | 'do.photo' | 'do.helpus' | 'do.anon' | 'do.chatlink' | 'do.kri'
  | 'do.spy' | 'do.library' | 'do.subjects' | 'do.reviews' | 'do.santa' | 'do.stories' | 'do.tournament' | 'do.crew' | 'do.cv' | 'do.rooms' | 'do.friend'
  | 'do.cvpeople' | 'do.invite' | 'do.term' | 'do.anthem'
  | 'do.recap' | 'do.recapend' | 'do.recapshare';
// the appeals composer's funnel (server stats.APPEALS): counts only, never a word
type Appeal = 'apl.open' | 'apl.typed' | 'apl.ai' | 'apl.sent' | 'apl.drop' | 'apl.del';
// the Google Play sheet (PlaySheet, asked for: the floating button, the bot's link): shown, tapped, closed without the
// tap; the Google Play row (Settings > About): drawn, tapped; the Afisha's banner (PlayBanner): shown, tapped, closed
// (server stats.ANDROID_APP)
type Android = 'andr.sheet' | 'andr.go' | 'andr.later' | 'andr.row' | 'andr.rowgo' | 'andr.ban' | 'andr.bango' | 'andr.banx';
type Source = 'from.none' | 'from.share' | 'from.event' | 'from.club' | 'from.friend' | 'from.qr' | 'from.other' | 'from.pick' | 'from.newcomer';
// the key flows' steps (a flow may start at a sheet's own count), then what ends one short (server stats.FUNNELS): counts only
type Funnel = 'signup.can' | 'signup.tap' | 'signup.done' | 'signup.fail'
  | 'paid.file' | 'paid.sent' | 'paid.fail' | 'paid.bot'
  | 'post.open' | 'post.typed' | 'post.sent' | 'post.fail' | 'post.drop'
  | 'edit.open' | 'edit.saved' | 'edit.fail'
  | 'join.tap' | 'join.sent' | 'join.fail'
  | 'guest.useful' | 'verify.show' | 'verify.id_show' | 'verify.id_invalid' | 'intent.want' | 'intent.complete'
  | 'mc.signin.show' | 'mc.signin.tap'
  | 'streak.t0' | 'streak.t1' | 'streak.t2' | 'streak.t3' | 'streak.t4' | 'streak.tap';
// a frozen scroll found and let go (lib/unstick.ts; server stats.LOCKS): a dead swipe, one within a minute of coming back
// to the app, a window left panned, a closed layer still over the page
type Lock = 'lock.swipe' | 'lock.back' | 'lock.page' | 'lock.overlay';
// a JS error's class (by its constructor, a chunk that didn't load, or a fetch with no answer: a TypeError too, not a
// bug), never its message (server stats.JS_KINDS)
type JsKind = 'type' | 'ref' | 'range' | 'syntax' | 'chunk' | 'fetch' | 'other';
// a TypeError's shape, read from its message here and never sent (server stats.JS_SHAPES): thrown outside our bundle,
// a call of a non-function, a spread of a non-list, a read off undefined/null; Afisha's steady one had no clue (Dec 5)
type JsShape = 'ext' | 'notfn' | 'iter' | 'undef' | 'other';
// an 'other' error's class (server stats.JS_OTHER): a DOMException (abort, not allowed, another), another Error, or a
// thrown value that is no Error (no stack to place it)
type JsOther = 'abort' | 'notallowed' | 'dom' | 'error' | 'value';
// a failed API call: no answer, a 5xx, or the server's error code (server stats.API_KINDS; api/types.ts ApiError); two
// of forbidden's reasons are no failure, so they count apart: the policy's consent asked, Telegram's sign-in data expired
// A fetch interrupted by backgrounding counts as away, separately from a visible network failure.
export type ApiKind = 'network' | 'away' | 'server' | 'unauthorized' | 'need_student' | 'forbidden' | 'not_found' | 'full' | 'closed' | 'conflict'
  | 'guest_list' | 'rate_limited' | 'bad_input' | 'unavailable' | 'consent' | 'expired';
type Platform = 'ios' | 'android' | 'desktop' | 'web_ios_safari' | 'web_ios_standalone' | 'web_other';
type Bucket = 0 | 1 | 2 | 3 | 4 | 5;
type Long = Bucket | 6;
// the phone's layout numbers, once a launch (server stats.LAY_*): by platform and Telegram's major version, each value by its bucket only
export type LayMetric = 'safe_b' | 'safe_t' | 'content_b' | 'content_t' | 'env_b' | 'stable' | 'gap' | 'scr' | 'vv' | 'app_b' | 'scr_r' | 'vv_r' | 'app_b_r';
type Lay = `lay.${Platform}.${string}.${LayMetric}.${number}` | `lay.${Platform}.${string}.${'full' | 'bt'}.${0 | 1}`
  | `lay.web_ios_standalone.x.shift.${0 | 1}`;
// answers sent from a post opened by its row's "Reply" button or its empty field (server stats.FORUM_ROADS)
export type ForumRoad = 'button' | 'field';
type Key = Screen | Action | `forum.${ForumRoad}` | Lock | Appeal | Android | Source | Funnel | `hero.${'show' | 'tap'}.${HeroKind}` | `err.${Screen}` | `uniq.${Screen | Action}` | `sess.${Long}` | `time.${Long}`
  | `open.${Platform}.${Bucket}` | `js.${Screen}.${JsKind}` | `jst.${Screen}.${JsShape}` | `jso.${Screen}.${JsOther}` | `jsat.${string}` | `api.${Screen}.${ApiKind}` | `tti.${Screen}.${Platform | 'web'}.${Bucket}` | Lay
  | `reach.${'tg' | 'web'}.${'ask' | 'ok'}.${'signup' | 'friend' | 'join' | 'post' | 'comment'}` // the notifications ask (going askDm)
  | `call.${string}.${ApiKind}`; // which call failed: its method and route, each id as N (api/client.ts routeOf)

// the routes a failed call is counted by, every student's own (server stats.CALLS, the same list): a staff route's
// failure would say who, and a path with a token never leaves the phone
export const CALLS = new Set(['GET /me', 'GET /events', 'GET /events/past', 'GET /events/N', 'POST /events/N/registration', 'GET /orgs', 'GET /orgs/N',
  'GET /orgs/N/events', 'GET /orgs/N/members', 'GET /orgs/N/team',
  'POST /orgs/N/join-requests', 'GET /me/schedule', 'GET /posts', 'GET /castings', 'GET /users/N', 'GET /friends',
  'GET /gallery', 'GET /credits', 'GET /chats', 'GET /donate', 'GET /sponsors', 'GET /library', 'GET /appeals', 'GET /ask',
  // polled or read at launch on every tab (games, medals, streaks, research): api.tab.*.not_found had no route (Dec 3-4)
  'GET /chess', 'GET /chess/challenges', 'GET /chess/games/N', 'GET /rooms/N', 'GET /awards/ranking', 'GET /streaks/board', 'GET /research']);

const EVERY = 60_000, GAP = 30_000; // GAP: hidden this long, the next showing is a new session
const OPEN_EDGES = [1000, 2000, 3000, 5000, 8000];
const TTI_EDGES = [100, 250, 500, 1000, 2000]; // a tab's or a sheet's tap to its first frame (server stats.TTI)
const min = 60_000;
const SESS_EDGES = [min / 2, min, 3 * min, 5 * min, 10 * min, 20 * min];
const DAY_EDGES = [min, 5 * min, 10 * min, 20 * min, 40 * min, 60 * min];
const bag = new Map<Key, number>();
let timer: ReturnType<typeof setTimeout> | undefined;

/** told once, when this launch first does something useful (lib/play.ts USEFUL): the Google Play banner's moment */
export const acted: { fn: (() => void) | null; /** a guest's first look at an event, a club, the map or a person */ guest?: (() => void) | null } = { fn: null };
const LOOKED: ReadonlySet<string> = new Set(['sheet.event', 'sheet.club', 'sheet.map', 'sheet.person']);
/** The signed-out entrance's two steps (server stats.ENTRY): no session yet, so by the open route, as android.html. */
export const entry = (step: 'entry.show' | 'entry.collected'): void => { try { navigator.sendBeacon('/api/stats/andr?k=' + step); } catch { /* blocked: one count less */ } };
/** nothing is counted while on, errors included: the psychologist's sheet (Psych.svelte; the privacy policy, section 18) */
export const quiet = { on: false };
export function count(key: Key): void {
  if (quiet.on) return;
  if (acted.fn && USEFUL.has(key)) { acted.fn(); acted.fn = null; }
  if (acted.guest && LOOKED.has(key)) { const first = acted.guest; acted.guest = null; first(); }
  bag.set(key, (bag.get(key) ?? 0) + 1);
  timer ??= setTimeout(flush, EVERY);
}

// What stays on this device only and is never sent as it is: today's visible time, the open session, today's uniq flags.
// A blocked or empty storage only costs these numbers.
type Kept = { d: number; ms: number; v: number; at: number; u: string[] };
const KEY = 'kb-stats';
const today = () => Math.floor((Date.now() / 1000 + 5 * 3600) / 86400); // Almaty's calendar
let kept: Kept = { d: today(), ms: 0, v: 0, at: 0, u: [] };
let canKeep = false;
try { const j = JSON.parse(localStorage.getItem(KEY) || 'null'); if (j && typeof j.d === 'number' && Array.isArray(j.u)) kept = j; } catch { /* blocked or corrupted */ }
function save(): void {
  try { localStorage.setItem(KEY, JSON.stringify(kept)); canKeep = true; } catch { canKeep = false; }
}

/** A new calendar day: one key with yesterday's (or the last used day's) visible time, and the flags start over. */
function roll(): void {
  const d = today();
  if (d === kept.d) return;
  if (kept.ms > 0) count(`time.${bucketOf(kept.ms, DAY_EDGES) as Long}`);
  kept = { ...kept, d, ms: 0, u: [] };
}

export function flush(): void {
  clearTimeout(timer);
  timer = undefined;
  roll();
  if (bag.size) { // outside Telegram, the web session's cookie (signed out: the call fails, the batch is dropped)
    // ponytail: uniq.* is per device, not per person (two phones count twice): the share of people it gives is close, not
    // exact; per person would need an id next to the numbers, which this feature must never have
    const fresh: string[] = canKeep ? [...bag.keys()].filter((k) => /^(tab|sheet|do)\./.test(k) && !kept.u.includes(k)) : [];
    for (const k of fresh) { kept.u.push(k); bag.set(`uniq.${k}` as Key, 1); }
    // marked before the answer (a page closing may never hear it); unmarked when the server says no (signed out: 401), so
    // a later batch counts them. No answer at all stays marked: the server may have counted it. A new day's flags stay.
    const d = kept.d;
    // keepalive, not sendBeacon: a beacon can't carry the Authorization header
    void fetch('/api/stats', { method: 'POST', keepalive: true, headers: { ...(tg.initData ? { Authorization: `tma ${tg.initData}` } : { 'X-KBTU': '1' }), 'Content-Type': 'application/json' }, body: JSON.stringify(Object.fromEntries(bag)) })
      .then((r) => { if (!r.ok && fresh.length && kept.d === d) { kept.u = kept.u.filter((k) => !fresh.includes(k)); save(); } }, () => {});
  }
  bag.clear();
  save();
}

/** The class of the launch's startapp parameter, for where people come from; its value never leaves this function. */
export function launchedFrom(p: string): Source {
  if (!p) return 'from.none';
  if (p === 'newcomer_day2') return 'from.newcomer';
  if (/^(ev|fp|aw)_.*_[A-Z2-7]{10}$/.test(p)) return 'from.share'; // a student's shared card (its sharer's code), not the bot's links
  if (/^(ev|ph|cm|tk|mg|tc)_/.test(p)) return 'from.event';
  if (/^(cl|cj|rc|iv|join|st|sn|tm|jr|ce|memo)_/.test(p)) return 'from.club';
  if (/^(fr|r|u)_/.test(p)) return 'from.friend';
  if (/^(ci|hq|bq|sh)_/.test(p)) return 'from.qr';
  if (/^fh_\d+_a$/.test(p)) return 'from.pick'; // a smart Forum notice
  return 'from.other';
}

/** The histogram's bucket: under 1, 2, 3, 5, 8 seconds, or more (logic/stats.py BUCKETS). */
export function bucketOf(ms: number, edges = OPEN_EDGES): number {
  const i = edges.findIndex((edge) => ms < edge);
  return i < 0 ? edges.length : i;
}

let hid = document.hidden; // opened in the background: its time says nothing about loading
// outside Telegram, where the page runs: an iPhone's Safari tab, its home-screen app (navigator.standalone), or anything
// else (Android, a computer, the iPhone app's own web view, which has window.kbNative)
export const platform: Platform = inTelegram ? (onIos ? 'ios' : onAndroid ? 'android' : 'desktop')
  : onIos && !window.kbNative ? ((navigator as { standalone?: boolean }).standalone ? 'web_ios_standalone' : 'web_ios_safari') : 'web_other';

/** Called before splash handoff, after the app's first paint. Only a boolean goes into the existing daily totals. */
export function checkLaunchLayout(): void {
  if (platform === 'web_ios_standalone') watchLaunchLayout((shifted) => count(`lay.web_ios_standalone.x.shift.${shifted ? 1 : 0}`));
}

// The window's numbers for layoutStats.ts, [screen.height - innerHeight, innerHeight - visualViewport.height, innerHeight
// - #app's bottom]: the first two as this script starts (no layout read), the third at the first useful frame; then all
// three a frame after the window's first resize (iOS may open the home-screen app at one height and fix it later)
const g = globalThis; // read as the module loads: a test's runtime has no window
const win = (): number[] => [g.screen?.height - g.innerHeight, g.innerHeight - (g.visualViewport?.height ?? NaN)];
const appGap = () => innerHeight - (document.getElementById('app')?.getBoundingClientRect().bottom ?? NaN);
export const wins = [win()];
addEventListener('resize', () => requestAnimationFrame(() => {
  wins[1] = [...win(), appGap()];
  if (wins[0].length > 2) void import('./layoutStats').then((m) => m.resized()).catch(() => {}); // else measure() counts it
}), { once: true });
// #app's bottom at the first useful frame, or when the page is next on the screen (a hidden one lays out nothing worth reading)
function launchGap(): void {
  if (document.hidden) document.addEventListener('visibilitychange', launchGap, { once: true });
  else wins[0][2] = appGap();
}

/** The first useful frame is on the screen: the app's open time, counted from navigation start. Then, as a chunk of
 *  its own (out of the start's budget), the launch's layout numbers once Telegram's insets have come in. */
export function painted(): void {
  if (!hid) count(`open.${platform}.${bucketOf(performance.now()) as Bucket}`);
  launchGap();
  setTimeout(() => { void import('./layoutStats').then((m) => m.measure()).catch(() => {}); }, 2000);
}

/** A tab or sheet asked for at `since` (performance.now()) is on the screen: counted at the frame after it drew. A page
 *  hidden meanwhile says nothing (frames stop while hidden). */
export function timed(screen: Screen, since: number): void {
  if (document.hidden) return;
  requestAnimationFrame(() => requestAnimationFrame(() => {
    // outside Telegram one 'web': a screen's day on a platform of a few people would say what one of them did
    if (!document.hidden) count(`tti.${screen}.${inTelegram ? platform : 'web'}.${bucketOf(performance.now() - since, TTI_EDGES) as Bucket}`);
  }));
}

/** An uncaught error or rejection on `screen`: its class only; the message is looked at here and never sent. */
export function crashed(screen: Screen, e: unknown): void {
  if (e && typeof e === 'object' && 'code' in e && 'data' in e) return; // an ApiErr: already counted as a failed call
  const text = e instanceof Error ? e.message : String(e);
  // the browser's notice that some resize callbacks wait for the next frame: nothing broke (a flight between screens had one per open)
  if (/^ResizeObserver loop/.test(text)) return;
  const kind = /dynamically imported module|module script failed|Unable to preload/i.test(text) ? 'chunk'
    : /^(Failed to fetch|Load failed|NetworkError|The network connection was lost|The Internet connection appears)/.test(text) ? 'fetch'
    : JS[(e as Error)?.name] ?? 'other';
  count(`js.${screen}.${kind}`);
  if (kind === 'type') count(`jst.${screen}.${shapeOf(e as Error, text)}`);
  if (kind === 'other') count(`jso.${screen}.${otherOf(e)}`);
  const at = kind !== 'chunk' && kind !== 'fetch' && (e as Error)?.stack?.match(AT);
  if (at) count(`jsat.${at[1]}.${at[2]}.${at[3]}`);
}
// where it was thrown, the top frame in our bundle: the chunk's hashed file name, line and column (server stats.JSAT),
// a code location and no person; the sweep reads that column in the live build's file (or a rebuild of its commit)
const AT = /\/assets\/([\w-]{1,60})\.js:(\d{1,5}):(\d{1,7})\b/;
const otherOf = (e: unknown): JsOther => e instanceof DOMException ? (e.name === 'AbortError' ? 'abort' : e.name === 'NotAllowedError' ? 'notallowed' : 'dom')
  : e instanceof Error ? 'error' : 'value';
const shapeOf = (e: Error, text: string): JsShape => !e.stack?.includes(location.origin) ? 'ext' : /is not a function/.test(text) ? 'notfn'
  : /iterable|spread/i.test(text) ? 'iter' : /undefined|null/.test(text) ? 'undef' : 'other';
const JS: Record<string, JsKind> = { TypeError: 'type', ReferenceError: 'ref', RangeError: 'range', SyntaxError: 'syntax' };

let shownAt = 0; // 0: not on the screen now

/** Back on the screen (or the app opened): hidden long enough, the last session ends here, also one a closed app left behind. */
function shown(): void {
  if (shownAt) return;
  roll();
  if (kept.at && Date.now() - kept.at >= GAP) {
    if (kept.v > 0) count(`sess.${bucketOf(kept.v, SESS_EDGES) as Long}`);
    kept.v = 0;
  }
  kept.at = 0;
  shownAt = Date.now();
}

function away(): void {
  if (shownAt) {
    const now = Date.now(), ms = Math.max(0, now - shownAt), midnight = (today() * 86400 - 5 * 3600) * 1000;
    const before = Math.min(ms, Math.max(0, midnight - shownAt)); // the part of the visit before today's midnight belongs to the old day
    shownAt = 0;
    kept.ms += before;
    roll();
    kept.ms += ms - before; kept.v += ms; kept.at = now;
  }
  flush();
}

save();
roll();
if (!document.hidden) shown();
document.addEventListener('visibilitychange', () => { if (document.hidden) { hid = true; away(); } else shown(); });
addEventListener('pagehide', away);
on('deactivated', away);
on('activated', shown);
