// The spring timetable builder's look on invented data (src/screens/spring/Look.svelte, startapp=sl_<state>; nothing is
// stored, no server call of its own). Review pictures only (e2e/results/ux/spring: looked at, never compared, never
// committed), at 375 px in both themes (the snap-* projects), in Russian: each state the screen has. Kazakh, the longest
// of the three, at 320 and 430 px, and a computer's window. Every picture's lowest text contrast is measured and kept
// beside it (contrast-*.json). The keyboard: a week is opened and kept with Tab's own keys.
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import type { Page } from '@playwright/test';
import { test, expect, type Phone, type Who, type OpenOpts } from './fixtures';

const words = readFileSync(new URL('../src/lib/i18n/spring.ts', import.meta.url), 'utf8');
const LANGS = ['ru', 'kk', 'en'];
/** a word of the builder's own dictionary, as the screen says it */
const w = (key: string, lang = 'ru') => (JSON.parse(`[${new RegExp(`^  \\["${key}", (.+)\\],$`, 'm').exec(words)![1]}]`) as string[])[LANGS.indexOf(lang)];
const OUT = 'e2e/results/ux/spring';
type Open = (who: Who, opts?: OpenOpts) => Promise<Phone>;

async function at(page: Page, open: Open, state: string, lang = 'ru'): Promise<Phone> {
  await page.addInitScript((l) => { try { localStorage.setItem('kb-lang', l); } catch { /* storage blocked */ } }, lang);
  const p = await open('Ali', { path: `/?startapp=sl_${state}` });
  await expect(page.getByRole('region', { name: w('cap', lang), exact: true })).toBeVisible();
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

async function shot(p: Phone, name: string, theme: string) {
  await p.page.clock.fastForward(1500);
  await p.look(`spring ${name}`);
  if (!process.env.PW_WS) return;
  mkdirSync(OUT, { recursive: true });
  await p.page.screenshot({ path: `${OUT}/${name}-${theme}.png`, animations: 'disabled' });
  writeFileSync(`${OUT}/contrast-${name}-${theme}.json`, JSON.stringify(await lowest(p.page)));
}
const theme = (info: { project: { metadata: Record<string, unknown> } }) => info.project.metadata.theme as string;
/** a sheet by the name it says: its heading (a subject's name), or its capsule's word where it has none */
const sheet = (page: Page, name: string) => page.getByRole('dialog', { name, exact: true });
/** the builder's own pane: Today under it has classes of its own */
const pane = (page: Page, lang = 'ru') => page.getByRole('region', { name: w('cap', lang), exact: true });

test('the first use asks; then nothing yet', async ({ page, open }, info) => {
  const p = await at(page, open, 'new');
  await shot(p, 'consent', theme(info));
  await page.getByRole('button', { name: w('cOk'), exact: true }).click();
  await expect(page.getByText(w('empty'))).toBeVisible();
  await shot(p, 'empty', theme(info));
});

test('loading', async ({ page, open }, info) => {
  await shot(await at(page, open, 'slow'), 'loading', theme(info));
});

test('the weeks that fit, a subject\'s groups, a group added, choosing subjects', async ({ page, open }, info) => {
  const p = await at(page, open, 'some');
  await expect(page.locator('.slip').first()).toBeVisible();
  await shot(p, 'weeks', theme(info));
  await pane(page).getByRole('button', { name: /Calculus II/ }).first().click();
  await expect(sheet(page, 'Calculus II')).toBeVisible();
  await shot(p, 'groups', theme(info));
  await sheet(page, 'Calculus II').getByRole('button', { name: w('addGroup') }).click();
  await expect(page.getByRole('button', { name: w('addOk'), exact: true })).toBeVisible();
  await shot(p, 'new-group', theme(info));
  await p.back.press();
  await p.back.press();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await page.getByRole('button', { name: w('add'), exact: true }).click();
  await expect(sheet(page, w('capSubjects'))).toBeVisible();
  await shot(p, 'subjects', theme(info));
});

test('no week fits, and why', async ({ page, open }, info) => {
  const p = await at(page, open, 'none');
  await expect(page.getByText(w('none'), { exact: true })).toBeVisible();
  await shot(p, 'none', theme(info));
});

test('a main and a spare; by the keyboard too', async ({ page, open }, info) => {
  const p = await at(page, open, 'kept');
  await expect(page.locator('.slip').first()).toBeVisible();
  await shot(p, 'kept', theme(info));
  // a week that fits, opened and kept as the spare with the keyboard alone
  await page.locator('.wk').first().focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('dialog')).toBeVisible();
  await shot(p, 'week', theme(info));
  await page.getByRole('dialog').getByRole('button', { name: w('keepSpare'), exact: true }).focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await shot(p, 'spare', theme(info));
});

test('my own day: the main week replaces mine only after a yes', async ({ page, open }, info) => {
  const p = await at(page, open, 'day');
  await page.locator('.slip.ink').click();
  await page.getByRole('dialog').getByRole('button', { name: w('apply'), exact: true }).click();
  await expect(page.getByText(w('applyAsk'), { exact: true })).toBeVisible();
  await shot(p, 'replace', theme(info));
});

test('a group gone', async ({ page, open }, info) => {
  const p = await at(page, open, 'gone');
  await expect(page.locator('.slip').first()).toBeVisible();
  await shot(p, 'gone', theme(info));
});
test('eight subjects at once', async ({ page, open }, info) => {
  const p = await at(page, open, 'eight');
  await expect(page.locator('.slip').first()).toBeVisible();
  await shot(p, 'eight', theme(info));
});

test('the shared week as a friend sees it', async ({ page, open }, info) => {
  const p = await at(page, open, 'friend');
  await expect(page.getByRole('button', { name: w('start'), exact: true })).toBeVisible();
  await shot(p, 'friend', theme(info));
});

for (const [width, height] of [[320, 568], [430, 932]]) test(`Kazakh at ${width}: a kept week, no week, a subject's groups`, async ({ page, open }, info) => {
  await page.setViewportSize({ width, height });
  const p = await at(page, open, 'kept', 'kk');
  await expect(page.locator('.slip').first()).toBeVisible();
  await shot(p, `kk-${width}-kept`, theme(info));
  await pane(page, 'kk').getByRole('button', { name: /Algorithms/ }).first().click();
  await expect(sheet(page, 'Algorithms and Data Structures')).toBeVisible();
  await shot(p, `kk-${width}-groups`, theme(info));
});
test('Kazakh at 320: no week fits', async ({ page, open }, info) => {
  await page.setViewportSize({ width: 320, height: 568 });
  const p = await at(page, open, 'none', 'kk');
  await expect(page.getByText(w('none', 'kk'), { exact: true })).toBeVisible();
  await shot(p, 'kk-320-none', theme(info));
});

test('a computer\'s window', async ({ page, open }, info) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  const p = await at(page, open, 'kept');
  await expect(page.locator('.slip').first()).toBeVisible();
  await shot(p, 'computer', theme(info));
});
