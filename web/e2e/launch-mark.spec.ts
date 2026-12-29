// The home-screen app's mark stands where the launch picture has it (45% of the screen) from the first painted frame on.
// A cold start on iOS 26 first lays the page out as tall as the screen with no insets, then takes the status bar's strip
// off (index.html --kb-em). A desktop browser has no strip: the window is resized as iOS does it, and the place on the
// screen is the mark's in the window plus where that kind of icon's window starts.
import { test, expect } from './fixtures';

const W = 402, SCREEN = 874, BAR = 62; // iPhone 17 Pro, measured in the Simulator

for (const icon of [
  { name: 'the default bar, first launch', kept: null, top: BAR, height: SCREEN - BAR, inset: 0 },
  { name: 'the default bar, a strip kept from the last launch', kept: '59', top: 59, height: SCREEN - 59, inset: 0 },
  { name: 'an old black-translucent icon', kept: '0', top: 0, height: SCREEN, inset: BAR },
]) test(`the launch mark never moves: ${icon.name}`, async ({ page, qa }, info) => {
  test.skip(!info.project.name.includes('-375-'), 'one phone size: the test sets its own');
  await page.setViewportSize({ width: W, height: SCREEN });
  await page.route(/\.js(\?|$)/, (r) => r.abort()); // the boot screen alone
  await page.addInitScript(({ kept, SCREEN }) => {
    Object.defineProperty(navigator, 'standalone', { value: true });
    Object.defineProperty(screen, 'width', { value: 402 });
    Object.defineProperty(screen, 'height', { value: SCREEN });
    if (kept !== null) localStorage.setItem('kb-bar', kept);
    const seen: number[][] = [];
    (window as unknown as { seen: number[][] }).seen = seen;
    const look = () => {
      const marks = [...document.querySelectorAll('#boot .em')].map((m) => m.getBoundingClientRect()).filter((r) => r.height);
      for (const r of marks) seen.push([innerHeight, r.top + r.height / 2]);
      requestAnimationFrame(look);
    };
    requestAnimationFrame(look);
  }, { kept: icon.kept, SCREEN });
  await page.goto(qa.url, { waitUntil: 'commit' });
  const frames = () => page.evaluate(() => (window as unknown as { seen: number[][] }).seen);
  await expect.poll(async () => (await frames()).length, { message: 'frames before the strip is taken off' }).toBeGreaterThan(2);
  if (icon.inset) { // for a moment iOS says "short, no inset" here too
    const n = (await frames()).length;
    await page.setViewportSize({ width: W, height: SCREEN - icon.inset });
    await expect.poll(async () => (await frames()).length).toBeGreaterThan(n + 2);
  }
  await page.setViewportSize({ width: W, height: icon.height });
  if (icon.inset) await page.addStyleTag({ content: `:root[data-ios-app]{--win-short:${icon.inset}px}` });
  const before = (await frames()).length;
  await expect.poll(async () => (await frames()).length).toBeGreaterThan(before + 5);
  const all = await frames();
  expect(all[0][0], 'the first frame is laid out as tall as the screen').toBe(SCREEN);
  expect(all.at(-1)![0]).toBe(icon.height);
  for (const [h, y] of all) expect(Math.abs(y + icon.top - SCREEN * .45), `the mark at ${y + icon.top} of the screen, the window ${h}`).toBeLessThanOrEqual(1);
  // and the strip of this launch is there for the next one
  await expect.poll(() => page.evaluate(() => localStorage.getItem('kb-bar')), { timeout: 6000 }).toBe(String(icon.inset ? 0 : icon.top));
});

// Four launch looks, one at random each time (owner, Nov 24 and Dec 30); each draws its rings, in both the usual and the calm motion.
for (const [i, name] of ['planet', 'kb-arcs', 'kb-orbits', 'kb-dial'].entries())
  test(`the launch look: ${name}`, async ({ page, qa }, info) => {
    test.skip(!info.project.name.includes('-375-'), 'one phone size is enough');
    await page.route(/\.js(\?|$)/, (r) => r.abort()); // the boot screen alone
    await page.addInitScript((r) => { Math.random = () => r; }, i / 4 + .1);
    for (const reducedMotion of ['no-preference', 'reduce'] as const) {
      await page.emulateMedia({ reducedMotion });
      await page.goto(qa.url, { waitUntil: 'commit' });
      await page.locator('#boot .mk').first().waitFor();
      expect(await page.evaluate(() => document.documentElement.className.match(/kb-(arcs|orbits|dial)/)?.[0] ?? 'planet')).toBe(name);
      await expect(page.locator('#boot u').first()).toBeVisible({ visible: name !== 'kb-dial' });
      await expect(page.locator('#boot .dl').first()).toBeVisible({ visible: name === 'kb-dial' });
      if (reducedMotion === 'reduce') expect(await page.locator('#boot s').evaluate((s) => s.getAnimations({ subtree: true }).length)).toBe(0);
    }
  });
