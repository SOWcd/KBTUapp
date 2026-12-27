// The badge editor (screens/profile/LookPage.svelte, run by Me.svelte), for a person to look at too: the badge side, the
// list scrolled to its end, the frame side and a frame picked, at 375 and 320 px in both themes; then three frames tried
// and saved as a recording (CI's artifact `badgecheck`). It checks that the card stays in sight, that nothing is saved
// before Save and that Save keeps the frame and closes the settings.
import type { Page } from '@playwright/test';
import { test, expect } from './fixtures';
import en from '../src/lib/i18n/en';

const tr = (k: keyof typeof en) => en[k] as string;
const OUT = 'e2e/results/badgecheck';

const frames = (page: Page) => page.getByRole('radiogroup', { name: tr('look.frame') });
const save = (page: Page) => page.getByRole('button', { name: tr('common.save'), exact: true, disabled: false });
const top = (page: Page) => page.locator('.page.set').evaluate((el) => (el.scrollTop = 0));

/** Profile -> the gear -> Badges: the editor, nothing changed yet */
async function editor(page: Page) {
  await page.locator('nav.nav').getByRole('button', { name: tr('tab.profile') }).click();
  await page.getByRole('button', { name: tr('me.settings'), exact: true }).click();
  const list = page.getByRole('region', { name: tr('me.settings') });
  const looks = page.getByRole('radiogroup', { name: tr('look.gArchive') });
  // a tap while the list still rises is ignored (Me's `phase`): again until the editor is in
  await expect(async () => {
    if (!await looks.isVisible()) await list.getByRole('button').filter({ hasText: tr('look.lanyard') }).click({ timeout: 1000 });
    await expect(looks).toBeVisible({ timeout: 1000 });
  }).toPass({ timeout: 20_000 });
  await expect(save(page)).toHaveCount(0); // nothing to save yet
  await top(page);
  await page.waitForTimeout(900); // the editor's rise over
}
/** the frames: the switch's second side */
async function frameSide(page: Page) {
  await page.getByRole('radio', { name: tr('look.frame'), exact: true }).click();
  await expect(frames(page)).toBeVisible();
  await page.waitForTimeout(400);
}
/** my card is whole on the screen */
async function cardInSight(page: Page) {
  const box = await page.locator('.lift .card').boundingBox(), h = page.viewportSize()!.height;
  expect(box && box.y >= 0 && box.y + box.height <= h, 'the card is whole on the screen').toBe(true);
}
/** the four pictures of one theme; ends with a frame picked and not saved */
async function pictures(page: Page, name: string) {
  await editor(page);
  await page.screenshot({ path: `${OUT}/${name}-1-badge.png` });
  await page.locator('.page.set').evaluate((el) => (el.scrollTop = el.scrollHeight));
  await page.waitForTimeout(300);
  await cardInSight(page);
  await page.screenshot({ path: `${OUT}/${name}-2-scrolled.png` });
  await frameSide(page);
  await cardInSight(page);
  await page.screenshot({ path: `${OUT}/${name}-3-frame.png` });
  await frames(page).getByRole('radio').nth(1).click();
  await expect(frames(page).getByRole('radio').nth(1)).toBeChecked();
  await expect(save(page)).toBeVisible();
  await page.waitForTimeout(500);
  await page.screenshot({ path: `${OUT}/${name}-4-changed.png` });
}

test.use({ video: { mode: 'on', size: { width: 375, height: 812 } } });

const WIDTHS = [[375, 812], [320, 640]] as const;
for (const [width, height] of WIDTHS) {
  test(`the badge editor, ${width}`, async ({ open, page }, info) => {
    test.skip(info.project.name !== 'chromium-375-dark', 'pictures for a person: one browser');
    await page.addInitScript(() => { try { localStorage.setItem('kb-lang', 'en'); } catch { /* storage blocked */ } });
    await page.setViewportSize({ width, height });
    const ali = await open('Ali', { path: '/' });
    await pictures(page, `${width}-dark`);
    await ali.look(`${width} badge editor`);
    expect((await ali.api('/api/me') as { frame: string | null }).frame, 'a pick alone saves nothing').toBeNull();
    // Back with the pick not saved asks: a tap outside stays in the editor, the second answer brings the old look back
    const asked = page.getByRole('alertdialog', { name: tr('look.saveAsk') });
    await page.keyboard.press('Escape');
    await expect(asked.getByRole('button')).toHaveText([tr('common.save'), tr('look.discardGo')]);
    await page.waitForTimeout(400);
    await page.screenshot({ path: `${OUT}/${width}-dark-5-ask.png` });
    await page.mouse.click(width / 2, 20);
    await expect(asked).toHaveCount(0);
    await expect(frames(page).getByRole('radio').nth(1)).toBeChecked();
    await page.keyboard.press('Escape');
    await asked.getByRole('button', { name: tr('look.discardGo') }).click();
    await expect(frames(page)).toHaveCount(0);
    expect((await ali.api('/api/me') as { frame: string | null }).frame, 'the old look is back').toBeNull();
    // the same in the light theme: the person's own pick, kept on the device, read on the next launch
    await page.evaluate(() => localStorage.setItem('kb-theme', 'light'));
    await page.reload();
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
    await pictures(page, `${width}-light`);
    // the save: the frame is mine and the settings are gone
    await save(page).click();
    await expect(page.getByRole('region', { name: tr('me.settings') })).toBeHidden();
    await expect.poll(async () => (await ali.api('/api/me') as { frame: string | null }).frame).toBe('flowers');
  });
}

test('three frames tried on the card and the last one saved, recorded', async ({ open, page }, info) => {
  test.skip(info.project.name !== 'chromium-375-dark', 'one recording');
  await page.addInitScript(() => { try { localStorage.setItem('kb-lang', 'en'); } catch { /* storage blocked */ } });
  await page.setViewportSize({ width: 375, height: 812 });
  const ali = await open('Ali', { path: '/' });
  await editor(page);
  await frameSide(page);
  for (const n of [1, 2, 9]) {
    await frames(page).getByRole('radio').nth(n).click();
    await expect(frames(page).getByRole('radio').nth(n)).toBeChecked();
    await cardInSight(page);
    await page.waitForTimeout(1100);
  }
  await save(page).click();
  await expect(page.getByRole('region', { name: tr('me.settings') })).toBeHidden();
  await expect.poll(async () => (await ali.api('/api/me') as { frame: string | null }).frame).toBe('neon');
  await page.waitForTimeout(1200);
  const video = page.video();
  await page.close();
  await video?.saveAs(`${OUT}/frames.webm`);
});
