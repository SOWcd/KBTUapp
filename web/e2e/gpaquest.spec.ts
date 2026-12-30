// GPA Quest (screens/afisha/GpaQuest.svelte), an outside study game in a frame over the app, behind its server switch
// (ENABLE_GPAQUEST + GPAQUEST_TESTERS; qa.py --gpaquest: Ali alone). The outside page is a stub here. Each of its three
// entries on Today opens it, Telegram's Back closes it onto the same screen; off, or not a tester: nothing of it at all.
// Also pictures for a person at 375 and 320 px in both themes (e2e/results/gpaquest, CI's artifact `gpaquest-<n>`).
import { mkdirSync } from 'node:fs';
import type { Page, Request } from '@playwright/test';
import { test, expect, type Phone } from './fixtures';
import ru from '../src/lib/i18n/ru';

const FULL = /^https:\/\/gpaquest\.web\.app\/\?top=(\d+)&bottom=(\d+)$/; // the two insets, nothing else
const OUT = 'e2e/results/gpaquest';
const STUB = `<!doctype html><meta name="viewport" content="width=device-width"><title>stub</title>
<body style="margin:0;background:#101733;color:#fff;font:600 20px system-ui;display:grid;place-items:center;height:100vh">
<header style="position:fixed;inset:0 0 auto;height:104px;background:#0f2738"></header><nav style="position:fixed;inset:auto 0 0;height:63px;background:#fff"></nav>
<p id="stub">GPA Quest (stub)</p><script>addEventListener('message', () => { window.got = (window.got || 0) + 1; });</script>`;

/** the outside page answered by the stub; every request to it kept */
async function stub(page: Page, seen: Request[], fail = false) {
  await page.route(/^https:\/\/gpaquest\.web\.app\//, (r) => { seen.push(r.request()); return fail ? r.abort() : r.fulfill({ contentType: 'text/html', body: STUB }); });
}
const frame = (page: Page) => page.locator('iframe[title="GPA Quest"]');
const scrollTop = (page: Page) => page.evaluate(() => document.querySelector('.tab.on .page')?.scrollTop ?? -1);

/** the window from one entry: open, the stub in it, Back, the same screen again */
async function openAndBack(p: Phone, entry: () => Promise<void>, seen: Request[]) {
  const { page } = p;
  await expect(p.back.shown()).resolves.toBe(false); // Today, nothing over it
  const at = await scrollTop(page);
  await entry();
  await expect(frame(page)).toBeVisible();
  await expect(page.frameLocator('iframe[title="GPA Quest"]').locator('#stub')).toBeVisible();
  await expect.poll(() => p.back.shown(), { message: "Telegram's Back shown over the window" }).toBe(true);
  await page.waitForTimeout(500); // the pane's push in over
  await p.back.press();
  await expect(frame(page)).toHaveCount(0);
  await expect.poll(() => p.back.shown(), { message: 'one Back closed the window alone: Back hidden, nothing else closed' }).toBe(false);
  await expect(page.locator('section.tab.on')).toHaveCount(1);
  expect(await scrollTop(page), 'the same screen, where it was').toBe(at);
  expect(seen.length, 'the page was asked for').toBeGreaterThan(0);
}

async function shots(page: Page, name: string) {
  mkdirSync(OUT, { recursive: true });
  const was = await page.evaluate(() => document.documentElement.dataset.theme!);
  for (const [w, h] of [[375, 812], [320, 568]] as const) {
    await page.setViewportSize({ width: w, height: h });
    for (const theme of ['dark', 'light']) {
      await page.evaluate((x) => { document.documentElement.dataset.theme = x; }, theme);
      await page.waitForTimeout(250);
      await page.screenshot({ path: `${OUT}/${name}-${w}-${theme}.png`, animations: 'disabled' });
    }
  }
  await page.evaluate((x) => { document.documentElement.dataset.theme = x; }, was);
  await page.setViewportSize({ width: 375, height: 812 });
}

test.describe('on, for a tester', () => {
  test.use({ qaArgs: ['--gpaquest'] });

  test('each of the three entries opens the window, Back closes it onto the same screen', async ({ open, page }) => {
    const seen: Request[] = [];
    const ali = await open('Ali', { beforeOpen: (pg) => stub(pg, seen) });
    await page.bringToFront(); // animations and requestAnimationFrame need a visible page
    const circle = page.getByRole('button', { name: ru['gq.name'], exact: true });
    const card = page.getByRole('button', { name: ru['gq.title'], exact: true });
    const row = page.getByRole('button', { name: ru['gq.row'] });
    await expect(circle).toBeVisible();
    await expect(card).toBeVisible();
    await expect(row).toBeVisible();
    await ali.look('GPA Quest entries');
    await page.locator('.tab.on .page').evaluate((el) => { el.scrollTop = 0; });
    await shots(page, '1-today');
    await row.scrollIntoViewIfNeeded();
    await shots(page, '2-row');
    await page.locator('.tab.on .page').evaluate((el) => { el.scrollTop = 0; });

    await openAndBack(ali, () => circle.click(), seen);
    await openAndBack(ali, () => card.click(), seen);
    await row.scrollIntoViewIfNeeded();
    await openAndBack(ali, () => row.click(), seen);

    // nothing of ours reaches the page: two insets in the address, no referrer, no message, a sandbox without the app's window
    for (const r of seen) {
      expect(r.url()).toMatch(FULL);
      expect(r.headers()['referer'], 'no referrer').toBeUndefined();
    }
    await circle.click();
    await expect(page.frameLocator('iframe[title="GPA Quest"]').locator('#stub')).toBeVisible();
    const el = frame(page);
    await expect(el).toHaveAttribute('referrerpolicy', 'no-referrer');
    await expect(el).toHaveAttribute('allow', 'clipboard-write; web-share; autoplay; fullscreen');
    await expect(el).toHaveAttribute('sandbox', 'allow-scripts allow-same-origin allow-forms allow-popups allow-popups-to-escape-sandbox');
    const inside = page.frame({ url: FULL })!;
    await page.waitForTimeout(300);
    expect(await inside.evaluate(() => [document.referrer, location.href, (window as unknown as { got?: number }).got ?? 0])).toEqual(['', inside.url(), 0]);
    // the game has the whole screen, and is told where our capsule ends
    const box = (await el.boundingBox())!, view = page.viewportSize()!, cap = (await page.locator('.cap').first().boundingBox())!;
    expect([box.x, box.y, box.width, box.height]).toEqual([0, 0, view.width, view.height]);
    const top = +FULL.exec(inside.url())![1];
    expect(top).toBeGreaterThanOrEqual(Math.floor(cap.y + cap.height));
    expect(top).toBeLessThanOrEqual(cap.y + cap.height + 12);
    await ali.look('GPA Quest window');
    await shots(page, '3-window');
    await ali.back.press();
    await expect(frame(page)).toHaveCount(0);
    // vertical swipes: boot turned them off, the window turned nothing back on
    const swipes = await page.evaluate(() => (window as unknown as { __tg: { events: [string, { allow_vertical_swipe?: boolean } | null][] } }).__tg.events
      .filter(([type, d]) => type === 'web_app_setup_swipe_behavior' && d?.allow_vertical_swipe));
    expect(swipes).toEqual([]);
  });

  test('no network: a plain "could not open" with a retry that opens it', async ({ open, page, context }) => {
    const seen: Request[] = [];
    const ali = await open('Ali', { beforeOpen: (pg) => stub(pg, seen) });
    await page.bringToFront();
    const circle = page.getByRole('button', { name: ru['gq.name'], exact: true });
    await expect(circle).toBeVisible();
    await page.locator('.tab.on .page').evaluate((el) => { el.scrollTop = 0; }); // Today still filling in can hold a passing offset
    await openAndBack(ali, () => circle.click(), seen); // its chunk in, as after a first open
    ali.allow(/INTERNET_DISCONNECTED|Failed to fetch|Load failed|network/i);
    await context.setOffline(true);
    await circle.click();
    await expect(page.getByText(ru['gq.failed'], { exact: true })).toBeVisible();
    await expect(frame(page)).toHaveCount(0);
    await shots(page, '4-failed');
    await context.setOffline(false);
    await page.getByRole('button', { name: ru['common.retry'], exact: true }).click();
    await expect(page.frameLocator('iframe[title="GPA Quest"]').locator('#stub')).toBeVisible();
    await ali.back.press();
    await expect(frame(page)).toHaveCount(0);
  });

  test('not a tester: nothing of it', async ({ open, page }) => {
    const seen: Request[] = [];
    const dana = await open('Dana', { beforeOpen: (pg) => stub(pg, seen) });
    await page.bringToFront();
    await expect(page.locator('.tab.on .heroes, .tab.on .row').first()).toBeVisible();
    await expect(page.getByText(ru['gq.name'])).toHaveCount(0);
    await expect(page.getByText(ru['gq.title'])).toHaveCount(0);
    expect((await dana.api('/api/me') as { gpaquest?: boolean }).gpaquest).toBeUndefined();
    expect(seen).toEqual([]);
  });
});

test('switched off: nothing of it, the page never asked for', async ({ open, page }) => {
  const seen: Request[] = [], pics: string[] = [];
  page.on('request', (r) => { if (/gpaquest|\/assets\/(badge|banner)-/.test(r.url())) pics.push(r.url()); });
  const ali = await open('Ali', { beforeOpen: (pg) => stub(pg, seen) });
  await page.bringToFront();
  await expect(page.locator('.tab.on .heroes, .tab.on .row').first()).toBeVisible();
  await expect(page.getByText(ru['gq.name'])).toHaveCount(0);
  await expect(page.getByText(ru['gq.title'])).toHaveCount(0);
  expect((await ali.api('/api/me') as { gpaquest?: boolean }).gpaquest).toBeUndefined();
  await page.waitForTimeout(500);
  expect(seen).toEqual([]);
  expect(pics, 'none of its pictures loaded').toEqual([]);
  await page.locator('.tab.on .page').evaluate((el) => { el.scrollTop = 0; });
  await shots(page, '0-off');
});
