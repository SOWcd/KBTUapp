// A screen's opening out of its button (src/ui/rise.ts, `?open=1`), on the assistant: it can be turned round at any
// moment without a jump, it leaves nothing behind, and how it keeps up on a slow phone, beside today's opening.
import type { Page } from '@playwright/test';
import { test, expect } from './fixtures';
import ru from '../src/lib/i18n/ru';

const tr = (k: keyof typeof ru) => ru[k] as string;
const kri = (page: Page) => page.getByRole('button', { name: tr('as.askAi'), exact: true });
const sheet = (page: Page) => page.getByRole('dialog', { name: tr('as.title') });
// one at a time: the two looks' frame times must not take each other's CPU. The app's power saving is off: it takes a slow
// runner for a phone in Low Power Mode, and only the plain fade was ever tested there
test.describe.configure({ mode: 'default' });
test.beforeEach(({ page }) => page.addInitScript(() => { try { localStorage.setItem('kb-power', '{"mode":"off"}'); } catch { /* storage blocked */ } }));
/** the tab bar and the page as they were, nothing of the flight left */
const home = async (page: Page) => {
  await expect(sheet(page)).toHaveCount(0);
  await expect(page.locator('.rise')).toHaveCount(0);
  await expect(kri(page)).toBeVisible();
  expect(await page.locator('.dock').first().getAttribute('style') ?? '').toBe('');
  expect(await page.locator('section.tab.on').evaluate((e) => getComputedStyle(e).transform)).toBe('none');
};
/** the drop's top edge, frame by frame, through moves made inside the page, each after four frames of the one before
 *  (by frames, not by time), until the drop is gone. rate: WebKit's runner draws ~3 frames a second, a whole flight fell
 *  between two of them, so there it flies slower */
const ride = (page: Page, moves: ('tap' | 'back')[], rate: number) => page.evaluate(async ({ moves, rate, name }) => {
  const real = Element.prototype.animate;
  Element.prototype.animate = function (...x: Parameters<typeof real>) { const a = real.apply(this, x); a.playbackRate = rate; return a; };
  const w = window as unknown as { Telegram: { WebView: { receiveEvent: (e: string) => void } } };
  const button = document.querySelector<HTMLElement>(`button[aria-label="${name}"]`)!, tops: { y: number; t: number; left: number }[] = [], t0 = performance.now(), left = [...moves];
  for (let seen = 4, none = 0, since = t0; performance.now() - t0 < 30_000 && (left.length || none < 5);) {
    if (left.length && (seen >= 4 || performance.now() - since > 4000)) { if (left.shift() === 'tap') button.click(); else w.Telegram.WebView.receiveEvent('back_button_pressed'); seen = none = 0; since = performance.now(); }
    const t = await new Promise<number>(requestAnimationFrame);
    const d = document.querySelector('.rise');
    if (!d) { none++; continue; }
    seen++; none = 0;
    tops.push({ y: Math.round(d.children[25].getBoundingClientRect().top), t: Math.round(t), left: left.length }); // the ground's top slab
  }
  Element.prototype.animate = real;
  return tops;
}, { moves, rate, name: tr('as.askAi') });

test('opens out of its button, Back lands on it, nothing is left behind', async ({ open }) => {
  const p = await open('Ali', { path: '/?open=1' }), { page } = p;
  await page.waitForTimeout(3000);
  for (let i = 0; i < 2; i++) {
    await kri(page).click();
    await expect(sheet(page)).toBeVisible();
    await expect(page.locator('.rise')).toHaveCount(0); // at rest: the screen alone
    await p.look(`the assistant ${i}`);
    await p.back.press();
    await home(page);
  }
});

test('Back and a second opening turn it round where it is', async ({ open, browserName }) => {
  const p = await open('Ali', { path: '/?open=1' }), { page } = p, rate = browserName === 'webkit' ? 0.2 : 1;
  await page.waitForTimeout(3000);
  await kri(page).click(); await expect(sheet(page)).toBeVisible(); await p.back.press(); await home(page); // the chunk is in
  const tops = await ride(page, ['tap', 'back', 'tap', 'back'], rate);
  console.log(`RIDE ${browserName} ${tops.map((f) => `${f.left}:${f.t}:${f.y}`).join(' ')}`); // the moves left, the time, the edge
  if (browserName === 'chromium') expect(tops.length).toBeGreaterThan(5); // WebKit's runner may draw a frame in 1.5 s: there the end state is the check
  // no jump: no faster between two frames than the spring at its fastest (~4.7 px a ms), however far apart they are
  for (let i = 1; i < tops.length; i++) expect.soft(Math.abs(tops[i].y - tops[i - 1].y), `frame ${i} of ${JSON.stringify(tops)}`).toBeLessThan(80 + 5.5 * rate * (tops[i].t - tops[i - 1].t));
  await home(page);
  // the finger's own second tap on the same spot, while it still opens (held still there, so a slow runner is in time)
  const box = (await kri(page).boundingBox())!;
  const tap = () => page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
  await tap();
  await page.waitForFunction(() => { const on = !!document.querySelector('.rise'); if (on) for (const a of document.getAnimations()) a.pause(); return on; });
  await tap();
  await home(page);
});

test('less motion asked: a short fade', async ({ open }) => {
  const p = await open('Ali', { path: '/?open=1' }), { page } = p;
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await kri(page).click();
  await expect(sheet(page)).toBeVisible();
  await expect(page.locator('.rise')).toHaveCount(0);
  await p.back.press();
  await home(page);
});

for (const look of ['today', 'rise'] as const) test(`frame times on a slow phone: ${look}`, async ({ open, browserName }) => {
  test.skip(browserName !== 'chromium', 'the CPU is slowed through CDP; WebKit here draws without a GPU, 1-8 frames a second in any look');
  const p = await open('Ali', { path: look === 'rise' ? '/?open=1' : '/' }), { page } = p;
  await page.waitForTimeout(5000); // the app's idle warm-up over
  await (await page.context().newCDPSession(page)).send('Emulation.setCPUThrottlingRate', { rate: 4 });
  const run = (how: 'open' | 'shut') => page.evaluate(async ({ how, name }) => {
    const w = window as unknown as { Telegram: { WebView: { receiveEvent: (e: string) => void } } };
    await new Promise(requestAnimationFrame);
    const t0 = performance.now();
    if (how === 'open') document.querySelector<HTMLElement>(`button[aria-label="${name}"]`)!.click(); else w.Telegram.WebView.receiveEvent('back_button_pressed');
    await Promise.resolve();
    const task = performance.now() - t0, gaps: number[] = [];
    let last = 0, first = 0;
    while (performance.now() - t0 < 600) {
      const now = await new Promise<number>(requestAnimationFrame);
      if (last) gaps.push(now - last); else first = performance.now() - t0;
      last = now;
    }
    gaps.sort((a, b) => a - b);
    return { task, first, frames: gaps.length + 1, median: gaps[gaps.length >> 1], p95: gaps[Math.floor(gaps.length * 0.95)], worst: gaps.at(-1)! };
  }, { how, name: tr('as.askAi') });
  for (let i = 0; i < 5; i++) for (const how of ['open', 'shut'] as const) {
    const r = await run(how);
    console.log(`RISE ${JSON.stringify({ browserName, look, how, run: i, ...Object.fromEntries(Object.entries(r).map(([k, v]) => [k, Math.round(v * 10) / 10])) })}`);
    if (how === 'open') await expect(sheet(page)).toBeVisible(); else await expect(sheet(page)).toHaveCount(0);
    await page.waitForTimeout(700);
  }
});
