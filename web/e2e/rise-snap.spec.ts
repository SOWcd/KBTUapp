// The assistant's opening and Back as a 60 fps film, frame by frame: today's and ui/rise.ts's (`?open=1`), both themes.
// Each frame is the page held still at that moment, so a slow runner drops none. For a person to look at
// (e2e/results/ux/rise, CI's artifacts `ux-<n>`): nothing compared. Goes with the losing looks once the owner picks.
import { mkdirSync } from 'node:fs';
import type { Page } from '@playwright/test';
import { test, expect, settled, stopClock } from './fixtures';
import ru from '../src/lib/i18n/ru';

test.use({ deviceScaleFactor: 2 });
const tr = (k: keyof typeof ru) => ru[k] as string;

/** from now on every motion with an end stands still as it is made; `step` moves them all to a time since the hold */
const hold = (page: Page) => page.evaluate(() => {
  const w = window as unknown as { step: (t: number) => void; free: () => void };
  const seen = new Map<Animation, number>(), real = Element.prototype.animate;
  let at = 0;
  const ends = (a: Animation) => a.timeline === document.timeline && a.effect?.getComputedTiming().endTime !== Infinity; // (not one a scroll drives)
  const all = () => document.getAnimations().filter(ends);
  const stop = () => { for (const a of all()) if (!seen.has(a)) { a.pause(); seen.set(a, at); } };
  Element.prototype.animate = function (...x: Parameters<typeof real>) { const a = real.apply(this, x); if (ends(a)) { a.pause(); seen.set(a, at); } return a; };
  const mo = new MutationObserver(stop);
  mo.observe(document, { childList: true, subtree: true, attributes: true, attributeFilter: ['data-sheet', 'class', 'style'] });
  w.step = (t) => {
    stop();
    at = t;
    for (const [a, from] of seen) {
      if (a.playState === 'finished' || a.playState === 'idle') continue;
      if (t - from >= Number(a.effect!.getComputedTiming().endTime)) a.finish(); else a.currentTime = t - from;
    }
  };
  w.free = () => { mo.disconnect(); Element.prototype.animate = real; for (const a of seen.keys()) if (a.playState === 'paused') a.finish(); };
});
const step = (page: Page, t: number) => page.evaluate((x) => (window as unknown as { step: (t: number) => void }).step(x), t);
const free = (page: Page) => page.evaluate(() => (window as unknown as { free: () => void }).free());

for (const look of ['today', 'rise'] as const) test(`the assistant's opening, filmed: ${look}`, async ({ open }, info) => {
  test.setTimeout(240_000);
  const p = await settled(await open('Ali', { path: look === 'rise' ? '/?open=1' : '/' }));
  const { page } = p, sheet = page.getByRole('dialog', { name: tr('as.title') });
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  const dir = `e2e/results/ux/rise/${look}-${info.project.metadata.theme}`;
  mkdirSync(dir, { recursive: true });
  const film = async (name: string, frames: number) => {
    for (let i = 0; i < frames; i++) {
      await step(page, (i * 1000) / 60);
      await page.screenshot({ path: `${dir}/${name}-${String(i).padStart(2, '0')}.jpg`, type: 'jpeg', quality: 92 });
    }
  };
  await page.waitForTimeout(500); // the motion let on: whatever it woke is over
  await hold(page);
  await page.getByRole('button', { name: tr('as.askAi'), exact: true }).click();
  await sheet.waitFor({ state: 'attached' });
  await film('open', 42);
  await free(page);
  await expect(page.locator('.rise')).toHaveCount(0);
  await stopClock(page); // the closing's 2-s sweep waits for the film
  await hold(page);
  await p.back.press();
  await page.waitForTimeout(600); // the page under it is drawn again
  await film('shut', 40);
  await free(page);
  await page.clock.resume();
  await expect(sheet).toHaveCount(0);
});
