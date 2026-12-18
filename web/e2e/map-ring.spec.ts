// The campus map's opening and closing circle (screens/map/mapDoor.ts): it runs, cleans up after itself and lands
// back on its button. Its frames are held still and saved as pictures for a person to look at (e2e/results/mapring,
// CI's artifact `mapring-<n>`): nothing compared.
import { mkdirSync } from 'node:fs';
import type { Page } from '@playwright/test';
import { test, expect, mapItem, reload } from './fixtures';
import ru from '../src/lib/i18n/ru';

const OUT = 'e2e/results/mapring';

/** the circle's animations, held at `ms` (the page's watcher below paused them as they were made), and painted.
 *  `frames`: paint with the page's frames; false while the page's clock stands still (its frames stand still with it):
 *  the browser still paints, so a real moment passes instead */
const seek = async (page: Page, ms: number, frames = true) => {
  await page.evaluate(async ([t, f]) => {
    for (const a of document.querySelector('.map-shell')!.getAnimations({ subtree: true })) a.currentTime = t;
    if (f) for (let i = 0; i < 3; i++) await new Promise(requestAnimationFrame);
  }, [ms, frames] as const);
  if (!frames) await page.waitForTimeout(600); // the page under the map was hidden while it was open: its tiles take a while to draw on a slow runner
};
// (never held at its very end: play() would start it over)
const release = (page: Page) => page.evaluate(() => {
  for (const a of document.querySelector('.map-shell')?.getAnimations({ subtree: true }) ?? []) a.play(); // a held closing may have been swept meanwhile
});
const rims = (page: Page) => page.locator('.map-shell > .map-rim');

test('the campus map opens in a ring out of its button and closes back into it', async ({ open }, info) => {
  const phone = await open('Dana');
  const { page } = phone;
  phone.allow(/\/api\/map\/rooms 404$/);
  phone.allow(/status of 404 \(Not Found\)$/);
  await page.bringToFront(); // animations need a visible page
  // a held closing never ends, so the overlay's 2-s sweep (ui.svelte.ts close) would take the map away under a slow
  // shot: the page's timers run on a clock the closing frames stop (it runs on from now till then)
  await page.clock.install();
  await reload(page);
  mkdirSync(OUT, { recursive: true });
  const shot = (name: string) => page.screenshot({ path: `${OUT}/${info.project.name}-${name}.png` });

  // every circle is paused in the task that made it, before its first frame
  await page.evaluate(() => {
    new MutationObserver(() => {
      const shell = document.querySelector<HTMLElement>('.map-shell');
      if (!shell?.querySelector('.map-rim')) { delete shell?.dataset.held; return; }
      if (shell.dataset.held || document.documentElement.dataset.free) return;
      shell.dataset.held = '1';
      for (const a of shell.getAnimations({ subtree: true })) a.pause();
    }).observe(document.body, { childList: true, subtree: true });
  });

  await (await mapItem(page, ru['map.open'] as string)).click();
  await expect(rims(page)).toHaveCount(5); // the line, the glare's two crescents, the glow's two steps
  for (const [i, ms] of [0, 60, 140, 240, 360, 520].entries()) { await seek(page, ms); await shot(`open-${i + 1}-${ms}ms`); }
  // the same ring on a light page
  await seek(page, 240);
  const was = await page.evaluate(() => document.documentElement.dataset.theme ?? '');
  await page.evaluate(() => { document.documentElement.dataset.theme = 'light'; });
  await shot('open-light-240ms');
  await page.evaluate((x) => { if (x) document.documentElement.dataset.theme = x; else delete document.documentElement.dataset.theme; }, was);
  await release(page);
  await expect(rims(page)).toHaveCount(0);
  await expect(page.getByRole('group', { name: ru['map.floors'] as string })).toBeVisible();
  expect(await page.locator('.map-shell > .panel').evaluate((p) => getComputedStyle(p).clipPath)).toBe('none'); // settled: nothing clipped
  await shot('open-7-settled');

  // one held frame a closing, then one left to run
  const reopen = async () => {
    await expect(page.locator('.map-shell')).toHaveCount(0);
    await (await mapItem(page, ru['map.open'] as string)).click();
    await expect(rims(page)).toHaveCount(5);
    await release(page);
    await expect(rims(page)).toHaveCount(0);
  };
  // The page's clock stops before Back, so the sweep's timer is set on a clock that stands still. A stop must lie ahead
  // of that clock, and after a stop and a resume the page's Date.now() lags it: the next stop is counted here, from
  // the last one plus the real time since the resume, a second ahead.
  let stopAt = 0, resumedAt = 0;
  const stopClock = async () => {
    stopAt = stopAt ? stopAt + (Date.now() - resumedAt) + 1000 : (await page.evaluate(() => Date.now())) + 1000;
    await page.clock.pauseAt(stopAt);
  };
  const resumeClock = async () => { await page.clock.resume(); resumedAt = Date.now(); };
  for (const [i, ms] of [0, 120, 240, 340, 400, 430].entries()) {
    await stopClock();
    await phone.back.press();
    await expect(rims(page)).toHaveCount(5);
    await seek(page, ms, false); await shot(`close-${i + 1}-${ms}ms`);
    await expect(rims(page), 'the closing was still on the page when its frame was taken').toHaveCount(5);
    await resumeClock();
    await release(page);
    await reopen();
  }
  await page.evaluate(() => { document.documentElement.dataset.free = '1'; });
  await phone.back.press();
  await expect(page.locator('.map-ripple')).toHaveCount(1); // the button catches the ring
  await shot('close-7-landing');
  await expect(page.locator('.map-shell, .map-ripple, .map-glow')).toHaveCount(0);
  await shot('close-8-home');
});
