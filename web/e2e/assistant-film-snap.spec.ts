// One short recording of the assistant's chat in motion (e2e/results/ux/assistant.webm), for a person to look at: a
// question sent from the welcome, the server's steps, the answer written word by word, a table row by row, the way
// back to the newest words, an answer stopped midway. qa.py's made-up model streams as a real one does (--fake-ai).
// Its own file: a recording is a setting of the whole file, not of one group.
import { test, expect, settled } from './fixtures';
import ru from '../src/lib/i18n/ru';

const s = (k: keyof typeof ru) => ru[k] as string;

test.use({ qaArgs: ['--fake-ai'], viewport: { width: 375, height: 812 }, deviceScaleFactor: 2, reducedMotion: 'no-preference', video: { mode: 'on', size: { width: 375, height: 812 } } });
test('a question rises, the answer is written, a table builds, stop cuts it', async ({ open }, info) => {
  test.skip(!process.env.PW_WS, 'a recording, from the Linux image');
  const theme = info.project.metadata.theme as string;
  const p = await settled(await open('Ali'));
  const page = p.page, wait = (ms: number) => page.waitForTimeout(ms);
  await page.getByRole('button', { name: s('as.askAi'), exact: true }).click();
  const sheet = page.getByRole('dialog', { name: s('as.title'), exact: true });
  const box = sheet.getByPlaceholder(s('as.ph')), send = sheet.getByRole('button', { name: s('cm.send'), exact: true });
  const stop = sheet.getByRole('button', { name: s('as.halt'), exact: true });
  const ask = async (q: string) => { await box.pressSequentially(q, { delay: 35 }); await wait(300); await send.click(); };
  await wait(1200);

  await ask('When is the library open?');
  await expect(stop).toBeVisible(); // the arrow is a stop square while the answer is on its way
  await expect(sheet.locator('.status .wait').first()).toBeVisible(); // two for a moment: one step fades into the next
  await expect(sheet.locator('.status')).toHaveText(/^\D+ \d+ \D+$/, { timeout: 15_000 }); // "Thought for N s"
  await expect(send).toBeVisible({ timeout: 15_000 });
  await expect(sheet.getByRole('button', { name: s('as.good'), exact: true })).toBeVisible(); // thumbs only under a whole answer
  await wait(900);

  await ask('Compare the places to study');
  await expect(sheet.getByRole('cell', { name: 'Reading hall' })).toBeVisible({ timeout: 15_000 }); // the table, a row at a time
  await expect(send).toBeVisible({ timeout: 15_000 });
  await wait(900);

  await ask('How do I add an event?');
  await expect(send).toBeVisible({ timeout: 15_000 });
  await wait(900);
  await sheet.locator('.body.scroll').evaluate((el) => el.scrollBy(0, -600));
  const down = sheet.getByRole('button', { name: s('as.down'), exact: true });
  await expect(down).toBeVisible(); // scrolled up to read: the way back to the newest words
  await wait(900);
  await down.click();
  await expect(down).toHaveCount(0);
  await wait(700);

  await ask('Compare them once more');
  await expect(sheet.locator('.ans').last().locator('.w').nth(2)).toBeVisible({ timeout: 15_000 }); // a few words in
  await stop.click();
  await expect(sheet.locator('.status').last()).toHaveText(s('as.stopped'));
  await expect(sheet.locator('.ans').last().getByRole('button', { name: s('as.good'), exact: true })).toHaveCount(0); // a cut answer has no thumbs
  await wait(1200);
  const video = page.video();
  await page.close();
  await video?.saveAs(`e2e/results/ux/assistant-${theme}.webm`);
});
