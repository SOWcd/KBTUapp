import fs from 'node:fs';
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
  await page.route('**/api/web/bot/start', (route) => route.fulfill({ json: { nonce: nonce(++starts), url: botUrl(starts) } }));
  await page.route('**/api/web/bot/finish', (route) => route.fulfill({ json: { pending: true } }));
});

test.afterEach(async ({ page }) => {
  // Drain route handlers before closing the page, while the seeded server is still running.
  await page.unrouteAll({ behavior: 'wait' });
  await page.close();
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
    await expect(page.getByText('App review access', { exact: true })).toHaveCount(0);
    await expect(page.getByText('In the bot, tap “Yes, it’s me”.', { exact: true })).toBeVisible(); // the bot asks before it signs in
    const sent = page.waitForRequest('**/api/web/bot/finish');
    await page.reload(); // iOS can discard the home-screen app while Telegram is in front.
    expect((await sent).postDataJSON()).toEqual({ nonce: nonce(1) });
    await expect(page.getByRole('link', { name: 'Open the bot' })).toBeVisible();
    await expect(page.getByLabel('Code', { exact: true })).toHaveCount(0);
    await page.screenshot({ path: info.outputPath(`waiting-${width}-${colorScheme}.png`) });
  });
}

test('the waiting screen at 390x844 in dark tells to confirm in the bot', async ({ page, qa }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ colorScheme: 'dark' });
  await page.goto(qa.url);
  await page.getByRole('button', { name: 'Sign in with Telegram' }).dispatchEvent('click');
  await expect(page.getByRole('status')).toContainText('Tap “Yes, it’s me” in the bot, then return to this browser tab.');
  await page.waitForTimeout(900); // the steps' rise settled
  fs.mkdirSync('e2e/results/authfix', { recursive: true });
  fs.writeFileSync('e2e/results/authfix/signin-waiting-390x844-dark.png', await page.screenshot());
});

for (const event of ['visibilitychange', 'pageshow']) {
  test(`return to the original screen through ${event} completes sign-in without a bot button`, async ({ page, qa }) => {
    let signed = false;
    const auth = new URLSearchParams(new URL(qa.link('Ali')).hash.slice(1)).get('tgWebAppData')!;
    // After the bot’s /start, API reads are those of the seeded account the bot signed in.
    await page.route('**/api/**', async (route) => {
      if (!signed || route.request().url().includes('/web/bot/')) return route.fallback();
      await route.continue({ headers: { ...route.request().headers(), Authorization: `tma ${auth}` } });
    });
    await page.clock.install();
    await page.goto(qa.url);
    await expect(page.getByRole('button', { name: 'Sign in with Telegram' })).toBeVisible();
    // Foreground events must trigger the next check; pause on the page's own clock, which can run ahead of the runner's.
    await page.clock.pauseAt(await page.evaluate(() => Date.now() + 1000));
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
    expect(new URL(page.url()).hash).toBe('');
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
  await page.route('**/api/web/bot/finish', (route) => route.fulfill(
    route.request().postDataJSON().nonce === nonce(1)
      ? { status: 403, json: { error: 'forbidden', message: 'web_login' } }
      : { json: { pending: true } },
  ));
  await page.clock.fastForward(120_000);
  await expect(page.getByRole('link', { name: 'Open the bot' })).toHaveCount(0);
  await expect(page.getByRole('alert')).toBeVisible();
  await page.getByRole('button', { name: 'Sign in with Telegram' }).dispatchEvent('click');
  await expect(page.getByRole('link', { name: 'Open the bot' })).toHaveAttribute('href', botUrl(2));
});

for (const stored of [false, true]) {
  test(`legacy bot return link signs in with the original cookie, storage=${stored}`, async ({ page, qa }) => {
    let signed = false;
    const auth = new URLSearchParams(new URL(qa.link('Ali')).hash.slice(1)).get('tgWebAppData')!;
    await page.route('**/api/**', async (route) => {
      if (!signed || route.request().url().includes('/web/bot/')) return route.fallback();
      await route.continue({ headers: { ...route.request().headers(), Authorization: `tma ${auth}` } });
    });
    await page.goto(qa.url);
    if (stored) {
      await page.getByRole('button', { name: 'Sign in with Telegram' }).dispatchEvent('click');
      await expect(page.getByRole('link', { name: 'Open the bot' })).toBeVisible();
    }
    // The server tests enforce the HttpOnly cookie; this checks the return URL without tab-local state.
    await page.route('**/api/web/bot/finish', (route) => {
      expect(route.request().postDataJSON()).toEqual({ nonce: nonce(1) });
      signed = true;
      return route.fulfill({ status: 204 });
    });
    await page.goto('about:blank');
    await page.goto(`${qa.url}/#bot_login=${nonce(1)}`); // A new document, as when Telegram opens another tab.
    await expect.poll(() => signed).toBe(true);
    await expect(page.locator('main.entrance')).toHaveCount(0);
    expect(new URL(page.url()).hash).toBe('');
    expect(await page.evaluate(() => localStorage.getItem('kb-bot-login'))).toBeNull();
  });
}

test('a legacy bot return link without its cookie cannot sign in', async ({ page, qa }) => {
  await page.route('**/api/web/bot/finish', (route) => route.fulfill({
    status: 403, json: { error: 'forbidden', message: 'web_login' },
  }));
  await page.goto(`${qa.url}/#bot_login=${nonce(1)}`);
  await expect(page.getByRole('button', { name: 'Sign in with Telegram' })).toBeVisible();
  await expect(page.getByRole('alert')).toBeVisible();
  expect(new URL(page.url()).hash).toBe('');
});

test('a lost collection response can be retried after the original deadline and reload', async ({ page, qa }) => {
  let signed = false;
  const auth = new URLSearchParams(new URL(qa.link('Ali')).hash.slice(1)).get('tgWebAppData')!;
  await page.route('**/api/**', async (route) => {
    if (!signed || route.request().url().includes('/web/bot/')) return route.fallback();
    await route.continue({ headers: { ...route.request().headers(), Authorization: `tma ${auth}` } });
  });
  await page.clock.install();
  await page.goto(qa.url);
  await page.getByRole('button', { name: 'Sign in with Telegram' }).dispatchEvent('click');
  await expect(page.getByRole('link', { name: 'Open the bot' })).toBeVisible();
  // The server collected just before expiry, but the hidden browser received neither response nor cookie.
  await page.evaluate(() => {
    const attempt = JSON.parse(localStorage.getItem('kb-bot-login')!);
    attempt.until = Date.now() - 1000;
    localStorage.setItem('kb-bot-login', JSON.stringify(attempt));
  });
  await page.route('**/api/web/bot/finish', (route) => {
    expect(route.request().postDataJSON()).toEqual({ nonce: nonce(1) });
    signed = true;
    return route.fulfill({ status: 204 });
  });
  await page.reload();
  await expect.poll(() => signed).toBe(true);
  await expect(page.locator('main.entrance')).toHaveCount(0);
  expect(await page.evaluate(() => localStorage.getItem('kb-bot-login'))).toBeNull();
});

test('the iPhone app with no Telegram signs in through the sheet, and never over a signed-in account', async ({ page, qa }) => {
  let signed = 0;
  const auth = new URLSearchParams(new URL(qa.link('Ali')).hash.slice(1)).get('tgWebAppData')!;
  await page.addInitScript(() => {
    const cmds: string[] = [];
    // the shell (ios/KBTUApp/WebController.swift): Telegram's page in its sheet answers with the proof and the tap's state
    const postMessage = async (m: { cmd: string; url?: string }) => {
      cmds.push(m.cmd);
      if (m.cmd !== 'tglink') return null;
      const state = new URL(new URL(m.url!).searchParams.get('return_to')!).searchParams.get('state');
      return { url: `kbtuapp://tglink?state=${state}#tgAuthResult=${btoa('{"id":7}')}` };
    };
    Object.assign(window, { cmds, kbNative: { v: 3, caps: ['tglink'] }, webkit: { messageHandlers: { kb: { postMessage } } } });
  });
  await page.route('**/api/**', async (route) => {
    if (!signed) return route.fallback();
    await route.continue({ headers: { ...route.request().headers(), Authorization: `tma ${auth}` } });
  });
  await page.route('**/api/web/login', (route) => {
    expect(route.request().postDataJSON()).toEqual({ id: 7 });
    signed++;
    return route.fulfill({ status: 204 });
  });
  const sheets = () => page.evaluate(() => (window as unknown as { cmds: string[] }).cmds.filter((c) => c === 'tglink').length);
  await page.goto(qa.url);
  await expect(page.getByRole('button', { name: 'Sign in with Telegram' })).toBeVisible();
  await page.evaluate(() => dispatchEvent(new Event('kb:no-telegram')));
  await expect(page.locator('main.entrance')).toHaveCount(0);
  await page.evaluate(() => dispatchEvent(new Event('kb:no-telegram'))); // a tg: link inside the app that didn't open
  await page.waitForTimeout(300);
  expect(await sheets()).toBe(1);
  expect(signed).toBe(1);
});
