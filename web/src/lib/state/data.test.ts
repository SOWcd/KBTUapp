import { afterEach, expect, it, vi } from 'vitest';
import type { AlbumPhoto, Chats, ClassItem, EventCard, GalleryPage, Post } from '../api';

const { posts, gallery, events, schedule, castings, person, chats } = vi.hoisted(() => ({
  posts: vi.fn(), gallery: vi.fn(), events: vi.fn(), schedule: vi.fn(), castings: vi.fn(), person: vi.fn(),
  chats: vi.fn(async (): Promise<Chats> => ({ all: [], forYou: [] })),
}));
vi.mock('../api', async () => ({
  api: { posts, gallery, events, schedule, castings, person, chats, orgs: async () => [], pastEvents: async () => [], attendedEvents: async () => [] },
  ApiErr: (await import('../api/errors')).ApiErr,
}));
vi.mock('./session.svelte', () => ({ session: { me: { id: 1, student: {}, memberships: [{}] } }, asStudent: vi.fn(), loadMe: vi.fn(), areaOn: () => true }));
vi.mock('./ui.svelte', () => ({ close: vi.fn(), overlays: [], say: vi.fn() }));
vi.mock('../i18n/index.svelte', () => ({ t: (k: string) => k, tn: (k: string) => k, subjectOf: vi.fn(), i18n: { lang: 'en' } }));
vi.mock('../tg', () => ({ tg: { initData: '' }, haptic: {}, requestWriteAccess: vi.fn() }));
vi.mock('../stats', () => ({ count: vi.fn(), timed: vi.fn() }));
vi.mock('../../ui/burst', () => ({ burst: vi.fn() }));
vi.mock('./cache', () => ({ clearCache: vi.fn() }));
import { data, loadAfisha, loadCastings, loadChats, loadNews, loadPublicPosts, loadSchedule } from './data.svelte';
import { galleryGone, loadGallery } from './gallery';
import { personCard } from './cards';
import { toggleJoin, toggleSub } from './going';
import { asStudent, session } from './session.svelte';
import { cancelAccountRequests } from './recovery';

function deferred<T>() {
  let resolve!: (value: T) => void, reject!: (reason: Error) => void;
  const promise = new Promise<T>((ok, fail) => { resolve = ok; reject = fail; });
  return { promise, resolve, reject };
}
const post = (id: number) => ({ id, photo: null }) as Post;
const photo = (id: number, extra: Partial<AlbumPhoto> = {}): AlbumPhoto => ({ id, url: '', thumb: '', w: 1, h: 1, blur: '', canDelete: true, by: null, mine: true, ...extra });
afterEach(() => { vi.clearAllTimers(); vi.useRealTimers(); vi.clearAllMocks(); });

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

it('shares the launch chats request before and after the cold Telegram profile arrives', async () => {
  const me = session.me!, account = deferred<void>();
  const student = { ...me.student!, school: 'SITE', course: 2 };
  const result: Chats = { all: [], forYou: [], student: { school: student.school, course: student.course } };
  session.me = null;
  chats.mockResolvedValueOnce(result);
  try {
    const launch = loadChats(false, account.promise);
    expect(chats).toHaveBeenCalledOnce();
    expect(data.chats).toBeNull();
    session.me = { ...me, student };
    expect(loadChats(true)).toBe(launch);
    account.resolve();
    expect(await launch).toEqual(result);
    expect(await loadChats(true)).toEqual(result);
    expect(chats).toHaveBeenCalledOnce();
  } finally { session.me = me; }
});

it('discards a prefetched student directory when the current viewer is a guest', async () => {
  const me = session.me!, account = deferred<void>();
  const stale: Chats = { all: [{ id: 5 }] as Chats['all'], forYou: [], student: { school: 'SITE', course: 2 } };
  const publicList: Chats = { all: [], forYou: [], student: null };
  session.me = null;
  chats.mockResolvedValueOnce(stale).mockResolvedValueOnce(publicList);
  try {
    const launch = loadChats(false, account.promise);
    session.me = { ...me, student: null };
    account.resolve();
    expect(await launch).toEqual(publicList);
    expect(data.chats).toEqual(publicList);
    expect(chats).toHaveBeenCalledTimes(2);
  } finally { session.me = me; }
});

it('does not publish a chats response from before account requests were cancelled', async () => {
  const response = deferred<Chats>();
  data.chats = null;
  chats.mockReturnValueOnce(response.promise);
  const loading = loadChats();
  cancelAccountRequests();
  response.resolve({ all: [], forYou: [] });
  expect(await loading).toBeNull();
  expect(data.chats).toBeNull();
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
