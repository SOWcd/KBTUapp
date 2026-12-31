// A Google Form's link pasted into a new event's description: its questions become the event's own sign-up (web
// lib/formTakeover, server formimport.py); the link leaves the text. The form's read is answered here, no network.
import { test, expect, type Phone } from './fixtures';
import main from '../src/lib/i18n/ru';
import staff from '../src/lib/i18n/staff.ru';
import club from '../src/lib/i18n/club.ru';

const ru = { ...main, ...staff, ...club };
const tr = (k: keyof typeof ru) => ru[k] as string;
const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

const sheet = { title: 'Open mic', goal: '', skipped: [], questions: [
  { type: 'long', label: 'Full name', required: true }, { type: 'long', label: 'Phone', required: true },
  { type: 'choice', label: 'What will you perform?', required: true, options: ['Poetry', 'Song', 'Stand-up'], other: false },
  { type: 'long', label: 'Anything we should know?', required: false }] };

async function newEvent(dana: Phone) {
  const p = dana.page;
  await p.getByRole('navigation', { name: tr('nav.label') }).getByRole('button', { name: tr('page.clubs') }).click();
  await p.getByRole('button', { name: /^Open Mic Club\b/ }).first().click();
  await p.getByRole('region', { name: 'Open Mic Club' }).getByRole('button', { name: tr('studio.create'), exact: true }).click();
  await expect(p.getByRole('textbox', { name: tr('ex.name') })).toBeVisible();
}

test('a Google Form link pasted into a new event becomes its sign-up questions', async ({ open }) => {
  const dana = await open('Dana');
  const p = dana.page;
  const read: string[] = [];
  await p.route('**/api/research/import', async (r) => { read.push(r.request().postDataJSON().url); await r.fulfill({ json: sheet }); });
  await newEvent(dana);
  await p.getByRole('button', { name: new RegExp(esc(tr('ex.aboutAdd'))) }).click();
  const about = p.getByRole('textbox', { name: tr('ed.about'), exact: true });
  await about.fill('Open mic night in the atrium.\nSign up: https://forms.gle/AbC123');
  await expect(about).toHaveValue('Open mic night in the atrium.\nSign up:'); // the link is gone from the text
  expect(read).toEqual(['https://forms.gle/AbC123']);
  await p.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());
  await dana.back.press();
  await p.getByRole('button', { name: new RegExp(`^${esc(tr('ex.more'))}`) }).click();
  await p.getByRole('button', { name: new RegExp(`^${esc(tr('ed.form'))}`) }).click();
  // the name dropped (the app knows it), the phone its own switch, the other two the event's questions
  const qs = p.getByRole('textbox', { name: tr('cast.qText'), exact: true });
  await expect(qs).toHaveCount(2);
  await expect(qs.first()).toHaveValue('What will you perform?');
  await expect(qs.last()).toHaveValue('Anything we should know?');
  await expect(p.getByRole('switch', { name: tr('ed.formPhone') })).toBeChecked();
  await expect(p.locator('p.hint', { hasText: tr('ed.formTaken') })).toBeVisible();
  await dana.look('form taken over');
  if (process.env.PW_WS) await p.screenshot({ path: 'e2e/results/ux/event-form-taken.png' }); // for a person to look at
});
