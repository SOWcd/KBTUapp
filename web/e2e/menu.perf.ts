// The app's menu in Telegram on a phone (the four dots, ui/Nav): opened and closed with the sheets' config, the same
// probe on either revision:
//   xvfb-run -a npx playwright test -c sheet-open.config.ts menu --project=iphone-375-dark
// The frames the page made while the menu opens and while it closes against a 60 Hz screen's (the CPU 4x slower), and
// its pictures closed and open. REC=1: the same recorded (the webkit project too), nothing measured.
import { test, expect } from './fixtures';
import { during } from './frames';
import ru from '../src/lib/i18n/ru';

const REC = !!process.env.REC;
test.use({ video: REC ? 'on' : 'off' });

test('menu: the four dots open and close', async ({ page, open }, info) => {
  await open('Ali');
  await page.bringToFront();
  const dots = page.getByRole('button', { name: ru['web.menu'] as string, exact: true });
  const item = page.getByRole('menuitem', { name: ru['page.news'] as string });
  await expect(dots).toBeVisible();
  await page.waitForTimeout(5000); // the launch's own work, and the menu's chunk in its idle moment, are outside the measure
  const shot = (name: string) => page.screenshot({ path: `e2e/results/menu/${name}-${info.project.name}.png` });
  if (!REC) await shot('closed');
  const opening = await during(page, () => dots.tap());
  await expect(item).toBeVisible();
  if (!REC) await shot('open');
  const closing = await during(page, () => page.keyboard.press('Escape'));
  await expect(item).toHaveCount(0);
  if (REC) { // twice more for the eye, at a finger's pace
    for (let i = 0; i < 2; i++) { await dots.tap(); await page.waitForTimeout(900); await page.keyboard.press('Escape'); await page.waitForTimeout(900); }
    return;
  }
  console.log(`MENU ${JSON.stringify({ profile: info.project.name, run: info.repeatEachIndex + 1, opening, closing })}`);
});
