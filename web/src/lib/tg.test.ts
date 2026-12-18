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
