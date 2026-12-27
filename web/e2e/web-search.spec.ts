// The web app (a phone's browser, outside Telegram): the side pills are there, so Search is always the bar's own
// field, on Profile too, never the mini app's sheet (that one is only where the bar isn't). Signed in as the stores'
// demo account (qa.py --demo), the one browser sign-in without Telegram; Chromium only, as WebKit drops the
// __Host- session cookie on plain-http 127.0.0.1.
import type { Page } from '@playwright/test';
import { test, expect } from './fixtures';
import en from '../src/lib/i18n/en';

test.use({ qaArgs: ['--demo'] });
test.skip(({ browserName }) => browserName !== 'chromium', 'the session cookie; the bar is the same in WebKit');

const DEMO = 'qa-demo-code-for-a-plain-browser-0123456789'; // server/tools/qa.py DEMO
const tr = (k: keyof typeof en) => en[k] as string;
const profileTab = (page: Page) => page.locator('nav').getByRole('button', { name: new RegExp(`^${tr('tab.profile')}`) }); // with its dot: a friend request waits

test('on Profile the Search pill opens the bar\'s field, not the sheet', async ({ page, qa }) => {
  await page.addInitScript(() => {
    try { for (const k of ['kb-install', 'kb-open', 'kb-push-offered']) localStorage.setItem(k, '1'); localStorage.setItem('kb-lang', 'en'); } catch { /* no storage */ }
  });
  expect((await page.request.get(`${qa.url}/play-demo?k=${DEMO}`, { maxRedirects: 0 })).status()).toBe(303);
  qa.sql(`UPDATE users SET can_dm = 1 WHERE tg_id = ${2 ** 52}`); // web_auth.DEMO_TG_ID
  await page.goto(qa.url);
  await expect(page.locator('html')).toHaveAttribute('data-pills', '');
  const profile = profileTab(page);
  await profile.click();
  await expect(profile).toHaveAttribute('aria-current', 'page');

  await page.locator('header').getByRole('button', { name: tr('web.search'), exact: true }).click();
  const field = page.locator('header').getByRole('searchbox');
  await expect(field).toBeFocused();
  await expect(field).toHaveAttribute('placeholder', tr('list.search'));
  await expect(page.getByRole('dialog')).toHaveCount(0);
  // the app's global results under the field; Profile stays the tab
  await field.fill('Board games');
  await expect(page.locator('.found').getByText('Board games night').first()).toBeVisible(); // (the Afisha's own card stays in its hidden tab)
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await page.locator('header').getByRole('button', { name: tr('common.close'), exact: true }).click();
  await expect(page.locator('.found')).toHaveCount(0);
  await expect(profile).toHaveAttribute('aria-current', 'page');
});

test('the last results clear the keyboard', async ({ page, qa }) => {
  await page.addInitScript(() => {
    try { for (const k of ['kb-install', 'kb-open', 'kb-push-offered']) localStorage.setItem(k, '1'); localStorage.setItem('kb-lang', 'en'); } catch { /* no storage */ }
    // a keyboard as a phone reports it: the visual viewport shorter by it (e2e/keyboard.spec.ts)
    const ev = new EventTarget(); let kb = 0;
    const fake = { get width() { return innerWidth; }, get height() { return innerHeight - kb; }, offsetTop: 0, offsetLeft: 0, pageTop: 0, pageLeft: 0, scale: 1,
      addEventListener: ev.addEventListener.bind(ev), removeEventListener: ev.removeEventListener.bind(ev) };
    Object.defineProperty(window, 'visualViewport', { get: () => fake, configurable: true });
    (window as unknown as { __kb: (px: number) => void }).__kb = (px) => { kb = px; ev.dispatchEvent(new Event('resize')); };
  });
  expect((await page.request.get(`${qa.url}/play-demo?k=${DEMO}`, { maxRedirects: 0 })).status()).toBe(303);
  qa.sql(`UPDATE users SET can_dm = 1 WHERE tg_id = ${2 ** 52}`);
  await page.goto(qa.url);
  await profileTab(page).click();
  await page.locator('header').getByRole('button', { name: tr('web.search'), exact: true }).click();
  await page.locator('header').getByRole('searchbox').fill('Board games');
  const found = page.locator('.found');
  await expect(found.getByText('Board games night').first()).toBeVisible();
  await page.evaluate(() => (window as unknown as { __kb: (px: number) => void }).__kb(300));
  await expect.poll(() => found.evaluate((el) => parseFloat(getComputedStyle(el).paddingBottom))).toBeGreaterThanOrEqual(300);
});
