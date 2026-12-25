// The app's frame in motion, for a person to step through (CI's artifact `shell-motion`; nothing is compared): the tabs
// by a tap, by fast taps, held and dragged along, a round island pressed, the four dots' menu (Telegram's and the top pill's shelf), a pull-down menu, the Afisha's hero swiped, an event out of its card
// and back, the ticket, a toast. As in Telegram on an iPhone.
//  - film: every 40 ms of the page's own time one picture (e2e/film.ts), e2e/results/motion/shell/<project>/<clip>/NN.png;
//    WebKit in both themes and Chromium. `calm-` and `low-`: the same under reduced motion and under power saving.
//  - pace: Chromium, the CPU 4x slower, in real time: the frames the page made in the move's first 700 ms against a
//    60 Hz screen's (a SHELL line in the log, and shell/pace/<clip>-<run>.json).
// Its own CI part (SHELL_MOTION), one worker: a busy machine drops frames.
import { mkdirSync, writeFileSync } from 'node:fs';
import { test, expect, settled, type Phone } from './fixtures';
import { held } from './film';
import ru from '../src/lib/i18n/ru';

const s = (k: keyof typeof ru) => ru[k] as string;
const OUT = 'e2e/results/motion/shell';

test.use({ viewport: { width: 375, height: 812 }, deviceScaleFactor: 2, reducedMotion: 'no-preference' });

type Stage = { p: Phone; page: Phone['page'] };
type Clip = {
  name: string; frames: number;
  ready?: (st: Stage) => Promise<void>; move: (st: Stage) => Promise<void>;
  /** more of the move, at these frames (fast taps, a finger's path) */
  at?: (st: Stage, frame: number) => Promise<void>;
  /** before this frame the clock runs on so many ms with no picture (a toast being read) */
  skip?: [frame: number, ms: number];
  light?: boolean; chromium?: boolean; quiet?: boolean; pace?: boolean;
  /** where our own pills hold the top corners (the home-screen app, a computer): the four dots are the right pill's shelf */
  pills?: boolean;
};

const tab = (page: Stage['page'], key: 'tab.afisha' | 'tab.forum' | 'page.clubs' | 'tab.profile') =>
  page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: new RegExp(`^${s(key)}`) });
const dots = (page: Stage['page']) => page.getByRole('button', { name: s('web.menu'), exact: true });
const shelf = (page: Stage['page']) => page.locator('header').getByRole('button', { name: s('web.menu'), exact: true });
const link = (page: Stage['page'], to: string) => page.evaluate((d) => { dispatchEvent(new CustomEvent('kb:open', { detail: d })); }, to);
const rest = (page: Stage['page'], ms = 900) => page.waitForTimeout(ms);
async function openEvent({ page }: Stage) { await page.locator('.heroes .hit').first().click(); await expect(page.getByRole('dialog').first()).toBeVisible(); await rest(page, 1200); }
async function openTicket({ page }: Stage) { await link(page, 'tk_2'); await expect(page.getByRole('group', { name: s('event.ticket') })).toBeVisible(); await rest(page, 1200); }
// the hero's row under a finger: 0..1 of one card's step
const drag = (page: Stage['page'], k: number) => page.locator('.heroes').evaluate((el, k) => {
  const a = el.children[0] as HTMLElement, b = el.children[1] as HTMLElement | undefined;
  el.style.scrollSnapType = k < 1 ? 'none' : '';
  el.scrollLeft = (b ? b.offsetLeft - a.offsetLeft : 0) * k;
}, k);
const ease = (k: number) => (k < 0.5 ? 2 * k * k : 1 - (2 - 2 * k) ** 2 / 2);
const mid = async (loc: ReturnType<Stage['page']['locator']>) => { const b = (await loc.boundingBox())!; return [b.x + b.width / 2, b.y + b.height / 2] as const; };
const press = async (page: Stage['page'], loc: ReturnType<Stage['page']['locator']>) => { const [x, y] = await mid(loc); await page.mouse.move(x, y); await page.mouse.down(); };
const letGoOff = async ({ page }: Stage, i: number) => { if (i === 5) { await page.mouse.move(187, 400); await page.mouse.up(); } };

const CLIPS: Clip[] = [
  { name: 'a-tab', frames: 16, move: ({ page }) => tab(page, 'tab.profile').click(), light: true, chromium: true, quiet: true, pace: true },
  { name: 'b-tab-fast', frames: 22, move: ({ page }) => tab(page, 'tab.forum').click(), chromium: true, pace: true,
    at: async ({ page }, i) => { if (i === 2) await tab(page, 'page.clubs').click(); if (i === 4) await tab(page, 'tab.profile').click(); } },
  { name: 'c-dots-open', frames: 14, move: ({ page }) => dots(page).click(), light: true, chromium: true, quiet: true, pace: true },
  { name: 'd-dots-close', frames: 10, ready: async ({ page }) => { await dots(page).click(); await rest(page); }, move: ({ p }) => p.back.press(), pace: true },
  { name: 'e-menu-open', frames: 14, move: ({ page }) => page.locator('.mapb').dispatchEvent('contextmenu'), light: true, chromium: true },
  { name: 'f-menu-close', frames: 8, ready: async ({ page }) => { await page.locator('.mapb').dispatchEvent('contextmenu'); await rest(page); }, move: ({ p }) => p.back.press() },
  { name: 'g-hero-swipe', frames: 20, move: ({ page }) => drag(page, 0.02), light: true,
    at: async ({ page }, i) => { if (i > 0 && i <= 12) await drag(page, ease(i / 12)); } },
  { name: 'h-event-open', frames: 16, move: ({ page }) => page.locator('.heroes .hit').first().click(), light: true, chromium: true, quiet: true, pace: true },
  { name: 'i-event-close', frames: 12, ready: openEvent, move: ({ p }) => p.back.press(), light: true, chromium: true, pace: true },
  { name: 'j-ticket-open', frames: 16, move: ({ page }) => link(page, 'tk_2'), chromium: true, quiet: true, pace: true },
  { name: 'k-ticket-close', frames: 10, ready: openTicket, move: ({ p }) => p.back.press() },
  { name: 'l-toast', frames: 46, skip: [30, 1300], move: ({ page }) => link(page, 'no-such-link'), light: true, chromium: true, quiet: true, pace: true },
  { name: 'n-shelf-open', frames: 20, pills: true, move: ({ page }) => shelf(page).click(), light: true, chromium: true, quiet: true, pace: true },
  { name: 'o-shelf-close', frames: 14, pills: true, ready: async ({ page }) => { await shelf(page).click(); await rest(page); }, move: ({ page }) => shelf(page).click(), chromium: true, pace: true },
  // a finger on the bar (the mouse stands in for it): held on a tab and let go; along the bar from the first tab to the
  // last and let go; a round island pressed, then let go off it (nothing opens: the press and its release alone)
  { name: 'p-tab-hold', frames: 18, move: ({ page }) => press(page, tab(page, 'tab.profile')), light: true, chromium: true, quiet: true, pace: true,
    at: async ({ page }, i) => { if (i === 5) await page.mouse.up(); } },
  { name: 'q-tab-drag', frames: 26, move: ({ page }) => press(page, tab(page, 'tab.afisha')), chromium: true, pace: true,
    at: async ({ page }, i) => {
      if (i >= 1 && i <= 12) { const [a, y] = await mid(tab(page, 'tab.afisha')), [b] = await mid(tab(page, 'tab.profile')); await page.mouse.move(a + (b - a) * ease(i / 12), y); }
      if (i === 14) await page.mouse.up();
    } },
  // a slow finger: 3 px a picture; one pill under it, nothing beside or behind it
  { name: 't-tab-slow', frames: 24, move: ({ page }) => press(page, tab(page, 'tab.afisha')), light: true,
    at: async ({ page }, i) => { if (i >= 1) { const [x, y] = await mid(tab(page, 'tab.afisha')); await page.mouse.move(x + 3 * i, y); } } },
  { name: 'r-corner-press', frames: 16, move: ({ page }) => press(page, page.locator('.mapb')), light: true, at: letGoOff },
  { name: 's-plus-press', frames: 16, ready: async ({ page }) => { await tab(page, 'tab.forum').click(); await rest(page, 1200); }, move: ({ page }) => press(page, page.locator('[data-compose]')), at: letGoOff },
  // a toast over an open sheet drops from the top; the capsule says the sheet's name under it
  { name: 'm-toast-top', frames: 46, skip: [30, 1300], ready: openEvent, move: ({ page }) => link(page, 'no-such-link') },
];

async function stage({ open, page, qa }: { open: (who: 'Ali', o?: { platform: 'ios' | 'tdesktop' }) => Promise<Phone>; page: Phone['page']; qa: { sql: (q: string) => void } }, clip: Clip): Promise<Stage> {
  qa.sql("UPDATE registrations SET ticket_code = '2-AB23' WHERE event_id = 2 AND user_id = 2"); // made up
  const p = await settled(await open('Ali', { platform: clip.pills ? 'tdesktop' : 'ios' }));
  await expect(clip.pills ? shelf(page) : dots(page)).toBeVisible();
  await rest(page, 2600); // the launch's own work, the menus' chunks in their idle moments, the capsule's boot width
  const st = { p, page };
  await clip.ready?.(st);
  await rest(page, 600);
  return st;
}

async function film(st: Stage, clip: Clip, dir: string, frames = clip.frames) {
  const step = await held(st.page);
  await clip.move(st);
  for (let i = 0; i < frames; i++) {
    if (clip.skip?.[0] === i) await step(clip.skip[1]);
    await clip.at?.(st, i);
    await st.page.screenshot({ path: `${dir}/${clip.name}/${String(i).padStart(2, '0')}.png`, scale: 'css' });
    await step(40);
  }
}

const on = !!process.env.SHELL_MOTION && !!process.env.PW_WS;

for (const clip of CLIPS) test(`film: ${clip.name}`, async ({ open, page, qa }, info) => {
  const name = info.project.name;
  test.skip(!on || !(name === 'webkit-375-dark' || (name === 'webkit-375-light' && clip.light) || (name === 'chromium-375-dark' && clip.chromium)), 'films: WebKit in both themes, Chromium');
  await film(await stage({ open, page, qa }, clip), clip, `${OUT}/${name}`);
});

// reduced motion, power saving: the same moves; nothing may be left half-way, doubled or missing
for (const how of ['calm', 'low'] as const) for (const clip of CLIPS.filter((c) => c.quiet)) test(`film ${how}: ${clip.name}`, async ({ open, page, qa }, info) => {
  test.skip(!on || info.project.name !== 'webkit-375-dark', 'one each, WebKit');
  if (how === 'calm') await page.emulateMedia({ reducedMotion: 'reduce' });
  else await page.addInitScript(() => { try { localStorage.setItem('kb-power', JSON.stringify({ mode: 'on', told: true })); } catch { /* blocked */ } });
  await film(await stage({ open, page, qa }, clip), clip, `${OUT}/${how}`, clip.skip ? clip.frames : 8);
});

// real time, the CPU 4x slower: the frames made while it moves
for (const run of [1, 2, 3]) for (const clip of CLIPS.filter((c) => c.pace)) test(`pace ${run}: ${clip.name}`, async ({ open, page, qa }, info) => {
  test.skip(!on || info.project.name !== 'chromium-375-dark', 'Chromium alone can slow its CPU');
  const st = await stage({ open, page, qa }, clip);
  await (await page.context().newCDPSession(page)).send('Emulation.setCPUThrottlingRate', { rate: 4 });
  await page.bringToFront();
  await rest(page, 500);
  await page.evaluate(() => {
    const w = window as unknown as { __gaps: number[]; __stop?: boolean };
    w.__gaps = []; w.__stop = false;
    let last = performance.now();
    const frame = (now: number) => { w.__gaps.push(now - last); last = now; if (!w.__stop) requestAnimationFrame(frame); };
    requestAnimationFrame(frame);
  });
  await clip.move(st);
  if (clip.at) for (let i = 0; i < 6; i++) { await clip.at(st, i); await page.waitForTimeout(40); }
  await page.waitForTimeout(700);
  const gaps = await page.evaluate(() => { const w = window as unknown as { __gaps: number[]; __stop?: boolean }; w.__stop = true; return w.__gaps.slice(1); });
  const pace = { clip: clip.name, run, frames: gaps.length, late: gaps.filter((g) => g > 25).length, over33: gaps.filter((g) => g > 33.4).length, worstMs: Math.round(Math.max(0, ...gaps) * 10) / 10 };
  console.log(`SHELL ${JSON.stringify(pace)}`);
  mkdirSync(`${OUT}/pace`, { recursive: true });
  writeFileSync(`${OUT}/pace/${clip.name}-${run}.json`, JSON.stringify(pace));
});
