import { test, expect } from './fixtures';

const nonce = (n: number) => n.toString(16).padStart(32, '0');
const botUrl = (n: number) => `https://t.me/example_bot?start=login_${nonce(n)}`;

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem('kb-lang', 'en');
    const opened: string[] = [];
    Object.assign(window, { openedBotUrls: opened });
    window.open = (url) => {
      opened.push(String(url));
      return { location: { replace(next: string) { opened.push(next); } } } as Window;
    };
    // A phone's user agent would navigate to tg:// instead of the intercepted tab.
    Object.defineProperty(navigator, 'userAgent', { value: 'Mozilla/5.0 (X11; Linux x86_64)' });
  });
  await page.route('https://telegram.org/**', (route) => route.fulfill({ contentType: 'text/javascript', body: '' }));
  let starts = 0;
  await page.route('**/api/web/bot/start', (route) => route.fulfill({ json: { nonce: nonce(++starts), pick: 41 + starts, url: botUrl(starts) } }));
  await page.route('**/api/web/bot/finish', (route) => route.fulfill({ json: { pending: true } }));
});

for (const width of [320, 375]) for (const colorScheme of ['dark', 'light'] as const) {
  test(`waits across reload without a code field at ${width}px in ${colorScheme}`, async ({ page, qa }, info) => {
    await page.setViewportSize({ width, height: 812 });
    await page.emulateMedia({ colorScheme });
    await page.goto(qa.url);
    await page.getByRole('button', { name: 'Sign in with Telegram' }).dispatchEvent('click');
    await expect.poll(() => page.evaluate(() => (window as Window & { openedBotUrls?: string[] }).openedBotUrls)).toEqual(['about:blank', botUrl(1)]);
    await expect(page.getByRole('link', { name: 'Open the bot' })).toHaveAttribute('href', botUrl(1));
    await expect(page.getByLabel('Code', { exact: true })).toHaveCount(0);
    const sent = page.waitForRequest('**/api/web/bot/finish');
    await page.reload(); // iOS can discard the home-screen app while Telegram is in front.
    expect((await sent).postDataJSON()).toEqual({ nonce: nonce(1) });
    await expect(page.getByRole('link', { name: 'Open the bot' })).toBeVisible();
    await expect(page.getByText('42', { exact: true })).toBeVisible(); // the number to tap in the bot, kept across the reload
    await expect(page.getByLabel('Code', { exact: true })).toHaveCount(0);
    await page.screenshot({ path: info.outputPath(`waiting-${width}-${colorScheme}.png`) });
  });
}

for (const event of ['visibilitychange', 'pageshow']) {
  test(`return through ${event} completes the approved sign-in`, async ({ page, qa }) => {
    let signed = false;
    const auth = new URLSearchParams(new URL(qa.link('Ali')).hash.slice(1)).get('tgWebAppData')!;
    // After confirmation, API reads are those of the seeded account the bot signed in.
    await page.route('**/api/**', async (route) => {
      if (!signed || route.request().url().includes('/web/bot/')) return route.fallback();
      // the page may abort a read it no longer needs (a poll on hide, a reload): its proxied fetch then hangs up
      const response = await route.fetch({ headers: { ...route.request().headers(), Authorization: `tma ${auth}` } }).catch(() => null);
      if (response) await route.fulfill({ response }).catch(() => {});
    });
    await page.clock.install();
    await page.goto(qa.url);
    await expect(page.getByRole('button', { name: 'Sign in with Telegram' })).toBeVisible();
    await page.clock.pauseAt(new Date()); // Foreground events must trigger the next check.
    await page.getByRole('button', { name: 'Sign in with Telegram' }).dispatchEvent('click');
    await expect(page.getByRole('link', { name: 'Open the bot' })).toBeVisible();
    await page.evaluate(() => {
      Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' });
      document.dispatchEvent(new Event('visibilitychange'));
    });
    await page.route('**/api/web/bot/finish', (route) => {
      signed = true;
      return route.fulfill({ status: 204 });
    });
    await page.evaluate((name) => {
      Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'visible' });
      (name === 'pageshow' ? window : document).dispatchEvent(new Event(name));
    }, event);
    await expect.poll(() => signed).toBe(true);
    await expect(page.locator('main.entrance')).toHaveCount(0);
    expect(await page.evaluate(() => localStorage.getItem('kb-bot-login'))).toBeNull();
  });
}

test('legacy code links cannot sign a browser in', async ({ page, qa }) => {
  const calls: string[] = [];
  page.on('request', (r) => { if (r.url().includes('/web/bot/finish')) calls.push(r.url()); });
  await page.goto(`${qa.url}/#login=123456`);
  await expect(page.getByRole('button', { name: 'Sign in with Telegram' })).toBeVisible();
  await expect(page.getByText('123456', { exact: true })).toHaveCount(0);
  expect(calls).toEqual([]);
});

test('an expired attempt offers a fresh start and stops polling', async ({ page, qa }) => {
  await page.clock.install();
  await page.goto(qa.url);
  await page.getByRole('button', { name: 'Sign in with Telegram' }).dispatchEvent('click');
  await expect(page.getByRole('link', { name: 'Open the bot' })).toBeVisible();
  await page.clock.fastForward(301_000);
  await expect(page.getByRole('link', { name: 'Open the bot' })).toHaveCount(0);
  await expect(page.getByRole('alert')).toBeVisible();
  await page.getByRole('button', { name: 'Sign in with Telegram' }).dispatchEvent('click');
  await expect(page.getByRole('link', { name: 'Open the bot' })).toHaveAttribute('href', botUrl(2));
});
