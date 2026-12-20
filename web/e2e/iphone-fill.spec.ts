// The sign-in screen ("Come on in") fills an iPhone 390x844 to its bottom edge with its own ground, in a Safari tab and in
// the home-screen app, including an icon added while the page asked for black-translucent: iOS 26 lays that window out a
// status bar short of the screen while the screen goes on under it (index.html --win-short). A desktop browser can't
// shorten its layout viewport under a taller screen, so that case is a viewport the status bar shorter than the screen
// it reports, with the top inset the phone has (59 px); the shell must reach the screen's edge, not the short window's.
import type { Page } from '@playwright/test';
import { test, expect } from './fixtures';

test.use({ qaArgs: ['--demo'], viewport: { width: 390, height: 844 } });
const SCREEN = 844, BAR = 59, BOTTOM = 34;

async function open(page: Page, url: string, theme: string, app: { short: boolean } | null, followSystem = false) {
  if (app) await page.setViewportSize({ width: 390, height: app.short ? SCREEN - BAR : SCREEN });
  await page.addInitScript(({ theme, app, SCREEN, BAR, BOTTOM, followSystem }) => {
    localStorage.setItem('kb-lang', 'en');
    if (followSystem) localStorage.removeItem('kb-theme');
    else localStorage.setItem('kb-theme', theme);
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
  }, { theme, app, SCREEN, BAR, BOTTOM, followSystem });
  await page.goto(url);
  await expect(page.getByText('Come on in')).toBeVisible();
  await expect(page.locator('#boot')).toHaveClass(/\bu\b/);
  // the entrance's intro has landed: its last word (the action) rises until ~1.3 s after mount, and a fixed sleep
  // caught that spring's last sub-pixel between two measurements; endless ones (a spinner) never finish
  await page.waitForFunction(() => document.getAnimations().every((a) =>
    a.playState !== 'running' || a.effect?.getComputedTiming().endTime === Infinity));
}

const bottoms = (page: Page) => page.evaluate(() => {
  const b = (s: string) => document.querySelector(s)?.getBoundingClientRect().bottom ?? NaN;
  return { app: b('#app'), entrance: b('main.entrance'), ground: b('#boot'), action: b('main.entrance .enter') };
});

test.beforeEach(({}, info) => test.skip(!info.project.name.includes('-375-'), 'one phone size: the test sets its own 390x844')); // eslint-disable-line no-empty-pattern

test('Safari tab: the sign-in screen reaches the bottom edge', async ({ page, qa }, info) => {
  const theme = info.project.metadata.theme as string;
  await open(page, qa.url, theme, null);
  await expect(page.locator('.tile')).toHaveJSProperty('tagName', 'SPAN');
  await page.locator('.tile').click({ clickCount: 5 });
  await expect(page.locator('.layout-readout')).toHaveCount(0);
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

for (const width of [320, 375]) test(`local readout measures the short window without repairing it (${width}px)`, async ({ page, qa }, info) => {
  const theme = info.project.metadata.theme as string;
  await page.addInitScript(() => {
    Object.defineProperty(navigator, 'clipboard', { value: { writeText: async (text: string) => {
      (window as unknown as { copiedLayout: string }).copiedLayout = text;
    } } });
    Object.defineProperty(window, 'caches', { value: { keys: async () => ['kb-shell-fixture123', 'unrelated-fixture-secret'] } });
    localStorage.setItem('readout-private-fixture', 'unrelated-fixture-secret');
  });
  await open(page, qa.url, theme, { short: true });
  await page.setViewportSize({ width, height: SCREEN - BAR });
  // No invented inset: a short window with env(top)=0 is precisely the unmeasured owner case.
  await page.addStyleTag({ content: ':root[data-ios-app]{--win-short:0px}' });
  const before = await bottoms(page);
  expect(before.ground).toBe(SCREEN - BAR);
  const emblem = page.getByRole('button', { name: 'Screen measurements' });
  for (let i = 0; i < 4; i++) await emblem.click();
  await expect(page.locator('.layout-readout')).toHaveCount(0);
  await emblem.click();
  const field = page.getByRole('textbox', { name: 'Screen measurements' });
  await expect(field).toBeVisible();
  await expect.poll(async () => JSON.parse(await field.inputValue()).serviceWorker.cacheRead).toBe('ok');
  const raw = await field.inputValue(), snapshot = JSON.parse(raw);
  expect(snapshot.navigatorStandalone).toBe(true);
  expect(snapshot.dataIosApp).toBe(true);
  expect(snapshot.screen.height).toBe(SCREEN);
  expect(snapshot.window).toEqual({ innerWidth: width, innerHeight: SCREEN - BAR });
  expect(snapshot.visualViewportHeight).toBe(await page.evaluate(() => visualViewport?.height));
  expect(snapshot.documentElementClientHeight).toBe(await page.evaluate(() => document.documentElement.clientHeight));
  expect(snapshot.safeArea).toEqual({ top: '0px', bottom: '0px' }); // env(), not the fixture's --safe-* tokens
  expect(snapshot.kbScr).toBe(`${SCREEN}px`);
  expect(snapshot.displayModeStandalone).toBe(await page.evaluate(() => matchMedia('(display-mode: standalone)').matches));
  expect(snapshot.theme).toBe(theme);
  expect(snapshot.bootTheme).toBe(theme);
  expect(snapshot.bootUnder).toBe(true);
  expect(snapshot.ground).toEqual({ selector: '#boot', box: snapshot.boxes['#boot'] });
  expect(snapshot.boxes['#app'].rect.bottom).toBe(before.app);
  expect(snapshot.boxes['main.entrance'].rect.bottom).toBe(before.entrance);
  expect(Object.keys(snapshot.boxes)).toEqual(['html', 'body', '#app', '#boot', 'main.entrance']);
  expect(snapshot.build.entry).toMatch(/^assets\/[\w-]+\.js$/);
  expect(snapshot.build.shell).toMatch(/^kb-shell-[a-z0-9]+$/);
  expect(snapshot.serviceWorker.storedShellCaches).toEqual(['kb-shell-fixture123']);
  expect(raw).not.toContain('unrelated-fixture-secret');
  expect(await bottoms(page)).toEqual(before);
  await page.getByRole('button', { name: 'Copy measurements' }).click();
  await expect(page.getByRole('button', { name: 'Copied', exact: true })).toBeVisible();
  expect(await page.evaluate(() => (window as unknown as { copiedLayout: string }).copiedLayout)).toBe(raw);
  await page.getByRole('button', { name: 'Back', exact: true }).click();
  await expect(field).toHaveCount(0);
  await expect(emblem).toBeFocused();
  // Missing bootstrap marker must not hide the diagnostic. Storage/clipboard denial must still leave selectable text.
  await page.evaluate(() => {
    document.documentElement.removeAttribute('data-ios-app');
    caches.keys = async () => { throw new Error('fixture denied'); };
    navigator.clipboard.writeText = async () => { throw new Error('fixture denied'); };
  });
  for (let i = 0; i < 5; i++) await emblem.click();
  await expect.poll(async () => JSON.parse(await field.inputValue()).serviceWorker.cacheRead).toBe('unavailable');
  expect(JSON.parse(await field.inputValue()).dataIosApp).toBe(false);
  await page.getByRole('button', { name: 'Copy measurements' }).click();
  expect(await field.evaluate((el: HTMLTextAreaElement) => [el.selectionStart, el.selectionEnd])).toEqual([0, (await field.inputValue()).length]);
  await page.goBack();
  await expect(field).toHaveCount(0);
});

test('the readout is absent in Android and wide standalone windows', async ({ browser, qa }, info) => {
  for (const wide of [false, true]) {
    const context = await browser.newContext({ viewport: { width: wide ? 900 : 390, height: SCREEN },
      userAgent: wide ? 'Mozilla/5.0 (iPad; CPU OS 18_0 like Mac OS X) AppleWebKit/605.1.15' : 'Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/130.0.0.0 Mobile Safari/537.36' });
    try {
      const page = await context.newPage();
      await page.addInitScript(() => Object.defineProperty(navigator, 'standalone', { value: true }));
      await open(page, qa.url, info.project.metadata.theme as string, null);
      await expect(page.locator('.tile')).toHaveJSProperty('tagName', 'SPAN');
      await page.locator('.tile').click({ clickCount: 5 });
      await expect(page.locator('.layout-readout')).toHaveCount(0);
    } finally { await context.close(); }
  }
});

test('the iPhone entrance ground follows a system-theme change after the splash handoff', async ({ page, qa }, info) => {
  const first = info.project.metadata.theme as 'dark' | 'light', next = first === 'dark' ? 'light' : 'dark';
  await open(page, qa.url, first, { short: false }, true);
  const before = await bottoms(page);
  await page.emulateMedia({ colorScheme: next });
  await expect(page.locator('html')).toHaveAttribute('data-theme', next);
  await expect(page.locator('html')).toHaveAttribute('data-boot', next);
  await expect(page.locator('#boot')).toHaveCSS('background-color', next === 'dark' ? 'rgb(0, 0, 0)' : 'rgb(242, 242, 247)');
  expect(await bottoms(page)).toEqual(before);
});
