// The generic error toast is counted against the screen on top; any other toast isn't.
import { expect, it, vi } from 'vitest';

vi.stubGlobal('document', { hidden: false, addEventListener: () => {}, documentElement: { dataset: {} } });
const count = vi.hoisted(() => vi.fn());
vi.mock('../stats', () => ({ count, timed: () => {}, acted: { fn: null } }));
vi.mock('../tg', () => ({ haptic: {}, tg: {}, onShareBusy: () => {} }));
vi.mock('./theme.svelte', () => ({ switching: () => null }));
vi.mock('../i18n/index.svelte', () => ({ t: (k: string) => k }));
const { open, close, say, ui } = await import('./ui.svelte');

it('counts the error toast per screen', () => {
  ui.tab = 'forum';
  say('fine');
  expect(count).not.toHaveBeenCalled();
  say('common.error');
  expect(count).toHaveBeenLastCalledWith('err.tab.forum');
  const sheet = {} as never;
  const id = open(sheet, {}, 'sheet.event');
  expect(count).toHaveBeenLastCalledWith('sheet.event');
  say('common.error');
  expect(count).toHaveBeenLastCalledWith('err.sheet.event');
  close(id);
  say('common.error');
  expect(count).toHaveBeenLastCalledWith('err.tab.forum');
});

it('leaving a club closes its whole stack and lands on the Clubs list', async () => {
  const { overlays, toClubs } = await import('./ui.svelte');
  ui.tab = 'club'; ui.club = 7;
  open({} as never, {}); open({} as never, {}); // Studio, Team over it
  toClubs();
  expect(overlays.every((o) => o.closing)).toBe(true);
  expect([ui.tab, ui.club]).toEqual(['club', null]);
});

it('a bare error toast right after a failed call says why and what to do', async () => {
  const { lastFail, failKey, kindOf, ApiErr } = await import('../api/errors');
  const { toast } = await import('./ui.svelte');
  ui.tab = 'forum';
  lastFail.kind = 'network'; lastFail.at = Date.now();
  say('common.error');
  expect(toast.text).toBe('common.offline');
  expect(count).toHaveBeenLastCalledWith('err.tab.forum'); // still counted as an error
  lastFail.kind = 'server'; lastFail.at = Date.now() - 10_000; // long ago: not this toast's cause
  say('common.error');
  expect(toast.text).toBe('common.error');
  expect(failKey(kindOf(new ApiErr('unavailable', 'network')))).toBe('common.offline');
  expect(failKey(kindOf(new ApiErr('conflict', undefined, {}, 502)))).toBe('common.server');
  expect(failKey(kindOf(new ApiErr('forbidden', 'init_data')))).toBe('common.expired');
  expect(failKey(kindOf(new ApiErr('forbidden', 'consent')))).toBeNull(); // the consent sheet answers it
  expect(failKey(kindOf(new ApiErr('full')))).toBeNull(); // only its screen knows what is full
  expect(failKey(kindOf(new Error('x')))).toBeNull();
});
