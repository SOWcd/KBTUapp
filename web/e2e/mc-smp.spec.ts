// Made-up identities only. The normal matrix covers 320/375 px, both themes and both browser engines.
import { createHash } from 'node:crypto';
import { test, expect } from './fixtures';
import en from '../src/lib/i18n/en';
import ru from '../src/lib/i18n/ru';

test.use({ qaArgs: ['--mc', '--now', '1797318000'] }); // December 15, 2026, Almaty

// qa.py's people speak Russian in Telegram
test('open SMP deep link, apply, see the code, edit and withdraw', async ({ open }) => {
  const phone = await open('Ali', { path: '/?startapp=mc' });
  const { page } = phone;
  await page.bringToFront(); // animations and requestAnimationFrame need a visible page
  await expect(page.getByLabel(ru['mc.nick'], { exact: true })).toBeVisible();
  await phone.look('SMP form');
  await page.getByLabel(ru['mc.nick'], { exact: true }).fill('Test_Player');
  await page.getByLabel(ru['mc.discord'], { exact: true }).fill('test.player');
  await page.getByRole('checkbox', { name: ru['mc.readRules'] }).check();
  await page.getByRole('checkbox', { name: ru['mc.consent'] }).check();
  await page.getByRole('button', { name: ru['mc.apply'], exact: true }).click();
  const code = page.getByLabel(ru['mc.code'], { exact: true });
  await expect(code).toHaveText(/^[A-Z2-9]{10}$/);
  const original = await code.textContent();
  await phone.look('SMP join code');
  await page.getByRole('button', { name: ru['mc.edit'], exact: true }).click();
  await page.getByLabel(ru['mc.discord'], { exact: true }).fill('test.updated');
  await page.getByRole('checkbox', { name: ru['mc.readRules'] }).check();
  await page.getByRole('checkbox', { name: ru['mc.consent'] }).check();
  await page.getByRole('button', { name: ru['common.save'], exact: true }).click();
  await expect(page.getByLabel(ru['mc.discord'], { exact: true })).toHaveCount(0);
  await expect(code).toHaveText(original!);
  await page.getByRole('button', { name: ru['mc.withdraw'], exact: true }).click();
  await page.getByRole('button', { name: ru['mc.withdraw'], exact: true }).last().click();
  await expect(code).toHaveCount(0);
  await expect(page.getByLabel(ru['mc.nick'], { exact: true })).toBeVisible();
});


test('a browser link survives the sign-in entrance without Telegram launch data', async ({ page, context, qa, browserName }, info) => {
  test.skip(browserName === 'webkit', 'WebKit refuses __Host- cookies on the plain HTTP QA origin');
  const theme = info.project.metadata.theme as string;
  await page.addInitScript(({ theme }) => {
    localStorage.setItem('kb-lang', 'en'); localStorage.setItem('kb-theme', theme);
    localStorage.setItem('kb-install', '1'); localStorage.setItem('kb-push-offered', '1');
  }, { theme });
  await page.goto(`${qa.url}/?startapp=mc`);
  await page.bringToFront();
  await expect(page.getByLabel(en['mc.nick'], { exact: true })).toHaveCount(0);
  // The sign-in completes as qa.py's made-up verified Ali. No production token or identity is used.
  const token = 'ab'.repeat(32), hash = createHash('sha256').update(Buffer.from(token, 'hex')).digest('hex');
  qa.sql(`INSERT INTO web_sessions (digest, user_id, created_at, last_used_at) VALUES (X'${hash}', 2, 1797318000, 1797318000);`);
  await context.addCookies([{ name: '__Host-kb-session', value: token, domain: new URL(qa.url).hostname, path: '/', secure: true, httpOnly: true, sameSite: 'Lax' }]);
  await page.reload();
  await expect(page.getByLabel(en['mc.nick'], { exact: true })).toBeVisible();
  await page.getByLabel(en['mc.nick'], { exact: true }).fill('Browser_Player');
  await page.getByLabel(en['mc.discord'], { exact: true }).fill('browser.player');
  await page.getByRole('checkbox', { name: en['mc.readRules'] }).check();
  await page.getByRole('checkbox', { name: en['mc.consent'] }).check();
  await page.getByRole('button', { name: en['mc.apply'], exact: true }).click();
  await expect(page.getByLabel(en['mc.code'], { exact: true })).toHaveText(/^[A-Z2-9]{10}$/);
});
