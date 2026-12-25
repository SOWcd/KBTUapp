// The app's frame while it moves: a tap goes to what is seen under the finger.
import { test, expect } from './fixtures';
import ru from '../src/lib/i18n/ru';

const s = (k: keyof typeof ru) => ru[k] as string;

test('a tap on the tab bar as the ticket leaves is the tab bar\'s', async ({ open, qa }) => {
  qa.sql("UPDATE registrations SET ticket_code = '2-AB23' WHERE event_id = 2 AND user_id = 2"); // made up
  const { page } = await open('Ali');
  const tab = page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: new RegExp(`^${s('tab.profile')}`) });
  await expect(tab).toBeVisible();
  const at = (await tab.boundingBox())!;
  await page.evaluate(() => { dispatchEvent(new CustomEvent('kb:open', { detail: 'tk_2' })); });
  const pass = page.getByRole('group', { name: s('event.ticket') });
  await expect(pass).toBeVisible();
  await page.waitForTimeout(700);
  // Back, and the leaving held in its first frame, the bar in its place
  await pass.evaluate(async (el) => {
    (window as unknown as { Telegram: { WebView: { receiveEvent: (e: string) => void } } }).Telegram.WebView.receiveEvent('back_button_pressed');
    await new Promise((r) => requestAnimationFrame(r));
    for (const a of document.getAnimations()) if ((a.effect as KeyframeEffect).target === el.closest('.wrap')) a.pause();
    for (const a of document.querySelector('.dock')!.getAnimations()) a.finish();
  });
  await expect(pass).toBeAttached();
  await page.mouse.click(at.x + at.width / 2, at.y + at.height / 2);
  await expect(tab).toHaveAttribute('aria-current', 'page');
});

test('the tab under a pushed page drifts and dims on its clock', async ({ open }) => {
  const { page, back } = await open('Ali');
  await expect(page.locator('.dock')).toBeVisible();
  await page.evaluate(() => { dispatchEvent(new CustomEvent('kb:open', { detail: 'sponsors' })); }); // Profile, the credits pushed over it
  await expect(page.getByRole('region', { name: s('cr.title') })).toBeVisible();
  const on = page.locator('main > section.tab.on');
  await expect(on).toHaveCSS('transition-property', 'transform, opacity');
  await expect(on).toHaveCSS('opacity', '0.5');
  await back.press();
  await expect(on).toHaveCSS('opacity', '1');
});

test('the full-screen pill takes no tap before it shows', async ({ open }) => {
  const { page } = await open('Ali', { platform: 'tdesktop' });
  const menu = page.locator('header .more'), full = page.locator('header .expand');
  await expect(full).toBeVisible();
  await menu.click();
  await expect(full).toBeHidden();
  await page.waitForTimeout(600);
  expect(await menu.evaluate(async (b) => {
    (b as HTMLElement).click();
    await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
    return getComputedStyle(document.querySelector('header .expand')!).visibility;
  })).toBe('hidden');
  await expect(full).toBeVisible();
});
