// A move as a film: the page's clock and every animation stand still and are stepped by hand, one picture a step.
// Exact places for every frame; what it cannot show is real pace (e2e/map-motion.spec.ts films the campus map with it;
// e2e/shell-motion.spec.ts measures pace apart).
import type { Page } from '@playwright/test';

/** From here every animation is held where it starts and moved by hand; timers and frames run on the stepped clock.
 *  Gives the step: so many ms of the page's own time. */
export async function held(page: Page): Promise<(ms: number) => Promise<void>> {
  await page.evaluate(() => {
    const seen = new Map<Animation, number>(), gated = new Set<Animation>();
    // a move its owner holds back and lets go itself (the map's turn waits for the new plan) stands here until then
    const { play, pause } = Animation.prototype;
    Animation.prototype.pause = function () { if (seen.has(this)) gated.add(this); else pause.call(this); };
    Animation.prototype.play = function () { if (seen.has(this)) gated.delete(this); else play.call(this); };
    // endless ones (a ring's ripple) run on; one WebKit won't hold is left alone
    const hold = (a: Animation) => {
      if (seen.has(a)) return;
      seen.set(a, -1);
      try { if (Number.isFinite(Number(a.effect?.getComputedTiming().endTime))) { pause.call(a); a.currentTime = 0; seen.set(a, 0); } } catch { /* left to run */ }
    };
    const sweep = () => document.getAnimations().forEach(hold);
    const animate = Element.prototype.animate;
    Element.prototype.animate = function (...args: Parameters<Element['animate']>) { const a = animate.apply(this, args); hold(a); return a; };
    for (const e of ['transitionrun', 'animationstart']) document.addEventListener(e, sweep, true);
    (window as unknown as { __film: (ms: number) => void }).__film = (ms) => {
      sweep();
      for (const [a, t] of seen) {
        if (t < 0 || gated.has(a)) continue;
        if (a.playState === 'idle') { seen.set(a, -1); continue; } // the page cancelled it: a time set on it would bring it back
        const end = Number(a.effect?.getComputedTiming().endTime ?? 0), next = t + ms;
        try { if (next >= end) { seen.set(a, -1); a.finish(); } else { a.currentTime = next; seen.set(a, next); } } catch { seen.set(a, -1); }
      }
    };
  });
  await page.clock.install();
  // the page's own time, read again if it ran on meanwhile (pauseAt refuses a moment already past)
  for (let tries = 1; ; tries++) {
    try { await page.clock.pauseAt(await page.evaluate(() => Date.now()) + 2000); break; } catch (e) { if (tries === 3 || !String(e).includes('to the past')) throw e; }
  }
  return async (ms) => {
    await page.clock.runFor(ms);
    await page.evaluate((n) => (window as unknown as { __film: (ms: number) => void }).__film(n), ms);
  };
}
