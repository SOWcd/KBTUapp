// KBTU confirmed inside the iPhone app, no Telegram (screens/sheets/LoginSheet.svelte): the shell's sign-in sheet brings a
// claim back; an account that is in Telegram already is offered to open here. The shell and Microsoft are stand-ins; the
// server's rules are in server/tests/test_phone_microsoft.py.
import { test, expect } from './fixtures';
import ru from '../src/lib/i18n/ru';

const s = (k: keyof typeof ru) => ru[k] as string;
test.use({ userAgent: 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 KBTUApp/4' });

test('Microsoft in the app: a closed sheet says nothing, then the account from Telegram is offered here', async ({ page, qa }) => {
  // Bota is a guest on this phone; Ali's account is the one Microsoft confirms
  qa.sql(`DELETE FROM students WHERE user_id = 3; UPDATE users SET role = 'user' WHERE id = 3;
    UPDATE students SET ms_oid = 'oid-ali', email = 'a_nurlanov@kbtu.kz' WHERE user_id = 2;`);
  const auth = new URLSearchParams(new URL(qa.link('Bota')).hash.slice(1)).get('tgWebAppData')!;
  await page.addInitScript(() => {
    localStorage.setItem('kb-open', '1'); localStorage.setItem('kb-lang', 'ru');
    let closed = false;
    const postMessage = async (m: { cmd: string; url?: string }) => {
      if (m.cmd !== 'mslink') return null;
      if (!new URL(m.url!).pathname.startsWith('/ms/go')) throw new Error('url');
      if (!closed) { closed = true; return null; }
      return { url: 'kbtuapp://mslink?claim=claim-from-the-sheet-001' };
    };
    Object.assign(window, { kbNative: { v: 4, caps: ['mslink'] }, webkit: { messageHandlers: { kb: { postMessage } } } });
  });
  await page.route('**/api/**', (route) => route.continue({ headers: { ...route.request().headers(), Authorization: `tma ${auth}` } }));
  await page.route('**/api/ms/start', (route) => route.fulfill({ json: { url: 'https://kbtu.sow.kz/ms/go?state=x' } }));
  let claimed = '', joined = '';
  await page.route('**/api/ms/claim', (route) => {
    claimed = route.request().postDataJSON().claim;
    qa.sql(`INSERT INTO meta (key, value) VALUES ('ms_move:3', json_object('oid', 'oid-ali', 'at', CAST(strftime('%s', 'now') AS INTEGER),
      'old_tg', 1002, 'new_tg', 1003, 'token', 'e2e-join-token-012345678', 'join', 1));`);
    return route.fulfill({ json: { ok: true } });
  });
  await page.route('**/api/ms/join', (route) => { joined = route.request().postDataJSON().token; return route.fulfill({ status: 409, json: { error: 'conflict', message: 'apple_linked' } }); });
  await page.goto(`${qa.url}/?startapp=verify`);
  const ms = page.getByRole('button', { name: s('login.ms') });
  await expect(ms).toBeVisible();
  await expect(page.getByRole('button', { name: s('tgo.open') })).toHaveCount(0); // no other app is needed
  await ms.click();
  await expect(ms).toBeEnabled();
  expect(claimed).toBe('');
  await ms.click();
  await expect(page.getByText(s('login.joinTitle'))).toBeVisible();
  expect(claimed).toBe('claim-from-the-sheet-001');
  await expect(page.getByText('a********v@kbtu.kz')).toBeVisible();
  await page.getByRole('button', { name: s('login.joinBtn') }).click();
  await expect(page.getByText(s('login.joinApple'))).toBeVisible();
  expect(joined).toBe('e2e-join-token-012345678');
});

test('signed up on the iPhone: Settings offers to link Telegram at once, no restart', async ({ page, qa }) => {
  qa.sql(`DELETE FROM students WHERE user_id = 3; UPDATE users SET role = 'user' WHERE id = 3;
    INSERT INTO meta (key, value) VALUES ('ms:3', json_object('oid', 'oid-bota', 'email', 'b_new@kbtu.kz', 'first', 'Bota', 'last', 'Testova', 'profile', json('{}'), 'at', CAST(strftime('%s', 'now') AS INTEGER)));`);
  const auth = new URLSearchParams(new URL(qa.link('Bota')).hash.slice(1)).get('tgWebAppData')!;
  await page.addInitScript(() => {
    localStorage.setItem('kb-open', '1'); localStorage.setItem('kb-lang', 'ru');
    Object.assign(window, { kbNative: { v: 4, caps: ['mslink'] }, webkit: { messageHandlers: { kb: { postMessage: async () => null } } } });
  });
  await page.route('**/api/**', (route) => route.continue({ headers: { ...route.request().headers(), Authorization: `tma ${auth}` } }));
  // the seeded person came by Telegram; an account Apple made hears this from the server
  await page.route(/\/api\/me(\?|$)/, async (route) => {
    const r = await route.fetch({ headers: { ...route.request().headers(), Authorization: `tma ${auth}` } });
    return route.request().method() === 'GET' && r.ok() ? route.fulfill({ response: r, json: { ...await r.json(), logins: { telegram: false, apple: true } } }) : route.fulfill({ response: r });
  });
  await page.goto(`${qa.url}/?startapp=verify`);
  await page.getByLabel(s('login.sid')).fill('24B039876');
  const submit = page.getByRole('button', { name: s('login.submit'), exact: true });
  await submit.click();
  await expect(submit).toHaveCount(0);
  const shut = page.getByRole('button', { name: s('common.close'), exact: true });
  await page.addLocatorHandler(shut.first(), () => shut.first().click()); // a newcomer's first medals congratulate over Profile
  await page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: s('tab.profile') }).click();
  await page.getByRole('button', { name: s('me.settings'), exact: true }).click();
  await page.removeLocatorHandler(shut.first());
  await expect(page.getByRole('button', { name: s('logins.linkTg') })).toBeVisible();
});
