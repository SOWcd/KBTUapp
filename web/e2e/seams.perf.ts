// The closings a student meets most, for a person to look at frame by frame: the assistant (empty and after a long
// conversation, the keyboard down and up, Back in the middle of its opening, from a card's row, reduced motion and
// power saving), a sheet onto the page and onto the sheet it came from (Back and a pull), the photo viewer (Back, a
// pull, after a swipe). With the sheets' config, the same probe on either revision (.github/workflows/seams.yml):
//   xvfb-run -a npx playwright test -c sheet-open.config.ts e2e/seams.perf.ts --project=android-375-dark
// Measured (the SEAM lines): the frames the page made while each closes against a 60 Hz screen's, the CPU 4x slower.
// REC=1: nothing measured; every animation and the page's clock are held and moved by hand, one picture at every
// 1/60 s of the move's own time (e2e/results/seams/<scene>-<profile>/NN.jpg, 00 at rest before it): the exact place of everything in each
// frame, in Chromium and in WebKit alike. What a film cannot show is real pace, and an iPhone's own keyboard.
import { mkdirSync } from 'node:fs';
import type { Locator, Page } from '@playwright/test';
import { test, expect, type Phone } from './fixtures';
import { iosKeyboard } from './kb';
import ru from '../src/lib/i18n/ru';

const REC = !!process.env.REC;
test.use({ qaArgs: ['--fake-ai'] });
const tr = (k: keyof typeof ru) => ru[k] as string;
const FRAME = 1000 / 60;
type Film = { __film: (ms: number) => void };
type Stage = { p: Phone; page: Page; kri: Locator; door: Locator; step: (frames: number) => Promise<void> };
type Scene = { name: string; frames: number; ready: (s: Stage) => Promise<void>; move: (s: Stage) => Promise<void>;
  light?: boolean; measure?: boolean; calm?: 'reduce' | 'lowfx'; gone: (s: Stage) => Locator };

// ---- the ways in
const openKri = async ({ page, kri, door, p }: Stage) => {
  // once unseen: the assistant's chunk is loaded before anything is measured or filmed, as on any open but the first
  await door.click(); await expect(kri).toBeVisible(); await page.waitForTimeout(900);
  await p.back.press(); await expect(kri).toHaveCount(0); await page.waitForTimeout(900);
  await door.click(); await expect(kri).toBeVisible(); await page.waitForTimeout(1200);
};
const talk = async (s: Stage) => {
  await openKri(s);
  const box = s.kri.getByPlaceholder(tr('as.ph')), send = s.kri.getByRole('button', { name: tr('cm.send'), exact: true });
  for (const [n, q] of ['Where is the library?', 'Compare the places to study', 'How do I add an event?'].entries()) {
    await box.fill(q); await send.click();
    await expect(s.kri.locator('.say[aria-busy=false]')).toHaveCount(n + 1, { timeout: 30_000 }); // written whole (one answered at once has no "Thought for N s")
    await expect(send).toBeVisible({ timeout: 30_000 });
  }
  await s.page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur()); // WebKit keeps the field's focus through a tap on Send: the keyboard down
  await s.page.waitForTimeout(1200);
};
const type = async ({ page, kri }: Stage) => { await kri.getByPlaceholder(tr('as.ph')).click(); await page.waitForTimeout(1200); }; // the keyboard up and standing
const event = async ({ page }: Stage) => {
  await page.getByRole('button', { name: 'Open Mic: stand-up and music', exact: true }).first().click();
  await expect(page.getByRole('dialog').filter({ hasText: 'Atrium' })).toBeVisible();
  await page.waitForTimeout(1500);
};
const club = async (s: Stage) => {
  await event(s);
  await s.page.getByRole('dialog').getByRole('button', { name: 'Open Mic Club', exact: true }).click();
  await expect(s.page.getByRole('dialog')).toHaveCount(2, { timeout: 20_000 }); // the club's chunk, first asked for here: over 5 s on a slow runner's WebKit
  await s.page.waitForTimeout(1500);
};
const photo = async ({ page }: Stage) => {
  await page.getByRole('button', { name: tr('gallery.title'), exact: true }).first().click();
  const home = page.getByRole('region', { name: tr('gallery.title'), exact: true }), one = new RegExp(`^${tr('fc.photo')} \\d+$`);
  await expect(home.getByRole('button', { name: one }).first()).toBeVisible();
  await home.locator('.shelf button').first().click();
  const album = page.getByRole('region', { name: 'Karaoke night', exact: true });
  await expect(album.getByRole('button', { name: one }).first()).toBeVisible();
  await page.waitForTimeout(900);
  await album.getByRole('button', { name: one }).nth(2).click();
  await expect(page.locator('.viewer .film')).toBeVisible();
  await page.waitForTimeout(1500); // the flight over, the big picture in
};
// ---- a finger: made in the page (WebKit has no CDP, and on a computer no Touch to construct): a plain event that
// carries the touches the sheet reads. The page's clock stands, so the finger has no speed of its own: the sheet takes
// it as the fastest fling
const pullSheet = (page: Page, by: number) => page.evaluate((by) => {
  const panel = [...document.querySelectorAll<HTMLElement>('.sheet')].pop()!, grip = panel.querySelector('.grip') ?? panel;
  const box = grip.getBoundingClientRect(), x = box.left + box.width / 2, y0 = box.top + box.height / 2;
  const send = (kind: string, y: number) => {
    const e = new Event(kind, { bubbles: true, cancelable: true });
    const t = [{ identifier: 1, target: grip, clientX: x, clientY: y }];
    Object.defineProperties(e, { touches: { value: kind === 'touchend' ? [] : t }, changedTouches: { value: t } });
    grip.dispatchEvent(e);
  };
  send('touchstart', y0);
  for (let i = 1; i <= 10; i++) send('touchmove', y0 + (by * i) / 10);
  send('touchend', y0 + by);
}, by);
const pullPhoto = (page: Page, by: number) => page.evaluate((by) => {
  const strip = document.querySelector<HTMLElement>('.viewer .strip')!, x = innerWidth / 2, y0 = innerHeight / 2;
  const send = (kind: string, y: number) => strip.dispatchEvent(new PointerEvent(kind, { bubbles: true, cancelable: true, pointerId: 7, pointerType: 'touch', isPrimary: true, clientX: x + (y - y0) / 8, clientY: y }));
  send('pointerdown', y0);
  for (let i = 1; i <= 10; i++) send('pointermove', y0 + (by * i) / 10);
  send('pointerup', y0 + by);
}, by);

const back = ({ p }: Stage) => p.back.press();
const noKri = ({ kri }: Stage) => kri;
const SCENES: Scene[] = [
  { name: 'kri-empty', frames: 50, ready: openKri, move: back, gone: noKri, light: true, measure: true },
  { name: 'kri-empty-kb', frames: 50, ready: async (s) => { await openKri(s); await type(s); }, move: back, gone: noKri },
  { name: 'kri-long', frames: 50, ready: talk, move: back, gone: noKri, light: true, measure: true },
  { name: 'kri-long-kb', frames: 50, ready: async (s) => { await talk(s); await type(s); }, move: back, gone: noKri },
  { name: 'kri-long-up', frames: 50, ready: async (s) => { await talk(s); await s.kri.locator('.body.scroll').evaluate((el) => el.scrollBy(0, -600)); await s.page.waitForTimeout(900); }, move: back, gone: noKri },
  // Back in the middle of the opening: the drop a third of the way out
  { name: 'kri-mid', frames: 40, ready: async (s) => { await openKri(s); await s.p.back.press(); await expect(s.kri).toHaveCount(0); await s.page.waitForTimeout(900); },
    move: async (s) => {
      await s.door.click();
      for (let i = 0; i < 40 && !(await s.page.locator('.kri-drop').count()); i++) { await s.step(1); await s.page.waitForTimeout(30); } // the sheet mounts on the page's (stepped) clock
      await s.step(8); await s.p.back.press();
    }, gone: noKri, light: true },
  { name: 'kri-card', frames: 50, ready: async (s) => {
    await event(s);
    const row = s.page.getByRole('dialog').filter({ hasText: 'Atrium' }).getByRole('button', { name: tr('as.askAi'), exact: true });
    await row.scrollIntoViewIfNeeded(); await s.page.waitForTimeout(600);
    await row.click(); await expect(s.kri).toBeVisible(); await s.page.waitForTimeout(1500);
  }, move: back, gone: noKri },
  { name: 'kri-reduce', frames: 20, calm: 'reduce', ready: openKri, move: back, gone: noKri },
  { name: 'kri-lowfx', frames: 20, calm: 'lowfx', ready: openKri, move: back, gone: noKri },
  { name: 'sheet-back', frames: 28, ready: event, move: back, gone: ({ page }) => page.getByRole('dialog'), light: true, measure: true },
  { name: 'sheet-pull', frames: 28, ready: event, move: ({ page }) => pullSheet(page, 180), gone: ({ page }) => page.getByRole('dialog') },
  { name: 'sheet-on-sheet', frames: 28, ready: club, move: back, gone: ({ page }) => page.getByRole('dialog').nth(1) },
  { name: 'sheet-reduce', frames: 16, calm: 'reduce', ready: event, move: back, gone: ({ page }) => page.getByRole('dialog') },
  { name: 'photo-back', frames: 34, ready: photo, move: back, gone: ({ page }) => page.locator('.viewer'), light: true, measure: true },
  { name: 'photo-pull', frames: 34, ready: photo, move: ({ page }) => pullPhoto(page, 170), gone: ({ page }) => page.locator('.viewer') },
  { name: 'photo-swiped', frames: 34, ready: async (s) => {
    await photo(s);
    await s.page.locator('.viewer .strip').evaluate((el) => el.scrollTo({ left: el.scrollLeft + el.clientWidth, behavior: 'instant' }));
    await s.page.waitForTimeout(1200);
  }, move: back, gone: ({ page }) => page.locator('.viewer') },
  { name: 'photo-reduce', frames: 16, calm: 'reduce', ready: photo, move: back, gone: ({ page }) => page.locator('.viewer') },
];

for (const scene of SCENES) test(`seam: ${scene.name}`, async ({ page, open, browserName }, info) => {
  const theme = info.project.metadata.theme as string, slow = !!info.project.metadata.cpu;
  test.skip(REC ? theme === 'light' && !scene.light : !scene.measure || !slow, REC ? 'filmed in the dark theme' : 'measured on the slow CPU: the plain closings');
  test.setTimeout(REC && browserName === 'webkit' ? 420_000 : 150_000); // WebKit on a runner takes ~2.5 s a picture of the assistant
  await page.addInitScript(() => localStorage.setItem('kb-lang', 'ru'));
  await iosKeyboard(page);
  if (scene.calm === 'reduce') await page.emulateMedia({ reducedMotion: 'reduce' });
  const p = await open('Ali');
  await page.bringToFront();
  if (scene.calm === 'lowfx') await page.evaluate(() => document.documentElement.classList.add('lowfx'));
  await expect(page.getByRole('button', { name: 'Board games night', exact: true }).first()).toBeVisible();
  await page.waitForTimeout(5000); // the launch's own work is outside the measure
  const step = async (frames: number) => {
    for (let i = 0; i < frames; i++) {
      await page.clock.runFor(FRAME);
      await page.evaluate((ms) => (window as unknown as Film).__film(ms), FRAME);
    }
  };
  const st: Stage = { p, page, step, kri: page.getByRole('dialog', { name: tr('as.title'), exact: true }), door: page.getByRole('button', { name: tr('as.askAi'), exact: true }).first() };
  await scene.ready(st);

  if (!REC) {
    // the gaps between frames while it closes; late: a frame that missed a 60 Hz screen's next refresh
    await page.evaluate(() => {
      const w = window as unknown as { __gaps: number[]; __stop?: boolean };
      w.__gaps = []; w.__stop = false;
      let last = performance.now();
      const frame = (now: number) => { w.__gaps.push(now - last); last = now; if (!w.__stop) requestAnimationFrame(frame); };
      requestAnimationFrame(frame);
    });
    await scene.move(st);
    await page.waitForTimeout(900);
    const gaps = await page.evaluate(() => { const w = window as unknown as { __gaps: number[]; __stop?: boolean }; w.__stop = true; return w.__gaps.slice(1); });
    await expect(scene.gone(st)).toHaveCount(0);
    console.log(`SEAM ${JSON.stringify({ scene: scene.name, profile: info.project.name, run: info.repeatEachIndex + 1, frames: gaps.length,
      late: gaps.filter((g) => g > 25).length, over33: gaps.filter((g) => g > 33.4).length, worstMs: Math.round(Math.max(0, ...gaps) * 10) / 10,
      lateAt: gaps.flatMap((g, i) => (g > 25 ? [i] : [])) })}`); // which frames: the press, the way, or the end
    return;
  }

  // from here every animation stands where it starts and is moved by hand; timers and frames run on the stepped clock.
  // Held by a rate of 0, never paused: the app asks whether an opening is still running (Back in its middle)
  await page.evaluate(() => {
    const seen = new Map<Animation, { t: number; dir: 1 | -1 }>(), off = new WeakSet<Animation>();
    const hold = (a: Animation) => {
      if (seen.has(a) || off.has(a)) return;
      if (a.playState === 'finished') { off.add(a); return; } // one that holds its end stays there
      // endless ones (a skeleton's breath) run on; one the engine won't hold is left alone
      try { if (Number.isFinite(Number(a.effect?.getComputedTiming().endTime))) { a.playbackRate = 0; a.currentTime = 0; seen.set(a, { t: 0, dir: 1 }); return; } } catch { /* left to run */ }
      off.add(a);
    };
    const sweep = () => document.getAnimations().forEach(hold);
    const animate = Element.prototype.animate;
    Element.prototype.animate = function (...args: Parameters<Element['animate']>) { const a = animate.apply(this, args); hold(a); return a; };
    const reverse = Animation.prototype.reverse;
    Animation.prototype.reverse = function () { const s = seen.get(this); if (s) s.dir = s.dir === 1 ? -1 : 1; else reverse.call(this); };
    for (const e of ['transitionrun', 'animationstart']) document.addEventListener(e, sweep, true);
    (window as unknown as Film).__film = (ms) => {
      sweep();
      for (const [a, s] of [...seen]) {
        if (a.playState === 'idle') { seen.delete(a); off.add(a); continue; } // cancelled
        const end = Number(a.effect?.getComputedTiming().endTime ?? 0), next = s.t + s.dir * ms;
        try {
          if (s.dir > 0 ? next >= end : next <= 0) { seen.delete(a); off.add(a); a.playbackRate = s.dir; a.finish(); }
          else { a.currentTime = next; s.t = next; }
        } catch { seen.delete(a); off.add(a); }
      }
    };
  });
  await page.clock.install();
  await page.clock.pauseAt(Date.now() + 2000);
  const dir = `e2e/results/seams/${scene.name}-${info.project.name}`;
  mkdirSync(dir, { recursive: true });
  const shot = (i: number) => page.screenshot({ path: `${dir}/${String(i).padStart(2, '0')}.jpg`, type: 'jpeg', quality: 88, scale: 'css' });
  await shot(0); // at rest, before the move: what the first frame is compared with
  await scene.move(st);
  for (let i = 1; i <= scene.frames; i++) {
    await page.waitForTimeout(40); // what a finished step starts is on the page (real time: the page's own clock stands)
    await shot(i);
    await step(1);
  }
  await expect(scene.gone(st)).toHaveCount(0); // the move ended inside the film
});
