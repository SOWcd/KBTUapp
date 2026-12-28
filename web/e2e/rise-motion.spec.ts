// What grows out of a tapped thing and goes back into it (ui/rise.ts, in ui/Sheet), for a person to step through (the
// workflow rise-motion: the code before beside the branch's; nothing is compared): an event out of its card and out of a
// row's poster, a club out of its row, a game out of its cover, each with Back from rest and Back in the middle of the
// opening; an event pulled down; the application sent and opened again. As in Telegram on an iPhone.
//  - film: every 40 ms of the page's own time one picture (e2e/film.ts), e2e/results/motion/rise/<project>/<clip>/NN.png;
//    WebKit in both themes and Chromium. `calm` and `low`: the same under reduced motion and under power saving.
//  - pace: Chromium, the CPU 4x slower, in real time: the frames the page made in the move's first 700 ms against a
//    60 Hz screen's (a RISE line in the log, and rise/pace/<clip>-<run>.json).
// One worker: a busy machine drops frames. Only where RISE_MOTION is set (its own workflow).
import { mkdirSync, writeFileSync } from 'node:fs';
import type { APIRequestContext } from '@playwright/test';
import { test, expect, settled, mapItem, type Phone, type Qa } from './fixtures';
import { held } from './film';
import { during } from './frames';
import main from '../src/lib/i18n/ru';
import clubWords from '../src/lib/i18n/club.ru';

const ru = { ...main, ...clubWords };
const s = (k: keyof typeof ru) => ru[k] as string;
const OUT = 'e2e/results/motion/rise';

test.use({ viewport: { width: 375, height: 812 }, deviceScaleFactor: 2, reducedMotion: 'no-preference' });

type Page = Phone['page'];
type Stage = { p: Phone; page: Page };
type Clip = {
  name: string; frames: number;
  /** the made-up campus: a dozen clubs in the Clubs tab's list */
  clubs?: boolean;
  /** the server's state before the app opens (a club's round) */
  seed?: (qa: Qa, request: APIRequestContext) => Promise<void>;
  ready?: (st: Stage) => Promise<void>; move: (st: Stage) => Promise<void>;
  /** more of the move, at these frames (Back in the middle) */
  at?: (st: Stage, frame: number) => Promise<void>;
  light?: boolean; chromium?: boolean; quiet?: boolean; pace?: boolean;
};

const rest = (page: Page, ms = 900) => page.waitForTimeout(ms);
const back = ({ p }: Stage) => p.back.press();
/** Back at this frame: 160 ms in, the sheet about half-way */
const mid = (frame = 4) => async (st: Stage, i: number) => { if (i === frame) await back(st); };

// ---- an event ----
const card = (page: Page) => page.locator('.heroes .hit').first();
const event = ({ page }: Stage) => card(page).click();
async function inEvent(st: Stage) { await event(st); await expect(st.page.getByRole('dialog').first()).toBeVisible(); await rest(st.page, 1200); }
// a row under the hero: its small poster is what the page comes out of
const poster = (page: Page) => page.locator('.tab.on .list .row:not(.mine) .poster').first();
async function rows({ page }: Stage) { await expect(poster(page)).toBeAttached(); await poster(page).evaluate((el) => el.scrollIntoView({ block: 'center' })); await rest(page, 800); } // (clear of the tab bar)
// a finger on the poster itself (the row's middle is its place's own button, and a click scrolls the row under the tab bar first)
const eventRow = async ({ page }: Stage) => { const b = (await poster(page).boundingBox())!; await page.mouse.click(b.x + b.width / 2, b.y + b.height / 2); };
// a finger pulls the sheet down by its grip and lets go (the page's clock stands, so the sheet takes it as a fling)
const pull = ({ page }: Stage) => page.evaluate(() => {
  const panel = [...document.querySelectorAll<HTMLElement>('.sheet')].pop()!, grip = panel.querySelector('.grip') ?? panel;
  const box = grip.getBoundingClientRect(), x = box.left + box.width / 2, y0 = box.top + box.height / 2;
  const send = (kind: string, y: number) => {
    const e = new Event(kind, { bubbles: true, cancelable: true });
    const t = [{ identifier: 1, target: grip, clientX: x, clientY: y }];
    Object.defineProperties(e, { touches: { value: kind === 'touchend' ? [] : t }, changedTouches: { value: t } });
    grip.dispatchEvent(e);
  };
  send('touchstart', y0);
  for (let i = 1; i <= 10; i++) send('touchmove', y0 + 16 * i);
  send('touchend', y0 + 160);
});

// ---- a club ----
const tab = (page: Page) => page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: new RegExp(`^${s('page.clubs')}`) });
const row = (page: Page) => page.locator('.tab.on .row .rt').nth(2);
async function clubs({ page }: Stage) { await tab(page).click(); await page.getByRole('button', { name: new RegExp(`^${s('clubs.allN').split('{')[0]}\\d`) }).click(); await expect(row(page)).toBeVisible(); await row(page).scrollIntoViewIfNeeded(); await rest(page, 1200); }
const club = ({ page }: Stage) => row(page).click();
async function inClub(st: Stage) { await clubs(st); await club(st); await expect(st.page.getByRole('dialog').last().locator('.more')).toBeAttached(); await rest(st.page, 1400); }

// ---- the application ----
const ROUND = { title: 'Spring casting', closesAt: Math.floor(Date.now() / 1000) + 7 * 86400, departments: [], questions: [{ kind: 'short', text: 'Why us?', required: true }] };
// the club opens its round from another device (no page: the test's own page stays Ali's)
const round: Clip['seed'] = async (qa, request) => {
  const r = await request.post(`${qa.url}/api/orgs/1/round`, { headers: { Authorization: `tma ${new URLSearchParams(qa.link('Dana').split('#')[1]).get('tgWebAppData')}` }, data: ROUND });
  expect(r.ok(), await r.text()).toBe(true);
};
const clubPage = (page: Page) => page.getByRole('dialog').filter({ has: page.getByRole('heading', { name: /Open Mic Club/ }) });
const form = (page: Page) => page.getByRole('dialog').filter({ has: page.getByRole('heading', { name: ROUND.title }) });
async function filled({ page }: Stage) {
  await page.getByRole('button', { name: 'Board games night' }).first().click();
  await page.getByRole('dialog').last().getByRole('button', { name: 'Open Mic Club' }).click();
  await clubPage(page).getByRole('button', { name: s('join.apply'), exact: true }).click();
  await form(page).getByLabel('Why us?').fill('I host the open mic at my dorm');
  await form(page).getByLabel('Why us?').blur();
  await rest(page, 1000);
}
const send = ({ page }: Stage) => form(page).getByRole('button', { name: s('cast.send') }).click();
async function sent(st: Stage) { await filled(st); await send(st); await expect(form(st.page).getByRole('button', { name: s('cast.change') })).toBeVisible(); await rest(st.page, 4200); } // the toast gone
const change = ({ page }: Stage) => form(page).getByRole('button', { name: s('cast.change') }).click();

// ---- a game ----
const cover = (page: Page) => page.locator('[data-game=spy]');
async function inGames({ page }: Stage) { await (await mapItem(page, s('games.title'))).click(); await expect(cover(page).locator('img')).toBeVisible(); await rest(page, 1400); }
const game = ({ page }: Stage) => cover(page).click();
async function inGame(st: Stage) { await inGames(st); await game(st); await rest(st.page, 1600); }

const CLIPS: Clip[] = [
  { name: 'a-event-open', frames: 16, move: event, light: true, chromium: true, quiet: true, pace: true },
  { name: 'b-event-close', frames: 14, ready: inEvent, move: back, light: true, chromium: true, quiet: true, pace: true },
  { name: 'c-event-back-mid', frames: 18, move: event, at: mid(), chromium: true },
  { name: 'd-event-pull', frames: 12, ready: inEvent, move: pull },
  { name: 'e-row-open', frames: 16, ready: rows, move: eventRow, light: true, pace: true },
  { name: 'f-row-close', frames: 14, ready: async (st) => { await rows(st); await eventRow(st); await rest(st.page, 1200); }, move: back, light: true },
  { name: 'g-club-open', frames: 16, clubs: true, ready: clubs, move: club, light: true, chromium: true, quiet: true, pace: true },
  { name: 'h-club-close', frames: 14, clubs: true, ready: inClub, move: back, light: true, chromium: true, quiet: true, pace: true },
  { name: 'i-club-back-mid', frames: 18, clubs: true, ready: clubs, move: club, at: mid() },
  { name: 'j-game-open', frames: 16, ready: inGames, move: game, light: true, chromium: true, quiet: true, pace: true },
  { name: 'k-game-close', frames: 14, ready: inGame, move: back, light: true, chromium: true, quiet: true, pace: true },
  { name: 'l-game-back-mid', frames: 18, ready: inGames, move: game, at: mid() },
  { name: 'm-apply-sent', frames: 16, seed: round, ready: filled, move: send, light: true, chromium: true, quiet: true, pace: true },
  { name: 'n-apply-change', frames: 14, seed: round, ready: sent, move: change, light: true, chromium: true, pace: true },
];

type Open = (who: 'Ali' | 'Dana', o?: { platform: 'ios' }) => Promise<Phone>;
async function stage(open: Open, clip: Clip, qa: Qa, request: APIRequestContext): Promise<Stage> {
  await clip.seed?.(qa, request);
  const p = await settled(await open('Ali', { platform: 'ios' }));
  const page = p.page;
  await rest(page, 2600); // the launch's own work, the chunks fetched in its idle moments
  const st = { p, page };
  await clip.ready?.(st);
  await rest(page, 600);
  return st;
}

async function film(st: Stage, clip: Clip, dir: string, frames = clip.frames) {
  const step = await held(st.page);
  await clip.move(st);
  for (let i = 0; i < frames; i++) {
    await clip.at?.(st, i);
    await st.page.screenshot({ path: `${dir}/${clip.name}/${String(i).padStart(2, '0')}.png`, scale: 'css' });
    await step(40);
  }
}

const on = !!process.env.RISE_MOTION && !!process.env.PW_WS;
const each = (clips: Clip[], make: (clip: Clip) => void) => { for (const clip of clips) test.describe(() => { test.use({ qaArgs: clip.clubs ? ['--clubs'] : [] }); make(clip); }); };

each(CLIPS, (clip) => test(`film: ${clip.name}`, async ({ open, qa, request }, info) => {
  const name = info.project.name;
  test.skip(!on || !(name === 'webkit-375-dark' || (name === 'webkit-375-light' && clip.light) || (name === 'chromium-375-dark' && clip.chromium)), 'films: WebKit in both themes, Chromium');
  test.setTimeout(240_000);
  await film(await stage(open as Open, clip, qa, request), clip, `${OUT}/${name}`);
}));

// reduced motion, power saving: the same moves the plain way; nothing may be left half-way, doubled or missing
for (const how of ['calm', 'low'] as const) each(CLIPS.filter((c) => c.quiet), (clip) => test(`film ${how}: ${clip.name}`, async ({ open, page, qa, request }, info) => {
  test.skip(!on || info.project.name !== 'webkit-375-dark', 'one each, WebKit');
  test.setTimeout(240_000);
  if (how === 'calm') await page.emulateMedia({ reducedMotion: 'reduce' });
  else await page.addInitScript(() => { try { localStorage.setItem('kb-power', JSON.stringify({ mode: 'on', told: true })); } catch { /* blocked */ } });
  await film(await stage(open as Open, clip, qa, request), clip, `${OUT}/${how}`, 10);
}));

// real time, the CPU 4x slower: the frames made while it moves
for (const run of [1, 2, 3]) each(CLIPS.filter((c) => c.pace), (clip) => test(`pace ${run}: ${clip.name}`, async ({ open, qa, request }, info) => {
  test.skip(!on || info.project.name !== 'chromium-375-dark', 'Chromium alone can slow its CPU');
  test.setTimeout(240_000);
  const st = await stage(open as Open, clip, qa, request), page = st.page;
  await (await page.context().newCDPSession(page)).send('Emulation.setCPUThrottlingRate', { rate: 4 });
  await page.bringToFront();
  await rest(page, 500);
  const pace = { clip: clip.name, run, ...(await during(page, () => clip.move(st))) };
  console.log(`RISE ${JSON.stringify(pace)}`);
  mkdirSync(`${OUT}/pace`, { recursive: true });
  writeFileSync(`${OUT}/pace/${clip.name}-${run}.json`, JSON.stringify(pace));
}));
