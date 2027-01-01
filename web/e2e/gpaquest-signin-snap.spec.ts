// GPA Quest's sign-in sheet (screens/afisha/GpaQuest.svelte, qa.py --gpaquest-signin: Ali alone), the first open before
// any yes: our sheet alone, the game not loaded under it. At 375 and 320 px, both themes (the snap-* projects).
import { test, expect, settled } from './fixtures';
import ru from '../src/lib/i18n/ru';

test.use({ qaArgs: ['--gpaquest-signin'] });

for (const [width, height] of [[375, 812], [320, 568]] as const) test(`GPA Quest sign-in sheet, ${width}`, async ({ open, page }) => {
  const asked: string[] = [];
  await page.route(/^https:\/\/gpaquest\.web\.app\//, (r) => { asked.push(r.request().url()); return r.fulfill({ contentType: 'text/html', body: '<p>stub</p>' }); });
  const p = await settled(await open('Ali'));
  await page.setViewportSize({ width, height });
  await page.getByRole('button', { name: ru['gq.name'], exact: true }).click();
  await expect(page.getByRole('heading', { name: ru['gq.siTitle'] })).toBeVisible();
  await page.clock.fastForward(3000);
  await expect(page.locator('.gq .scene.in')).toHaveCount(1); // the words come once the door has settled
  await expect(page.locator('iframe[title="GPA Quest"]')).toHaveCount(0);
  expect(asked, 'the game is not loaded under the sheet').toEqual([]);
  await p.look(`gpaquest sign-in ${width}`);
  await expect(page).toHaveScreenshot(`gpaquest-signin/${width}.png`, { animations: 'disabled' });
});
