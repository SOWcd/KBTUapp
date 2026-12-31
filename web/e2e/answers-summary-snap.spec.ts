// The real attendee sheet on qa.py's fictional roster, both themes, with no external form or production data.
import { test, expect, settled } from './fixtures';
import main from '../src/lib/i18n/ru';
import staff from '../src/lib/i18n/staff.ru';

const tr = (k: keyof typeof main) => main[k] as string;
const sw = (k: keyof typeof staff) => staff[k] as string;
const form = [
  { label: 'Dorm building', kind: 'choice', options: ['Building 1', 'Building 2', 'Building 3'], required: false },
  { label: 'Anything we should know?', kind: 'text', required: false },
];

for (const width of [375, 320]) test(`sign-up summary at ${width}`, async ({ open, qa }) => {
  qa.sql(`UPDATE events SET questions = '${JSON.stringify(form)}' WHERE id = 2;
    UPDATE registrations SET answers = '[{"q":"Dorm building","a":"Building 1"},{"q":"Anything we should know?","a":"I can help set up."}]'
      WHERE event_id = 2 AND user_id = 2;
    UPDATE registrations SET answers = '[{"q":"Dorm building","a":"Building 2"}]' WHERE event_id = 2 AND user_id = 3;`);
  const dana = await settled(await open('Dana', { path: '/?startapp=ev_2' }));
  const p = dana.page;
  await p.setViewportSize({ width, height: 812 });
  await p.bringToFront();
  await p.getByRole('button', { name: tr('studio.attendees'), exact: true }).click();
  const sheet = p.getByRole('dialog', { name: tr('studio.attendees'), exact: true });
  await expect(sheet.getByRole('heading', { name: sw('att.summary'), exact: true })).toBeVisible();
  await expect(sheet.locator('.counts').getByRole('listitem')).toHaveCount(3);
  await expect(sheet.locator('.counts strong')).toHaveText(['1', '1', '0']);
  await expect(sheet.getByText(sw('att.summaryGoing').replace('{n}', '2'), { exact: true })).toBeVisible();
  await p.clock.fastForward(5000);
  await dana.look(`answers summary ${width}`);
  if (process.env.PW_WS) await expect(p).toHaveScreenshot(`answers-summary-${width}-after.png`, {
    style: '* { --gx: 0 !important; --gy: 0 !important; }',
  });
});

test('a student cannot open the roster or see answer totals on the event', async ({ open, qa }) => {
  qa.sql(`UPDATE events SET questions = '${JSON.stringify(form)}' WHERE id = 2;
    UPDATE registrations SET answers = '[{"q":"Dorm building","a":"Building 1"}]' WHERE event_id = 2;`);
  const ali = await settled(await open('Ali', { path: '/?startapp=ev_2' }));
  await expect(ali.page.getByRole('button', { name: tr('studio.attendees'), exact: true })).toHaveCount(0);
  await expect(ali.page.getByRole('heading', { name: sw('att.summary'), exact: true })).toHaveCount(0);
  const init = new URLSearchParams(qa.link('Ali').split('#')[1]).get('tgWebAppData')!;
  const response = await ali.page.request.get(`${qa.url}/api/events/2/attendees`, { headers: { Authorization: `tma ${init}` } });
  expect(response.status()).toBe(403);
});

test('unanswered questions wrap at 320 px with enlarged text', async ({ open, qa }) => {
  const label = 'Building'.repeat(10);
  qa.sql(`UPDATE events SET questions = '${JSON.stringify([{ ...form[0], label }])}' WHERE id = 2;
    DELETE FROM registrations WHERE event_id = 2;`);
  const dana = await settled(await open('Dana', { path: '/?startapp=ev_2' }));
  const p = dana.page;
  await p.setViewportSize({ width: 320, height: 812 });
  await p.bringToFront();
  await p.getByRole('button', { name: tr('studio.attendees'), exact: true }).click();
  const sheet = p.getByRole('dialog', { name: tr('studio.attendees'), exact: true });
  await expect(sheet.getByRole('heading', { name: label, exact: true })).toBeVisible();
  await expect(sheet.locator('.counts strong')).toHaveText(['0', '0', '0']);
  await p.addStyleTag({ content: '.summary { --type-body: 450 30px/1.35 var(--font-text); --fs-sub: 26px; }' });
  const caption = sheet.getByRole('heading', { name: label, exact: true });
  expect(await caption.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
  await dana.look('unanswered summary at 320 with enlarged text');
});
