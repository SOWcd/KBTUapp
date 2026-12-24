// The assistant's opening and Back out of its round button: today's (ui/drop.ts) and the look behind ?open=a
// (ui/dropA.ts), the same probe on both, with the sheets' config:
//   xvfb-run -a npx playwright test -c sheet-open.config.ts e2e/open.perf.ts --project=android-375-dark
// Measured (the OPEN lines): the frames the page made while it opens and while it closes against a 60 Hz screen's, the
// CPU 4x slower. REC=1: nothing measured; the motion is held and moved by hand, one picture at every 1/60 s of its own
// clock (so a film of them is what a phone that keeps up shows, in Chromium and in WebKit alike), into
// e2e/results/open/<look>-<profile>/film and ten of them into .../strip; the workflow makes the films.
import { copyFileSync, mkdirSync } from 'node:fs';
import { test, expect } from './fixtures';
import ru from '../src/lib/i18n/ru';

const REC = !!process.env.REC;
test.use({ qaArgs: ['--demo'] });
const tr = (k: keyof typeof ru) => ru[k] as string;
const FRAME = 1000 / 60;
const OPENING = 44, CLOSING = 66, REST = 36; // pictures of the opening and of Back, and how many the film rests after each
const STRIP: ['open' | 'back', number][] = [['open', 0], ['open', 3], ['open', 7], ['open', 13], ['open', 24], ['back', 4], ['back', 9], ['back', 14], ['back', 20], ['back', 30]];
type Held = { __now: number; __to: (ms: number) => void };

for (const look of ['today', 'a'] as const) test(`open: the assistant, look ${look}`, async ({ page, open }, info) => {
  test.setTimeout(600_000);
  await page.addInitScript(() => localStorage.setItem('kb-lang', 'ru'));
  const phone = await open('Ali', look === 'a' ? { path: '/?open=a' } : {});
  await page.bringToFront();
  const button = page.getByRole('button', { name: tr('as.askAi'), exact: true });
  const sheet = page.getByRole('dialog', { name: tr('as.title'), exact: true });
  const drop = page.locator(look === 'a' ? '.kra' : '.kri-drop').first();
  await expect(page.getByRole('button', { name: 'Board games night', exact: true }).first()).toBeVisible();
  await expect(button).toBeVisible();
  await page.waitForTimeout(5000); // the launch's own work is outside the measure
  // once unseen: the assistant's chunk is loaded before anything is measured or filmed, as on any open but the first
  await button.click(); await expect(sheet).toBeVisible(); await page.waitForTimeout(1500);
  await phone.back.press(); await expect(sheet).toHaveCount(0); await page.waitForTimeout(1500);

  if (!REC) {
    // the gaps between frames for `ms` after `act`; late: a frame that missed a 60 Hz screen's next refresh
    const during = async (act: () => Promise<void>, ms: number) => {
      await page.evaluate(() => {
        const w = window as unknown as { __gaps: number[]; __stop?: boolean };
        w.__gaps = []; w.__stop = false;
        let last = performance.now();
        const frame = (now: number) => { w.__gaps.push(now - last); last = now; if (!w.__stop) requestAnimationFrame(frame); };
        requestAnimationFrame(frame);
      });
      await act();
      await page.waitForTimeout(ms);
      const gaps = await page.evaluate(() => { const w = window as unknown as { __gaps: number[]; __stop?: boolean }; w.__stop = true; return w.__gaps.slice(1); });
      return { frames: gaps.length, late: gaps.filter((g) => g > 25).length, over33: gaps.filter((g) => g > 33.4).length, worstMs: Math.round(Math.max(0, ...gaps) * 10) / 10 };
    };
    const opening = await during(() => button.click(), 900);
    await expect(sheet).toBeVisible();
    await page.waitForTimeout(600);
    const closing = await during(() => phone.back.press(), 1200);
    await expect(sheet).toHaveCount(0);
    console.log(`OPEN ${JSON.stringify({ look, profile: info.project.name, run: info.repeatEachIndex + 1, opening, closing })}`);
    return;
  }

  // the motion's clock in our hands: script-made animations are born held, and they, the page's frame clock (the
  // particle sphere reads it) and performance.now move only when `__to` says so
  await page.evaluate(() => {
    const w = window as unknown as Held;
    const born = new Map<Animation, number>(), t0 = performance.now();
    w.__now = 0;
    Animation.prototype.play = () => {}; // the opening's clock is held too: the page under the sheet stays drawn
    const later = window.setTimeout;
    window.setTimeout = ((f: () => void, ms?: number) => ((ms ?? 0) >= 1000 ? 0 : later(f, ms))) as typeof window.setTimeout; // no sweep of a held Back (lib/state/ui.svelte.ts)
    const animate = Element.prototype.animate;
    Element.prototype.animate = function (f, o) { const a = animate.call(this, f, o); a.pause(); born.set(a, w.__now); return a; };
    performance.now = () => t0 + w.__now;
    const frame = window.requestAnimationFrame.bind(window);
    window.requestAnimationFrame = (f) => frame(() => f(t0 + w.__now));
    w.__to = (ms) => {
      w.__now = ms;
      for (const [a, at] of born) {
        if (a.playState === 'idle') { born.delete(a); continue; } // cancelled
        const end = a.effect!.getComputedTiming().endTime as number;
        if (ms - at >= end) { born.delete(a); a.finish(); } else a.currentTime = ms - at;
      }
    };
  });
  const to = (ms: number) => page.evaluate((ms) => (window as unknown as Held).__to(ms), ms);
  const dir = `e2e/results/open/${look}-${info.project.name}`;
  mkdirSync(`${dir}/film`, { recursive: true }); mkdirSync(`${dir}/strip`, { recursive: true });
  let n = 0;
  const file = () => `${dir}/film/${String(n++).padStart(4, '0')}.jpg`;
  const film = async (phase: 'open' | 'back', from: number, count: number) => {
    let last = '';
    for (let f = 0; f < count; f++) {
      await to(from + f * FRAME);
      await page.waitForTimeout(40); // what a finished step starts is on the page (no frame is awaited: WebKit under xvfb makes two a second)
      await page.screenshot({ path: (last = file()), type: 'jpeg', quality: 92 });
      STRIP.forEach(([p, at], i) => { if (p === phase && at === f) copyFileSync(last, `${dir}/strip/${String(i).padStart(2, '0')}.jpg`); });
    }
    for (let f = 0; f < REST; f++) copyFileSync(last, file());
  };
  await button.click(); await expect(drop).toBeAttached();
  await film('open', 0, OPENING);
  await expect(sheet).toBeVisible();
  await to(2000);
  await phone.back.press(); await expect(drop).toBeAttached();
  await film('back', 2000, CLOSING);
  await to(6000);
  await expect(sheet).toHaveCount(0);
});
