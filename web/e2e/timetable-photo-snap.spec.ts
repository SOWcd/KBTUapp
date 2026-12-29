// The timetable from a picture, with the server's answers made up (the switch is off in qa.py): asked for my yes once,
// two pictures sent, what they said checked, a doubtful class corrected, one with no time holding Save back, the week
// saved. Pictures at 375 and 320 px for a person to look at (e2e/results/ux, CI's artifact `ux-*`: never committed).
import { mkdirSync } from 'node:fs';
import { test, expect, settled } from './fixtures';
import ru from '../src/lib/i18n/ru';

const OUT = 'e2e/results/ux';
const PNG = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==', 'base64');
const c = (weekday: number, begins: string | null, ends: string | null, subject: string, room: string, check: string[] = []) =>
  ({ weekday, begins, ends, subject, room, teacher: 'Teacher O.', kind: 'practice', check });

for (const [width, height] of [[375, 812], [320, 640]] as const) test(`timetable from a picture, ${width}`, async ({ open, page }, info) => {
  const asked: string[] = [];
  let read = 0, saved: { days: number[]; term: string; reads: number[]; revision: number; classes: { subject: string; begins: string }[] } | null = null;
  await page.route((u) => u.pathname === '/api/me', async (r) => {
    if (r.request().method() !== 'GET') return r.continue();
    const res = await r.fetch();
    await r.fulfill({ response: res, json: { ...await res.json(), timetablePhoto: false } });
  });
  await page.route((u) => u.pathname === '/api/me/schedule/picture', async (r) => {
    asked.push(new URL(r.request().url()).searchParams.get('consent') ?? '');
    await r.fulfill({ json: { result: ++read % 3 ? 'ok' : 'not' } });
  });
  await page.route((u) => u.pathname === '/api/me/schedule/draft', (r) => r.fulfill({ json: { pictures: 2, days: [1, 2], term: '2026-fall', other: '2027-spring', now: '2026-fall', saved: null, upto: 2, reads: [1, 2], revision: 7,
    classes: [c(1, '10:00', '11:00', 'Imaginary Algebra II', '251'), c(1, '12:00', '14:00', 'Principles of Invented Progr', '999', ['subject', 'room']), c(2, null, null, 'Chess', '305', ['time'])] } }));
  await page.route((u) => u.pathname === '/api/me/schedule', async (r) => {
    if (r.request().method() !== 'PUT') return r.continue();
    saved = r.request().postDataJSON();
    await r.fulfill({ json: saved!.classes.map((x) => ({ ...x, names: null, term: '2026-fall' })) });
  });
  const p = await settled(await open('Bota', { path: '/?startapp=sched' }));
  await page.setViewportSize({ width, height });
  const shot = async (which: string) => {
    await page.clock.fastForward(3000);
    await p.look(`${width} photo ${which}`);
    if (process.env.PW_WS) { mkdirSync(OUT, { recursive: true }); await page.screenshot({ path: `${OUT}/${width}-ttphoto-${which}-${info.project.metadata.theme}.png`, animations: 'disabled' }); }
  };
  const button = (name: string) => page.getByRole('button', { name, exact: true });

  // the picture is the big button, the portal's file folds under it
  await page.getByRole('dialog', { name: ru['sched.weekTitle'] }).getByRole('button', { name: ru['sched.cardTitle'] }).click();
  await expect(button(ru['tt.pick'])).toBeVisible();
  await shot('1-add');
  await button(ru['tt.file']).click();
  await shot('2-file');
  await button(ru['tt.file']).click();

  // my own yes, then the phone's pictures
  await button(ru['tt.pick']).click();
  await expect(page.getByText(ru['tt.askText'])).toBeVisible();
  await shot('3-yes');
  const chooser = page.waitForEvent('filechooser');
  await button(ru['tt.askOk']).click();
  await (await chooser).setFiles([1, 2, 3].map((i) => ({ name: `${i}.png`, mimeType: 'image/png', buffer: PNG })));

  // what they said: the third gave nothing and it is said; Save waits for the class with no time
  const check = page.getByRole('dialog', { name: ru['tt.title'] });
  await expect(check.getByText('Imaginary Algebra II')).toBeVisible();
  expect(asked).toEqual(['tt-p2', '', '']);
  await expect(check.getByText(ru['tt.not'])).toBeVisible();
  const save = check.getByRole('button', { name: ru['common.save'], exact: true });
  await expect(save).toBeDisabled();
  // the mark is what stops a wrong reading: never cut to a letter
  const marks = check.getByText(ru['tt.check'], { exact: true });
  await expect(marks).toHaveCount(2);
  expect(await marks.evaluateAll((els) => els.every((e) => e.scrollWidth <= e.clientWidth))).toBe(true);
  await shot('4-check');
  await check.getByText('Chess').click();
  const one = page.getByRole('dialog', { name: ru['tt.class'], exact: true });
  await expect(one.getByRole('button', { name: ru['tt.done'] })).toBeDisabled();
  await shot('5-class');
  await one.getByLabel(ru['tt.begins']).fill('09:00');
  await one.getByLabel(ru['tt.ends']).fill('10:00');
  await one.getByRole('button', { name: ru['tt.done'] }).click();
  await expect(one).toBeHidden();
  await expect(save).toBeEnabled();
  await check.getByText('Chess').scrollIntoViewIfNeeded();
  await shot('6-ready');

  // corrected by hand and not saved: Back asks first
  await p.back.press();
  await expect(page.getByText(ru['ed.leaveAsk'])).toBeVisible();
  await button(ru['common.cancel']).click();
  await save.click();
  await expect(check).toBeHidden();
  expect(saved!.days).toEqual([1, 2]);
  expect(saved!.reads).toEqual([1, 2]);
  expect(saved!.revision).toBe(7);
  expect(saved!.classes.find((x) => x.subject === 'Chess')!.begins).toBe('09:00');
  await expect(page.getByRole('dialog', { name: ru['sched.weekTitle'] }).getByText('Chess')).toBeVisible();
  await shot('7-week');
});
