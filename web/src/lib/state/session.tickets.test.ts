// The door's kept tickets (lib/offlineTickets.ts) and how a session ends: an expired Telegram sign-in is still the same
// person and keeps them; signing out, a withdrawn browser session, another account on this phone and a ban drop them at once.
import { beforeEach, expect, it, vi } from 'vitest';

const h = vi.hoisted(() => {
  // the session listens for its end at import: a window that can hear it
  const bus = new EventTarget();
  Object.assign(globalThis, { window: globalThis, addEventListener: bus.addEventListener.bind(bus), dispatchEvent: bus.dispatchEvent.bind(bus) });
  return { store: new Map<string, string>(), me: vi.fn(), tg: { initData: '', user: null as { id: number } | null } };
});
vi.mock('../api', () => ({ api: { me: h.me, updateMe: vi.fn() }, ApiErr: class extends Error {} }));
vi.mock('../tg', () => ({ tg: h.tg, inTelegram: false }));
vi.mock('./cache', () => ({ clearCache: vi.fn() }));
vi.mock('./data.svelte', () => ({ data: { orgs: [] } }));
vi.mock('../i18n/index.svelte', () => ({ t: (k: string) => k, i18n: { lang: 'en' } }));

const ticket = { id: 1, title: 'Made-up event', startsAt: Math.floor(Date.now() / 1000) + 3600, endsAt: null, place: 'Hall', online: false, code: 'AB12', look: 'kbtu', logo: null };

beforeEach(() => {
  h.store.clear();
  const store = h.store;
  vi.stubGlobal('document', { visibilityState: 'hidden' });
  vi.stubGlobal('localStorage', {
    get length() { return store.size; }, key: (i: number) => [...store.keys()][i] ?? null,
    getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => { store.set(k, v); }, removeItem: (k: string) => { store.delete(k); },
  });
});

/** A launch of the app: Telegram's (initData) or the browser's ('') */
async function launch(tgId: number, initData: string) {
  vi.resetModules();
  Object.assign(h.tg, { initData, user: initData ? { id: tgId } : null });
  const [session, kept] = await Promise.all([import('./session.svelte'), import('../offlineTickets')]);
  const { recovery, TICKETS } = await import('./recovery');
  return { ...session, kept: () => kept.keptTickets(tgId), keep: () => recovery.write(recovery.scope(), TICKETS, JSON.stringify([ticket])) };
}
async function signedIn(tgId: number, user: number, initData = 'auth_date=1') {
  const app = await launch(tgId, initData);
  h.me.mockResolvedValueOnce({ id: user, tg: { id: tgId }, settings: {} });
  expect(await app.loadMe()).toBe(true);
  app.keep();
  expect(app.kept()).toHaveLength(1);
  return app;
}

it('an expired Telegram sign-in keeps the tickets, on the screen and at the next launch', async () => {
  const app = await signedIn(17, 7);
  dispatchEvent(new Event('kb:initExpired'));
  expect(app.session.revoked).toBe(true);
  expect(app.kept()).toHaveLength(1);
  expect((await launch(17, 'auth_date=2')).kept()).toHaveLength(1);
});

it('signing out drops them at once', async () => {
  const app = await signedIn(17, 7);
  dispatchEvent(new Event('kb:signedOut'));
  expect(app.kept()).toEqual([]);
  expect((await launch(17, 'auth_date=2')).kept()).toEqual([]);
});

it('a withdrawn browser session drops them at once', async () => {
  const app = await signedIn(17, 7, '');
  dispatchEvent(new Event('kb:web-session-ended'));
  expect(app.kept()).toEqual([]);
  expect((await launch(17, '')).kept()).toEqual([]);
});

it('another account on this phone never sees them, and its sign-in drops them', async () => {
  await signedIn(17, 7);
  expect((await launch(18, 'auth_date=2')).kept()).toEqual([]); // another Telegram user
  const other = await launch(17, 'auth_date=3'); // the same Telegram, now another account
  h.me.mockResolvedValueOnce({ id: 9, tg: { id: 17 }, settings: {} });
  await other.loadMe();
  expect(other.kept()).toEqual([]);
  expect((await launch(17, 'auth_date=4')).kept()).toEqual([]);
});

it('a ban drops them at once', async () => {
  const app = await signedIn(17, 7);
  dispatchEvent(new CustomEvent('kb:banned', { detail: { reason: null, contact: null } }));
  expect(app.kept()).toEqual([]);
  expect((await launch(17, 'auth_date=2')).kept()).toEqual([]);
});
