// Outside Telegram (a phone's browser, the Google Play app: a Chrome TWA) the phone's own Back is history.back(): it
// closes the top sheet like our Back pill does (lib/tg.ts backButton), and on the root screen it no longer finds one of
// ours to pop. Android's Chromium only; signed in as the stores' demo account (qa.py --demo), the one browser sign-in
// without Telegram.
import type { Page } from '@playwright/test';
import { test, expect } from './fixtures';
import en from '../src/lib/i18n/en';

test.use({ qaArgs: ['--demo'] });
test.skip(({ browserName }) => browserName !== 'chromium', 'the Android browser; history is the same in WebKit');

const DEMO = 'qa-demo-code-for-a-plain-browser-0123456789'; // server/tools/qa.py DEMO
const ours = (page: Page) => page.evaluate(() => !!(history.state as { kbBack?: number } | null)?.kbBack);
const pill = (page: Page) => page.getByRole('button', { name: en['web.back'] as string, exact: true });

test('the phone\'s Back closes the open sheet, our Back pill leaves no history behind', async ({ page, qa }) => {
  await page.addInitScript(() => {
    try { for (const k of ['kb-install', 'kb-open', 'andr.asked', 'andr.went']) localStorage.setItem(k, '1'); localStorage.setItem('kb-lang', 'en'); } catch { /* no storage */ }
  });
  // signed in (the cookie is the browser's), and the bot can write to the demo: no "notifications are off" moment
  expect((await page.request.get(`${qa.url}/play-demo?k=${DEMO}`, { maxRedirects: 0 })).status()).toBe(303);
  qa.sql(`UPDATE users SET can_dm = 1 WHERE tg_id = ${2 ** 52}`); // web_auth.DEMO_TG_ID
  await page.goto(qa.url);
  const event = page.getByRole('button', { name: 'Board games night', exact: true }).first();
  await expect(event).toBeVisible();
  // the demo account's launch sheet (verify in Telegram) is the first thing the phone's Back closes
  const verify = page.getByRole('button', { name: en['tgo.open'] as string, exact: true });
  await expect(verify).toBeVisible();
  await expect.poll(() => ours(page)).toBe(true);
  await page.evaluate(() => history.back());
  await expect(verify).toBeHidden();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect.poll(() => ours(page)).toBe(false);
  const depth = await page.evaluate(() => history.length);

  // open, then the phone's Back: the sheet closes, the app stays
  await event.click();
  await expect(page.getByRole('dialog')).toHaveCount(1);
  await expect.poll(() => ours(page)).toBe(true);
  await page.evaluate(() => history.back());
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(event).toBeVisible();
  expect(await ours(page)).toBe(false);

  // a sheet over a sheet: one Back each
  await event.click();
  const sheet = page.getByRole('dialog');
  await expect(sheet).toHaveCount(1);
  await sheet.getByRole('button', { name: 'Open Mic Club', exact: true }).click();
  await expect(sheet).toHaveCount(2);
  await page.evaluate(() => history.back());
  await expect(sheet).toHaveCount(1);
  await expect.poll(() => ours(page), { message: 'Back stepped forward to stay for the sheet left' }).toBe(true);
  await page.evaluate(() => history.back());
  await expect(sheet).toHaveCount(0);
  await expect.poll(() => ours(page)).toBe(false);

  // closed by our own Back pill: its history entry goes too, so the next phone Back isn't a dead press
  await event.click();
  await expect(sheet).toHaveCount(1);
  await pill(page).click();
  await expect(sheet).toHaveCount(0);
  await expect.poll(() => ours(page)).toBe(false);
  expect(await page.evaluate(() => history.length), 'no entries pile up').toBe(depth); // a popped entry stays ahead and the next push replaces it
  await expect(event).toBeVisible();
  expect(new URL(page.url()).origin).toBe(qa.url);
});
