import { afterEach, expect, it, vi } from 'vitest';
import { writeCache } from './cache';

const { loads, loadMe, session } = vi.hoisted(() => ({
  loads: Object.fromEntries(['loadMc', 'loadAfisha', 'loadAppeals', 'loadAsks', 'loadCredits', 'loadFriends', 'loadHelpq',
    'loadInbox', 'loadLibrary', 'loadMeetups', 'loadMeetupSetup', 'loadMyCard', 'loadNews', 'loadRegistry',
    'loadResearch', 'loadResearchRequests', 'loadStudio', 'loadTeam', 'loadVol', 'retryRegistrationReads']
    .map((name) => [name, vi.fn()])),
  loadMe: vi.fn(),
  session: { boardKnown: true, banned: null as object | null, revoked: false, channel: false,
    me: { student: {} as object | null, memberships: [{ org: { id: 1 }, role: 'president', rights: ['events'] }] } },
}));
vi.mock('svelte', () => ({ onMount: vi.fn() }));
vi.mock('../perms', () => ({ may: (m: { rights: string[] }, r: string) => m.rights.includes(r) }));
vi.mock('../tg', () => ({ on: vi.fn(), tg: { user: { language_code: 'ru' } } }));
vi.mock('./cache', () => ({ savedGallery: vi.fn(), writeCache: vi.fn() }));
vi.mock('./data.svelte', () => ({ ...loads, canAskRating: () => true, data: { cachedRatings: [] } }));
vi.mock('./lists', () => loads);
vi.mock('./mc.svelte', () => loads);
vi.mock('./staffData', () => loads);
vi.mock('./session.svelte', () => ({ loadMe, session }));
vi.mock('./ui.svelte', () => ({ ui: { club: 1 } }));
vi.mock('../offlineTickets', () => ({ keepTickets: vi.fn() }));
vi.mock('./medalRanking.svelte', () => ({ loadMedalRanking: vi.fn() }));
import { keepLaunchCopy, loadMine } from './keep.svelte';
import { data } from './data.svelte';
import { keepTickets } from '../offlineTickets';

afterEach(() => {
  vi.clearAllMocks(); vi.useRealTimers(); vi.unstubAllGlobals();
  session.boardKnown = true; session.banned = null; session.revoked = false; session.me.student = {};
  session.me.memberships = [{ org: { id: 1 }, role: 'president', rights: ['events'] }];
});

function returning() {
  vi.useFakeTimers();
  const document = { hidden: true };
  vi.stubGlobal('document', document);
  const { visibility } = keepLaunchCopy(() => false);
  visibility();
  vi.advanceTimersByTime(31_000);
  document.hidden = false;
  visibility();
}

it('refreshes Afisha immediately and waits for current memberships before private reads', async () => {
  let finish!: (ok: boolean) => void;
  loadMe.mockReturnValueOnce(new Promise<boolean>((r) => { finish = r; }));
  returning();
  expect(loads.loadAfisha).toHaveBeenCalledOnce();
  expect(loads.loadStudio).not.toHaveBeenCalled();
  expect(loads.loadTeam).not.toHaveBeenCalled();
  expect(loads.loadMeetupSetup).not.toHaveBeenCalled();
  expect(loads.loadInbox).not.toHaveBeenCalled();

  session.me.memberships = [{ org: { id: 2 }, role: 'president', rights: ['events'] }];
  finish(true);
  await Promise.resolve();
  expect(loads.loadStudio.mock.calls).toEqual([[2]]);
  expect(loads.loadTeam.mock.calls).toEqual([[2]]);
  expect(loads.loadMeetupSetup.mock.calls).toEqual([[2]]);
  expect(loads.loadInbox).toHaveBeenCalledOnce();
});

it.each(['left', 'failed', 'banned', 'revoked'])('skips private club reads when the account has %s', async (why) => {
  loadMe.mockImplementationOnce(async () => {
    if (why === 'left') session.me.memberships = [];
    if (why === 'banned') session.banned = {};
    if (why === 'revoked') session.revoked = true;
    return why !== 'failed';
  });
  returning();
  await Promise.resolve();
  expect(loads.loadStudio).not.toHaveBeenCalled();
  expect(loads.loadTeam).not.toHaveBeenCalled();
  expect(loads.loadMeetupSetup).not.toHaveBeenCalled();
  if (why !== 'left') expect(loads.loadInbox).not.toHaveBeenCalled();
});

it.each(['cached', 'guest', 'banned', 'revoked'])('does not preload private data for a %s account', (why) => {
  if (why === 'cached') session.boardKnown = false;
  if (why === 'guest') session.me.student = null;
  if (why === 'banned') session.banned = {};
  if (why === 'revoked') session.revoked = true;
  loadMine();
  expect(Object.values(loads).every((f) => f.mock.calls.length === 0)).toBe(true);
});

it.each(['banned', 'revoked'])('does not refresh a known %s account on return or reconnection', (why) => {
  if (why === 'banned') session.banned = {};
  else session.revoked = true;
  returning();
  keepLaunchCopy(() => false).online();
  expect(loadMe).not.toHaveBeenCalled();
  expect(Object.values(loads).every((f) => f.mock.calls.length === 0)).toBe(true);
});

it('the tickets on the phone are replaced only by a list the server gave this launch', async () => {
  vi.stubGlobal('document', { hidden: true });
  Object.assign(session, { verified: true });
  Object.assign(data, { events: [], opened: [], galleryAlbums: [], studio: {}, team: {}, eventsLive: false });
  keepLaunchCopy(() => true).visibility();
  await vi.dynamicImportSettled();
  expect(keepTickets).not.toHaveBeenCalled(); // /api/me answered, the events still on their way
  data.eventsLive = true;
  keepLaunchCopy(() => true).visibility();
  await vi.dynamicImportSettled();
  expect(keepTickets).toHaveBeenCalledOnce();
});

it('persists the prompt without the registration details or check-in time', () => {
  vi.stubGlobal('document', { hidden: true });
  Object.assign(session, { verified: true });
  Object.assign(data, { galleryAlbums: [], studio: {}, team: {}, eventsLive: false, myPast: [{
    id: 4, title: 'Example event', status: 'published', startsAt: 1, endsAt: 2,
    my: { checkedInAt: 123, ticketCode: 'TEST', note: 'Example note' }, friends: [{ id: 9 }],
  }] });
  try {
    keepLaunchCopy(() => true).visibility();
    const json = vi.mocked(writeCache).mock.lastCall![0];
    expect(JSON.parse(json).ratings).toEqual([{
      id: 4, title: 'Example event', status: 'published', startsAt: 1, endsAt: 2, my: { checkedInAt: true },
    }]);
  } finally { data.myPast = null; }
});
