// Shared data the screens read, kept in one place per entity so a change shows everywhere at once
// (one home per thing). Actions update optimistically and roll back if the server says no.
import { api, ApiErr, type ResearchSurvey, type ResearchRequest, type Support, type Sponsor, type AlbumPhoto, type GalleryAlbum, type GalleryPage, type AdminStats, type Inbox, type ClassItem, type Membership, type EventCard, type Chats, type Credits, type EventFull, type Friends, type Id, type Org, type PersonCard, type Post, type RegistryOrg, type ChatTree, type StaffMute, type TeamMember, type VolLedger, type Appeal, type SgQueue, type Solved, type TeamPick } from '../api';
import type { StreakBoard } from '../api';
import type { DonationReview, MyRegistration, SantaChats, ScreenSession, TeamSetup, LibState } from '../api';
import { joinClasses } from '../classes';
import { teamError } from '../teams';
import { teamConsentOk, TEAM_CONSENT } from '../teamConsent';
import { t, tn, type Key, subjectOf, i18n } from '../i18n/index.svelte';
import { atRest, lean } from '../lean';
import { galleryJpeg } from '../photo';
import { sited, type Place } from '../place';
import { close, overlays, say } from './ui.svelte';
import { areaOn, asStudent, loadMe, session } from './session.svelte';
import { staffStill, onStaffLoss } from './staffAccess.svelte';
import { sheets } from './sheets';
import { may, onTeam } from '../perms';
import { haptic, inTelegram, requestWriteAccess } from '../tg';
import { offerWebPush, pushOfferable } from '../webpush.svelte';
import { count } from '../stats';
import { burst } from '../../ui/burst';
import { untrack } from 'svelte';
import { SvelteMap, SvelteSet } from 'svelte/reactivity';
import { dayNo, nowTs } from '../time';
import { endOf } from '../eventTime';
import { clearCache } from './cache';
import { accountRequest, DRAFT_AGE, recovery } from './recovery';
import { castingOn } from '../posts';
import { failKey, kindOf, unreachable } from '../api/errors';
import { researchActions } from './research';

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
  past: [] as EventCard[], // Afisha's "Past": every Afisha event of the last month, mine marked by `my`, newest first (with the Afisha)
  myPast: null as EventCard[] | null, // my recent check-ins, including events outside the Afisha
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
  appeals: null as Appeal[] | null,           // my appeals to SG: with the app (APPEALS on), never kept on the phone
  solved: [] as Solved[],                     // "Solved by your appeals": with my appeals, one request
  sg: null as SgQueue | null,                 // SG's queue (its granted people): with the app, never kept on the phone
  asks: null as Appeal[] | null,              // my questions to the help desk (ASK on): with the app, never kept on the phone
  helpq: null as SgQueue | null,              // the help desk's queue (its granted people): with the app, never kept on the phone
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

/** Secret Santa's chat of one game: read again whenever its page or a thread opens or the app comes back (the bot's
 *  push leads there); no polling. One read at a time per game. false: there is no chat for me any more (over, retired,
 *  out of the game): what the phone held of it is dropped at once. A network failure keeps what is shown. */
const santaReads = new Map<Id, { result: Promise<boolean>; invalidate: () => void }>();
const santaWrites = new Map<Id, Promise<unknown>>();
export function changeSantaChat(id: Id, change: () => Promise<void>): Promise<void> {
  santaReads.get(id)?.invalidate();
  const written = change();
  const pending = Promise.allSettled([santaWrites.get(id), written]);
  santaWrites.set(id, pending);
  void pending.then(() => { if (santaWrites.get(id) === pending) santaWrites.delete(id); });
  return written;
}

export function loadSantaChat(id: Id): Promise<boolean> {
  const read = santaReads.get(id);
  if (read) return read.result;
  let stale = false;
  const result = (async () => {
    do {
      // Keep the optimistic message or local closure until a read started after the writes settled.
      while (santaWrites.has(id)) await santaWrites.get(id);
      stale = false;
      try {
        const chat = await api.santaChat(id);
        if (!stale) data.santaChat[id] = chat;
      } catch (e) {
        if (e instanceof ApiErr && (e.code === 'not_found' || e.code === 'forbidden')) {
          delete data.santaChat[id];
          return false;
        }
      }
    } while (stale);
    return true;
  })().finally(() => santaReads.delete(id));
  santaReads.set(id, { result, invalidate: () => { stale = true; } });
  return result;
}

/** A friendship changed (a request answered, a QR used): the Friends page and the Profile tab's dot catch up. */
export function friendsChanged(): void { people.clear(); void loadFriends(); void loadMe(); }

/** Friends, requests and where friends go, in the background (the speed rule: the page never waits for it); their faces
 * and the covers of where they go are fetched ahead too, so the page opens complete, not picture by picture. */
let friendsSeq = 0; // an older answer that lands last is dropped, never shown over the newer one
export async function loadFriends(): Promise<void> {
  const n = ++friendsSeq;
  if (!session.me?.student) { data.friends = null; return; }
  try {
    const f = await api.friends();
    if (n !== friendsSeq) return;
    data.friends = f;
    warm([...f.incoming, ...f.friends].slice(0, 16).map((r) => r.person.avatar), f.going.slice(0, 6).flatMap((e, i) => [e.cover?.thumb, i < 2 ? e.cover?.url : null]));
  } catch { /* the last copy stays */ }
}

/** The Gallery in the background; its card's photos fetched ahead. all: the pages after the first too (as it opens, so the
 *  viewer swipes across all of it). galleryState says where the first page stands, so the screen can tell "empty" from
 *  "not yet" and "failed". ponytail: up to 600 rows at once, thumbnails lazy; page on scroll if it ever outgrows that. */
let galleryRead = 0, galleryEdits = 0, galleryPaging = false;
const galleryStudent = () => session.me?.student && !session.me.student.manual && !session.banned && !session.revoked ? session.me : null;
export async function loadGallery(all = false): Promise<void> {
  const read = ++galleryRead, viewer = galleryStudent(), uid = viewer?.id, role = viewer?.role;
  all ||= galleryPaging; // a first-page refresh during pagination still needs to finish the gallery
  galleryPaging = all && !!viewer;
  if (!viewer) { data.gallery = []; data.galleryAlbums = []; data.galleryPost = null; return; }
  if (data.galleryState === 'failed') data.galleryState = 'new';
  let before: Id | undefined, loaded = 0;
  const current = () => {
    const me = galleryStudent();
    return read === galleryRead && me?.id === uid && me?.role === role;
  };
  try {
    for (;;) {
      const edits = galleryEdits, cursor = before;
      const page = await (cursor === undefined ? api.gallery() : api.gallery(cursor));
      if (!current()) return;
      if (edits !== galleryEdits) continue; // a photo changed while this page was on its way
      const photos = cursor === undefined ? page.photos : page.photos.filter((p) => p.id < cursor);
      const last = photos[photos.length - 1]?.id;
      loaded += photos.length;
      const keepTail = page.more && last !== undefined && loaded < 600;
      if (cursor === undefined) {
        data.galleryPost = page.post ? { placeConsent: page.post.placeConsent } : null;
        data.galleryAlbums = page.albums ?? [];
        warm(photos.slice(0, 4).map((p) => p.thumb));
      }
      // Refresh only the IDs covered by this page. Keep drafts, earlier pages and the loaded tail until the end.
      const head = data.gallery.filter((p) => p.pending || p.failed || (cursor !== undefined && p.id >= cursor));
      const tail = keepTail && last !== undefined ? data.gallery.filter((p) => !p.pending && !p.failed && p.id < last) : [];
      data.gallery = [...head, ...photos, ...tail];
      data.galleryState = 'ready';
      if (!all || !keepTail) break;
      before = last;
    }
  } catch { if (current() && data.galleryState === 'new') data.galleryState = 'failed'; }
  finally { if (read === galleryRead) galleryPaging = false; }
}
/** Reported from the Gallery: gone for me at once. */
export const galleryGone = (p: AlbumPhoto): void => { galleryEdits++; data.gallery = data.gallery.filter((x) => x.id !== p.id); };

/** My photos into the Gallery: each in the grid as it is picked, from the phone's own copy, under the place its EXIF
 *  names (lib/place.ts: the word alone goes up, the upload itself is redrawn without EXIF), marked while it uploads
 *  (one after another); the server's then takes its tile over (key: the same element, no flash). A refused one goes,
 *  with a toast; one the network dropped stays with Retry and Remove. */
let pendingId = -1;
const GALLERY_CONSENT = 'place1'; // gallery.CONSENT: the policy's place-label clause
let galleryChoice: { uid: Id; answer: Promise<boolean | null> } | undefined;
const waiting = new Map<Id, { uid: Id; file: File; place?: Place; consent?: string }>(); // my uploads not landed yet, by their tile
const keepGalleryDraft = (uid: Id) => galleryStudent()?.id === uid && data.galleryPost !== null;
const fetched = (url: string): Promise<void> => new Promise((done) => { const img = new Image(); img.onload = img.onerror = () => done(); img.src = url; });
export async function postGallery(files: File[]): Promise<void> {
  const uid = galleryStudent()?.id, post = data.galleryPost;
  if (uid === undefined || !post) return;
  const stored = post.placeConsent;
  if (stored == null && galleryChoice?.uid !== uid) {
    galleryChoice = { uid, answer: sheets.choose({ title: t('gallery.consentTitle'), text: t('gallery.consentText'),
      ok: t('gallery.consentYes'), cancel: t('gallery.consentNo') }) };
  }
  const pending = galleryChoice;
  const choice = stored == null ? await pending?.answer : undefined;
  if (choice === null) {
    if (galleryChoice === pending) galleryChoice = undefined;
    return;
  }
  if (!keepGalleryDraft(uid)) return;
  const consent = choice === undefined ? undefined : choice ? GALLERY_CONSENT : `${GALLERY_CONSENT}-no`;
  const batch = await Promise.all(files.slice(0, 10).map(async (file) => ({ file, place: (stored ?? choice) ? await sited(file) : undefined })));
  if (!keepGalleryDraft(uid)) return;
  const mine = batch.map(({ file, place }) => {
    const url = URL.createObjectURL(file), id = pendingId--;
    waiting.set(id, { uid, file, place, consent });
    return { id, key: id, url, thumb: url, w: 0, h: 0, blur: '', canDelete: false, by: session.me?.name ?? null, mine: true, pending: true,
      ...(place ? { place } : {}) } satisfies AlbumPhoto;
  });
  data.gallery = [...[...mine].reverse(), ...data.gallery]; // the last one uploads last: the newest, on top
  data.galleryPosted++;
  let added = 0;
  for (const p of mine) {
    const at = await upload(p);
    if (at === 'ok') added++;
    if (at === 'stop') { drop(mine.filter((x) => waiting.has(x.id) && data.gallery.some((y) => y.id === x.id && y.pending))); break; } // the rest of this batch goes too (the day's limit, the event)
  }
  if (added) { burst(); say(tn('album.added', added), 'camera_with_flash_3d'); }
}
function drop(ps: AlbumPhoto[]): void {
  const ids = new Set(ps.map((p) => p.id));
  for (const p of ps) { waiting.delete(p.id); URL.revokeObjectURL(p.url); }
  data.gallery = data.gallery.filter((x) => !ids.has(x.id));
}
let line: Promise<unknown> = Promise.resolve(); // one upload at a time, a Retry too (the server takes one per person)
const upload = (p: AlbumPhoto) => (line = line.then(() => send(p))) as Promise<'ok' | 'failed' | 'stop' | 'gone'>;
async function send(p: AlbumPhoto): Promise<'ok' | 'failed' | 'stop' | 'gone'> {
  const w = waiting.get(p.id);
  if (!w) return 'gone';
  const failed = () => {
    data.gallery = data.gallery.map((x) => (x.id === p.id ? { ...x, pending: false, failed: true } : x));
    return 'failed' as const;
  };
  try {
    const body = await galleryJpeg(w.file, p.url).catch(() => { throw new ApiErr('bad_input', 'image'); });
    if (!keepGalleryDraft(w.uid)) { drop([p]); return 'stop'; }
    if (!data.galleryPost) return failed(); // keep the draft while this role's permission is checked
    const got = await api.postGalleryPhoto(body, w.place, w.consent);
    await fetched(got.thumb); // fetched before it takes the tile over: the phone's copy never gives way to a blank
    galleryEdits++;
    data.gallery = data.gallery.filter((x) => x.id !== got.id).map((x) => (x.id === p.id ? { ...got, key: p.id } : x));
    waiting.delete(p.id);
    URL.revokeObjectURL(p.url);
    haptic.tap();
    return 'ok';
  } catch (err) {
    haptic.error();
    const code = err instanceof ApiErr ? err.code : '';
    if (!code || code === 'unavailable') return failed(); // never reached the server: the photo waits for another try
    drop([p]);
    say(t(code === 'rate_limited' ? 'gallery.tooMany' : code === 'bad_input' ? 'ed.photoBad' : 'common.error'), 'pleading_face_3d');
    return code === 'rate_limited' || code === 'forbidden' || code === 'not_found' ? 'stop' : 'gone';
  }
}
/** A failed upload again, or out of the grid. */
export async function retryGallery(p: AlbumPhoto): Promise<void> {
  if (!data.galleryPost) return;
  data.gallery = data.gallery.map((x) => (x.id === p.id ? { ...x, pending: true, failed: false } : x));
  if ((await upload(p)) === 'ok') say(tn('album.added', 1), 'camera_with_flash_3d');
}
export const dropGallery = (p: AlbumPhoto): void => drop([p]);
/** My own photo out of the Gallery (and the albums I put it in); null: it stays (the server said no). */
export async function deleteGallery(p: AlbumPhoto): Promise<AlbumPhoto[] | null> {
  try { await api.deleteGalleryPhoto(p.id); galleryGone(p); return data.gallery; }
  catch { haptic.error(); say(t('common.error'), 'warning_3d'); return null; }
}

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

/** The app-wide streak board, in the background (the server keeps its ranking a few minutes); their faces fetched ahead. */
export const loadBoard = joinable(async () => {
  if (!session.me?.student) { data.board = null; return; }
  try {
    const b = (data.board = await api.streakBoard());
    warm(b.top.slice(0, 12).map((r) => r.person.avatar));
  } catch { /* the last copy stays */ }
});

/** My card (the Profile hero's numbers, the Awards page), in the background like friends. */
export const loadMyCard = joinable(async () => {
  const me = session.me;
  if (!me?.student) { data.myCard = null; return; }
  try { data.myCard = await api.person(me.id); } catch { /* the last copy stays */ }
});

/** News for a club member (broadcasts, my clubs' and followed clubs' posts), in the background like friends; their photos
 * are fetched ahead. Called again after a post is published, edited or pinned. */
export const loadNews = joinable(async (latest) => {
  const me = session.me;
  if (!me?.student) { data.news = null; return; }
  let remaining = 6;
  // Each side keeps its last copy on failure without discarding the other's successful response.
  const put = (key: 'casts' | 'posts', posts: Post[]) => {
    if (!latest() || !session.me?.student || session.me.id !== me.id) return;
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
const quiet = (read: () => Promise<void>): Promise<boolean> => read().then(() => true, () => false);

/** A club's events for Studio and its people for Team, kept per club; the club in view loads with the app, the others
 * the first time they're picked; every visit refreshes quietly. */
export const loadStudio = (org: Id) => quiet(async () => { data.studio[org] = await api.orgEvents(org); });
export async function loadTeam(org: Id): Promise<void> {
  try { data.team[org] = await api.team(org); } catch { data.team[org] ??= []; /* the last copy stays; never an endless placeholder */ }
}
export const loadMeetupSetup = (org: Id) => quiet(async () => { data.meetupSetup[org] = await api.teamSetup(org); });

export async function loadMeetups(): Promise<void> {
  try {
    data.meetups = await api.screens();
  } catch { /* keep the last list */ }
}

/** The ledger is no longer mine to see (access taken back, unlinked, the switch off): the copy goes and every sheet of it closes. */
export function volGone(e: unknown): boolean {
  if (!(e instanceof ApiErr && (e.code === 'forbidden' || e.code === 'not_found'))) return false; // offline: the last copy stays
  data.vol = null;
  for (const o of overlays) if (o.props.vol) close(o.id, false);
  return true;
}

/** A queue the server no longer shows me (access taken back): the copy goes; offline it stays. */
const lostQueue = (e: unknown) => e instanceof ApiErr && e.code !== 'unavailable';

export const loadLibrary = () => quiet(async () => { data.library = await api.library(); });
export const loadAppeals = () => quiet(async () => { const r = await api.appeals(); data.appeals = r.items; data.solved = r.solved; });
export async function loadSg(): Promise<void> { try { data.sg = await api.sgQueue(); } catch (e) { if (lostQueue(e)) data.sg = null; } }
export const loadAsks = () => quiet(async () => { data.asks = (await api.myAsks()).items; });
export async function loadHelpq(): Promise<void> { try { data.helpq = await api.helpQueue(); } catch (e) { if (lostQueue(e)) data.helpq = null; } }
export async function loadVol(): Promise<boolean> { try { data.vol = await api.volLedger(); return true; } catch (e) { volGone(e); return false; } }
/** DMP's registry for this month (the overseers' main page), in the background; false when the server said no. */
export const loadRegistry = () => quiet(async () => { data.registry = await api.registry(0); void loadChatTrees(); });
export const loadChatTrees = () => quiet(async () => { data.chatTrees = await api.registryChats(); });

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
let ratingTaps = 0; // ratings and dismissals also update the past lists
let myPastSeq = 0;
/** Runs a write on a list's item; a list asked before it started or finished is older than it. */
async function writing(f: () => Promise<void>): Promise<void> { taps++; try { await f(); } finally { taps++; } }

export async function loadMyPast(): Promise<void> {
  const seq = ++myPastSeq, ratedAt = ratingTaps;
  try {
    const past = await api.attendedEvents();
    if (seq === myPastSeq && ratedAt === ratingTaps) data.myPast = past;
  } catch { /* the last copy stays */ }
}

// past a deploy's restart, which reads wait out for ~8 s (api/client RESTART)
export const HELD_AFTER = 10_000;
let afishaTurn = 0;
/** The Afisha's events alone (wire.ts: one of them changed). */
export function loadEvents(): Promise<void> {
  const at = taps;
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
      data.events = events;
    }
    data.error = false; data.offline = false; retryRegistrationReads();
  });
}
export async function loadAfisha(): Promise<void> {
  loadChats();
  void loadMyPast();
  const at = taps, ratedAt = ratingTaps;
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
    api.pastEvents().then((past) => { if (ratedAt === ratingTaps) data.past = past; }),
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

/** Admin → Inbox and Done, the staff's (one request); the shield's number catches up with it. withStats: the admin's
 *  numbers too (the app's start and Admin opening; not after each decision) */
export async function loadInbox(withStats = false): Promise<void> {
  void loadDonations();
  if (session.me?.role !== 'admin' && session.me?.role !== 'moderator') { data.inbox = null; return; }
  const admin = staffStill('admin'), staff = staffStill('staff'); // an answer after the role went is not kept
  if (withStats && session.me.role === 'admin') api.adminStats().then((s) => { if (admin()) data.adminStats = s; }).catch(() => {});
  if (withStats && !data.staffMutes) loadStaffMutes();
  try {
    const inbox = await api.inbox();
    if (!staff()) return;
    data.inbox = inbox;
    const n = decisions(inbox);
    if (session.me && session.me.counters.inbox !== n) session.me.counters.inbox = n;
  } catch { /* the list keeps what it had */ }
}

/** The badge's number: real decisions only; a channel's draft (autoev) waits in its club's Studio, nobody's call (server inbox.count) */
export const decisions = (i: Inbox | null): number => i?.items.filter((x) => x.kind !== 'autoev').length ?? 0;

/** Admin → My notifications, staff only; a failure keeps what it had (the page offers a retry when it has nothing).
 *  An answer asked before a tap (mutedTap) is older than the switch: dropped. */
onStaffLoss((has) => {
  if (!has('admin')) { data.adminStats = null; data.donations = null; }
  if (!has('staff')) { data.inbox = null; data.staffMutes = null; data.researchRequests = null; }
  else if (!has('admin')) { data.inbox = null; void loadInbox(); } // a moderator's queue, without the admin's cards
});
let muteTaps = 0;
export const mutedTap = () => void muteTaps++;
export function loadStaffMutes(): void {
  if (session.me?.role !== 'admin' && session.me?.role !== 'moderator') return;
  const at = muteTaps, staff = staffStill('staff');
  data.staffMutesFailed = false;
  api.staffMutes().then((l) => { if (muteTaps === at && staff()) data.staffMutes = l; }).catch(() => (data.staffMutesFailed = !data.staffMutes));
}

let donationSeq = 0;
export async function loadDonations(): Promise<boolean> {
  const uid = session.me?.id, n = ++donationSeq, staff = staffStill('admin');
  if (!staff() || !session.me?.founder) { data.donations = null; return false; }
  try {
    const got = await api.donationQueue();
    if (n === donationSeq && staff() && session.me?.founder && session.me.id === uid) data.donations = got;
    return true;
  } catch { return false; }
}

/** Private totals live only in memory. A write invalidates older reads and refreshes the medal too. */
let supportSeq = 0, supportWrites = 0;
export async function loadSupport(): Promise<void> {
  const uid = session.me?.id, n = ++supportSeq;
  if (!uid || session.banned || session.revoked) return;
  const current = () => n === supportSeq && !supportWrites && session.me?.id === uid && !session.banned && !session.revoked;
  await Promise.allSettled([
    api.support().then((got) => { if (current()) data.support = got; }),
    api.sponsors().then((got) => { if (current()) data.sponsors = got; }),
  ]);
}
export function supportWrite(sending: boolean): void {
  supportSeq++; supportWrites += sending ? 1 : -1;
  if (!sending && !supportWrites) { void loadSupport(); void loadMyCard(); void loadMe(); }
}

/** The people of the app. One read in flight for everyone who asks (the app's start, the bot's link, the screen); who is
 *  named changes with a person's own answer, so it is read again when the screen opens and when the app comes back
 *  (`fresh`: a copy this young will do). A reply that something newer has overtaken (a later read, my own answer) is
 *  dropped, and so is every reply while my answer is on its way: it may show me as I was. */
let creditsSeq = 0, creditsAt = 0, creditsPuts = 0, creditsFlight: Promise<void> | null = null;
export function loadCredits(fresh = 0): Promise<void> {
  if (creditsFlight) return creditsFlight;
  if (fresh && data.credits && Date.now() - creditsAt < fresh) return Promise.resolve();
  const n = ++creditsSeq;
  const flight = api.credits().then((c) => { if (n === creditsSeq && !creditsPuts) { data.credits = c; creditsAt = Date.now(); } }, () => {})
    .finally(() => { if (creditsFlight === flight) creditsFlight = null; });
  return (creditsFlight = flight);
}
/** Around my own answer (lib/credits.ts): `sending` as it leaves and again when it has settled. Each cuts off every
 *  read already on its way (older than my answer, or as old); once nothing of mine is pending the list is read anew,
 *  the only thing painted: the answer's own reply never is (a read may be newer than it). */
export function creditsAnswer(sending: boolean): Promise<void> {
  creditsSeq++; creditsFlight = null; creditsAt = 0;
  creditsPuts += sending ? 1 : -1;
  return sending || creditsPuts ? Promise.resolve() : loadCredits();
}

// whose chats we hold: "for you" depends on my school and course, so a new me asks again
export let chatsFor: Id | null | undefined;
export function loadChats(): void {
  chatsFor = session.me?.id ?? null;
  api.chats().then((c) => (data.chats = c)).catch(() => (chatsFor = undefined)); // Clubs asks again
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
/** `at`: the writes counted as the details were asked; one made since is newer than they are */
function keepOpened(d: EventFull, at: number): EventFull {
  const held = [data.events, data.opened, data.past, ...Object.values(data.studio)].flatMap((l) => l.filter((e) => e.id === d.id));
  if (!held.length) data.opened.push(d);
  else if (at === taps && !goingPending.has(d.id)) for (const card of held) {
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
  ahead.set(id, { at: Date.now(), taps, p });
}
export function eventDetails(id: Id): Promise<EventFull> {
  const a = ahead.get(id);
  ahead.delete(id);
  const { p, taps: at } = a && Date.now() - a.at < 10_000 ? a : { p: readEvent(id), taps };
  return p.then((d) => keepOpened(d, at));
}

// a person's card, fetched from the touch (B4: the card opened as a plain one, then jumped into its skin) and kept for
// the session, so a second look opens whole at once while it refreshes
const people = new Map<Id, { at: number; p: Promise<PersonCard>; card?: PersonCard }>();
export function prefetchPerson(id: Id): void {
  const a = people.get(id);
  if (a && Date.now() - a.at < 10_000) return;
  // a guest's card is refused (server profiles.person): no request; every avatar's touch sent one (need_student, stats)
  const p = session.me?.student ? api.person(id) : Promise.reject(new ApiErr('need_student'));
  const e: { at: number; p: Promise<PersonCard>; card?: PersonCard } = { at: Date.now(), p, card: a?.card };
  e.p.then((c) => (e.card = c), () => (e.at = 0));
  people.set(id, e);
}
export function personCard(id: Id): { p: Promise<PersonCard>; card?: PersonCard } {
  prefetchPerson(id);
  return people.get(id)!;
}
// a card after a friend action (or its stranger view when refused) replaces the old fetch whole: a reopen within 10 s
// brought the old one back (an unfriended person with their friends-only data)
export function keepPerson(c: PersonCard): void { people.set(c.id, { at: Date.now(), p: Promise.resolve(c), card: c }); }
export function forgetPeople(): void { people.clear(); }
// "Bring a friend": an invite just sent goes onto their kept card (a fetch still on its way too), so the Invite sheet
// reopened shows it "Invited" at once (it showed "Invite" again: Amina)
export function noteInvited(id: Id, eid: Id): void {
  const a = people.get(id);
  if (!a) return;
  const add = (c: PersonCard): PersonCard => (c.invited?.includes(eid) ? c : { ...c, invited: [...(c.invited ?? []), eid] });
  const e = { at: a.at, p: a.p.then(add), card: a.card && add(a.card) };
  e.p.then((c) => (e.card = c), () => {});
  people.set(id, e);
}

// a club's page past the list's card (its people and chats, coming up, recent, news): four reads that land as one, so
// the sheet fills in once and nothing shown moves; asked from the touch and kept for the session, so a second look
// opens whole at once while it refreshes (as a person's card above). Only the club itself can fail it: without the
// other three the page still shows (events null: the Afisha's copy stays)
export interface ClubPage { org: Org; events: EventCard[] | null; past: EventCard[]; posts: Post[] | null }
const clubs = new Map<Id, { at: number; p: Promise<ClubPage>; page?: ClubPage }>();
export function prefetchClub(id: Id): void {
  const a = clubs.get(id);
  if (a && Date.now() - a.at < 10_000) return;
  const p = Promise.all([api.org(id), api.events({ org: id }).catch(() => null), api.pastEvents(id).catch(() => []), api.posts({ org: id }).catch(() => null)])
    .then(([org, events, past, posts]): ClubPage => ({ org, events, past, posts }));
  const e: { at: number; p: Promise<ClubPage>; page?: ClubPage } = { at: Date.now(), p, page: a?.page };
  p.then((c) => (e.page = c), () => (e.at = 0));
  clubs.set(id, e);
}
export function clubPage(id: Id): { p: Promise<ClubPage>; page?: ClubPage } {
  prefetchClub(id);
  return clubs.get(id)!;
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

export function canAskRating(e: EventCard, now = nowTs()): boolean {
  const end = endOf(e);
  return e.status === 'published' && e.my?.checkedInAt != null && e.my.rating == null && !e.my.ratingDismissed
    && end <= now && now <= end + 7 * 86400;
}

function ratingWritten(id: Id, patch: Partial<Pick<MyRegistration, 'rating' | 'ratingDismissed'>>): void {
  taps++; ratingTaps++;
  ahead.delete(id);
  for (const list of [data.events, data.past, data.myPast ?? [], data.opened]) {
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

export async function rateFromPrompt(id: Id, score: number): Promise<void> {
  haptic.select();
  try {
    if (await saveEventRating(id, score)) {
      haptic.ok(); burst(); say(t('rate.thanks'), 'sparkles_3d');
    }
  } catch { haptic.error(); say(t('common.error'), 'warning_3d'); }
}

export const dismissEventRating = (id: Id): Promise<void> => rating(id, async () => {
  haptic.tap();
  try { await api.dismissRating(id); ratingWritten(id, { ratingDismissed: true }); }
  catch { haptic.error(); say(t('common.error'), 'warning_3d'); }
});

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

/** A club member's link to an event (ev_<id>_<code>, "My link"): the code is kept on the phone, so a guest's sign-in
 *  in between doesn't lose it, and goes with the sign-up; the first link opened wins (the server keeps the first too) */
const REF_KEY = 'kb-ref';
const refs = (): Record<string, string> => { try { return JSON.parse(localStorage.getItem(REF_KEY) || '{}'); } catch { return {}; } };
export function keepRef(id: Id, code: string): void {
  const all = refs();
  if (!all[id]) try { localStorage.setItem(REF_KEY, JSON.stringify({ ...all, [id]: code })); } catch { /* blocked */ }
}

/** Events whose Going waits for the server (paid, full, a form): their buttons show a spinner. */
export const goingBusy = new SvelteSet<Id>();
// Includes optimistic free sign-ups: a ticket opened now waits for its code in place.
export const goingPending = new SvelteSet<Id>();

// Wake only reads. A lost reply can follow a committed sign-up or cancellation.
const registrationRetries = new SvelteMap<Id, () => void>();
export const confirmationPending = (id: Id): boolean => registrationRetries.has(id);
export function retryRegistrationReads(): void { for (const retry of registrationRetries.values()) retry(); }
function lostReply(error: unknown): undefined {
  if (error instanceof ApiErr && error.code === 'unavailable') return undefined;
  throw error;
}
async function readRegistration(before: EventCard, account: AbortSignal): Promise<EventCard | undefined> {
  const id = before.id;
  try {
    while (!account.aborted) {
      const fresh = await api.event(id).catch(lostReply);
      if (account.aborted) break;
      if (fresh) {
        // Event details can carry private fields. Only its registration belongs on the cached card.
        return { ...(eventById(id) ?? before), my: fresh.my, taken: fresh.taken, status: fresh.status, freeLeft: fresh.freeLeft };
      }
      if (!confirmationPending(id)) say(t('tk.confirmPending'), 'pleading_face_3d');
      await new Promise<void>((resolve) => {
        const retry = () => { account.removeEventListener('abort', retry); resolve(); };
        registrationRetries.set(id, retry);
        account.addEventListener('abort', retry, { once: true });
      });
    }
  } finally { registrationRetries.delete(id); }
}
/** A receipt upload that failed with a lost reply ('unavailable'), or a resend the server refused as 'closed' because the
 *  first one already made the seat a ticket: the event read again, its card when the seat is a ticket by now. */
export async function paidMeanwhile(id: Id, error: unknown): Promise<EventFull | null> {
  if (!(error instanceof ApiErr && (error.code === 'unavailable' || error.code === 'closed'))) return null;
  const fresh = await api.event(id).catch(() => null);
  return fresh?.my?.status === 'going' && fresh.my.receipt === 'accepted' ? fresh : null;
}
const registered = (my: EventCard['my']) => my?.status === 'going' || my?.status === 'hold' || my?.status === 'waitlist';

/** A hold's deadline asks the server; a concurrent receipt or account change wins over the older read. */
export async function refreshHold(id: Id, current: () => boolean = () => true): Promise<EventFull | null> {
  const event = eventById(id), held = event?.my, account = accountRequest();
  if (held?.status !== 'hold' && !(event?.guestList && held?.status === 'going' && held.holdUntil && held.receipt === 'none')) return null;
  const fresh = await api.event(id);
  if (account.aborted || !current()) return null;
  const mine = eventById(id)?.my;
  // the ticket (the bot took the receipt) counts even if the list landed meanwhile with new cards, or the sheet would
  // stay open on a paid seat with "Release"; a seat given up here meanwhile stays given up
  const paid = fresh.my?.status === 'going' && fresh.my.receipt === 'accepted';
  if (paid ? mine?.status === 'cancelled' : mine !== held) return null;
  put(fresh);
  return fresh;
}

/** Rejoin a server-confirmed cancellation without ever toggling a newer paid ticket off. */
export function rejoinGoing(id: Id, onPaid?: (e: EventCard) => void): void { changeGoing(id, false, onPaid, undefined, true); }

/** Going / cancel. Free → going (or waitlist when full); paid → 30-min hold and the payment sheet. */
/** team: a team event's way in (create, join by its link, 'solo'); left out, the app asks (sheets.teamPick) */
export function toggleGoing(id: Id, onPaid?: (e: EventCard) => void, team?: TeamPick | 'solo'): void {
  changeGoing(id, false, onPaid, team);
}

/** Release stays a cancellation even if a refresh has already expired the hold. */
export function cancelGoing(id: Id): void { changeGoing(id, true); }

function changeGoing(id: Id, cancel: boolean, onPaid?: (e: EventCard) => void, team?: TeamPick | 'solo', rejoin = false): void {
  // a guest's "I'm going" finishes by itself after the sign-in, also when the app reopened from Microsoft
  asStudent(async () => {
    const before = await cardFor(id);
    if (!before || before.status === 'cancelled') return;
    if (rejoin && before.my?.status !== 'cancelled') return;
    const leaving = cancel || registered(before.my);
    if (!leaving && onTeam(before, session.me?.memberships)) { haptic.tap(); say(t('event.team'), 'raising_hands_3d_default'); return; }
    if (!leaving) count('signup.tap'); // the questions below may each lose it: the funnel's tap -> done
    // a team event's sign-up is its teams consent: one who hasn't agreed (or took it back) is asked
    // first, every way in; a no signs nobody up. The waitlist isn't a sign-up yet: asked when it is a ticket.
    const fullNow = before.seats != null && before.taken >= before.seats;
    const agrees = !leaving && !!before.teamMax && !fullNow && !session.me?.teams?.consent;
    if (agrees && !(await sheets.ask({ title: t('tm.consentT'), text: t('tm.signupText'), ok: t('tm.signupOk'), cancel: t('common.cancel'),
      link: { label: t('tm.consentLink'), url: `${location.origin}/privacy?lang=${i18n.lang}` } }))) return;
    // the event needs a phone and none is kept: asked right here, sent with the same tap and kept
    const phone = !leaving && before.needsPhone && !session.me?.student?.phone
      ? await sheets.askText({ title: t('pd.ask'), text: t('pd.askText'), ok: t('event.go'), cancel: t('common.cancel'), placeholder: '+7 (707) 123 45 67', max: 18, tel: true })
      : undefined;
    if (phone === null) return;
    // the event's own questions: answered here, sent with the same tap (closed: no sign-up)
    const answers = !leaving && before.form?.length ? await sheets.answers(before.title, before.form) : undefined;
    if (answers === null) return;
    // Secret Santa (server santa.py): the wishlist, with the line that says who will see it (the feature's own consent)
    const wish = !leaving && before.santa
      ? await sheets.askText({ title: t('santa.title'), text: t('santa.askText'), ok: t('santa.join'), cancel: t('common.cancel'), placeholder: t('santa.wishPh'), max: 300 })
      : undefined;
    if (wish === null) return;
    // a team event (server evteams.py): make a team, or "I have no team"; a link's join came with the tap. A paid one
    // asks nothing: the captain pays first and makes the team after the receipt (the sheet's "Create team")
    const pick = !leaving && before.teamMax ? team ?? (before.price || fullNow ? undefined : await sheets.teamPick(before.title, before.teamMin ?? 2, before.teamMax)) : undefined;
    if (pick === null) return;
    if (pick && !agrees && !(await teamConsentOk())) return; // the teams' own consent, asked once: a no leaves me not signed up
    const joins = pick && pick !== 'solo' ? pick : undefined;
    if (rejoin && eventById(id)?.my?.status !== 'cancelled') return;
    if (goingPending.has(id)) return; // a second tap while the first is on its way
    goingPending.add(id);
    // a free event with nothing to ask and a seat left: going at once (the speed rule), the server's card settles it;
    // anything else (paid, full, a form) shows the button pressed until the answer
    const sure = !leaving && !before.price && !answers && !phone && !wish && !joins && (before.seats == null || before.taken < before.seats);
    const was = { my: before.my, taken: before.taken };
    if (sure) {
      // Rejoining gets a new code; a cancelled registration's old QR must not reappear.
      before.my = { ...(before.my ?? { cancelReason: null, holdUntil: null, checkedInAt: null, receipt: 'none' }), status: 'going', ticketCode: null };
      before.taken++;
      haptic.tap();
    } else goingBusy.add(id);
    taps++;
    let asked = false; // its questions changed since: the card gets the new ones
    try {
      const account = accountRequest();
      let after = await (leaving ? api.unregister(id) : api.register(id, refs()[id], phone, answers, joins, wish, agrees ? TEAM_CONSENT : undefined)).catch(lostReply);
      if (!after) {
        after = await readRegistration(before, account);
        if (!after) return;
        if (registered(after.my) === leaving) {
          put(after);
          if (!leaving) count('signup.fail');
          haptic.error(); say(t('common.error'), 'pleading_face_3d');
          return;
        }
      }
      if (!leaving) { count('do.signup'); count('signup.done'); if (wish) count('do.santa'); }
      if (phone && session.me?.student) session.me.student.phone = phone;
      if (after.teamsConsent !== undefined && session.me?.teams) session.me.teams.consent = after.teamsConsent; // the server's word
      put(after);
      const st = after.my?.status;
      if (leaving) { haptic.warn(); burst(true); say(phrase('say.cancel'), 'crying_face_3d'); }
      else if (st === 'going') { if (!sure) haptic.ok(); burst(false, undefined, after.emoji); say(phrase('say.going'), 'party_popper_3d'); }
      else if (st === 'waitlist') { haptic.tap(); say(phrase('say.wait'), 'pleading_face_3d'); }
      else if (st === 'hold') { haptic.tap(); say(phrase('say.hold'), 'sparkles_3d'); onPaid?.(after); }
      if (!leaving && st !== 'hold') setTimeout(() => void askDm(id), 1300);
    } catch (e) {
      if (sure) for (const card of [before, eventById(id)]) if (card) Object.assign(card, was);
      if (!leaving) count('signup.fail');
      haptic.error();
      say(errorText(e), 'pleading_face_3d');
      asked = e instanceof ApiErr && e.code === 'conflict' && e.message === 'answers';
    } finally { goingBusy.delete(id); goingPending.delete(id); taps++; }
    if (asked) void eventDetails(id).catch(() => {});
  }, cancel ? undefined : 'go_' + id);
}

/** The bot can't write to someone who never opened it, and 38% of students got no notification at all (no bot chat, no
 *  push; report Dec 8). Asked when it pays off, once per moment on this device: Telegram's own "allow messages" (the
 *  server knows at once and sends this event's confirmation), outside it the home-screen app's push. `again`: a tap that
 *  asks for it (the ticket's "Turn on reminders"), never remembered. reach.<tg|web>.<ask|ok>.<moment> count it. */
export type Moment = 'signup' | 'friend' | 'join';
const WHY = { signup: 'dm.why', friend: 'dm.whyFriend', join: 'dm.whyJoin' } as const;
const PUSH = { signup: 'dm.push', friend: 'dm.pushFriend', join: 'dm.pushJoin' } as const;
export async function askDm(eid?: Id, again = false, moment: Moment = 'signup'): Promise<void> {
  if (!session.me || session.me.canDm || session.me.demo) return;
  const web = !inTelegram;
  if (web && !pushOfferable()) return;
  const flag = moment === 'signup' ? 'kb-dm-asked' : `kb-dm-asked-${moment}`; // signup's own name from before Dec 9
  try { if (!again && localStorage.getItem(flag)) return; localStorage.setItem(flag, '1'); } catch { /* blocked */ }
  const ch = web ? 'web' : 'tg';
  if (!again) count(`reach.${ch}.ask.${moment}`);
  if (web) { if (await offerWebPush(t(PUSH[moment])) && !again) count(`reach.web.ok.${moment}`); return; }
  say(t(WHY[moment]), 'speech_balloon_3d');
  if (!(await requestWriteAccess())) return;
  if (!again) count(`reach.tg.ok.${moment}`);
  try { session.me = await api.dmOn(eid); haptic.ok(); say(t('dm.on'), 'speech_balloon_3d'); } catch { /* the next launch tells the server */ }
}

/** A leaders meeting: "Can't make it" — the answer DMP sees; "I'll be there" is toggleGoing. */
export function declineInvite(id: Id, note?: string): void {
  asStudent(async () => {
    if (goingPending.has(id)) return;
    goingPending.add(id);
    try { put(await api.decline(id, note)); haptic.soft(); say(t('lead.declined'), 'waving_hand_3d_default'); }
    catch (e) { haptic.error(); say(errorText(e), 'pleading_face_3d'); }
    finally { goingPending.delete(id); }
  });
}

export function toggleSaved(id: Id): void {
  asStudent(() => writing(async () => {
    const e = await cardFor(id); if (!e) return;
    const on = !e.saved;
    e.saved = on; // optimistic
    haptic.tap();
    if (on) burst(false, undefined, e.emoji); // "Save" with a purpose: a moment, and the bot reminds the day before
    try { await api.setSaved(id, on); data.kept++; say(phrase(on ? 'say.save' : 'say.unsave'), on ? 'sparkles_3d' : 'waving_hand_3d_default'); }
    catch { e.saved = !on; say(t('common.error'), 'warning_3d'); }
  }));
}

/** Apply to join, or withdraw a pending application after a question. The button answers at once. */
export function toggleJoin(id: Id): void {
  asStudent(() => writing(async () => {
    const o = [...data.orgs, ...data.small].find((x) => x.id === id); if (!o) return;
    const on = o.myRequest !== 'pending';
    if (on) count('join.tap');
    if (on && o.joinQuestions?.length) { sheets.joinApply(id); return; } // the club's own questions first
    // the only way in without a form of its own, and it pings the club's president: one question (a president's report)
    if (on && !(await sheets.ask({ title: t('join.applyAsk', { name: o.name }), ok: t('join.apply'), cancel: t('common.cancel') }))) return;
    if (!on && !(await sheets.ask({ title: t('join.withdrawAsk'), text: t('join.withdrawText'), ok: t('join.withdraw'), cancel: t('join.keep') }))) return;
    o.myRequest = on ? 'pending' : null;
    haptic.tap();
    try {
      Object.assign(o, await (on ? api.apply(id) : api.withdraw(id))); data.kept++;
      if (on) { count('join.sent'); setTimeout(() => void import('../marks').then((m) => m.askMarks()).then(() => askDm(undefined, false, 'join')), 1300); } // out of the start bundle
      say(phrase(on ? 'say.applied' : 'say.withdrawn'), on ? 'raising_hands_3d_default' : 'waving_hand_3d_default');
    } catch (e) {
      const closed = e instanceof ApiErr && e.code === 'closed';
      o.myRequest = on ? null : 'pending';
      if (on) count('join.fail');
      if (closed) o.recruiting = false;
      say(t(closed ? 'join.closed' : 'common.error'), 'pleading_face_3d');
    }
  }));
}

export function toggleSub(id: Id): void {
  asStudent(() => writing(async () => {
    const o = [...data.orgs, ...data.small].find((x) => x.id === id); if (!o) return;
    const on = !o.subscribed;
    o.subscribed = on; o.subscribers += on ? 1 : -1;
    haptic.tap();
    try { await api.subscribe(id, on); data.kept++; if (on) count('do.follow'); say(phrase(on ? 'say.sub' : 'say.unsub'), on ? 'raising_hands_3d_default' : 'broken_heart_3d'); }
    catch { o.subscribed = !on; o.subscribers += on ? -1 : 1; say(t('common.error'), 'warning_3d'); }
  }));
}

/** Leaving a club from the Clubs tab, what Team's Leave does: one confirm, then gone at once, back if the server says no. */
export async function leaveClub(m: Membership): Promise<void> {
  if (!(await sheets.ask({ title: t('team.leaveAsk', { club: m.org.name }), text: t('team.leaveText'), ok: t('team.leave'), cancel: t('common.cancel'), danger: true }))) return;
  const me = session.me; if (!me) return;
  me.memberships = me.memberships.filter((x) => x.org.id !== m.org.id);
  try { await api.removeMember(m.org.id, me.id); haptic.ok(); say(t('team.left'), 'waving_hand_3d_default'); studioChanged(); void loadMe(); }
  catch (e) {
    me.memberships = [...me.memberships, m];
    haptic.error(); say(e instanceof ApiErr && e.message === 'president' ? t('team.presLeave') : t('common.error'), 'warning_3d');
  }
}

// ---- classes I won't go to: one
// class on one day, kept on this phone (the portal's timetable stays as it is); past days are dropped ----
const SKIP_KEY = 'kb-skip';
/** a class on a day (the local day number): the same subject at the same time is the same class */
export const classKey = (day: number, c: ClassItem): string => `${day}|${c.begins}|${c.subject}`;
export const skipped = new SvelteSet<string>();
export function loadSkipped(owner: string | null): void {
  try { localStorage.removeItem(SKIP_KEY); } catch { /* the old key has no known owner */ }
  const saved = recovery.read<unknown>(owner, SKIP_KEY, DRAFT_AGE);
  skipped.clear();
  if (Array.isArray(saved)) for (const key of saved) {
    if (typeof key === 'string' && Number(key.split('|')[0]) >= dayNo(nowTs())) skipped.add(key);
  }
}
export async function skipClass(key: string, c: ClassItem): Promise<void> {
  const owner = recovery.scope(), uid = session.me?.id;
  if (!session.verified || session.revoked || session.banned) return;
  if (skipped.has(key)) { skipped.delete(key); haptic.tap(); say(t('skip.back'), 'sparkles_3d'); }
  else {
    if (!(await sheets.ask({ title: t('skip.ask', { subject: subjectOf(c) }), text: t('skip.text'), ok: t('skip.ok'), cancel: t('skip.cancel') }))) return;
    if (recovery.scope() !== owner || session.me?.id !== uid || !session.verified) return;
    skipped.add(key); haptic.select(); say(t('skip.done'), 'spiral_calendar_3d');
  }
  recovery.write(owner, SKIP_KEY, JSON.stringify([...skipped]));
}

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

let mcRead = 0, mcOwner = '', mcHadTeam = false, mcWatching = false;
const mcAccount = () => session.me?.student && !session.banned && !session.revoked && areaOn('mc') && session.mcOrg ? `${session.me.id}:${session.mcOrg}` : '';
export const mcTeamAllowed = () => !!mcAccount() && !!session.me?.memberships.some((m) => m.org.id === session.mcOrg && may(m, 'casting'));
function syncMc() {
  const owner = mcAccount(), team = mcTeamAllowed();
  if (owner !== mcOwner) { mcRead++; data.mc = null; data.mcApps = null; }
  if (mcHadTeam && !team) { mcRead++; data.mcApps = null; }
  mcOwner = owner; mcHadTeam = team;
}
export function invalidateMc() { mcRead++; }
export async function loadMc(team = false): Promise<void> {
  if (!mcWatching && typeof window !== 'undefined') {
    mcWatching = true;
    $effect.root(() => { $effect(syncMc); });
  }
  syncMc();
  const read = ++mcRead, owner = mcAccount();
  if (!owner) return;
  team &&= mcTeamAllowed();
  data.mcFailed = false;
  try {
    const [mine, apps] = await Promise.all([api.mc(), team ? api.mcApps() : Promise.resolve(null)]);
    syncMc();
    if (read === mcRead && mcAccount() === owner) { data.mc = mine; data.mcApps = team && mcTeamAllowed() ? apps : null; }
  } catch {
    if (read === mcRead) { data.mcFailed = true; data.mcApps = null; }
  }
}
