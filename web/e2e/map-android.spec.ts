// TEMP: the campus map's opening before and after (kb-old-map), interleaved on one machine; iPhone 13 window, CPU 4x.
import { devices } from '@playwright/test';
import { test, expect } from './fixtures';

const { defaultBrowserType: _browser, ...iphone } = devices['iPhone 13'];
test.use({ ...iphone, viewport: { width: 390, height: 844 } });
test.setTimeout(300_000);

type Run = { panel: number; frames: number; gap: number; longest: number; blocked: number; drawn: number };
const keys = ['panel', 'frames', 'gap', 'longest', 'blocked', 'drawn'] as const;
const med = (xs: number[]) => Math.round([...xs].sort((a, b) => a - b)[xs.length >> 1]);

for (const n of [1, 2, 3, 4, 5, 6]) test(`map ${n}`, async ({ page, open }, info) => {
  const old = n % 2 === 1;
  await page.addInitScript((o) => { if (o) localStorage.setItem('kb-old-map', '1'); }, old);
  const p = await open('Ali');
  p.allow(/404/);
  await page.waitForTimeout(12_000);
  await page.evaluate(() => {
    const w = window as unknown as { __long: number[][] };
    w.__long = [];
    new PerformanceObserver((l) => { for (const e of l.getEntries()) w.__long.push([e.startTime, e.duration]); }).observe({ type: 'longtask' });
  });
  const btn = page.locator('[data-map] button:visible, button.mapb:visible').first();
  await expect(btn).toBeVisible();
  const runs: Run[] = [];
  for (let i = 0; i < 6; i++) {
    if (i === 5) void page.waitForSelector('.panel > .stage').then(() => page.waitForTimeout(650)).then(() => page.screenshot({ path: `e2e/results/shots/${old ? 'before' : 'after'}-${n}-at650ms.png` })).catch(() => {});
    runs.push(await btn.evaluate(async (b: HTMLElement) => {
      performance.clearMarks('map-drawn');
      const t0 = performance.now(), at: number[] = [];
      let shown = 0;
      b.click();
      await new Promise<void>((done) => {
        const f = () => {
          const now = performance.now();
          if (!shown && document.querySelector('.panel > .stage')) shown = now;
          if (shown && now <= shown + 560) at.push(now);
          if (now - t0 > 8000 || (now - t0 > 1500 && performance.getEntriesByName('map-drawn').length)) done(); else requestAnimationFrame(f);
        };
        requestAnimationFrame(f);
      });
      await new Promise((r) => setTimeout(r, 300));
      const long = (window as unknown as { __long: number[][] }).__long.filter(([s]) => s >= t0 - 5 && s <= shown + 560).map(([, d]) => d);
      at.push(shown + 560);
      return { panel: shown - t0, frames: at.length - 1, gap: Math.max(...at.slice(1).map((x, j) => x - at[j])), longest: Math.max(0, ...long),
        blocked: long.reduce((s, d) => s + d - 50, 0), drawn: (performance.getEntriesByName('map-drawn')[0]?.startTime ?? NaN) - t0 };
    }));
    if (i === 5) { await page.waitForTimeout(3000); await info.attach('x', { body: await page.screenshot({ path: `e2e/results/shots/${old ? 'before' : 'after'}-${n}.png` }), contentType: 'image/png' }); }
    await p.back.press();
    await expect(page.locator('.panel > .stage')).toHaveCount(0);
    await page.waitForTimeout(1500);
  }
  const row = (rs: Run[]) => keys.map((k) => `${k} ${med(rs.map((r) => r[k]))}`).join(' ');
  console.log(`MAPRUN ${old ? 'before' : 'after'} first: ${row(runs.slice(0, 1))} | again(median 5): ${row(runs.slice(1))}`);
  console.log(`MAPRAW ${JSON.stringify(runs.map((r) => keys.map((k) => Math.round(r[k]))))}`);
});

test('map artifacts', () => { expect('TEMP: red on purpose, so CI uploads the shots').toBe(''); });

// a finger in the middle of the iris, and Back in the middle of it: nothing throws (the fixtures fail on page errors)
test('map touched early', async ({ page, open }) => {
  const p = await open('Ali');
  p.allow(/404/);
  await page.waitForTimeout(8000);
  const btn = page.locator('[data-map] button:visible, button.mapb:visible').first();
  await btn.evaluate((b: HTMLElement) => b.click());
  await page.waitForFunction(() => document.querySelector('.panel > .stage'));
  await page.touchscreen.tap(195, 420);
  await page.waitForTimeout(2500);
  expect(await page.locator('.panel canvas').count()).toBe(1);
  await p.back.press();
  await expect(page.locator('.panel > .stage')).toHaveCount(0);
  await btn.evaluate((b: HTMLElement) => b.click());
  await page.waitForFunction(() => document.querySelector('.panel > .stage'));
  await p.back.press();
  await expect(page.locator('.panel > .stage')).toHaveCount(0);
  await page.waitForTimeout(1500);
});
