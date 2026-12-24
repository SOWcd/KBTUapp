// The assistant's opening and closing, version B (?open=b): its recordings and frame counts.
// Run with the sheets' config: xvfb-run -a npx playwright test -c sheet-open.config.ts open-b
// REC=1: record the opening and closing in both themes (Chromium 4x CPU throttle, WebKit).
// DEFAULT=1: also record today's default opening for comparison.
import type { Page } from '@playwright/test';
import { test, expect, settled } from './fixtures';
import ru from '../src/lib/i18n/ru';

const tr = (k: keyof typeof ru) => ru[k] as string;
const REC = !!process.env.REC;
const DEFAULT = !!process.env.DEFAULT;
test.use({ video: REC ? { mode: 'on', size: { width: 375, height: 812 } } : 'off' });

/** the gap between frames while `act` runs and for `wait` ms after; late = missed a 60 Hz refresh */
async function during(page: Page, act: () => Promise<void>, wait = 600) {
  await page.evaluate(() => {
    const w = window as unknown as { __gaps: number[]; __stop?: boolean };
    w.__gaps = []; w.__stop = false;
    let last = performance.now();
    const frame = (now: number) => { w.__gaps.push(now - last); last = now; if (!w.__stop) requestAnimationFrame(frame); };
    requestAnimationFrame(frame);
  });
  await act();
  await page.waitForTimeout(wait);
  return page.evaluate(() => { const w = window as unknown as { __gaps: number[]; __stop?: boolean }; w.__stop = true; return w.__gaps.slice(1); });
}

for (const variant of (DEFAULT ? ['b', 'default'] : ['b']) as const) {
  test(`assistant ${variant}: open and close`, async ({ page, open }, info) => {
    const theme = info.project.metadata.theme as string;
    await page.addInitScript(({ theme, variant }) => {
      localStorage.setItem('kb-lang', 'ru');
      localStorage.setItem('kb-theme', theme);
      if (variant === 'b') sessionStorage.setItem('kbtu.open', 'b');
    }, { theme, variant });
    const phone = await settled(await open('Ali'));
    await page.bringToFront();
    await expect(page.getByRole('button', { name: 'Board games night', exact: true }).first()).toBeVisible();
    await page.waitForTimeout(4000);

    const button = page.getByRole('button', { name: tr('as.askAi'), exact: true });
    await expect(button).toBeVisible();

    // the assistant's stream: a canned answer so the conversation loads
    await page.route('**/api/assistant/stream', async (r) => {
      const events = [{ type: 'step', step: 'thinking' }, { type: 'thought', ms: 500 },
        { type: 'done', answer: { text: 'The library is on the second floor, building A.', actions: [] } }];
      await r.fulfill({ contentType: 'text/event-stream', body: events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join('') });
    });

    // ---- Opening ----
    const openGaps = await during(page, () => button.tap());
    const sheet = page.getByRole('dialog', { name: tr('as.title'), exact: true });
    await expect(sheet).toBeVisible();
    await page.waitForTimeout(400);

    // ---- Closing ----
    const closeGaps = await during(page, () => phone.back.press());
    await expect(sheet).toHaveCount(0);
    await page.waitForTimeout(400);

    if (REC) {
      // A second cycle for the eye
      await button.tap();
      await page.waitForTimeout(1200);
      await phone.back.press();
      await page.waitForTimeout(1200);
    }

    const count = (gaps: number[]) => ({ frames: gaps.length, late: gaps.filter((g) => g > 25).length, over33: gaps.filter((g) => g > 33.4).length,
      worstMs: Math.round(Math.max(0, ...gaps) * 10) / 10 });
    const result = { variant, profile: info.project.name, theme, run: info.repeatEachIndex + 1, opening: count(openGaps), closing: count(closeGaps) };
    console.log(`OPEN-B ${JSON.stringify(result)}`);
    await info.attach('open-b.json', { body: JSON.stringify(result, null, 2), contentType: 'application/json' });
  });
}
