// A computer's window: the app as Telegram Desktop opens it (tgWebAppPlatform=tdesktop: the web app's own bar and side
// pills, as at kbtu.sow.kz) at its Mini App size and at three monitor sizes. Each screen is saved as a picture for a
// person to look at (e2e/results/wide, the snapshots workflow's artifact `wide`): nothing is compared. A few layout facts
// are checked: the tabs stand on the top (no phone tab bar at the bottom), a sheet is a centred dialog, Escape closes it.
import { mkdirSync } from 'node:fs';
import { test, expect, settled, type Phone } from './fixtures';
import ru, { type Key } from '../src/lib/i18n/ru';

const OUT = 'e2e/results/wide';
const tr = (k: Key) => ru[k] as string;
const SIZES = [[384, 640], [1280, 800], [1440, 900], [1920, 1080]] as const;

async function shot(p: Phone, name: string) {
  await p.page.clock.fastForward(5000); // the capsule and the toasts at rest
  mkdirSync(OUT, { recursive: true });
  const { width } = p.page.viewportSize()!;
  await p.page.screenshot({ path: `${OUT}/${width}-${name}.png`, animations: 'disabled' });
}

for (const [w, h] of SIZES) {
  test(`${w}x${h}`, async ({ page, open }) => {
    test.setTimeout(180_000);
    await page.setViewportSize({ width: w, height: h });
    const p = await settled(await open('Ali'));
    const nav = page.locator('nav.nav');
    await shot(p, '1-afisha');
    if (w >= 800) {
      // the tabs are a navigation on the top, never the phone's bar at the bottom
      const box = (await nav.boundingBox())!;
      expect.soft(box.y, 'the tabs on the top').toBeLessThan(h / 3);
    }
    for (const [k, name] of [['tab.forum', '2-forum'], ['page.clubs', '3-clubs'], ['tab.profile', '4-profile']] as [Key, string][]) {
      await nav.getByRole('button', { name: new RegExp(`^${tr(k)}`) }).click();
      await page.waitForTimeout(600);
      await shot(p, name);
    }
    // an event: a sheet; on a computer a centred dialog, Escape closes it
    await nav.getByRole('button', { name: new RegExp(`^${tr('tab.afisha')}`) }).click();
    await page.getByRole('button', { name: 'Board games night', exact: true }).first().click();
    const dialog = page.getByRole('dialog').first();
    await expect(dialog).toBeVisible();
    await page.waitForTimeout(800);
    await shot(p, '5-event');
    if (w >= 800) {
      const d = (await dialog.boundingBox())!;
      expect.soft(Math.abs(d.x + d.width / 2 - w / 2), 'the dialog centred').toBeLessThan(4);
    }
    await page.keyboard.press('Escape');
    await expect(page.getByRole('dialog')).toHaveCount(0);
    // the settings: a tall sheet
    await nav.getByRole('button', { name: new RegExp(`^${tr('tab.profile')}`) }).click();
    await page.getByRole('button', { name: tr('me.settings'), exact: true }).click();
    await page.waitForTimeout(800);
    await shot(p, '6-settings');
    await page.keyboard.press('Escape');
    await page.waitForTimeout(600);
    // keyboard: Tab walks to a control and its focus is visible
    await page.keyboard.press('Tab');
    await page.keyboard.press('Tab');
    await shot(p, '7-focus');
    // the campus map, from the quick launch
    const menu = page.locator('header').getByRole('button', { name: tr('web.menu'), exact: true });
    if (await menu.isVisible()) {
      await menu.click();
      const map = page.getByRole('menuitem', { name: tr('map.open'), exact: true });
      if (await map.isVisible()) { await map.click(); await page.waitForTimeout(2500); await shot(p, '8-map'); }
    }
  });
}
