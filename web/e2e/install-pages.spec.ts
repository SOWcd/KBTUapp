// /install and /android, the two pages a new student opens before the app: each is saved as a picture for a person to
// look at (e2e/results/join, CI's artifact `join`): nothing is compared. Checked: nothing runs past the screen.
import { mkdirSync } from 'node:fs';
import { devices } from '@playwright/test';
import { test, expect } from './fixtures';

const OUT = 'e2e/results/join';
const IPHONE = devices['iPhone 15'].userAgent, PIXEL = devices['Pixel 7'].userAgent;
// the Android page keeps its step in localStorage
const PAGES = [['install', IPHONE, 0], ['install', PIXEL, 0], ['android', PIXEL, 0], ['android', PIXEL, 2]] as const;

for (const theme of ['dark', 'light'] as const) for (const width of [375, 320]) for (const [name, userAgent, step] of PAGES) {
  const shot = `${name}-${userAgent === IPHONE ? 'iphone' : 'pixel'}-${step}-${theme}-${width}`;
  test.describe(shot, () => {
    test.use({ userAgent, colorScheme: theme, viewport: { width, height: width === 320 ? 568 : 812 } });
    test('picture', async ({ page, qa }) => {
      await page.addInitScript((s) => localStorage.setItem('android.step', String(s)), step);
      await page.goto(`${qa.url}/${name}.html`);
      await expect(page.locator('h1')).not.toBeEmpty();
      expect(await page.evaluate(() => document.documentElement.scrollWidth), 'nothing past the screen').toBeLessThanOrEqual(width);
      mkdirSync(OUT, { recursive: true });
      await page.screenshot({ path: `${OUT}/${shot}.png`, animations: 'disabled', fullPage: true });
    });
  });
}

for (const theme of ['dark', 'light'] as const) test(`an iPhone's Safari gets the Home Screen steps before the sign-in, once (${theme})`, async ({ browser, qa }) => {
  // its own context: the harness's page has already pressed "Continue in browser"
  const context = await browser.newContext({ userAgent: IPHONE, colorScheme: theme, viewport: { width: 375, height: 812 }, locale: 'ru-RU', serviceWorkers: 'block' });
  const page = await context.newPage(), entrance = page.locator('main.entrance .enter');
  await page.route('https://telegram.org/**', (r) => r.fulfill({ contentType: 'text/javascript', body: '' }));
  await page.goto(`${qa.url}/?browser`); // an address with something in it is never sent to the steps
  await expect(entrance).toBeVisible();
  await page.goto(qa.url);
  const on = page.locator('#browser');
  await expect(on).toBeVisible();
  await expect(page).toHaveURL(`${qa.url}/install?first`);
  mkdirSync(OUT, { recursive: true });
  await page.screenshot({ path: `${OUT}/first-iphone-${theme}-375.png`, animations: 'disabled' });
  await on.click();
  await expect(entrance).toBeVisible();
  await page.waitForTimeout(1500);
  await page.screenshot({ path: `${OUT}/first-iphone-after-${theme}-375.png`, animations: 'disabled' });
  await page.goto(qa.url);
  await expect(entrance).toBeVisible();
  await page.goto(`${qa.url}/install`); // opened by hand: no such button
  await expect(page.locator('h1')).not.toBeEmpty();
  await expect(on).toBeHidden();
  await context.close();
});
