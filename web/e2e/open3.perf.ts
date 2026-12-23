// The assistant's opening and Back, today's and the look ?open=3 (ui/open3.ts), on the built app with the sheets'
// config: xvfb-run -a npx playwright test -c sheet-open.config.ts open3 --repeat-each=1
// Each look: a video of the real thing, the main thread's frames from the tap until the motion is over (how many, the
// longest gap), then the motion stopped at moments of its way for a picture each. The new look also: Back mid-opening,
// and reduced motion.
import type { Page } from '@playwright/test';
import { test, expect } from './fixtures';
import ru from '../src/lib/i18n/ru';

test.use({ qaArgs: ['--demo'], video: { mode: 'on', size: { width: 375, height: 812 } } });
const tr = (k: keyof typeof ru) => ru[k] as string;
type Frames = { firstFrameMs: number; overMs: number; frames: number; expectedFrames: number; worstGapMs: number };

/** frames from now until `over` (the dialog there and no script animation left; `gone`: no dialog left) */
const probe = (page: Page, gone: boolean) => page.evaluate((gone) => {
  const w = window as unknown as { probe: Promise<unknown> };
  w.probe = new Promise((resolve) => {
    const t0 = performance.now();
    let last = t0, first = 0, frames = 0, worst = 0, moved = false;
    const frame = (now: number) => {
      frames++; worst = Math.max(worst, now - last); last = now;
      if (!first) first = now - t0;
      const dialog = document.querySelector('.sheet.full');
      const moving = document.getAnimations().some((a) => !(a instanceof CSSAnimation) && !(a instanceof CSSTransition) && a.playState === 'running');
      moved ||= moving;
      const over = gone ? !dialog : !!dialog && moved && !moving;
      if (over || now - t0 > 3000) resolve({ firstFrameMs: first, overMs: now - t0, frames, expectedFrames: Math.round((now - t0) / (1000 / 60)), worstGapMs: worst });
      else requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
  });
}, gone);
const probed = async (page: Page) => Object.fromEntries(Object.entries(await page.evaluate(() => (window as unknown as { probe: Promise<Frames> }).probe)).map(([k, v]) => [k, Math.round(v)]));

for (const look of ['today', 'open3'] as const) test(`the assistant opens and closes: ${look}`, async ({ page, open }, info) => {
  await page.addInitScript(() => localStorage.setItem('kb-lang', 'ru'));
  const phone = await open('Ali', look === 'open3' ? { path: '/?open=3' } : {});
  await page.bringToFront();
  await expect(page.getByRole('button', { name: 'Board games night', exact: true }).first()).toBeVisible();
  await page.getByRole('navigation', { name: tr('nav.label') }).getByRole('button', { name: tr('tab.forum') }).click();
  await page.waitForTimeout(4000); // the launch's idle work and greeting are over
  const button = page.getByRole('button', { name: tr('as.askAi'), exact: true });
  const sheet = page.getByRole('dialog', { name: tr('as.title'), exact: true });
  const back = async () => { await phone.back.press(); await expect(sheet).toHaveCount(0); };

  // once unmeasured: the chunk and the fonts are in, as on any opening after a phone's first
  await button.click();
  await expect(sheet).toBeVisible();
  await page.waitForTimeout(1200);
  await back();
  await page.waitForTimeout(800);

  await probe(page, false);
  await button.click();
  const opening = await probed(page);
  await page.waitForTimeout(1000);
  await probe(page, true);
  await phone.back.press();
  const closing = await probed(page);
  await expect(sheet).toHaveCount(0);
  console.log(`OPEN3 ${JSON.stringify({ look, profile: info.project.name, opening, closing })}`);
  await page.waitForTimeout(800);

  if (look === 'open3') {
    // Back mid-opening: the screen goes, nothing of the look is left behind
    await button.click();
    await page.waitForTimeout(120);
    await back();
    await expect(page.locator('.o3-drop')).toHaveCount(0);
    await expect(button).toBeVisible();
    await page.waitForTimeout(600);
    // reduced motion: it opens and closes (on a short fade)
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await button.click();
    await expect(sheet).toBeVisible();
    await back();
    await page.emulateMedia({ reducedMotion: 'no-preference' });
    await page.waitForTimeout(400);
  }

  // the motion stopped at moments of its way
  await page.evaluate(() => {
    const animate = Element.prototype.animate;
    Element.prototype.animate = function (frames, options) {
      const a = animate.call(this, frames, options);
      a.pause();
      return a;
    };
  });
  const at = (ms: number | null) => page.evaluate((ms) => {
    for (const a of document.getAnimations()) {
      if (a instanceof CSSAnimation || a instanceof CSSTransition) continue;
      if (ms == null) a.finish(); else a.currentTime = ms;
    }
  }, ms);
  const strip = async (phase: string, moments: number[]) => {
    for (const ms of moments) {
      await at(ms);
      await page.screenshot({ path: `e2e/results/open3/${info.project.name}-${look}-${phase}-${String(ms).padStart(3, '0')}.png` });
    }
    await at(null);
  };
  await button.click();
  await expect(sheet).toBeAttached();
  await strip('open', [0, 40, 80, 130, 190, 260, 340]);
  await page.waitForTimeout(300);
  await page.screenshot({ path: `e2e/results/open3/${info.project.name}-${look}-open-rest.png` });
  await phone.back.press();
  await page.waitForTimeout(100);
  await strip('shut', [0, 60, 120, 180, 240, 300]);
  await expect(sheet).toHaveCount(0);
});
