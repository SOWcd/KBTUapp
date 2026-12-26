// A switch of tab: one page on the screen at a time and never none. The one left is gone in the tap's frame, the new one is there in it (AppTabs.svelte, .tab).
import type { Page } from '@playwright/test';
import { test, expect } from './fixtures';
import ru from '../src/lib/i18n/ru';

type Key = 'tab.afisha' | 'tab.forum' | 'page.clubs' | 'tab.profile';
const button = (page: Page, k: Key) => page.getByRole('navigation', { name: ru['nav.label'] as string }).getByRole('button', { name: ru[k] as string });

test('the tab lens has no motion when reduced motion is requested', async ({ open }) => {
  const { page } = await open('Ali');
  await page.emulateMedia({ reducedMotion: 'reduce' });
  const lens = page.locator('.nav .lens');
  await expect(lens).toBeVisible();
  for (const tab of ['page.clubs', 'tab.afisha'] as const) {
    await button(page, tab).click();
    await expect(button(page, tab)).toHaveAttribute('aria-current', 'page');
    await expect(lens).toHaveCSS('transition-property', 'none');
    await expect(lens).toHaveCSS('animation-name', 'none');
    expect(await lens.evaluate((el) => el.getAnimations().length)).toBe(0);
  }
});

for (const [from, to] of [['tab.profile', 'tab.forum'], ['tab.afisha', 'page.clubs']] as [Key, Key][]) {
  test(`one page at a time, never none: ${from} to ${to}`, async ({ open }) => {
    const { page } = await open('Ali');
    await expect(page.getByText('Open Mic: stand-up and music').first()).toBeVisible();
    for (const k of [to, from]) { await button(page, k).click(); await page.waitForTimeout(600); } // both pages drawn once, at rest
    // the tap, then the new page's move held and stepped by hand in the tap's own frame: how much of each page shows
    // at every 10 ms
    const seen = await button(page, to).evaluate((b) => new Promise<{ wrong: string[]; end: number[]; moves: number }>((done) => {
      (b as HTMLElement).click();
      requestAnimationFrame(() => {
        const tabs = [...document.querySelectorAll<HTMLElement>('main > section.tab')];
        for (const el of tabs) void getComputedStyle(el).opacity; // the move begins
        const moves = tabs.flatMap((el) => el.getAnimations());
        for (const a of moves) a.pause();
        const wrong: string[] = [];
        let end: number[] = [];
        for (let ms = 0; ms <= 400; ms += 10) {
          for (const a of moves) a.currentTime = ms;
          end = tabs.map((el) => { const s = getComputedStyle(el); return s.visibility === 'hidden' || s.contentVisibility === 'hidden' ? 0 : Number(s.opacity); });
          const shown = end.filter((o) => o > 0.01);
          if (shown.length !== 1 || shown[0] < 0.4) wrong.push(`${ms} ms: ${end.map((o) => o.toFixed(2)).join(' ')}`);
        }
        done({ wrong, end, moves: moves.length });
      });
    }));
    expect(seen.moves, 'the new page arrives on one move').toBe(1);
    expect(seen.wrong, 'two pages at once, or none').toEqual([]);
    expect(seen.end.filter((o) => o === 1)).toHaveLength(1);
  });
}

test('fast taps cut nothing', async ({ open }) => {
  const { page } = await open('Ali');
  await expect(page.getByText('Open Mic: stand-up and music').first()).toBeVisible();
  const on = page.locator('main > section.tab.on');
  await button(page, 'tab.profile').click();
  await page.waitForTimeout(600);

  // two taps, the second before the first one's page has settled: each tap's page is the only one shown, at once
  const forum = await button(page, 'tab.forum').elementHandle();
  const seen = await button(page, 'page.clubs').evaluate(async (clubs, forum) => {
    const tabs = [...document.querySelectorAll<HTMLElement>('main > section.tab')];
    const shown = () => tabs.filter((el) => { const s = getComputedStyle(el); return s.visibility !== 'hidden' && s.contentVisibility !== 'hidden' && Number(s.opacity) > 0.01; }).length;
    (forum as HTMLElement).click();
    await new Promise((r) => requestAnimationFrame(r)); // Svelte has drawn it
    const first = shown();
    (clubs as HTMLElement).click();
    await new Promise((r) => requestAnimationFrame(r));
    return { first, second: shown() };
  }, forum);
  expect(seen).toEqual({ first: 1, second: 1 });
  await page.waitForTimeout(600);
  await expect(on).toHaveCount(1);
  await expect(on).toHaveCSS('opacity', '1');
  await expect(button(page, 'page.clubs')).toHaveAttribute('aria-current', 'page');

  await page.emulateMedia({ reducedMotion: 'reduce' });
  await button(page, 'tab.profile').click();
  await expect(button(page, 'tab.profile')).toHaveAttribute('aria-current', 'page');
  await expect(on, 'reduced motion').toHaveCSS('animation-name', 'none');
  await expect(on, 'reduced motion').toHaveCSS('opacity', '1');
});
