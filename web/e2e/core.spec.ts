// The flows a student lives on that no other spec walked end to end through the real server: signing in, a paid ticket
// with a real receipt upload, their profile as others see it, finding a room on the map, and a notification turned off.
// The rest of the ten (an event's sign-up, the door, the forum, a club's round, settings) are in student, door, forum,
// clubs and settings.spec.ts. Each test here fails if a student could no longer do the thing.
import { readFileSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
import { resolve } from 'node:path';
import type { Page } from '@playwright/test';
import { test, expect, mapItem, reload, type Phone, type Qa } from './fixtures';
import ru, { type Key } from '../src/lib/i18n/ru';

const tr = (k: Key) => (ru[k] as string).replace(/­/g, ''); // soft hyphens aren't in the accessible names
const esc = (x: string) => x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const nav = (page: Page) => page.getByRole('navigation', { name: tr('nav.label') });

/** read the server's database (what the bot will send lives there, not in any screen) */
function rows<T = Record<string, unknown>>(qa: Qa, sql: string): T[] {
  const r = spawnSync(process.env.QA_PYTHON || 'python3', ['-c',
    'import json, sqlite3, sys; c = sqlite3.connect(sys.argv[1]); c.row_factory = sqlite3.Row; print(json.dumps([dict(x) for x in c.execute(sys.stdin.read())]))', qa.db],
  { input: sql, encoding: 'utf8' });
  if (r.status) throw new Error(r.stderr);
  return JSON.parse(r.stdout) as T[];
}

/** Profile -> Settings -> one of its pages */
async function settingsPage(p: Phone, k: Key) {
  await nav(p.page).getByRole('button', { name: tr('tab.profile'), exact: true }).click();
  await p.page.getByRole('button', { name: tr('me.settings'), exact: true }).click();
  const list = p.page.getByRole('region', { name: tr('me.settings'), exact: true });
  await list.getByRole('button', { name: new RegExp(`^${esc(tr(k))}`) }).click();
  const page = p.page.getByRole('region', { name: tr(k), exact: true });
  await expect(page).toBeVisible();
  return page;
}

test('sign-in: the Telegram link opens the app as that student, and a forged one is refused', async ({ open, qa, page }) => {
  const ali = await open('Ali');
  await nav(page).getByRole('button', { name: tr('tab.profile'), exact: true }).click();
  const name = page.locator('.nm').first();
  await expect(name).toHaveText('Ali N'); // first name and initial, as everywhere in the app
  await ali.look('signed in as Ali');

  // Ali's signed data with Dana's Telegram id put in: the signature no longer matches, nobody is signed in
  const data = new URLSearchParams(new URLSearchParams(qa.link('Ali').split('#')[1]).get('tgWebAppData')!);
  data.set('user', data.get('user')!.replace('"id":1002', '"id":1001'));
  expect(data.get('user')).toContain('"id":1001');
  const forged = await page.request.fetch(`${qa.url}/api/me`, { headers: { Authorization: `tma ${data}` } });
  expect(forged.status()).toBe(403);
  expect(await forged.json()).toMatchObject({ error: 'forbidden', message: 'init_data' });
});

test('a paid ticket: the receipt uploaded from the phone, the ticket, the organiser accepts it', async ({ open, qa }) => {
  const ali = await open('Ali');
  const { page } = ali;
  await page.getByRole('button', { name: 'Open Mic: stand-up and music', exact: true }).first().click();
  const ev = page.getByRole('dialog', { name: tr('cap.event') });
  await ev.getByRole('button', { name: new RegExp(`^${esc(tr('event.goPrice').split('{')[0])}`) }).click();
  const pay = page.getByRole('dialog', { name: tr('pay.title') });
  await expect(pay.getByText('Arman A.')).toBeVisible();
  expect((await ali.api<{ my: { status: string } }>('/api/events/1')).my.status).toBe('hold');

  // a photo of the receipt, through the real upload (no stand-in server): the seat becomes a ticket at once. The e2e
  // machine has no Kazakh/Russian OCR, so the server says so and the organiser checks the payment by hand, as in prod
  // when OCR is down.
  const upload = page.waitForResponse((r) => new URL(r.url()).pathname === '/api/events/1/receipt');
  await pay.locator('input[type=file]').setInputFiles({ name: 'kaspi.png', mimeType: 'image/png', buffer: readFileSync(resolve(import.meta.dirname, '../public/icon-512.png')) });
  expect((await upload).status(), 'the receipt was taken').toBe(200);
  type My = { my: { status: string; receipt: string; receiptFlags: string[]; ticketCode: string | null } };
  const after = (await ali.api<My>('/api/events/1')).my;
  expect(after).toMatchObject({ status: 'going', receipt: 'accepted', receiptFlags: ['ocr_unavailable'] });
  expect(after.ticketCode).toBeTruthy();
  const doubt = page.getByRole('dialog', { name: tr('pay.doubtTitle') });
  await expect(doubt.getByText(tr('rc.flag.ocr_unavailable'))).toBeVisible();
  await ali.look('receipt waits for the organiser');
  await doubt.getByRole('button', { name: tr('pay.keep'), exact: true }).click();
  const ticket = page.getByRole('group', { name: tr('event.ticket') });
  await expect(ticket.getByText(tr('tk.code'), { exact: true })).toBeVisible();

  // the club looks at its Kaspi history and accepts it (Studio's "Check receipts": its own spec covers the screen)
  const [{ id }] = rows<{ id: number }>(qa, 'SELECT c.id FROM receipts c JOIN registrations r ON r.id = c.registration_id WHERE r.event_id = 1 AND r.user_id = 2');
  const dana = await open('Dana');
  await dana.api(`/api/receipts/${id}/review`, { reject: false });
  expect((await ali.api<My>('/api/events/1')).my).toMatchObject({ status: 'going', receipt: 'accepted', receiptFlags: [] });

  // Ali's ticket from the bot's button: valid, no "receipt flagged" on it any more
  const mine = await open('Ali', { path: '/?startapp=tk_1' });
  const again = mine.page.getByRole('group', { name: tr('event.ticket') });
  await expect(again.getByText(tr('tk.code'), { exact: true })).toBeVisible();
  await expect(mine.page.getByRole('button', { name: tr('tk.receiptDoubt') })).toHaveCount(0);
  await mine.look('ticket after the organiser accepted');
});

test("the bot's reminder of an appointment opens the booked hour", async ({ open, page }) => {
  await page.route((u) => u.pathname === '/api/me', async (route) => {
    if (route.request().method() !== 'GET') return route.continue();
    const r = await route.fetch();
    await route.fulfill({ response: r, json: { ...(await r.json()), psych: true } });
  });
  await page.route((u) => u.pathname === '/api/slots', (route) => route.fulfill({ json: { booked: Math.floor(Date.now() / 1000) + 3600 } }));
  await open('Ali', { path: '/?startapp=slot' });
  await expect(page.getByRole('button', { name: tr('psy.forget'), exact: true })).toBeVisible();
});

test('profile: my week and the psychologist, a tap each; no week yet, the same row says how to add it', async ({ open, page, qa }) => {
  await page.route((u) => u.pathname === '/api/me', async (route) => {
    if (route.request().method() !== 'GET') return route.continue();
    const r = await route.fetch();
    await route.fulfill({ response: r, json: { ...(await r.json()), psych: true } });
  });
  await page.route((u) => u.pathname === '/api/slots', (route) => route.fulfill({ json: { booked: Math.floor(Date.now() / 1000) + 3600 } }));
  const ali = await open('Ali');
  await nav(page).getByRole('button', { name: tr('tab.profile'), exact: true }).click();
  await page.getByRole('button', { name: tr('as.psych'), exact: true }).click();
  await expect(page.getByRole('button', { name: tr('psy.forget'), exact: true })).toBeVisible();
  await ali.back.press();
  await page.getByRole('button', { name: tr('set.schedule'), exact: true }).click();
  const week = page.getByRole('dialog', { name: tr('sched.weekTitle'), exact: true });
  await expect(week.getByRole('button', { name: tr('sched.update'), exact: true })).toBeVisible();
  await expect(week.getByRole('button', { name: tr('sched.del'), exact: true })).toBeVisible();
  qa.sql('DELETE FROM schedule_classes WHERE user_id = 2');
  await reload(page);
  await nav(page).getByRole('button', { name: tr('tab.profile'), exact: true }).click();
  await page.getByRole('button', { name: tr('set.schedule'), exact: true }).click();
  await expect(page.getByRole('dialog', { name: tr('sched.howTitle'), exact: true })).toBeVisible();
});

test('settings: what is about the app is there, not on Profile: feedback and who made it', async ({ open, page }) => {
  const ali = await open('Ali');
  await nav(page).getByRole('button', { name: tr('tab.profile'), exact: true }).click();
  await expect(page.getByRole('button', { name: tr('set.schedule'), exact: true })).toBeVisible();
  const row = (k: Key) => page.getByRole('button', { name: new RegExp(`^${esc(tr(k))}`) });
  await expect(row('fb.title')).toHaveCount(0);
  await expect(row('cr.title')).toHaveCount(0);
  await page.getByRole('button', { name: tr('me.settings'), exact: true }).click();
  await row('cr.title').click();
  await expect(page.getByRole('region', { name: tr('cr.title') })).toBeVisible();
  await ali.back.press();
  await row('fb.title').click();
  await expect(page.getByRole('dialog', { name: tr('cap.feedback'), exact: true })).toBeVisible();
});

test('profile: a bio written in About me shows on my profile after a relaunch', async ({ open, page }) => {
  const BIO = 'Second year at SITE, chess on Fridays';
  const ali = await open('Ali');
  const about = await settingsPage(ali, 'set.aboutMe');
  await about.getByRole('button', { name: new RegExp(`^${esc(tr('look.bio'))}`) }).click();
  const ask = page.getByRole('dialog').filter({ has: page.getByRole('heading', { name: tr('look.bio'), exact: true }) }); // the question sheet, its title the field's
  const field = ask.getByRole('textbox', { name: tr('look.bio') });
  await field.click(); // as a hand does: an iPhone's keyboard is on its way, the sheet stands above it when Save is pressed
  await field.fill(BIO);
  await ask.getByRole('button', { name: tr('common.save'), exact: true }).click({ delay: 300 }); // a press lasts: nothing may slide from under it
  await expect(ask).toBeHidden();
  await expect(about.getByText(BIO)).toBeVisible();
  await expect.poll(async () => (await ali.api<{ bio: string }>('/api/me')).bio).toBe(BIO);

  await reload(page);
  await nav(page).getByRole('button', { name: tr('tab.profile'), exact: true }).click();
  await expect(page.getByText(BIO, { exact: true }).first()).toBeVisible();
  await ali.look('my profile with a bio');
});

test('profile: a friend sees my bio', async ({ open, qa }) => {
  const BIO = 'Second year at SITE, chess on Fridays';
  qa.sql(`UPDATE users SET bio = '${BIO}' WHERE id = 2`);
  // Dana, his friend, opens him from the event they are both on
  const dana = await open('Dana');
  // (its card at the top, a chunk of its own: before it is in, the first such button is the list's row, whose middle is the room's own button)
  await dana.page.locator('.heroes').getByRole('button', { name: 'Board games night', exact: true }).click();
  await dana.page.getByRole('dialog', { name: tr('cap.event') }).getByRole('button', { name: 'Ali N', exact: true }).click();
  await expect(dana.page.getByRole('dialog', { name: tr('cap.person') }).getByText(BIO, { exact: true })).toBeVisible();
  await dana.look('Ali\'s profile with his bio');
});

test('map search: a room number typed on the keypad lands on its floor and card', async ({ open }) => {
  const ali = await open('Ali');
  const { page } = ali;
  await page.route('**/api/map/rooms', (r) => r.fulfill({ json: { updated: '', rooms: {} } })); // qa has no timetable
  await (await mapItem(page, tr('map.open'))).click();
  const floors = page.getByRole('group', { name: tr('map.floors') });
  const third = floors.getByRole('button', { name: tr('route.floor').replace('{n}', '3'), exact: true });
  await expect(third).toHaveAttribute('aria-pressed', 'false'); // it opens on the 1st

  await page.getByRole('button', { name: tr('map.find') }).click();
  const pad = page.getByRole('dialog', { name: tr('pad.findTitle') });
  for (const k of '305') await page.locator('.pad').getByRole('button', { name: k, exact: true }).click();
  await pad.getByRole('button', { name: tr('pad.find'), exact: true }).click();
  await expect(pad).toBeHidden();
  const card = page.getByRole('button', { name: tr('map.other') });
  await expect(card).toContainText(tr('map.roomTitle').replace('{room}', '305'));
  await expect(third).toHaveAttribute('aria-pressed', 'true');
  await expect(page.getByRole('button', { name: tr('map.routeHere') })).toBeVisible();
  await ali.look('room 305 found');
});

test('map search by keyboard: focus goes into the keypad, its keys type once each, Tab stays in it, the card takes the focus', async ({ open }) => {
  const ali = await open('Ali');
  const { page } = ali;
  await page.route('**/api/map/rooms', (r) => r.fulfill({ json: { updated: '', rooms: {} } })); // qa has no timetable
  await (await mapItem(page, tr('map.open'))).click();
  const find = page.getByRole('button', { name: tr('map.find') });
  await find.focus();
  await page.keyboard.press('Enter');
  const pad = page.getByRole('dialog', { name: tr('pad.findTitle') });
  await expect(pad).toBeFocused();
  await page.keyboard.press('Shift+Tab'); // round to its last control, never the map behind
  expect(await pad.evaluate((el) => el.contains(document.activeElement))).toBe(true);
  await pad.getByRole('button', { name: tr('common.close'), exact: true }).press('Enter');
  await expect(pad).toBeHidden();
  await expect(find).toBeFocused();

  await page.keyboard.press('Enter');
  const key = (k: string) => page.locator('.pad').getByRole('button', { name: k, exact: true });
  await key('3').press('Enter');
  await key('0').press('Space');
  await key('5').click(); // a finger's press and its click are one digit
  await expect(pad.getByRole('status')).toHaveText('305');
  await pad.getByRole('button', { name: tr('pad.find'), exact: true }).press('Enter');
  await expect(pad).toBeHidden();
  await expect(page.locator('.msheet')).toBeFocused();
});

test('notifications off: the reminder switch stops the bot\'s reminders and stays off', async ({ open, qa, page }) => {
  const ali = await open('Ali');
  const reminders = () => rows(qa, "SELECT id FROM bot_outbox WHERE user_id = 2 AND kind = 'remind_2h' AND sent_at IS NULL").length;
  const signUpAgain = async () => { // Board games night (event 2), tomorrow evening: Ali is going (qa.py)
    await ali.api('/api/events/2/registration', undefined, 'DELETE');
    await ali.api('/api/events/2/registration', {});
  };
  await signUpAgain();
  expect(reminders(), 'with reminders on, a sign-up queues one').toBe(1);

  const sw = (region: ReturnType<Page['getByRole']>) => region.getByRole('switch', { name: tr('set.remind'), exact: true });
  let notify = await settingsPage(ali, 'me.notifications');
  await expect(sw(notify)).toBeChecked();
  await sw(notify).locator('xpath=..').click(); // where a finger lands: the row's label over the input
  await expect(sw(notify)).not.toBeChecked();
  await expect.poll(async () => (await ali.api<{ settings: { nRemind: boolean } }>('/api/me')).settings.nRemind).toBe(false);
  expect(reminders(), 'the queued reminder is dropped').toBe(0);
  await ali.look('reminders off');

  // a relaunch shows it off, and a new sign-up queues nothing
  await reload(page);
  notify = await settingsPage(ali, 'me.notifications');
  await expect(sw(notify)).not.toBeChecked();
  await signUpAgain();
  expect(reminders(), 'off: no reminder for a new sign-up').toBe(0);

  // and on again re-arms the reminder for the event he's going to
  await sw(notify).locator('xpath=..').click();
  await expect(sw(notify)).toBeChecked();
  await expect.poll(reminders).toBe(1);
});
