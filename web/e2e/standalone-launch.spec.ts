// Desktop WebKit cannot reproduce SpringBoard. Exercise the real web entrance and splash with an iPhone UA,
// standalone APIs, stale launch innerHeight, and explicit safe-area fixtures. Never disable animations here.
import type { Page } from '@playwright/test';
import { test, expect } from './fixtures';

test.use({ qaArgs: ['--demo'] });
const DEMO = 'qa-demo-code-for-a-plain-browser-0123456789';
const SHIFT = 'lay.web_ios_standalone.x.shift.';
type Frame = { fading: boolean; root: number[]; bar: number };
type Recording = { frames: Frame[]; done: boolean; faultInjected: boolean };

async function prepare(page: Page, theme: string, safe: number, fault = false) {
  await page.addInitScript(({ theme, safe, fault }) => {
    Object.defineProperty(navigator, 'standalone', { value: true });
    const media = window.matchMedia.bind(window);
    window.matchMedia = (query) => {
      const result = media(query);
      if (query === '(display-mode: standalone)') Object.defineProperty(result, 'matches', { value: true });
      return result;
    };
    // The CSS viewport is correct while iOS's launch JS report is temporarily one status bar short.
    const height = innerHeight;
    Object.defineProperty(window, 'innerHeight', { configurable: true, value: height - 59 });
    localStorage.setItem('kb-lang', 'en');
    localStorage.setItem('kb-theme', theme);
    localStorage.setItem('kb-push-offered', '1');
    const recording: Recording = { frames: [], done: false, faultInjected: false };
    (window as unknown as { launchRecording: Recording }).launchRecording = recording;
    let began = -1;
    document.addEventListener('DOMContentLoaded', () => {
      // WebKit's Linux port has no notch. Vary the actual safe tokens without replacing shell geometry or motion.
      const style = document.createElement('style');
      style.textContent = `:root[data-web]{--safe-top:${safe}px;--safe-bottom:${safe ? 34 : 0}px}`;
      document.head.append(style);
    });
    const observe = (now: number) => {
      const root = document.getElementById('app'), bar = root?.querySelector('header.bar');
      const fading = !!document.getElementById('boot')?.classList.contains('o');
      if (root && bar && (fading || began >= 0)) {
        if (began < 0) {
          began = now;
          setTimeout(() => {
            Object.defineProperty(window, 'innerHeight', { configurable: true, value: height });
            dispatchEvent(new Event('resize'));
          }, 100);
          if (fault) {
            // A transient upward shift must be counted even though the final screenshot is correct.
            recording.faultInjected = true;
            root.style.transform = 'translateY(-12px)';
            setTimeout(() => { root.style.transform = ''; }, 120);
          }
        }
        const r = root.getBoundingClientRect();
        recording.frames.push({ fading, root: [r.x, r.y, r.width, r.height], bar: bar.getBoundingClientRect().top });
      }
      if (began >= 0 && now - began >= 1600) recording.done = true;
      else requestAnimationFrame(observe);
    };
    requestAnimationFrame(observe);
  }, { theme, safe, fault });
}

async function signIn(page: Page, url: string) {
  expect((await page.request.get(`${url}/play-demo?k=${DEMO}`, { maxRedirects: 0 })).status()).toBe(303);
  // WebKit keeps no Secure (__Host-) cookie on plain-http 127.0.0.1 (Chromium does): send the session by hand
  const cookie = (await page.context().cookies(url)).map((c) => `${c.name}=${c.value}`).join('; ');
  expect(cookie).toContain('kb-session');
  await page.context().route(`${url}/**`, (r) => r.continue({ headers: { ...r.request().headers(), cookie } }));
}

async function result(page: Page) {
  // bounded: a launch that never fades must fail with its state, not hold the worker until the job's limit
  const done = await page.waitForFunction(() => (window as unknown as { launchRecording: Recording }).launchRecording.done, null, { timeout: 15_000 })
    .then(() => true, () => false);
  if (!done) {
    const state = await page.evaluate(() => ({
      boot: document.getElementById('boot')?.className ?? 'gone', bar: !!document.querySelector('#app header.bar'),
      app: !!document.getElementById('app'), frames: (window as unknown as { launchRecording: Recording }).launchRecording.frames.length,
      dialogs: [...document.querySelectorAll('[role=dialog]')].map((d) => d.getAttribute('aria-label')), path: location.pathname,
    }));
    throw new Error(`launch never observed: ${JSON.stringify(state)}`);
  }
  await expect(page.locator('#boot')).toHaveCount(0);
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
      expect(Math.abs(frame.bar - Math.max(8, safe + 7)), 'top bar offset includes safe area exactly once').toBeLessThanOrEqual(1);
    }
    expect(await counts(page)).toEqual([[`${SHIFT}0`, 1]]);
  });
}

test('a transient upward root shift is counted once, without coordinates', async ({ page, qa }, info) => {
  await prepare(page, info.project.metadata.theme as string, 47, true);
  await signIn(page, qa.url);
  await page.goto(qa.url);
  await page.bringToFront();
  const { frames, faultInjected } = await result(page);
  expect(faultInjected).toBe(true);
  expect(frames.some((f) => f.root[1] <= -11)).toBe(true);
  expect(frames.at(-1)!.root[1]).toBe(0);
  expect(await counts(page)).toEqual([[`${SHIFT}1`, 1]]);
});
