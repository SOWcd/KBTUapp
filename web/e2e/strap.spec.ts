// The badge's strap on Profile is one piece with the card in every frame of a pull past the page's top and of the fling
// back: no gap above or below it, the same length, no part that comes or goes. WebKit on Linux has no rubber band, so the
// page's content is moved down the way iOS moves it (the scroller stays, what is in it goes) and the app is told nothing:
// it must need no signal. The old strap got its upper part from a class set by a scroll listener, frames late on an iPhone.
import { test, expect, settled } from './fixtures';
import ru from '../src/lib/i18n/ru';

test('the strap stays whole while the page is pulled past its top and flung back', async ({ open, page }) => {
  await settled(await open('Ali', { platform: 'ios' }));
  await page.getByRole('navigation', { name: ru['nav.label'] }).getByRole('button', { name: new RegExp(`^${ru['tab.profile']}`) }).click();
  await expect(page.locator('.tab.on .hang .lan-key.low')).toBeVisible();
  await page.waitForTimeout(2400); // the badge has swung in and hangs still
  const frames = await page.locator('.tab.on .scroll').first().evaluate((el) => {
    const kids = [...el.children] as HTMLElement[], top = el.getBoundingClientRect().top;
    // down to the deepest pull a finger can make (a rubber band gives ~0.36 of the scroller's height) and back, 0 at both ends
    const deep = Math.round(el.clientHeight * 0.36), path = Array.from({ length: 41 }, (_, i) => Math.round(deep * Math.sin((Math.PI * i) / 40)));
    const out = path.map((y) => {
      for (const c of kids) c.style.translate = y ? `0 ${y}px` : '';
      const card = el.querySelector('.hang .card')!.getBoundingClientRect();
      const straps = [...el.querySelectorAll('.hang .strap')].filter((s) => getComputedStyle(s).visibility === 'visible').map((s) => s.getBoundingClientRect());
      return { y, lengths: straps.map((r) => Math.round(r.height)).join('+'),
        above: Math.round(Math.max(0, Math.min(...straps.map((r) => r.top)) - top)), below: Math.round(Math.max(0, card.top - Math.max(...straps.map((r) => r.bottom)))),
        // really drawn at the scroller's very top, not cut by a box on the way
        drawn: document.elementsFromPoint(card.left + card.width / 2, top + 2).some((e) => e.classList.contains('strap')) };
    });
    for (const c of kids) c.style.translate = '';
    return out;
  });
  expect(frames.length).toBe(41);
  expect(Math.max(...frames.map((f) => f.y)), 'the page was pulled').toBeGreaterThan(200);
  const whole = { lengths: frames[0].lengths, above: 0, below: 0, drawn: true };
  expect(whole.lengths, 'one strap').toMatch(/^\d+$/);
  for (const f of frames) expect(f, `pulled ${f.y} px`).toEqual({ y: f.y, ...whole });
});
