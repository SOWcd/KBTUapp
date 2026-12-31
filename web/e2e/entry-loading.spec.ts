import { test, expect, reload } from './fixtures';

test('a fresh browser entrance requests neither Telegram nor the signed-in shell', async ({ page, qa }) => {
  const requested: string[] = [];
  page.on('request', (r) => requested.push(r.url()));
  await page.goto(qa.url);
  await expect(page.locator('.entrance h1')).toBeVisible();
  expect(requested.filter((url) => /telegram-web-app\.js|\/assets\/(?:App|StandaloneBar|LayoutReadout|webpush)-/.test(url))).toEqual([]);
});

test('a returning browser downloads App while its session check is pending', async ({ page, qa }) => {
  await page.addInitScript(() => localStorage.setItem('kb-open', '1'));
  let release!: () => void;
  const held = new Promise<void>((resolve) => { release = resolve; });
  await page.route(/\/api\/me(?:\?|$)/, async (route) => {
    await held;
    await route.fulfill({ status: 401, json: { error: 'unauthorized', message: 'web_session' } });
  });
  const app = page.waitForRequest(/\/assets\/App-[\w-]+\.js/, { timeout: 10_000 });
  try {
    await page.goto(qa.url, { waitUntil: 'domcontentloaded' });
    await app;
  } finally { release(); }
  await expect(page.locator('.entrance h1')).toBeVisible();
});

// Web K reports "web", Web A "weba". Every client must also survive a hashless reload using the SDK's saved launch.
for (const platform of ['ios', 'android', 'tdesktop', 'web', 'weba']) {
  test(`Telegram ${platform} loads its bridge before App, including a saved launch`, async ({ page, qa }) => {
    await page.goto(qa.link('Ali', { tgWebAppPlatform: platform }));
    await expect(page.locator('.app')).toBeAttached();
    await expect(page.locator('html')).not.toHaveAttribute('data-web');
    await page.evaluate(() => history.replaceState(null, '', location.pathname));
    await reload(page);
    await expect(page.locator('.app')).toBeAttached();
    await expect(page.locator('html')).not.toHaveAttribute('data-web');
    await expect(page.locator('.entrance')).toHaveCount(0);
  });
}
