// The Forum's transitions as recordings, for a person to step through frame by frame (e2e/results/motion/<clip>.webm;
// CI's artifact `forum-motion`): the feed to a post and back, the plus to the writing window and its closing, the
// keyboard put away, the anonymous switch in the window and under a post. WebKit, as on an iPhone, with an iPhone's
// keyboard stood in for (e2e/kb.ts). One clip a test, one test at a time (its own CI part, one worker: a busy machine
// drops the recording's frames); a dot in the corner turns white in the frame the move is asked for, which is how a
// clip is cut. The recorder loses its last second or two: each clip stands still for three after its move.
// The recorder shows a busy machine's frames, not the phone's: it repeats one while the page works. So each move is
// also taken as a film (e2e/results/motion/film/<clip>/NN.png): the page's clock and every animation stand still and
// are stepped 40 ms at a time, one picture a step. Exact places for every frame; what it cannot show is real pace.
// Nothing is compared: what a transition must hold is checked in e2e/forum.spec.ts.
import { test, expect, settled, type Phone } from './fixtures';
import { iosKeyboard, kbDone } from './kb';
import ru from '../src/lib/i18n/ru';
import words from '../src/lib/i18n/forumb.ru';

const all = { ...ru, ...words };
const s = (k: keyof typeof all) => all[k] as string;

test.use({ viewport: { width: 375, height: 812 }, deviceScaleFactor: 2, reducedMotion: 'no-preference', video: { mode: 'on', size: { width: 375, height: 812 } } });

type Stage = { p: Phone; page: Phone['page']; thread: ReturnType<Phone['page']['getByRole']>; write: ReturnType<Phone['page']['getByRole']> };
const CLIPS: { name: string; ready: (st: Stage) => Promise<void>; move: (st: Stage) => Promise<void> }[] = [
  { name: 'a-feed-to-post', ready: async () => {}, move: ({ page }) => openPost(page) },
  { name: 'b-post-to-feed', ready: async ({ page, thread }) => { await openPost(page); await expect(thread.getByText('I can do the design, count me in')).toBeVisible(); }, move: ({ p }) => p.back.press() },
  { name: 'b2-post-to-feed-scrolled', ready: async ({ page, thread }) => {
    await page.locator('[data-post="1"]').evaluate((el) => el.closest('.scroll')!.scrollBy(0, 34));
    await openPost(page); await expect(thread.getByText('I can do the design, count me in')).toBeVisible();
  }, move: ({ p }) => p.back.press() },
  { name: 'c-plus-to-write', ready: async () => {}, move: ({ page }) => page.locator('[data-compose]').click() },
  { name: 'd-write-close', ready: ({ page, write }) => compose(page, write), move: ({ p }) => p.back.press() },
  { name: 'e-write-switch', ready: ({ page, write }) => compose(page, write), move: ({ write }) => write.getByRole('switch').click() },
  { name: 'f-write-keyboard-away', ready: ({ page, write }) => compose(page, write), move: ({ page }) => kbDone(page) },
  { name: 'g-answer-switch', ready: async ({ page, thread }) => { await openPost(page); await thread.getByRole('textbox').click(); await page.waitForTimeout(900); },
    move: ({ thread }) => thread.getByRole('switch').click() },
];
const openPost = (page: Phone['page']) => page.locator('[data-post="1"] .open').click({ position: { x: 200, y: 22 } });
async function compose(page: Phone['page'], write: Stage['write']) {
  await page.locator('[data-compose]').click();
  await write.getByRole('textbox', { name: s('fc.ph') }).pressSequentially('Table tennis after classes?', { delay: 20 });
}

for (const clip of CLIPS) test(`motion: ${clip.name}`, async ({ open, page }, info) => {
  test.skip(info.project.name !== 'webkit-375-dark' || !process.env.PW_WS, 'one recording each, WebKit from the Linux image');
  await iosKeyboard(page);
  await page.addInitScript(() => addEventListener('DOMContentLoaded', () => {
    const dot = document.createElement('i');
    dot.id = 'clip-dot'; dot.style.cssText = 'position:fixed;left:2px;top:2px;width:8px;height:8px;z-index:2147483647;background:#f0f;pointer-events:none';
    document.body.append(dot);
  }));
  const p = await settled(await open('Ali', { platform: 'ios' }));
  await page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: new RegExp(`^${s('tab.forum')}`) }).click();
  await expect(page.locator('[data-post="1"] article')).toContainText('hackathon');
  await page.locator('[data-post="1"] .open').scrollIntoViewIfNeeded(); // the tap itself must not scroll the feed
  const st: Stage = { p, page, thread: page.getByRole('dialog', { name: s('fct.title'), exact: true }), write: page.getByRole('dialog', { name: s('fc.new'), exact: true }) };
  await clip.ready(st);
  await page.waitForTimeout(1200); // at rest
  await page.evaluate(() => { document.getElementById('clip-dot')!.style.background = '#fff'; });
  await clip.move(st);
  await page.waitForTimeout(1800);
  await page.evaluate(() => { document.getElementById('clip-dot')!.style.background = '#0f0'; }); // the move is over
  await page.waitForTimeout(3000);
  const video = page.video();
  await page.close();
  await video?.saveAs(`e2e/results/motion/${clip.name}.webm`);
});

// ---- the same moves as films: every 40 ms of the page's own time, one picture ----
const STEP = 40, FRAMES = 26;
for (const clip of CLIPS) test(`film: ${clip.name}`, async ({ open, page }, info) => {
  test.skip(info.project.name !== 'webkit-375-dark' || !process.env.PW_WS, 'one film each, WebKit from the Linux image');
  await iosKeyboard(page);
  const p = await settled(await open('Ali', { platform: 'ios' }));
  await page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: new RegExp(`^${s('tab.forum')}`) }).click();
  await expect(page.locator('[data-post="1"] article')).toContainText('hackathon');
  await page.locator('[data-post="1"] .open').scrollIntoViewIfNeeded();
  const st: Stage = { p, page, thread: page.getByRole('dialog', { name: s('fct.title'), exact: true }), write: page.getByRole('dialog', { name: s('fc.new'), exact: true }) };
  await clip.ready(st);
  await page.waitForTimeout(1200); // at rest
  // from here every animation is held where it starts and moved by hand; timers and frames run on the stepped clock
  await page.evaluate(() => {
    const seen = new Map<Animation, number>();
    // endless ones (a skeleton's breath) run on; one WebKit won't hold is left alone
    const hold = (a: Animation) => {
      if (seen.has(a)) return;
      seen.set(a, -1);
      try { if (Number.isFinite(Number(a.effect?.getComputedTiming().endTime))) { a.pause(); a.currentTime = 0; seen.set(a, 0); } } catch { /* left to run */ }
    };
    const sweep = () => document.getAnimations().forEach(hold);
    const animate = Element.prototype.animate;
    Element.prototype.animate = function (...args: Parameters<Element['animate']>) { const a = animate.apply(this, args); hold(a); return a; };
    for (const e of ['transitionrun', 'animationstart']) document.addEventListener(e, sweep, true);
    (window as unknown as { __film: (ms: number) => void }).__film = (ms) => {
      sweep();
      for (const [a, t] of seen) {
        if (t < 0) continue;
        const end = Number(a.effect?.getComputedTiming().endTime ?? 0), next = t + ms;
        try { if (next >= end) { seen.set(a, -1); a.finish(); } else { a.currentTime = next; seen.set(a, next); } } catch { seen.set(a, -1); }
      }
    };
  });
  await page.clock.install();
  await page.clock.pauseAt(Date.now() + 2000);
  await clip.move(st);
  for (let i = 0; i < FRAMES; i++) {
    await page.screenshot({ path: `e2e/results/motion/film/${clip.name}/${String(i).padStart(2, '0')}.png`, scale: 'css' });
    await page.clock.runFor(STEP);
    await page.evaluate((ms) => (window as unknown as { __film: (ms: number) => void }).__film(ms), STEP);
  }
});
