// The app's frame while it moves: a tap goes to what is seen under the finger.
import type { Page } from '@playwright/test';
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

const bar = (page: Page) => page.getByRole('navigation', { name: s('nav.label') });
/** the bar's tabs as they stand, once the bar is there and still */
async function tabBoxes(page: Page) {
  await expect(bar(page)).toBeVisible();
  await page.waitForTimeout(600);
  return bar(page).getByRole('button').evaluateAll((all) => all.map((b) => { const r = b.getBoundingClientRect(); return { l: r.left, r: r.right, y: r.top + r.height / 2 }; }));
}
const chosen = (page: Page, i: number) => expect(bar(page).getByRole('button').nth(i)).toHaveAttribute('aria-current', 'page');

test('a tap on the tab bar right after Back, the sheet still leaving, is the tab bar\'s', async ({ open }) => {
  const { page } = await open('Ali');
  const boxes = await tabBoxes(page), last = boxes.length - 1, card = page.locator('.heroes .hit').first();
  await card.click();
  await expect(page.getByRole('dialog')).toBeVisible();
  await page.waitForTimeout(900);
  // Back, and the leaving held near its end: the sheet home in its card, the bar in its place, the scrim still over it
  await page.evaluate(async () => {
    (window as unknown as { Telegram: { WebView: { receiveEvent: (e: string) => void } } }).Telegram.WebView.receiveEvent('back_button_pressed');
    await new Promise((r) => requestAnimationFrame(r));
    const sheet = document.querySelector('.sheet')!;
    for (const el of [sheet, ...sheet.children, document.querySelector('.scrim')!]) for (const a of el.getAnimations()) { a.pause(); a.currentTime = 300; }
    for (const a of document.querySelector('.dock')!.getAnimations()) a.finish();
  });
  await page.mouse.click((boxes[last].l + boxes[last].r) / 2, boxes[last].y);
  await chosen(page, last);
});

test('a tap at a tab\'s very edge opens that tab', async ({ open }) => {
  const { page } = await open('Ali');
  for (const [i, b] of (await tabBoxes(page)).entries()) for (const x of [b.r - 1, b.l + 1]) {
    await page.mouse.click(x, b.y);
    await chosen(page, i);
  }
});

test('a finger that slips over a tab\'s edge opens the tab it is let go on', async ({ open }) => {
  const { page } = await open('Ali');
  const [, a, b] = await tabBoxes(page);
  await page.mouse.move(a.r - 3, a.y);
  await page.mouse.down();
  await page.mouse.move(b.l + 3, a.y);
  await page.mouse.up();
  await chosen(page, 2);
});

test('a tab that goes while the bar is held leaves no blank screen', async ({ open }) => {
  const { page } = await open('Ali');
  const boxes = await tabBoxes(page), last = boxes[boxes.length - 1];
  await page.route((u) => u.pathname === '/api/me', async (route) => {
    const r = await route.fetch(), { forumChannel: _, ...me } = await r.json();
    await route.fulfill({ response: r, json: me });
  });
  await page.mouse.move((last.l + last.r) / 2, last.y);
  await page.mouse.down();
  await page.evaluate(() => { // away for half a minute and back: the account is asked for again
    const now = Date.now;
    let hidden = true;
    Object.defineProperty(document, 'hidden', { configurable: true, get: () => hidden });
    document.dispatchEvent(new Event('visibilitychange'));
    Date.now = () => now() + 31_000;
    hidden = false;
    document.dispatchEvent(new Event('visibilitychange'));
    Date.now = now;
  });
  await expect(bar(page).getByRole('button')).toHaveCount(boxes.length - 1);
  await page.mouse.up();
  await chosen(page, boxes.length - 2);
  await expect(page.locator('main > section.tab.on')).toHaveCount(1);
});

test('a slow finger along the bar moves the pill alone, and the pill is under it', async ({ open }) => {
  const { page } = await open('Ali');
  const [a] = await tabBoxes(page), from = (a.l + a.r) / 2;
  await page.mouse.move(from, a.y);
  await page.mouse.down();
  for (let x = 3; x <= 60; x += 3) {
    await page.mouse.move(from + x, a.y);
    await page.evaluate(() => new Promise((r) => requestAnimationFrame(r)));
  }
  const seen = () => page.evaluate(() => {
    const r = document.querySelector('.nav .lens')!.getBoundingClientRect();
    return { pill: r.left + r.width / 2, lights: [...document.querySelectorAll('.nav .glass-fx')].filter((l) => Number(getComputedStyle(l).opacity) > 0.01).length };
  });
  await expect.poll(async () => Math.abs((await seen()).pill - from - 60)).toBeLessThan(1.5);
  await expect.poll(async () => (await seen()).lights).toBe(0);
  // let go: a frame of the pill's glide is drawn before the new tab's page is laid out, on a curve WebKit runs off the page's thread
  await page.evaluate(() => {
    const w = window as unknown as { drawn?: boolean; first?: boolean };
    document.addEventListener('pointerup', () => requestAnimationFrame(() => (w.drawn = true)), { capture: true, once: true });
    new MutationObserver(() => (w.first ??= !!w.drawn)).observe(document.querySelector('.nav')!, { subtree: true, attributeFilter: ['aria-current'] });
  });
  await page.mouse.up();
  await chosen(page, 1);
  expect(await page.evaluate(() => (window as unknown as { first?: boolean }).first)).toBe(true);
  expect(await page.evaluate(() => getComputedStyle(document.querySelector('.nav .lens')!).transitionTimingFunction)).not.toContain('linear(');
});

test('a note is never cut: the longest one wraps whole, on the narrowest phone too', async ({ open }) => {
  const { page } = await open('Ali');
  await tabBoxes(page);
  await page.setViewportSize({ width: 320, height: 568 });
  await page.evaluate(() => dispatchEvent(new CustomEvent('kb:open', { detail: 'no-such-link' })));
  const words = page.locator('.toast .tx');
  await expect(words).toBeVisible();
  const cut = await words.evaluate((el) => {
    el.textContent = 'A long note with every word in it, '.repeat(6);
    const range = document.createRange(), pill = el.closest('.toast')!.getBoundingClientRect();
    range.selectNodeContents(el);
    return el.scrollHeight - el.clientHeight + Math.max(0, range.getBoundingClientRect().bottom - pill.bottom);
  });
  expect(cut).toBeLessThanOrEqual(1);
});
