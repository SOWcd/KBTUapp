// A switch of tab: one page on the screen at a time. The one left is gone before the new one shows (AppTabs.svelte, .tab).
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
  test(`one page at a time: ${from} to ${to}`, async ({ open }) => {
    const { page } = await open('Ali');
    await expect(page.getByText('Open Mic: stand-up and music').first()).toBeVisible();
    for (const k of [to, from]) { // both pages drawn once, at rest
      await button(page, k).click();
      await page.waitForTimeout(600);
      await expect(page.locator('main > section.tab.out')).toHaveCount(0);
    }
    // the tap, then its fades held and stepped by hand in the same frame (before the page left is put away): how much
    // of each page shows at every 10 ms
    const seen = await button(page, to).evaluate((b) => new Promise<{ out: number; both: string[]; end: number[] }>((done) => {
      (b as HTMLElement).click();
      requestAnimationFrame(() => {
        const tabs = [...document.querySelectorAll<HTMLElement>('main > section.tab')];
        for (const el of tabs) void getComputedStyle(el).opacity; // the fades begin
        const fades = tabs.flatMap((el) => el.getAnimations());
        for (const a of fades) a.pause();
        const both: string[] = [];
        let end: number[] = [];
        for (let ms = 0; ms <= 400; ms += 10) {
          for (const a of fades) a.currentTime = ms;
          end = tabs.map((el) => { const s = getComputedStyle(el); return s.visibility === 'hidden' || s.contentVisibility === 'hidden' ? 0 : Number(s.opacity); });
          if (end.filter((o) => o > 0.01).length > 1) both.push(`${ms} ms: ${end.map((o) => o.toFixed(2)).join(' ')}`);
        }
        done({ out: tabs.filter((el) => el.classList.contains('out')).length, both, end });
      });
    }));
    expect(seen.out, 'the page left fades').toBe(1);
    expect(seen.both, 'two pages shown at once').toEqual([]);
    expect(seen.end.filter((o) => o === 1)).toHaveLength(1);
  });
}

test('fast taps cut nothing', async ({ open }) => {
  const { page } = await open('Ali');
  await expect(page.getByText('Open Mic: stand-up and music').first()).toBeVisible();
  const on = page.locator('main > section.tab.on'), out = page.locator('main > section.tab.out');
  await button(page, 'tab.profile').click();
  await page.waitForTimeout(600);
  await expect(out).toHaveCount(0);

  // two taps, the second before the first one's page has shown: the page left goes on fading (it is never cut), the
  // one that hadn't shown stays unseen
  const forum = await button(page, 'tab.forum').elementHandle();
  const seen = await button(page, 'page.clubs').evaluate(async (clubs, forum) => {
    const tabs = [...document.querySelectorAll<HTMLElement>('main > section.tab')], left = tabs.find((el) => el.classList.contains('on'))!;
    (forum as HTMLElement).click();
    await new Promise((r) => requestAnimationFrame(r)); // Svelte has drawn it
    for (const el of tabs) void getComputedStyle(el).opacity; // the fades begin
    for (const el of tabs) for (const a of el.getAnimations()) a.pause();
    const passing = tabs.find((el) => el.classList.contains('on'))!;
    (clubs as HTMLElement).click();
    await new Promise((r) => setTimeout(r));
    return { out: tabs.filter((el) => el.classList.contains('out')).length, leftFading: left.getAnimations().length, leftDrawn: getComputedStyle(left).contentVisibility !== 'hidden',
      passing: Number(getComputedStyle(passing).opacity) };
  }, forum);
  expect(seen).toEqual({ out: 2, leftFading: 1, leftDrawn: true, passing: 0 });
  await page.evaluate(() => { for (const a of document.getAnimations()) if (a.playState === 'paused') a.play(); });
  await page.waitForTimeout(600);
  await expect(out).toHaveCount(0);
  await expect(on).toHaveCSS('opacity', '1');
  await expect(button(page, 'page.clubs')).toHaveAttribute('aria-current', 'page');

  await page.emulateMedia({ reducedMotion: 'reduce' });
  await button(page, 'tab.profile').click();
  await expect(button(page, 'tab.profile')).toHaveAttribute('aria-current', 'page');
  await expect(out).toHaveCount(0);
  await expect(on, 'reduced motion').toHaveCSS('transition-property', 'none');
});
