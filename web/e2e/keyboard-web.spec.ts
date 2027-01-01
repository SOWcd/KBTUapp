// KBTU App on an Android home screen (no Telegram): the system shrinks the whole window for the keyboard. What stands
// on the keyboard stood that much too high, off the top of the screen: nobody could write a post (a student's film, Jan 1).
import type { Page } from '@playwright/test';
import { test, expect } from './fixtures';
import en from '../src/lib/i18n/en';

test.use({ qaArgs: ['--demo'], viewport: { width: 390, height: 844 },
  userAgent: 'Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/130.0.0.0 Mobile Safari/537.36' });
test.skip(({ browserName }) => browserName !== 'chromium', 'Android; the session cookie (e2e/web-search.spec.ts)');

const DEMO = 'qa-demo-code-for-a-plain-browser-0123456789'; // server/tools/qa.py DEMO
const tr = (k: keyof typeof en) => en[k] as string;
const FULL = 844, UP = 480; // the window without and with a keyboard

const FIELDS = [
  { name: 'a new post', bar: '.write .bar', open: (p: Page) => p.getByRole('button', { name: tr('fc.new'), exact: true }).click() },
  { name: 'an answer', bar: '.thread .pen', open: (p: Page) => p.locator('article', { hasText: 'Who wants to team up for the hackathon' })
    .getByRole('button', { name: new RegExp(`^${tr('fc.comments')}: \\d+`) }).click() },
  { name: 'the assistant', bar: '.sheet .cmp', open: (p: Page) => p.getByRole('button', { name: tr('as.askAi'), exact: true }).click() },
];
for (const f of FIELDS) test(`${f.name} stands on the keyboard of an Android home-screen app`, async ({ page, qa }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.addInitScript(() => { for (const k of ['kb-install', 'kb-open', 'kb-push-offered']) localStorage.setItem(k, '1'); localStorage.setItem('kb-lang', 'en'); });
  expect((await page.request.get(`${qa.url}/play-demo?k=${DEMO}`, { maxRedirects: 0 })).status()).toBe(303);
  qa.sql(`UPDATE users SET can_dm = 1 WHERE tg_id = ${2 ** 52}`); // web_auth.DEMO_TG_ID
  await page.goto(qa.url);
  await page.locator('nav').getByRole('button', { name: new RegExp(`^${tr('tab.forum')}`) }).click();
  await f.open(page);
  const bar = page.locator(f.bar), field = bar.locator('textarea');
  await field.click();
  await page.setViewportSize({ width: 390, height: UP });
  // whole in what the keyboard leaves, and right on it
  await expect.poll(async () => { const b = (await bar.boundingBox())!; return b.y > 0 && b.y + b.height > UP - 12 && b.y + b.height <= UP; }).toBe(true);
  await field.fill('A few words');
  const b = (await field.boundingBox())!;
  expect(b.y).toBeGreaterThan(60); // under the capsule
  expect(b.y + b.height).toBeLessThanOrEqual(UP);
  await field.blur();
  await page.setViewportSize({ width: 390, height: FULL });
  await expect.poll(() => page.evaluate(() => Math.round(document.querySelector('#app')!.getBoundingClientRect().bottom))).toBe(FULL);
});
