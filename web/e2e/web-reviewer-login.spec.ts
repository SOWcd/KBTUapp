// The stores' reviewers sign in on the entrance itself with a username and password (the password is PLAY_DEMO's code),
// no Telegram: Google Play rejected the app twice when the only way in was a link opened outside the app.
import { test, expect } from './fixtures';
import en from '../src/lib/i18n/en';

test.use({ qaArgs: ['--demo'] });

const DEMO = 'qa-demo-code-for-a-plain-browser-0123456789'; // server/tools/qa.py DEMO

test('a reviewer signs in with username and password on the entrance', async ({ page, qa, browserName }) => {
  await page.addInitScript(() => {
    try { for (const k of ['kb-install', 'kb-open', 'kb-browser']) localStorage.setItem(k, '1'); localStorage.setItem('kb-lang', 'en'); } catch { /* no storage */ }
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
  // WebKit sometimes loses this press (the button takes the focus, no click follows): pressed again, as a person would
  await expect(async () => {
    const [asked] = await Promise.all([page.waitForRequest('**/api/web/demo', { timeout: 5000 }),
      page.getByRole('button', { name: en['web.pwGo'] as string, exact: true }).click({ timeout: 5000 })]);
    expect((await asked.response())!.status()).toBe(204);
  }).toPass({ timeout: 40_000 });
  // the session is a __Host- cookie, which WebKit refuses on the plain-HTTP QA origin (its form then says the sign-in
  // failed): there the form is the check
  if (browserName === 'webkit') return;
  await expect(page.getByRole('alert')).toHaveCount(0);
  qa.sql(`UPDATE users SET can_dm = 1 WHERE tg_id = ${2 ** 52}`); // web_auth.DEMO_TG_ID: no "notifications are off" moment
  await page.reload();
  await expect(page.getByRole('button', { name: 'Board games night', exact: true }).first()).toBeVisible();
});

// What the store's reviewer finds behind the code: a student with friends, tickets and a Forum, all made up in the browser
// (src/lib/api/demoWorld.ts). The server gives the account nothing but itself and the map.
test('the reviewer is a student among made-up people, and nothing leaves the browser', async ({ page, qa, browserName }) => {
  test.skip(browserName === 'webkit', 'WebKit refuses the __Host- cookie on the plain-HTTP QA origin');
  await page.addInitScript(() => { for (const k of ['kb-install', 'kb-open', 'kb-push-offered']) localStorage.setItem(k, '1'); localStorage.setItem('kb-lang', 'en'); });
  expect((await page.request.get(`${qa.url}/play-demo?k=${DEMO}`, { maxRedirects: 0 })).status()).toBe(303);
  const answered = new Set<string>();
  page.on('response', (r) => { const u = new URL(r.url()); if (u.pathname.startsWith('/api/') && r.ok()) answered.add(u.pathname); });
  await page.goto(qa.url);
  const tab = (k: keyof typeof en) => page.getByRole('navigation').getByRole('button', { name: new RegExp(`^${en[k] as string}`) }); // with or without its dot
  const night = page.getByRole('button', { name: 'Board games night', exact: true }).first();
  await expect(night).toBeVisible();
  await expect(page.getByText('Dana')).toHaveCount(0); // qa's own people

  await tab('tab.forum').click();
  const post = page.locator('article', { hasText: 'I am bringing two games' });
  await expect(post).toBeVisible();
  await post.getByRole('button', { name: en['common.more'] as string }).click();
  await expect(page.getByRole('menuitem', { name: en['cm.report'] as string })).toBeVisible();
  await page.keyboard.press('Escape');
  // my own anonymous post: no reply through Telegram's comments, which this world doesn't have
  await page.locator('[data-compose]').click();
  const write = page.getByRole('dialog', { name: en['fc.new'] as string, exact: true }), anon = write.getByRole('switch');
  await write.getByRole('textbox', { name: en['fc.ph'] as string }).fill('Table tennis after classes?');
  if (await anon.getAttribute('aria-checked') === 'false') await anon.click();
  await write.getByRole('button', { name: en['fc.post'] as string, exact: true }).click();
  await page.locator('article', { hasText: 'Table tennis after classes?' }).getByRole('button', { name: en['common.more'] as string }).click();
  await expect(page.getByRole('menuitem', { name: en['fc.delete'] as string })).toBeVisible();
  await expect(page.getByRole('menuitem', { name: en['fcr.entry'] as string })).toHaveCount(0);
  await page.keyboard.press('Escape');

  await tab('page.clubs').click();
  await expect(page.getByText('Robotics Club').filter({ visible: true }).first()).toBeVisible();
  await tab('tab.profile').click();
  await expect(page.getByText('Demo S.').filter({ visible: true }).first()).toBeVisible();
  await page.getByRole('button', { name: en['me.settings'] as string, exact: true }).click();
  await expect(page.getByText(en['set.about'] as string, { exact: true })).toBeVisible();
  await expect(page.getByText(en['set.donate'] as string, { exact: true })).toHaveCount(0); // no money in the made-up world
  expect([...answered].filter((p) => !['/api/me', '/api/map/graph', '/api/map/rooms'].includes(p))).toEqual([]);
});
