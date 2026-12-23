// Where the badge editor's save sits (lib/ux.ts doneLook; screens/profile/Me.svelte), for a person to look at: the
// editor with a frame picked and not saved yet, as it ships (before), ?done=1 (v1) and ?done=2 (v2), at 390x844 in
// both themes. CI's artifact `badgecheck`. Each look's save then saves the frame and closes the settings.
import type { Page } from '@playwright/test';
import { test, expect } from './fixtures';
import en from '../src/lib/i18n/en';

const tr = (k: keyof typeof en) => en[k] as string;

/** Profile -> the gear -> Badges -> a frame picked: the editor with a change to save */
async function editor(page: Page) {
  await page.locator('nav.nav').getByRole('button', { name: tr('tab.profile') }).click();
  await page.getByRole('button', { name: tr('me.settings'), exact: true }).click();
  const list = page.getByRole('region', { name: tr('me.settings') });
  await list.getByRole('button').filter({ hasText: tr('look.lanyard') }).click();
  const frames = page.getByRole('radiogroup', { name: tr('look.frame') });
  await frames.getByRole('radio').nth(1).click();
  await expect(frames.getByRole('radio').nth(1)).toBeChecked();
  await page.locator('.page.set').evaluate((el) => (el.scrollTop = 0));
  await page.waitForTimeout(900); // the editor's rise and the save's entrance over
}

const WIDTHS = [[375, 812], [320, 640]] as const;
for (const [width, height] of WIDTHS) for (const [name, q, save] of [['before', '', 'me.done'], ['v1', '?done=1', 'common.save'], ['v2', '?done=2', 'common.save']] as const) {
  test(`the badge editor's save: ${name} ${width}`, async ({ open, page }, info) => {
    test.skip(info.project.name !== 'chromium-375-dark', 'pictures for a person: one browser');
    await page.addInitScript(() => { try { localStorage.setItem('kb-lang', 'en'); } catch { /* storage blocked */ } });
    await page.setViewportSize({ width, height });
    const ali = await open('Ali', { path: '/' + q });
    await editor(page);
    await page.screenshot({ path: `e2e/results/badgecheck/${width}-${name}-dark.png` });
    await ali.look(`${width} badge editor ${name}`);
    // the same in the light theme: the person's own pick, kept on the device, read on the next launch
    await page.evaluate(() => localStorage.setItem('kb-theme', 'light'));
    await page.reload();
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
    await editor(page);
    await page.screenshot({ path: `e2e/results/badgecheck/${width}-${name}-light.png` });
    // the save: the frame is mine and the settings are gone
    await page.getByRole('button', { name: tr(save), exact: true }).click();
    await expect(page.getByRole('region', { name: tr('me.settings') })).toBeHidden();
    await expect.poll(async () => (await ali.api('/api/me') as { frame: string | null }).frame).toBe('flowers');
  });
}
