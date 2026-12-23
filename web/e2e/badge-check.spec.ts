// The badge editor's Save (screens/profile/Me.svelte), for a person to look at too: there only once something changed, at
// the bottom where the tab bar was, at 375 and 320 px in both themes (CI's artifact `badgecheck`). It then saves the frame
// and closes the settings.
import type { Page } from '@playwright/test';
import { test, expect } from './fixtures';
import en from '../src/lib/i18n/en';

const tr = (k: keyof typeof en) => en[k] as string;

/** Profile -> the gear -> Badges -> a frame picked: the editor with a change to save */
async function editor(page: Page) {
  await page.locator('nav.nav').getByRole('button', { name: tr('tab.profile') }).click();
  await page.getByRole('button', { name: tr('me.settings'), exact: true }).click();
  const list = page.getByRole('region', { name: tr('me.settings') });
  const frames = page.getByRole('radiogroup', { name: tr('look.frame') });
  // a tap while the list still rises is ignored (Me's `phase`): again until the editor is in
  await expect(async () => {
    if (!await frames.isVisible()) await list.getByRole('button').filter({ hasText: tr('look.lanyard') }).click({ timeout: 1000 });
    await expect(frames).toBeVisible({ timeout: 1000 });
  }).toPass({ timeout: 20_000 });
  await expect(page.getByRole('button', { name: tr('common.save'), exact: true })).toHaveCount(0); // nothing to save yet
  await frames.getByRole('radio').nth(1).click();
  await expect(frames.getByRole('radio').nth(1)).toBeChecked();
  await page.locator('.page.set').evaluate((el) => (el.scrollTop = 0));
  await page.waitForTimeout(900); // the editor's rise and the save's entrance over
}

const WIDTHS = [[375, 812], [320, 640]] as const;
for (const [width, height] of WIDTHS) {
  test(`the badge editor's save, ${width}`, async ({ open, page }, info) => {
    test.skip(info.project.name !== 'chromium-375-dark', 'pictures for a person: one browser');
    await page.addInitScript(() => { try { localStorage.setItem('kb-lang', 'en'); } catch { /* storage blocked */ } });
    await page.setViewportSize({ width, height });
    const ali = await open('Ali', { path: '/' });
    await editor(page);
    await page.screenshot({ path: `e2e/results/badgecheck/${width}-dark.png` });
    await ali.look(`${width} badge editor`);
    // the same in the light theme: the person's own pick, kept on the device, read on the next launch
    await page.evaluate(() => localStorage.setItem('kb-theme', 'light'));
    await page.reload();
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
    await editor(page);
    await page.screenshot({ path: `e2e/results/badgecheck/${width}-light.png` });
    // the save: the frame is mine and the settings are gone
    await page.getByRole('button', { name: tr('common.save'), exact: true }).click();
    await expect(page.getByRole('region', { name: tr('me.settings') })).toBeHidden();
    await expect.poll(async () => (await ali.api('/api/me') as { frame: string | null }).frame).toBe('flowers');
  });
}
