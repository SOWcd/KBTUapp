import { test, expect } from './fixtures';
import { browserSession, door, GAME, STATE, VERIFIER } from './gpaquest-browser';

const nonce = '1'.repeat(32);
const title = 'Sign in to GPA Quest with KBTU App?';
test.use({ qaArgs: ['--gpaquest-signin'] });

test.beforeEach(async ({ page, browserName }) => {
  test.skip(browserName !== 'chromium', 'WebKit drops secure browser session cookies at the HTTP QA loopback address');
  await page.addInitScript(() => localStorage.setItem('kb-lang', 'en'));
  await page.route(`${GAME}/**`, (r) => r.fulfill({ contentType: 'text/html', body: '<p>Game</p>' }));
});

for (const back of ['original tab', 'legacy callback'] as const) {
  test(`Telegram preserves the game request on return through the ${back}`, async ({ page, qa, context }) => {
    await page.addInitScript(() => {
      window.open = () => ({ location: { replace() {} } }) as Window;
    });
    await page.route('**/api/web/bot/start', (r) => r.fulfill({ json: { nonce, url: 'https://t.me/example_bot' } }));
    await page.route('**/api/web/bot/finish', (r) => r.fulfill({ json: { pending: true } }));
    await page.goto(door(qa));
    await page.getByRole('button', { name: 'Sign in with Telegram' }).click();
    await expect(page.getByRole('link', { name: 'Open the bot' })).toBeVisible();
    // End the original document's polling before exercising a separate Telegram callback document.
    if (back === 'legacy callback') await page.goto(`${qa.url}/healthz`);
    let collected = false;
    await page.route('**/api/web/bot/finish', async (r) => {
      expect(r.request().postDataJSON()).toEqual({ nonce });
      if (!collected) {
        collected = true;
        await browserSession(qa, context);
      }
      await r.fulfill({ status: 204 });
    });
    if (back === 'legacy callback') {
      await page.goto(`${qa.url}/#bot_login=${nonce}`);
    } else {
      await page.reload();
    }
    await expect(page.getByRole('heading', { name: title })).toBeVisible();
    expect(page.url()).toBe(door(qa));
  });
}

test('the native Telegram sheet preserves the game request', async ({ page, qa, context }) => {
  await page.addInitScript(() => {
    const postMessage = async (m: { cmd: string; url: string }) => {
      if (m.cmd !== 'tglink') return null;
      const state = new URL(m.url).searchParams.get('state');
      return { url: `kbtuapp://tglink?state=${state}#tgAuthResult=${btoa(JSON.stringify({ id: 1002 }))}` };
    };
    Object.assign(window, { kbNative: { v: 4, caps: ['tglink'] }, webkit: { messageHandlers: { kb: { postMessage } } } });
  });
  await page.route('**/api/web/telegram?*', (r) => {
    const state = new URL(r.request().url()).searchParams.get('state');
    return r.fulfill({ json: { url: `https://oauth.telegram.org/auth?state=${state}` } });
  });
  await page.route('**/api/web/login', async (r) => {
    expect(r.request().postDataJSON()).toEqual({ id: 1002 });
    await browserSession(qa, context);
    await r.fulfill({ status: 204 });
  });
  await page.goto(door(qa));
  await expect(page.getByRole('button', { name: 'Sign in with Telegram' })).toBeVisible();
  await page.evaluate(() => dispatchEvent(new Event('kb:no-telegram')));
  await expect(page.getByRole('heading', { name: title })).toBeVisible();
  expect(page.url()).toBe(door(qa));
});

test('Apple returns to the question in the original web view', async ({ page, qa, context }) => {
  await page.addInitScript(() => {
    Object.assign(window, { kbNative: { v: 4, caps: ['apple'] }, webkit: {
      messageHandlers: { kb: { postMessage: async () => ({ token: 'apple-fixture-token' }) } },
    } });
  });
  await page.route('**/api/web/apple', async (r) => {
    expect(r.request().postDataJSON().token).toBe('apple-fixture-token');
    await browserSession(qa, context);
    await r.fulfill({ status: 204 });
  });
  await page.goto(door(qa));
  await page.getByRole('button', { name: 'Sign in with Apple' }).click();
  await expect(page.getByRole('heading', { name: title })).toBeVisible();
  expect(page.url()).toBe(door(qa));
});

test('a decline returns the original state, and an approval still needs a press next time', async ({ page, qa, context }) => {
  await browserSession(qa, context);
  await page.addInitScript(() => {
    if (sessionStorage.getItem('recovery-fixture')) return;
    sessionStorage.setItem('recovery-fixture', '1');
    localStorage.setItem('kb-web-recovery-account', JSON.stringify({ tg: 1002, user: 2, epoch: 'fixture' }));
    localStorage.setItem('kb-web-recovery:1002:fixture:tickets', JSON.stringify({ v: 1, at: Date.now(), value: [] }));
  });
  await page.goto(door(qa));
  await expect(page.getByRole('heading', { name: title })).toBeVisible();
  await page.getByRole('button', { name: 'Play without signing in' }).click();
  await expect(page).toHaveURL(`${GAME}/?kbtu_error=denied&kbtu_state=${STATE}`);

  await page.goto(door(qa));
  await expect(page.getByText(/^Signed in as Ali /)).toBeVisible();
  await expect(page.getByText('GPA Quest is a separate site, not KBTU App.')).toBeVisible();
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await expect(page).toHaveURL(new RegExp(`^https://gpaquest\\.web\\.app/\\?kbtu_code=[A-Za-z0-9_-]{43}&kbtu_state=${STATE}$`));
  const code = new URL(page.url()).searchParams.get('kbtu_code');
  const exchange = await page.request.post(`${qa.url}/api/gpaquest/token`, { headers: { Origin: GAME }, data: { code, code_verifier: VERIFIER } });
  expect(exchange.status()).toBe(200);
  await page.goto(door(qa));
  await expect(page.getByRole('button', { name: 'Continue to GPA Quest' })).toBeVisible();
  await expect(page.getByText('GPA Quest is a separate site, not KBTU App.')).toHaveCount(0);
  expect(page.url()).toBe(door(qa));
  await page.getByRole('button', { name: 'Use another account' }).click();
  await expect(page.getByRole('button', { name: 'Sign in with Telegram' })).toBeVisible();
  expect(page.url()).toBe(door(qa));
  expect(await page.evaluate(() => localStorage.getItem('kb-web-recovery-account'))).toBe('null');
  expect(await page.evaluate(() => localStorage.getItem('kb-web-recovery:1002:fixture:tickets'))).toBeNull();
});

test('a signed-in non-tester goes back unavailable', async ({ page, qa, context }) => {
  await browserSession(qa, context, 1003);
  await page.goto(door(qa));
  await expect(page).toHaveURL(`${GAME}/?kbtu_error=unavailable&kbtu_state=${STATE}`);
});
