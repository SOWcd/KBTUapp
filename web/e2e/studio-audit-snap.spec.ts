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
  await expect(p.getByRole('button', { name: tr('mk.title'), exact: true })).toBeVisible();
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
