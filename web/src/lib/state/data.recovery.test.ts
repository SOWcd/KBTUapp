import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import type { AlbumPhoto, ClassItem, ResearchSurvey } from '../api';
import { dayNo, nowTs } from '../time';

const { research, postGalleryPhoto, galleryJpeg, deleteSchedule, ask, choose, session } = vi.hoisted(() => ({
  research: vi.fn(), postGalleryPhoto: vi.fn(), galleryJpeg: vi.fn(), deleteSchedule: vi.fn(), ask: vi.fn(), choose: vi.fn(),
  session: { me: { id: 1, tg: { id: 101 }, student: {}, memberships: [] }, verified: true, revoked: false, banned: null },
}));
vi.mock('../api', async () => ({ api: { research, postGalleryPhoto, deleteSchedule }, ApiErr: (await import('../api/errors')).ApiErr }));
vi.mock('./session.svelte', () => ({ session, asStudent: vi.fn(), loadMe: vi.fn(), areaOn: () => true }));
vi.mock('./ui.svelte', () => ({ close: vi.fn(), overlays: [], say: vi.fn() }));
vi.mock('./sheets', () => ({ sheets: { ask, choose } }));
vi.mock('./staffAccess.svelte', () => ({ onStaffLoss: vi.fn(), staffStill: vi.fn() }));
vi.mock('../i18n/index.svelte', () => ({ t: (k: string) => k, tn: (k: string) => k, subjectOf: vi.fn(), i18n: { lang: 'en' } }));
vi.mock('../tg', () => ({ tg: { initData: '' }, haptic: { tap: vi.fn(), select: vi.fn(), error: vi.fn(), ok: vi.fn() }, requestWriteAccess: vi.fn() }));
vi.mock('../stats', () => ({ count: vi.fn(), timed: vi.fn() }));
vi.mock('../../ui/burst', () => ({ burst: vi.fn() }));
vi.mock('../photoFile', () => ({ galleryJpeg }));

beforeEach(() => {
  const values = new Map<string, string>();
  vi.stubGlobal('localStorage', {
    get length() { return values.size; },
    key: (i: number) => [...values.keys()][i] ?? null,
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => { values.set(key, value); },
    removeItem: (key: string) => { values.delete(key); },
    clear: () => values.clear(),
  } satisfies Storage);
  vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:failed-upload');
  vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {});
  ask.mockResolvedValue(true);
  galleryJpeg.mockResolvedValue(new Blob());
  session.verified = true;
  session.me.id = 1;
  session.me.tg.id = 101;
});
afterEach(() => { vi.restoreAllMocks(); vi.resetAllMocks(); vi.unstubAllGlobals(); });

async function reopen(user = 1, verify = true) {
  vi.resetModules();
  const { recovery } = await import('./recovery');
  const state = { ...(await import('./data.svelte')), ...(await import('./skips')) };
  const uploads = await import('./galleryPost');
  const cache = await import('./cache');
  session.me.id = user;
  session.me.tg.id = 100 + user;
  session.verified = verify;
  if (verify) expect(recovery.verify(100 + user, user, true)).toBe(true);
  state.loadSkipped(verify ? recovery.scope() : null);
  return { recovery, state, uploads, cache };
}
const photo = (id: number, extra: Partial<AlbumPhoto> = {}): AlbumPhoto => ({ id, url: `/photo/${id}`, thumb: `/thumb/${id}`, w: 1, h: 1, blur: '', canDelete: true, by: null, mine: true, ...extra });
const snapshot = (gallery: AlbumPhoto[]) => JSON.stringify({ me: session.me, gallery });
const lesson: ClassItem = { weekday: 1, begins: '12:00', ends: '13:00', subject: 'Algorithms', room: null, teacher: null, kind: null };

it('reopens after an upload failure with completed photos only, while retry works in the original launch', async () => {
  const { state, uploads, cache, recovery } = await reopen();
  state.data.gallery = [photo(5), photo(4), photo(3), photo(2), photo(1)];
  state.data.galleryPost = { placeConsent: false };
  postGalleryPhoto.mockRejectedValue(new Error('offline'));
  await uploads.postGallery([new File(['photo'], 'photo.jpg', { type: 'image/jpeg' })]);
  expect(state.data.gallery[0]).toMatchObject({ failed: true, pending: false, url: 'blob:failed-upload' });
  await uploads.retryGallery(state.data.gallery[0]);
  expect(postGalleryPhoto).toHaveBeenCalledTimes(2);
  cache.writeCache(snapshot(cache.savedGallery(state.data.gallery)));
  const saved = recovery.read<{ gallery: AlbumPhoto[] }>(recovery.scope(), 'snapshot', 60_000)!;
  expect(saved.gallery.map((p) => p.id)).toEqual([5, 4, 3, 2]);

  const reopened = await reopen(1, false);
  expect(reopened.cache.readCache(101)?.gallery).toEqual(saved.gallery);
});

it('discards failed and pending tiles in older saved galleries on reopening', async () => {
  const { cache } = await reopen();
  cache.writeCache(snapshot([photo(-1, { failed: true }), photo(-2, { pending: true }), photo(3)]));
  const reopened = await reopen(1, false);
  expect(reopened.cache.readCache(101)?.gallery).toEqual([photo(3)]);
});

it('does not start the upload or ask about photo locations without Gallery posting permission', async () => {
  const { state, uploads } = await reopen();
  await uploads.postGallery([new File(['photo'], 'photo.jpg', { type: 'image/jpeg' })]);
  expect(choose).not.toHaveBeenCalled();
  expect(postGalleryPhoto).not.toHaveBeenCalled();
  expect(state.data.gallery).toEqual([]);
});

it('dismisses the location question without posting, and asks again on the next selection', async () => {
  const { state, uploads } = await reopen();
  state.data.galleryPost = { placeConsent: null };
  const photo = new File(['photo'], 'photo.jpg', { type: 'image/jpeg' });
  choose.mockResolvedValueOnce(null).mockResolvedValueOnce(false);
  postGalleryPhoto.mockRejectedValue(new Error('offline'));

  await uploads.postGallery([photo]);
  expect(postGalleryPhoto).not.toHaveBeenCalled();
  expect(state.data.gallery).toEqual([]);

  await uploads.postGallery([photo]);
  expect(choose).toHaveBeenCalledTimes(2);
  expect(postGalleryPhoto).toHaveBeenCalledWith(expect.any(Blob), undefined, 'place1-no');
});

it.each(['denied', 'checking'] as const)('does not send a batch if posting permission becomes %s during encoding', async (permission) => {
  const { state, uploads } = await reopen();
  const photo = new File(['photo'], 'photo.jpg', { type: 'image/jpeg' });
  let done!: (body: Blob) => void;
  galleryJpeg.mockImplementationOnce(() => new Promise<Blob>((resolve) => { done = resolve; }));
  state.data.galleryPost = { placeConsent: false };

  const posting = uploads.postGallery([photo, photo]);
  await vi.waitFor(() => expect(galleryJpeg).toHaveBeenCalledTimes(1));
  state.data.galleryPost = permission === 'denied' ? null : undefined;
  done(new Blob());
  await posting;
  expect(postGalleryPhoto).not.toHaveBeenCalled();
  if (permission === 'denied') {
    expect(state.data.gallery).toEqual([]);
  } else {
    expect(state.data.gallery).toHaveLength(2);
    expect(state.data.gallery.every((p) => p.failed && !p.pending)).toBe(true);
    state.data.galleryPost = { placeConsent: false };
    postGalleryPhoto.mockRejectedValue(new Error('offline'));
    await uploads.retryGallery(state.data.gallery[0]);
    expect(postGalleryPhoto).toHaveBeenCalledTimes(1);
  }
});

it('drops unowned skips, restores only the verified account, and never skips a class for the next account', async () => {
  localStorage.setItem('kb-skip', JSON.stringify([`${dayNo(nowTs())}|12:00|Algorithms`]));
  let app = await reopen();
  const key = app.state.classKey(dayNo(nowTs()), lesson);
  expect(localStorage.getItem('kb-skip')).toBeNull();
  expect(app.state.skipped.size).toBe(0);
  await app.state.skipClass(key, lesson);
  expect(app.state.skipped.has(key)).toBe(true);

  app = await reopen(1, false);
  expect(app.state.skipped.size).toBe(0);
  expect(app.recovery.verify(101, 1, true)).toBe(true);
  app.state.loadSkipped(app.recovery.scope());
  expect([...app.state.skipped]).toEqual([key]);

  app = await reopen(2);
  expect(app.state.skipped.has(key)).toBe(false);
  expect(localStorage.getItem('kb-skip')).toBeNull();
});

it('keeps a skip when the week comes in another language too', async () => {
  const { state } = await reopen(), day = dayNo(nowTs());
  const en = { ...lesson, names: { en: 'Algorithms' } }, both = { ...lesson, subject: 'Algorithms (ru)', names: { en: 'Algorithms', ru: 'Algorithms (ru)' } };
  expect(state.classKey(day, both)).toBe(state.classKey(day, en));
});

it('drops past skips and clears the owned record when the schedule is deleted', async () => {
  const app = await reopen();
  const today = app.state.classKey(dayNo(nowTs()), lesson), yesterday = app.state.classKey(dayNo(nowTs()) - 1, lesson);
  app.recovery.write(app.recovery.scope(), 'kb-skip', JSON.stringify([yesterday, today, null]));
  app.state.loadSkipped(app.recovery.scope());
  expect([...app.state.skipped]).toEqual([today]);
  deleteSchedule.mockResolvedValue(undefined);
  await app.state.dropSchedule();
  expect(app.state.skipped.size).toBe(0);
  expect((await reopen()).state.skipped.size).toBe(0);
});

it('does not save a pending skip confirmation after the account is revoked', async () => {
  const app = await reopen();
  let confirm!: (yes: boolean) => void;
  ask.mockImplementationOnce(() => new Promise<boolean>((done) => { confirm = done; }));
  const key = app.state.classKey(dayNo(nowTs()), lesson);
  const skipping = app.state.skipClass(key, lesson);
  app.recovery.invalidate();
  app.state.loadSkipped(null);
  confirm(true);
  await skipping;
  expect(app.state.skipped.has(key)).toBe(false);
});

it('still skips classes in memory when storage is blocked', async () => {
  vi.stubGlobal('localStorage', { getItem() { throw new Error('blocked'); } });
  const app = await reopen();
  expect(app.recovery.scope()).toBeNull();
  const key = app.state.classKey(dayNo(nowTs()), lesson);
  await app.state.skipClass(key, lesson);
  expect(app.state.skipped.has(key)).toBe(true);
  await app.state.skipClass(key, lesson);
  expect(app.state.skipped.has(key)).toBe(false);
});

it('keeps research in the shared data owner and drops a late response after the account changes', async () => {
  const { state } = await reopen();
  let finish!: (surveys: ResearchSurvey[]) => void;
  research.mockReturnValueOnce(new Promise<ResearchSurvey[]>((resolve) => { finish = resolve; }));
  const old = state.loadResearch();
  session.me.id = 2;
  state.resetResearch();
  research.mockResolvedValueOnce([]);
  await state.loadResearch();
  finish([{ slug: 'old-account' } as ResearchSurvey]); await old;
  expect(state.data.research).toEqual([]);
  expect(state.data.researchFailed).toBe(false);
  state.resetResearch();
  expect(state.data.research).toBeNull();
});
