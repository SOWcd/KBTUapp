// The profile's and the clubs' movements, for a person to step through (the workflow profile-motion: main's code beside
// the branch's; nothing is compared): the badge turned to its QR and back, the QR lifted into the pass and put back, the
// page pulled under the lanyard, an award and its coin, a club out of its row, the application sent and opened again, the
// Gallery, a place's and an event's album, the Games and a game out of its cover. As in Telegram on an iPhone.
//  - film: every 40 ms of the page's own time one picture, e2e/results/motion/profile/<project>/<clip>/NN.png; WebKit
//    in both themes and Chromium. `calm` and `low`: the same under reduced motion and under power saving.
//  - pace: Chromium, the CPU 4x slower, in real time: the frames the page made in the move's first 700 ms against a
//    60 Hz screen's (a PROFILE line in the log, and profile/pace/<clip>-<run>.json).
// One worker: a busy machine drops frames. Only where PROFILE_MOTION is set (its own workflow).
import { mkdirSync, writeFileSync } from 'node:fs';
import type { APIRequestContext } from '@playwright/test';
import { test, expect, settled, mapItem, type Phone, type Qa } from './fixtures';
import main from '../src/lib/i18n/ru';
import clubWords from '../src/lib/i18n/club.ru';

const ru = { ...main, ...clubWords };
const s = (k: keyof typeof ru) => ru[k] as string;
const OUT = 'e2e/results/motion/profile';

test.use({ viewport: { width: 375, height: 812 }, deviceScaleFactor: 2, reducedMotion: 'no-preference' });

type Page = Phone['page'];
type Stage = { p: Phone; page: Page };
type Clip = {
  name: string; frames: number;
  /** the server's state before the app opens (a club's round) */
  seed?: (qa: Qa, request: APIRequestContext) => Promise<void>;
  ready?: (st: Stage) => Promise<void>; move: (st: Stage) => Promise<void>;
  /** more of the move, at these frames (a finger's path) */
  at?: (st: Stage, frame: number) => Promise<void>;
  light?: boolean; chromium?: boolean; quiet?: boolean; pace?: boolean;
};

const tab = (page: Page, key: 'tab.profile' | 'page.clubs') =>
  page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: new RegExp(`^${s(key)}`) });
const rest = (page: Page, ms = 900) => page.waitForTimeout(ms);
const top = (page: Page) => page.getByRole('dialog').last();

// ---- the profile ----
async function profile({ page }: Stage) {
  await tab(page, 'tab.profile').click();
  await expect(page.locator('.hang .lan-key.low')).toBeVisible();
  await rest(page, 2400); // the badge has swung in, its back is drawn
}
const flip = ({ page }: Stage) => page.locator('.hang .lan-key.low').click();
async function flipped(st: Stage) { await profile(st); await flip(st); await expect(st.page.locator('.back .plate .qr > svg')).toBeVisible(); await rest(st.page, 1200); }
const lift = ({ page }: Stage) => page.locator('.back .plate').click();
async function lifted(st: Stage) { await flipped(st); await lift(st); await expect(st.page.locator('.stage .plate .qr > svg')).toBeInViewport(); await rest(st.page, 1200); }
// the page under a finger pulled down and let go, as iOS's own rubber band moves it: the scroller stays, what is in it goes
// (the badge's own code is told nothing: its strap needs no signal. The code before that set a class from a scroll
// listener, on an iPhone about two of these frames late: `late` is that class by hand, for the film of the old code)
const pull = (page: Page, px: number, late = px) => page.locator('.tab.on .scroll').first().evaluate((el, [y, was]) => {
  for (const c of el.children) (c as HTMLElement).style.translate = y ? `0 ${y}px` : '';
  el.querySelector('.hang')?.classList.toggle('pulled', was > 0);
}, [px, late]);
// a pull to the deepest a finger takes it on this screen and the fling back, 0 at both ends
const DEEP = 290, pulledAt = (i: number) => (i > 0 && i < 16 ? Math.round(DEEP * Math.sin((Math.PI * i) / 16)) : 0);
const award = ({ page }: Stage) => page.locator('.shelf .row button').first().click();
async function awarded(st: Stage) { await profile(st); await award(st); await expect(st.page.locator('.stage .pop')).toBeVisible(); await rest(st.page, 2600); }

// ---- the clubs ----
const ROUND = { title: 'Spring casting', closesAt: Math.floor(Date.now() / 1000) + 7 * 86400, departments: [], questions: [{ kind: 'short', text: 'Why us?', required: true }] };
// the club opens its round from another device (no page: the test's own page stays Ali's)
const round: Clip['seed'] = async (qa, request) => {
  const r = await request.post(`${qa.url}/api/orgs/1/round`, { headers: { Authorization: `tma ${new URLSearchParams(qa.link('Dana').split('#')[1]).get('tgWebAppData')}` }, data: ROUND });
  expect(r.ok(), await r.text()).toBe(true);
};
// a club's row in the Clubs tab's list
const row = (page: Page) => page.locator('.tab.on .row .rt').nth(2);
async function clubs({ page }: Stage) { await tab(page, 'page.clubs').click(); await page.getByRole('button', { name: new RegExp(`^${s('clubs.allN').split('{')[0]}\\d`) }).click(); await expect(row(page)).toBeVisible(); await row(page).scrollIntoViewIfNeeded(); await rest(page, 1200); }
const club = ({ page }: Stage) => row(page).click();
async function clubbed(st: Stage) { await clubs(st); await club(st); await expect(top(st.page).locator('.more')).toBeAttached(); await rest(st.page, 1400); } // its page is in
// the club with a round open, from one of its events on the Afisha
const clubPage = (page: Page) => page.getByRole('dialog').filter({ has: page.getByRole('heading', { name: /Open Mic Club/ }) });
async function recruiting({ page }: Stage) {
  await page.getByRole('button', { name: 'Board games night' }).first().click();
  await page.getByRole('dialog').last().getByRole('button', { name: 'Open Mic Club' }).click();
  await expect(clubPage(page).getByRole('button', { name: s('join.apply'), exact: true })).toBeVisible();
  await rest(page, 1400);
}
const form = (page: Page) => page.getByRole('dialog').filter({ has: page.getByRole('heading', { name: ROUND.title }) });
const apply = ({ page }: Stage) => clubPage(page).getByRole('button', { name: s('join.apply'), exact: true }).click();
async function filled(st: Stage) {
  await recruiting(st); await apply(st);
  const f = form(st.page);
  await f.getByLabel('Why us?').fill('I host the open mic at my dorm');
  await f.getByLabel('Why us?').blur();
  await rest(st.page, 1000);
}
const send = ({ page }: Stage) => form(page).getByRole('button', { name: s('cast.send') }).click();
async function sent(st: Stage) { await filled(st); await send(st); await expect(form(st.page).getByRole('button', { name: s('cast.change') })).toBeVisible(); await rest(st.page, 4200); } // the toast gone

// ---- the Gallery ----
const gallery = ({ page }: Stage) => page.getByRole('button', { name: s('gallery.title'), exact: true }).first().click();
const home = (page: Page) => page.getByRole('region', { name: s('gallery.title'), exact: true });
async function inGallery(st: Stage) {
  const loaded = st.page.waitForResponse((r) => new URL(r.url()).pathname === '/api/gallery' && r.request().method() === 'GET');
  await gallery(st);
  expect((await loaded).ok()).toBe(true);
  await expect(home(st.page)).toBeVisible();
  await expect(home(st.page).locator('.shelf button img').first()).toBeVisible();
  await rest(st.page, 1600);
}
const place = ({ page }: Stage) => home(page).locator('.places button').first().click();
const album = ({ page }: Stage) => home(page).locator('.shelf button').first().click();

// ---- the Games ----
const games = async ({ page }: Stage) => { await (await mapItem(page, s('games.title'))).click(); };
async function inGames(st: Stage) { await games(st); await expect(st.page.locator('[data-game=spy] img')).toBeVisible(); await rest(st.page, 1400); }
const game = ({ page }: Stage) => page.locator('[data-game=spy]').click();

const back = ({ p }: Stage) => p.back.press();
const then = (...steps: ((st: Stage) => Promise<unknown>)[]) => async (st: Stage) => { for (const f of steps) { await f(st); await rest(st.page, 1400); } };

const CLIPS: Clip[] = [
  { name: 'a-badge-to-qr', frames: 24, ready: profile, move: flip, light: true, chromium: true, quiet: true, pace: true },
  { name: 'b-qr-to-badge', frames: 24, ready: flipped, move: back, chromium: true, pace: true },
  // Back while it is still turning: it goes home from where it is
  { name: 'b2-badge-turned-back', frames: 26, ready: profile, move: flip, at: async (st, i) => { if (i === 5) await back(st); } },
  { name: 'c-pass-open', frames: 20, ready: flipped, move: lift, light: true, chromium: true, quiet: true, pace: true },
  { name: 'd-pass-close', frames: 14, ready: lifted, move: back, light: true, chromium: true, pace: true },
  { name: 'e-lanyard-pull', frames: 20, ready: profile, move: async () => {}, light: true,
    at: ({ page }, i) => pull(page, pulledAt(i), pulledAt(i - 2)) },
  { name: 'f-award-open', frames: 32, ready: profile, move: award, light: true, chromium: true, quiet: true, pace: true },
  { name: 'g-award-close', frames: 10, ready: awarded, move: back, chromium: true, pace: true },
  { name: 'h-club-open', frames: 16, ready: clubs, move: club, light: true, chromium: true, quiet: true, pace: true },
  { name: 'i-club-close', frames: 14, ready: clubbed, move: back, light: true, chromium: true, pace: true },
  { name: 'j-apply-open', frames: 16, seed: round, ready: recruiting, move: apply, chromium: true, pace: true },
  { name: 'k-apply-sent', frames: 30, seed: round, ready: filled, move: send, light: true, chromium: true, quiet: true, pace: true },
  { name: 'l-apply-change', frames: 14, seed: round, ready: sent, move: ({ page }) => form(page).getByRole('button', { name: s('cast.change') }).click(), light: true, chromium: true, quiet: true },
  { name: 'm-gallery-open', frames: 16, move: gallery, light: true, chromium: true, quiet: true, pace: true },
  { name: 'n-gallery-close', frames: 12, ready: inGallery, move: back, chromium: true },
  { name: 'o-place-open', frames: 16, ready: inGallery, move: place, light: true, chromium: true, pace: true },
  { name: 'p-place-close', frames: 12, ready: then(inGallery, place), move: back, chromium: true },
  { name: 'q-album-open', frames: 20, ready: inGallery, move: album, light: true, chromium: true, quiet: true, pace: true },
  { name: 'r-album-close', frames: 14, ready: then(inGallery, album), move: back, chromium: true },
  { name: 's-games-open', frames: 16, move: games, light: true, chromium: true, pace: true },
  { name: 't-game-open', frames: 18, ready: inGames, move: game, light: true, chromium: true, quiet: true, pace: true },
  { name: 'u-game-close', frames: 14, ready: then(inGames, game), move: back, light: true, chromium: true, pace: true },
];

type Open = (who: 'Ali' | 'Dana', o?: { platform: 'ios' }) => Promise<Phone>;
async function stage(open: Open, clip: Clip, qa: Qa, request: APIRequestContext): Promise<Stage> {
  await clip.seed?.(qa, request);
  const p = await settled(await open('Ali', { platform: 'ios' }));
  const page = p.page;
  await page.bringToFront(); // WebKit's layout and opening animations need a visible tab before ready() too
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

const on = !!process.env.PROFILE_MOTION && !!process.env.PW_WS;
// a dozen clubs in the Clubs tab's list; a clip with a round keeps the plain seed, where Open Mic may open one
const each = (clips: Clip[], make: (clip: Clip) => void) => { for (const clip of clips) test.describe(() => { test.use({ qaArgs: clip.seed ? [] : ['--clubs'] }); make(clip); }); };

each(CLIPS, (clip) => test(`film: ${clip.name}`, async ({ open, qa, request }, info) => {
  const name = info.project.name;
  test.skip(!on || !(name === 'webkit-375-dark' || (name === 'webkit-375-light' && clip.light) || (name === 'chromium-375-dark' && clip.chromium)), 'films: WebKit in both themes, Chromium');
  test.setTimeout(240_000);
  await film(await stage(open as Open, clip, qa, request), clip, `${OUT}/${name}`);
}));

// reduced motion, power saving: the same moves; nothing may be left half-way, doubled or missing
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
  await page.evaluate(() => {
    const w = window as unknown as { __gaps: number[]; __stop?: boolean };
    w.__gaps = []; w.__stop = false;
    let last = performance.now();
    const frame = (now: number) => { w.__gaps.push(now - last); last = now; if (!w.__stop) requestAnimationFrame(frame); };
    requestAnimationFrame(frame);
  });
  await clip.move(st);
  await page.waitForTimeout(700);
  const gaps = await page.evaluate(() => { const w = window as unknown as { __gaps: number[]; __stop?: boolean }; w.__stop = true; return w.__gaps.slice(1); });
  const pace = { clip: clip.name, run, frames: gaps.length, late: gaps.filter((g) => g > 25).length, over33: gaps.filter((g) => g > 33.4).length, worstMs: Math.round(Math.max(0, ...gaps) * 10) / 10 };
  console.log(`PROFILE ${JSON.stringify(pace)}`);
  mkdirSync(`${OUT}/pace`, { recursive: true });
  writeFileSync(`${OUT}/pace/${clip.name}-${run}.json`, JSON.stringify(pace));
}));

/** From here every animation is held where it starts and moved by hand; timers and frames run on the stepped clock.
 *  Gives the step: so many ms of the page's own time.
 *  ponytail: the Forum's film (e2e/forum-motion.spec.ts) has the same function; one shared file once both are in main */
async function held(page: Page): Promise<(ms: number) => Promise<void>> {
  await page.evaluate(() => {
    const seen = new Set<Animation>(), over = new WeakSet<Animation>();
    // endless ones (a skeleton's breath) run on; one WebKit won't hold is left alone
    const hold = (a: Animation) => {
      if (seen.has(a) || over.has(a)) return;
      over.add(a);
      try { if (Number.isFinite(Number(a.effect?.getComputedTiming().endTime))) { a.pause(); a.currentTime = 0; seen.add(a); } } catch { /* left to run */ }
    };
    const sweep = () => document.getAnimations().forEach(hold);
    const animate = Element.prototype.animate;
    Element.prototype.animate = function (...args: Parameters<Element['animate']>) { const a = animate.apply(this, args); hold(a); return a; };
    // a move turned back (the badge, Back mid-turn) runs the same animations the other way: held again at once
    const reverse = Animation.prototype.reverse;
    Animation.prototype.reverse = function () { reverse.call(this); if (seen.has(this)) this.pause(); };
    for (const e of ['transitionrun', 'animationstart']) document.addEventListener(e, sweep, true);
    (window as unknown as { __film: (ms: number) => void }).__film = (ms) => {
      sweep();
      for (const a of seen) {
        const end = Number(a.effect?.getComputedTiming().endTime ?? 0), next = Number(a.currentTime ?? 0) + ms * a.playbackRate;
        try { if (next >= end || (next <= 0 && a.playbackRate < 0)) { seen.delete(a); a.finish(); } else a.currentTime = next; } catch { seen.delete(a); }
      }
    };
  });
  await page.clock.install();
  await page.clock.pauseAt(Date.now() + 2000);
  return async (ms) => {
    await page.clock.runFor(ms);
    await page.evaluate((n) => (window as unknown as { __film: (ms: number) => void }).__film(n), ms);
  };
}
