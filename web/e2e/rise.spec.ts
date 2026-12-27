// A sheet that grows out of what was tapped (ui/rise.ts) stands on that thing from its first frame: the second tap of
// a double tap must not reach what the sheet has there (an event's picture opens the photo viewer), and one Back goes home.
import type { Page } from '@playwright/test';
import { test, expect, settled } from './fixtures';
import ru from '../src/lib/i18n/ru';

const ask = ru['as.askAi'] as string;
type Box = { x: number; y: number; w: number; h: number };
const close = (a: Box, b: Box) => { for (const k of ['x', 'y', 'w', 'h'] as const) expect(Math.abs(a[k] - b[k]), `${k}: ${JSON.stringify(a)} for ${JSON.stringify(b)}`).toBeLessThan(1.5); };

/** taps the first card at (x, y) of it and holds the opening at this moment (ms) of its own clock */
const opening = (page: Page, at: number) => page.evaluate(async (at) => {
  const hit = document.querySelector<HTMLElement>('.heroes .hit')!, r = hit.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + 40;
  hit.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, clientX: x, clientY: y }));
  let panel: HTMLElement | null;
  while (!(panel = document.querySelector<HTMLElement>('.sheet'))?.getAnimations().length) await new Promise(requestAnimationFrame);
  for (const el of [panel!, ...panel!.children]) for (const a of el.getAnimations()) { a.pause(); a.currentTime = at; }
  return { x, y };
}, at);
/** what the sheet grows out of: the poster as it shows in its box (it stands whole), else the 3D mark */
const thing = (page: Page): Promise<Box> => page.evaluate(() => {
  const el = document.querySelector('.heroes .slot')!.querySelector<HTMLImageElement>('.top img, .top .emoji')!, r = el.getBoundingClientRect();
  const k = Math.min(r.width / el.naturalWidth, r.height / el.naturalHeight), whole = getComputedStyle(el).objectFit === 'contain';
  const w = whole ? el.naturalWidth * k : r.width, h = whole ? el.naturalHeight * k : r.height;
  return { x: r.left + (r.width - w) / 2, y: r.top + (r.height - h) / 2, w, h };
});
const sheet = (page: Page): Promise<Box> => page.evaluate(() => { const r = document.querySelector('.sheet')!.getBoundingClientRect(); return { x: r.left, y: r.top, w: r.width, h: r.height }; });

test('an event out of its card: a double tap opens it once, one Back closes it', async ({ open }) => {
  const p = await settled(await open('Ali', { platform: 'ios' })), page = p.page;
  const card = page.locator('.heroes .hit').first();
  await expect(card).toBeVisible();
  const b = (await card.boundingBox())!;
  await page.mouse.dblclick(b.x + b.width / 2, b.y + b.height / 2);
  await expect(page.getByRole('dialog')).toHaveCount(1);
  await page.waitForTimeout(700); // what a second tap opened would be in by now
  await p.back.press();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(card).toBeInViewport();
});

test('an event starts as its card\'s own poster, not the frosted copy behind it', async ({ open, qa }) => {
  qa.sql("UPDATE events SET cover_file_id = (SELECT id FROM files WHERE kind = 'event_photo' LIMIT 1)");
  const { page } = await settled(await open('Ali'));
  await expect(page.locator('.heroes .slot').first().locator('.top img')).toHaveClass(/loaded/);
  await page.waitForTimeout(600);
  const from = await thing(page);
  await opening(page, 0);
  close(await sheet(page), from);
});

test('while it opens only the second tap of a double tap is dropped, a tap elsewhere counts', async ({ open }) => {
  const { page } = await settled(await open('Ali'));
  const at = await opening(page, 100);
  expect(await page.evaluate(({ x, y }) => {
    const body = document.querySelector('.sheet .body')!, got: number[] = [];
    body.addEventListener('click', (e) => got.push((e as MouseEvent).clientY));
    for (const dy of [4, 120]) body.firstElementChild!.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, clientX: x, clientY: y + dy }));
    return got.map((v) => Math.round(v - y));
  }, at)).toEqual([120]);
});

test('reduced motion: the sheet is whole at once, the second tap of a double tap is dropped all the same', async ({ open }) => {
  const { page } = await open('Ali');
  await expect(page.locator('.heroes .hit').first()).toBeVisible();
  await page.waitForTimeout(1500);
  await page.emulateMedia({ reducedMotion: 'reduce' });
  expect(await page.evaluate(async () => {
    const hit = document.querySelector<HTMLElement>('.heroes .hit')!, r = hit.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + 40;
    const tap = (el: Element, dy: number) => el.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, clientX: x, clientY: y + dy }));
    tap(hit, 0);
    let body: Element | null;
    while (!(body = document.querySelector('.sheet .body'))) await new Promise(requestAnimationFrame);
    const got: number[] = [];
    body.addEventListener('click', (e) => got.push(Math.round((e as MouseEvent).clientY - y)));
    for (const dy of [4, 120]) tap(body.firstElementChild!, dy);
    return got;
  })).toEqual([120]);
});

test('Back before anything of it was seen: gone at once', async ({ open }) => {
  const { page } = await settled(await open('Ali'));
  await opening(page, 0);
  expect(await page.evaluate(async () => {
    (window as unknown as { Telegram: { WebView: { receiveEvent: (e: string) => void } } }).Telegram.WebView.receiveEvent('back_button_pressed');
    for (let i = 0; i < 3; i++) await new Promise(requestAnimationFrame);
    return document.querySelectorAll('.sheet').length;
  })).toBe(0);
});

test('a pull let go in the middle of the opening goes home into the card', async ({ open }) => {
  const { page } = await settled(await open('Ali'));
  const from = await thing(page);
  await opening(page, 100);
  await page.evaluate(async () => {
    const panel = document.querySelector<HTMLElement>('.sheet')!, grip = panel.querySelector('.grip')!;
    const send = (kind: string, y: number) => {
      const e = new Event(kind, { bubbles: true, cancelable: true });
      const at = [{ identifier: 1, target: grip, clientX: 180, clientY: y }];
      Object.defineProperties(e, { touches: { value: kind === 'touchend' ? [] : at }, changedTouches: { value: at } });
      grip.dispatchEvent(e);
    };
    const opened = panel.getAnimations()[0];
    send('touchstart', 100);
    for (let y = 120; y <= 240; y += 20) send('touchmove', y);
    send('touchend', 240);
    while (!panel.getAnimations().length || panel.getAnimations().includes(opened)) await new Promise(requestAnimationFrame);
    for (const a of panel.getAnimations()) { a.pause(); a.currentTime = Number(a.effect!.getComputedTiming().endTime) - 0.01; }
  });
  close(await sheet(page), from);
});

test('a sheet that changes its height while it opens glides by that much alone', async ({ open }) => {
  const { page } = await settled(await open('Ali'));
  await opening(page, 40);
  expect(await page.evaluate(async () => {
    const panel = document.querySelector<HTMLElement>('.sheet')!;
    panel.style.height = `${panel.offsetHeight - 60}px`;
    for (let i = 0; i < 4; i++) await new Promise(requestAnimationFrame);
    return panel.getAnimations().map((a) => (a.effect as KeyframeEffect).getKeyframes()[0].translate).filter(Boolean);
  })).toEqual(['0px -60px']);
});

test('the assistant\'s drop never outlives its opening or its screen', async ({ open }) => {
  const { page, back } = await settled(await open('Ali'));
  const drop = page.locator('.kri-drop, .kri-wake'), kri = page.getByRole('dialog');
  await page.getByRole('button', { name: ask, exact: true }).click();
  // a part of it goes while it moves (the ready questions, as the keyboard comes up)
  await page.evaluate(async () => { while (!document.querySelector('.kri-drop')) await new Promise(requestAnimationFrame); document.querySelector('.suggestions')!.remove(); });
  await expect(drop).toHaveCount(0);
  await expect(kri).toBeVisible();
  // the leaving's end is lost, as in a webview hidden meanwhile: the screen is swept away, its drop with it
  await page.evaluate(() => new MutationObserver((_, mo) => {
    const el = document.querySelector('.kri-drop');
    if (el) { mo.disconnect(); requestAnimationFrame(() => { for (const a of el.getAnimations()) a.pause(); }); }
  }).observe(document.body, { childList: true, subtree: true }));
  await back.press();
  await expect(drop).toHaveCount(1);
  await expect(kri).toHaveCount(0);
  await expect(drop).toHaveCount(0);
});
