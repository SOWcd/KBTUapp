// iOS's keyboard is guessed at the tap (its report comes late): the guess, the real height taking over, no report at all.
import { beforeEach, expect, it, vi } from 'vitest';

vi.useFakeTimers();
const on: Record<string, ((e: object) => void)[]> = {};
const listen = (k: string, f: (e: object) => void) => (on[k] ??= []).push(f);
const fire = (k: string, e: object = {}) => on[k]?.forEach((f) => f(e));
const vv = { height: 812, width: 375, offsetTop: 0, addEventListener: (k: string, f: () => void) => listen(`vv:${k}`, f) };
const field = { matches: () => true, closest: () => null, parentElement: null };
const css: Record<string, string> = {};
let searching = false;
const style = { setProperty: (k: string, v: string) => { css[k] = v; }, removeProperty: (k: string) => { delete css[k]; } };
const doc = { activeElement: null as unknown, documentElement: { style, hasAttribute: (k: string) => k === 'data-search' && searching }, body: {} };
const store: Record<string, string> = {};
vi.stubGlobal('document', doc);
vi.stubGlobal('localStorage', { getItem: (k: string) => store[k] ?? null, setItem: (k: string, v: string) => (store[k] = v) });
vi.stubGlobal('window', { visualViewport: vv, setTimeout, addEventListener: listen });
for (const [k, v] of Object.entries({ innerHeight: 812, innerWidth: 375, scrollY: 0, addEventListener: listen, scrollTo: () => {}, getComputedStyle: () => ({ overflowY: 'visible' }) }))
  vi.stubGlobal(k, v);
const safe = { bottom: 0 }; // what Telegram says of the home bar's strip
vi.mock('../tg', () => ({ onIos: true, on: (k: string, f: () => void) => listen(`tg:${k}`, f), tgTry: (f: (w: unknown) => void) => f({ safeAreaInset: safe }) }));
const { keyboard, roomAbove } = await import('./keyboard.svelte');

async function tap() { fire('pointerdown'); doc.activeElement = field; fire('focusin'); await Promise.resolve(); }
async function blur() { doc.activeElement = null; fire('focusout'); await Promise.resolve(); vv.height = 812; fire('vv:resize'); }
beforeEach(() => blur());

it('rises at the tap, then the real height takes over', async () => {
  await tap();
  expect(keyboard.h).toBe(336); // the first-run guess for a 375 pt phone
  vv.height = 812 - 200; fire('vv:resize'); // a part of the rise: never pulls the guess down
  expect(keyboard.h).toBe(336);
  vv.height = 812 - 301; fire('vv:resize');
  vi.advanceTimersByTime(500);
  expect(keyboard.h).toBe(301);
  await blur();
  expect(keyboard.h).toBe(0);
  await tap();
  expect(keyboard.h).toBe(301); // remembered
});

it('no report ever comes: the guess holds while the field has the focus', async () => {
  await tap();
  vi.advanceTimersByTime(5000);
  expect(keyboard.h).toBe(301); // a field too high beats a field under the keyboard
  await blur();
  expect(keyboard.h).toBe(0);
});

it('a mouse pressed on a button: the keyboard stays until the click is through', async () => {
  await tap();
  fire('pointerdown', { pointerType: 'mouse' });
  doc.activeElement = null; fire('focusout'); await Promise.resolve();
  expect(keyboard.h).toBe(301);
  fire('pointerup');
  expect(keyboard.h).toBe(301); // the click comes right after it
  vi.advanceTimersByTime(0);
  expect(keyboard.h).toBe(0);
});

it('the root hears of the keyboard only while the bar searches: set there, it restyles the whole app', async () => {
  await tap();
  expect(keyboard.h).toBe(301);
  expect(css['--keyboard-h']).toBeUndefined();
  await blur();
  searching = true;
  await tap();
  expect(css['--keyboard-h']).toBe('301px');
  searching = false; // the search closes before its field lets go
  await blur();
  expect(css['--keyboard-h']).toBeUndefined();
});

it("a short sheet's room to rise is its max-height less its height, whatever the computed style says", () => {
  // a panel 200 tall whose max-height (calc(100% - 58px) in a box of 812) lets it grow to 754
  const style = { height: '' };
  const panel = { style, get offsetHeight() { return style.height ? Math.min(parseFloat(style.height), 754) : 200; } } as unknown as HTMLElement;
  expect(roomAbove(panel)).toBe(554);
  expect(style.height).toBe(''); // left as it was
  style.height = '754px'; // a tall one: no room
  expect(roomAbove(panel)).toBe(0);
  expect(style.height).toBe('754px');
});

it("the home bar's strip is held while the keyboard is up: Telegram says 0 then, and gives it back late", async () => {
  const say = (px: number) => { safe.bottom = px; fire('tg:safeAreaChanged'); };
  say(34);
  expect(css['--safe-hold']).toBeUndefined(); // no field: Telegram's word as it is
  await tap();
  say(0);
  expect(css['--safe-hold']).toBe('34px');
  await blur();
  expect(css['--safe-hold']).toBe('34px'); // the keyboard is going: the bar it uncovers stands where it rests
  say(34);
  expect(css['--safe-hold']).toBeUndefined();
  vi.spyOn(performance, 'now').mockReturnValue(performance.now() + 1000);
  say(0); // long after any field: a real change (full screen, a turn)
  expect(css['--safe-hold']).toBeUndefined();
  vi.restoreAllMocks();
});
