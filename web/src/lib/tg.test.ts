import { expect, it, vi } from 'vitest';
import { startedIn } from './tg';

it("the phone's own back swipe ends only what our Back started", () => {
  const timeline = {} as DocumentTimeline;
  vi.stubGlobal('document', { timeline });
  const a = (startTime: number | null, over = {}) => ({ timeline, playState: 'running', startTime, effect: { getComputedTiming: () => ({ endTime: 320 }) }, ...over }) as unknown as Animation;
  expect(startedIn(a(100), 100)).toBe(true);
  expect(startedIn(a(null), 100)).toBe(true); // not started yet: its first frame is to come
  expect(startedIn(a(99), 100)).toBe(false);
  expect(startedIn(a(100, { playState: 'paused' }), 100)).toBe(false);
  expect(startedIn(a(100, { timeline: {} }), 100)).toBe(false); // scroll-driven
  expect(startedIn(a(100, { effect: { getComputedTiming: () => ({ endTime: Infinity }) } }), 100)).toBe(false);
  vi.unstubAllGlobals();
});

it("outside Telegram every page has its own history entry, and the phone's Back closes one", async () => {
  vi.resetModules();
  // a history of our own: go() lands a task later, as the browser's does
  const stack: unknown[] = [null];
  let at = 0, pop = (_: { state: unknown }) => {};
  const go = vi.fn((by: number) => { setTimeout(() => { at += by; pop({ state: stack[at] }); }); });
  const pushState = vi.fn((state: unknown) => { stack.splice(++at, Infinity, state); });
  vi.stubGlobal('history', { get state() { return stack[at]; }, go, pushState });
  vi.stubGlobal('addEventListener', (kind: string, cb: typeof pop) => { if (kind === 'popstate') pop = cb; });
  const { backButton } = await import('./tg');
  const settle = () => new Promise((r) => setTimeout(r, 20));
  let pages = 0, stays = false;
  const show = (n: number) => { pages = n; if (n) backButton.show(n); else backButton.hide(); };
  backButton.onClick(() => { if (!stays) show(pages - 1); });

  show(1); show(2); show(3);
  expect([at, pushState.mock.calls.length]).toEqual([3, 3]);
  go(-1); await settle(); // the phone's Back: one page, and no step of ours after it
  expect([pages, at, go.mock.calls.length]).toEqual([2, 2, 1]);
  stays = true; go(-1); await settle(); // a sheet with typed text stays: forward to its entry, nothing pushed
  expect([pages, at, pushState.mock.calls.length]).toEqual([2, 2, 3]);
  stays = false; go(1); await settle(); // the phone's Forward opens nothing
  expect([pages, at]).toEqual([2, 2]);
  show(0); await settle(); // closed by our own pill: their entries go too
  expect(at).toBe(0);
  vi.unstubAllGlobals();
});

it("the capsule waits for Telegram's \"Close\": counted from full screen, else from the page's start", async () => {
  vi.resetModules();
  let now = 400;
  const heard: (() => void)[] = [];
  const app = { initData: 'x', platform: 'ios', isFullscreen: false, isVersionAtLeast: () => true, ready() {}, expand() {}, requestFullscreen() {},
    onEvent: (e: string, cb: () => void) => { if (e === 'fullscreenChanged') heard.push(cb); }, offEvent() {} };
  vi.stubGlobal('window', { Telegram: { WebApp: app } });
  vi.stubGlobal('location', { search: '' });
  vi.stubGlobal('performance', { now: () => now });
  const { boot, closeIn } = await import('./tg');
  boot('#000');
  expect(closeIn()).toBe(2400); // no word yet (an old Telegram, or full screen from the start)
  now = 900; app.isFullscreen = true; for (const cb of heard) cb();
  expect(closeIn()).toBe(2800);
  now = 2000; for (const cb of heard) cb(); // out and in again by hand: the button has its word already
  expect(closeIn()).toBe(1700);
  vi.unstubAllGlobals();
});

it.each([false, true])('old Telegram hands downloads to its link API (Safari supported: %s)', async (safari) => {
  vi.resetModules();
  const openLink = vi.fn();
  vi.stubGlobal('window', { Telegram: { WebApp: { initData: 'x', platform: 'ios', openLink,
    isVersionAtLeast: (v: string) => safari && v === '7.6' } } });
  vi.stubGlobal('location', { search: '' });
  try {
    const { downloadFile } = await import('./tg');
    expect(await downloadFile('https://x.kz/f.csv', 'f.csv')).toBe(true);
    expect(openLink.mock.calls).toEqual([safari ? ['https://x.kz/f.csv', { try_browser: 'safari' }] : ['https://x.kz/f.csv']]);
  } finally { vi.unstubAllGlobals(); }
});

it('modern Telegram keeps its download confirmation result', async () => {
  vi.resetModules();
  const openLink = vi.fn(), download = vi.fn((_opts, done) => done(false));
  vi.stubGlobal('window', { Telegram: { WebApp: { initData: 'x', platform: 'ios', openLink, downloadFile: download, isVersionAtLeast: () => true } } });
  vi.stubGlobal('location', { search: '' });
  try {
    const { downloadFile } = await import('./tg');
    expect(await downloadFile('https://x.kz/f.csv', 'f.csv')).toBe(false);
    expect(download.mock.calls[0][0]).toEqual({ url: 'https://x.kz/f.csv', file_name: 'f.csv' });
    expect(openLink).not.toHaveBeenCalled();
  } finally { vi.unstubAllGlobals(); }
});
