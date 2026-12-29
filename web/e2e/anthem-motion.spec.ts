// The anthem's sheet for a person to look at (the workflow anthem-motion: the code before beside the branch's; nothing
// is compared). As in Telegram on an iPhone.
//  - film: the opening out of the app's menu, every 40 ms of the page's own time one picture (e2e/film.ts),
//    e2e/results/motion/anthem/<project>/<kind>/NN.png, and the same side by side: whole.png, and ring.png (the top of
//    each, where the ring comes). `open`: WebKit and Chromium, both themes; `calm` (reduced motion), `lowfx` (power
//    saving) and `flat` (no WebGL): Chromium.
//  - film: language: 40 ms steps around the English verse giving way to the Kazakh chorus, both Chromium themes.
//    language/times.json names the song second of each frame; the language switches 300 ms ahead of the first word.
//  - reel: Chromium in real time, the song's whole length (a stand-in clock, e2e/anthem.ts): the opening, ten seconds
//    before the play, a verse, a chorus, the tail to its last second with the award won, then the tail again with the
//    award owned. One recording (reel-<theme>.webm), a picture at each moment (reel-<theme>/NN-<moment>.png) and when
//    each was taken, in seconds of the recording (reel-<theme>/times.json).
//  - small: 320 px, both themes, pictures alone: before the play, a verse, the tail.
//  - pace: Chromium, the CPU 4x slower, in real time: the frames the page made in the opening's first 700 ms against a
//    60 Hz screen's (an ANTHEM line in the log).
// One worker: a busy machine drops frames. Only where ANTHEM_MOTION is set (its own workflow).
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import type { Browser, Page } from '@playwright/test';
import { test, settled, mapItem, type Phone, type Who, type OpenOpts } from './fixtures';
import { held } from './film';
import { during } from './frames';
import { song } from './anthem';
import { ANTHEM } from '../src/lib/i18n/anthem';
import ru from '../src/lib/i18n/ru';

const OUT = 'e2e/results/motion/anthem', TITLE = ru['anthem.title'] as string, LENGTH = 211.487;
const on = !!process.env.ANTHEM_MOTION && !!process.env.PW_WS;
const pad = (i: number) => String(i).padStart(2, '0');

test.use({ deviceScaleFactor: 2, reducedMotion: 'no-preference', video: { mode: 'on', size: { width: 375, height: 812 } } });

/** the app settled, its menu open: the anthem's tile, to tap */
async function menu(open: (who: Who, o?: OpenOpts) => Promise<Phone>, page: Page) {
  await page.bringToFront();
  await song(page);
  const p = await settled(await open('Ali', { platform: 'ios' }));
  p.allow(/\/api\/map\/rooms 404$/);
  p.allow(/status of 404 \(Not Found\)$/);
  await page.waitForTimeout(2600); // the launch's own work, the chunks fetched in its idle moments
  const tile = await mapItem(page, TITLE);
  await tile.waitFor();
  await page.waitForTimeout(700);
  return { p, tile };
}

/** the frames side by side, nine a row; top: only so many px of each from its top */
async function strip(browser: Browser, dir: string, n: number, name: string, top?: number) {
  const page = await browser.newPage({ viewport: { width: 9 * 252 + 4, height: 600 } });
  const img = (i: number) => `<img width="250" ${top ? `height="${top}" style="object-fit:cover;object-position:top"` : ''} src="data:image/png;base64,${readFileSync(`${dir}/${pad(i)}.png`).toString('base64')}">`;
  await page.setContent(`<body style="margin:0;background:#777;display:flex;flex-wrap:wrap;gap:2px;padding:2px">${Array.from({ length: n }, (_, i) => img(i)).join('')}</body>`);
  await page.screenshot({ path: `${dir}/${name}.png`, fullPage: true });
  await page.close();
}

for (const [kind, frames] of [['open', 36], ['calm', 12], ['lowfx', 12], ['flat', 30]] as const) test(`film: ${kind}`, async ({ open, page, browser }, info) => {
  const name = info.project.name;
  test.skip(!on || !(kind === 'open' ? /^(webkit|chromium)-375-/ : /^chromium-375-/).test(name), 'the opening: WebKit and Chromium; the quiet ones: Chromium, both themes');
  test.setTimeout(300_000);
  if (kind === 'calm') await page.emulateMedia({ reducedMotion: 'reduce' });
  if (kind === 'lowfx') await page.addInitScript(() => localStorage.setItem('kb-power', '{"mode":"on"}'));
  if (kind === 'flat') await page.addInitScript(() => {
    const get = HTMLCanvasElement.prototype.getContext as (this: HTMLCanvasElement, ...a: unknown[]) => unknown;
    (HTMLCanvasElement.prototype as { getContext: unknown }).getContext = function (this: HTMLCanvasElement, ...a: unknown[]) { return a[0] === 'webgl' ? null : get.apply(this, a); };
  });
  const { tile } = await menu(open, page), dir = `${OUT}/${name}/${kind}`;
  const step = await held(page);
  await tile.click();
  for (let i = 0; i < frames; i++) {
    await page.screenshot({ path: `${dir}/${pad(i)}.png`, scale: 'css' });
    await step(40);
  }
  await strip(browser, dir, frames, 'whole');
  await strip(browser, dir, frames, 'ring', 215);
});

test('film: language', async ({ open, page, browser }, info) => {
  test.skip(!on || !/^chromium-375-/.test(info.project.name), 'the language transition, both themes');
  test.setTimeout(300_000);
  const { tile } = await menu(open, page), dir = `${OUT}/${info.project.name}/language`;
  const step = await held(page);
  await tile.click();
  await step(1200);
  const sheet = page.getByRole('dialog', { name: TITLE });
  await sheet.locator('.play').dispatchEvent('click'); // the held clock cannot advance actionability's two frames
  const chorus = ANTHEM.filter((x) => x.kind === 'chorus')[1].lines[0].t!;
  const boundary = chorus - 0.3, start = boundary - 1;
  const track = (await sheet.locator('.track').boundingBox())!;
  // Seek a second before the recorded interval, then let the ring, chip and lyrics settle on their own clock.
  await page.mouse.click(track.x + track.width * (start - 1) / LENGTH, track.y + track.height / 2);
  await step(1000);
  const times: Record<string, number> = {};
  for (let i = 0; i < 76; i++) {
    times[pad(i)] = Math.round((start + i * 0.04) * 1000) / 1000;
    await page.screenshot({ path: `${dir}/${pad(i)}.png`, scale: 'css' });
    await step(40);
  }
  writeFileSync(`${dir}/times.json`, JSON.stringify(times, null, 1));
  await strip(browser, dir, 76, 'whole');
});

test('reel: the opening, the wait, a verse, a chorus, the award won, then owned', async ({ open, page }, info) => {
  test.skip(!on || !/^chromium-375-/.test(info.project.name), 'a recording, Chromium');
  test.setTimeout(900_000);
  const began = Date.now(), theme = info.project.metadata.theme as string, dir = `${OUT}/reel-${theme}`, times: Record<string, number> = {};
  let n = 0;
  const mark = async (name: string) => { times[name] = Math.round((Date.now() - began) / 100) / 10; await page.screenshot({ path: `${dir}/${pad(n++)}-${name}.png`, scale: 'css' }); };
  const after = async (ms: number, name: string) => { await page.waitForTimeout(ms); await mark(name); };
  const { p, tile } = await menu(open, page);
  await page.bringToFront();
  const sheet = page.getByRole('dialog', { name: TITLE }), play = sheet.locator('.play');
  await mark('menu');
  await tile.click();
  await after(150, 'open-150ms'); await after(200, 'open-350ms'); await after(250, 'open-600ms'); await after(400, 'open-1s');
  await after(4000, 'wait-5s'); await after(5000, 'wait-10s');
  await play.click();
  let from = Date.now(), at = 0; // the song: when it was at `at` seconds
  const until = async (s: number, name: string) => { await page.waitForTimeout(Math.max(0, (s - at) * 1000 - (Date.now() - from))); await mark(name); };
  const chorus = ANTHEM.find((x) => x.kind === 'chorus')!.lines[0].t!;
  await until(0.3, 'play'); await until(12, 'verse'); await until(16, 'verse-2');
  await until(chorus + 5, 'chorus'); await until(chorus + 9, 'chorus-2');
  const language = ANTHEM.filter((x) => x.kind === 'chorus')[1].lines[0].t! - 0.3;
  await until(language - 1, 'language-before'); await until(language, 'language-change'); await until(language + 1, 'language-after');
  for (let s = 194; s < LENGTH; s += 2) await until(s, `tail-${s}s`);
  await until(LENGTH - 0.4, 'tail-last');
  await after(900, 'won'); await after(1500, 'won-2s'); await after(2500, 'won-4s');
  // the award's own moment, over the sheet: Back until the sheet's play can be pressed again
  for (let i = 0; i < 3 && !(await play.click({ trial: true, timeout: 1500 }).then(() => true, () => false)); i++) { await p.back.press(); await page.waitForTimeout(900); }
  await after(1500, 'won-after');
  // again, the award mine now: from just before the last line
  await play.click();
  await page.waitForTimeout(1200);
  const bar = (await sheet.locator('.seek').boundingBox())!;
  await page.mouse.click(bar.x + bar.width * 0.915, bar.y + 14);
  from = Date.now(); at = 0.915 * LENGTH;
  for (let s = 196; s < LENGTH; s += 2) await until(s, `owned-${s}s`);
  await until(LENGTH - 0.4, 'owned-last'); await after(2000, 'owned-end');
  writeFileSync(`${dir}/times.json`, JSON.stringify(times, null, 1));
  const video = page.video();
  await page.close();
  await video?.saveAs(`${OUT}/reel-${theme}.webm`);
});

test('small: before the play, a verse, the tail', async ({ open, page }, info) => {
  test.skip(!on || !/^chromium-320-/.test(info.project.name), '320 px, both themes');
  test.setTimeout(240_000);
  const { tile } = await menu(open, page), dir = `${OUT}/small-${info.project.metadata.theme}`;
  mkdirSync(dir, { recursive: true });
  const sheet = page.getByRole('dialog', { name: TITLE });
  await tile.click();
  await page.waitForTimeout(3000);
  await page.screenshot({ path: `${dir}/0-wait.png`, scale: 'css' });
  await sheet.locator('.ln').nth(2).click();
  await page.waitForTimeout(2500);
  await page.screenshot({ path: `${dir}/1-verse.png`, scale: 'css' });
  const bar = (await sheet.locator('.seek').boundingBox())!;
  await page.mouse.click(bar.x + bar.width * 0.97, bar.y + 14);
  await page.waitForTimeout(4000);
  await page.screenshot({ path: `${dir}/2-tail.png`, scale: 'css' });
});

// real time, the CPU 4x slower: the frames made while it opens
for (const run of [1, 2, 3]) test(`pace ${run}: the opening`, async ({ open, page }, info) => {
  test.skip(!on || info.project.name !== 'chromium-375-dark', 'Chromium alone can slow its CPU');
  test.setTimeout(240_000);
  const { tile } = await menu(open, page);
  await (await page.context().newCDPSession(page)).send('Emulation.setCPUThrottlingRate', { rate: 4 });
  await page.bringToFront();
  await page.waitForTimeout(500);
  console.log(`ANTHEM ${JSON.stringify({ run, ...(await during(page, () => tile.click())) })}`);
});
