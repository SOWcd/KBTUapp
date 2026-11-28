// Telegram on a computer, the `desktop` project: the app opened the way Telegram Desktop opens it
// (tgWebAppPlatform=tdesktop) in its Mini App window's size, with a mouse. Telegram's Close, Back and menu are in that
// window's own header there, above the page, so the corners beside the capsule are the app's.
import { test, expect, settled, type Phone } from './fixtures';

/** the screen checked, then (in the Linux browser) compared with its picture, as e2e/snap.spec.ts does */
async function shot(p: Phone, name: string) {
  await p.look(name);
  if (!process.env.PW_WS) return;
  await p.page.clock.fastForward(5000);
  await expect(p.page).toHaveScreenshot(`${name}.png`, { style: '* { --gx: 0 !important; --gy: 0 !important; }' });
}

test('the home screen', async ({ open }) => {
  const p = await settled(await open('Ali'));
  await shot(p, 'desktop-home');
});

test('an event open', async ({ open }) => {
  const p = await settled(await open('Ali'));
  await p.page.getByRole('button', { name: 'Open Mic: stand-up and music', exact: true }).first().click();
  await expect(p.page.getByRole('dialog').filter({ hasText: 'Atrium' })).toBeVisible();
  await expect.poll(() => p.back.shown(), { message: 'Telegram\'s Back, in its window header' }).toBe(true);
  await shot(p, 'desktop-event');
});
