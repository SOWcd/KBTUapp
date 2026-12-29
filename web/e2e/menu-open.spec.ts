// The app's menu (ui/places.ts, held from the bar's corner): each of its five places opens out of the menu's button and
// Back takes it away again, from rest and in the middle of the opening (the door, lib/state/sheets irisOpen); nothing
// of the opening is left on the page after it. How it looks: e2e/menu-open-motion.spec.ts.
import { test, expect, settled, mapItem } from './fixtures';
import ru from '../src/lib/i18n/ru';

const s = (k: keyof typeof ru) => ru[k] as string;

test('each place of the menu opens and Back closes it', async ({ open }) => {
  const p = await settled(await open('Ali', { platform: 'ios' })), { page } = p;
  p.allow(/\/api\/map\/rooms 404$/);
  p.allow(/status of 404 \(Not Found\)$/);
  const dialog = (key: keyof typeof ru) => page.getByRole('dialog', { name: s(key), exact: true });
  const places = [
    ['map.open', page.locator('.map-shell')],
    ['games.title', dialog('games.title')],
    ['page.news', dialog('page.news')],
    ['page.feed', dialog('page.feed')],
    ['anthem.title', dialog('anthem.title')],
  ] as const;
  const home = async () => {
    await expect(page.locator('.door-wake, .door-ring')).toHaveCount(0); // the ripples are gone with the move
    await expect(page.locator('.mapb')).toBeVisible();                   // the bar is back, its corner to open the next from
  };
  // one list, one order, whichever button opens it: KRI held here, Telegram's four dots
  const names = places.map(([key]) => s(key));
  await mapItem(page, names[0]);
  await expect(page.getByRole('menuitem')).toHaveText(names);
  await page.keyboard.press('Escape');
  await expect(page.getByRole('menuitem')).toHaveCount(0);
  await page.getByRole('button', { name: s('web.menu'), exact: true }).click();
  await expect(page.locator('.panel .lb')).toHaveText(names);
  await page.keyboard.press('Escape');
  await expect(page.locator('.panel')).toHaveCount(0);
  for (const [key, screen] of places) {
    await test.step(s(key), async () => {
      await (await mapItem(page, s(key))).click();
      await expect(screen).toBeVisible();
      await expect(page.locator('.door-on')).toHaveCount(0); // at rest: its own shape again
      await p.back.press();
      await expect(screen).toHaveCount(0);
      await home();
      // Back in the middle of the opening: the same way home
      await (await mapItem(page, s(key))).click();
      await expect(screen).toBeAttached();
      await p.back.press();
      await expect(screen).toHaveCount(0);
      await home();
    });
  }
});

// the web bar's tile menu in each language: every name whole and 12 px inside the glass (the anthem's, in Kazakh, is
// the longest: it used to reach into the tiles' gap, 4 px from the edge)
for (const lang of ['ru', 'kk', 'en'] as const) test(`the tile menu's names stand inside its glass: ${lang}`, async ({ open, page }) => {
  await page.addInitScript((l) => { try { localStorage.setItem('kb-lang', l); } catch { /* storage blocked */ } }, lang);
  await settled(await open('Ali', { platform: 'tdesktop' }));
  await page.locator('header button.more').click();
  if (lang === 'ru') await expect(page.locator('header .grid .lb')).toHaveText((['map.open', 'games.title', 'page.news', 'page.feed', 'anthem.title'] as const).map(s));
  const worst = () => page.evaluate(() => {
    const g = document.querySelector('header .shelf.open')?.getBoundingClientRect();
    const names = [...document.querySelectorAll<HTMLElement>('header .grid .lb')];
    if (!g || !names.length || names.some((l) => l.scrollWidth > l.clientWidth)) return -1; // closed, or a name cut short
    return Math.min(...names.map((l) => { const r = l.getBoundingClientRect(); return Math.min(r.left - g.left, g.right - r.right); }));
  });
  await expect.poll(worst).toBeGreaterThanOrEqual(11.5); // once its spring has settled
});
