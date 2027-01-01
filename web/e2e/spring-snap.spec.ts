// The spring builder's pictures on the real server (qa.py --spring: made-up courses and streams; plans put through the
// API as the screen saves them), startapp=sp. Review pictures only (e2e/results/ux/spring: looked at, never compared,
// never committed), in both themes (the snap-* projects), each state at 375 and 320 px, in Russian; Kazakh, the longest
// of the three, at 320 and 430 px, and a computer's window. Every picture's lowest text contrast is measured and kept
// beside it (contrast-*.json). The keyboard: a week is flipped and kept with Tab's own keys.
import { mkdirSync, writeFileSync } from 'node:fs';
import type { Page } from '@playwright/test';
import { test, expect, type Phone, type Qa } from './fixtures';
import { FIVE, MAIN, SPARE, TITLE, ids, seed, w } from './spring';

const OUT = 'e2e/results/ux/spring';
const HEIGHT: Record<number, number> = { 320: 568, 375: 812, 430: 932, 1280: 800 };
const JAN_12 = 1799730000; // Tuesday 12 Jan 2027, 10:00 in Almaty: everyone's spring has begun
const AUG_1 = 1817096400; // Sunday 1 Aug 2027: no spring term open
test.use({ qaArgs: ['--spring'] });

/** the builder opened as Ali, the plan put first (seed) */
async function at(page: Page, open: (who: 'Ali') => Promise<Phone>, qa: Qa, put?: (p: Phone) => Promise<unknown>, lang = 'ru'): Promise<Phone> {
  await page.addInitScript((l) => { try { localStorage.setItem('kb-lang', l); } catch { /* storage blocked */ } }, lang);
  const p = await open('Ali');
  await put?.(p);
  await page.goto(qa.link('Ali', { path: '/?startapp=sp' }));
  await expect(pane(page, lang)).toBeVisible();
  return p;
}

/** The lowest contrast of any text on the top screen (the pane, or the sheet over it): each piece of text against what
 *  is painted under it, see-through layers laid over one another. Disabled controls are left out, as WCAG leaves them. */
const lowest = (page: Page) => page.evaluate(() => {
  type C = { r: number; g: number; b: number; a: number };
  const parse = (s: string): C | null => { const m = /^rgba?\(([^)]+)\)/.exec(s)?.[1].split(/[,/\s]+/).filter(Boolean).map(Number); return m && m.length >= 3 ? { r: m[0], g: m[1], b: m[2], a: m[3] ?? 1 } : null; };
  const over = (top: C, under: C): C => ({ r: top.r * top.a + under.r * (1 - top.a), g: top.g * top.a + under.g * (1 - top.a), b: top.b * top.a + under.b * (1 - top.a), a: 1 });
  const lum = (c: C) => { const f = (v: number) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }; return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b); };
  const ground = (el: Element): C => {
    const layers: C[] = [];
    for (let n: Element | null = el; n; n = n.parentElement) {
      const cs = getComputedStyle(n);
      // a flat gradient is a fill too (ui/Chip's body)
      const flat = /^linear-gradient\((rgba?\([^)]+\))/.exec(cs.backgroundImage)?.[1];
      for (const c of [flat ? parse(flat) : null, parse(cs.backgroundColor)]) if (c && c.a > 0) layers.push(c);
      if (layers.at(-1)?.a === 1) break;
    }
    return layers.reverse().reduce((under, top) => over(top, under), { r: 255, g: 255, b: 255, a: 1 });
  };
  const top = [...document.querySelectorAll('.pane, [role="dialog"], [role="alertdialog"]')].pop() ?? document.body;
  let min = 99, said = '';
  const walk = document.createTreeWalker(top, NodeFilter.SHOW_TEXT);
  for (let n = walk.nextNode(); n; n = walk.nextNode()) {
    const el = n.parentElement!, text = n.textContent?.trim();
    if (!text || el.closest('[aria-hidden="true"], :disabled, .sr')) continue;
    const box = el.getBoundingClientRect(), cs = getComputedStyle(el), ink = parse(cs.color);
    if (!box.width || !box.height || cs.visibility === 'hidden' || !ink) continue;
    const under = ground(el), a = lum(over(ink, under)), b = lum(under), ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
    if (ratio < min) { min = ratio; said = `${text.slice(0, 40)} (${cs.color} on rgb(${Math.round(under.r)}, ${Math.round(under.g)}, ${Math.round(under.b)}))`; }
  }
  return { min: Math.round(min * 100) / 100, said };
});

async function shot(p: Phone, name: string, theme: string, widths = [375, 320]) {
  for (const width of widths) {
    await p.page.setViewportSize({ width, height: HEIGHT[width] ?? 812 });
    await p.page.clock.fastForward(1500);
    await p.look(`spring ${name} ${width}`);
    if (!process.env.PW_WS) continue;
    mkdirSync(OUT, { recursive: true });
    await p.page.screenshot({ path: `${OUT}/${name}-${width}-${theme}.png`, animations: 'disabled' });
    writeFileSync(`${OUT}/contrast-${name}-${width}-${theme}.json`, JSON.stringify(await lowest(p.page)));
  }
  await p.page.setViewportSize({ width: 375, height: 812 });
}
const theme = (info: { project: { metadata: Record<string, unknown> } }) => info.project.metadata.theme as string;
/** a sheet by the name it says: its heading (a subject's name), or its capsule's word where it has none */
const sheet = (page: Page, name: string) => page.getByRole('dialog', { name, exact: true });
/** the builder's own pane: Today under it has classes of its own */
const pane = (page: Page, lang = 'ru') => page.getByRole('region', { name: w('cap', lang), exact: true });
const tiles = (page: Page) => page.locator('.tile');
const kept = (p: Phone) => seed(p, FIVE, MAIN, SPARE);

test('the first use asks; then nothing yet', async ({ page, open, qa }, info) => {
  const p = await at(page, open, qa);
  // the pane opens on its skeleton while the plan loads: the picture waits for the words
  await expect(page.getByRole('button', { name: w('cOk'), exact: true })).toBeVisible();
  await shot(p, 'consent', theme(info));
  await page.getByRole('button', { name: w('cOk'), exact: true }).click();
  await expect(page.getByText(w('empty'))).toBeVisible();
  await shot(p, 'empty', theme(info));
});

test('loading', async ({ page, open, qa }, info) => {
  await page.route((u) => u.pathname === '/api/spring/plan', () => { /* never answers */ });
  const p = await at(page, open, qa);
  p.allow(/\/api\/spring\/plan/);
  await shot(p, 'loading', theme(info));
});

test('the weeks that fit, a subject\'s streams, a stream added, choosing subjects', async ({ page, open, qa }, info) => {
  const p = await at(page, open, qa, (x) => seed(x, FIVE));
  await expect(tiles(page).first()).toBeVisible();
  await shot(p, 'weeks', theme(info));
  await pane(page).getByRole('button', { name: new RegExp(TITLE.MATH102) }).first().click();
  await expect(sheet(page, TITLE.MATH102)).toBeVisible();
  await shot(p, 'streams', theme(info));
  await sheet(page, TITLE.MATH102).getByRole('button', { name: w('addGroup') }).click();
  await expect(page.getByRole('button', { name: w('addOk'), exact: true })).toBeVisible();
  await shot(p, 'new-stream', theme(info));
  await page.getByRole('button', { name: w('addOk'), exact: true }).click();
  await expect(page.getByText(w('addBadLabel'))).toBeInViewport();
  await shot(p, 'new-stream-bad', theme(info));
  await p.back.press();
  await p.back.press();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await page.getByRole('button', { name: w('add'), exact: true }).click();
  await expect(sheet(page, w('capSubjects'))).toBeVisible();
  await shot(p, 'subjects', theme(info));
});

test('no week fits, and why', async ({ page, open, qa }, info) => {
  const p = await at(page, open, qa, (x) => seed(x, ['PHYS102', 'STAT201', 'LANG112']));
  await expect(page.getByText(w('none'), { exact: true })).toBeVisible();
  await shot(p, 'none', theme(info));
});

test('a subject with no streams yet', async ({ page, open, qa }, info) => {
  const p = await at(page, open, qa, (x) => seed(x, ['MATH102', 'ECON101']));
  await expect(page.getByText(w('missing', 'ru', { a: TITLE.ECON101 }), { exact: true })).toBeVisible();
  await shot(p, 'nostreams', theme(info));
});

test('a main and a spare; by the keyboard too', async ({ page, open, qa }, info) => {
  const p = await at(page, open, qa, kept);
  await expect(tiles(page).first()).toBeVisible();
  await shot(p, 'kept', theme(info));
  // the third week of the tape, opened and kept as the spare with the keyboard alone
  await tiles(page).nth(2).focus();
  await page.keyboard.press('Enter');
  await expect(tiles(page).nth(2)).toHaveAttribute('aria-pressed', 'true');
  await page.getByRole('button', { name: w('keepSpare'), exact: true }).focus();
  await page.keyboard.press('Enter');
  await expect(tiles(page).nth(1)).toHaveAttribute('aria-pressed', 'true');
  await shot(p, 'spare', theme(info));
});

test('a stream gone', async ({ page, open, qa }, info) => {
  const p = await at(page, open, qa, async (x) => { await kept(x); qa.sql(`UPDATE spring_options SET hidden = 1 WHERE id = ${(await ids(x, [MAIN[4]]))[0]}`); });
  await expect(page.getByText(w('gone', 'ru', { a: TITLE.LANG112 }), { exact: true })).toBeVisible();
  await shot(p, 'gone', theme(info));
});

test('eight subjects at once', async ({ page, open, qa }, info) => {
  const p = await at(page, open, qa, (x) => seed(x, [...FIVE, 'HIST101', 'MATH204', 'KAZ102']));
  await expect(tiles(page).first()).toBeVisible();
  await shot(p, 'eight', theme(info));
});

test('the shared week as a friend sees it', async ({ page, open, qa }, info) => {
  const p = await open('Ali');
  const link = (await ids(p, MAIN)).map((n) => n.toString(36)).join('-');
  await page.goto(qa.link('Ali', { path: `/?startapp=sp_${link}` }));
  await expect(page.getByRole('button', { name: w('start'), exact: true })).toBeVisible();
  await shot(p, 'friend', theme(info));
});

test.describe('my own day', () => {
  test.use({ qaArgs: ['--spring', '--now', String(JAN_12)] });
  test('the main week replaces mine only after a yes', async ({ page, open, qa }, info) => {
    const p = await at(page, open, qa, kept);
    await expect(page.getByRole('button', { name: w('apply'), exact: true })).toBeVisible();
    await shot(p, 'day', theme(info));
    await page.getByRole('button', { name: w('apply'), exact: true }).click();
    await expect(page.getByText(w('applyAsk'), { exact: true })).toBeVisible();
    await shot(p, 'replace', theme(info));
    await page.getByRole('button', { name: w('applyOk'), exact: true }).click();
    await expect(page.getByText(w('applied'), { exact: true }).first()).toBeVisible();
    await shot(p, 'applied', theme(info));
  });
});

test.describe('no term open', () => {
  test.use({ qaArgs: ['--spring', '--now', String(AUG_1)] });
  test('the builder says when it opens', async ({ page, open, qa }, info) => {
    const p = await at(page, open, qa);
    await expect(page.getByText(w('closed'), { exact: true })).toBeVisible();
    await shot(p, 'closed', theme(info));
  });
});

for (const [width, height] of [[320, 568], [430, 932]]) test(`Kazakh at ${width}: a kept week, a subject's streams`, async ({ page, open, qa }, info) => {
  await page.setViewportSize({ width, height });
  const p = await at(page, open, qa, kept, 'kk');
  await expect(tiles(page).first()).toBeVisible();
  await shot(p, `kk-kept`, theme(info), [width]);
  await pane(page, 'kk').getByRole('button', { name: new RegExp(TITLE.CSCI203) }).first().click();
  await expect(sheet(page, TITLE.CSCI203)).toBeVisible();
  await shot(p, `kk-streams`, theme(info), [width]);
});
test('Kazakh at 320: no week fits', async ({ page, open, qa }, info) => {
  const p = await at(page, open, qa, (x) => seed(x, ['PHYS102', 'STAT201', 'LANG112']), 'kk');
  await expect(page.getByText(w('none', 'kk'), { exact: true })).toBeVisible();
  await shot(p, 'kk-none', theme(info), [320]);
});

test('a computer\'s window', async ({ page, open, qa }, info) => {
  const p = await at(page, open, qa, kept);
  await expect(tiles(page).first()).toBeVisible();
  await shot(p, 'computer', theme(info), [1280]);
});
