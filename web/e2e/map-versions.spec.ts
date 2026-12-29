// The campus map's three maps (ours, Uni-Q's, the 2023 plan): any to any from the menu, the building staying where it
// is at the same size on the same floor, the menu and the floors' bar keeping their shape, no empty frame on the way.
// Its videos and pictures are kept for a person to look at (CI's artifact `map-versions`): nothing compared.
import type { Page } from '@playwright/test';
import { test, expect, mapItem } from './fixtures';
import ru from '../src/lib/i18n/ru';

test.use({ video: { mode: 'on', size: { width: 375, height: 812 } } });
const tr = (k: keyof typeof ru) => ru[k] as string;
type Ver = 'kbtu' | 'main' | 'old';
/** the middle of our map on each sheet, and each sheet's width in plan units (screens/map/planUnits.ts) */
const SHEETS = { kbtu: [0.5, 0.5, 1000], main: [0.499952, 0.535368, 1233.12], old: [0.5, 0.508065, 1240] } as const;
const ALL: [Ver, Ver][] = [['kbtu', 'main'], ['main', 'old'], ['old', 'kbtu'], ['kbtu', 'old'], ['old', 'main'], ['main', 'kbtu']];

/** where the building's middle is on screen and how big it is drawn */
async function building(page: Page, ver: Ver) {
  const [u, v, units] = SHEETS[ver], r = (await page.locator('.map-shell .plan').boundingBox())!;
  return { x: r.x + u * r.width, y: r.y + v * r.height, size: r.width / units * 1000 };
}
const floors = (page: Page) => page.getByRole('group', { name: tr('map.floors') });
const boxes = (page: Page, sel: string) => page.locator(sel).evaluateAll((els) => els.map((el) => { const r = el.getBoundingClientRect(); return [r.x, r.y, r.width, r.height].map(Math.round).join(); }));
async function menu(page: Page) {
  await page.locator('.side + .more').getByRole('button', { name: tr('common.more'), exact: true }).click();
  await expect(page.locator('.menu.choices')).toBeVisible();
  await page.waitForTimeout(600); // it has grown to its size
}

test('any map to any other: the same place, size and floor, no empty frame', async ({ open }, info) => {
  test.setTimeout(150_000);
  const { page } = await open('Ali');
  await page.route('**/api/map/rooms', (r) => r.fulfill({ json: { updated: '', rooms: {} } }));
  await (await mapItem(page, tr('map.open'))).click();
  await expect(floors(page)).toBeVisible();
  await expect(page.locator('.gl canvas.maplibregl-canvas')).toBeVisible();
  await page.waitForTimeout(2500); // the opening, the first tiles

  // every frame from here on: the picture under the map is there
  await page.evaluate(() => {
    const w = window as unknown as { empty: number; seen: number }; w.empty = w.seen = 0;
    const look = () => {
      const im = document.querySelector<HTMLImageElement>('.map-shell .first img:not(.ghost)');
      w.seen++; if (!im?.complete || !im.naturalWidth) w.empty++;
      requestAnimationFrame(look);
    };
    requestAnimationFrame(look);
  });

  let rows: string[] | undefined;
  const bar = await boxes(page, '.side .rail button');
  const round = async (name: string, floor: number) => {
    const was = await building(page, 'kbtu');
    for (const [from, to] of ALL) {
      await menu(page);
      const panel = page.locator('.menu.choices');
      const items = panel.getByRole('menuitemradio'), now = await boxes(page, '.menu.choices .choice');
      expect(now, 'three versions of one map, always in the same places').toEqual(rows ??= now);
      expect(now).toHaveLength(3);
      await expect(panel.getByRole('group', { name: tr('map.versionsTitle'), exact: true })).toBeVisible();
      await expect(panel.getByRole('menuitemcheckbox')).toHaveCount(2);
      for (const [i, version] of (['kbtu', 'main', 'old'] as const).entries()) {
        await expect(items.nth(i)).toHaveAccessibleName(tr(`map.ver.${version}`));
        await expect(items.nth(i).locator('img')).toHaveAttribute('src', /\/f1\//);
      }
      await expect(panel.locator('[role="menuitemradio"][aria-checked="true"]')).toHaveCount(1);
      await expect(page.getByRole('menuitemradio', { name: tr(`map.ver.${from}`), exact: true })).toHaveAttribute('aria-checked', 'true');
      const free = panel.getByRole('menuitemcheckbox', { name: tr('map.freeNow'), exact: true });
      await (from === 'old' ? expect(free).toBeDisabled() : expect(free).toBeEnabled());
      await page.getByRole('menuitemradio', { name: tr(`map.ver.${to}`), exact: true }).click();
      await page.waitForTimeout(1200);
      const is = await building(page, to);
      expect.soft(Math.abs(is.x - was.x), `${name}, ${from} to ${to}: x`).toBeLessThan(1);
      expect.soft(Math.abs(is.y - was.y), `${name}, ${from} to ${to}: y`).toBeLessThan(1);
      expect.soft(Math.abs(is.size - was.size), `${name}, ${from} to ${to}: size`).toBeLessThan(1);
      expect.soft(await boxes(page, '.side .rail button'), 'the floors\' bar stays as it is').toEqual(bar);
      const on = floors(page).locator('button').nth(floor), base = floors(page).locator('button').first();
      await expect(on).toHaveAttribute('aria-pressed', 'true');
      await (to === 'old' ? expect(base).toHaveAttribute('aria-disabled', 'true') : expect(base).not.toHaveAttribute('aria-disabled', 'true'));
      await page.screenshot({ path: `e2e/results/mapver/${info.project.name}-${name}-${from}-${to}.png` });
    }
  };
  await round('whole', 1);
  // closer, off the middle, on another floor
  await floors(page).locator('button').nth(2).click();
  await page.waitForTimeout(800);
  const { width, height } = page.viewportSize()!;
  for (let i = 0; i < 2; i++) await page.mouse.click(width * 0.8, height * 0.4);
  await page.waitForTimeout(1200);
  await round('close', 2);

  const { empty, seen } = await page.evaluate(() => { const w = window as unknown as { empty: number; seen: number }; return { empty: w.empty, seen: w.seen }; });
  expect(seen).toBeGreaterThan(100);
  expect(empty, 'no frame without a map').toBe(0);

  // the basement: the 2023 plan has none, so it is dimmed there
  await floors(page).locator('button').first().click();
  await menu(page);
  await expect(page.getByRole('menuitemradio', { name: tr('map.ver.old'), exact: true })).toBeDisabled();
});

test('every opening starts on our map, whatever was picked before', async ({ page, open }) => {
  await page.addInitScript(() => localStorage.setItem('kb-map', 'main')); // a pick kept by an older version of the app
  await open('Ali');
  await page.route('**/api/map/rooms', (r) => r.fulfill({ json: { updated: '', rooms: {} } }));
  await (await mapItem(page, tr('map.open'))).click();
  await expect(floors(page)).toBeVisible();
  await menu(page);
  await expect(page.getByRole('menuitemradio', { name: tr('map.ver.kbtu'), exact: true })).toHaveAttribute('aria-checked', 'true');
});
