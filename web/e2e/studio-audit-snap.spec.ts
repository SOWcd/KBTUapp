// The Studio audit flows, with made-up guests and attached pictures in both themes; no approved baseline changes.
import { test, expect, type Phone } from './fixtures';
import main from '../src/lib/i18n/ru';
import staff from '../src/lib/i18n/staff.ru';

const words = { ...main, ...staff };
const tr = (key: keyof typeof words) => words[key] as string;

async function event(dana: Phone, title: string) {
  const now = await dana.page.evaluate(() => Math.floor(Date.now() / 1000));
  const { id } = await dana.api<{ id: number }>('/api/orgs/1/events', {
    title, place: 'Room 101', startsAt: now + 2 * 86400, endsAt: now + 2 * 86400 + 7200,
    seats: null, emoji: 'popcorn_3d', color: '#2B4C9A', visibility: 'public',
  });
  await dana.api(`/api/events/${id}/publish`, {});
  return id;
}

async function manage(dana: Phone, title: string) {
  const p = dana.page;
  await p.bringToFront();
  await p.getByRole('navigation', { name: tr('nav.label') }).getByRole('button', { name: tr('page.clubs') }).click();
  await p.getByRole('button', { name: /^Open Mic Club\b/ }).first().click();
  const studio = p.getByRole('region', { name: 'Open Mic Club' });
  await expect(studio.getByRole('radiogroup', { name: tr('studio.events'), exact: true })).toBeVisible();
  const row = studio.getByText(title, { exact: true });
  if (!await row.isVisible()) await studio.getByRole('button', { name: new RegExp(`^${tr('common.all')} · `) }).click();
  await row.click();
  await expect(p.getByRole('dialog', { name: tr('mg.title'), exact: true }).getByRole('button', { name: tr('mk.title'), exact: true })).toBeVisible();
}

test('a saved guest list keeps its counts and the offending cell', async ({ open }) => {
  const desk = await open('Dana');
  await event(desk, 'Guest list audit');
  const dana = await open('Dana');
  const p = dana.page;
  await manage(dana, 'Guest list audit');
  await p.getByRole('button', { name: tr('mk.guestList'), exact: true }).click();
  await p.locator('input[type=file]').setInputFiles({ name: 'guests.csv', mimeType: 'text/csv',
    buffer: Buffer.from('Name,Student ID\nSample Guest,\nSample Guest,\nBad Row,invalid-id') });
  await expect(p.getByRole('heading', { name: tr('gl.preview'), exact: true })).toBeVisible();
  await expect(p.getByText('invalid-id', { exact: true })).toBeVisible();
  await p.getByRole('button', { name: tr('gl.save'), exact: true }).click();
  await expect(p.getByRole('heading', { name: tr('gl.saved'), exact: true })).toBeVisible();
  await expect(p.getByRole('button', { name: tr('gl.pick'), exact: true })).toBeVisible();
  const summary = p.locator('section.grp').filter({ has: p.getByRole('heading', { name: tr('gl.saved'), exact: true }) });
  for (const key of ['gl.pRows', 'gl.pInApp', 'gl.pOnList', 'gl.pDupes'] as const) {
    await expect(summary.getByText(tr(key), { exact: true })).toBeVisible();
  }
  await expect(p.getByText('invalid-id', { exact: true })).toBeVisible();
  await expect(p.getByRole('button', { name: tr('gl.save'), exact: true })).toHaveCount(0);
  await p.getByRole('button', { name: tr('gl.pick'), exact: true }).scrollIntoViewIfNeeded();
  await dana.look('guest list saved summary');
});

test('a nearby event exposes chat and refreshes once after the Telegram picker', async ({ open }) => {
  const desk = await open('Dana');
  const id = await event(desk, 'Chat return audit');
  const dana = await open('Dana');
  const p = dana.page;
  let reads = 0, starts = 0, linked = false;
  let releaseToken!: () => void;
  const tokenReady = new Promise<void>((resolve) => { releaseToken = resolve; });
  await p.route(`**/api/events/${id}`, async (route) => {
    reads++;
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...await response.json(), chat: linked ? 'https://t.me/audit_event_chat' : null } });
  });
  await p.route(`**/api/events/${id}/chat`, async (route) => {
    starts++;
    await tokenReady;
    await route.fulfill({ json: { url: 'https://t.me/KBTUappBot?startgroup=audit' } });
  });
  await manage(dana, 'Chat return audit');
  // DIAG (temporary): who reads the event
  await p.evaluate((id) => { const w = window as unknown as { __r: string[] }; w.__r = []; const f = window.fetch; window.fetch = (u, o) => { if (String(u).endsWith(`/api/events/${id}`)) w.__r.push(`${performance.now()|0} ${document.hidden} ${new Error().stack}`); return f(u, o); }; }, id);
  const create = p.getByRole('button', { name: tr('chat.create'), exact: true });
  await expect(create).toBeVisible(); // More was never opened.
  await expect.poll(() => reads).toBeGreaterThan(0);
  const before = reads;
  await p.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
  await p.clock.runFor(1600);
  expect(reads).toBe(before); // No create is pending.
  await create.click();
  await expect(p.getByRole('button', { name: tr('chat.go'), exact: true })).toBeVisible();
  await p.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
  await p.clock.runFor(1600);
  expect(reads).toBe(before); // The confirmation is not the Telegram picker.
  await p.getByRole('button', { name: tr('chat.go'), exact: true }).click();
  await expect.poll(() => starts).toBe(1);
  await expect(create).toBeDisabled();
  await p.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
  await p.clock.runFor(1600);
  expect(reads).toBe(before); // The token request has not opened the picker yet.
  releaseToken();
  await expect.poll(() => p.evaluate(() => (window as unknown as { __tg: { events: [string, unknown][] } })
    .__tg.events.filter(([type]) => type === 'web_app_open_tg_link').length)).toBe(1);
  linked = true;
  await p.evaluate(() => {
    Object.defineProperty(document, 'hidden', { configurable: true, value: true });
    document.dispatchEvent(new Event('visibilitychange'));
  });
  await p.clock.runFor(1600);
  expect(reads).toBe(before);
  await p.evaluate(() => {
    Object.defineProperty(document, 'hidden', { configurable: true, value: false });
    document.dispatchEvent(new Event('visibilitychange'));
    document.dispatchEvent(new Event('visibilitychange'));
  });
  await p.clock.runFor(1499);
  console.log('DIAG', reads, before, JSON.stringify(await p.evaluate(() => (window as unknown as { __r: string[] }).__r), null, 1));
  expect(reads).toBe(before);
  await p.clock.runFor(1);
  const chat = p.getByRole('button', { name: tr('chat.open'), exact: true });
  await expect(chat).toBeVisible();
  expect(reads).toBe(before + 1);
  await chat.click();
  expect(starts).toBe(1);
  await p.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
  await p.clock.runFor(1600);
  expect(reads).toBe(before + 1);
  await dana.look('event chat connected');
});

test('cancelled upcoming events stay openable under Past and leave the upcoming count', async ({ open, qa }) => {
  qa.sql("UPDATE events SET status = 'draft' WHERE org_id = 1");
  const desk = await open('Dana');
  await event(desk, 'Live audit event');
  const cancelled = await event(desk, 'Cancelled audit event');
  await desk.api(`/api/events/${cancelled}/cancel`, {});
  const dana = await open('Dana');
  const p = dana.page;
  await p.bringToFront();
  await p.getByRole('navigation', { name: tr('nav.label') }).getByRole('button', { name: tr('page.clubs') }).click();
  await p.getByRole('button', { name: /^Open Mic Club\b/ }).first().click();
  const studio = p.getByRole('region', { name: 'Open Mic Club' });
  await expect(studio.getByRole('radio', { name: `${tr('studio.upcoming')} · 1`, exact: true })).toBeVisible();
  await expect(studio.getByText('Live audit event', { exact: true })).toBeVisible();
  await expect(studio.getByText('Cancelled audit event', { exact: true })).toHaveCount(0);
  await studio.getByRole('radio', { name: `${tr('studio.past')} · 1`, exact: true }).click();
  await expect(studio.getByText(tr('event.cancelled'), { exact: true })).toBeVisible();
  await dana.look('cancelled event in Past');
  await studio.getByText('Cancelled audit event', { exact: true }).click();
  await expect(p.getByRole('dialog', { name: tr('mg.title'), exact: true }).getByRole('button', { name: tr('mk.title'), exact: true })).toBeVisible();
});

test('publishing with a missing start brings the start row into view first', async ({ open }) => {
  const dana = await open('Dana');
  const p = dana.page;
  await p.bringToFront();
  await p.getByRole('navigation', { name: tr('nav.label') }).getByRole('button', { name: tr('page.clubs') }).click();
  await p.getByRole('button', { name: /^Open Mic Club\b/ }).first().click();
  await p.getByRole('region', { name: 'Open Mic Club' }).getByRole('button', { name: tr('studio.create'), exact: true }).click();
  await p.getByRole('textbox', { name: tr('ex.name') }).fill('Missing start audit');
  await p.locator('.when input[type=date]').first().fill('');
  await p.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());
  await p.locator('.finish').getByRole('button', { name: tr('ed.publish'), exact: true }).click();
  await expect(p.locator('.panel > .page')).toHaveCount(0);
  await expect(p.locator('div.when:has(input[type=date])')).toBeInViewport(); // the editor's start row, not the Studio list's dates
  await expect(p.locator('.when + .err')).toBeVisible();
  await dana.look('editor start error');
});
