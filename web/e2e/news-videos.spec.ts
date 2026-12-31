// A club's YouTube and TikTok videos play in place in News and in the Feed (screens/afisha/NewsVideo.svelte): nothing is asked of YouTube
// or TikTok before the tap, the tap loads the network's player, one plays at a time, the link button stays. Pictures at 375
// and 320 px in both themes for a person to look at (e2e/results/nvideos, CI's artifact `nvideos-<n>`; nothing compared).
// The covers are drawn here and the players are stand-ins: a test asks nothing of either network.
import { mkdirSync } from 'node:fs';
import type { Page } from '@playwright/test';
import { test, expect, type Qa } from './fixtures';
import ru from '../src/lib/i18n/ru';

const OUT = 'e2e/results/nvideos';
const YT = 'Spring concert: the full recording', TT = 'Backstage before the show', PHOTO = 'Rehearsal moves to the Atrium';
const cover = (w: number, h: number, a: string, b: string) => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}">
  <defs><radialGradient id="g" cx="50%" cy="38%" r="75%"><stop offset="0" stop-color="${a}"/><stop offset="1" stop-color="${b}"/></radialGradient></defs>
  <rect width="${w}" height="${h}" fill="url(#g)"/><ellipse cx="${w / 2}" cy="${h * 0.86}" rx="${w * 0.46}" ry="${h * 0.1}" fill="#000" opacity=".45"/>
  <circle cx="${w / 2}" cy="${h * 0.42}" r="${Math.min(w, h) * 0.11}" fill="#f4e9da"/><rect x="${w / 2 - Math.min(w, h) * 0.14}" y="${h * 0.52}" width="${Math.min(w, h) * 0.28}" height="${h * 0.3}" rx="${Math.min(w, h) * 0.08}" fill="#f4e9da"/></svg>`;

async function shot(page: Page, name: string) {
  mkdirSync(OUT, { recursive: true });
  const was = await page.evaluate(() => document.documentElement.dataset.theme!);
  for (const theme of ['dark', 'light']) {
    await page.evaluate((x) => { document.documentElement.dataset.theme = x; }, theme);
    await page.screenshot({ path: `${OUT}/${name}-${theme}.png`, animations: 'disabled' });
  }
  await page.evaluate((x) => { document.documentElement.dataset.theme = x; }, was);
}

/** The club's posts, their pictures and the networks' stand-ins; what is asked of the networks lands in the list. */
async function seed(page: Page, qa: Qa): Promise<string[]> {
  // qa.py seeds one official club: its three posts, the two videos newest
  qa.sql(`INSERT INTO posts (org_id, author_id, title, body, created_at)
    SELECT (SELECT id FROM orgs WHERE kind = 'club' AND official = 1 ORDER BY id LIMIT 1), 1, column1, column2, CAST(strftime('%s', 'now') AS INTEGER) - column3 * 3600 FROM (VALUES
      ('${YT}', 'https://www.youtube.com/watch?v=dQw4w9WgXcQ', 1),
      ('${TT}', 'Ten minutes to go, nobody can find the capo.' || char(10) || char(10) || 'https://www.tiktok.com/@openmic/video/7412345678901234567', 2),
      ('${PHOTO}', 'This week we meet in the Atrium, bring friends.', 3));`);
  // the covers the server would have saved from each network (feeds.py), and stand-ins for the networks' players
  await page.route('**/api/posts?scope=all', async (route) => {
    const posts = await (await route.fetch()).json() as { title: string; photo: unknown }[];
    for (const p of posts) {
      if (p.title === YT) p.photo = { url: '/nv-yt.svg', thumb: '/nv-yt.svg', w: 1280, h: 720, blur: '' };
      if (p.title === TT) p.photo = { url: '/nv-tt.svg', thumb: '/nv-tt.svg', w: 720, h: 1280, blur: '' };
      if (p.title === PHOTO) p.photo = { url: '/nv-ph.svg', thumb: '/nv-ph.svg', w: 1000, h: 1250, blur: '', color: '#3a2c50' };
    }
    await route.fulfill({ json: posts });
  });
  await page.route('**/nv-yt.svg', (r) => r.fulfill({ contentType: 'image/svg+xml', body: cover(1280, 720, '#b5532f', '#1d1320') }));
  await page.route('**/nv-tt.svg', (r) => r.fulfill({ contentType: 'image/svg+xml', body: cover(720, 1280, '#2f6f73', '#0d1418') }));
  await page.route('**/nv-ph.svg', (r) => r.fulfill({ contentType: 'image/svg+xml', body: cover(1000, 1250, '#8d6ab8', '#2a1f3d') }));
  const asked: string[] = [];
  await page.route(/^https:\/\/([\w-]+\.)*(youtube(-nocookie)?\.com|youtu\.be|ytimg\.com|tiktok\.com|googlevideo\.com)\//, (r) => {
    asked.push(r.request().url());
    return r.fulfill({ contentType: 'text/html', body: '<body style="margin:0;height:100vh;display:grid;place-items:center;background:#000;color:#777;font:13px system-ui">the network\'s player (a stand-in in tests)</body>' });
  });
  return asked;
}

const WIDTHS = [[375, 812], [320, 640]] as const;
for (const [width, height] of WIDTHS) test(`club videos in News, ${width}`, async ({ open, page, qa }) => {
  await page.setViewportSize({ width, height });
  const asked = await seed(page, qa);

  await open('Ali', { path: `/?startapp=news` });
  await page.bringToFront(); // animations need a visible page
  const news = page.getByRole('dialog', { name: ru['page.news'], exact: true });
  const yt = news.locator('article', { hasText: YT }), tt = news.locator('article', { hasText: TT });
  await expect(yt).toBeVisible();
  await expect(yt.locator('img[src="/nv-yt.svg"]')).toBeVisible();
  // a lazy picture below the screen never decodes: 3 s at most, as snap.spec.ts
  await page.evaluate(() => Promise.all([...document.images].map((i) => Promise.race([i.decode().catch(() => {}), new Promise((r) => setTimeout(r, 3000))]))));
  // the way out to the network is there
  await expect(yt.getByRole('button', { name: 'YouTube', exact: true })).toBeVisible();
  await shot(page, `${width}-feed`);
  await tt.scrollIntoViewIfNeeded();
  await shot(page, `${width}-tiktok`);
  await expect(tt.getByRole('button', { name: 'TikTok', exact: true })).toBeVisible();
  expect(asked, 'nothing asked of YouTube or TikTok before a tap').toEqual([]);
  const play = new RegExp(`^${ru['tg.video']}`);

  await yt.scrollIntoViewIfNeeded();
  await yt.getByRole('button', { name: play }).click();
  await expect(yt.locator('iframe.ready')).toBeVisible();
  expect(asked).toEqual(['https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?autoplay=1&playsinline=1&rel=0']);
  await expect(yt.getByRole('heading', { name: YT })).toBeVisible();
  await shot(page, `${width}-playing`);
  // one at a time: the next video takes the first one's player away, and its cover is back
  await tt.getByRole('button', { name: play }).click();
  await expect(tt.locator('iframe.ready')).toBeVisible();
  await expect(yt.locator('iframe')).toHaveCount(0);
  await expect(yt.getByRole('button', { name: play })).toBeVisible();
  expect(asked[1]).toBe('https://www.tiktok.com/player/v1/7412345678901234567?autoplay=1&rel=0&description=0&music_info=0');
  await tt.locator('iframe').scrollIntoViewIfNeeded();
  await shot(page, `${width}-playing-tiktok`);
});

for (const [width, height] of WIDTHS) test(`club videos in the Feed, ${width}`, async ({ open, page, qa }) => {
  await page.setViewportSize({ width, height });
  const asked = await seed(page, qa);
  const phone = await open('Ali', { path: '/?startapp=feed' });
  await page.bringToFront();
  const feed = page.getByRole('dialog', { name: ru['page.feed'], exact: true }), slides = feed.locator('.slide');
  const slide = (name: string) => feed.getByRole('group', { name, exact: true });
  const go = async (name: string) => { await slide(name).evaluate((el) => el.scrollIntoView()); await expect(slide(name)).toBeInViewport({ ratio: 0.9 }); };
  const yt = slide(YT), tt = slide(TT), play = new RegExp(`^${ru['tg.video']}`);
  await expect(yt).toBeAttached();

  // events lead; every slide passed by asks nothing of the networks
  const names = await slides.evaluateAll((all) => all.map((el) => (el.getAttribute('role') === 'group' ? el.getAttribute('aria-label') : null)));
  const events = names.filter((n, i) => n === null && i < names.length - 1).length;
  expect(names.findIndex((n) => n !== null)).toBe(Math.min(3, events));
  expect(names.filter((n) => n)).toEqual(expect.arrayContaining([YT, TT, PHOTO]));
  for (let i = 0; i < names.length; i++) { await slides.nth(i).evaluate((el) => el.scrollIntoView()); await expect(slides.nth(i)).toBeInViewport({ ratio: 0.9 }); }
  await go(PHOTO);
  await expect(slide(PHOTO).locator('img[src="/nv-ph.svg"]')).toBeVisible();
  await shot(page, `${width}-inrow-photo`);
  await go(YT);
  await expect(yt.locator('img[src="/nv-yt.svg"]')).toBeVisible();
  await phone.look('Feed, a YouTube slide');
  await shot(page, `${width}-inrow-youtube`);
  await go(TT);
  await expect(tt.locator('img[src="/nv-tt.svg"]')).toBeVisible();
  await shot(page, `${width}-inrow-tiktok`);
  expect(asked, 'nothing asked of YouTube or TikTok before a tap').toEqual([]);

  // the tap plays it above its words; leaving the slide takes the player, and its sound, away
  await tt.getByRole('button', { name: play }).click();
  await expect(tt.locator('iframe.ready')).toBeVisible();
  expect(asked).toEqual(['https://www.tiktok.com/player/v1/7412345678901234567?autoplay=1&rel=0&description=0&music_info=0']);
  const player = (await tt.locator('iframe').boundingBox())!, words = (await tt.getByRole('heading', { name: TT }).boundingBox())!;
  expect(player.y + player.height).toBeLessThanOrEqual(words.y);
  await shot(page, `${width}-inrow-playing`);
  await go(YT);
  await expect(feed.locator('iframe')).toHaveCount(0);
  // so does the club's page over it; Back is the Feed again, silent
  await yt.getByRole('button', { name: play }).click();
  await expect(yt.locator('iframe.ready')).toBeVisible();
  await yt.locator('button.org').click();
  await expect(page.getByRole('dialog')).toHaveCount(2);
  await expect(feed.locator('iframe')).toHaveCount(0);
  await phone.back.press();
  await expect(page.getByRole('dialog')).toHaveCount(1);

  // no network: the slide says so, its link stands ready
  await page.evaluate(() => Object.defineProperty(navigator, 'onLine', { value: false, configurable: true }));
  await yt.getByRole('button', { name: play }).click();
  await expect(yt.getByRole('alert')).toHaveText(ru['feed.noPlay']);
  await expect(yt.getByRole('button', { name: 'YouTube', exact: true })).toBeVisible();
  await expect(feed.locator('iframe')).toHaveCount(0);
  await shot(page, `${width}-inrow-failed`);

  // taken down since the phone's copy was made: it leaves the Feed, the others stay
  qa.sql(`UPDATE posts SET hidden_at = CAST(strftime('%s', 'now') AS INTEGER) WHERE title = '${TT}'`);
  await open('Ali', { path: '/?startapp=feed' });
  await expect(yt).toBeAttached();
  await expect(tt).toHaveCount(0);
});
