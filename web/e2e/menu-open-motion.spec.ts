// The six places of the app's menu (ui/places.ts: the map, the Feed, the Gallery, the News, Games, the anthem) as they
// open out of the menu and go on Back, for a person to step through (the workflow menu-open-motion: the code before
// beside the branch's; nothing is compared). As in Telegram on an iPhone, 375 px.
//  - film: every 40 ms of the page's own time one picture (e2e/film.ts), e2e/results/motion/menu/<project>/<clip>/NN.png,
//    and the same pictures side by side in one strip, <clip>.png; WebKit in both themes and Chromium. `calm`: the same
//    under reduced motion. `bar-*`: the same places picked in the top bar's four dots (Telegram on a computer), Chromium.
//  - reel: Chromium in real time, all six opened and closed, one recording (reel-<theme>.webm).
//  - pace: Chromium, the CPU 4x slower, in real time: the frames the page made in the move's first 700 ms against a
//    60 Hz screen's (a MENU line in the log, and menu/pace/<clip>-<run>.json).
// One worker: a busy machine drops frames. Only where MENU_MOTION is set (its own workflow).
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import type { Browser } from '@playwright/test';
import { test, settled, mapItem, type Phone } from './fixtures';
import { held } from './film';
import { during } from './frames';
import ru from '../src/lib/i18n/ru';

const s = (k: keyof typeof ru) => ru[k] as string;
const OUT = 'e2e/results/motion/menu';
const PLACES = [['map', 'map.open'], ['feed', 'page.feed'], ['gallery', 'gallery.title'], ['news', 'page.news'], ['games', 'games.title'], ['anthem', 'anthem.title']] as const;

test.use({ viewport: { width: 375, height: 812 }, deviceScaleFactor: 2, reducedMotion: 'no-preference', video: { mode: 'on', size: { width: 375, height: 812 } } });

type Page = Phone['page'];
type Stage = { p: Phone; page: Page };
type Clip = { name: string; frames: number; ready: (st: Stage) => Promise<void>; move: (st: Stage) => Promise<void>; at?: (st: Stage, frame: number) => Promise<void>; both?: boolean; bar?: boolean };

const rest = (page: Page, ms = 900) => page.waitForTimeout(ms);
const back = ({ p }: Stage) => p.back.press();
const CLIPS: Clip[] = PLACES.flatMap(([name, key]) => {
  const label = s(key);
  const menu = async ({ page }: Stage) => { await (await mapItem(page, label)).waitFor(); await rest(page, 700); };
  const pick = ({ page }: Stage) => page.getByRole('menuitem', { name: label, exact: true }).click();
  const inside = async (st: Stage) => { await menu(st); await pick(st); await rest(st.page, 2200); };
  return [
    { name: `${name}-1-open`, frames: 18, ready: menu, move: pick, both: true },
    { name: `${name}-2-close`, frames: 16, ready: inside, move: back, both: true },
    // Back 160 ms in: the opening about half-way
    { name: `${name}-3-back-mid`, frames: 18, ready: menu, move: pick, at: async (st: Stage, i: number) => { if (i === 4) await back(st); } },
  ];
});
// the top bar's menu (ui/StandaloneBar): a sheet, the Feed and a pane out of the dots' pill and back into it
for (const [name, key] of [PLACES[1], PLACES[2], PLACES[3]]) {
  const label = s(key);
  const menu = async ({ page }: Stage) => { await page.locator('.bar .more').click(); await page.getByRole('menuitem', { name: label, exact: true }).waitFor(); await rest(page, 900); };
  const pick = ({ page }: Stage) => page.getByRole('menuitem', { name: label, exact: true }).click();
  CLIPS.push(
    { name: `bar-${name}-1-open`, frames: 18, ready: menu, move: pick, bar: true },
    { name: `bar-${name}-2-close`, frames: 18, ready: async (st) => { await menu(st); await pick(st); await rest(st.page, 2200); }, move: back, bar: true },
  );
}

async function stage(open: (who: 'Ali', o: { platform: 'ios' | 'tdesktop' }) => Promise<Phone>, clip?: Clip): Promise<Stage> {
  const p = await settled(await open('Ali', { platform: clip?.bar ? 'tdesktop' : 'ios' }));
  p.allow(/\/api\/map\/rooms 404$/);
  p.allow(/status of 404 \(Not Found\)$/);
  await rest(p.page, 2600); // the launch's own work, the chunks fetched in its idle moments
  const st = { p, page: p.page };
  await clip?.ready(st);
  return st;
}

/** the frames side by side, nine a row, for one look */
async function strip(browser: Browser, dir: string, name: string, n: number) {
  const page = await browser.newPage({ viewport: { width: 9 * 252 + 4, height: 600 } });
  const img = (i: number) => `<img width="250" src="data:image/png;base64,${readFileSync(`${dir}/${name}/${String(i).padStart(2, '0')}.png`).toString('base64')}">`;
  await page.setContent(`<body style="margin:0;background:#777;display:flex;flex-wrap:wrap;gap:2px;padding:2px">${Array.from({ length: n }, (_, i) => img(i)).join('')}</body>`);
  await page.screenshot({ path: `${dir}/${name}.png`, fullPage: true });
  await page.close();
}

async function film(st: Stage, clip: Clip, dir: string, browser: Browser, frames = clip.frames) {
  const step = await held(st.page);
  await clip.move(st);
  for (let i = 0; i < frames; i++) {
    await clip.at?.(st, i);
    await st.page.screenshot({ path: `${dir}/${clip.name}/${String(i).padStart(2, '0')}.png`, scale: 'css' });
    await step(40);
  }
  await strip(browser, dir, clip.name, frames);
}

const on = !!process.env.MENU_MOTION && !!process.env.PW_WS;

for (const clip of CLIPS) test(`film: ${clip.name}`, async ({ open, browser }, info) => {
  const name = info.project.name;
  test.skip(!on || !(name === 'chromium-375-dark' || (!clip.bar && (name === 'webkit-375-dark' || (name === 'webkit-375-light' && clip.both)))), 'films: WebKit in both themes, Chromium; the top bar in Chromium');
  test.setTimeout(240_000);
  await film(await stage(open, clip), clip, `${OUT}/${name}`, browser);
});

// reduced motion: the same moves the plain way; nothing may be left half-way, doubled or missing
for (const clip of CLIPS.filter((c) => c.both)) test(`film calm: ${clip.name}`, async ({ open, page, browser }, info) => {
  test.skip(!on || info.project.name !== 'webkit-375-dark', 'once, WebKit');
  test.setTimeout(240_000);
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await film(await stage(open, clip), clip, `${OUT}/calm`, browser, 8);
});

test('reel: all six opened and closed, in real time', async ({ open }, info) => {
  test.skip(!on || !/^chromium-375-/.test(info.project.name), 'a recording, Chromium');
  test.setTimeout(240_000);
  const st = await stage(open), { page } = st;
  await page.bringToFront();
  for (const [, key] of PLACES) {
    await (await mapItem(page, s(key))).click();
    await rest(page, 1800);
    await back(st);
    await rest(page, 1300);
  }
  const video = page.video();
  await page.close();
  mkdirSync(OUT, { recursive: true });
  await video?.saveAs(`${OUT}/reel-${info.project.metadata.theme as string}.webm`);
});

// real time, the CPU 4x slower: the frames made while it moves
for (const run of [1, 2, 3]) for (const clip of CLIPS.filter((c) => c.both)) test(`pace ${run}: ${clip.name}`, async ({ open }, info) => {
  test.skip(!on || info.project.name !== 'chromium-375-dark', 'Chromium alone can slow its CPU');
  test.setTimeout(240_000);
  const st = await stage(open, clip), page = st.page;
  await (await page.context().newCDPSession(page)).send('Emulation.setCPUThrottlingRate', { rate: 4 });
  await page.bringToFront();
  await rest(page, 500);
  const pace = { clip: clip.name, run, ...(await during(page, () => clip.move(st))) };
  console.log(`MENU ${JSON.stringify(pace)}`);
  mkdirSync(`${OUT}/pace`, { recursive: true });
  writeFileSync(`${OUT}/pace/${clip.name}-${run}.json`, JSON.stringify(pace));
});
