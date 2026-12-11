import { test, expect } from './fixtures';

const botUrl = (n: number) => `https://t.me/example_bot?start=login_${n}`;

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem('kb-lang', 'en');
    const opened: string[] = [];
    Object.assign(window, { openedBotUrls: opened });
    window.open = (url) => {
      opened.push(String(url));
      return { location: { replace(next: string) { opened.push(next); } } } as Window;
    };
    // a phone's user agent would go to tg:// instead of a tab
    Object.defineProperty(navigator, 'userAgent', { value: 'Mozilla/5.0 (X11; Linux x86_64)' });
  });
  await page.route('https://telegram.org/**', (route) => route.fulfill({ contentType: 'text/javascript', body: '' }));
  let starts = 0;
  await page.route('**/api/web/bot/start', (route) => route.fulfill({ json: { nonce: String(++starts), url: botUrl(starts) } }));
  await page.route('**/api/web/bot/finish', (route) => route.fulfill({ status: 403, json: { error: 'forbidden', message: 'web_login' } }));
});

test('the tap opens the bot in a tab reserved at once; the typed code is sent by itself', async ({ page, qa }) => {
  await page.goto(qa.url);
  await page.getByRole('button', { name: 'Sign in with Telegram' }).dispatchEvent('click');
  await expect.poll(() => page.evaluate(() => (window as Window & { openedBotUrls?: string[] }).openedBotUrls)).toEqual(['about:blank', botUrl(1)]);
  await expect(page.getByRole('link', { name: 'Open the bot' })).toHaveAttribute('href', botUrl(1));

  await page.reload(); // iOS drops the home-screen app while Telegram is in front: the page still waits for the code
  const sent = page.waitForRequest('**/api/web/bot/finish');
  await page.getByLabel('Code', { exact: true }).fill('123456');
  expect((await sent).postDataJSON()).toEqual({ code: '123456' });
  await expect(page.getByRole('alert').filter({ hasText: 'That code didn' })).toBeVisible();
});

test('the bot\'s link in a browser that didn\'t ask shows the code to type there', async ({ page, qa }) => {
  const sent = page.waitForRequest('**/api/web/bot/finish');
  await page.goto(`${qa.url}/#login=123456`);
  expect((await sent).postDataJSON()).toEqual({ code: '123456' });
  await expect(page.getByText('123456', { exact: true })).toBeVisible();
  expect(new URL(page.url()).hash).toBe('');
});
