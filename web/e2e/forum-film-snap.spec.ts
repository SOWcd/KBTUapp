// One short recording of the Forum in motion (e2e/results/ux/forum.webm), for a person to look at. Its own file: a
// recording is a setting of the whole file, not of one group.
import { test, expect, settled, type Phone } from './fixtures';
import ru from '../src/lib/i18n/ru';
import words from '../src/lib/i18n/forumb.ru';

const all = { ...ru, ...words };
const s = (k: keyof typeof all) => all[k] as string;

async function forum(p: Phone) {
  const page = p.page;
  await page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: new RegExp(`^${s('tab.forum')}`) }).click();
  await expect(page.locator('[data-compose]')).toBeVisible();
  return page;
}
const open1 = (page: Phone['page'], id: number) => page.locator(`[data-post="${id}"] .open`).click({ position: { x: 200, y: 22 } });

test.use({ viewport: { width: 375, height: 812 }, deviceScaleFactor: 2, reducedMotion: 'no-preference', video: { mode: 'on', size: { width: 375, height: 812 } } });
test('a post rises out of its row, three answers go in a row, the face flips, the field opens from the plus', async ({ open }, info) => {
  test.skip(info.project.metadata.theme !== 'dark' || !process.env.PW_WS, 'one recording, from the Linux image');
  const p = await settled(await open('Ali'));
  const page = await forum(p), wait = (ms: number) => page.waitForTimeout(ms);
  await wait(900);
  await open1(page, 2);
  const thread = page.getByRole('dialog', { name: s('fct.title'), exact: true });
  await expect(thread.getByText('Same question here')).toBeVisible();
  await wait(1300);
  const box = thread.getByRole('textbox');
  for (const w of ['Until six, I checked', 'The third floor is quieter', 'Bring your ID']) {
    await box.pressSequentially(w, { delay: 40 });
    await thread.getByRole('button', { name: s('forumb.send'), exact: true }).click();
    await wait(500);
  }
  await wait(700);
  await thread.getByRole('switch').click();
  await wait(900);
  await thread.getByRole('switch').click();
  await wait(600);
  await p.back.press();
  await expect(thread).toHaveCount(0);
  await wait(900);
  await page.locator('[data-compose]').click();
  const write = page.getByRole('dialog', { name: s('fc.new'), exact: true });
  await write.getByRole('textbox', { name: s('fc.ph') }).pressSequentially('Table tennis after classes?', { delay: 45 });
  await wait(600);
  await write.getByRole('switch').click();
  await wait(1100);
  await write.getByRole('switch').click();
  await write.getByRole('textbox', { name: s('fc.ph') }).fill('');
  await p.back.press();
  await expect(write).toHaveCount(0);
  await wait(700);
  const video = page.video();
  await page.close();
  await video?.saveAs('e2e/results/ux/forum.webm');
});
