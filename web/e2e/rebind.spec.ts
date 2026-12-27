// The rebind screen (screens/sheets/LoginSheet.svelte): a student who lost their Telegram signs in with the same KBTU
// Microsoft account from a new one; the app shows whose account it is, that the old Telegram loses access, a red
// button and a calm "Not now" (server: logic/account/signin.py ms_move, its rules in server/tests/test_account_move.py).
// Here Bota's Telegram is the new one and Ali's account the one Microsoft confirmed.
import fs from 'node:fs';
import { test, expect } from './fixtures';
import ru from '../src/lib/i18n/ru';

test('a KBTU account on another Telegram: the rebind screen, then Not now drops the offer', async ({ open, qa, page, faults }) => {
  // Bota has no student row now (a fresh Telegram): her app's student-only calls answer 403
  faults.allow.push(/ 403$/);
  qa.sql(`DELETE FROM students WHERE user_id = 3;
    UPDATE students SET ms_oid = 'oid-ali', email = 'a_nurlanov@kbtu.kz' WHERE user_id = 2;
    INSERT INTO meta (key, value) VALUES ('ms_move:3', json_object('oid', 'oid-ali', 'at', CAST(strftime('%s', 'now') AS INTEGER),
      'old_tg', 1002, 'new_tg', 1003, 'token', 'e2e-rebind-token-0123456'));`);
  await page.setViewportSize({ width: 390, height: 844 });
  const bota = await open('Bota');
  const red = page.getByRole('button', { name: ru['login.rebindBtn'] as string });
  await expect(red).toBeVisible();
  await expect(page.getByText(ru['login.rebindTitle'] as string)).toBeVisible();
  await expect(page.getByText('a********v@kbtu.kz')).toBeVisible();  // the mail masked
  await page.waitForTimeout(600);  // the sheet's rise settled
  fs.mkdirSync('e2e/results/rebind', { recursive: true });
  fs.writeFileSync('e2e/results/rebind/rebind-390x844-dark.png', await page.screenshot());
  await page.getByRole('button', { name: ru['login.rebindCancel'] as string }).click();
  await expect(red).toBeHidden();
  expect((await bota.api('/api/me') as { msMove: unknown }).msMove).toBeNull();
});

test('the red button: the app starts anew as the moved account, never as a lost session', async ({ open, qa, page, faults }) => {
  faults.allow.push(/ 403$/);
  qa.sql(`DELETE FROM students WHERE user_id = 3;
    UPDATE students SET ms_oid = 'oid-ali', email = 'a_nurlanov@kbtu.kz' WHERE user_id = 2;
    INSERT INTO meta (key, value) VALUES ('ms_move:3', json_object('oid', 'oid-ali', 'at', CAST(strftime('%s', 'now') AS INTEGER),
      'old_tg', 1002, 'new_tg', 1003, 'token', 'e2e-rebind-token-0123456'));`);
  // what the server's move does to the two rows (its rules, which refuse seeded Bota, are test_account_move.py's)
  await page.route('**/api/ms/move', (route) => {
    qa.sql(`UPDATE users SET tg_id = 999999 WHERE id = 3; UPDATE users SET tg_id = 1003 WHERE id = 2; UPDATE users SET tg_id = 1002 WHERE id = 3;
      DELETE FROM meta WHERE key = 'ms_move:3';`);
    return route.fulfill({ json: { ok: true } });
  });
  await open('Bota');
  await page.getByRole('button', { name: ru['login.rebindBtn'] as string }).click();
  await expect.poll(() => page.evaluate(() => JSON.parse(localStorage.getItem('kb-recovery-account') ?? 'null')?.user).catch(() => null)).toBe(2);
});
