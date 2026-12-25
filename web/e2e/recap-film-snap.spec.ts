// A short recording of the semester recap in motion (e2e/results/ux/recap/film-<theme>.webm), for a person to look at:
// in from the Afisha's door, every page of a student with everything, the picture at the end.
// Its own file: a recording is a setting of the whole file, not of one group.
import { test, expect } from './fixtures';
import { enter, openRecap, OUT } from './recap';

test.use({ viewport: { width: 375, height: 812 }, deviceScaleFactor: 2, reducedMotion: 'no-preference', video: { mode: 'on', size: { width: 375, height: 812 } } });
test('the recap in motion', async ({ page, qa, open }, info) => {
  test.skip(!process.env.PW_WS, 'a recording, from the Linux image');
  test.setTimeout(120_000);
  // the machine is slow, the phone in the film is not: no power saving
  await page.addInitScript(() => { try { localStorage.setItem('kb-power', JSON.stringify({ mode: 'off' })); } catch { /* storage blocked */ } });
  await openRecap(page, qa, open, 'rich');
  await page.waitForTimeout(800);
  await enter(page);
  await page.waitForTimeout(1500);
  const next = page.locator('.recap .next');
  while (await next.count()) { await next.click(); await page.waitForTimeout(1700); }
  await expect(page.locator('.recap .poster img')).toBeVisible();
  await page.waitForTimeout(2000);
  const video = page.video();
  await page.close();
  await video?.saveAs(`${OUT}/film-${info.project.metadata.theme}.webm`);
});
