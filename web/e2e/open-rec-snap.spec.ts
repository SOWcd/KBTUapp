// The assistant's opening ?open=N as one short recording for a person, the same for every look: tap the button, it opens,
// Back closes. Dark, 375 px (the snap-dark project), e2e/results/ux (CI's artifact `ux-*`): never compared, never committed.
import { test, expect, settled } from './fixtures';
import ru from '../src/lib/i18n/ru';

const N = '2';
const tr = (k: keyof typeof ru) => ru[k] as string;
test.use({ video: { mode: 'on', size: { width: 375, height: 812 } }, reducedMotion: 'no-preference' });

test(`the assistant's opening ?open=${N}, recorded`, async ({ open, page }, info) => {
  test.skip(info.project.metadata.theme !== 'dark' || !process.env.PW_WS, 'one recording, from the Linux image');
  const p = await settled(await open('Ali', { path: `/?open=${N}` }));
  await page.getByRole('navigation', { name: tr('nav.label') }).getByRole('button', { name: tr('tab.forum') }).click();
  await page.clock.fastForward(10_000); // the launch's greeting come and gone
  await page.waitForTimeout(1500);
  const sheet = page.getByRole('dialog', { name: tr('as.title'), exact: true });
  await page.getByRole('button', { name: tr('as.askAi'), exact: true }).click();
  await expect(sheet).toBeVisible();
  await page.waitForTimeout(2000);
  await p.back.press();
  await expect(sheet).toHaveCount(0);
  await page.waitForTimeout(1500);
  const video = page.video();
  await page.close();
  await video?.saveAs(`e2e/results/ux/open-${N}.webm`);
});
