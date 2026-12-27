// Made-up identities only. The normal matrix covers 320/375 px, both themes and both browser engines.
import { createHash } from 'node:crypto';
import { mkdirSync } from 'node:fs';
import type { Page } from '@playwright/test';
import { test, expect } from './fixtures';
import staff from '../src/lib/i18n/staff.ru';
import en from '../src/lib/i18n/en';
import ru from '../src/lib/i18n/ru';

test.use({ qaArgs: ['--mc', '--now', '1797318000'] }); // December 15, 2026, Almaty

test('the SMP event sheet opens registration in the app and shows its resource buttons', async ({ page, open, qa }) => {
  qa.sql(`UPDATE events SET title = 'KBTU SMP event', place = 'Minecraft', place_url = NULL,
    external_url = 'https://kbtu.sow.kz/?startapp=mc',
    description = 'Play survival together.' || char(10) || 'https://discord.gg/example' || char(10) || 'https://docs.google.com/document/d/example'
    WHERE id = 1;`);
  await page.clock.setFixedTime(new Date(1797318000 * 1000));
  const phone = await open('Ali', { path: '/?startapp=ev_1' });
  await page.bringToFront();
  const register = page.getByRole('button', { name: ru['event.register'], exact: true });
  const discord = page.getByRole('button', { name: ru['event.discordServer'], exact: true });
  await expect(register).toBeVisible();
  await expect(discord).toBeVisible();
  await expect(page.getByRole('button', { name: ru['event.doc'], exact: true })).toBeVisible();
  await expect(page.getByText(ru['event.route'], { exact: true })).toHaveCount(0);
  await discord.scrollIntoViewIfNeeded();
  await phone.look('SMP event card');
  const url = page.url();
  await register.click();
  await expect(page.getByLabel(ru['mc.nick'], { exact: true })).toBeVisible();
  await expect(page).toHaveURL(url);
  await expectNoExternalOpen(page);
});

test('the Afisha feed opens the same SMP form from the app bot link', async ({ page, open, qa }) => {
  qa.sql(`UPDATE events SET title = 'KBTU SMP event', place = 'Minecraft', place_url = NULL,
    external_url = 'https://t.me/KBTUappBot?startapp=mc' WHERE id = 1;`);
  await page.clock.setFixedTime(new Date(1797318000 * 1000));
  await open('Ali', { path: '/?startapp=feed' });
  await page.bringToFront();
  const feed = page.getByRole('dialog', { name: ru['page.feed'] });
  await feed.getByRole('button', { name: ru['event.register'], exact: true }).click();
  await expect(page.getByLabel(ru['mc.nick'], { exact: true })).toBeVisible();
  await expectNoExternalOpen(page);
});

async function expectNoExternalOpen(page: Page) {
  const opened = await page.evaluate(() => (window as unknown as { __tg: { events: [string, unknown][] } }).__tg.events
    .filter(([type]) => type === 'web_app_open_link' || type === 'web_app_open_tg_link'));
  expect(opened).toEqual([]);
}

// The sheet's states as pictures for a person to look at, both themes (e2e/results/mc, CI's artifact `mc-<n>`): nothing compared
const OUT = 'e2e/results/mc';
async function shot(page: Page, name: string) {
  mkdirSync(OUT, { recursive: true });
  const was = await page.evaluate(() => document.documentElement.dataset.theme!);
  for (const theme of ['dark', 'light']) {
    await page.evaluate((x) => { document.documentElement.dataset.theme = x; }, theme);
    await page.screenshot({ path: `${OUT}/${name}-${theme}.png`, animations: 'disabled' });
  }
  await page.evaluate((x) => { document.documentElement.dataset.theme = x; }, was);
}

// qa.py's people speak Russian in Telegram
test('open SMP deep link, apply, see the code, edit and withdraw', async ({ open }) => {
  const phone = await open('Ali', { path: '/?startapp=mc' });
  const { page } = phone;
  await page.bringToFront(); // animations and requestAnimationFrame need a visible page
  await expect(page.getByLabel(ru['mc.nick'], { exact: true })).toBeVisible();
  await phone.look('SMP form');
  await shot(page, 'form');
  await page.getByLabel(ru['mc.nick'], { exact: true }).fill('Test_Player');
  await page.getByLabel(ru['mc.discord'], { exact: true }).fill('test.player');
  await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur()); // the keyboard put away, as a phone's Done does: the sheet settles before the next tap
  await page.getByRole('checkbox', { name: ru['mc.readRules'] }).check();
  await page.getByRole('checkbox', { name: ru['mc.consent'] }).check();
  await page.getByRole('button', { name: ru['mc.apply'], exact: true }).click();
  const code = page.getByLabel(ru['mc.code'], { exact: true });
  await expect(code).toHaveText(/^[A-Z2-9]{10}$/);
  const original = await code.textContent();
  await phone.look('SMP join code');
  await shot(page, 'submitted');
  // the organizer's side: Dana runs the club that hosts the server
  const dana = await open('Dana');
  await dana.page.bringToFront();
  await dana.page.getByRole('navigation', { name: ru['nav.label'] }).getByRole('button', { name: ru['page.clubs'] }).click();
  await dana.page.getByRole('button', { name: /^Open Mic Club\b/ }).first().click();
  await dana.page.getByRole('button', { name: 'KBTU SMP' }).click();
  await expect(dana.page.getByText('Test_Player')).toBeVisible();
  await dana.page.getByRole('button', { name: staff['mc.syncNew'], exact: true }).click();
  await expect(dana.page.getByText(staff['mc.syncOnce'])).toBeVisible();
  await shot(dana.page, 'organizer');
  // a graduate has no account: the team adds the nick, a taken one is refused, and takes it off again
  const add = dana.page.getByRole('button', { name: staff['mc.gradAdd'], exact: true });
  const nick = dana.page.getByRole('textbox', { name: staff['mc.gradAdd'], exact: true });
  const ok = dana.page.getByRole('dialog').getByRole('button', { name: ru['crew.add'], exact: true });
  dana.allow(/\/api\/mc\/grads 409/);
  dana.allow(/status of 409/);
  await add.click();
  await nick.fill('test_player');
  await ok.click();
  await expect(dana.page.getByText(ru['mc.taken'])).toBeVisible();
  await expect(nick).toHaveCount(0);
  await add.click();
  await expect(nick).toHaveValue('test_player'); // there to correct
  await nick.fill('Old_Miner');
  await expect(dana.page.getByText(ru['mc.taken'])).toHaveCount(0); // the toast gone
  await shot(dana.page, 'grad-add');
  await dana.look('SMP graduate prompt');
  await ok.click();
  await expect(dana.page.getByText('Old_Miner', { exact: true })).toBeVisible();
  await expect(nick).toHaveCount(0);
  await dana.page.getByText(staff['mc.gradNote']).scrollIntoViewIfNeeded();
  await dana.look('SMP graduates');
  await shot(dana.page, 'grad-list');
  await dana.page.getByRole('button', { name: `${staff['mc.gradRemove']}: Old_Miner`, exact: true }).click();
  await dana.page.getByRole('alertdialog').getByRole('button', { name: staff['mc.gradRemove'], exact: true }).click();
  await expect(dana.page.getByText('Old_Miner', { exact: true })).toHaveCount(0);
  await page.bringToFront();
  await page.getByRole('button', { name: ru['mc.edit'], exact: true }).click();
  await page.getByLabel(ru['mc.discord'], { exact: true }).fill('test.updated');
  await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur()); // the keyboard put away, as a phone's Done does: the sheet settles before the next tap
  await page.getByRole('checkbox', { name: ru['mc.readRules'] }).check();
  await page.getByRole('checkbox', { name: ru['mc.consent'] }).check();
  await page.getByRole('button', { name: ru['common.save'], exact: true }).click();
  await expect(page.getByLabel(ru['mc.discord'], { exact: true })).toHaveCount(0);
  await expect(code).toHaveText(original!);
  await page.getByRole('button', { name: ru['mc.withdraw'], exact: true }).click();
  // the confirm, not the page's own same-named button: a click holds the element it first found, and the alert
  // mounts a moment after the tap, so `.last()` could grab the page's button and wait under the alert's dim forever
  await page.getByRole('alertdialog').getByRole('button', { name: ru['mc.withdraw'], exact: true }).click();
  await expect(code).toHaveCount(0);
  await expect(page.getByLabel(ru['mc.nick'], { exact: true })).toBeVisible();
});


test('a browser link goes to the Telegram mini app signed out, and opens the form signed in', async ({ page, context, qa, browserName }, info) => {
  test.skip(browserName === 'webkit', 'WebKit refuses __Host- cookies on the plain HTTP QA origin');
  const theme = info.project.metadata.theme as string;
  await page.addInitScript(({ theme }) => {
    localStorage.setItem('kb-lang', 'en'); localStorage.setItem('kb-theme', theme);
    localStorage.setItem('kb-install', '1'); localStorage.setItem('kb-push-offered', '1');
  }, { theme });
  // signed out in a plain browser: the link hands over to the Telegram mini app on the same form
  let toTelegram = '';
  await page.route('https://t.me/**', (r) => { toTelegram = r.request().url(); return r.fulfill({ body: 'telegram' }); });
  await page.goto(`${qa.url}/?startapp=mc`);
  await expect.poll(() => toTelegram).toMatch(/^https:\/\/t\.me\/[A-Za-z0-9_]+\?startapp=mc$/);
  // The sign-in completes as qa.py's made-up verified Ali. No production token or identity is used.
  const token = 'ab'.repeat(32), hash = createHash('sha256').update(Buffer.from(token, 'hex')).digest('hex');
  qa.sql(`INSERT INTO web_sessions (digest, user_id, created_at, last_used_at) VALUES (X'${hash}', 2, 1797318000, 1797318000);`);
  await context.addCookies([{ name: '__Host-kb-session', value: token, domain: new URL(qa.url).hostname, path: '/', secure: true, httpOnly: true, sameSite: 'Lax' }]);
  await page.goto(`${qa.url}/?startapp=mc`);
  // qa's DOMAIN is the production host, so a browser write from 127.0.0.1 fails the origin check (web-reviewer-login):
  // the apply flow is the Telegram test's and the server tests'; here the link only has to survive the sign-in
  await expect(page.getByLabel(en['mc.nick'], { exact: true })).toBeVisible();
});
