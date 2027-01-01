// The sign-in screen ("Come on in") fills an iPhone 390x844 to its bottom edge with its own ground, in a Safari tab and in
// the home-screen app, including an icon added while the page asked for black-translucent: iOS 26 lays that window out a
// status bar short of the screen (index.html --win-short) and paints nothing fixed past it, so the shell ends where the
// window does and <html> is as tall as the screen, which makes iOS grow the window. A desktop browser can't shorten its
// layout viewport under a taller screen, so that case is a viewport the status bar shorter than the screen it reports,
// with the top inset the phone has (59 px); the growing itself only an iPhone does.
import type { Page } from '@playwright/test';
import { test, expect } from './fixtures';

test.use({ qaArgs: ['--demo'], viewport: { width: 390, height: 844 } });
const SCREEN = 844, BAR = 59, BOTTOM = 34;

async function open(page: Page, url: string, theme: string, app: { short: boolean } | null, followSystem = false) {
  if (app) await page.setViewportSize({ width: 390, height: app.short ? SCREEN - BAR : SCREEN });
  await page.addInitScript(({ theme, app, SCREEN, BAR, BOTTOM, followSystem }) => {
    localStorage.setItem('kb-lang', 'en');
    localStorage.setItem('kb-browser', '1'); // not sent to the Home Screen steps first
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

const docHeight = (page: Page) => page.evaluate(() => document.documentElement.scrollHeight);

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

test('home-screen app laid out a status bar short: the shell stays inside its window, the document asks for the screen', async ({ page, qa }, info) => {
  await open(page, qa.url, info.project.metadata.theme as string, { short: true });
  expect(await page.evaluate(() => innerHeight)).toBe(SCREEN - BAR);
  const b = await bottoms(page);
  for (const k of ['app', 'entrance'] as const) expect(Math.abs(b[k] - (SCREEN - BAR)), k).toBeLessThanOrEqual(1);
  expect(b.action, 'the action is whole').toBeLessThan(SCREEN - BAR);
  expect(Math.abs(b.ground - SCREEN), 'the boot emblem is placed from the whole screen').toBeLessThanOrEqual(1);
  expect(await docHeight(page), 'what makes iOS give the whole screen').toBe(SCREEN);
});

test('home-screen app as tall as the screen: filled, nothing to scroll', async ({ page, qa }, info) => {
  await open(page, qa.url, info.project.metadata.theme as string, { short: false });
  const b = await bottoms(page);
  for (const k of ['app', 'entrance', 'ground'] as const) expect(Math.abs(b[k] - SCREEN), k).toBeLessThanOrEqual(1);
  expect(await docHeight(page)).toBe(SCREEN);
});

// The signed-in app: the tab bar whole and tappable in every window iOS gives (inset: env(safe-area-inset-top) there).
for (const shape of [
  { name: 'short, black-translucent', window: SCREEN - BAR, inset: BAR, doc: SCREEN },
  { name: 'short, no top inset told', window: SCREEN - BAR, inset: 0, doc: SCREEN - BAR }, // also the default bar: the window starts under it
  { name: 'as tall as the screen, black-translucent', window: SCREEN, inset: BAR, doc: SCREEN },
  { name: 'as tall as the screen, no top inset', window: SCREEN, inset: 0, doc: SCREEN },
]) test(`the tab bar is whole and tappable: ${shape.name}`, async ({ page, qa }, info) => {
  await page.addInitScript(({ theme, SCREEN, inset, BOTTOM }) => {
    localStorage.setItem('kb-lang', 'en');
    localStorage.setItem('kb-theme', theme);
    localStorage.setItem('kb-push-offered', '1');
    Object.defineProperty(navigator, 'standalone', { value: true });
    Object.defineProperty(screen, 'height', { value: SCREEN });
    document.addEventListener('DOMContentLoaded', () => {
      const style = document.createElement('style');
      style.textContent = `:root[data-web]{--safe-top:${inset}px;--safe-bottom:${BOTTOM}px}:root[data-ios-app]{--win-short:${inset}px}`;
      document.head.append(style);
    });
  }, { theme: info.project.metadata.theme as string, SCREEN, inset: shape.inset, BOTTOM });
  await page.setViewportSize({ width: 390, height: shape.window });
  expect((await page.request.get(`${qa.url}/play-demo?k=qa-demo-code-for-a-plain-browser-0123456789`, { maxRedirects: 0 })).status()).toBe(303);
  await page.goto(qa.url);
  await expect(page.locator('#boot')).toHaveCount(0);
  const nav = page.locator('nav.nav');
  const inWindow = async (window: number) => {
    await expect.poll(async () => { const b = (await nav.boundingBox())!; return b.y + b.height; }).toBeLessThanOrEqual(window);
    await expect.poll(async () => { const b = (await nav.boundingBox())!; return b.y + b.height; }, { message: 'at the bottom edge' }).toBeGreaterThan(window - BOTTOM - 12);
  };
  await inWindow(shape.window);
  expect(await docHeight(page)).toBe(shape.doc);
  // iOS gives the rest of the screen a moment after launch: the bar goes with the window
  await page.setViewportSize({ width: 390, height: SCREEN });
  await inWindow(SCREEN);
  expect(await docHeight(page)).toBe(SCREEN);
  await page.setViewportSize({ width: 390, height: shape.window });
  await inWindow(shape.window);
  await nav.getByRole('button', { name: 'Profile' }).click();
  // Settings > About, five taps on the app's name: the numbers to copy
  await page.getByRole('button', { name: 'Settings', exact: true }).click();
  await page.getByRole('region', { name: 'Settings', exact: true }).getByRole('button', { name: /^About the app/ }).click();
  const title = page.getByRole('heading', { name: 'KBTU App', exact: true }), field = page.getByRole('textbox', { name: 'Screen measurements' });
  for (let i = 0; i < 4; i++) await title.click();
  await expect(field).toHaveCount(0);
  await title.click();
  const snapshot = JSON.parse(await field.inputValue());
  expect(snapshot.window.innerHeight).toBe(shape.window);
  expect(snapshot.screen.height).toBe(SCREEN);
  expect(snapshot.boxes['#app'].rect.bottom).toBe(shape.window);
  expect(snapshot.launch[0]).toHaveLength(3);
  expect(snapshot.lvh).toMatch(/^\d+(\.\d+)?px$/);
  await expect(page.getByRole('button', { name: 'Copy measurements' })).toBeVisible();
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
  expect(Object.keys(snapshot.boxes)).toEqual(['html', 'body', '#app', '#boot', 'main.entrance', '#app .dock']);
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
