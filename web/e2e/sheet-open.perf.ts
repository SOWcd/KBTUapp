// Five fresh launches per sheet/profile/size/theme (sheet-open.config.ts). The same probe runs on both builds.
// Timed from the actual click event to the frame after the dialog is mounted, as lib/stats.ts does.
// BASELINE=1 records the old behavior without enforcing the warmed-chunk regression checks.
import { test, expect } from './fixtures';

for (const sheet of ['Awards', 'Payment'] as const) test(`${sheet}: tap to first frame`, async ({ page, open, qa }, info) => {
  if (sheet === 'Payment') qa.sql(`INSERT INTO registrations
    (event_id, user_id, status, ticket_code, hold_until, created_at, updated_at)
    VALUES (1, 2, 'hold', 'QA-PERF-HOLD', unixepoch() + 1800, unixepoch(), unixepoch());`);
  await page.addInitScript(() => localStorage.setItem('kb-lang', 'en'));
  const phone = await open('Ali');
  await page.bringToFront();
  expect(await page.evaluate(() => document.visibilityState)).toBe('visible');
  await expect(page.getByRole('button', { name: 'Board games night', exact: true }).first()).toBeVisible();
  // Startup preloads get the same opportunity on both revisions; the measured sheet has never opened.
  await page.waitForTimeout(5000);
  if (sheet === 'Awards') await page.getByRole('navigation').getByRole('button', { name: 'Profile' }).click();
  else await page.getByRole('button', { name: 'Open Mic: stand-up and music', exact: true }).first().click();
  const button = sheet === 'Awards' ? page.locator('button.sh').filter({ hasText: 'Awards' })
    : page.getByRole('dialog').getByRole('button', { name: /^Pay ·/ });
  await expect(button).toBeVisible();
  await page.waitForTimeout(1000); // the preceding tab/sheet's motion is outside the measure

  const cdp = await page.context().newCDPSession(page);
  type TraceEvent = { name: string; ts: number; dur?: number; ph: string; pid: number; tid: number };
  const trace: TraceEvent[] = [];
  cdp.on('Tracing.dataCollected', ({ value }) => trace.push(...value));
  await cdp.send('Tracing.start', { categories: 'devtools.timeline,blink.user_timing,disabled-by-default-devtools.timeline', transferMode: 'ReportEvents' });
  // A trusted Playwright tap triggers the recorder in the button's click capture listener.
  await button.evaluate((el, title) => {
    el.addEventListener('click', () => {
      const start = performance.now();
      performance.mark('sheet-probe-tap');
      const w = window as unknown as { sheetProbe: Promise<unknown> };
      w.sheetProbe = new Promise((resolve) => {
        let frames = 0, firstFrameMounted = false;
        const frame = () => {
          frames++;
          const dialog = [...document.querySelectorAll<HTMLElement>('[role="dialog"]')].find((d) => d.getAttribute('aria-label') === title);
          if (frames === 1) firstFrameMounted = !!dialog;
          if (!dialog) { requestAnimationFrame(frame); return; }
          requestAnimationFrame(() => {
            performance.mark('sheet-probe-painted');
            resolve({ start, ms: performance.now() - start, firstFrameMounted, frames,
              height: dialog.offsetHeight, images: dialog.querySelectorAll('img').length,
              decodedImages: [...dialog.querySelectorAll('img')].filter((i) => i.complete && i.naturalWidth > 0).length });
          });
        };
        requestAnimationFrame(frame);
      });
    }, { capture: true, once: true });
  }, sheet);
  await button.tap();
  const first = await page.evaluate(() => (window as unknown as { sheetProbe: Promise<{
    start: number; ms: number; firstFrameMounted: boolean; frames: number; height: number; images: number; decodedImages: number;
  }> }).sheetProbe);
  const dialog = page.getByRole('dialog', { name: sheet, exact: true });
  if (sheet === 'Payment') await expect(dialog.getByText('Arman A.', { exact: true })).toBeVisible();
  else await expect(dialog.locator('button.ach').first()).toBeVisible();
  await page.waitForTimeout(1000);
  const complete = new Promise<void>((resolve) => cdp.once('Tracing.tracingComplete', () => resolve()));
  await cdp.send('Tracing.end');
  await complete;
  await info.attach('timeline.json', { body: JSON.stringify({ traceEvents: trace }), contentType: 'application/json' });
  await cdp.detach();
  const resources = await page.evaluate((start) => performance.getEntriesByType('resource')
    .filter((e) => e.startTime >= start).map((e) => ({ path: new URL(e.name).pathname, start: e.startTime - start, ms: e.duration })), first.start);
  const mark = trace.find((e) => e.name === 'sheet-probe-tap');
  const tap = mark?.ts ?? Infinity;
  const painted = trace.find((e) => e.name === 'sheet-probe-painted')?.ts ?? tap;
  const total = (names: string[]) => trace.filter((e) => names.includes(e.name) && e.ph === 'X' && e.pid === mark?.pid && e.tid === mark?.tid)
    .reduce((n, e) => n + Math.max(0, Math.min(e.ts + (e.dur ?? 0), painted) - Math.max(e.ts, tap)), 0) / 1000;
  const result = { sheet, profile: info.project.name, run: info.repeatEachIndex + 1, ...first,
    finalHeight: await dialog.evaluate((d) => (d as HTMLElement).offsetHeight),
    layoutMs: total(['Layout', 'UpdateLayoutTree']), decodeMs: total(['Decode Image', 'ImageDecodeTask']),
    scriptMs: total(['EvaluateScript', 'FunctionCall']), resources };
  console.log(JSON.stringify(result));
  await info.attach('first-frame.json', { body: JSON.stringify(result, null, 2), contentType: 'application/json' });
  await phone.look(`${sheet} ${info.project.name}`);
  if (!process.env.BASELINE) {
    expect(first.firstFrameMounted, 'the sheet is mounted for the first frame after the tap').toBe(true);
    expect(resources.filter((r) => /\.js$/.test(r.path)), 'no chunk fetched on the tap').toEqual([]);
    expect(Math.abs(first.height - result.finalHeight), 'the first frame has the settled sheet height').toBeLessThanOrEqual(1);
  }
});
