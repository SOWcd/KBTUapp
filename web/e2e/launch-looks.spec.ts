// The launch looks (index.html #boot: one ring layer of several around the still emblem, a different one each launch) as
// the phone paints them. WebKit, as on an iPhone: a ring that Chromium draws may come out blank there, and the looks' other
// tests read computed styles only. The boot screen alone, served from index.html itself: no app, no server.
//   motion: the whole orbits are read off the pixels along their own circles, both themes;
//   film: (LAUNCH_LOOKS=1, .github/workflows/launch-looks.yml) each look's first 3 s, a picture each 40 ms of its clock.
import { test, expect, type Page } from '@playwright/test';
import { readFileSync, mkdirSync } from 'node:fs';
import { join } from 'node:path';

const html = readFileSync(join(import.meta.dirname, '..', 'index.html'), 'utf8');
const LOOKS = JSON.parse(html.match(/var L = (\[[^\]]*\])/)![1].replace(/'/g, '"')) as string[];
const name = (look: string) => look.replace('kb-', '') || 'planet';

async function open(page: Page, look: string) {
  await page.route('http://boot.test/**', (r) => new URL(r.request().url()).pathname === '/'
    ? r.fulfill({ body: html, contentType: 'text/html' }) : r.abort());
  await page.addInitScript((i) => {
    Math.random = () => i;
    (window as unknown as { __kbStarted: boolean }).__kbStarted = true; // no app here: the boot watchdog must not reload
  }, (LOOKS.indexOf(look) + .5) / LOOKS.length);
  await page.goto('http://boot.test/');
  await page.locator('#boot .mk').first().waitFor();
  expect(await page.evaluate(() => document.documentElement.className.match(/kb-\w+/)?.[0] ?? '')).toBe(look);
}
// every animation held from its first frame (a finished intro leaves getAnimations), then set to one moment of its clock
const hold = (page: Page) => page.addInitScript(() => {
  const h = () => { for (const a of document.getAnimations()) a.pause(); requestAnimationFrame(h); };
  requestAnimationFrame(h);
});
const at = (page: Page, t: number) => page.evaluate((t) => {
  for (const a of document.getAnimations()) { a.pause(); a.currentTime = t; }
  return new Promise(requestAnimationFrame); // painted before the picture
}, t);

// The planet's and the orbits' rings are whole circles: each must stand out from the ground beside it along most of its
// length (the planet's outer two once stood at a third of their light, and a phone showed only the two bodies).
for (const look of ['', 'kb-orbits']) test(`motion: the launch look ${name(look)} draws whole orbits`, async ({ page }, info) => {
  await hold(page);
  await open(page, look);
  // a picture taken while WebKit is busy may come before the held frame is painted: looked at again, up to a few times
  await expect.poll(async () => {
    await at(page, 1600);
    const png = (await page.screenshot()).toString('base64');
    const rings = await page.evaluate(async (png) => {
      const img = new Image();
      img.src = `data:image/png;base64,${png}`;
      await img.decode();
      const c = document.createElement('canvas'), x = c.getContext('2d', { willReadFrequently: true })!, k = img.width / innerWidth;
      c.width = img.width; c.height = img.height;
      x.drawImage(img, 0, 0);
      const luma = (px: number, py: number) => { const d = x.getImageData(Math.round(px * k), Math.round(py * k), 1, 1).data; return (d[0] + d[1] + d[2]) / 3; };
      return [...document.querySelectorAll('#boot u')].filter((u) => getComputedStyle(u).display !== 'none').map((u) => {
        const b = u.getBoundingClientRect(), r = u.clientWidth / 2 - parseFloat(getComputedStyle(u, '::before').borderTopWidth) / 2, seen: number[] = [];
        for (let a = 0; a < 360; a += 1) {
          const p = (d: number) => [b.left + b.width / 2 + d * Math.sin(a * Math.PI / 180), b.top + b.height / 2 - d * Math.cos(a * Math.PI / 180)];
          const [px, py] = p(r);
          if (px < 8 || py < 8 || px >= innerWidth - 8 || py >= innerHeight - 8) continue;
          // the line's strongest pixel across its width against the ground 6 px either side (lighter in dark, darker in light)
          const ground = (luma(...p(r - 6) as [number, number]) + luma(...p(r + 6) as [number, number])) / 2;
          seen.push(Math.max(...[-1.5, -.75, 0, .75, 1.5].map((d) => Math.abs(luma(...p(r + d) as [number, number]) - ground))));
        }
        return seen.sort((m, n) => m - n)[seen.length >> 1];
      });
    }, png);
    console.log(`LOOK ${name(look)} ${info.project.metadata.theme} median ring contrast ${JSON.stringify(rings)}`);
    return Math.min(...rings);
  }, { message: 'every ring stands out from the ground along half its circle', timeout: 20_000 }).toBeGreaterThan(15);
});

test.describe('film', () => {
  test.skip(!process.env.LAUNCH_LOOKS, 'its own workflow');
  test.use({ deviceScaleFactor: 2 });
  for (const [i, look] of LOOKS.entries()) test(`film: launch look ${i + 1} ${name(look)}`, async ({ page }, info) => {
    test.setTimeout(600_000);
    const dir = join(import.meta.dirname, 'results', 'launch-looks', String(info.project.metadata.theme), `${i + 1}-${name(look)}`);
    mkdirSync(dir, { recursive: true });
    await hold(page);
    await open(page, look);
    for (let t = 0; t < 3000; t += 40) {
      await at(page, t);
      await page.screenshot({ path: join(dir, `${String(t).padStart(4, '0')}.png`) });
    }
  });
});
