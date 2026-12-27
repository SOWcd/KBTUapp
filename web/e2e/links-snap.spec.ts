// Admin's Statistics (screens/admin/StatsPane): the invite links side by side, one opened, at 375 px in both themes. Saved
// as review artifacts (e2e/results/ux: looked at, never compared, never committed). The night's counts are put in the database.
import { test, expect, settled } from './fixtures';
import staff from '../src/lib/i18n/staff.ru';

test('invite links compared', async ({ open, qa }, info) => {
  const none = { opens: null, signed: null, back: null, week: null, events: null, clubs: null, forum: null };
  const links = [{ id: 9001, name: 'Poster, main hall', opens: 60, signed: 10, back: 10, week: 5, events: 5, clubs: null, forum: null },
    { id: 9002, name: 'First-years channel', ...none }, { id: 2, name: null, ...none }]; // as server daily.links_night leaves them
  qa.sql(`UPDATE users SET role = 'admin' WHERE id = 1; INSERT OR REPLACE INTO meta (key, value) VALUES ('invite_links', '${JSON.stringify(links)}');`);
  const p = await settled(await open('Dana', { path: '/?startapp=capps' }));
  const page = p.page, theme = info.project.metadata.theme as string;
  const save = async (step: string) => {
    await page.clock.fastForward(5000);
    await p.look(`links ${step}`);
    if (process.env.PW_WS) await page.screenshot({ path: `e2e/results/ux/links-${step}-${theme}.png`, animations: 'disabled' });
  };
  await page.getByRole('button', { name: staff['adm.stats'], exact: true }).click();
  const row = page.getByRole('button', { name: /Poster, main hall/ });
  await expect(row).toContainText('10+');
  expect(await row.locator('.val').evaluate((e) => e.scrollWidth <= e.clientWidth), 'the number is not cut').toBe(true);
  await row.scrollIntoViewIfNeeded();
  await save('table');
  await row.click();
  await expect(page.getByText(staff['st.few'], { exact: true })).toHaveCount(4);
  await page.getByText(staff['st.linkNote'], { exact: true }).scrollIntoViewIfNeeded();
  await save('open');
});
