// A switch of tab: one page on the screen at a time. The one left is gone before the new one shows (App.svelte, .tab).
import type { Page } from '@playwright/test';
import { test, expect } from './fixtures';
import ru from '../src/lib/i18n/ru';

type Key = 'tab.afisha' | 'tab.forum' | 'page.clubs' | 'tab.profile';
const button = (page: Page, k: Key) => page.getByRole('navigation', { name: ru['nav.label'] as string }).getByRole('button', { name: ru[k] as string });

/** The pages' fades held at `ms` after the tap: how much of each page shows there */
const at = (page: Page, ms: number) => page.evaluate((ms) => [...document.querySelectorAll<HTMLElement>('main > section.tab')].map((el) => {
  for (const a of el.getAnimations()) { a.pause(); a.currentTime = ms; }
  const s = getComputedStyle(el);
  return s.visibility === 'hidden' || s.contentVisibility === 'hidden' ? 0 : Number(s.opacity);
}), ms);

for (const [from, to] of [['tab.profile', 'tab.forum'], ['tab.afisha', 'page.clubs']] as [Key, Key][]) {
  test(`one page at a time: ${from} to ${to}`, async ({ open }, info) => {
    const { page } = await open('Ali');
    await expect(page.getByText('Open Mic: stand-up and music').first()).toBeVisible();
    for (const k of [to, from]) { // both pages drawn once, at rest
      await button(page, k).click();
      await page.waitForTimeout(600);
      await expect(page.locator('main > section.tab.out')).toHaveCount(0);
    }
    // the tap, and its fades held at their start before they run on
    await button(page, to).evaluate((b) => new Promise<void>((done) => {
      (b as HTMLElement).click();
      requestAnimationFrame(() => {
        for (const el of document.querySelectorAll('main > section.tab')) for (const a of el.getAnimations()) { a.pause(); a.currentTime = 0; }
        done();
      });
    }));
    await expect(page.locator('main > section.tab.out')).toHaveCount(1); // the fade is on, so the check below sees it

    const both: string[] = [];
    for (let ms = 0; ms <= 400; ms += 10) {
      const shown = await at(page, ms);
      if (shown.filter((o) => o > 0.01).length > 1) both.push(`${ms} ms: ${shown.map((o) => o.toFixed(2)).join(' ')}`);
    }
    for (const ms of [0, 40, 80, 120, 200, 380]) { // TEMP: frames for the PR
      await at(page, ms);
      await page.screenshot({ path: info.outputPath(`${to}-${String(ms).padStart(3, '0')}.png`), scale: 'css' });
    }
    expect(both, 'two pages shown at once').toEqual([]);
    expect((await at(page, 400)).filter((o) => o === 1)).toHaveLength(1);
  });
}
