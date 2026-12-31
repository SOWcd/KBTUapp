// GPA Quest's notices in Settings (screens/profile/SettingsSheet.svelte, qa.py --gpaquest-notices: Ali alone): the GPA Quest
// group on the Notifications page (after; before: the page without it, as for everyone without the feature), and the
// page the game opens over itself with {type:'gpaquest-notify-settings'}. At 375 and 320 px, both themes (the snap-* projects).
import { test, expect, settled, type Phone } from './fixtures';
import ru from '../src/lib/i18n/ru';

const notifications = async (p: Phone) => {
  const page = p.page;
  await page.getByRole('navigation', { name: ru['nav.label'] }).getByRole('button', { name: ru['tab.profile'], exact: true }).click();
  await page.getByRole('button', { name: ru['me.settings'], exact: true }).click();
  await page.clock.fastForward(3000);
  await page.getByRole('button', { name: new RegExp(`^${ru['me.notifications']}`) }).last().click();
  await page.clock.fastForward(1500);
  return page.getByRole('region', { name: ru['me.notifications'], exact: true }).last();
};

for (const [width, height] of [[375, 812], [320, 568]] as const) {
  test.describe(`GPA Quest notices, ${width}`, () => {
    test.use({ qaArgs: ['--gpaquest-notices'], viewport: { width, height } });

    test('the group on the Notifications page; main off greys the four', async ({ open }) => {
      const p = await settled(await open('Ali'));
      const pane = await notifications(p);
      const main = pane.getByRole('switch', { name: ru['gq.nMain'], exact: true });
      await expect(main).toBeChecked();
      await pane.evaluate((el) => { el.scrollTop = el.scrollHeight; }); // the whole group in the picture
      for (const k of ['gq.nDuel', 'gq.nClan', 'gq.nFriend', 'gq.nStreak'] as const) await expect(pane.getByRole('switch', { name: ru[k], exact: true })).toBeEnabled();
      await p.page.clock.fastForward(1000);
      await expect(p.page).toHaveScreenshot(`gpaquest-notices/after-${width}.png`, { animations: 'disabled' });
      // a synthetic tap: a row at the screen's bottom edge sits under the home bar's fade, which takes a real one
      await pane.getByRole('switch', { name: ru['gq.nDuel'], exact: true }).dispatchEvent('click');
      await expect(pane.getByRole('switch', { name: ru['gq.nDuel'], exact: true })).not.toBeChecked();
      await main.dispatchEvent('click');
      await p.page.clock.fastForward(1000);
      await expect(pane.getByRole('switch', { name: ru['gq.nClan'], exact: true })).toBeDisabled();
      await expect(pane.getByRole('switch', { name: ru['gq.nDuel'], exact: true })).not.toBeChecked(); // each keeps its position under the main one
      await expect(pane.getByRole('switch', { name: ru['gq.nClan'], exact: true })).toBeChecked();
    });

    test('the game asks for its switches: our page over it', async ({ open, page }) => {
      await page.route(/^https:\/\/gpaquest\.web\.app\//, (r) => r.fulfill({ contentType: 'text/html', body: `<!doctype html><p>stub</p><script>
        parent.postMessage({ type: 'gpaquest-ready' }, '*'); parent.postMessage({ type: 'gpaquest-notify-settings' }, '*');</script>` }));
      const p = await settled(await open('Ali'));
      await page.getByRole('button', { name: ru['gq.name'], exact: true }).first().click();
      await page.getByRole('button', { name: ru['gq.siGuest'] }).click();
      const pane = page.getByRole('region', { name: ru['gq.name'], exact: true }).last();
      await expect(pane.getByRole('switch', { name: ru['gq.nMain'], exact: true })).toBeVisible({ timeout: 15_000 });
      await page.clock.fastForward(1500);
      await expect(page).toHaveScreenshot(`gpaquest-notices/page-${width}.png`, { animations: 'disabled' });
      await p.back.press();
      await page.clock.fastForward(1500);
      await expect(page.locator('iframe[title="GPA Quest"]')).toBeVisible(); // Back: the game again
    });
  });

  test.describe(`GPA Quest notices off, ${width}`, () => {
    test.use({ qaArgs: ['--gpaquest-signin'], viewport: { width, height } });
    test('before: the Notifications page without the group', async ({ open }) => {
      const p = await settled(await open('Ali'));
      const pane = await notifications(p);
      await expect(pane.getByRole('switch', { name: ru['gq.nMain'], exact: true })).toHaveCount(0);
      await pane.evaluate((el) => { el.scrollTop = el.scrollHeight; });
      await p.page.clock.fastForward(1000);
      await expect(p.page).toHaveScreenshot(`gpaquest-notices/before-${width}.png`, { animations: 'disabled' });
    });
  });
}
