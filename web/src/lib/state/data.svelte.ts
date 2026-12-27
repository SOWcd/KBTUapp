// Shared data the screens read, kept in one place per entity so a change shows everywhere at once
// (one home per thing). Actions update optimistically and roll back if the server says no.
import { api, ApiErr, type ResearchSurvey, type ResearchRequest, type Support, type Sponsor, type AlbumPhoto, type GalleryAlbum, type GalleryPage, type AdminStats, type Inbox, type ClassItem, type EventCard, type Chats, type Credits, type EventFull, type Friends, type Id, type Org, type PersonCard, type Post, type RegistryOrg, type ChatTree, type StaffMute, type TeamMember, type VolLedger, type Appeal, type HelpQueue } from '../api';
import type { StreakBoard } from '../api';
import type { DonationReview, MyRegistration, SantaChats, ScreenSession, TeamSetup, LibState } from '../api';
import { joinClasses } from '../classes';
import { teamError } from '../teams';
import { t, type Key } from '../i18n/index.svelte';
import { atRest, lean } from '../lean';
import { say } from './ui.svelte';
import { areaOn, session } from './session.svelte';
import { sheets } from './sheets';
import { haptic, tg } from '../tg';
import { burst } from '../../ui/burst';
import { untrack } from 'svelte';
import { SvelteMap, SvelteSet } from 'svelte/reactivity';
import { nowTs } from '../time';
import { endOf } from '../eventTime';
import { clearCache } from './cache';
import { accountRequest, recovery } from './recovery';
import { castingOn } from '../posts';
import { failKey, kindOf, unreachable } from '../api/errors';
import { researchActions } from './research';
import { skipped, SKIP_KEY } from './skips';

export const data = $state({
  mc: null as import('../api').McState | null,
  mcApps: null as import('../api').McApplicant[] | null,
  mcFailed: false,
  support: null as Support | null,
  sponsors: null as Sponsor[] | null,
  donations: null as DonationReview[] | null,
  events: [] as EventCard[],
  // events opened outside the afisha (a club's page, a link: an initiative's are only there, server seats.on_afisha),
  // kept for the session so their buttons work; only confirmed tickets go in the door copy
  opened: [] as EventCard[],
  eventsReady: false,
  eventsLive: false, // the server's own list came this launch: the kept tickets (keep.svelte.ts) are replaced only by it
  past: [] as EventCard[], // Afisha's "Past": every Afisha event of the last month, mine marked by `my`, newest first (with the Afisha)
  myPast: null as EventCard[] | null, // my recent check-ins, including events outside the Afisha
  cachedRatings: [] as RatingCard[], // launch prompts until the attended list lands
  research: null as ResearchSurvey[] | null,
  researchFailed: false,
  researchRequests: null as ResearchRequest[] | null, // staff only, memory only
  researchRequestsFailed: false,
  credits: null as Credits | null, // the people of the app (server credits.py): with the app, so its row and screen never wait
  chats: null as Chats | null, // KBTU's chats for Clubs: loaded with the Afisha, so the row is there before the page opens (B5)
  gallery: [] as AlbumPhoto[], // the Afisha's Gallery, newest first: the student's first page, with the app (loadGallery)
  galleryAlbums: [] as GalleryAlbum[], // the events' albums on its strip, the newest first (with the first page)
  galleryPost: undefined as NonNullable<GalleryPage['post']> | null | undefined, // undefined: checking; null: cannot post
  galleryState: 'new' as 'new' | 'ready' | 'failed', // the Gallery's first page: not here yet, here, or the load failed with nothing to show
  galleryPosted: 0, // my posts started (postGallery): the Gallery scrolls to where they land
  orgs: [] as Org[],
  small: [] as Org[], // under the registry's size bar: search alone finds them
  schedule: [] as ClassItem[],
  scheduleReady: false,
  posts: [] as Post[],
  postsReady: false,
  postsFailed: false, // the last read of the posts failed (News shows a retry instead of "all quiet")
  castings: [] as Post[], // the Clubs tab's "recruiting" strip, read once with the Afisha (currentCastings)
  friends: null as Friends | null, // Profile → Friends: loaded as soon as I'm known to be a student, so the page opens full
  board: null as StreakBoard | null, // the app-wide streak board: read when my streak card is drawn, so its sheet opens full
  myCard: null as PersonCard | null, // my own card (numbers, awards, showcase): Profile's hero and the Awards page, the same way
  news: null as { casts: Post[]; posts: Post[] } | null, // tab 2 → News for club members: broadcasts, then my clubs' posts
  studio: {} as Record<number, EventCard[]>,  // tab 2 → Studio: each of my clubs' events (the one in view comes with the app)
  team: {} as Record<number, TeamMember[]>,   // tab 2 → Team: each of my clubs' people
  meetups: null as ScreenSession[] | null,
  meetupSetup: {} as Record<number, TeamSetup>,
  appeals: null as Appeal[] | null,           // my old appeals to the Student Government: with the app, never kept on the phone
  asks: null as Appeal[] | null,              // my questions to the help desk (ASK on): with the app, never kept on the phone
  helpq: null as HelpQueue | null,              // the help desk's queue (its granted people): with the app, never kept on the phone
  library: null as LibState | null,           // library seats (LIBRARY on for me): with the app, never kept on the phone
  vol: null as VolLedger | null,              // a club's volunteers ledger (its President and whom she grants): with the app, never kept on the phone (contacts)
  registry: null as RegistryOrg[] | null,
  chatTrees: null as ChatTree[] | null,       // DMP's tree of every club's groups (counts only): with the registry
  inbox: null as Inbox | null,                // the staff's Admin → Inbox: loaded with the app, again each time Admin opens
  adminStats: null as AdminStats | null,      // the admins' Admin → stats card: with the inbox (moderators never see it)
  staffMutes: null as StaffMute[] | null,     // Admin → My notifications: with the inbox's first load, again as the page opens
  staffMutesFailed: false,
  santaChat: {} as Record<number, SantaChats>, // Secret Santa's chat by game: read as its page or a thread opens, never kept on the phone
  error: false,
  // no network, or the events' request never reached the server: the kept tickets show, with the offline note. The
  // phone's own word first, so a launch without network draws them in its first frame (nothing jumps in after)
  offline: typeof navigator !== 'undefined' && navigator.onLine === false,
  rev: 0,                  // bumps after a Studio change, so the Studio lists reload
  kept: 0,                 // bumps after a change inside a list (a tap), so the phone's copy is saved again (App)
});

export const { resetResearch, loadResearch, answerResearch, researchDecision, loadResearchRequests } = researchActions(data);

/** A load that a quiet refresh (join: the app's start, a page coming into view) shares with the one already on its way:
 *  at a launch several asked at once and the same read went several times. A refresh after a write never joins: it must
 *  see the write. latest(): this load is still the newest one. */
export function joinable(run: (latest: () => boolean) => Promise<void>): (join?: boolean) => Promise<void> {
  let flight: Promise<void> | null = null;
  return (join = false) => {
    if (join && flight) return flight;
    const p: Promise<void> = run(() => flight === p);
    flight = p;
    void p.finally(() => { if (flight === p) flight = null; });
    return p;
  };
}

/** News for a club member (broadcasts, my clubs' and followed clubs' posts), in the background like friends; their photos
 * are fetched ahead. Called again after a post is published, edited or pinned. */
export const loadNews = joinable(async (latest) => {
  const me = session.me;
  if (!me?.student) { data.news = null; return; }
  let remaining = 6;
  // Each side keeps its last copy on failure without discarding the other's successful response.
  const put = (key: 'casts' | 'posts', posts: Post[]) => {
    if (!latest() || !session.me?.student || session.me.id !== me.id) return;
    if (key === 'casts' && !session.me.memberships.length) posts = [];
    // the same answer again (every return to the Afisha asks) rewrites nothing: its rows were built anew mid-switch
    if (data.news && JSON.stringify(data.news[key]) === JSON.stringify(posts)) return;
    data.news = { casts: [], posts: [], ...data.news, [key]: posts };
    const first = posts.slice(0, remaining);
    remaining -= first.length;
    if (first.length) warm(first.map((p) => p.photo?.url));
  };
  await Promise.allSettled([
    (me.memberships.length ? api.posts('clubs') : Promise.resolve([])).then((posts) => put('casts', posts)),
    api.posts('subs').then((posts) => put('posts', posts)),
  ]);
});

/** A read into the store, in the background; a failure keeps the last copy (offline). true when it landed. */
export const quiet = (read: () => Promise<void>): Promise<boolean> => read().then(() => true, () => false);

/** Pictures of pages not opened yet, into the browser's cache: never beside the first screen's own requests (the news'
 *  full-size photos came down before it was drawn) nor in the middle of a scroll, and not at all on a
 *  lean phone, where a page loads its own. */
const WARM_FROM = 5000; // ms since the launch
export function warm(...lists: (string | null | undefined)[][]): void {
  const urls = lists.flat().filter((u) => !!u) as string[];
  if (!urls.length || lean()) return;
  const fetchAll = () => { for (const u of urls) { const img = new Image(); img.decoding = 'async'; img.fetchPriority = 'low'; img.src = u; } };
  setTimeout(() => atRest(fetchAll), Math.max(300, WARM_FROM - performance.now()));
}

/** After a Studio change: the public lists and the Studio reload (one home per thing). */
export function studioChanged(): void { data.rev++; void loadAfisha(); }

/** One live phrase in the current language: variants are separated by '|'. */
export function phrase(key: Key, vars?: Record<string, string | number>): string {
  const all = t(key, vars).split('|');
  return all[Math.floor(Math.random() * all.length)];
}

let taps = 0; // a write while the lists reload: the older answer must not undo it on screen (bumped when it starts and when it ends)
/** A tap is changing the lists: an older read on its way is not to undo it. */
export const listTap = (): void => { taps++; };
let ratingTaps = 0;
let myPastFlight: Promise<boolean> | undefined;
let pastLive = false;
type RatingPatch = Partial<Pick<MyRegistration, 'rating' | 'ratingDismissed'>>;
const ratings = new Map<Id, { at: number; patch: RatingPatch }>();
// A rating changes only its own fields, never the registrations or the membership of an incoming list.
function rated(events: EventCard[], at: number): EventCard[] {
  if (at === ratingTaps) return events;
  for (const e of events) {
    const write = ratings.get(e.id);
    if (e.my && write && write.at > at) Object.assign(e.my, write.patch);
  }
  return events;
}
let myPastSeq = 0;
/** Runs a write on a list's item; a list asked before it started or finished is older than it. */
export async function writing(f: () => Promise<void>): Promise<void> { taps++; try { await f(); } finally { taps++; } }

export function loadMyPast(account?: Promise<unknown>): Promise<boolean> {
  const seq = ++myPastSeq, ratedAt = ratingTaps;
  return myPastFlight = (async () => {
    try {
      const [past] = await Promise.all([api.attendedEvents(), account]);
      if (seq !== myPastSeq) return false;
      data.myPast = rated(past, ratedAt);
      return true;
    } catch { if (seq === myPastSeq) myPastFlight = undefined; return false; } // a waiting tap reports the failure; the next can retry
  })();
}

// past a deploy's restart, which reads wait out for ~8 s (api/client RESTART)
export const HELD_AFTER = 10_000;
let afishaTurn = 0;
/** The Afisha's events alone (wire.ts: one of them changed). */
export function loadEvents(): Promise<void> {
  const at = taps, ratedAt = ratingTaps;
  return api.events().then((events) => {
    if (at === taps) {
      events = events.map((e) => {
        const pending = goingPending.has(e.id) && eventById(e.id);
        return pending ? { ...e, my: pending.my, taken: pending.taken } : e;
      });
      if (data.opened.length) {
        const listed = new Set(events.map((e) => e.id));
        data.opened = data.opened.filter((e) => !listed.has(e.id)); // the fresh list now owns these registrations
      }
      data.events = rated(events, ratedAt); data.eventsLive = true;
    }
    data.error = false; data.offline = false; retryRegistrationReads();
  });
}
export async function loadAfisha(account?: Promise<unknown>): Promise<void> {
  loadChats(false, account);
  void loadMyPast(account);
  const at = taps, ratedAt = ratingTaps;
  pastLive = false;
  // wifi that holds the request (no answer, no failure) for up to the call's 100 s: the kept tickets after HELD_AFTER
  // all the same, gone again as the list lands
  // (only the newest load's: an older one still held must not mark a list that just landed as offline)
  const turn = ++afishaTurn, held = setTimeout(() => { if (turn === afishaTurn) data.offline = true; }, HELD_AFTER);
  await Promise.allSettled([
    loadEvents().finally(() => clearTimeout(held)).then(undefined,
      (e) => { data.error = true; data.offline = unreachable(e); })
      .finally(() => { data.eventsReady = true; }),
    api.orgs().then((orgs) => {
      if (at === taps) { data.orgs = orgs.filter((o) => !o.small); data.small = orgs.filter((o) => o.small); }
    }),
    loadSchedule(), loadPublicPosts(), loadCastings(),
    api.pastEvents().then((past) => { if (turn === afishaTurn) { data.past = rated(past, ratedAt); pastLive = true; } }),
  ]);
}

let scheduleLoad: Promise<void> | null = null, scheduleDeleting = false;
export function loadSchedule(join = false): Promise<void> {
  if (scheduleDeleting || !areaOn('timetable')) return Promise.resolve();
  if (join && scheduleLoad) return scheduleLoad;
  const read = api.schedule().then((items) => {
    if (scheduleLoad === read) { data.schedule = joinClasses(items); data.scheduleReady = true; }
  }).catch(() => {}).finally(() => { if (scheduleLoad === read) scheduleLoad = null; });
  return (scheduleLoad = read);
}

let postsSeq = 0;
export async function loadPublicPosts(): Promise<void> {
  const n = ++postsSeq;
  try {
    const posts = await api.posts('all');
    if (n !== postsSeq) return;
    data.posts = posts; data.postsFailed = false;
    warm(posts.slice(0, 4).map((p) => p.photo?.url));
  } catch { if (n === postsSeq) data.postsFailed = true; /* the last copy stays */ }
  finally { data.postsReady = true; }
}

/** Castings not over yet, soonest first (the server's order; the phone's clock drops what ended since). */
export const currentCastings = (now = nowTs()): Post[] => data.castings.filter((p) => p.casting && castingOn(p.casting, now));
// a read in flight when a casting is called off (castingsSeq bumped) is dropped: it would put the casting back in the strip
let castingsSeq = 0;
export const loadCastings = () => {
  const n = ++castingsSeq;
  return quiet(async () => { const got = await api.castings(); if (n === castingsSeq) data.castings = got; });
};

/** The club calls a casting off, after a question: marked at once, back if the server says no; the post stays. */
export async function cancelCasting(p: Post): Promise<void> {
  const c = p.casting;
  if (!c || !(await sheets.ask({ title: t('casting.cancelAsk'), text: t('casting.cancelText'), ok: t('casting.cancel'), cancel: t('casting.keep'), danger: true }))) return;
  const strip = data.castings;
  c.cancelled = true; castingsSeq++; data.castings = strip.filter((x) => x.id !== p.id);
  haptic.warn();
  try {
    Object.assign(p, await api.cancelCasting(p.id)); // now it can also be deleted
    say(t('casting.cancelSay'), 'waving_hand_3d_default');
    void loadNews(); void loadPublicPosts(); // the other lists hold their own copies
  } catch { c.cancelled = false; data.castings = strip; haptic.error(); say(t('common.error'), 'warning_3d'); }
}

// whose chats we hold or have on the way. A guest becoming a student gets the student directory.
let chatsFor: string | null | undefined;
let chatsFlight: Promise<Chats | null> | undefined;
const chatsViewer = () => {
  const me = session.me;
  return me ? JSON.stringify([me.id, me.role, me.student && !me.student.manual ? [me.student.school, me.student.course] : null]) : null;
};
export function loadChats(join = false, account?: Promise<unknown>): Promise<Chats | null> {
  if (session.banned || session.revoked) return Promise.resolve(null);
  const viewer = chatsViewer();
  if (join && chatsFor === undefined && chatsFlight) return chatsFlight; // the launch awaits its viewer
  if (join && chatsFor === viewer) return chatsFlight ?? Promise.resolve(data.chats);
  if (chatsFor !== viewer) data.chats = null;
  chatsFor = account ? undefined : viewer;
  const request = accountRequest();
  const early = tg.initData && account ? api.chats().catch(() => null) : undefined;
  const read: Promise<Chats | null> = Promise.resolve(account).then(async () => {
    if (read !== chatsFlight) return null;
    if (request.aborted) throw new Error('cancelled');
    const owner = chatsViewer();
    if (early && (!session.boardKnown || tg.user?.id !== session.me?.tg.id || viewer !== null && viewer !== owner)) throw new Error('cancelled');
    chatsFor = owner;
    const c = await (early ?? api.chats());
    if (read !== chatsFlight) return null;
    if (!c || request.aborted || session.banned || session.revoked || owner !== chatsViewer()) throw new Error('cancelled');
    const st = session.me?.student;
    if (early && (JSON.stringify(c.student ? [c.student.school, c.student.course] : null) !== JSON.stringify(st && !st.manual ? [st.school, st.course] : null)
      || c.pending && !['admin', 'moderator'].includes(session.me?.role ?? ''))) throw new Error('cancelled');
    return data.chats = c;
  }).catch(() => { if (read === chatsFlight) chatsFor = undefined; return null; })
    .finally(() => { if (read === chatsFlight) chatsFlight = undefined; });
  return chatsFlight = read;
}

/** An event the app holds: the Afisha's, else a club's in Studio (drafts, team-only ones) */
export function eventById(id: Id): EventCard | undefined {
  return data.events.find((e) => e.id === id) ?? Object.values(data.studio).flat().find((e) => e.id === id)
    ?? data.opened.find((e) => e.id === id) ?? data.past.find((e) => e.id === id);
}
// what a held card says of its event, brought up to its details just read (they carry private fields too, which never go
// onto a card: it is kept on the phone)
const SAID = ['title', 'status', 'startsAt', 'endsAt', 'place', 'placeUrl', 'online', 'onlineUrl', 'cover', 'slides', 'seats', 'taken', 'price',
  'freeLeft', 'regUntil', 'doorAt', 'lateSignup', 'needsPhone', 'form', 'my'] as const;
/** `at`: list and rating writes counted as the details were asked; one made since is newer than they are. */
function keepOpened(d: EventFull, at: number): EventFull {
  const held = [data.events, data.opened, data.past, ...Object.values(data.studio)].flatMap((l) => l.filter((e) => e.id === d.id));
  if (!held.length) data.opened.push(d);
  else if (at === taps + ratingTaps && !goingPending.has(d.id)) for (const card of held) {
    const news = SAID.filter((k) => JSON.stringify(card[k]) !== JSON.stringify(d[k]));
    if (!news.length) continue;
    Object.assign(card, Object.fromEntries(news.map((k) => [k, d[k]])));
    if (news.includes('title')) { // its other languages with it, the title alone: a card holds no description
      card.orig = d.orig?.title === undefined ? undefined : { title: d.orig.title };
      card.i18n = d.i18n && Object.fromEntries(Object.entries(d.i18n).map(([l, x]) => [l, { title: x?.title }]));
    }
    data.kept++;
  }
  return d;
}
/** The app's card, or the server's for one it doesn't hold yet (kept: opened) */
export const cardFor = async (id: Id): Promise<EventCard | undefined> => eventById(id) ?? eventDetails(id).then(() => eventById(id), () => undefined);

let teamChunk: Promise<typeof import('../../screens/sheets/EventTeam.svelte')> | undefined;
export function eventTeamChunk() {
  return teamChunk ??= import('../../screens/sheets/EventTeam.svelte').catch((e) => { teamChunk = undefined; throw e; });
}

function readEvent(id: Id): Promise<EventFull> {
  const detail = api.event(id);
  if (!teamChunk && untrack(() => eventById(id))?.teamMax) void eventTeamChunk().catch(() => {});
  return detail;
}

// An event's details (the text, album, updates), asked for as a finger touches its card (lib/touch.ts: not for a flick
// that only starts on it): the sheet opens a beat later with them on the way or already there. Taken once, so a sheet opened again later asks afresh.
const ahead = new Map<Id, { at: number; taps: number; p: Promise<EventFull> }>();
export function prefetchEvent(id: Id): void {
  const a = ahead.get(id);
  if (a && Date.now() - a.at < 10_000) return;
  for (const [k, x] of ahead) if (Date.now() - x.at >= 10_000) ahead.delete(k); // presses that never opened their sheet
  const p = readEvent(id);
  p.catch(() => ahead.delete(id));
  ahead.set(id, { at: Date.now(), taps: taps + ratingTaps, p });
}
export function eventDetails(id: Id): Promise<EventFull> {
  const a = ahead.get(id);
  ahead.delete(id);
  const { p, taps: at } = a && Date.now() - a.at < 10_000 ? a : { p: readEvent(id), taps: taps + ratingTaps };
  return p.then((d) => keepOpened(d, at));
}

export function put(card: EventCard): void {
  data.kept++; taps++; // a list asked before this card is older than it
  for (const list of [data.events, data.opened]) {
    const i = list.findIndex((e) => e.id === card.id);
    if (i >= 0) list[i] = card;
  }
  // The list refresh and the idle snapshot can both come after the student closes the app.
  const owner = recovery.scope();
  if (owner && !session.me?.demo) void import('../offlineTickets').then((m) => {
    if (recovery.scope() === owner && !session.me?.demo) return m.keepTickets(card, !data.offline);
  }).catch(() => {});
}

export const ratingBusy = new SvelteSet<Id>();

export type RatingCard = Pick<EventCard, 'id' | 'status' | 'title' | 'startsAt' | 'endsAt' | 'i18n' | 'orig'> & {
  my: (Pick<MyRegistration, 'rating' | 'ratingDismissed'> & { checkedInAt: MyRegistration['checkedInAt'] | true }) | null;
};
export function canAskRating(e: RatingCard, now = nowTs()): boolean {
  const end = endOf(e);
  return e.status === 'published' && e.my?.checkedInAt != null && e.my.rating == null && !e.my.ratingDismissed
    && end <= now && now <= end + 7 * 86400;
}

function ratingWritten(id: Id, patch: RatingPatch): void {
  ratings.set(id, { at: ++ratingTaps, patch: { ...ratings.get(id)?.patch, ...patch } }); data.kept++;
  ahead.delete(id);
  for (const list of [data.events, data.past, data.myPast ?? [], data.cachedRatings, data.opened]) {
    const my = list.find((e) => e.id === id)?.my;
    if (my) Object.assign(my, patch);
  }
}

/** One rating write per event at a time: a second tap while one is on its way does nothing. */
async function rating<T>(id: Id, write: () => Promise<T>): Promise<T | undefined> {
  if (ratingBusy.has(id)) return;
  ratingBusy.add(id);
  try { return await write(); } finally { ratingBusy.delete(id); }
}

export const saveEventRating = (id: Id, score: number, comment?: string): Promise<EventFull | undefined> => rating(id, async () => {
  const fresh = await api.rate(id, score, comment);
  ratingWritten(id, { rating: fresh.myRating });
  return fresh;
});

// Keep the last real tap until the attended list can authorize it; zero means dismiss.
export const promptRatings = new SvelteMap<Id, { score: number }>();
async function promptRating(id: Id, score: number): Promise<void> {
  if (ratingBusy.has(id)) return;
  const tap = { score }, owner = session.me?.id, request = accountRequest();
  promptRatings.set(id, tap);
  score ? haptic.select() : haptic.tap();
  try {
    let flight, fresh;
    do { flight = myPastFlight ?? loadMyPast(); fresh = await flight; } while (myPastFlight && flight !== myPastFlight);
    if (promptRatings.get(id) !== tap || request.aborted || owner !== session.me?.id || session.banned || session.revoked) return;
    if (!fresh || !session.boardKnown) throw new Error('unavailable');
    const e = data.myPast?.find((e) => e.id === id), past = data.past.find((e) => e.id === id);
    if (pastLive && e?.my && canAskRating(e) && past?.my && (past.my.rating != null || past.my.ratingDismissed))
      Object.assign(e.my, { rating: past.my.rating, ratingDismissed: past.my.ratingDismissed });
    if (!session.me?.student || !e || !canAskRating(e) || pastLive && past && !canAskRating(past)) return;
    if (!score) await rating(id, async () => { await api.dismissRating(id); ratingWritten(id, { ratingDismissed: true }); });
    else if (await saveEventRating(id, score)) {
      haptic.ok(); burst(); say(t('rate.thanks'), 'sparkles_3d');
    }
  } catch { haptic.error(); say(t('common.error'), 'warning_3d'); }
  finally { if (promptRatings.get(id) === tap) promptRatings.delete(id); }
}
export const rateFromPrompt = (id: Id, score: number): Promise<void> => promptRating(id, score);
export const dismissEventRating = (id: Id): Promise<void> => promptRating(id, 0);

export function errorText(e: unknown): string {
  if (e instanceof ApiErr) {
    const team = teamError(e.code, e.message);  // first: a team's "full" or "closed" is its own (server evteams.py)
    if (e.message === 'team_consent' && e.code === 'forbidden' && session.me?.teams) session.me.teams.consent = false; // the next tap asks
    if (team) return t(team);
    if (e.code === 'closed') return e.message === 'deadline' ? t('event.regClosed') : t('event.closed');
    if (e.code === 'full') return t('event.full');
    if (e.code === 'rate_limited' && e.message === 'unchecked') return t('pay.queue'); // a paid event's receipts wait for the organizer
    if (e.code === 'guest_list') return t('event.guestList'); // tickets only from the organizers' list
    if (e.code === 'forbidden' && e.message === 'team') return t('event.team');
    if (e.code === 'conflict' && e.message === 'answers') return t('qs.changed'); // the questions changed meanwhile (changeGoing reads them anew)
  }
  const key = failKey(kindOf(e));
  return key ? t(key) : t('common.error');
}

/** Events whose Going waits for the server (paid, full, a form): their buttons show a spinner. */
export const goingBusy = new SvelteSet<Id>();
// Includes optimistic free sign-ups: a ticket opened now waits for its code in place.
export const goingPending = new SvelteSet<Id>();

// Wake only reads. A lost reply can follow a committed sign-up or cancellation.
export const registrationRetries = new SvelteMap<Id, () => void>();
export const confirmationPending = (id: Id): boolean => registrationRetries.has(id);
export function retryRegistrationReads(): void { for (const retry of registrationRetries.values()) retry(); }

/** My week deleted (the Week sheet): gone from every screen at once, back if the server says no; the classes I skip
 *  go too once it's done (unseen without the week) */
export async function dropSchedule(): Promise<void> {
  if (scheduleDeleting) return;
  const owner = recovery.scope();
  scheduleDeleting = true;
  scheduleLoad = null;
  const before = data.schedule;
  data.schedule = [];
  try {
    await api.deleteSchedule();
    skipped.clear();
    recovery.clear(owner, SKIP_KEY);
    clearCache(); // else the phone's saved copy of the app's data holds the week for days
    haptic.ok(); say(t('pd.deleted'), 'sparkles_3d');
  } catch {
    // the server's own word, not the week from before: it may have deleted it, or a newer upload may have come
    data.schedule = await api.schedule().then(joinClasses).catch(() => before);
    haptic.error(); say(t('common.error'), 'warning_3d');
  } finally { scheduleDeleting = false; }
}
