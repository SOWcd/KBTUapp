// The Forum's transitions against a 60 Hz screen with the CPU 4x slower (sheet-open.config.ts), the same probe on
// either revision: a post out of its row and Back into it, the writing window out of the plus and its closing, the
// reactions opened and one picked, an answer sent.
//   xvfb-run -a npx playwright test -c sheet-open.config.ts forum --project=iphone-375-dark --project=android-375-dark
// The FORUM lines: the frames made and late in each move. What the moves look like is e2e/forum-motion.spec.ts.
import { test, expect } from './fixtures';
import { during } from './frames';
import { iosKeyboard } from './kb';
import ru from '../src/lib/i18n/ru';
import words from '../src/lib/i18n/forumb.ru';

const all = { ...ru, ...words };
const s = (k: keyof typeof all) => all[k] as string;

// pills: with the web app's own top bar, the capsule and its two pills over the moving page
for (const pills of [false, true]) test(`forum${pills ? ' with the pills' : ''}: a post opens and closes, the writing window opens and closes`, async ({ page, open }, info) => {
  await iosKeyboard(page);
  const p = await open('Ali', pills ? { platform: 'tdesktop' } : {});
  await page.bringToFront();
  await page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: new RegExp(`^${s('tab.forum')}`) }).click();
  const row = page.locator('[data-post="1"]');
  await expect(row.locator('article')).toContainText('hackathon');
  await row.locator('.open').scrollIntoViewIfNeeded(); // the tap itself must not scroll the feed
  await page.waitForTimeout(5000); // the launch's own work is outside the measure
  const thread = page.getByRole('dialog', { name: s('fct.title'), exact: true }), write = page.getByRole('dialog', { name: s('fc.new'), exact: true });
  const opening = await during(page, () => row.locator('.open').click({ position: { x: 200, y: 22 } }));
  await expect(thread.getByText('I can do the design, count me in')).toBeVisible();
  await page.waitForTimeout(600);
  const closing = await during(page, () => p.back.press());
  await expect(thread).toHaveCount(0);
  await page.waitForTimeout(600);
  const writing = await during(page, () => page.locator('[data-compose]').click());
  await expect(write).toBeVisible();
  await page.waitForTimeout(600);
  const leaving = await during(page, () => p.back.press());
  await expect(write).toHaveCount(0);
  await page.waitForTimeout(600);
  const reacting = await during(page, () => row.locator('.rx').click());
  const picking = await during(page, () => row.locator('.five button').nth(2).click());
  await row.locator('.open').click({ position: { x: 200, y: 22 } });
  await thread.getByRole('textbox').click();
  await thread.getByRole('textbox').pressSequentially('Count me in too', { delay: 20 });
  await page.waitForTimeout(900);
  const sending = await during(page, () => thread.getByRole('button', { name: s('forumb.send'), exact: true }).click());
  await expect(thread.locator('.row.mine')).toContainText('Count me in too');
  console.log(`FORUM ${JSON.stringify({ profile: info.project.name, pills, run: info.repeatEachIndex + 1, opening, closing, writing, leaving, reacting, picking, sending })}`);
});
