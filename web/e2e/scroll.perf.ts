// A finger's scroll under the glass bars, on the built app with the sheets' config (the same probe on either revision):
//   xvfb-run -a npx playwright test -c sheet-open.config.ts scroll --project=android-375-dark --project=android-375-light
// Two flings down and two back on the Afisha and on the Forum (its posts' pictures pass under the tab bar), the CPU 4x
// slower: the frames the page made against the frames a 60 Hz screen asked for, and its longest gaps between two.
import { test, expect } from './fixtures';
import ru from '../src/lib/i18n/ru';

for (const tab of ['afisha', 'forum'] as const) test(`${tab}: a scroll under the glass`, async ({ page, open, qa }, info) => {
  // older posts under qa.py's three: the feed has room for a full fling
  qa.sql(`WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 24)
    INSERT INTO fchan_posts (user_id, body, anon, status, tg_msg, created_at, posted_at, sign)
    SELECT 3, 'An older post about the campus, long enough to wrap over a few lines of the feed. #' || i, 0, 'live', 100 - i,
      (SELECT created_at FROM fchan_posts WHERE id = 1) - i * 3600, (SELECT posted_at FROM fchan_posts WHERE id = 1) - i * 3600, 'Bota'
    FROM n;`);
  await open('Ali');
  await page.bringToFront();
  if (tab === 'forum') await page.getByRole('navigation', { name: ru['nav.label'] as string }).getByRole('button', { name: ru['tab.forum'] as string }).click();
  const feed = page.locator('.tab.on .page.scroll');
  await expect(feed).toBeVisible();
  await page.waitForTimeout(4000); // the launch's own work is outside the measure
  const cdp = await page.context().newCDPSession(page);
  const { width, height } = page.viewportSize()!;
  await page.evaluate(() => {
    const w = window as unknown as { __gaps: number[]; __stop?: boolean };
    w.__gaps = [];
    let last = performance.now();
    const frame = (now: number) => { w.__gaps.push(now - last); last = now; if (!w.__stop) requestAnimationFrame(frame); };
    requestAnimationFrame(frame);
  });
  const t0 = Date.now();
  let moved = 0;
  for (const dir of [-1, -1, 1, 1]) {
    const before = await feed.evaluate((el) => el.scrollTop);
    await cdp.send('Input.synthesizeScrollGesture', { x: Math.round(width / 2), y: Math.round(height * 0.55), yDistance: dir * 900, speed: 1800, gestureSourceType: 'touch' });
    moved = Math.max(moved, Math.abs((await feed.evaluate((el) => el.scrollTop)) - before));
  }
  const ms = Date.now() - t0;
  const gaps = await page.evaluate(() => { const w = window as unknown as { __gaps: number[]; __stop?: boolean }; w.__stop = true; return w.__gaps.slice(1); });
  const sorted = [...gaps].sort((a, b) => a - b), at = (q: number) => Math.round(sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * q))] * 10) / 10;
  const result = { profile: info.project.name, tab, run: info.repeatEachIndex + 1, frames: gaps.length, asked: Math.round(ms / (1000 / 60)),
    medianMs: at(0.5), p95Ms: at(0.95), worstMs: at(1), over33: gaps.filter((g) => g > 33.4).length, movedPx: Math.round(moved) };
  console.log(`SCROLL ${JSON.stringify(result)}`);
  expect(moved, 'the page scrolled under the finger').toBeGreaterThan(200);
});
