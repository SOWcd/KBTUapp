// Accessibility (issue #362): the 15 main screens at 375 px in both themes (the snap-* projects: qa.py's people on a fixed
// clock, motion reduced). Four checks: axe-core's serious and critical violations (names, contrast, ARIA, and target
// size, WCAG 2.2's 24 px), the Tab order (each stop named, on screen, kept inside an open sheet), nothing moving without
// end under reduced motion, and text at 200% (nothing scrolls sideways or gets cut). Only new findings fail: what
// was there when the check came in is listed in a11y-allow.txt, one line per element, to be fixed and struck off.
// A line: `<theme> <screen> <rule> <element>` (the element as axe's selector, Svelte's hashed classes left out). The
// app runs in English here (its kept language choice, set before the launch): the lines and labels stay readable to
// every contributor, and the repo keeps Cyrillic in the UI strings only.
import { readFileSync } from 'node:fs';
import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';
import { test, expect, settled, mapItem, type Phone } from './fixtures';
import en from '../src/lib/i18n/en';

const tr = (k: keyof typeof en) => en[k] as string;
const nav = (page: Page) => page.getByRole('navigation', { name: tr('nav.label') });

const ALLOW = new Set(readFileSync(new URL('./a11y-allow.txt', import.meta.url), 'utf8').split('\n')
  .map((l) => l.trim()).filter((l) => l && !l.startsWith('#')));

/** The serious and critical violations on the screen as it is, or only inside `scope` (a sheet: the tab under it has
 *  its own test), as allowlist lines. target-size (WCAG 2.2 AA, 24 px or room around it) is off in axe by default. */
async function found(page: Page, theme: string, screen: string, scope?: string): Promise<string[]> {
  const axe = new AxeBuilder({ page }).options({ rules: { 'target-size': { enabled: true } } });
  const { violations } = await (scope ? axe.include(scope) : axe).analyze();
  return violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').flatMap((v) => v.nodes.map((n) =>
    `${theme} ${screen} ${v.id} ${n.target.join(' >> ').replace(/\.svelte-[\w-]+/g, '').replace(/\s+/g, ' ')}`));
}

const SHEET = '[role="dialog"]';

/** Keyboard and switch access (a screen reader's swipe walks the same order): Tab from the top of the screen or the
 *  sheet, up to 40 stops. Each stop must say what it is, be on the screen once focused, and, in a sheet, stay in it. */
async function tabWalk(page: Page, scope?: string): Promise<string[]> {
  await page.evaluate((scope) => {
    const root = scope ? [...document.querySelectorAll<HTMLElement>(scope)].pop() : null;
    (document.activeElement as HTMLElement | null)?.blur();
    root?.focus();
  }, scope);
  const out: string[] = [], seen = new Set<string>();
  for (let i = 0; i < 40; i++) {
    await page.keyboard.press('Tab');
    const at = await page.evaluate((scope) => {
      const el = document.activeElement as HTMLElement | null;
      if (!el || el === document.body) return null;
      const root = scope ? [...document.querySelectorAll<HTMLElement>(scope)].pop() : null;
      const r = el.getBoundingClientRect(), vw = innerWidth, vh = innerHeight;
      const label = (el.getAttribute('aria-label') || el.getAttribute('title') || el.innerText || (el as HTMLInputElement).placeholder || '').trim().replace(/\s+/g, ' ');
      const labelled = !!(label || el.getAttribute('aria-labelledby') || el.querySelector('img[alt]:not([alt=""]), svg[aria-label]') || (el.id && document.querySelector(`label[for="${el.id}"]`)) || el.closest('label'));
      const key = `${el.tagName.toLowerCase()}${el.className && typeof el.className === 'string' ? '.' + el.className.split(/\s+/).filter((c) => !c.startsWith('svelte-')).join('.') : ''} "${label.slice(0, 30)}"`;
      const problems: string[] = [];
      if (!labelled) problems.push('no name');
      if (!r.width || !r.height || r.bottom <= 0 || r.top >= vh || r.right <= 0 || r.left >= vw) problems.push('off screen');
      if (el.closest('[aria-hidden="true"], [inert]')) problems.push('hidden from readers');
      if (root && !root.contains(el)) problems.push('left the sheet');
      return { key, problems };
    }, scope);
    if (!at) continue;
    if (seen.has(at.key)) break; // round the loop
    seen.add(at.key);
    for (const p of at.problems) out.push(`${p}: ${at.key}`);
  }
  return out;
}

/** What still moves when the phone asks for reduced motion (the snap-* projects do): an endless running animation */
function moving(page: Page): Promise<string[]> {
  return page.evaluate(() => document.getAnimations().filter((a) => a.playState === 'running'
    && a.effect?.getTiming().iterations === Infinity).map((a) => {
    const t = (a.effect as KeyframeEffect).target as HTMLElement | null;
    return `${(a as CSSAnimation).animationName ?? 'script'} on ${t?.tagName.toLowerCase()}.${[...(t?.classList ?? [])].filter((c) => !c.startsWith('svelte-')).join('.')}`;
  }));
}

/** Text at 200% (Android's largest system font, which Telegram's web view follows): every size token doubled, then what
 *  no longer fits: the page scrolling sideways, words cut off by a box that hides its overflow. The words' own place is
 *  measured against that box, not the box's scroll size: a sheen wider than its card or a layer waiting under it is no
 *  cut word. ` // ` and what cuts it, by how much, is for the reader; a line is compared without it. The screen at
 *  this size goes to results/ux (the CI artifact `ux-*`), for a person to look at. */
async function bigText(page: Page, shot: string): Promise<string[]> {
  const style = await page.addStyleTag({ content: `:root { --fs-title: 68px; --fs-sec: 44px; --fs-card: 34px; --fs-body: 30px;
    --fs-sub: 26px; --fs-cap: 24px; --fs-micro: 22px; --fs-t1: 56px; --fs-t3: 40px; --fs-row: 34px; --fs-tab: 21px; }` });
  await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
  const out = await page.evaluate(() => {
    const vw = document.documentElement.clientWidth, res: string[] = [];
    const side = document.scrollingElement!.scrollWidth - vw;
    if (side > 1) res.push(`sideways ${side}px`);
    const name = (el: Element) => `${el.tagName.toLowerCase()}.${[...el.classList].filter((c) => !c.startsWith('svelte-')).join('.')} "${(el.textContent ?? '').trim().replace(/\s+/g, ' ').slice(0, 30)}"`;
    for (const el of document.querySelectorAll<HTMLElement>('body *')) {
      const cs = getComputedStyle(el), r = el.getBoundingClientRect();
      if (r.width <= 1 || r.height <= 1 || !el.checkVisibility({ opacityProperty: true, visibilityProperty: true }) || r.bottom <= 0 || r.top >= innerHeight || el.closest('[aria-hidden="true"], [inert]')) continue;
      const words = [...el.childNodes].filter((n) => n.nodeType === 3 && n.textContent!.trim());
      if (!words.length) continue; // holds text itself
      if (cs.textOverflow === 'ellipsis' || cs.webkitLineClamp !== 'none') continue; // cut on purpose, with its dots
      // the letters' own boxes: a line's box less the room the font keeps over and under its letters
      const air = parseFloat(cs.fontSize) * 0.12, lines = words.flatMap((n) => { const g = document.createRange(); g.selectNodeContents(n); return [...g.getClientRects()]; });
      const ink = { left: Math.min(...lines.map((l) => l.left)), right: Math.max(...lines.map((l) => l.right)), top: Math.min(...lines.map((l) => l.top)) + air, bottom: Math.max(...lines.map((l) => l.bottom)) - air };
      for (let a: HTMLElement | null = el; a && a !== document.body; a = a.parentElement) {
        const ac = getComputedStyle(a);
        if (ac.overflowY === 'auto' || ac.overflowY === 'scroll') break;
        if (ac.overflow === 'visible') continue;
        const b = a.getBoundingClientRect(), over = Math.max(ac.overflowX === 'visible' ? 0 : Math.max(b.left - ink.left, ink.right - b.right), ac.overflowY === 'visible' ? 0 : Math.max(b.top - ink.top, ink.bottom - b.bottom));
        if (over > 2) { res.push(`cut: ${name(el)} // ${Math.round(over)}px by ${a.tagName.toLowerCase()}.${a.classList[0] ?? ''}`); break; }
      }
    }
    return [...new Set(res)];
  });
  if (process.env.PW_WS) await page.screenshot({ path: `e2e/results/ux/text-200-${shot}.png`, animations: 'disabled' });
  await style.evaluate((s) => s.remove());
  return out;
}

async function check(p: Phone, screen: string, scope?: string) {
  const theme = test.info().project.metadata.theme as string;
  await p.page.clock.fastForward(5000); // the app's timers run out (the capsule at rest), as for the snapshots
  const axe = await found(p.page, theme, screen, scope); // first: the walks below move the focus and the layout
  const kinds = { motion: await moving(p.page), 'text-200': await bigText(p.page, `${theme}-${screen}`), focus: await tabWalk(p.page, scope) };
  const lines = [...new Set([...axe, ...Object.entries(kinds).flatMap(([k, v]) => v.map((x) => `${theme} ${screen} ${k} ${x}`))])];
  const known = lines.map((l) => l.replace(/ \/\/ .*$/, ''));
  const fresh = lines.filter((_, i) => !ALLOW.has(known[i]));
  const gone = [...ALLOW].filter((l) => l.startsWith(`${theme} ${screen} `) && !known.includes(l));
  if (gone.length) test.info().annotations.push({ type: 'a11y fixed: strike off a11y-allow.txt', description: gone.join('\n') });
  expect(fresh, `${screen}: new a11y findings (fix them; a deliberate exception goes into e2e/a11y-allow.txt)`).toEqual([]);
}

/** Ali, in English (lib/i18n: the kept choice wins over Telegram's language), past the launch's greeting */
async function ali(page: Page, open: (who: 'Ali') => Promise<Phone>) {
  await page.addInitScript(() => { try { localStorage.setItem('kb-lang', 'en'); } catch { /* storage blocked */ } });
  return settled(await open('Ali'));
}

test('Afisha', async ({ page, open }) => {
  await check(await ali(page, open), 'afisha');
});

for (const [screen, tab] of [['clubs', 'page.clubs'], ['forum', 'tab.forum'], ['me', 'tab.profile']] as const) {
  test(`the ${screen} tab`, async ({ page, open }) => {
    const p = await ali(page, open);
    await nav(p.page).getByRole('button', { name: tr(tab) }).click();
    await expect(nav(p.page).getByRole('button', { name: tr(tab) })).toHaveAttribute('aria-current', 'page');
    await check(p, screen);
  });
}

test('an event', async ({ page, open }) => {
  const p = await ali(page, open);
  await p.page.getByRole('button', { name: 'Open Mic: stand-up and music', exact: true }).first().click();
  await expect(p.page.getByRole('dialog').getByText('Atrium', { exact: true }).first()).toBeVisible();
  await check(p, 'event', SHEET);
});

test('a ticket', async ({ page, open }) => {
  const p = await ali(page, open); // qa.py has Ali going to the board games night
  await p.page.getByRole('button', { name: tr('event.ticket'), exact: true }).first().click();
  await expect(p.page.getByText(tr('tk.hint'))).toBeVisible();
  await check(p, 'ticket', `[role="dialog"][aria-label="${tr('event.ticket')}"]`); // the pass, full screen over the tab
});

test('a person', async ({ page, open }) => {
  const p = await ali(page, open);
  await nav(p.page).getByRole('button', { name: tr('tab.profile'), exact: true }).click();
  await p.page.getByRole('button', { name: new RegExp(`^${tr('page.friends')}`) }).first().click();
  await p.page.getByRole('button', { name: /Dana Seitova/ }).click(); // his friend
  await expect(p.page.getByRole('dialog').getByText('Dana S', { exact: true })).toBeVisible();
  await check(p, 'person', SHEET);
});

test('a club', async ({ page, open }) => {
  const p = await ali(page, open);
  await p.page.getByRole('button', { name: 'Open Mic: stand-up and music', exact: true }).first().click();
  await p.page.getByRole('dialog').getByRole('button', { name: 'Open Mic Club', exact: true }).click();
  await expect(p.page.getByRole('dialog').last().getByRole('button', { name: tr('join.apply'), exact: true })).toBeVisible();
  await check(p, 'club', SHEET);
});

test("a post's comments", async ({ page, open }) => {
  const p = await ali(page, open);
  await nav(p.page).getByRole('button', { name: tr('tab.forum') }).click();
  await p.page.locator('[data-post="2"] .open').click({ position: { x: 200, y: 22 } });
  await expect(p.page.getByRole('dialog', { name: tr('fct.title') }).getByText('Same question here')).toBeVisible();
  await check(p, 'comments', `[role="dialog"][aria-label="${tr('fct.title')}"]`);
});

test('writing a post', async ({ page, open }) => {
  const p = await ali(page, open);
  await nav(p.page).getByRole('button', { name: tr('tab.forum') }).click();
  await p.page.locator('[data-compose]').click();
  await expect(p.page.getByRole('dialog', { name: tr('fc.new') }).getByRole('textbox', { name: tr('fc.ph') })).toBeVisible();
  await check(p, 'write', `[role="dialog"][aria-label="${tr('fc.new')}"]`);
});

test('friends', async ({ page, open }) => {
  const p = await ali(page, open);
  await nav(p.page).getByRole('button', { name: tr('tab.profile'), exact: true }).click();
  await p.page.getByRole('button', { name: new RegExp(`^${tr('page.friends')}`) }).first().click();
  await expect(p.page.getByRole('dialog', { name: tr('page.friends') }).getByRole('button', { name: /Dana Seitova/ })).toBeVisible();
  await check(p, 'friends', `[role="dialog"][aria-label="${tr('page.friends')}"]`);
});

test('settings', async ({ page, open }) => {
  const p = await ali(page, open);
  await nav(p.page).getByRole('button', { name: tr('tab.profile'), exact: true }).click();
  await p.page.getByRole('button', { name: tr('me.settings'), exact: true }).click();
  await expect(p.page.getByRole('region', { name: tr('me.settings'), exact: true }).getByRole('button').first()).toBeVisible();
  await check(p, 'settings'); // a mode of the profile page, not a sheet: its Done and the badge above it stay in reach
});

test('the assistant', async ({ page, open }) => {
  const p = await ali(page, open);
  await p.page.getByRole('button', { name: tr('as.askAi'), exact: true }).click();
  await expect(p.page.getByRole('dialog', { name: tr('as.title') })).toBeVisible();
  await check(p, 'assistant', `[role="dialog"][aria-label="${tr('as.title')}"]`);
});

test('the campus map', async ({ page, open }) => {
  const p = await ali(page, open);
  await p.page.route('**/api/map/rooms', (r) => r.fulfill({ json: { updated: '', rooms: {} } }));
  await (await mapItem(p.page, tr('map.open'))).click();
  await expect(p.page.getByRole('group', { name: tr('map.floors') })).toBeVisible();
  await check(p, 'map');
});

test('games', async ({ page, open }) => {
  const p = await ali(page, open);
  await (await mapItem(p.page, tr('games.title'))).click(); // the app's menu (ui/places.ts)
  await expect(p.page.locator('[data-game=chess]')).toBeVisible();
  await check(p, 'games', SHEET);
});
