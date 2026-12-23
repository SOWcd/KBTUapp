// My badge's turn to its QR side and the full-screen QR growing out of it, as frames for a person to look at, in each
// of the three turns the owner picks from (src/ui/turn.ts): every animation the app starts is held and stepped to the
// same moments, so the frames are the motion itself, not a camera's luck. Saved beside the baselines
// (e2e/snapshots/turn; the snapshots workflow's artifact): looked at, never compared, never committed.
// Goes with the two turns not picked.
import { test, expect, settled } from './fixtures';
import ru from '../src/lib/i18n/ru';

test.use({ reducedMotion: 'no-preference', deviceScaleFactor: 2 });

for (const v of ['spring', 'swing', 'fold'] as const) test(`the badge's turn: ${v}`, async ({ open }, info) => {
  const p = await settled(await open('Ali', { path: `/?turn=${v}` }));
  const { page } = p;
  await page.getByRole('navigation', { name: ru['nav.label'] }).getByRole('button', { name: ru['tab.profile'], exact: true }).click();
  const medal = page.locator('.badge .lan-key'); // the face's; the code on the back carries the same name
  await expect(medal).toBeVisible();
  await page.clock.fastForward(5000); // the badge has swung in and hangs still
  // from here every new animation is born held
  await page.evaluate(() => {
    const held: Animation[] = ((window as unknown as { held: Animation[] }).held = []);
    const animate = Element.prototype.animate;
    Element.prototype.animate = function (this: Element, ...a: Parameters<Element['animate']>) { const x = animate.apply(this, a); x.pause(); held.push(x); return x; };
  });
  const step = (ms: number) => page.evaluate((ms) => {
    for (const a of (window as unknown as { held: Animation[] }).held) a.currentTime = Math.min(ms, Number(a.effect?.getComputedTiming().endTime ?? ms));
  }, ms);
  const end = () => page.evaluate(() => { const w = window as unknown as { held: Animation[] }; w.held.splice(0).forEach((a) => { try { a.finish(); } catch { a.play(); /* one that never ends */ } }); });
  const frames = async (name: string, at: number[], clip?: { x: number; y: number; width: number; height: number }) => {
    for (const ms of at) {
      await step(ms);
      if (process.env.PW_WS) await page.screenshot({ path: `e2e/snapshots/turn/${v}-${name}-${String(ms).padStart(4, '0')}-${info.project.name}.png`, clip });
    }
    await end();
  };
  const top = { x: 0, y: 0, width: 375, height: 300 };

  await medal.click();
  await frames('1-to-qr', [0, 50, 100, 130, 170, 230, 320, 450, 900], top);
  const code = page.locator('.back .plate');
  await expect(code).toBeVisible();
  await expect(medal).toBeHidden();

  await code.click();
  const big = page.locator('.stage .plate');
  await expect(big).toBeAttached();
  await frames('2-qr-opens', [0, 60, 120, 200, 320, 480]);
  await expect(big).toBeInViewport();
  await p.look(`turn ${v}: my QR full screen`);

  await p.back.press();
  await frames('3-qr-closes', [0, 80, 140, 200, 240]);
  await expect(big).toHaveCount(0);

  await p.back.press();
  await frames('4-to-face', [0, 100, 170, 320, 900], top);
  await expect(medal).toBeVisible();
});
