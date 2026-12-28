// The assistant's welcome and its figure, for a person to look at (the workflow assistant-motion: the code before
// beside the branch's; nothing is compared): the opening out of its button, the figure at rest, the first question
// leaving the welcome, Back.
//  - film: every 40 ms of the page's own time one picture (e2e/film.ts), e2e/results/motion/assistant/<project>/<clip>/NN.png;
//    WebKit in both themes. `calm`: the welcome under reduced motion, one picture.
//  - pace: Chromium, the CPU 4x slower, in real time: the frames the page made against a 60 Hz screen's and the work
//    of its own frame callbacks (the figure's drawing), ms a frame (a KRI line in the log, and assistant/pace.txt).
// One worker: a busy machine drops frames. Only where ASSISTANT_MOTION is set (its own workflow).
import { test, expect, settled, type Phone } from './fixtures';
import { held } from './film';
import { during } from './frames';
import ru from '../src/lib/i18n/ru';

const s = (k: keyof typeof ru) => ru[k] as string;
const OUT = 'e2e/results/motion/assistant';
const on = !!process.env.ASSISTANT_MOTION && !!process.env.PW_WS;

test.use({ qaArgs: ['--fake-ai'], viewport: { width: 375, height: 812 }, deviceScaleFactor: 2, reducedMotion: 'no-preference' });

type Clip = { name: string; frames: number; ms?: number; ready?: (p: Phone) => Promise<void>; move: (p: Phone) => Promise<unknown> };
const sheet = (p: Phone) => p.page.getByRole('dialog', { name: s('as.title'), exact: true });
const tap = (p: Phone) => p.page.getByRole('button', { name: s('as.askAi'), exact: true }).click();
const inside = async (p: Phone) => { await tap(p); await expect(sheet(p).locator('.sculpture canvas')).toBeVisible(); await p.page.waitForTimeout(1200); };
const written = async (p: Phone) => { await inside(p); await sheet(p).getByPlaceholder(s('as.ph')).fill('When is the library open?'); await p.page.waitForTimeout(600); };
const CLIPS: Clip[] = [
  { name: 'a-open', frames: 18, move: tap },
  { name: 'b-idle', frames: 12, ms: 2000, ready: inside, move: async () => {} },
  { name: 'c-typing', frames: 0, ms: 2000, ready: written, move: async () => {} },
  { name: 'd-first-question', frames: 18, ready: written, move: (p) => sheet(p).getByRole('button', { name: s('cm.send'), exact: true }).click() },
  { name: 'e-close', frames: 16, ready: inside, move: (p) => p.back.press() },
];

for (const clip of CLIPS.filter((c) => c.frames)) test(`film: ${clip.name}`, async ({ open }, info) => {
  test.skip(!on || !/^webkit-375-(dark|light)$/.test(info.project.name), 'films: WebKit in both themes');
  test.setTimeout(240_000);
  const p = await settled(await open('Ali'));
  await clip.ready?.(p);
  const step = await held(p.page);
  await clip.move(p);
  for (let i = 0; i < clip.frames; i++) {
    await p.page.screenshot({ path: `${OUT}/${info.project.name}/${clip.name}/${String(i).padStart(2, '0')}.png`, scale: 'css' });
    await step(clip.name === 'b-idle' ? 240 : 40);
  }
});

test('film calm: the welcome', async ({ open, page }, info) => {
  test.skip(!on || !/^webkit-375-(dark|light)$/.test(info.project.name), 'WebKit in both themes');
  await page.emulateMedia({ reducedMotion: 'reduce' });
  const p = await settled(await open('Ali'));
  await inside(p);
  await p.page.screenshot({ path: `${OUT}/${info.project.name}/calm.png`, scale: 'css' });
});

// real time, the CPU 4x slower: the frames made, and what the page's own frame callbacks cost
for (const run of [1, 2, 3]) for (const clip of CLIPS) test(`pace ${run}: ${clip.name}`, async ({ open, page }, info) => {
  test.skip(!on || info.project.name !== 'chromium-375-dark', 'Chromium alone can slow its CPU');
  test.setTimeout(240_000);
  await page.addInitScript(() => {
    const w = window as unknown as { __work: number[] }, raf = window.requestAnimationFrame.bind(window);
    w.__work = [];
    window.requestAnimationFrame = (f) => raf((now) => { const a = performance.now(); f(now); w.__work.push(performance.now() - a); });
  });
  const p = await settled(await open('Ali'));
  await (await page.context().newCDPSession(page)).send('Emulation.setCPUThrottlingRate', { rate: 4 });
  await page.bringToFront();
  await clip.ready?.(p);
  await page.evaluate(() => { (window as unknown as { __work: number[] }).__work.length = 0; });
  const gaps = await during(page, () => clip.move(p), clip.ms ?? 700);
  const work = (await page.evaluate(() => (window as unknown as { __work: number[] }).__work)).filter((ms) => ms > 0.05).sort((a, b) => a - b); // the callbacks that drew (their script; the painting itself shows in the gaps)
  const at = (q: number) => Math.round((work[Math.min(work.length - 1, Math.floor(q * work.length))] ?? 0) * 100) / 100;
  console.log(`KRI ${JSON.stringify({ clip: clip.name, run, ...gaps, draws: work.length, drawMs: at(0.5), drawP95: at(0.95), drawMax: at(1) })}`);
});
