// A computer's window: the app as Telegram Desktop opens it (tgWebAppPlatform=tdesktop: the web app's own bar and side
// pills, as at kbtu.sow.kz) at its Mini App size and at three monitor sizes. Each screen is saved as a picture for a
// person to look at (e2e/results/wide, the snapshots workflow's artifact `wide`): nothing is compared. A few layout facts
// are checked: the tabs are a side rail on the left (no phone tab bar at the bottom), a sheet is a centred dialog, Escape closes it.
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
      // the tabs are a tall side rail on the left, never the phone's bar at the bottom
      const box = (await nav.boundingBox())!;
      expect.soft(box.x, 'the tabs on the left').toBeLessThan(w / 4);
      expect.soft(box.height, 'the tabs a tall rail').toBeGreaterThan(box.width);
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
    // the campus map, from the right pill; its "free now" rooms are off on this server: 404 by design (client.ts mapRooms)
    p.allow(/\/api\/map\/rooms 404$/);
    p.allow(/status of 404 \(Not Found\)$/);
    const menu = page.locator('header').getByRole('button', { name: tr('web.menu'), exact: true });
    if (await menu.isVisible()) { await menu.click(); await page.getByRole('menuitem', { name: tr('map.open'), exact: true }).click(); await page.waitForTimeout(2500); await shot(p, '8-map'); }
  });
}

// the photo viewer's bottom panel in its three looks (screens/sheets/PhotoViewer.svelte), at a phone's size: pictures only
for (const film of ['still', 'glide', 'line']) {
  test(`viewer ${film}`, async ({ page, open }) => {
    await page.setViewportSize({ width: 375, height: 812 });
    const p = await settled(await open('Ali'));
    await page.evaluate((v) => localStorage.setItem('kb-film', v), film);
    await page.locator('header').getByRole('button', { name: tr('web.menu'), exact: true }).click();
    await page.getByRole('menuitem', { name: tr('gallery.title'), exact: true }).click();
    await page.getByRole('region', { name: tr('gallery.title'), exact: true }).getByRole('button', { name: new RegExp(`^${tr('fc.photo')} \\d+$`) }).nth(2).click();
    await expect(page.locator(`.film.${film}`)).toBeVisible();
    await page.waitForTimeout(800);
    await shot(p, `viewer-${film}`);
  });
}
