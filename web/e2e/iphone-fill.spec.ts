// The sign-in screen ("Come on in") fills an iPhone 390x844 to its bottom edge with its own ground, in a Safari tab and in
// the home-screen app, including an icon added while the page asked for black-translucent: iOS 26 lays that window out a
// status bar short of the screen while the screen goes on under it (index.html --win-short). A desktop browser can't
// shorten its layout viewport under a taller screen, so that case is a viewport the status bar shorter than the screen
// it reports, with the top inset the phone has (59 px); the shell must reach the screen's edge, not the short window's.
import type { Page } from '@playwright/test';
import { test, expect } from './fixtures';

test.use({ qaArgs: ['--demo'], viewport: { width: 390, height: 844 } });
const SCREEN = 844, BAR = 59, BOTTOM = 34;

async function open(page: Page, url: string, theme: string, app: { short: boolean } | null) {
  if (app) await page.setViewportSize({ width: 390, height: app.short ? SCREEN - BAR : SCREEN });
  await page.addInitScript(({ theme, app, SCREEN, BAR, BOTTOM }) => {
    localStorage.setItem('kb-lang', 'en');
    localStorage.setItem('kb-theme', theme);
    if (app) {
      Object.defineProperty(navigator, 'standalone', { value: true });
      Object.defineProperty(screen, 'height', { value: SCREEN });
    }
    document.addEventListener('DOMContentLoaded', () => {
      // a desktop browser has no notch: the phone's insets as the tokens and env() stand-in the app reads
      const style = document.createElement('style');
      style.textContent = `:root[data-web]{--safe-top:${app?.short ? BAR : 47}px;--safe-bottom:${BOTTOM}px}`
        + (app ? `:root[data-ios-app]{--win-short:${BAR}px}` : ''); // black-translucent: the top inset is the bar
      document.head.append(style);
    });
  }, { theme, app, SCREEN, BAR, BOTTOM });
  await page.goto(url);
  await expect(page.getByText('Come on in')).toBeVisible();
  await expect(page.locator('#boot')).toHaveClass(/\bu\b/);
  await page.waitForTimeout(1200); // the entrance's intro has landed
}

const bottoms = (page: Page) => page.evaluate(() => {
  const b = (s: string) => document.querySelector(s)?.getBoundingClientRect().bottom ?? NaN;
  return { app: b('#app'), entrance: b('main.entrance'), ground: b('#boot'), action: b('main.entrance .enter') };
});

test.beforeEach(({}, info) => test.skip(!info.project.name.includes('-375-'), 'one phone size: the test sets its own 390x844')); // eslint-disable-line no-empty-pattern

test('Safari tab: the sign-in screen reaches the bottom edge', async ({ page, qa }, info) => {
  const theme = info.project.metadata.theme as string;
  await open(page, qa.url, theme, null);
  const b = await bottoms(page);
  for (const k of ['app', 'entrance', 'ground'] as const) expect(Math.abs(b[k] - SCREEN), k).toBeLessThanOrEqual(1);
  // the last row of pixels is the entrance or its ground across the width, never the bare page under them
  const covered = await page.evaluate((y) => [1, 195, 389].every((x) => {
    const el = document.elementFromPoint(x, y);
    return !!el && (!!el.closest('main.entrance') || !!el.closest('#boot'));
  }), SCREEN - 1);
  expect(covered).toBe(true);
  const shot = await page.screenshot();
  await info.attach('signin-390x844.png', { body: shot, contentType: 'image/png' });
  await import('node:fs').then((fs) => {
    fs.mkdirSync('e2e/results/signin', { recursive: true });
    fs.writeFileSync(`e2e/results/signin/after-390x844-${theme}.png`, shot);
  });
});

test('home-screen app laid out a status bar short: the shell still reaches the screen bottom', async ({ page, qa }, info) => {
  await open(page, qa.url, info.project.metadata.theme as string, { short: true });
  expect(await page.evaluate(() => innerHeight)).toBe(SCREEN - BAR);
  const b = await bottoms(page);
  for (const k of ['app', 'entrance', 'ground'] as const) expect(Math.abs(b[k] - SCREEN), k).toBeLessThanOrEqual(1);
  // the action stands where it does in a window as tall as the screen, not a status bar higher
  const full = await page.context().newPage();
  await open(full, qa.url, info.project.metadata.theme as string, { short: false });
  expect(Math.abs(b.action - (await bottoms(full)).action), 'action bottom vs a full-height window').toBeLessThanOrEqual(1);
});

test('home-screen app as tall as the screen: the shell is capped there, not taller', async ({ page, qa }, info) => {
  await open(page, qa.url, info.project.metadata.theme as string, { short: false });
  const b = await bottoms(page);
  for (const k of ['app', 'entrance', 'ground'] as const) expect(Math.abs(b[k] - SCREEN), k).toBeLessThanOrEqual(1);
});
