// One short recording per way of the Forum's trial (e2e/results/ux/forum-alive-a.webm, -b.webm; the stills and what
// they check: e2e/forum-alive-snap.spec.ts), for the owner to look at. Its own file: a recording is a setting of the
// whole file, not of one group.
import { test, expect, settled } from './fixtures';
import ru from '../src/lib/i18n/ru';
import words from '../src/lib/i18n/forumb.ru';

const all = { ...ru, ...words };
const s = (k: keyof typeof all) => all[k] as string;

test.use({ viewport: { width: 375, height: 812 }, deviceScaleFactor: 2, reducedMotion: 'no-preference', video: { mode: 'on', size: { width: 375, height: 812 } } });
for (const v of ['a', 'b'] as const) test(`from a heart to a word, and a question to a poll: ${v}`, async ({ open }, info) => {
  test.skip(info.project.metadata.theme !== 'dark' || !process.env.PW_WS, 'one recording each, from the Linux image');
  const p = await settled(await open('Ali', { path: `/?forum=${v}` }));
  const page = p.page, wait = (ms: number) => page.waitForTimeout(ms);
  await page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: new RegExp(`^${s('tab.forum')}`) }).click();
  await expect(page.locator('[data-compose]')).toBeVisible();
  await wait(1200);
  if (v === 'a') {
    await page.locator('[data-post="3"] .rx').click();
    await wait(600);
    await page.locator('[data-post="3"] .five button').first().click();
    await wait(1400);
  }
  await page.locator('[data-post="3"] .say').click();
  const thread = page.getByRole('dialog', { name: s('fct.title'), exact: true }), box = thread.getByRole('textbox');
  await expect(box).toBeFocused();
  await wait(900);
  await box.pressSequentially('I saw one at the front desk', { delay: 45 });
  await wait(400);
  await thread.getByRole('button', { name: s('forumb.send'), exact: true }).click();
  await wait(1500);
  await p.back.press();
  await expect(thread).toHaveCount(0);
  await wait(1000);
  await page.locator('[data-compose]').click();
  const write = page.getByRole('dialog', { name: s('fc.new'), exact: true });
  await wait(v === 'b' ? 900 : 300);
  await write.getByRole('textbox', { name: s('fc.ph') }).pressSequentially('Board games on Friday, who is in?', { delay: 45 });
  await wait(900);
  await write.getByRole('button', { name: s('forumb.pollAsk'), exact: true }).click();
  await wait(500);
  await write.getByRole('textbox', { name: s('forumb.option').replace('{n}', '1') }).pressSequentially('I am in', { delay: 45 });
  await write.getByRole('textbox', { name: s('forumb.option').replace('{n}', '2') }).pressSequentially('Next week', { delay: 45 });
  await wait(1400);
  const video = page.video();
  await page.close();
  await video?.saveAs(`e2e/results/ux/forum-alive-${v}.webm`);
});
