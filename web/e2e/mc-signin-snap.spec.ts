// Pictures for a person to look at (the CI artifact mc-signin), not golden snapshots.
import { mkdirSync } from 'node:fs';
import { test, expect } from './fixtures';
import ru from '../src/lib/i18n/ru';

test.use({ qaArgs: ['--mc', '--now', '1797318000'] });
const out = 'e2e/results/mc-signin';

for (const width of [375, 320]) {
  for (const state of ['guest', 'unconfirmed', 'eligible'] as const) {
    test(`SMP sign-in review ${state} at ${width}`, async ({ page, open, qa }, info) => {
      await page.setViewportSize({ width, height: width === 320 ? 568 : 812 });
      if (state === 'guest') qa.sql('DELETE FROM students WHERE user_id = 2;');
      if (state === 'unconfirmed') qa.sql('UPDATE students SET manual = 1, ms_oid = NULL WHERE user_id = 2;');
      const phone = await open('Ali', { path: '/?startapp=mc' });
      await page.bringToFront();
      if (state === 'eligible') await expect(page.getByLabel(ru['mc.nick'], { exact: true })).toBeVisible();
      else await expect(page.getByRole('button', { name: ru['mc.signIn'], exact: true })).toBeVisible();
      await phone.look(`SMP: ${state}, ${width}`);
      mkdirSync(out, { recursive: true });
      await page.screenshot({ path: `${out}/${state}-${width}-${info.project.metadata.theme}.png`, animations: 'disabled' });
    });
  }
}
