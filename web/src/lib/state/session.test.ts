import { expect, it, vi } from 'vitest';
import { loadMe, saveSwitch, session } from './session.svelte';

const { me, updateMe, tg } = vi.hoisted(() => ({ me: vi.fn(), updateMe: vi.fn(), tg: { initData: '', user: { id: 17 } as { id: number } | null } }));
vi.mock('../api', () => ({ api: { me, updateMe }, ApiErr: class extends Error {} }));
vi.mock('../tg', () => ({ tg }));
vi.mock('./cache', () => ({ clearCache: vi.fn() }));

it('loads the personal log for the verified account and clears it on revocation', async () => {
  const profile = { id: 7, tg: { id: 17 }, settings: { nDoor: true } };
  const account = { ...profile, reports: { consent: true }, recap: true };
  const entry = { event: 1, org: 2, club: 'Club', title: 'Event', date: 0, status: 'present', comment: 'Set up' };
  me.mockResolvedValueOnce({ ...account, reportLog: [entry] }).mockResolvedValueOnce(account);

  expect(await loadMe(false, true)).toBe(true);
  expect(await loadMe(true)).toBe(true);
  expect(me.mock.calls).toEqual([[true], [false]]);
  expect(session.verified).toBe(true);
  expect(session.reportLog?.entries).toEqual([entry]);
  expect(session.me).not.toHaveProperty('reportLog');

  me.mockRejectedValueOnce(new Error('offline'));
  expect(await loadMe(true)).toBe(false);
  expect(session.failed).toBe(false);
  expect(session.me?.id).toBe(7);
  me.mockClear();

  updateMe.mockResolvedValueOnce({ ...profile, settings: { nDoor: false } });
  await saveSwitch('nDoor', false);
  expect(session.me?.reports?.consent).toBe(true);
  expect(session.recap).toBe(true); // a PATCH's me doesn't carry it

  me.mockResolvedValueOnce({ ...account, reports: { consent: false } });
  await loadMe(true);
  expect(session.reportLog).toBeNull();

  me.mockResolvedValueOnce(account).mockResolvedValueOnce({ ...account, reportLog: [] });
  await loadMe(true);
  expect(me.mock.calls).toEqual([[false], [false], [true]]);
  expect(session.reportLog?.entries).toEqual([]);

  me.mockResolvedValueOnce({ ...account, tg: { id: 18 }, reportLog: [entry] });
  const told = vi.fn();
  vi.stubGlobal('dispatchEvent', (e: Event) => told(e.type));
  expect(await loadMe(true, true)).toBe(false);
  vi.unstubAllGlobals();
  expect(told).toHaveBeenCalledExactlyOnceWith('kb:revoked'); // the assistant's conversations go with it
  expect(session.revoked).toBe(true);
  expect(session.reportLog).toBeNull();
  expect(await loadMe(true)).toBe(false);
});

it('uses the browser session response to verify the account and keep the log out of the profile', async () => {
  vi.resetModules();
  tg.user = null;
  me.mockClear();
  const { loadMe, session } = await import('./session.svelte');
  const profile = { id: 7, tg: { id: 17 }, reports: { consent: true }, reportLog: [] };

  await loadMe(false, true, profile as unknown as Awaited<ReturnType<typeof import('../api').api.me>>);
  expect(me).not.toHaveBeenCalled();
  expect(session.verified).toBe(true);
  expect(session.reportLog).toEqual({ owner: 7, entries: [] });
  expect(session.me).not.toHaveProperty('reportLog');
  tg.user = { id: 17 };
});

it('never puts another account on this one\'s screens, with no storage to tell and even once its deletion waits', async () => {
  for (const deleteAt of [undefined, 1]) {
    vi.resetModules();
    vi.stubGlobal('localStorage', undefined);
    tg.user = null;
    const { loadMe, session } = await import('./session.svelte'), told = vi.fn();
    const profile = { id: 7, tg: { id: 17 }, settings: {} };
    me.mockReset().mockResolvedValueOnce({ ...profile, deleteAt }).mockResolvedValueOnce({ ...profile, deleteAt }).mockResolvedValueOnce({ ...profile, id: 8, tg: { id: 18 } });
    expect([await loadMe(), await loadMe(true)]).toEqual([true, true]);
    vi.stubGlobal('dispatchEvent', (e: Event) => told(e.type));
    expect(await loadMe(true)).toBe(false);
    vi.unstubAllGlobals();
    expect(told).toHaveBeenCalledExactlyOnceWith('kb:revoked');
    expect([session.me, session.revoked]).toEqual([null, true]);
  }
  tg.user = { id: 17 };
});

it("takes the last launch's copy off the screen when this Telegram has another account now", async () => {
  vi.resetModules();
  tg.user = { id: 17 };
  const { loadMe, session } = await import('./session.svelte');
  session.me = { id: 7, tg: { id: 17 }, student: {} } as unknown as typeof session.me; // App shows the saved copy first
  me.mockReset().mockResolvedValueOnce({ id: 9, tg: { id: 17 }, student: null, settings: {} });
  expect(await loadMe()).toBe(false);
  expect([session.me, session.revoked]).toEqual([null, true]);
});
