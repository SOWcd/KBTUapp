// Admin's Statistics (screens/admin/StatsPane): the invite links side by side, one opened, at 375 px in both themes. Saved
// as review artifacts (e2e/results/ux: looked at, never compared, never committed). The people are put in the database.
import { test, expect, settled } from './fixtures';
import staff from '../src/lib/i18n/staff.ru';

const DAY = 86400, NOW = Date.UTC(2026, 10, 25, 5) / 1000; // the snap projects' clock: 25 Nov, 10:00 in Almaty

test('invite links compared', async ({ open, qa }, info) => {
  const came = (from: number, n: number, by: number) => Array.from({ length: n }, (_, i) => from + i).map((id) => `
    INSERT INTO users (id, tg_id, created_at, seen_at, referred_by) VALUES (${id}, ${id}, ${NOW - 9 * DAY}, ${NOW - (id % 3) * 5 * DAY}, ${by});
    INSERT INTO students (user_id, student_id, first_name, last_name, consent_version, consent_at, verified_at, synced_at) VALUES (${id}, '24B9${id}', 'X', 'Testov', '1', 0, ${NOW - 9 * DAY}, 0);`).join('');
  qa.sql(`UPDATE users SET role = 'admin' WHERE id = 1; UPDATE users SET link_opens = 11 WHERE id = 2;
    INSERT INTO users (id, tg_id, created_at, seen_at, can_dm, link_opens) VALUES (9001, -9001, 0, 0, 0, 64), (9002, -9002, 0, 0, 0, 0);
    INSERT INTO named_links (user_id, name, created_at) VALUES (9001, 'Poster, main hall', 0), (9002, 'First-years channel', 0);
    ${came(9100, 12, 9001)} ${came(9200, 3, 2)}`);
  const p = await settled(await open('Dana', { path: '/?startapp=capps' }));
  const page = p.page, theme = info.project.metadata.theme as string;
  const save = async (step: string) => {
    await page.clock.fastForward(5000);
    await p.look(`links ${step}`);
    if (process.env.PW_WS) await page.screenshot({ path: `e2e/results/ux/links-${step}-${theme}.png`, animations: 'disabled' });
  };
  await page.getByRole('button', { name: staff['adm.stats'], exact: true }).click();
  const row = page.getByRole('button', { name: /Poster, main hall/ });
  await expect(row).toContainText('12');
  expect(await row.locator('.val').evaluate((e) => e.scrollWidth <= e.clientWidth), 'the number is not cut').toBe(true);
  await row.scrollIntoViewIfNeeded();
  await save('table');
  await row.click();
  await expect(page.getByText(staff['st.few'], { exact: true })).toBeVisible();
  await page.getByText(staff['st.linkNote'], { exact: true }).scrollIntoViewIfNeeded();
  await save('open');
});
