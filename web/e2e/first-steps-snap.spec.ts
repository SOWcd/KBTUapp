// A newcomer's road at 375 px in both themes (LoginSheet, WebEntrance): the sheet that says what was tapped, the student
// ID with a mistake in it, the way through Telegram from a browser, the entrance and its wait. Review pictures only
// (e2e/results/ux: looked at, never compared, never committed). Then what matters more: after the sign-in the tapped thing is done.
import type { Page } from '@playwright/test';
import { test, expect, settled, type Phone, type Qa } from './fixtures';
import ru from '../src/lib/i18n/ru';

const s = (k: string) => (ru as unknown as Record<string, string>)[k];
const NOW = Date.UTC(2026, 10, 25, 5) / 1000; // the snap projects' clock
const IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 KBTUApp/4';

/** Bota, with no student in her: a guest. */
const guest = (qa: Qa) => qa.sql(`DELETE FROM students WHERE user_id = 3; DELETE FROM registrations WHERE user_id = 3; UPDATE users SET role = 'user' WHERE id = 3;`);
/** Microsoft said yes and its page is shut: the student ID is what is left. */
const microsoft = (qa: Qa) => qa.sql(`INSERT INTO meta (key, value) VALUES ('ms:3', json_object('oid', 'oid-bota', 'email', 'b_new@kbtu.kz', 'first', 'Bota', 'last', 'Testova', 'profile', json('{}'), 'at', ${NOW}));`);
const save = async (page: Page, step: string, theme: string) => {
  await page.waitForTimeout(900); // the sheet or the steps in place
  if (process.env.PW_WS) await page.screenshot({ path: `e2e/results/ux/first-${step}-${theme}.png`, animations: 'disabled' });
};
const tapGoing = async (page: Page) => {
  await page.getByRole('dialog').getByRole('button', { name: s('event.go'), exact: true }).click();
  await expect(page.getByRole('dialog', { name: s('cap.login') })).toBeVisible();
};
const mine = async (p: Phone) => (await p.api<{ my: { status: string } | null }>('/api/events/2')).my?.status ?? null;

test('the sheet, the student ID, and the event it was for', async ({ open, qa }, info) => {
  guest(qa);
  const p = await settled(await open('Bota')), { page } = p, theme = info.project.metadata.theme as string;
  await page.getByRole('button', { name: 'Board games night', exact: true }).first().click();
  await tapGoing(page);
  await save(page, 'sheet', theme);
  await p.look('sign-in');
  microsoft(qa);
  await page.goto(qa.link('Bota', { tgWebAppThemeParams: JSON.stringify(theme === 'dark' ? { bg_color: '#000000' } : { bg_color: '#ffffff' }), path: '/?back=1' })); // Microsoft's return is a new launch
  const id = page.getByLabel(s('login.sid')), submit = page.getByRole('button', { name: s('login.submit'), exact: true });
  await expect(id).toBeVisible();
  await save(page, 'id', theme);
  await id.fill('24\u0412031234');
  await save(page, 'id-wrong', theme);
  await p.look('student ID, a wrong letter');
  await expect(page.getByText(s('login.whyGo'))).toBeVisible();
  await expect(page.getByText(s('login.sidCyr'))).toBeVisible();
  await expect(submit).toBeDisabled();
  await id.fill('24B039876');
  await expect(page.getByText(s('login.sidCyr'))).toHaveCount(0);
  await submit.click();
  await expect.poll(() => mine(p)).toBe('going');
});

test("a link can't sign anyone up: a crafted verify_go_ only opens the event", async ({ open, qa }) => {
  guest(qa);
  const p = await open('Bota', { path: '/?startapp=verify_go_2' }), { page } = p;
  await expect(page.getByRole('dialog', { name: s('cap.login') })).toBeVisible();
  microsoft(qa);
  await page.goto(qa.link('Bota', { path: '/?back=1' }));
  await page.getByLabel(s('login.sid')).fill('24B039876');
  await page.getByRole('button', { name: s('login.submit'), exact: true }).click();
  await expect(page.getByRole('dialog').getByRole('button', { name: s('event.go'), exact: true })).toBeVisible();
  expect(await mine(p)).toBeNull();
});

test('a browser: confirmed in Telegram, back here the event is one tap away after a restart', async ({ page, qa }, info) => {
  guest(qa);
  const auth = new URLSearchParams(new URL(qa.link('Bota')).hash.slice(1)).get('tgWebAppData')!;
  await page.clock.install({ time: NOW * 1000 });
  await page.addInitScript(() => { localStorage.setItem('kb-open', '1'); localStorage.setItem('kb-install', '1'); localStorage.setItem('play.shown', String(Date.now())); localStorage.setItem('kb-lang', 'ru'); });
  await page.route('**/api/**', (route) => route.continue({ headers: { ...route.request().headers(), Authorization: `tma ${auth}` } }));
  await page.goto(qa.url);
  await page.getByRole('button', { name: 'Board games night', exact: true }).first().click();
  await tapGoing(page);
  await save(page, 'browser', info.project.metadata.theme as string);
  await expect(page.getByText(s('login.whyGo'))).toBeVisible();
  qa.sql(`INSERT INTO students (user_id, student_id, first_name, last_name, course, school, consent_version, consent_at, verified_at, synced_at)
    SELECT 3, '24B039876', 'Bota', 'Testova', 2, 'SITE', consent_version, ${NOW}, ${NOW}, ${NOW} FROM students WHERE user_id = 2;`);
  await page.goto(qa.url);
  await expect(page.getByRole('dialog').getByRole('button', { name: s('event.go'), exact: true })).toBeVisible();
});

for (const [where, ua] of [['tab', ''], ['app', IPHONE]] as const) test.describe(where, () => {
  if (ua) test.use({ userAgent: ua });
  test('the entrance and its wait for the bot', async ({ page, qa }, info) => {
    const theme = info.project.metadata.theme as string, nonce = '1'.padStart(32, '0');
    await page.addInitScript(() => { localStorage.setItem('kb-lang', 'ru'); window.open = () => ({ location: { replace() {} } }) as unknown as Window; });
    if (ua) await page.addInitScript(() => Object.assign(window, { kbNative: { v: 4, caps: [] }, webkit: { messageHandlers: { kb: { postMessage: async () => null } } } })); // the app's shell
    await page.route('https://telegram.org/**', (r) => r.fulfill({ contentType: 'text/javascript', body: '' }));
    await page.route('**/api/web/bot/start', (r) => r.fulfill({ json: { nonce, url: `https://t.me/example_bot?start=login_${nonce}` } }));
    await page.route('**/api/web/bot/finish', (r) => r.fulfill({ json: { pending: true } }));
    await page.goto(qa.url);
    const go = page.getByRole('button', { name: s('web.botOpen') }).or(page.getByRole('button', { name: /Telegram/ })).first();
    await expect(go).toBeVisible();
    await save(page, `entrance-${where}`, theme);
    await go.dispatchEvent('click');
    await expect(page.getByRole('status')).toBeVisible();
    await save(page, `waiting-${where}`, theme);
    await expect(page.getByRole('status')).toContainText(s(ua ? 'web.botWaiting' : 'web.botWaitingTab'));
    await page.getByRole('button', { name: s('web.pwOpen') }).scrollIntoViewIfNeeded();
    await save(page, `end-${where}`, theme);
  });
});
