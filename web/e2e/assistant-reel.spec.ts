// The assistant's welcome in real time, one recording a theme (e2e/results/motion/assistant/reel-<project>.webm), for a
// person to look at beside the same from the code before (the workflow assistant-motion): the opening, the figure at
// rest, a question typed and sent, the answer, Back, the opening again. Its own file: a recording is a setting of the
// whole file. Only where ASSISTANT_MOTION is set.
import { test, expect, settled } from './fixtures';
import ru from '../src/lib/i18n/ru';

const s = (k: keyof typeof ru) => ru[k] as string;
const OUT = 'e2e/results/motion/assistant';

test.use({ qaArgs: ['--fake-ai'], viewport: { width: 375, height: 812 }, deviceScaleFactor: 2, reducedMotion: 'no-preference', video: { mode: 'on', size: { width: 375, height: 812 } } });
test('reel: the welcome opens, rests, takes a question, closes', async ({ open }, info) => {
  test.skip(!process.env.ASSISTANT_MOTION || !process.env.PW_WS || !/^webkit-375-(dark|light)$/.test(info.project.name), 'a recording, WebKit in both themes');
  test.setTimeout(180_000);
  const p = await settled(await open('Ali'));
  const page = p.page, wait = (ms: number) => page.waitForTimeout(ms);
  const tap = () => page.getByRole('button', { name: s('as.askAi'), exact: true }).click();
  const sheet = page.getByRole('dialog', { name: s('as.title'), exact: true });
  await wait(800);
  await tap();
  await expect(sheet.locator('.sculpture canvas')).toBeVisible();
  await wait(3500);
  await page.screenshot({ path: `${OUT}/still-${info.project.name}-welcome.png` });
  await sheet.getByPlaceholder(s('as.ph')).pressSequentially('When is the library open?', { delay: 45 });
  await wait(1200);
  await page.screenshot({ path: `${OUT}/still-${info.project.name}-typing.png` });
  await sheet.getByRole('button', { name: s('cm.send'), exact: true }).click();
  await wait(700);
  await page.screenshot({ path: `${OUT}/still-${info.project.name}-thinking.png` });
  await expect(sheet.getByRole('button', { name: s('as.good'), exact: true })).toBeVisible({ timeout: 20_000 });
  await wait(1200);
  await page.screenshot({ path: `${OUT}/still-${info.project.name}-answer.png` });
  await p.back.press();
  await expect(sheet).toHaveCount(0);
  await wait(900);
  await tap(); // closed by hand, the conversation is over: the welcome again, the figure standing another way
  await wait(2500);
  await page.screenshot({ path: `${OUT}/still-${info.project.name}-again.png` });
  await p.back.press();
  await wait(1200);
  const video = page.video();
  await page.close();
  await video?.saveAs(`${OUT}/reel-${info.project.name}.webm`);
});
