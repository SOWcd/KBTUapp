// TEMPORARY: the assistant's opening and Back, recorded, then stopped mid-way, from its button and from a card.
import { test, expect } from './fixtures';
import ru from '../src/lib/i18n/ru';
test.use({ qaArgs: ['--demo'], video: { mode: 'on', size: { width: 375, height: 812 } } });
const tr = (k: keyof typeof ru) => ru[k] as string;
for (const from of ['button', 'card'] as const) test(`drop ${from}`, async ({ page, open }, info) => {
  await page.addInitScript(() => localStorage.setItem('kb-lang', 'ru'));
  const phone = await open('Ali');
  await page.bringToFront();
  const event = page.getByRole('button', { name: 'Board games night', exact: true }).first();
  await expect(event).toBeVisible();
  await page.waitForTimeout(4000);
  if (from === 'card') { await event.click(); await page.waitForTimeout(1200); }
  const button = (from === 'card' ? page.getByRole('dialog').first() : page).getByRole('button', { name: tr('as.askAi'), exact: true });
  await button.scrollIntoViewIfNeeded();
  await page.waitForTimeout(500);
  const sheet = page.getByRole('dialog', { name: tr('as.title'), exact: true });
  const clean = async () => { await expect(sheet).toHaveCount(0); await expect(page.locator('.kri-drop, .kri-ring')).toHaveCount(0); };
  for (let i = 0; i < 3; i++) {
    await button.click(); await expect(sheet).toBeVisible(); await page.waitForTimeout(1500);
    await phone.back.press(); await clean(); await page.waitForTimeout(1000);
  }
  await button.click(); await page.waitForTimeout(150); await phone.back.press(); await clean(); await page.waitForTimeout(1000);
  await page.evaluate(() => {
    Animation.prototype.play = () => {}; // the opening's clock is held too: the sheet under it stays drawn
    const later = window.setTimeout;
    window.setTimeout = ((f: () => void, ms?: number) => ((ms ?? 0) >= 1500 ? 0 : later(f, ms))) as typeof window.setTimeout; // no sweep of a held Back
    const animate = Element.prototype.animate;
    Element.prototype.animate = function (f, o) { const a = animate.call(this, f, o); a.pause(); return a; };
  });
  const at = (ms: number | null) => page.evaluate((ms) => {
    for (const a of document.getAnimations()) {
      if (a instanceof CSSAnimation || a instanceof CSSTransition) continue;
      if (ms == null) a.finish(); else a.currentTime = ms;
    }
  }, ms);
  const strip = async (phase: string, moments: number[]) => {
    for (const ms of moments) { await at(ms); await page.screenshot({ path: `e2e/results/drop/${info.project.name}-${from}-${phase}-${String(ms).padStart(3, '0')}.png` }); }
    await at(null);
  };
  await button.click(); await expect(sheet).toBeAttached();
  await strip('open', [0, 40, 80, 130, 190, 260]);
  await page.waitForTimeout(600);
  await phone.back.press(); await page.waitForTimeout(100);
  await strip('back', [60, 120, 180, 240, 290]);
});
