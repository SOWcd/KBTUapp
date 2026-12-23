// The Afisha made from scratch, version A (?afisha=a, src/versions/afisha-a): the line of time with a tall poster, a
// wide picture and events with none, an empty week and the loading screen, at 375 px in both themes, and a short
// recording. For a person to look at (e2e/results/ux, CI's artifact `ux-*`: never compared, never committed).
import { mkdirSync } from 'node:fs';
import type { Page, TestInfo } from '@playwright/test';
import { test, expect } from './fixtures';

const OUT = 'e2e/results/ux';
const FX = {
  tall: [900, 1200, `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 1200"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#ff5a3c"/><stop offset=".55" stop-color="#c2185b"/><stop offset="1" stop-color="#2a0f4f"/></linearGradient></defs>
    <rect width="900" height="1200" fill="url(#g)"/><circle cx="640" cy="330" r="250" fill="#ffd23f"/>
    <text x="70" y="1010" font-family="sans-serif" font-weight="800" font-size="170" fill="#fff">OPEN MIC</text><text x="76" y="1090" font-family="sans-serif" font-weight="600" font-size="44" letter-spacing="8" fill="#fff">STAND-UP AND MUSIC</text></svg>`],
  wide: [1600, 900, `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 900"><rect width="1600" height="900" fill="#fbfaf5"/><circle cx="1250" cy="300" r="210" fill="#ffe45c"/>
    <rect x="-80" y="610" width="1800" height="70" fill="#e5322d" transform="rotate(-6 800 640)"/>
    <text x="90" y="470" font-family="sans-serif" font-weight="800" font-size="230" fill="#111">GAMES</text><text x="96" y="560" font-family="sans-serif" font-weight="600" font-size="48" letter-spacing="8" fill="#555">BOARD GAMES NIGHT</text></svg>`],
} as const;
type Ev = { startsAt: number };
// at the file's top: a recording option inside a describe is refused (it forces a new worker)
test.use({ video: { mode: 'on', size: { width: 375, height: 812 } } });

/** qa.py's events have no cover: by start time, one gets the tall poster, the next the wide picture, the third none;
 *  the second is a partner's. `list`: what the Afisha gets instead (the empty week). */
async function dress(page: Page, list?: () => unknown[]): Promise<void> {
  await page.route((u) => /\/fx\/afa-(tall|wide)\.svg$/.test(u.pathname), (route) =>
    route.fulfill({ contentType: 'image/svg+xml', body: FX[/tall/.test(route.request().url()) ? 'tall' : 'wide'][2] }));
  await page.route((u) => u.pathname === '/api/events', async (route) => {
    const r = await route.fetch();
    const events = ((await r.json()) as Ev[]).sort((a, b) => a.startsAt - b.startsAt).map((e, i) => {
      const k = (['tall', 'wide'] as const)[i % 3];
      return { ...e, cover: k ? { url: `fx/afa-${k}.svg`, thumb: `fx/afa-${k}.svg`, w: FX[k][0], h: FX[k][1], blur: '' } : null, ...(i === 1 ? { guestHost: 'Astana Hub' } : {}) };
    });
    await route.fulfill({ response: r, json: list ? list() : events });
  });
}
const pictures = (page: Page) => page.evaluate(() => Promise.all([...document.images].map((i) => Promise.race([i.decode().catch(() => {}), new Promise((r) => setTimeout(r, 3000))]))));
async function save(page: Page, info: TestInfo, name: string): Promise<void> {
  if (!process.env.PW_WS) return;
  mkdirSync(OUT, { recursive: true });
  await page.screenshot({ path: `${OUT}/afisha-a-${name}-${info.project.metadata.theme}.png`, animations: 'disabled' });
}

test('version A: a full week', async ({ open, page }, info) => {
  await dress(page);
  const p = await open('Ali', { path: '/?afisha=a' });
  await expect(page.locator('.afa .row.ev').first()).toBeVisible();
  await page.clock.fastForward(10_000); // the launch's greeting come and gone
  await expect(page.locator('.toast')).toHaveCount(0);
  await pictures(page);
  await p.look('afisha-a full');
  await save(page, info, 'full');
  for (const n of [2, 3]) {
    await page.locator('.afa').evaluate((el) => el.scrollBy(0, 640));
    await pictures(page);
    await save(page, info, `full-${n}`);
  }
  // each event stands on the line once
  const titles = await page.locator('.afa .row.ev .title').allTextContents();
  expect(new Set(titles).size).toBe(titles.length);
  // the switch is kept for the session: a reload without it in the address stays on version A
  await page.goto(page.url().replace('?afisha=a', ''));
  await expect(page.locator('.afa')).toBeVisible();
});

test('version A: a week with nothing on', async ({ open, page }, info) => {
  await dress(page, () => []);
  const p = await open('Ali', { path: '/?afisha=a' });
  await expect(page.locator('.afa .line').first()).toBeVisible();
  await page.clock.fastForward(10_000);
  await expect(page.locator('.toast')).toHaveCount(0);
  await p.look('afisha-a empty');
  await save(page, info, 'empty');
});

test('version A: loading', async ({ open, page }, info) => {
  let go = () => {};
  const held = new Promise<void>((done) => { go = done; });
  await page.route((u) => u.pathname === '/api/events', async (route) => { await held; await route.continue().catch(() => {}); });
  await open('Ali', { path: '/?afisha=a' });
  await expect(page.locator('.afa [aria-busy]')).toBeVisible();
  await save(page, info, 'loading');
  go();
  await expect(page.locator('.afa .row.ev').first()).toBeVisible();
});

test.describe('version A, moving', () => {
  test.use({ reducedMotion: 'no-preference' });
  test('a short recording', async ({ open, page }, info) => {
    test.skip(!process.env.PW_WS, 'a recording for a person: only in the Linux image');
    await dress(page);
    await open('Ali', { path: '/?afisha=a' });
    await expect(page.locator('.afa .row.ev').first()).toBeVisible();
    await page.waitForTimeout(2500);
    await page.locator('.afa .sd:not(:disabled)').nth(1).click(); // a day in the strip: the line runs to it
    await page.waitForTimeout(1500);
    for (let i = 0; i < 6; i++) { await page.locator('.afa').evaluate((el) => el.scrollBy({ top: 260, behavior: 'smooth' })); await page.waitForTimeout(600); }
    await page.locator('.afa').evaluate((el) => el.scrollTo({ top: 0, behavior: 'smooth' }));
    await page.waitForTimeout(1200);
    await page.locator('.afa .row.ev .open').first().click(); // an event opens out of its place on the line
    await page.waitForTimeout(2500);
    const video = page.video();
    await page.close();
    mkdirSync(OUT, { recursive: true });
    await video?.saveAs(`${OUT}/afisha-a-${info.project.metadata.theme}.webm`);
  });
});
