// The home-screen app's mark stands where the launch picture has it (45% of the screen) from the first painted frame on.
// A cold start on iOS 26 first lays the page out as tall as the screen with no insets, then takes the status bar's strip
// off (index.html --kb-em). A desktop browser has no strip: the window is resized as iOS does it, and the place on the
// screen is the mark's in the window plus where that kind of icon's window starts.
import { test, expect } from './fixtures';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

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
    if (kept !== null) localStorage.setItem('kb-strip', kept);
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
  await expect.poll(() => page.evaluate(() => localStorage.getItem('kb-strip')), { timeout: 6000 }).toBe(String(icon.inset ? 0 : icon.top));
});

test('the launch mark after a start that was told the whole screen for 3 s stays at 45%', async ({ page, qa }, info) => {
  test.skip(!info.project.name.includes('-375-'), 'one phone size: the test sets its own');
  await page.setViewportSize({ width: W, height: SCREEN });
  await page.route(/\.js(\?|$)/, (r) => r.abort());
  await page.addInitScript((SCREEN) => {
    Object.defineProperty(navigator, 'standalone', { value: true });
    Object.defineProperty(screen, 'width', { value: 402 });
    Object.defineProperty(screen, 'height', { value: SCREEN });
    localStorage.setItem('kb-bar', '0'); // what such a start left behind before Jan 1
  }, SCREEN);
  const centre = () => page.locator('#boot .em').filter({ visible: true }).first().evaluate((m) => { const r = m.getBoundingClientRect(); return r.top + r.height / 2; });
  await page.goto(qa.url, { waitUntil: 'commit' });
  expect(Math.abs(await centre() + BAR - SCREEN * .45)).toBeLessThanOrEqual(1);
  await page.waitForTimeout(3500); // the script measures at 3 s
  expect(await page.evaluate(() => localStorage.getItem('kb-strip'))).toBeNull();
  await page.reload({ waitUntil: 'commit' });
  expect(Math.abs(await centre() + BAR - SCREEN * .45)).toBeLessThanOrEqual(1);
});

// The launch looks, one at random each time and never the last one again (owner, Nov 24, Dec 30 and Jan 2): each draws its
// rings, in both the usual and the calm motion. index.html's own list: a look added there is tested here.
const looks = (JSON.parse(readFileSync(join(import.meta.dirname, '..', 'index.html'), 'utf8').match(/var L = (\[[^\]]*\])/)![1].replace(/'/g, '"')) as string[])
  .map((l) => l || 'planet');
const lookOf = () => document.documentElement.className.match(/kb-\w+/)?.[0] ?? 'planet';

test('the launch look is never the same twice in a row, and storage refused still picks one', async ({ page, qa }, info) => {
  test.skip(!info.project.name.includes('-375-'), 'one phone size is enough');
  await page.route(/\.js(\?|$)/, (r) => r.abort());
  const seen: string[] = [];
  for (let n = 0; n < 24; n++) {
    await page.goto(qa.url, { waitUntil: 'commit' });
    await page.locator('#boot .mk').first().waitFor();
    seen.push(await page.evaluate(lookOf));
  }
  for (let n = 1; n < seen.length; n++) expect(seen[n], `launch ${n + 1} after ${seen[n - 1]}`).not.toBe(seen[n - 1]);
  expect(new Set(seen).size).toBeGreaterThan(looks.length / 2);
  await page.addInitScript(() => { Object.defineProperty(window, 'localStorage', { get() { throw new Error('refused'); } }); });
  await page.goto(qa.url, { waitUntil: 'commit' });
  await page.locator('#boot .mk').first().waitFor();
  expect(looks).toContain(await page.evaluate(lookOf));
});

for (const [i, name] of looks.entries()) {
  test(`the launch look: ${name}`, async ({ page, qa }, info) => {
    test.skip(!info.project.name.includes('-375-'), 'one phone size is enough');
    await page.route(/\.js(\?|$)/, (r) => r.abort()); // the boot screen alone
    await page.addInitScript((r) => { Math.random = () => r; localStorage.removeItem('kb-look'); }, (i + .5) / looks.length); // each open forgets the last look
    for (const reducedMotion of ['no-preference', 'reduce'] as const) {
      await page.emulateMedia({ reducedMotion });
      await page.goto(qa.url, { waitUntil: 'commit' });
      await page.locator('#boot .mk').first().waitFor();
      expect(await page.evaluate(lookOf)).toBe(name);
      await expect(page.locator('#boot :is(u,.dl)').filter({ visible: true }).first()).toBeVisible();
      await expect(page.locator('#boot .dl').first()).toBeVisible({ visible: name === 'kb-dial' || name === 'kb-burst' });
      if (reducedMotion === 'reduce') expect(await page.locator('#boot s').evaluate((s) => s.getAnimations({ subtree: true }).length)).toBe(0);
    }
  });

  // the first four looks' parts are read from their gradient stops; the later ones are judged on WebKit's pixels
  // (launch-looks.spec.ts and its film)
  if (i < 4) test(`launch paint has comparable contrast in both themes: ${name}`, async ({ page, qa }, info) => {
    test.skip(info.project.metadata.theme !== 'dark', 'each comparison opens both themes');
    await page.route(/\.js(\?|$)/, (r) => r.abort());
    await page.addInitScript((r) => { Math.random = () => r; localStorage.removeItem('kb-look'); }, (i + .5) / looks.length); // each open forgets the last look
    const measure = async (colorScheme: 'dark' | 'light') => {
      // Both themes have the same paths and fades. Read their settled paint at named gradient stops and SVG strokes.
      await page.emulateMedia({ colorScheme, reducedMotion: 'reduce' });
      await page.goto(qa.url);
      await expect(page.locator('html')).toHaveAttribute('data-boot', colorScheme);
      return page.locator('#boot').evaluate((boot, look) => {
        type Paint = readonly [number, number, number, number];
        const color = (value: string, current = ''): Paint => {
          if (value.toLowerCase() === 'transparent') return [0, 0, 0, 0]; // WebKit keeps the word
          const rgb = (value.toLowerCase() === 'currentcolor' ? current : value).match(/[\d.]+/g)?.map(Number);
          if (!rgb || rgb.length < 3) throw new Error(`Expected a computed RGB color, got ${value}`);
          return [rgb[0], rgb[1], rgb[2], rgb[3] ?? 1];
        };
        const stops = (gradient: string, ink: string) =>
          (gradient.match(/rgba?\([^)]*\)|currentcolor|transparent/gi) ?? []).map((stop) => color(stop, ink));
        const over = (ink: Paint, ground: Paint, opacity: number): Paint => {
          const a = ink[3] * opacity;
          const channel = (c: number) => ground[c] + (ink[c] - ground[c]) * a;
          return [channel(0), channel(1), channel(2), 1];
        };
        // CIE L* measures the distance in perceived lightness in either direction, after sRGB alpha compositing.
        const lightness = ([r, g, b]: Paint) => {
          const linear = (v: number) => v / 255 <= .04045 ? v / 255 / 12.92 : ((v / 255 + .055) / 1.055) ** 2.4;
          const y = .2126 * linear(r) + .7152 * linear(g) + .0722 * linear(b);
          return y <= 216 / 24389 ? y * 24389 / 27 : 116 * Math.cbrt(y) - 16;
        };
        const ground = color(getComputedStyle(boot).backgroundColor);
        const glow = getComputedStyle(boot.querySelector('s')!, '::before');
        const [lit] = stops(glow.backgroundImage, glow.color);
        const scale = glow.transform === 'none' ? 1 : new DOMMatrixReadOnly(glow.transform).a;
        const glowRadius = parseFloat(glow.width) * scale / 2;
        const contrast = (ink: Paint, opacity: number, radius: number) => {
          const behind = over(lit, ground, Math.max(0, 1 - radius / glowRadius));
          return Math.abs(lightness(over(ink, behind, opacity)) - lightness(behind));
        };
        const profile: Record<string, number> = {}; // the ground's own light is left out: white on near-white has no room, a dark one is a smudge

        const legend = getComputedStyle(boot.querySelector('.lg svg')!);
        const mask = stops(legend.maskImage, legend.color)[1][3]; // the quietest side of the rotating legend
        const text = getComputedStyle(boot.querySelector('.lg text')!);
        const circle = getComputedStyle(boot.querySelector('.lg circle')!);
        profile['legend text'] = contrast(color(text.fill, text.color), Number(text.opacity) * mask, 80);
        profile['legend circle'] = contrast(color(circle.stroke, circle.color), Number(circle.opacity) * mask, 60);

        const rings = [...boot.querySelectorAll('u')];
        for (const [index, ring] of rings.entries()) {
          if (getComputedStyle(ring).display === 'none') continue;
          const n = index + 1, radius = ring.getBoundingClientRect().width / 2;
          const outer = getComputedStyle(ring, '::before'), inner = getComputedStyle(ring, '::after');
          if (look !== 'kb-dial') {
            const [tail, more] = stops(outer.backgroundImage, outer.color); // the arc's head is the ink itself; WebKit leaves a clear tail out
            profile[`ring ${n}`] = contrast(color(outer.color), Number(outer.opacity), radius);
            if (more && tail[3]) profile[`trail ${n}`] = contrast(tail, Number(outer.opacity), radius);
          }
          if (look === 'kb-arcs') {
            profile[`inner arc ${n}`] = contrast(color(inner.color), Number(inner.opacity), radius - parseFloat(inner.left));
          } else if (look === 'planet' || look === 'kb-dial') {
            const [point, halo] = stops(inner.backgroundImage, inner.color);
            const distance = radius - parseFloat(inner.top) - parseFloat(inner.height) / 2;
            profile[`point ${n}`] = contrast(point, Number(inner.opacity), distance);
            profile[`point halo ${n}`] = contrast(halo, Number(inner.opacity), distance);
          }
        }
        if (look === 'kb-dial') {
          [...boot.querySelectorAll<SVGCircleElement>('.dl circle')].forEach((tick, i) => {
            const style = getComputedStyle(tick);
            profile[`dial ticks ${i + 1}`] = contrast(color(style.stroke, style.color), Number(style.opacity), tick.r.baseVal.value);
          });
        }
        return profile;
      }, name);
    };
    const dark = await measure('dark'), light = await measure('light');
    console.log(`${name} L* distance [dark, light]: ${JSON.stringify(Object.fromEntries(
      Object.entries(dark).map(([part, value]) => [part, [Number(value.toFixed(1)), Number(light[part].toFixed(1))]]),
    ))}`);
    expect(Object.keys(light)).toEqual(Object.keys(dark));
    for (const [part, value] of Object.entries(dark)) {
      expect(value, `${part} is visible in dark`).toBeGreaterThan(0);
      expect.soft(light[part], `${part} keeps at least 95% of the dark theme's lightness difference`).toBeGreaterThanOrEqual(value * .95);
    }
  });
}
