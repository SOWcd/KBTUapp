// No desktop browser reproduces SpringBoard. Exercise the real web entrance and splash with an iPhone UA,
// standalone APIs, stale launch innerHeight, and explicit safe-area fixtures. Never disable animations here.
import type { Page } from '@playwright/test';
import { test, expect } from './fixtures';

test.use({ qaArgs: ['--demo'] });
const DEMO = 'qa-demo-code-for-a-plain-browser-0123456789';
const SHIFT = 'lay.web_ios_standalone.x.shift.';
type Frame = { fading: boolean; root: number[]; surface: number[]; ground: number[] | null; bar: number | null;
  bottomCovered: boolean; scrollY: number; heightSettled: boolean };
type Recording = { frames: Frame[]; done: boolean; faultInjected: boolean };

async function prepare(page: Page, theme: string, safe: number,
  { fault = false, entrance = false, shortBy = 59 }: { fault?: boolean; entrance?: boolean; shortBy?: number } = {}) {
  await page.addInitScript(({ theme, safe, fault, entrance, shortBy }) => {
    Object.defineProperty(navigator, 'standalone', { value: true });
    const media = window.matchMedia.bind(window);
    window.matchMedia = (query) => {
      const result = media(query);
      if (query === '(display-mode: standalone)') Object.defineProperty(result, 'matches', { value: true });
      return result;
    };
    // Keep the browser's viewport independent of the stale JS report, including the reported 140 px gap.
    // This fixture cannot emulate SpringBoard giving WebKit itself a window shorter than the physical screen.
    const height = innerHeight;
    Object.defineProperty(window, 'innerHeight', { configurable: true, value: height - shortBy });
    localStorage.setItem('kb-lang', 'en');
    localStorage.setItem('kb-theme', theme);
    localStorage.setItem('kb-push-offered', '1');
    const recording: Recording = { frames: [], done: false, faultInjected: false };
    (window as unknown as { launchRecording: Recording }).launchRecording = recording;
    let began = -1, heightSettled = false;
    document.addEventListener('DOMContentLoaded', () => {
      // A desktop browser has no notch. Vary the actual safe tokens without replacing shell geometry or motion.
      const style = document.createElement('style');
      style.textContent = `:root[data-web]{--safe-top:${safe}px;--safe-bottom:${safe ? 34 : 0}px}`;
      document.head.append(style);
    });
    const observe = (now: number) => {
      const root = document.getElementById('app'), bar = root?.querySelector('header.bar');
      const surface = root?.querySelector(entrance ? 'main.entrance' : 'main.app');
      const boot = document.getElementById('boot');
      const fading = !!boot?.classList.contains('o');
      const ready = entrance ? !!root?.querySelector('.enter') && boot?.classList.contains('u') : bar && fading;
      if (root && surface && (ready || began >= 0)) {
        if (began < 0) {
          began = now;
          setTimeout(() => {
            Object.defineProperty(window, 'innerHeight', { configurable: true, value: height });
            heightSettled = true;
            dispatchEvent(new Event('resize'));
          }, 900); // outlast keyboard.svelte.ts's 700 ms height settlement
          if (fault) {
            // A transient upward shift must be counted even though the final screenshot is correct.
            recording.faultInjected = true;
            root.style.transform = 'translateY(-12px)';
            setTimeout(() => { root.style.transform = ''; }, 120);
          }
        }
        const box = (el: Element) => { const r = el.getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; };
        // A full-size root alone can hide a short/shifted child. Check the actual surface and bottom hit targets too.
        const bottomCovered = [1, document.documentElement.clientWidth / 2, document.documentElement.clientWidth - 1]
          .every((x) => surface.contains(document.elementFromPoint(x, height - 1)));
        recording.frames.push({ fading, root: box(root), surface: box(surface), ground: boot ? box(boot) : null,
          bar: bar?.getBoundingClientRect().top ?? null, bottomCovered, scrollY, heightSettled });
      }
      if (began >= 0 && now - began >= 1600) recording.done = true;
      else requestAnimationFrame(observe);
    };
    requestAnimationFrame(observe);
  }, { theme, safe, fault, entrance, shortBy });
}

async function signIn(page: Page, url: string) {
  expect((await page.request.get(`${url}/play-demo?k=${DEMO}`, { maxRedirects: 0 })).status()).toBe(303);
}

async function result(page: Page, entrance = false) {
  // bounded: a launch that never fades must fail with its state, not hold the worker until the job's limit
  const done = await page.waitForFunction(() => (window as unknown as { launchRecording: Recording }).launchRecording.done, null, { timeout: 15_000 })
    .then(() => true, () => false);
  if (!done) {
    const state = await page.evaluate(() => ({
      boot: document.getElementById('boot')?.className ?? 'gone', bar: !!document.querySelector('#app header.bar'),
      entrance: !!document.querySelector('main.entrance .enter'), app: !!document.getElementById('app'), frames: (window as unknown as { launchRecording: Recording }).launchRecording.frames.length,
      dialogs: [...document.querySelectorAll('[role=dialog]')].map((d) => d.getAttribute('aria-label')), path: location.pathname,
    }));
    throw new Error(`launch never observed: ${JSON.stringify(state)}`);
  }
  if (entrance) await expect(page.locator('#boot')).toHaveClass(/\bu\b/);
  else await expect(page.locator('#boot')).toHaveCount(0);
  return page.evaluate(() => (window as unknown as { launchRecording: Recording }).launchRecording);
}

async function counts(page: Page) {
  // Exercise the real batch transport; the server's allowlist is covered by test_usage_stats.py.
  const sent = page.waitForRequest((r) => r.url().endsWith('/api/stats') && r.method() === 'POST');
  await page.evaluate(() => dispatchEvent(new Event('pagehide')));
  return Object.entries((await sent).postDataJSON() as Record<string, number>).filter(([key]) => key.startsWith(SHIFT));
}

for (const safe of [0, 47]) {
  test(`root and top bar stay anchored across splash (safe top ${safe})`, async ({ page, qa }, info) => {
    await prepare(page, info.project.metadata.theme as string, safe);
    await signIn(page, qa.url);
    await page.goto(qa.url);
    await page.bringToFront();
    const { frames } = await result(page);
    expect(frames.filter((f) => f.fading).length, 'observe the transition, not only its final frame').toBeGreaterThan(1);
    expect(frames.filter((f) => !f.fading).length).toBeGreaterThan(1);
    const { width, height } = page.viewportSize()!;
    for (const frame of frames) {
      const expected = [0, 0, width, height];
      frame.root.forEach((value, i) => expect(Math.abs(value - expected[i]), `root edge ${i}, fading=${frame.fading}`).toBeLessThanOrEqual(1));
      expect(Math.abs(frame.bar! - Math.max(8, safe + 7)), 'top bar offset includes safe area exactly once').toBeLessThanOrEqual(1);
    }
    expect(await counts(page)).toEqual([[`${SHIFT}0`, 1]]);
  });
}

test('a transient upward root shift is counted once, without coordinates', async ({ page, qa }, info) => {
  await prepare(page, info.project.metadata.theme as string, 47, { fault: true });
  await signIn(page, qa.url);
  await page.goto(qa.url);
  await page.bringToFront();
  const { frames, faultInjected } = await result(page);
  expect(faultInjected).toBe(true);
  expect(frames.some((f) => f.root[1] <= -11)).toBe(true);
  expect(frames.at(-1)!.root[1]).toBe(0);
  expect(await counts(page)).toEqual([[`${SHIFT}1`, 1]]);
});

// A fresh browser context per test: no previous install, cached login, reload or tap is needed to make it fit.
for (const entrance of [true, false]) {
  for (const safe of [0, 47]) {
    test(`first launch fills the viewport: ${entrance ? 'entrance' : 'signed-in app'}, safe top ${safe}`, async ({ page, qa }, info) => {
      await prepare(page, info.project.metadata.theme as string, safe, { entrance, shortBy: 140 });
      if (!entrance) await signIn(page, qa.url);
      await page.bringToFront();
      await page.goto(qa.url);
      expect(await page.evaluate(() => matchMedia('(display-mode: standalone)').matches)).toBe(true);
      const { frames } = await result(page, entrance);
      expect(frames.filter((f) => !f.heightSettled).length, 'sample before the launch height settles').toBeGreaterThan(1);
      expect(frames.filter((f) => f.heightSettled).length, 'sample after the launch height settles').toBeGreaterThan(1);
      // Playwright's configured viewport is the oracle, never the stale innerHeight or another fixed element.
      const { width, height } = page.viewportSize()!;
      const expected = [0, 0, width, height];
      for (const [n, frame] of frames.entries()) {
        for (const [name, box] of [['root', frame.root], ['surface', frame.surface], ['ground', frame.ground]] as const) {
          if (!box) continue; // the signed-in splash is removed after its fade
          box.forEach((value, i) => expect(Math.abs(value - expected[i]), `frame ${n}: ${name} edge ${i}`).toBeLessThanOrEqual(1));
        }
        expect(frame.bottomCovered, `frame ${n}: the page reaches the bottom across its width`).toBe(true);
        expect(frame.scrollY, `frame ${n}: the document has not panned upward`).toBe(0);
      }
      await info.attach('first-launch.png', { body: await page.screenshot(), contentType: 'image/png' });
    });
  }
}
