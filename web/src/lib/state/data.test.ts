import { afterEach, expect, it, vi } from 'vitest';
import type { AlbumPhoto, Chats, ClassItem, EventCard, EventFull, GalleryPage, Org, Post } from '../api';

const { posts, gallery, events, event, schedule, castings, person, chats, orgs, pastEvents, attendedEvents, rate, dismissRating, tg } = vi.hoisted(() => ({
  tg: { initData: '', user: { id: 101 } },
  posts: vi.fn(), gallery: vi.fn(), events: vi.fn(), schedule: vi.fn(), castings: vi.fn(), person: vi.fn(),
  event: vi.fn(),
  orgs: vi.fn(async (): Promise<Org[]> => []), pastEvents: vi.fn(async (): Promise<EventCard[]> => []), attendedEvents: vi.fn(async (): Promise<EventCard[]> => []), rate: vi.fn(), dismissRating: vi.fn(),
  chats: vi.fn(async (): Promise<Chats> => ({ all: [], forYou: [] })),
}));
vi.mock('../api', async () => ({
  api: { posts, gallery, events, event, schedule, castings, person, chats, orgs, pastEvents, attendedEvents, rate, dismissRating },
  ApiErr: (await import('../api/errors')).ApiErr,
}));
vi.mock('./session.svelte', () => ({ session: { me: { id: 1, tg: { id: 101 }, student: {}, memberships: [{}] } }, asStudent: vi.fn(), loadMe: vi.fn(), areaOn: () => true }));
vi.mock('./ui.svelte', () => ({ close: vi.fn(), overlays: [], say: vi.fn() }));
vi.mock('../i18n/index.svelte', () => ({ t: (k: string) => k, tn: (k: string) => k, subjectOf: vi.fn(), i18n: { lang: 'en' } }));
vi.mock('../tg', () => ({ tg, haptic: { select: vi.fn(), tap: vi.fn(), ok: vi.fn(), error: vi.fn() }, requestWriteAccess: vi.fn() }));
vi.mock('../stats', () => ({ count: vi.fn(), timed: vi.fn() }));
vi.mock('../../ui/burst', () => ({ burst: vi.fn() }));
vi.mock('./cache', () => ({ clearCache: vi.fn() }));
import { data, loadAfisha, loadCastings, loadChats, loadNews, loadPublicPosts, loadSchedule, rateFromPrompt, dismissEventRating, saveEventRating, eventDetails, prefetchEvent, promptRatings, ratingBusy, canAskRating } from './data.svelte';
import { galleryGone, loadGallery } from './gallery';
import { personCard } from './cards';
import { toggleJoin, toggleSub } from './going';
import { asStudent, session } from './session.svelte';
import { cancelAccountRequests } from './recovery';
import { say } from './ui.svelte';

function deferred<T>() {
  let resolve!: (value: T) => void, reject!: (reason: Error) => void;
  const promise = new Promise<T>((ok, fail) => { resolve = ok; reject = fail; });
  return { promise, resolve, reject };
}
const post = (id: number) => ({ id, photo: null }) as Post;
const photo = (id: number, extra: Partial<AlbumPhoto> = {}): AlbumPhoto => ({ id, url: '', thumb: '', w: 1, h: 1, blur: '', canDelete: true, by: null, mine: true, ...extra });
afterEach(() => { vi.clearAllTimers(); vi.useRealTimers(); vi.clearAllMocks(); tg.initData = ''; });

it("a guest's Apply comes back to the club after a Microsoft sign-in", () => {
  toggleJoin(5);
  expect(asStudent).toHaveBeenCalledExactlyOnceWith(expect.any(Function), 'apply_5');
});

it("a guest's Follow, run after the sign-in, never unfollows what was followed meanwhile", async () => {
  const me = session.me!;
  data.orgs = [{ id: 5, subscribed: true, subscribers: 1 }] as typeof data.orgs;
  session.me = null; toggleSub(5); session.me = me;
  await vi.mocked(asStudent).mock.calls[0][0]();
  expect(data.orgs[0].subscribed).toBe(true);
  data.orgs = [];
});

it('publishes events and classes while castings are still pending', async () => {
  vi.useFakeTimers();
  const eventsRead = deferred<EventCard[]>(), scheduleRead = deferred<ClassItem[]>(), castingsRead = deferred<Post[]>();
  const event = { id: 1 } as EventCard;
  const lesson = { weekday: 1, begins: '12:00', ends: '13:00', subject: 'Algorithms', room: null, teacher: null, kind: null };
  events.mockReturnValueOnce(eventsRead.promise);
  schedule.mockReturnValueOnce(scheduleRead.promise);
  castings.mockReturnValueOnce(castingsRead.promise);
  posts.mockResolvedValueOnce([]);
  const loading = loadAfisha();
  const week = loadSchedule(true);
  expect(schedule).toHaveBeenCalledTimes(1);
  eventsRead.resolve([event]);
  scheduleRead.resolve([lesson]);
  await week;
  expect(data.eventsReady).toBe(true);
  expect(data.events).toEqual([event]);
  expect(data.schedule).toEqual([lesson]);
  castingsRead.reject(new Error('offline'));
  await loading;
});

it('keeps fresh club posts when broadcasts fail', async () => {
  vi.useFakeTimers();
  const fresh = deferred<Post[]>(), failed = deferred<Post[]>();
  posts.mockImplementation((scope: string) => scope === 'subs' ? fresh.promise : failed.promise);
  data.news = { casts: [post(1)], posts: [post(2)] };
  const loading = loadNews(true);
  expect(loadNews(true)).toBe(loading);
  fresh.resolve([post(3)]);
  await Promise.resolve();
  expect(data.news.posts).toEqual([post(3)]); // visible before broadcasts settle
  failed.reject(new Error('offline'));
  await loading;
  expect(data.news).toEqual({ casts: [post(1)], posts: [post(3)] });
  expect(posts).toHaveBeenCalledTimes(2);
});

it('asks for Telegram chats early but shares them only after the matching cold profile arrives', async () => {
  const me = session.me!, known = session.boardKnown, account = deferred<void>();
  const student = { ...me.student!, school: 'SITE', course: 2 };
  const result: Chats = { all: [], forYou: [], student: { school: student.school, course: student.course } };
  session.me = null;
  session.boardKnown = false; tg.initData = 'signed-launch';
  chats.mockResolvedValueOnce(result);
  try {
    const launch = loadChats(false, account.promise);
    expect(chats).toHaveBeenCalledOnce();
    await Promise.resolve();
    expect(data.chats).toBeNull();
    session.me = { ...me, student };
    session.boardKnown = true;
    expect(loadChats(true)).toBe(launch);
    account.resolve();
    expect(await launch).toEqual(result);
    expect(await loadChats(true)).toEqual(result);
    expect(chats).toHaveBeenCalledOnce();
  } finally { session.me = me; session.boardKnown = known; }
});

it.each(['account-failed', 'different-account', 'guest', 'school', 'role'])('discards early Telegram chats when the fresh viewer is %s', async (change) => {
  const me = session.me!, known = session.boardKnown, account = deferred<void>();
  const student = { ...me.student!, school: 'SITE', course: 2 };
  session.me = null; session.boardKnown = false; tg.initData = 'signed-launch';
  chats.mockResolvedValueOnce({ all: [{ id: 91 }], forYou: [], student: { school: 'SITE', course: 2 },
    ...(change === 'role' ? { pending: [] } : {}) } as unknown as Chats);
  try {
    const loading = loadChats(false, account.promise);
    expect(chats).toHaveBeenCalledOnce();
    await Promise.resolve();
    expect(data.chats).toBeNull();
    session.me = { ...me, role: 'user', tg: { ...me.tg, id: change === 'different-account' ? 102 : 101 },
      student: change === 'guest' ? null : { ...student, school: change === 'school' ? 'BS' : 'SITE' } };
    session.boardKnown = change !== 'account-failed';
    account.resolve();
    expect(await loading).toBeNull();
    expect(data.chats).toBeNull();
    const fresh: Chats = { all: [], forYou: [] };
    chats.mockResolvedValueOnce(fresh);
    expect(await loadChats(true)).toEqual(fresh);
    expect(chats).toHaveBeenCalledTimes(2);
  } finally { session.me = me; session.boardKnown = known; }
});

it('asks for the current guest directory only after the launch account settles', async () => {
  const me = session.me!, account = deferred<void>();
  const publicList: Chats = { all: [], forYou: [], student: null };
  chats.mockResolvedValueOnce(publicList);
  try {
    const launch = loadChats(false, account.promise);
    expect(chats).not.toHaveBeenCalled();
    session.me = { ...me, student: null };
    account.resolve();
    expect(await launch).toEqual(publicList);
    expect(data.chats).toEqual(publicList);
    expect(chats).toHaveBeenCalledOnce();
  } finally { session.me = me; }
});

it('does not publish a chats response from before account requests were cancelled', async () => {
  const response = deferred<Chats>();
  data.chats = null;
  chats.mockReturnValueOnce(response.promise);
  const loading = loadChats();
  await Promise.resolve(); // the directory is already on the wire
  cancelAccountRequests();
  response.resolve({ all: [], forYou: [] });
  expect(await loading).toBeNull();
  expect(data.chats).toBeNull();
  const fresh: Chats = { all: [], forYou: [] };
  chats.mockResolvedValueOnce(fresh);
  expect(await loadChats(true)).toEqual(fresh);
  expect(chats).toHaveBeenCalledTimes(2);
});

it('keeps published gallery pages and local changes when a later page fails', async () => {
  vi.useFakeTimers();
  const first = deferred<GalleryPage>(), second = deferred<GalleryPage>(), stale = deferred<GalleryPage>(), last = deferred<GalleryPage>();
  gallery.mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise).mockReturnValueOnce(stale.promise).mockReturnValueOnce(last.promise);
  data.gallery = [photo(-1, { pending: true }), photo(-2, { failed: true }), photo(99)];
  data.galleryState = 'new';
  const loading = loadGallery(true);
  first.resolve({ photos: [photo(5), photo(4)], more: true });
  await Promise.resolve();
  expect(data.galleryState).toBe('ready');
  expect(data.gallery.map((p) => p.id)).toEqual([-1, -2, 5, 4]);
  data.gallery[0] = photo(6); // an upload finishes while page two is on its way
  second.resolve({ photos: [photo(4), photo(3)], more: true });
  await Promise.resolve();
  expect(data.gallery.map((p) => p.id)).toEqual([6, -2, 5, 4, 3]);
  galleryGone(photo(4));
  stale.resolve({ photos: [photo(2)], more: true });
  await Promise.resolve();
  last.reject(new Error('offline'));
  await loading;
  expect(data.gallery.map((p) => p.id)).toEqual([6, -2, 5, 3]);
  expect(data.galleryState).toBe('ready');
  expect(gallery.mock.calls).toEqual([[], [4], [3], [3]]);
});

it('discards a Gallery response for a role the current student has lost', async () => {
  const me = session.me!;
  const page = deferred<GalleryPage>();
  gallery.mockReturnValueOnce(page.promise);
  session.me = { ...me, role: 'moderator' };
  data.galleryPost = null;
  try {
    const loading = loadGallery();
    session.me = { ...me, role: 'user' };
    page.resolve({ photos: [], more: false, post: { placeConsent: false } });
    await loading;
    expect(data.galleryPost).toBeNull();
  } finally { session.me = me; }
});

it("a guest's touch on someone's face sends no request: the server refuses guests their card", async () => {
  const me = session.me!;
  session.me = { ...me, student: null } as typeof me;
  try {
    await expect(personCard(41).p).rejects.toMatchObject({ code: 'need_student' });
    expect(person).not.toHaveBeenCalled();
    session.me = me;
    person.mockResolvedValueOnce({ id: 41 });
    await expect(personCard(41).p).resolves.toEqual({ id: 41 }); // signed in since: asked at once, not the refusal kept
  } finally { session.me = me; }
});

it('an older castings or posts answer that lands last never replaces the newer one', async () => {
  const oldCasts = deferred<Post[]>(), newCasts = deferred<Post[]>(), oldPosts = deferred<Post[]>(), newPosts = deferred<Post[]>();
  castings.mockReturnValueOnce(oldCasts.promise).mockReturnValueOnce(newCasts.promise);
  posts.mockReturnValueOnce(oldPosts.promise).mockReturnValueOnce(newPosts.promise);
  const casts = [loadCastings(), loadCastings()], feed = [loadPublicPosts(), loadPublicPosts()];
  newCasts.resolve([post(2)]); newPosts.resolve([post(4)]);
  await Promise.all([casts[1], feed[1]]);
  oldCasts.resolve([post(1)]); oldPosts.resolve([post(3)]);
  await Promise.all([casts[0], feed[0]]);
  expect(data.castings).toEqual([post(2)]);
  expect(data.posts).toEqual([post(4)]);
});
function afishaReads() {
  vi.useFakeTimers();
  rate.mockReset(); dismissRating.mockReset();
  events.mockResolvedValue([]); orgs.mockResolvedValue([]); schedule.mockResolvedValue([]);
  posts.mockResolvedValue([]); castings.mockResolvedValue([]);
  pastEvents.mockResolvedValue([]); attendedEvents.mockResolvedValue([]);
}
const rateable = (id: number): EventCard => ({ id, status: 'published', startsAt: Date.now() / 1000 - 7200,
  endsAt: Date.now() / 1000 - 3600, my: { checkedInAt: 1, rating: null } }) as EventCard;

it.each(['rate', 'dismiss'])('the last prompt %s replays from attended alone when general past fails, keeping events and clubs', async (action) => {
  afishaReads();
  const known = session.boardKnown;
  session.boardKnown = true;
  const e = rateable(901), eventList = deferred<EventCard[]>(), clubs = deferred<Org[]>();
  const past = deferred<EventCard[]>(), attended = deferred<EventCard[]>();
  const staleEvent = structuredClone(e);
  data.cachedRatings = [e]; data.myPast = null; data.eventsLive = false;
  events.mockReturnValueOnce(eventList.promise); orgs.mockReturnValueOnce(clubs.promise);
  pastEvents.mockReturnValueOnce(past.promise); attendedEvents.mockReturnValueOnce(attended.promise);
  rate.mockResolvedValueOnce({ myRating: 5 }); dismissRating.mockResolvedValueOnce(undefined);
  const tap = () => action === 'rate' ? rateFromPrompt(e.id, 5) : dismissEventRating(e.id);
  try {
    const loading = loadAfisha();
    const first = rateFromPrompt(e.id, 1), last = tap();
    expect(promptRatings.get(e.id)?.score).toBe(action === 'rate' ? 5 : 0);
    expect(rate).not.toHaveBeenCalled(); expect(dismissRating).not.toHaveBeenCalled();
    past.reject(new Error('offline'));
    attended.resolve([structuredClone(e)]);
    await Promise.all([first, last]);
    expect(action === 'rate' ? rate : dismissRating).toHaveBeenCalledOnce();
    if (action === 'rate') expect(rate).toHaveBeenCalledWith(e.id, 5, undefined);
    else expect(dismissRating).toHaveBeenCalledWith(e.id);
    expect(action === 'rate' ? dismissRating : rate).not.toHaveBeenCalled();
    expect(promptRatings.has(e.id)).toBe(false);
    const ticket = { id: 902, my: { status: 'going', ticketCode: 'NEW-TICKET' } } as EventCard;
    eventList.resolve([staleEvent, ticket]); clubs.resolve([{ id: 9 }] as Org[]);
    await loading;
    expect(data.events).toHaveLength(2);
    expect(data.events[1]).toEqual(ticket);
    expect(data.events[0].my).toMatchObject(action === 'rate' ? { rating: 5 } : { ratingDismissed: true });
    expect(data.orgs).toEqual([{ id: 9 }]); expect(data.eventsLive).toBe(true);
  } finally { session.boardKnown = known; data.cachedRatings = []; }
});

it('a rating write merges into delayed past lists without dropping new entries', async () => {
  afishaReads();
  const e = rateable(903), past = deferred<EventCard[]>(), attended = deferred<EventCard[]>();
  pastEvents.mockReturnValueOnce(past.promise); attendedEvents.mockReturnValueOnce(attended.promise);
  const loading = loadAfisha();
  rate.mockResolvedValueOnce({ myRating: 4 });
  await saveEventRating(e.id, 4, 'Example comment');
  past.resolve([e, rateable(904)]); attended.resolve([structuredClone(e), rateable(905)]);
  await loading;
  expect(data.past.map((e) => e.id)).toEqual([903, 904]);
  expect(data.myPast?.map((e) => e.id)).toEqual([903, 905]);
  expect(data.past[0].my?.rating).toBe(4); expect(data.myPast?.[0].my?.rating).toBe(4);
});

it.each([false, true])('delayed event details cannot undo a rating write (prefetched: %s)', async (prefetched) => {
  afishaReads();
  const e = rateable(909), response = deferred<EventFull>();
  data.events = [structuredClone(e)];
  event.mockReturnValueOnce(response.promise);
  if (prefetched) prefetchEvent(e.id);
  const loading = eventDetails(e.id);
  rate.mockResolvedValueOnce({ myRating: 4 });
  await saveEventRating(e.id, 4, 'Example comment');
  response.resolve(e as EventFull);
  await loading;
  expect(data.events[0].my?.rating).toBe(4);
});

it.each(['rated', 'failed', 'missing', 'past-rated', 'past-dismissed'])('a restored prompt sends nothing when fresh eligibility is %s', async (outcome) => {
  afishaReads();
  const known = session.boardKnown;
  session.boardKnown = true;
  const e = rateable(906), attended = deferred<EventCard[]>(), past = deferred<EventCard[]>();
  data.cachedRatings = [e]; data.myPast = null;
  pastEvents.mockReturnValueOnce(past.promise); attendedEvents.mockReturnValueOnce(attended.promise);
  try {
    const loading = loadAfisha();
    await Promise.resolve();
    const taps = [rateFromPrompt(e.id, 1), dismissEventRating(e.id)];
    expect(rate).not.toHaveBeenCalled(); expect(dismissRating).not.toHaveBeenCalled();
    past.resolve([{ ...e, my: { ...e.my!, rating: outcome === 'past-rated' ? 5 : null, ratingDismissed: outcome === 'past-dismissed' } }]);
    if (outcome === 'failed') attended.reject(new Error('offline'));
    else attended.resolve(outcome === 'missing' ? [] : [{ ...e, my: { ...e.my!, rating: outcome === 'rated' ? 5 : null } }]);
    await loading;
    await Promise.all(taps);
    expect(promptRatings.has(e.id)).toBe(false);
    await rateFromPrompt(e.id, 1); await dismissEventRating(e.id);
    expect(rate).not.toHaveBeenCalled(); expect(dismissRating).not.toHaveBeenCalled();
    if (outcome === 'rated' || outcome === 'past-rated') expect((data.myPast as EventCard[] | null)?.[0].my?.rating).toBe(5);
    if (outcome !== 'failed' && outcome !== 'missing') expect(canAskRating(data.myPast![0])).toBe(false);
  } finally { session.boardKnown = known; data.cachedRatings = []; }
});

it.each(['rate', 'dismiss'])('a queued %s reports read and write failures and can be tried again', async (action) => {
  afishaReads();
  const known = session.boardKnown, e = rateable(910), attended = deferred<EventCard[]>();
  session.boardKnown = true;
  attendedEvents.mockReturnValueOnce(attended.promise);
  const tap = () => action === 'rate' ? rateFromPrompt(e.id, 4) : dismissEventRating(e.id);
  try {
    const loading = loadAfisha(), pending = tap();
    attended.reject(new Error('offline'));
    await loading; await pending;
    expect(say).toHaveBeenCalledExactlyOnceWith('common.error', 'warning_3d');
    expect(promptRatings.has(e.id)).toBe(false); expect(ratingBusy.has(e.id)).toBe(false);
    attendedEvents.mockResolvedValueOnce([e]);
    (action === 'rate' ? rate : dismissRating).mockRejectedValueOnce(new Error('offline'));
    await tap();
    expect(say).toHaveBeenCalledTimes(2);
    expect(promptRatings.has(e.id)).toBe(false); expect(ratingBusy.has(e.id)).toBe(false);
    rate.mockResolvedValueOnce({ myRating: 4 }); dismissRating.mockResolvedValueOnce(undefined);
    await tap();
    expect(action === 'rate' ? rate : dismissRating).toHaveBeenCalledTimes(2);
    expect(data.myPast?.[0].my).toMatchObject(action === 'rate' ? { rating: 4 } : { ratingDismissed: true });
  } finally { session.boardKnown = known; }
});

it('a joined chats failure can be retried for the same viewer', async () => {
  const failed = deferred<Chats>();
  chats.mockReturnValueOnce(failed.promise);
  const loading = loadChats();
  expect(loadChats(true)).toBe(loading);
  failed.reject(new Error('server failure'));
  expect(await loading).toBeNull();
  const fresh: Chats = { all: [], forYou: [] };
  chats.mockResolvedValueOnce(fresh);
  expect(await loadChats(true)).toEqual(fresh);
  expect(chats).toHaveBeenCalledTimes(2);
});

it('a changed viewer with the same school cannot inherit an in-flight directory', async () => {
  const me = session.me!, response = deferred<Chats>();
  data.chats = null;
  chats.mockReturnValueOnce(response.promise);
  try {
    const loading = loadChats();
    await Promise.resolve();
    session.me = { ...me, id: me.id + 1 };
    response.resolve({ all: [{ id: 91 }] as Chats['all'], forYou: [] });
    expect(await loading).toBeNull();
    expect(data.chats).toBeNull();
    const fresh: Chats = { all: [], forYou: [] };
    chats.mockResolvedValueOnce(fresh);
    expect(await loadChats(true)).toEqual(fresh);
    expect(chats).toHaveBeenCalledTimes(2);
  } finally { session.me = me; }
});

it('late broadcasts cannot restore access after the last membership is lost', async () => {
  afishaReads();
  const me = session.me!, casts = deferred<Post[]>();
  posts.mockImplementation((scope: string) => scope === 'clubs' ? casts.promise : Promise.resolve([post(908)]));
  data.news = { casts: [], posts: [] };
  try {
    const loading = loadNews();
    session.me = { ...me, memberships: [] };
    casts.resolve([post(907)]);
    await loading;
    expect(data.news).toEqual({ casts: [], posts: [post(908)] });
  } finally { session.me = me; }
});
