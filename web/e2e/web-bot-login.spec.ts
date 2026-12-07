import { test, expect } from './fixtures';

const button = 'Sign in through the bot';
const waiting = 'Confirm sign-in in the bot, then return here.';
const botUrl = (nonce: string) => `https://t.me/example_bot?start=login_${nonce}`;
const now = Date.UTC(2026, 0, 1);

test.beforeEach(async ({ page, qa }) => {
  await page.addInitScript(() => {
    localStorage.setItem('kb-lang', 'en');
    const opened: string[] = [];
    Object.assign(window, { openedBotUrls: opened });
    window.open = (url) => {
      opened.push(String(url));
      return { location: { replace(next: string) { opened.push(next); } } } as Window;
    };
  });
  await page.route('https://telegram.org/**', (route) => route.fulfill({ contentType: 'text/javascript', body: '' }));
  let starts = 0;
  await page.route('**/api/web/bot/start', (route) => {
    const nonce = String(++starts);
    return route.fulfill({ json: { nonce, url: botUrl(nonce) } });
  });
  await page.route('**/api/web/bot/status', (route) => route.fulfill({ json: { pending: true } }));
  // Freeze timers before the first attempt so the test controls when the tab resumes polling.
  await page.clock.install({ time: now - 60_000 });
  await page.clock.pauseAt(now);
  await page.goto(qa.url);
});

test('a tap at the deadline reserves a tab for a fresh link before any poll runs', async ({ page }) => {
  const signIn = page.getByRole('button', { name: button });
  const opened = () => page.evaluate(() => (window as Window & { openedBotUrls?: string[] }).openedBotUrls);

  await signIn.dispatchEvent('click');
  await expect(page.getByText(waiting)).toBeVisible();
  await signIn.dispatchEvent('click');
  await expect.poll(opened).toEqual(['about:blank', botUrl('1'), botUrl('1')]);

  await page.clock.setSystemTime(now + 300_000);
  await signIn.dispatchEvent('click');
  await expect.poll(opened).toEqual(['about:blank', botUrl('1'), botUrl('1'), 'about:blank', botUrl('2')]);
});

for (const event of ['visibilitychange', 'focus']) {
  test(`${event} checks the attempt immediately on return`, async ({ page }) => {
    await page.getByRole('button', { name: button }).dispatchEvent('click');
    await expect(page.getByText(waiting)).toBeVisible();

    const resume = () => page.evaluate((event) => {
      (event === 'focus' ? window : document).dispatchEvent(new Event(event));
    }, event);
    const poll = page.waitForRequest('**/api/web/bot/status');
    await resume();
    expect((await poll).postDataJSON()).toEqual({ nonce: '1' });

    await page.clock.setSystemTime(now + 300_000);
    await resume();
    await expect(page.getByRole('alert').filter({ hasText: 'This link has expired.' })).toBeVisible();
    await expect(page.getByText(waiting)).toHaveCount(0);
  });
}
