// Telegram on a computer, the `desktop` project: the app opened the way Telegram Desktop opens it
// (tgWebAppPlatform=tdesktop) in its Mini App window's size, with a mouse. Telegram's Close, Back and menu are in that
// window's own header there, above the page, so the corners beside the capsule are the app's: the web app's side pills
// stand in them (ui/StandaloneBar), the same bar as the web app, its Back included (owner, Nov 29).
import { test, expect, settled, type Phone } from './fixtures';
import ru, { type Key } from '../src/lib/i18n/ru';

const tr = (k: Key) => ru[k] as string;
const pill = (p: Phone, k: Key) => p.page.locator('header').getByRole('button', { name: tr(k), exact: true });
/** the quick launch: a round button at the tab bar's left end (ui/Launcher), under the thumb */
const launch = (p: Phone) => p.page.getByRole('button', { name: tr('web.menu'), exact: true });

/** the screen checked, then (in the Linux browser) compared with its picture, as e2e/snap.spec.ts does */
async function shot(p: Phone, name: string) {
  await p.look(name);
  if (!process.env.PW_WS) return;
  await p.page.clock.fastForward(5000);
  await expect(p.page).toHaveScreenshot(`${name}.png`, { style: '* { --gx: 0 !important; --gy: 0 !important; }' });
}

test('the home screen', async ({ open }) => {
  const p = await settled(await open('Ali'));
  await expect(p.page.locator('html')).toHaveAttribute('data-pills', '');
  await expect(pill(p, 'web.search')).toBeVisible();
  await expect(launch(p)).toBeVisible();
  await shot(p, 'desktop-home');
  // the left pill is the tab's search: it stretches into the bar's field and filters the Afisha
  await pill(p, 'web.search').click();
  await p.page.locator('header').getByRole('searchbox').fill('Board games');
  await expect(p.page.getByText('Open Mic: stand-up and music')).toHaveCount(0);
  await expect(p.page.getByText('Board games night').first()).toBeVisible();
  // the quick launch opens from its button by the tab bar
  await p.page.locator('header').getByRole('button', { name: tr('common.close'), exact: true }).click();
  await launch(p).click();
  await expect(p.page.getByRole('menuitem', { name: tr('page.news'), exact: true })).toBeVisible();
  await shot(p, 'desktop-menu');
});

// the same bar on a phone (the home-screen web app): the quick launch within the thumb's reach, at 375 and 430 px
for (const [w, h] of [[375, 812], [430, 932]]) test(`the quick launch on a ${w} px phone`, async ({ page, open }) => {
  await page.setViewportSize({ width: w, height: h });
  const p = await settled(await open('Ali'));
  await shot(p, `phone-home-${w}`);
  await launch(p).click();
  await expect(p.page.getByRole('menuitem', { name: tr('page.news'), exact: true })).toBeVisible();
  const [b, n] = await Promise.all([launch(p).boundingBox(), p.page.locator('nav.nav').boundingBox()]);
  expect(b!.y, 'within the thumb\'s reach: beside the tab bar').toBeGreaterThan(h * 0.8);
  expect(b!.x + b!.width, 'left of the tabs').toBeLessThan(n!.x);
  await shot(p, `phone-menu-${w}`);
});

test('an event open', async ({ open }) => {
  const p = await settled(await open('Ali', { path: '/?startapp=ev_1' })); // the Open Mic by its link
  await expect(p.page.getByRole('dialog').filter({ hasText: 'Atrium' })).toBeVisible();
  await expect.poll(() => p.back.shown(), { message: 'Telegram\'s Back, in its window header' }).toBe(true);
  // exactly the web app's bar (owner, Nov 29): the left pill turns into Back; the right one is the event's Share
  await expect(p.page.getByRole('button', { name: tr('web.back'), exact: true })).toHaveCount(1);
  await expect(p.page.getByRole('dialog').filter({ hasText: 'Atrium' }).locator('.acts button')).toHaveCount(1); // the save; Share is the pill
  await expect(pill(p, 'event.share')).toBeVisible();
  await shot(p, 'desktop-event');
  await p.page.getByRole('button', { name: tr('web.back'), exact: true }).click();
  await expect(launch(p)).toBeVisible();
});

test('a photo open: its actions are named under ⋯, never one blind tap', async ({ open }) => {
  const p = await settled(await open('Ali'));
  await launch(p).click();
  await p.page.getByRole('menuitem', { name: tr('gallery.title'), exact: true }).click();
  await p.page.getByRole('button', { name: new RegExp(`^${tr('fc.photo')} \\d+$`) }).first().click();
  await pill(p, 'common.more').click();
  await expect(p.page.getByRole('menuitem', { name: tr('cm.report'), exact: true })).toBeVisible();
});

test('wide Events page puts navigation and featured cards above the agenda', async ({ page, open }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  const p = await settled(await open('Ali'));
  const nav = p.page.locator('nav.nav');
  const cards = p.page.locator('.heroes');
  const agenda = p.page.locator('.agenda');
  await expect(nav).toBeVisible();
  await expect(cards).toBeVisible();
  await expect(agenda).toBeVisible();
  const [dock, rail, list] = await Promise.all([nav.boundingBox(), cards.boundingBox(), agenda.boundingBox()]);
  expect(dock!.y + dock!.height).toBeLessThan(rail!.y);
  expect(rail!.y + rail!.height).toBeLessThan(list!.y);
});
