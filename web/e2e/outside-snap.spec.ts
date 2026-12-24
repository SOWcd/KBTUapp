// Admin's events outside KBTU (screens/admin/AdminOutside, OutsideEvent) at 375 px in both themes: the drafts one digest
// post gave, one opened, published, its counts. Saved as review artifacts (e2e/results/ux: looked at, never compared,
// never committed). The drafts are put in the database: qa.py has no AI and no network to read a link with.
import { test, expect, settled } from './fixtures';
import ru from '../src/lib/i18n/ru';
import staff from '../src/lib/i18n/staff.ru';

const words = { ...ru, ...staff };
const w = (k: keyof typeof words) => words[k] as string;
const DAY = 86400, NOW = Date.UTC(2026, 10, 25, 5) / 1000; // the snap projects' clock: 25 Nov, 10:00 in Almaty
const midnight = NOW - 10 * 3600;

test('from a digest to a published card', async ({ open, qa }, info) => {
  const row = (id: number, title: string, day: number, hour: number | null, place: string) => {
    const at = midnight + day * DAY + (hour ?? 0) * 3600;
    return `(${id}, '${title}', 'Teams of students pitch to investors. Free entry.', ${at}, ${hour == null ? 0 : 1}, ${at + (hour == null ? DAY : 6 * 3600)}, '${place}', 'https://t.me/startup_course_com/6471', 'https://t.me/startup_course_com/6483', '${title}', ${midnight + day * DAY}, 'rocket_3d', '#3B6BFF', ${NOW})`;
  };
  qa.sql(`UPDATE users SET role = 'admin' WHERE id = 1;
    INSERT INTO outside_events (id, title, description, starts_at, timed, over_at, place, url, source, read_title, read_day, emoji, color, created_at) VALUES
    ${[row(1, 'VC Party and Demo Day', 1, 18, 'Almaty Hub'), row(2, 'Pizza Pitch', 2, null, 'Almaty Hub'), row(3, 'IT Winter Fest', 2, null, ''),
      row(4, 'Data Award', 8, null, 'Online')].join(',\n')};`);
  const p = await settled(await open('Dana', { path: '/?startapp=capps' }));
  const page = p.page, theme = info.project.metadata.theme as string;
  const save = async (step: string) => {
    await page.clock.fastForward(5000);
    await p.look(`outside ${step}`);
    if (process.env.PW_WS) await page.screenshot({ path: `e2e/results/ux/outside-${step}-${theme}.png`, animations: 'disabled' });
  };
  await page.getByRole('button', { name: w('out.title') }).click();
  await expect(page.getByText('IT Winter Fest', { exact: true })).toBeVisible();
  await save('list');

  await page.getByRole('button', { name: /Pizza Pitch/ }).click();
  await expect(page.getByText(w('out.noTime'))).toBeVisible();
  await save('card');
  await page.getByRole('button', { name: w('ed.publish'), exact: true }).scrollIntoViewIfNeeded();
  await save('card-end');
  await page.getByRole('button', { name: w('ed.publish'), exact: true }).click();
  await expect(page.getByText(w('out.countsNote'))).toBeVisible();
  qa.sql('UPDATE outside_events SET views = 128 WHERE id = 2;');
  expect((await p.api<{ id: number; leadsTo: string }[]>('/api/events/outside')).map((e) => [e.id, e.leadsTo])).toEqual([[2, 't.me/startup_course_com']]);
  await save('published');
});

test('an end on the next day keeps its day in the form', async ({ open, qa }) => {
  const at = midnight + DAY + 18 * 3600; // 18:00 till 15:00 the day after: under a day long
  qa.sql(`UPDATE users SET role = 'admin' WHERE id = 1;
    INSERT INTO outside_events (id, title, description, starts_at, ends_at, timed, over_at, place, url, source, read_title, read_day, emoji, color, created_at) VALUES
    (9, 'Night Hackathon', '', ${at}, ${at + 21 * 3600}, 1, ${at + 21 * 3600}, '', 'https://t.me/up/1', 'https://t.me/up/1', 'Night Hackathon', ${midnight + DAY}, 'rocket_3d', '#3B6BFF', ${NOW});`);
  const { page } = await settled(await open('Dana', { path: '/?startapp=capps' }));
  await page.getByRole('button', { name: w('out.title') }).click();
  await page.getByRole('button', { name: /Night Hackathon/ }).click();
  await expect(page.locator('.when input').nth(2)).toHaveValue('2026-11-27');
  await expect(page.locator('.when input').nth(3)).toHaveValue('15:00');
});
