// The campus map's moves, one by one, for the films (e2e/map-motion.spec.ts) and the frame counts
// (e2e/map-moves.perf.ts): how each is reached (`ready`) and the tap or swipe that is the move itself (`move`).
import { expect, mapItem, type Phone } from './fixtures';
import ru from '../src/lib/i18n/ru';

const s = (k: keyof typeof ru) => ru[k] as string;
type Page = Phone['page'];
export type MapMove = { name: string; ready: (p: Phone) => Promise<void>; move: (p: Phone) => Promise<void> };

const floors = (page: Page) => page.getByRole('group', { name: s('map.floors') }).first();
const type = async (page: Page, room: string) => { for (const d of room) await page.locator('.pad').getByRole('button', { name: d, exact: true }).click(); };
const close = (el: ReturnType<Page['locator']>) => el.getByRole('button', { name: s('common.close'), exact: true });
const option = (page: Page, name: string, toggle = false) => page.getByRole(toggle ? 'menuitemcheckbox' : 'menuitemradio', { name, exact: true });

/** the map open and drawn */
export async function toMap({ page }: Phone) {
  await (await mapItem(page, s('map.open'))).click();
  await expect(floors(page)).toBeVisible();
  await page.waitForFunction(() => !!document.querySelector('.maplibregl-canvas') && !document.querySelector('.map-rim'));
  await page.waitForTimeout(1200);
}
async function toPad(p: Phone) { await toMap(p); await p.page.getByRole('button', { name: s('map.find') }).click(); await p.page.waitForTimeout(700); }
async function toRoom(p: Phone, room: string) {
  await toPad(p); await type(p.page, room);
  await p.page.getByRole('button', { name: s('pad.find'), exact: true }).click();
  await expect(p.page.getByRole('button', { name: s('map.other') })).toBeVisible();
  await p.page.waitForTimeout(1500); // the glide to it
}
async function toFrom(p: Phone) { await toRoom(p, '47'); await p.page.getByRole('button', { name: s('map.routeHere') }).click(); await p.page.waitForTimeout(700); await type(p.page, '305'); }
async function toWays(p: Phone) { await toFrom(p); await p.page.getByRole('button', { name: s('pad.showWays'), exact: true }).click(); await expect(p.page.locator('button.row.best')).toBeVisible(); await p.page.waitForTimeout(700); }
async function toStep(p: Phone) { await toWays(p); await p.page.locator('button.row.best').click(); await expect(p.page.getByRole('button', { name: s('route.next'), exact: true })).toBeVisible(); await p.page.waitForTimeout(1500); }
async function toMenu(p: Phone) { await toMap(p); await p.page.locator('.side + .more').getByRole('button', { name: s('common.more'), exact: true }).click(); await expect(option(p.page, s('map.freeNow'), true)).toBeVisible(); await p.page.waitForTimeout(700); }

export const MOVES: MapMove[] = [
  { name: 'a-open', ready: async ({ page }) => { await expect(await mapItem(page, s('map.open'))).toBeVisible(); await page.waitForTimeout(600); },
    move: ({ page }) => page.getByRole('menuitem', { name: s('map.open'), exact: true }).click() },
  { name: 'b-close', ready: toMap, move: ({ back }) => back.press() },
  { name: 'c-floor-rail', ready: toMap, move: ({ page }) => floors(page).locator('button').nth(3).click() },
  { name: 'c-floor-rail-down', ready: async (p) => { await toMap(p); await floors(p.page).locator('button').nth(3).click(); await p.page.waitForTimeout(1500); },
    move: ({ page }) => floors(page).locator('button').nth(1).click() },
  // a held mouse goes through the same handlers as a finger (WebKit has no touch to inject)
  { name: 'd-floor-swipe', ready: toMap, move: async ({ page }) => {
    await page.mouse.move(290, 470); await page.mouse.down();
    for (let i = 1; i <= 8; i++) await page.mouse.move(290 - i * 26, 470 + i);
    await page.mouse.up();
  } },
  { name: 'e-search-open', ready: toMap, move: ({ page }) => page.getByRole('button', { name: s('map.find') }).click() },
  { name: 'f-search-close', ready: toPad, move: ({ page }) => close(page.locator('.msheet.over')).click() },
  { name: 'g-keypad-places', ready: toPad, move: ({ page }) => page.getByRole('radio', { name: s('pad.entranceOrPlace') }).click() },
  { name: 'h-room-found', ready: async (p) => { await toPad(p); await type(p.page, '305'); await p.page.waitForTimeout(600); },
    move: ({ page }) => page.getByRole('button', { name: s('pad.find'), exact: true }).click() },
  { name: 'i-card-close', ready: (p) => toRoom(p, '305'), move: ({ page }) => close(page.locator('.msheet:not(.over)')).click() },
  { name: 'j-card-to-route', ready: (p) => toRoom(p, '305'), move: ({ page }) => page.getByRole('button', { name: s('map.routeHere') }).click() },
  { name: 'k-keypad-to-ways', ready: toFrom, move: ({ page }) => page.getByRole('button', { name: s('pad.showWays'), exact: true }).click() },
  { name: 'l-ways-to-step', ready: toWays, move: ({ page }) => page.locator('button.row.best').click() },
  { name: 'm-step-next', ready: toStep, move: ({ page }) => page.getByRole('button', { name: s('route.next'), exact: true }).click() },
  { name: 'n-step-to-ways', ready: toStep, move: ({ page }) => close(page.locator('.card[data-cover]')).click() },
  { name: 'o-theme', ready: toMenu, move: ({ page }) => option(page, s('map.darkMap'), true).click() },
  { name: 'p-version', ready: toMenu, move: ({ page }) => option(page, s('map.ver.main')).click() },
];
