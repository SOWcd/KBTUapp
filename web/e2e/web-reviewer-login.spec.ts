// The stores' reviewers sign in on the entrance itself with a username and password (the password is PLAY_DEMO's code),
// no Telegram: Google Play rejected the app twice when the only way in was a link opened outside the app.
import { test, expect } from './fixtures';
import en from '../src/lib/i18n/en';

test.use({ qaArgs: ['--demo'] });

const DEMO = 'qa-demo-code-for-a-plain-browser-0123456789'; // server/tools/qa.py DEMO

test('a reviewer signs in with username and password on the entrance', async ({ page, qa, browserName }) => {
  await page.addInitScript(() => {
    try { for (const k of ['kb-install', 'kb-open']) localStorage.setItem(k, '1'); localStorage.setItem('kb-lang', 'en'); } catch { /* no storage */ }
  });
  // qa's DOMAIN is the production host, so a POST from 127.0.0.1 fails the origin check: the same code opens the session
  // through the GET link (server tests cover POST /api/web/demo); this checks the form sends the typed password
  await page.route('**/api/web/demo', async (route) => {
    expect(route.request().postDataJSON()).toEqual({ code: DEMO });
    expect((await page.request.get(`${qa.url}/play-demo?k=${DEMO}`, { maxRedirects: 0 })).status()).toBe(303);
    await route.fulfill({ status: 204 });
  });
  await page.goto(qa.url);
  await page.getByRole('button', { name: en['web.pwOpen'] as string }).click();
  await page.getByRole('textbox', { name: en['web.pwUser'] as string }).fill('reviewer');
  await page.getByLabel(en['web.pwPass'] as string).fill(DEMO);
  await page.getByRole('button', { name: en['web.pwGo'] as string, exact: true }).click();
  await expect(page.getByRole('alert')).toHaveCount(0);
  // the session is a __Host- cookie, which WebKit refuses on the plain-HTTP QA origin: there the form is the check
  if (browserName === 'webkit') return;
  qa.sql(`UPDATE users SET can_dm = 1 WHERE tg_id = ${2 ** 52}`); // web_auth.DEMO_TG_ID: no "notifications are off" moment
  await page.reload();
  await expect(page.getByRole('button', { name: 'Board games night', exact: true }).first()).toBeVisible();
});
