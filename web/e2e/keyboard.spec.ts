// The on-screen keyboard in a sheet's footer (the assistant's composer, a forum post's comments): it lands right on the keyboard's top, no gap,
// and comes back down when the keyboard goes. No browser here has an on-screen keyboard, so one is simulated the way a
// phone reports it: the visual viewport's height shrinks by it (lib/state/keyboard reads that), with a home bar's
// safe area of 34 px (an iPhone's) under the footer.
import { test, expect, settled } from './fixtures';
import type { Page } from '@playwright/test';
import forumWords from '../src/lib/i18n/forumb.ru';
import ru from '../src/lib/i18n/ru';

const tr = (k: keyof typeof ru) => ru[k] as string;
const KB = 300; // a keyboard that is not iOS's first-run guess (336), so the real report has to win

// a whole-screen sheet (the assistant) and a tall one (a post's comments, its "Send as" avatar beside the field)
const SHEETS = [
  { name: 'assistant', title: tr('as.title'), ph: tr('as.ph'), bar: '.sheet .cmp', send: tr('cm.send'), gap: 0, open: (p: Page) => p.getByRole('button', { name: tr('as.askAi'), exact: true }).click() },
  // a post's own screen: its glass field rides 8 px above the keyboard
  { name: 'post answers', title: tr('fct.title'), ph: /.+/, bar: '.thread .pen', send: forumWords['forumb.send'], gap: -8, open: (p: Page) => p.locator('article', { hasText: 'Who wants to team up for the hackathon' })
    .getByRole('button', { name: new RegExp(`^${tr('fc.comments')}: \\d+`) }).click() },
];

for (const platform of ['ios', 'android'] as const) for (const sh of SHEETS)
  for (const outside of platform === 'ios' && sh.name === 'post answers' ? [false, true] : [false]) {
  test(`the ${sh.name} composer sits on the keyboard (${platform})${outside ? ' after release outside the bar' : ''}`, async ({ open, page }, info) => {
    await page.addInitScript(() => {
      const real = window.visualViewport!, ev = new EventTarget(), w = window as unknown as { __kb: (px: number) => void };
      let kb = 0;
      const fake = {
        get width() { return real.width; }, get height() { return innerHeight - kb; }, offsetTop: 0, offsetLeft: 0,
        get pageTop() { return scrollY; }, pageLeft: 0, scale: 1,
        addEventListener: ev.addEventListener.bind(ev), removeEventListener: ev.removeEventListener.bind(ev),
      };
      Object.defineProperty(window, 'visualViewport', { get: () => fake, configurable: true });
      w.__kb = (px) => { kb = px; ev.dispatchEvent(new Event('resize')); };
    });
    await settled(await open('Ali', { platform }));
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await page.evaluate(() => document.documentElement.style.setProperty('--tg-safe-area-inset-bottom', '34px'));
    await page.getByRole('navigation', { name: tr('nav.label') }).getByRole('button', { name: tr('tab.forum') }).click();
    await sh.open(page);
    const sheet = page.getByRole('dialog', { name: sh.title, exact: true });
    const field = sheet.getByPlaceholder(sh.ph);
    await expect(field).toBeVisible();
    const bar = page.locator(sh.bar);
    const read = () => page.evaluate((sel) => {
      const r = document.querySelector(sel)!.getBoundingClientRect(), vv = window.visualViewport!;
      return { composerBottom: Math.round(r.bottom), vvBottom: Math.round(vv.offsetTop + vv.height), innerHeight, safe: getComputedStyle(document.documentElement).getPropertyValue('--tg-safe-area-inset-bottom') };
    }, sh.bar);
    await expect(bar).toBeVisible();
    // in place, not on its way up (WebKit reports it visible while the sheet still sits a screen low)
    let rest = await read(), last = NaN; // the reading that passed is the one kept: a later one can catch the sheet low again
    await expect.poll(async () => { rest = await read(); const still = rest.composerBottom === last; last = rest.composerBottom; return still && last <= rest.innerHeight; }).toBe(true);

    if (outside) {
      const pointer = { pointerId: 1, pointerType: 'mouse', bubbles: true };
      await field.dispatchEvent('pointerdown', pointer);
      await field.focus();
      // The guessed height moves the field before the pointer is released at its old position.
      await expect.poll(async () => (await read()).composerBottom).toBeLessThan(rest.composerBottom);
      await sheet.dispatchEvent('pointerup', pointer);
    } else await field.click();
    await page.evaluate((px) => (window as unknown as { __kb: (px: number) => void }).__kb(px), KB);
    // Telegram iOS: its webview now stops above the keyboard, so it reports no bottom safe area (the bar sank by it)
    if (platform === 'ios') await page.evaluate(() => document.documentElement.style.setProperty('--tg-safe-area-inset-bottom', '0px'));
    await expect.poll(async () => { const m = await read(); return m.composerBottom - m.vvBottom; }, { timeout: 5000 }).toBe(sh.gap);
    const up = await read();
    // the whole bar shows: the field's box and its send button, not under the keyboard
    const send = await sheet.getByRole('button', { name: sh.send, exact: true }).boundingBox();
    expect(send!.y + send!.height).toBeLessThanOrEqual(up.vvBottom);

    await field.blur();
    await page.evaluate(() => (window as unknown as { __kb: (px: number) => void }).__kb(0));
    if (platform === 'ios') await page.evaluate(() => document.documentElement.style.setProperty('--tg-safe-area-inset-bottom', '34px'));
    await expect.poll(async () => (await read()).composerBottom, { timeout: 5000 }).toBe(rest.composerBottom);
    const down = await read();
    info.annotations.push({ type: 'keyboard', description: JSON.stringify({ platform, sheet: sh.name, rest, up, down }) });
    console.log(`keyboard ${platform} ${sh.name}`, JSON.stringify({ rest, up, down }));
  });
}
