// The stores' reviewers sign in on the entrance itself with a username and password (the password is PLAY_DEMO's code),
// no Telegram: Google Play rejected the app twice when the only way in was a link opened outside the app.
import { test, expect } from './fixtures';
import en from '../src/lib/i18n/en';

test.use({ qaArgs: ['--demo'] });

const DEMO = 'qa-demo-code-for-a-plain-browser-0123456789'; // server/tools/qa.py DEMO

test('a reviewer signs in with username and password on the entrance', async ({ page, qa }) => {
  await page.addInitScript(() => {
    try { for (const k of ['kb-install', 'kb-open', 'andr.asked', 'andr.went']) localStorage.setItem(k, '1'); localStorage.setItem('kb-lang', 'en'); } catch { /* no storage */ }
  });
  await page.goto(qa.url);
  await page.getByRole('button', { name: en['web.pwOpen'] as string }).click();
  await page.getByRole('textbox', { name: en['web.pwUser'] as string }).fill('reviewer');
  await page.getByLabel(en['web.pwPass'] as string).fill(DEMO);
  await page.getByRole('button', { name: en['web.pwGo'] as string, exact: true }).click();
  await expect(page.getByRole('alert')).toHaveCount(0);
  qa.sql(`UPDATE users SET can_dm = 1 WHERE tg_id = ${2 ** 52}`); // web_auth.DEMO_TG_ID: no "notifications are off" moment
  await page.reload();
  await expect(page.getByRole('button', { name: 'Board games night', exact: true }).first()).toBeVisible();
});
