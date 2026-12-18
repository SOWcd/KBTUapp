// /join (web/public/join.html), the volunteers' page: a button per AI assistant hands it the page. Each look (the
// default, and ?v=2) is saved as a picture for a person to look at (e2e/results/join, CI's artifact `join`): nothing
// is compared. Checked: the two links carry the question, nothing runs past the screen, "copy" gives the whole text.
import { mkdirSync } from 'node:fs';
import { test, expect } from './fixtures';

const OUT = 'e2e/results/join';

for (const theme of ['dark', 'light'] as const) {
  for (const [look, width] of [['', 375], ['', 320], ['?v=2', 375], ['?v=2', 320]] as const) {
    test(`join ${theme} ${width} ${look || 'default'}`, async ({ page, qa }) => {
      await page.setViewportSize({ width, height: width === 320 ? 568 : 812 });
      await page.emulateMedia({ colorScheme: theme });
      await page.goto(`${qa.url}/join.html${look}`);
      for (const id of ['gpt', 'claude']) await expect(page.locator(`#${id}`)).toHaveAttribute('href', /\?q=.*%2Fjoin/);
      await expect(page.locator('#gem')).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth), 'nothing past the screen').toBeLessThanOrEqual(width);
      mkdirSync(OUT, { recursive: true });
      const name = `${look ? 'tiles' : 'list'}-${theme}-${width}`;
      await page.screenshot({ path: `${OUT}/${name}.png`, animations: 'disabled' });
      if (width === 375 && !look) {
        await page.locator('#all summary').click();
        await page.screenshot({ path: `${OUT}/${name}-tasks.png`, animations: 'disabled', fullPage: true });
      }
    });
  }
}

test('copy gives the tasks and the instructions', async ({ page, qa, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  await page.goto(`${qa.url}/join.html`);
  await page.locator('#copy').click();
  await expect.poll(() => page.evaluate(() => navigator.clipboard.readText())).toMatch(/ON-1[\s\S]*OFF-4[\s\S]*INSTRUCTIONS FOR AN AI ASSISTANT/);
});
