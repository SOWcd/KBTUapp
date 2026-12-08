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

for (const [from, to] of [['tab.profile', 'tab.forum'], ['tab.afisha', 'page.clubs']] as [Key, Key][]) for (const old of [false, true]) { // TEMP old: the crossfade before #855, its own two rules
  test(`${old ? 'before: ' : ''}one page at a time: ${from} to ${to}`, async ({ open }, info) => {
    const { page } = await open('Ali');
    if (old) await page.addStyleTag({ content: `main > section.tab.on, main > section.tab.out { animation-duration: var(--t-slow) !important; animation-delay: 0s !important; animation-timing-function: var(--ease-spring) !important; }` });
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
      if ([0, 40, 80, 120, 160, 200, 380].includes(ms)) // TEMP: frames for the PR
        await page.screenshot({ path: info.outputPath(`${old ? 'before' : 'after'}-${to}-${String(ms).padStart(3, '0')}.png`), scale: 'css' });
    }
    expect(both, 'two pages shown at once').toEqual([]);
    expect((await at(page, 400)).filter((o) => o === 1)).toHaveLength(1);
    if (!old) throw new Error('TEMP: fail so CI uploads the frames'); // the next commit removes it
  });
}

test('a page waits only for one leaving', async ({ open }) => {
  const { page } = await open('Ali');
  await expect(page.getByText('Open Mic: stand-up and music').first()).toBeVisible();
  const on = page.locator('main > section.tab.on'), out = page.locator('main > section.tab.out');
  await expect(on, 'the launch').toHaveCSS('animation-delay', '0s');
  await button(page, 'tab.profile').click();
  await expect(on, 'a switch').not.toHaveCSS('animation-delay', '0s');
  await page.waitForTimeout(600);
  await expect(out).toHaveCount(0);

  // two taps, the second before the first one's page has shown: that page never flashes
  const forum = await button(page, 'tab.forum').elementHandle();
  const seen = await button(page, 'page.clubs').evaluate(async (clubs, forum) => {
    const counts: number[] = [];
    for (const b of [forum as HTMLElement, clubs as HTMLElement]) {
      b.click();
      await new Promise((r) => setTimeout(r)); // Svelte has drawn it
      counts.push(document.querySelectorAll('main > section.tab.out').length);
    }
    return counts;
  }, forum);
  expect(seen).toEqual([1, 0]);
  await expect(on).toHaveCSS('animation-delay', '0s');

  await page.waitForTimeout(600);
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await button(page, 'tab.profile').click();
  await expect(button(page, 'tab.profile')).toHaveAttribute('aria-current', 'page');
  await expect(out).toHaveCount(0);
  await expect(on, 'reduced motion').toHaveCSS('animation-delay', '0s');
});
