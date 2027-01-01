// Review pictures only. The QA account is made up, and nothing from the game is loaded.
import { test, expect } from './fixtures';
import { browserSession, door } from './gpaquest-browser';

test.use({ qaArgs: ['--gpaquest-signin'] });

for (const lang of ['ru', 'kk', 'en'] as const) {
  test(`GPA Quest browser question in ${lang}`, async ({ page, context, qa }, info) => {
    const theme = String(info.project.metadata.theme);
    await page.addInitScript((l) => localStorage.setItem('kb-lang', l), lang);
    await browserSession(qa, context);
    await page.bringToFront();
    for (const [width, height] of [[320, 568], [375, 812], [1280, 800]]) {
      await page.setViewportSize({ width, height });
      await page.goto(door(qa));
      await expect(page.locator('#gq-web-title')).toBeVisible();
      await expect(page.locator('html')).toHaveAttribute('lang', lang);
      await page.evaluate(() => document.fonts.ready.then(() => undefined));
      await page.screenshot({ path: `e2e/results/gpaquest-browser/${lang}-${width}-${theme}.png`, animations: 'disabled' });
    }
  });
}
