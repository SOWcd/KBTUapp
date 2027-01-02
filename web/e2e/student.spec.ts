// A student's own path through events: the Afisha from the last launch's copy, a free event's sign-up, ticket and
// cancel, and a paid event through a flagged Kaspi receipt sent to the bot.
import type { Page } from '@playwright/test';
import { test, expect, reload } from './fixtures';
import ru from '../src/lib/i18n/ru';

type Key = keyof typeof ru;
const s = (k: Key) => ru[k] as string;
/** a string's words before its first {hole}: "Go · {price}" matches whatever the price */
const lead = (k: Key) => s(k).split('{')[0];
const esc = (x: string) => x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

const FREE = 'Board games night', PAID = 'Open Mic: stand-up and music';

const sheet = (page: Page, title: Key) => page.getByRole('dialog', { name: s(title) });
// an event shows twice on the Afisha (the hero up top and its day's row): the first is the hero
const card = (page: Page, title: string) => page.getByRole('button', { name: title, exact: true }).first();

/** A launch without a link may first offer the home-screen icon or celebrate a new award (App.svelte's launch moments):
 *  whenever one stands in the way, the person puts it aside the way they would */
async function asideLaunchMoments(page: Page) {
  await page.addLocatorHandler(page.getByRole('dialog', { name: s('inst.title') }), async (d) => {
    await d.getByRole('button', { name: s('inst.later'), exact: true }).click(); // enabled after its short hold
  });
  // Back closes it (the app's only way out of a full-screen overlay): Telegram's back_button_pressed
  await page.addLocatorHandler(page.getByText(s('unlock.kicker'), { exact: true }).first(), async () => {
    await page.evaluate(() => (window as unknown as { Telegram: { WebView: { receiveEvent: (e: string) => void } } }).Telegram.WebView.receiveEvent('back_button_pressed'));
  });
}

test('the Afisha shows the last launch at once, no spinner, while the server answers', async ({ open }) => {
  const ali = await open('Ali');
  await asideLaunchMoments(ali.page);
  const { page } = ali;
  await expect(card(page, FREE)).toBeVisible();
  await ali.look('afisha first launch');
  // the copy for the next launch is written when the app is idle
  await expect.poll(() => page.evaluate(() => Object.keys(localStorage).some((k) => k.endsWith('snapshot')))).toBe(true);

  // the next launch: the events list request is held until the screen has been checked
  let release!: () => void;
  const held = new Promise<void>((r) => { release = r; });
  let asked = false;
  await page.route((u) => u.pathname === '/api/events', async (route) => { asked = true; await held; await route.continue(); });
  await reload(page);
  await expect(card(page, FREE)).toBeVisible();
  await expect(card(page, PAID)).toBeVisible();
  expect(asked, 'the app asked the server for fresh events').toBe(true);
  await expect(page.locator('[aria-busy="true"]'), 'no loading placeholder').toHaveCount(0);
  await ali.look('afisha from the last launch');
  const fresh = page.waitForResponse((r) => new URL(r.url()).pathname === '/api/events');
  release();
  await fresh;
  await expect(card(page, FREE)).toBeVisible();
});

test('a free event: sign up, the ticket, cancel, sign up again', async ({ open }) => {
  const ali = await open('Ali');
  await asideLaunchMoments(ali.page);
  const { page } = ali;
  // the seed has Ali going already: start him from no sign-up (what another device of his would do)
  await ali.api('/api/events/2/registration', undefined, 'DELETE');
  await reload(page);

  await card(page, FREE).click();
  const ev = sheet(page, 'cap.event');
  await expect(ev.getByText(FREE).first()).toBeVisible();
  expect(await ali.back.shown(), 'Back shows over a sheet').toBe(true);
  const go = ev.getByRole('button', { name: s('event.go'), exact: true });
  await expect(go).toBeVisible();
  await ali.look('free event sheet');

  // sign up: the ticket in place of the button, at once
  await go.click();
  const ticketBtn = ev.getByRole('button', { name: s('event.ticket'), exact: true });
  await expect(ticketBtn).toBeVisible();
  await ali.look('signed up');

  // the ticket itself, with its code
  await ticketBtn.click();
  const ticket = page.getByRole('group', { name: s('event.ticket') });
  await expect(ticket).toBeVisible();
  await expect(ticket.getByText(s('tk.code'), { exact: true })).toBeVisible();
  await ali.look('ticket');
  // the server has it too
  const reg = await ali.api<{ my: { status: string; ticketCode: string | null } | null }>('/api/events/2');
  expect(reg.my?.status).toBe('going');
  expect(reg.my?.ticketCode).toBeTruthy();

  // cancel from the ticket, confirmed
  await page.getByRole('button', { name: s('event.cancelReg'), exact: true }).click();
  const confirm = page.getByRole('button', { name: s('tk.cancelGo'), exact: true });
  await expect(confirm).toBeVisible();
  await ali.look('cancel asked');
  await confirm.click();
  await expect(ticket).toBeHidden();
  // back on the event (or the Afisha under it): "Going" again
  await expect(page.getByRole('button', { name: s('event.go'), exact: true }).first()).toBeVisible();
  await ali.look('cancelled');
  await expect.poll(async () => (await ali.api<{ my: { status: string } | null }>('/api/events/2')).my?.status).not.toBe('going');

  // close what is open with Telegram's Back until the Afisha shows, then sign up again from its card
  for (let n = await page.getByRole('dialog').count(); n > 0; n--) {
    await ali.back.press();
    await expect(page.getByRole('dialog')).toHaveCount(n - 1);
  }
  await expect(page.getByRole('dialog')).toHaveCount(0);
  expect(await ali.back.shown(), 'no Back on the Afisha').toBe(false);
  await card(page, FREE).click();
  await ev.getByRole('button', { name: s('event.go'), exact: true }).click();
  await expect(ev.getByRole('button', { name: s('event.ticket'), exact: true })).toBeVisible();
  await expect.poll(async () => (await ali.api<{ my: { status: string } | null }>('/api/events/2')).my?.status).toBe('going');
  await ali.back.press();
  await expect(ev).toBeHidden();
  // the Afisha's hero (my next event) has the ticket too
  const hero = card(page, FREE).locator('..');
  await expect(hero.getByRole('button', { name: s('event.ticket'), exact: true })).toBeVisible();
  await ali.look('afisha with the ticket');
});

test('"In a row": the round button never gives a place up, and signs up only while sign-up is open', async ({ open, qa }) => {
  const ali = await open('Ali', { path: '/?startapp=feed' }); // the seed: Ali goes to event 2
  const { page } = ali, feed = page.getByRole('dialog', { name: s('page.feed'), exact: true });
  const mutations: string[] = [];
  page.on('request', (r) => { if (/^\/api\/events\/\d+\/registration$/.test(new URL(r.url()).pathname)) mutations.push(r.method()); });
  const round = (title: string) => feed.getByRole('button', { name: title, exact: true }).locator('.side .go');
  // a ticket: the event opens, the ticket stays
  await round(FREE).click();
  await expect(sheet(page, 'cap.event').getByRole('button', { name: s('event.ticket'), exact: true })).toBeVisible();
  await ali.back.press();
  await expect(sheet(page, 'cap.event')).toHaveCount(0);
  // a held seat: the event offers to pay
  await ali.api('/api/events/1/registration', {}, 'POST');
  await reload(page);
  await round(PAID).click();
  await expect(sheet(page, 'cap.event').getByRole('button', { name: new RegExp(`^${esc(lead('event.pay'))}`) })).toBeVisible();
  expect(mutations.filter((m) => m === 'DELETE')).toEqual([]);
  // sign-up closed: the event says so, nothing is sent
  await ali.api('/api/events/2/registration', undefined, 'DELETE');
  qa.sql('UPDATE events SET reg_until = 1 WHERE id = 2;');
  await reload(page);
  mutations.length = 0;
  await round(FREE).click();
  await expect(sheet(page, 'cap.event').getByRole('button', { name: s('event.regClosed'), exact: true })).toBeVisible();
  expect(mutations).toEqual([]);
});

test('a plain venue name opens 2GIS from the hero, timeline, event and ticket', async ({ open }) => {
  const dana = await open('Dana');
  await dana.api('/api/events/2/place', { place: 'PlatformA' });
  const ali = await open('Ali', { path: '/?ux=0' }); // the old list's hero and timeline
  const { page } = ali;
  const links = () => page.evaluate(() => (window as unknown as { __tg: { events: [string, { url?: string }][] } }).__tg.events
    .filter(([type, data]) => type === 'web_app_open_link' && data.url === 'https://2gis.kz/almaty/search/PlatformA').length);
  const where = { name: 'PlatformA', exact: true };
  const hero = page.locator('.hero').filter({ has: page.getByRole('button', { name: FREE, exact: true }) });
  const row = page.locator('.day .row').filter({ has: page.getByRole('button', { name: FREE, exact: true }) });
  const ev = sheet(page, 'cap.event');

  await hero.getByRole('button', where).click();
  await expect.poll(links).toBe(1);
  await ali.look('venue in the hero');
  await row.getByRole('button', where).click();
  await expect.poll(links).toBe(2);
  await ali.look('venue in the timeline');
  // the row's own tap by its poster: its middle is the venue's link now
  await row.getByRole('button', { name: FREE, exact: true }).click({ position: { x: 24, y: 24 } });
  await ev.getByRole('button', { name: new RegExp('^PlatformA') }).click();
  await expect.poll(links).toBe(3);
  await ali.look('venue in the event');
  await ev.getByRole('button', { name: s('event.ticket'), exact: true }).click();
  await page.getByRole('group', { name: s('event.ticket') }).getByRole('button', where).click();
  await expect.poll(links).toBe(4);
  await ali.look('venue in the ticket');
});

test('a paid hold expires in the open sheet, Release never reserves it again, then a flagged receipt comes by the bot', async ({ open, qa }) => {
  const ali = await open('Ali');
  await asideLaunchMoments(ali.page);
  const { page } = ali;
  await page.clock.install();
  await reload(page);
  await card(page, PAID).click();
  const ev = sheet(page, 'cap.event');
  const go = ev.getByRole('button', { name: new RegExp(`^${esc(lead('event.goPrice'))}`) });
  await expect(go).toBeVisible();
  await ali.look('paid event sheet');

  await go.click();
  const pay = sheet(page, 'pay.title');
  await expect(pay).toBeVisible();
  await expect(pay.getByText('Arman A.')).toBeVisible(); // who to pay, from the event
  await expect(pay.getByText(s('pay.to'), { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: s('pay.upload') })).toBeVisible();
  await ali.look('kaspi receipt step');
  // the seat is held on the server until the receipt comes
  expect((await ali.api<{ my: { status: string } | null }>('/api/events/1')).my?.status).toBe('hold');

  // The open sheet must notice the deadline without another tap or a server refresh.
  await page.clock.fastForward(31 * 60_000);
  await expect(pay.getByText(s('pay.expired'), { exact: true })).toBeVisible();
  // the phone's clock only warns: the upload stays open until the server says the hold is gone
  await expect(pay.getByRole('button', { name: s('pay.upload'), exact: true })).toBeEnabled();
  // The server's next read sweeps the hold; returning to the sheet publishes that cancelled card.
  qa.sql("UPDATE registrations SET hold_until = 1 WHERE event_id = 1 AND status = 'hold'");
  const refreshed = page.waitForResponse((r) => new URL(r.url()).pathname === '/api/events/1');
  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
  expect((await (await refreshed).json()).my.status).toBe('cancelled');
  await expect(page.getByRole('dialog', { name: s('cap.event'), includeHidden: true })
    .getByRole('button', { name: new RegExp(`^${esc(lead('event.goPrice'))}`), includeHidden: true })).toHaveCount(1);
  // the server's cancellation swaps the receipt upload for a fresh "going" (a new hold), so no receipt lands on a lost seat
  await expect(pay.getByRole('button', { name: s('pay.upload'), exact: true })).toHaveCount(0);
  await expect(pay.getByRole('button', { name: s('pay.again'), exact: true })).toBeEnabled();
  // nothing to pay for or let go any more: no payee to transfer money to, no Release
  await expect(pay.getByText('Arman A.')).toHaveCount(0);
  await expect(pay.getByRole('button', { name: s('pay.release'), exact: true })).toHaveCount(0);
  await ali.back.press();
  await expect(pay).toBeHidden();
  await go.click();
  await expect(pay).toBeVisible();
  await expect.poll(async () => (await ali.api<{ my: { status: string } | null }>('/api/events/1')).my?.status).toBe('hold');
  const mutations: string[] = [];
  page.on('request', (r) => { if (new URL(r.url()).pathname === '/api/events/1/registration') mutations.push(r.method()); });
  // let the seat go: back to "Going · price"
  await pay.getByRole('button', { name: s('pay.release'), exact: true }).click();
  await expect(pay).toBeHidden();
  await expect.poll(async () => (await ali.api<{ my: { status: string } | null }>('/api/events/1')).my?.status).not.toBe('hold');
  expect(mutations).toEqual(['DELETE']);
  await expect(page.getByRole('button', { name: new RegExp(`^${esc(lead('event.goPrice'))}`) }).first()).toBeVisible();
  await ali.look('hold released');

  await go.click();
  await expect(pay).toBeVisible();
  await expect(pay.getByText('Arman A.')).toBeVisible();
  expect((await ali.api<{ my: { status: string } | null }>('/api/events/1')).my?.status).toBe('hold');
  // Stand in for the bot accepting a short payment while the sheet waits: the real API reads its receipt and ticket.
  // Reuse a made-up seed image; OCR and Telegram delivery are covered by the server's paid-event tests.
  qa.sql(`
    BEGIN IMMEDIATE;
    INSERT INTO files (sha256, kind, mime, bytes, width, height, path, owner_id, created_at)
      SELECT sha256, 'receipt', mime, bytes, width, height, path, 2, unixepoch()
      FROM files WHERE kind = 'event_photo' AND owner_id = 2 LIMIT 1;
    INSERT INTO receipts (registration_id, file_id, via, amount, flags, created_at)
      SELECT id, last_insert_rowid(), 'bot', 1000, 'amount_short', unixepoch()
      FROM registrations WHERE event_id = 1 AND user_id = 2;
    UPDATE registrations SET status = 'going', hold_until = NULL, updated_at = unixepoch()
      WHERE event_id = 1 AND user_id = 2;
    COMMIT;
  `);
  const result = await ali.api<{ my: { status: string; receipt: string; receiptFlags: string[]; ticketCode: string | null } }>('/api/events/1');
  expect(result.my).toMatchObject({ status: 'going', receipt: 'accepted', receiptFlags: ['amount_short'] });
  expect(result.my.ticketCode).toBeTruthy();
  // Return to the still-open app after sharing the file with the bot.
  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
  const doubt = sheet(page, 'pay.doubtTitle');
  await expect(doubt).toBeVisible();
  await expect(doubt.getByText(s('pay.doubtLead'), { exact: true })).toBeVisible();
  await expect(doubt.getByText(s('rc.flag.amount_short'), { exact: true })).toBeVisible();
  const another = doubt.getByRole('button', { name: s('pay.another'), exact: true });
  await expect(another).toBeVisible();
  await expect(another).toBeEnabled();
  const ticket = page.getByRole('group', { name: s('event.ticket') });
  await expect(ticket).toBeHidden();
  await ali.look('flagged bot receipt');

  // The student can keep this receipt and open the ticket after reading the warning.
  await doubt.getByRole('button', { name: s('pay.keep'), exact: true }).click();
  await expect(doubt).toBeHidden();
  await expect(ticket).toBeVisible();
  await expect(ticket.getByText(s('tk.code'), { exact: true })).toBeVisible();
  await ali.look('ticket after flagged receipt');
});

test('Release stays disabled while a receipt uploads, including after reopening the sheet', async ({ open }) => {
  const ali = await open('Ali');
  const { page } = ali;
  await asideLaunchMoments(page);
  await card(page, PAID).click();
  const ev = sheet(page, 'cap.event'), pay = sheet(page, 'pay.title');
  await ev.getByRole('button', { name: new RegExp(`^${esc(lead('event.goPrice'))}`) }).click();
  await expect(pay).toBeVisible();
  ali.allow(/\/api\/events\/1\/receipt 400$/);
  ali.allow(/status of 400 \(Bad Request\)$/);
  let finish!: () => void;
  const pending = new Promise<void>((resolve) => { finish = resolve; });
  await page.route('**/api/events/1/receipt', async (route) => {
    await pending;
    await route.fulfill({ status: 400, json: { error: 'bad_input', message: 'not_receipt' } });
  });
  const sent = page.waitForRequest('**/api/events/1/receipt');
  await pay.locator('input[type=file]').setInputFiles({ name: 'receipt.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4\n%%EOF') });
  await sent;
  await expect(pay.getByRole('button', { name: s('pay.release'), exact: true })).toBeDisabled();
  await ali.back.press();
  await expect(pay).toBeHidden();
  await ev.getByRole('button', { name: new RegExp(`^${esc(lead('event.pay'))}`) }).click();
  await expect(pay.getByRole('button', { name: s('pay.release'), exact: true })).toBeDisabled();
  finish();
  await expect(pay.getByRole('button', { name: s('pay.release'), exact: true })).toBeEnabled();
  await pay.getByRole('button', { name: s('pay.release'), exact: true }).click();
  await expect(pay).toBeHidden();
  await expect.poll(async () => (await ali.api<{ my: { status: string } }>('/api/events/1')).my.status).toBe('cancelled');
});

test('the receipt button opens the phone picker and a proxy size rejection shows a receipt toast', async ({ browserName, open }) => {
  const android = browserName === 'chromium';
  const ali = await open('Ali', { platform: android ? 'android' : 'ios' });
  const { page } = ali;
  await card(page, PAID).click();
  const ev = sheet(page, 'cap.event'), pay = sheet(page, 'pay.title');
  await ev.getByRole('button', { name: new RegExp(`^${esc(lead('event.goPrice'))}`) }).click();
  const upload = pay.getByRole('button', { name: s('pay.upload') });
  await expect(upload).toBeVisible();
  const input = pay.locator('input[type=file]');
  if (android) expect(await input.getAttribute('accept')).toBeNull();
  else await expect(input).toHaveAttribute('accept', /image\/\*.*\.pdf.*\.heic/);

  ali.allow(/\/api\/events\/1\/receipt 413$/);
  ali.allow(/status of 413/);
  const pdf = Buffer.from('%PDF-1.4\n%%EOF'); // only the proxy sees it in this test
  await page.route('**/api/events/1/receipt', async (route) => {
    // Playwright's WebKit hands a route no body for a File sent as is; the phone itself sends it
    if (browserName !== 'webkit') expect(route.request().postDataBuffer()).toEqual(pdf);
    await route.fulfill({ status: 413, contentType: 'text/plain', body: 'Payload too large' });
  });
  const chooser = page.waitForEvent('filechooser');
  await upload.click();
  await (await chooser).setFiles({ name: 'Kaspi receipt.pdf', mimeType: 'application/octet-stream', buffer: pdf });
  await expect(page.getByText(s('pay.fileBig'), { exact: true })).toBeVisible();
  await expect(upload).toBeEnabled();
  await ali.look('receipt size error');

  const stats = page.waitForRequest((r) => new URL(r.url()).pathname === '/api/stats' && r.postDataJSON()?.['paid.file'] === 1);
  await page.evaluate(() => window.dispatchEvent(new Event('pagehide')));
  const counts = (await stats).postDataJSON();
  expect(counts['paid.fail']).toBe(1);
  expect(counts['paid.sent']).toBeUndefined();
});

// the footer's island arrives a frame after the sheet (EventSheet's `soon`): it shows every time, not only on the first
// opens (an iPhone lost the button after a few: nobody could sign up)
test('the event sheet keeps its footer action on screen, open after open', async ({ open }) => {
  const ali = await open('Ali');
  await asideLaunchMoments(ali.page);
  const { page } = ali;
  await page.bringToFront();
  const ev = sheet(page, 'cap.event');
  for (let i = 0; i < 6; i++) {
    await card(page, i % 2 ? PAID : FREE).click();
    const action = ev.locator('.foot button').first();
    await expect(action).toBeVisible(); // EventSheet mounts its footer after the first painted frame.
    await expect.poll(() => ev.evaluate((el) => el.getAnimations({ subtree: true })
      .filter((a) => a.playState === 'running' && a.effect?.getComputedTiming().endTime !== Infinity).length)).toBe(0);
    // Measure at rest; IntersectionObserver can round a fully visible button's fractional bounds below exactly 1.
    await expect(action).toBeInViewport({ ratio: 0.999 });
    await ali.back.press();
    await expect(ev).toHaveCount(0); // The previous sheet must be removed before the next open.
  }
});
