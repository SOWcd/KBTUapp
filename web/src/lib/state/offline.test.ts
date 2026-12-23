// data.offline: what turns on the kept tickets on the Afisha and the "Offline" badge on the ticket sheet (TicketView).
import { beforeEach, expect, it, vi } from 'vitest';

const { calls } = vi.hoisted(() => ({ calls: {} as Record<string, ReturnType<typeof vi.fn>> }));
// every API call answers an empty list unless a test says otherwise
vi.mock('../api', async () => ({
  ApiErr: (await import('../api/errors')).ApiErr,
  api: new Proxy({}, { get: (_, k: string) => (calls[k] ??= vi.fn(async () => [])) }),
}));
vi.mock('./session.svelte', () => ({ session: { me: null }, loadMe: vi.fn(), areaOn: () => true, asStudent: vi.fn() }));
vi.mock('./ui.svelte', () => ({ close: vi.fn(), overlays: [], say: vi.fn() }));
vi.mock('../i18n/index.svelte', () => ({ t: (k: string) => k, tn: (k: string) => k, i18n: { lang: 'en' }, subjectOf: (s: string) => s }));
vi.mock('../tg', () => ({ tg: { initData: '' }, haptic: {}, requestWriteAccess: vi.fn() }));
vi.mock('../stats', () => ({ count: vi.fn(), timed: vi.fn() }));
vi.mock('../../ui/burst', () => ({ burst: vi.fn() }));
vi.mock('./sheets', () => ({ sheets: {} }));
vi.mock('./staffAccess.svelte', () => ({ onStaffLoss: vi.fn(), staffStill: vi.fn() }));

import { ApiErr } from '../api/errors';
import type { EventCard } from '../api';
import { data, goingPending, HELD_AFTER, loadAfisha } from './data.svelte';
import { ticketsOf } from '../offlineTickets';

beforeEach(() => { for (const k of Object.keys(calls)) delete calls[k]; data.offline = false; data.error = false; data.events = []; data.opened = []; goingPending.clear(); });
const events = () => (calls.events ??= vi.fn());

it('the events never reached the server: offline (the kept tickets, the ticket sheet\'s badge)', async () => {
  events().mockRejectedValueOnce(new ApiErr('unavailable', 'network'));
  await loadAfisha();
  expect(data.offline).toBe(true);
  expect(data.error).toBe(true);
});

it('the server answered with an error: an error, not offline (no "saved on this phone" note over a live server)', async () => {
  events().mockRejectedValueOnce(new ApiErr('unavailable'));
  await loadAfisha();
  expect(data.offline).toBe(false);
  expect(data.error).toBe(true);
});

it('the network back: the next answer clears the note', async () => {
  events().mockRejectedValueOnce(new ApiErr('unavailable', 'network'));
  await loadAfisha();
  expect(data.offline).toBe(true);
  events().mockResolvedValueOnce([]);
  await loadAfisha();
  expect(data.offline).toBe(false);
  expect(data.error).toBe(false);
});

it('only the events decide: another list failing offline leaves the Afisha online', async () => {
  (calls.posts ??= vi.fn()).mockRejectedValueOnce(new ApiErr('unavailable', 'network'));
  events().mockResolvedValueOnce([]);
  await loadAfisha();
  expect(data.offline).toBe(false);
});

it('a fresh main list cancellation supersedes an older opened ticket without dropping unlisted tickets', async () => {
  const now = Date.now() / 1000;
  const card = { id: 1, title: 'Event', startsAt: now + 3600, endsAt: null, place: 'Hall', online: false,
    status: 'published', org: { id: 2, slug: 'club', name: 'Club' }, my: { status: 'going', ticketCode: 'ABCD' } } as EventCard;
  data.opened = [card, { ...card, id: 3 }];
  events().mockResolvedValueOnce([{ ...card, my: { ...card.my, status: 'cancelled' } }]);
  await loadAfisha();
  expect(ticketsOf([...data.events, ...data.opened], now).map((t) => t.id)).toEqual([3]);
});

it('a list refresh cannot undo a pending registration while its confirmation is outstanding', async () => {
  const pending = { id: 1, my: { status: 'going', ticketCode: null }, mySanta: { wish: 'Private wishlist' } } as unknown as EventCard;
  data.opened = [pending]; goingPending.add(1);
  events().mockResolvedValueOnce([{ id: 1, my: null }]);
  await loadAfisha();
  expect(data.events[0].my).toEqual(pending.my);
  expect(data.events[0]).not.toHaveProperty('mySanta');
});

it('a network that holds the request: the kept tickets after HELD_AFTER, gone as the list lands', async () => {
  vi.useFakeTimers();
  let answer!: (e: EventCard[]) => void;
  events().mockImplementationOnce(() => new Promise<EventCard[]>((ok) => { answer = ok; }));
  const load = loadAfisha();
  await vi.advanceTimersByTimeAsync(HELD_AFTER - 1);
  expect(data.offline).toBe(false);
  await vi.advanceTimersByTimeAsync(1);
  expect(data.offline).toBe(true);
  answer([]);
  await load;
  expect(data.offline).toBe(false);
  vi.useRealTimers();
});

it('a quick answer leaves no timer behind to flip the Afisha offline later', async () => {
  vi.useFakeTimers();
  events().mockResolvedValueOnce([]);
  await loadAfisha();
  await vi.advanceTimersByTimeAsync(HELD_AFTER * 2);
  expect(data.offline).toBe(false);
  vi.useRealTimers();
});

it('an older load still held never marks the list a newer one brought as offline', async () => {
  vi.useFakeTimers();
  events().mockImplementationOnce(() => new Promise<EventCard[]>(() => {}));
  void loadAfisha();
  events().mockResolvedValueOnce([]);
  await loadAfisha();
  await vi.advanceTimersByTimeAsync(HELD_AFTER * 2);
  expect(data.offline).toBe(false);
  vi.useRealTimers();
});
