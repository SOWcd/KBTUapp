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

test('the door\'s sphere draws nothing once scrolled away', async ({ page, qa, open }) => {
  await page.addInitScript(() => {
    try { localStorage.setItem('kb-power', JSON.stringify({ mode: 'off' })); } catch { /* storage blocked */ }
    const w = window as unknown as { drawn: number }, clear = CanvasRenderingContext2D.prototype.clearRect;
    w.drawn = 0;
    CanvasRenderingContext2D.prototype.clearRect = function (...a) { if (this.canvas.closest?.('.rdoor')) w.drawn++; clear.apply(this, a); };
  });
  const drawn = () => page.evaluate(() => (window as unknown as { drawn: number }).drawn);
  await openRecap(page, qa, open, 'rich');
  await expect.poll(drawn).toBeGreaterThan(3);
  await page.locator('.rdoor').hover();
  await page.mouse.wheel(0, 700);
  await expect(page.locator('.rdoor')).not.toBeInViewport();
  await page.waitForTimeout(300);
  const before = await drawn();
  await page.waitForTimeout(600);
  expect(await drawn()).toBe(before);
});
