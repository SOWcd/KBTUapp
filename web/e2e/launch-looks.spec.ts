// The launch looks (index.html #boot: one ring layer of several around the still emblem, a different one each launch) as
// the phone paints them. WebKit, as on an iPhone: a ring that Chromium draws may come out blank there, and the looks' other
// tests read computed styles only. The boot screen alone, served from index.html itself: no app, no server.
//   motion: each visible ring is read off the pixels along its own circle, both themes;
//   film: (LAUNCH_LOOKS=1, .github/workflows/launch-looks.yml) each look's first 3 s, a picture each 80 ms of its clock.
import { test, expect, type Page } from '@playwright/test';
import { readFileSync, mkdirSync } from 'node:fs';
import { join } from 'node:path';

const html = readFileSync(join(import.meta.dirname, '..', 'index.html'), 'utf8');
const LOOKS = JSON.parse(html.match(/var L = (\[[^\]]*\])/)![1].replace(/'/g, '"')) as string[];
const name = (look: string) => look.replace('kb-', '') || 'planet';

async function open(page: Page, look: string) {
  await page.route('http://boot.test/**', (r) => new URL(r.request().url()).pathname === '/'
    ? r.fulfill({ body: html, contentType: 'text/html' }) : r.abort());
  await page.addInitScript((i) => { Math.random = () => i; }, (LOOKS.indexOf(look) + .5) / LOOKS.length);
  await page.goto('http://boot.test/');
  await page.locator('#boot .mk').first().waitFor();
  expect(await page.evaluate(() => document.documentElement.className.match(/kb-\w+/)?.[0] ?? '')).toBe(look);
}
// every animation held at one moment of its own clock
const at = (page: Page, t: number) => page.evaluate((t) => { for (const a of document.getAnimations()) { a.pause(); a.currentTime = t; } }, t);

for (const look of LOOKS) test(`motion: every ring of the launch look ${name(look)} is painted`, async ({ page }, info) => {
  await open(page, look);
  for (const diag of process.env.LAUNCH_LOOKS ? ['as is', 'no mask', 'solid'] : ['as is']) {
  if (diag === 'no mask') await page.addStyleTag({ content: '#boot u:before,#boot u:after{-webkit-mask:none!important;mask:none!important}' });
  if (diag === 'solid') await page.addStyleTag({ content: '#boot u:before{background:currentColor border-box!important;opacity:1!important}' });
  await at(page, 1600);
  const png = (await page.screenshot()).toString('base64');
  // the brightest distance from the ground along each ring's own circle, 0-255
  const rings = await page.evaluate(async (png) => {
    const img = new Image();
    img.src = `data:image/png;base64,${png}`;
    await img.decode();
    const c = document.createElement('canvas'), x = c.getContext('2d', { willReadFrequently: true })!, k = img.width / innerWidth;
    c.width = img.width; c.height = img.height;
    x.drawImage(img, 0, 0);
    const luma = (px: number, py: number) => { const d = x.getImageData(Math.round(px * k), Math.round(py * k), 1, 1).data; return (d[0] + d[1] + d[2]) / 3; };
    const boot = document.getElementById('boot')!, gr = getComputedStyle(boot).backgroundColor.match(/\d+/g)!.map(Number);
    const ground = (gr[0] + gr[1] + gr[2]) / 3;
    return [...boot.querySelectorAll('u')].filter((u) => getComputedStyle(u).display !== 'none').map((u) => {
      const b = u.getBoundingClientRect(), r = u.offsetWidth / 2 - parseFloat(getComputedStyle(u, '::before').borderTopWidth) / 2;
      let best = 0;
      for (let a = 0; a < 360; a += .5) {
        const px = b.left + b.width / 2 + r * Math.sin(a * Math.PI / 180), py = b.top + b.height / 2 - r * Math.cos(a * Math.PI / 180);
        if (px < 0 || py < 0 || px >= innerWidth || py >= innerHeight) continue;
        best = Math.max(best, Math.abs(luma(px, py) - ground));
      }
      return Math.round(best);
    });
  }, png);
  console.log(`LOOK ${name(look)} ${info.project.metadata.theme} ${diag} rings ${JSON.stringify(rings)}`);
  if (diag === 'as is') for (const [i, v] of rings.entries()) expect.soft(v, `ring ${i + 1} stands out from the ground`).toBeGreaterThan(24);
  }
});

test.describe('film', () => {
  test.skip(!process.env.LAUNCH_LOOKS, 'its own workflow');
  test.use({ deviceScaleFactor: 2 });
  for (const [i, look] of LOOKS.entries()) test(`film: launch look ${i + 1} ${name(look)}`, async ({ page }, info) => {
    test.setTimeout(600_000);
    const dir = join(import.meta.dirname, 'results', 'launch-looks', String(info.project.metadata.theme), `${i + 1}-${name(look)}`);
    mkdirSync(dir, { recursive: true });
    await open(page, look);
    for (let t = 0; t < 3000; t += 80) {
      await at(page, t);
      await page.screenshot({ path: join(dir, `${String(t).padStart(4, '0')}.png`) });
    }
  });
});
