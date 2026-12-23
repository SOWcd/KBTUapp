// The Afisha made from scratch, version B (?afisha=b, src/versions/afisha-b), with version A's people, clock, events and
// posters (e2e/afisha-a-snap.spec.ts on its branch): a full week and the same week scrolled, an empty week, the loading
// screen, at 375 px in both themes, and a short recording. For a person to look at beside version A's (e2e/results/ux,
// CI's artifact `ux-*`: never compared, never committed). Named version-b-*: afisha-b-* is the old ?ux=b look's.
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

/** qa.py's events have no cover: by start time, one gets the wide picture, the next the tall poster, the third none;
 *  the second is a partner's. `list`: what the Afisha gets instead (the empty week). */
async function dress(page: Page, list?: () => unknown[]): Promise<void> {
  await page.route((u) => /\/fx\/afa-(tall|wide)\.svg$/.test(u.pathname), (route) =>
    route.fulfill({ contentType: 'image/svg+xml', body: FX[/tall/.test(route.request().url()) ? 'tall' : 'wide'][2] }));
  await page.route((u) => u.pathname === '/api/events', async (route) => {
    const r = await route.fetch();
    const events = ((await r.json()) as Ev[]).sort((a, b) => a.startsAt - b.startsAt).map((e, i) => {
      const k = (['wide', 'tall'] as const)[i % 3];
      return { ...e, cover: k ? { url: `fx/afa-${k}.svg`, thumb: `fx/afa-${k}.svg`, w: FX[k][0], h: FX[k][1], blur: '' } : null, ...(i === 1 ? { guestHost: 'Astana Hub' } : {}) };
    });
    await route.fulfill({ response: r, json: list ? list() : events });
  });
}
const pictures = (page: Page) => page.evaluate(() => Promise.all([...document.images].map((i) => Promise.race([i.decode().catch(() => {}), new Promise((r) => setTimeout(r, 3000))]))));
const afisha = (page: Page) => page.locator('.tab.home .page.scroll');
/** scrolls whatever really scrolls the Afisha (the nearest scrolling box above the hero) */
const scroll = (page: Page, top: number | 'top') => page.locator('.hero-card').evaluate((el, top) => {
  let box: HTMLElement | null = el.parentElement;
  while (box && !(box.scrollHeight > box.clientHeight && /auto|scroll/.test(getComputedStyle(box).overflowY))) box = box.parentElement;
  if (top === 'top') box?.scrollTo({ top: 0, behavior: 'smooth' }); else box?.scrollBy({ top, behavior: top > 300 ? 'instant' : 'smooth' });
}, top);
async function save(page: Page, info: TestInfo, name: string): Promise<void> {
  if (!process.env.PW_WS) return;
  mkdirSync(OUT, { recursive: true });
  await page.screenshot({ path: `${OUT}/version-b-${name}-${info.project.metadata.theme}.png`, animations: 'disabled' });
}

test('version B: a full week', async ({ open, page }, info) => {
  await dress(page);
  const p = await open('Ali', { path: '/?afisha=b' });
  await expect(page.locator('.hero-card')).toBeVisible();
  await page.clock.fastForward(10_000); // the launch's greeting come and gone
  await expect(page.locator('.toast')).toHaveCount(0);
  await pictures(page);
  await p.look('version-b full');
  await save(page, info, 'full');
  for (const n of [2, 3]) {
    await scroll(page, 640);
    await page.waitForTimeout(300);
    await pictures(page);
    await save(page, info, `full-${n}`);
  }
  // each event stands once: the hero is not repeated in the timeline
  const titles = await page.locator('.hero-title, .timeline .ev-title').allTextContents();
  expect(new Set(titles).size).toBe(titles.length);
  // the switch is kept for the session: a reload without it in the address stays on version B
  await page.goto(page.url().replace('?afisha=b', ''));
  await expect(page.locator('.hero-card')).toBeVisible();
});

test('version B: a week with nothing on', async ({ open, page }, info) => {
  await dress(page, () => []);
  const p = await open('Ali', { path: '/?afisha=b' });
  await expect(afisha(page).locator('.empty')).toBeVisible();
  await page.clock.fastForward(10_000);
  await expect(page.locator('.toast')).toHaveCount(0);
  await p.look('version-b empty');
  await save(page, info, 'empty');
});

test('version B: loading', async ({ open, page }, info) => {
  let go = () => {};
  const held = new Promise<void>((done) => { go = done; });
  await page.route((u) => u.pathname === '/api/events', async (route) => { await held; await route.continue().catch(() => {}); });
  await open('Ali', { path: '/?afisha=b' });
  await expect(afisha(page).locator('.loading')).toBeVisible();
  await save(page, info, 'loading');
  go();
  await expect(page.locator('.hero-card')).toBeVisible();
});

test.describe('version B, moving', () => {
  test.use({ reducedMotion: 'no-preference' });
  test('a short recording', async ({ open, page }, info) => {
    test.skip(!process.env.PW_WS, 'a recording for a person: only in the Linux image');
    await dress(page);
    await open('Ali', { path: '/?afisha=b' });
    await expect(page.locator('.hero-card')).toBeVisible();
    await page.waitForTimeout(2500);
    for (let i = 0; i < 6; i++) { await scroll(page, 260); await page.waitForTimeout(600); }
    await scroll(page, 'top');
    await page.waitForTimeout(1200);
    const row = page.locator('.timeline .ev').first();
    await row.evaluate((el) => el.scrollIntoView({ block: 'center', behavior: 'smooth' }));
    await page.waitForTimeout(900);
    await row.click(); // an event opens out of its row
    await page.waitForTimeout(2500);
    const video = page.video();
    await page.close();
    mkdirSync(OUT, { recursive: true });
    await video?.saveAs(`${OUT}/version-b-${info.project.metadata.theme}.webm`);
  });
});
