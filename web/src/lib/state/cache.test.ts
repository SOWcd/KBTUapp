import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import type { AlbumPhoto } from '../api';

vi.mock('../tg', () => ({ tg: { initData: 'test', user: { id: 101 } } }));

beforeEach(() => {
  vi.resetModules();
  vi.useFakeTimers();
  vi.setSystemTime(new Date('2030-01-01T00:00:00Z'));
  const values = new Map<string, string>();
  vi.stubGlobal('localStorage', {
    get length() { return values.size; }, key: (i: number) => [...values.keys()][i] ?? null,
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => { values.set(key, value); },
    removeItem: (key: string) => { values.delete(key); }, clear: () => values.clear(),
  } satisfies Storage);
});
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

const snapshot = (tg = 101) => JSON.stringify({ me: { id: 1, tg: { id: tg } }, events: [], orgs: [], schedule: [], posts: [] });
async function app() {
  return { ...await import('./cache'), ...await import('./recovery') };
}

it('restores only the launch account before verification and checks the snapshot owner too', async () => {
  let a = await app();
  a.recovery.verify(101, 1);
  a.writeCache(snapshot());
  vi.resetModules(); a = await app();
  expect(a.recovery.scope()).toBeNull();
  expect(a.readCache()?.me?.tg.id).toBe(101);
  expect(a.readCache(202)).toBeNull();
  a.recovery.verify(101, 1);
  a.writeCache(snapshot(202));
  expect(a.readCache()).toBeNull();
});

it('expires the snapshot exactly at its retention limit', async () => {
  const a = await app();
  a.recovery.verify(101, 1); a.writeCache(snapshot());
  vi.advanceTimersByTime(a.DRAFT_AGE - 1);
  expect(a.readCache()).not.toBeNull();
  vi.advanceTimersByTime(1);
  expect(a.readCache()).toBeNull();
});

it('does not revive a revoked account through an old writer or a new launch', async () => {
  const old = await app();
  old.recovery.verify(101, 1); old.writeCache(snapshot());
  old.recovery.invalidate(); old.writeCache(snapshot());
  expect(old.readCache()).toBeNull();
  vi.resetModules();
  const fresh = await app();
  fresh.recovery.verify(202, 2); fresh.writeCache(snapshot(202));
  expect(fresh.readCache(202)?.me?.tg.id).toBe(202);
  old.clearCache(); old.writeCache(snapshot());
  expect(fresh.readCache(202)?.me?.tg.id).toBe(202);
  expect(fresh.readCache(101)).toBeNull();
});

it('clears only the snapshot and tolerates corrupt or unavailable storage', async () => {
  const a = await app();
  a.recovery.verify(101, 1); a.writeCache(snapshot());
  a.recovery.write(a.recovery.scope(), 'draft', JSON.stringify('keep'));
  a.clearCache();
  expect(a.readCache()).toBeNull();
  expect(a.recovery.read(a.recovery.scope(), 'draft', a.DRAFT_AGE)).toBe('keep');
  localStorage.setItem(a.recovery.scope() + 'snapshot', '{broken');
  expect(a.readCache()).toBeNull();
  vi.stubGlobal('localStorage', { getItem() { throw new Error('blocked'); } });
  expect(a.readCache()).toBeNull();
  expect(() => a.writeCache(snapshot())).not.toThrow();
  expect(() => a.clearCache()).not.toThrow();
});

it('keeps at most four completed gallery items without changing the live list', async () => {
  const { savedGallery } = await app();
  const photos = [
    { id: -1, pending: true }, { id: -2, failed: true },
    ...[1, 2, 3, 4, 5].map((id) => ({ id })),
  ] as AlbumPhoto[];
  expect(savedGallery(photos).map((p) => p.id)).toEqual([1, 2, 3, 4]);
  expect(photos.map((p) => p.id)).toEqual([-1, -2, 1, 2, 3, 4, 5]);
});

it.each(['null', '{}', '{"me":null}', '{"me":{}}', '{"me":{"tg":null}}'])(
  'ignores a valid JSON snapshot with no account identity: %s', async (json) => {
    const a = await app(); a.recovery.verify(101, 1); a.writeCache(json);
    expect(a.readCache()).toBeNull();
  });

it('opens on the copy alone only when it says the policy gate is not due', async () => {
  const { policySettled } = await app(), { CONSENT_VERSION } = await import('../legal');
  type Me = NonNullable<Parameters<typeof policySettled>[0]['me']>;
  const settled = (me: object | null, policy?: string) => policySettled({ me: me as Me | null, policy });
  const student = {};
  expect(settled({ student, consentAccepted: true }, CONSENT_VERSION)).toBe(true);
  expect(settled({ student, consentAccepted: true, consentNow: CONSENT_VERSION })).toBe(true); // a copy from before `policy`
  expect(settled({ student: null })).toBe(true);
  expect(settled({ student, deleteAt: 1 }, 'old')).toBe(true);
  expect(settled({ student, consentAccepted: true }, 'old')).toBe(false);
  expect(settled({ student, consentAccepted: true })).toBe(false);
  expect(settled({ student, consentAccepted: false }, CONSENT_VERSION)).toBe(false);
  expect(settled(null)).toBe(false);
});
