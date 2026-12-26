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
