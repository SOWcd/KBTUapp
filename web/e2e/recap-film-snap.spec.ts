// A short recording of each look of the semester recap in motion (e2e/results/ux/recap/film-<look>-<theme>.webm), for
// a person to look at: in from the Afisha's door, every page of a student with everything, the picture at the end.
// Its own file: a recording is a setting of the whole file, not of one group.
import { test, expect } from './fixtures';
import { enter, openRecap, OUT, slide } from './recap';

test.use({ viewport: { width: 375, height: 812 }, deviceScaleFactor: 2, reducedMotion: 'no-preference', video: { mode: 'on', size: { width: 375, height: 812 } } });
for (const look of ['a', 'b'] as const) test(`the recap in motion, look ${look}`, async ({ page, qa, open }, info) => {
  test.skip(!process.env.PW_WS, 'a recording, from the Linux image');
  test.setTimeout(120_000);
  // the machine is slow, the phone in the film is not: no power saving
  await page.addInitScript(() => { try { localStorage.setItem('kb-power', JSON.stringify({ mode: 'off' })); } catch { /* storage blocked */ } });
  await openRecap(page, qa, open, look, 'rich');
  await page.waitForTimeout(800);
  await enter(page);
  await page.waitForTimeout(1500);
  if (look === 'a') {
    const next = page.locator('.recap .next');
    while (await next.count()) { await next.click(); await page.waitForTimeout(2100); }
  } else {
    const cards = await page.locator('.recap .card').count();
    for (let k = 1; k < cards; k++) { await slide(page, k, true); await page.waitForTimeout(1500); }
  }
  await expect(page.locator('.recap .poster img')).toBeVisible();
  await page.waitForTimeout(2000);
  const video = page.video();
  await page.close();
  await video?.saveAs(`${OUT}/film-${look}-${info.project.metadata.theme}.webm`);
});
