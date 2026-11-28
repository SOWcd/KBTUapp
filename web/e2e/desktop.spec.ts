// Telegram on a computer, the `desktop` project: the app opened the way Telegram Desktop opens it
// (tgWebAppPlatform=tdesktop) in its Mini App window's size, with a mouse. Telegram's Close, Back and menu are in that
// window's own header there, above the page, so the corners beside the capsule are the app's: the web app's side pills
// stand in them (ui/StandaloneBar), and the Back stays Telegram's alone (AGENTS.md "One Back").
import { test, expect, settled, type Phone } from './fixtures';
import ru, { type Key } from '../src/lib/i18n/ru';

const tr = (k: Key) => ru[k] as string;
const pill = (p: Phone, k: Key) => p.page.locator('header').getByRole('button', { name: tr(k), exact: true });

/** the screen checked, then (in the Linux browser) compared with its picture, as e2e/snap.spec.ts does */
async function shot(p: Phone, name: string) {
  await p.look(name);
  if (!process.env.PW_WS) return;
  await p.page.clock.fastForward(5000);
  await expect(p.page).toHaveScreenshot(`${name}.png`, { style: '* { --gx: 0 !important; --gy: 0 !important; }' });
}

// a computer that has seen the launch's "made for a phone" hint (App.svelte computerHint): it would open over the home screen
test.beforeEach(({ page }) => page.addInitScript(() => { try { localStorage.setItem('kb-pc2', '1'); } catch { /* no storage */ } }));

test('the home screen', async ({ open }) => {
  const p = await settled(await open('Ali'));
  await expect(p.page.locator('html')).toHaveAttribute('data-pills', '');
  await expect(pill(p, 'web.search')).toBeVisible();
  await expect(pill(p, 'web.menu')).toBeVisible();
  await shot(p, 'desktop-home');
  // the left pill is the tab's search: it stretches into the bar's field and filters the Afisha
  await pill(p, 'web.search').click();
  await p.page.locator('header').getByRole('searchbox').fill('Open Mic');
  await expect(p.page.getByRole('button', { name: 'Board games night', exact: true })).toHaveCount(0);
  await expect(p.page.getByText('Open Mic: stand-up and music').first()).toBeVisible();
  // quick launch opens from the right pill
  await p.page.locator('header').getByRole('button', { name: tr('common.close'), exact: true }).click();
  await pill(p, 'web.menu').click();
  await expect(p.page.getByRole('menuitem', { name: tr('page.news'), exact: true })).toBeVisible();
});

test('an event open', async ({ open }) => {
  const p = await settled(await open('Ali', { path: '/?startapp=ev_1' })); // the Open Mic by its link
  await expect(p.page.getByRole('dialog').filter({ hasText: 'Atrium' })).toBeVisible();
  await expect.poll(() => p.back.shown(), { message: 'Telegram\'s Back, in its window header' }).toBe(true);
  // one Back, Telegram's: the left pill steps aside instead of turning into ours; the right one is the event's Share
  await expect(p.page.getByRole('button', { name: tr('web.back'), exact: true })).toHaveCount(0);
  await expect(p.page.locator('header .left')).toHaveClass(/away/);
  await expect(p.page.getByRole('dialog').filter({ hasText: 'Atrium' }).locator('.acts button')).toHaveCount(1); // the save; Share is the pill
  await expect(pill(p, 'event.share')).toBeVisible();
  await shot(p, 'desktop-event');
  await p.back.press();
  await expect(p.page.locator('header .left')).not.toHaveClass(/away/);
  await expect(pill(p, 'web.menu')).toBeVisible();
});
