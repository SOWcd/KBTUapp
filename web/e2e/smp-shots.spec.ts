// The slides' three looks as pictures for the owner to pick from (e2e/results/smp, the smp workflow's artifact): every
// slide at a projector's size and a phone's. Nothing is compared. The numbers are stand-ins of a real size, served in
// the server's place: qa.py's three students would show an empty hall. Goes with the two looks he doesn't pick.
import { mkdirSync } from 'node:fs';
import { test, expect } from './fixtures';

const OUT = 'e2e/results/smp';
const STATS = { students: 3000, users: 4300, week: 950, month: 3000, events: 60, tickets: 1400, checkins: 670, clubs: 100, members: 3000, friendships: 9100,
  // a quiet start, the launch, the long tail
  growth: [...Array.from({ length: 20 }, (_, d) => 40 + d * 12), 320, 1200, 1950, 2250, ...Array.from({ length: 30 }, (_, d) => Math.round(3000 - 620 * 0.9 ** d))] };

for (const v of ['a', 'b', 'c']) for (const [w, h] of [[1440, 900], [390, 844]]) test(`look ${v} at ${w}x${h}`, async ({ page, qa }) => {
  await page.route('**/api/smp', (r) => r.fulfill({ json: STATS }));
  await page.setViewportSize({ width: w, height: h });
  await page.goto(`${qa.url}/smp?v=${v}`);
  await expect(page.locator('main.deck')).toBeVisible();
  await expect(page.locator('#boot')).toHaveCount(0);
  await page.evaluate(() => document.fonts.ready);
  mkdirSync(OUT, { recursive: true });
  for (let i = 1; i <= 6; i++) {
    await expect(page.locator('section.on')).toHaveCount(1);
    await page.evaluate(() => Promise.all([...document.images].map((img) => img.decode().catch(() => {}))));
    // nothing may run off its slide: a slide doesn't scroll
    const off = await page.locator('section.on *').evaluateAll((all) => all.filter((e) => { const r = e.getBoundingClientRect(); return r.width && (r.left < -1 || r.right > innerWidth + 1 || r.top < -1 || r.bottom > innerHeight + 1); }).map((e) => `${e.tagName}.${e.className} ${e.textContent?.slice(0, 30)}`));
    expect.soft(off, `slide ${i} runs off the screen`).toEqual([]);
    await page.screenshot({ path: `${OUT}/${v}-${w}x${h}-${i}.png`, animations: 'disabled' });
    await page.keyboard.press('ArrowRight');
  }
});
