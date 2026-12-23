// A club's YouTube and TikTok videos in News: as it ships (the link button alone) and the two looks that play them in
// place (lib/ux.ts newsVideo, ?nv=1|2), as pictures at 390x844 in both themes for the owner to pick from
// (e2e/results/nvideos, CI's artifact `nvideos-<n>`; nothing compared). Checked on the way: nothing is asked of YouTube
// or TikTok before the tap, the tap loads the network's player, the link button stays. The covers are drawn here and the
// players are stand-ins: a test asks nothing of either network.
// Goes, with the look he doesn't pick, once he has picked.
import { mkdirSync } from 'node:fs';
import type { Page } from '@playwright/test';
import { test, expect } from './fixtures';
import ru from '../src/lib/i18n/ru';

const OUT = 'e2e/results/nvideos';
const YT = 'Spring concert: the full recording', TT = 'Backstage before the show';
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

const WIDTHS = [[375, 812], [320, 640]] as const;
for (const [width, height] of WIDTHS) for (const [nv, name] of [[0, 'before'], [1, 'v1'], [2, 'v2']] as const) test(`club videos in News, ${name} ${width}`, async ({ open, page, qa }) => {
  await page.setViewportSize({ width, height });
  // qa.py seeds one official club: its three posts, the two videos newest
  qa.sql(`INSERT INTO posts (org_id, author_id, title, body, created_at)
    SELECT (SELECT id FROM orgs WHERE kind = 'club' AND official = 1 ORDER BY id LIMIT 1), 1, column1, column2, CAST(strftime('%s', 'now') AS INTEGER) - column3 * 3600 FROM (VALUES
      ('${YT}', 'https://www.youtube.com/watch?v=dQw4w9WgXcQ', 1),
      ('${TT}', 'Ten minutes to go, nobody can find the capo.' || char(10) || char(10) || 'https://www.tiktok.com/@openmic/video/7412345678901234567', 2),
      ('Rehearsal moves to the Atrium', 'This week we meet in the Atrium, bring friends.', 3));`);
  // the covers the server would have saved from each network (feeds.py), and stand-ins for the networks' players
  await page.route('**/api/posts?scope=all', async (route) => {
    const posts = await (await route.fetch()).json() as { title: string; photo: unknown }[];
    for (const p of posts) {
      if (p.title === YT) p.photo = { url: '/nv-yt.svg', thumb: '/nv-yt.svg', w: 1280, h: 720, blur: '' };
      if (p.title === TT) p.photo = { url: '/nv-tt.svg', thumb: '/nv-tt.svg', w: 720, h: 1280, blur: '' };
    }
    await route.fulfill({ json: posts });
  });
  await page.route('**/nv-yt.svg', (r) => r.fulfill({ contentType: 'image/svg+xml', body: cover(1280, 720, '#b5532f', '#1d1320') }));
  await page.route('**/nv-tt.svg', (r) => r.fulfill({ contentType: 'image/svg+xml', body: cover(720, 1280, '#2f6f73', '#0d1418') }));
  const asked: string[] = [];
  await page.route(/^https:\/\/([\w-]+\.)*(youtube(-nocookie)?\.com|youtu\.be|ytimg\.com|tiktok\.com|googlevideo\.com)\//, (r) => {
    asked.push(r.request().url());
    return r.fulfill({ contentType: 'text/html', body: '<body style="margin:0;height:100vh;display:grid;place-items:center;background:#000;color:#777;font:13px system-ui">the network\'s player (a stand-in in tests)</body>' });
  });

  await open('Ali', { path: `/?startapp=news&nv=${nv}` });
  await page.bringToFront(); // animations need a visible page
  const news = page.getByRole('dialog', { name: ru['page.news'], exact: true });
  const yt = news.locator('article', { hasText: YT }), tt = news.locator('article', { hasText: TT });
  await expect(yt).toBeVisible();
  await expect(yt.locator('img[src="/nv-yt.svg"]')).toBeVisible();
  await page.evaluate(() => Promise.all([...document.images].map((img) => img.decode().catch(() => {}))));
  // the way out to the network is there in every look
  await expect(yt.getByRole('button', { name: 'YouTube', exact: true })).toBeVisible();
  await shot(page, `${width}-${name}-feed`);
  await tt.scrollIntoViewIfNeeded();
  await shot(page, `${width}-${name}-tiktok`);
  await expect(tt.getByRole('button', { name: 'TikTok', exact: true })).toBeVisible();
  expect(asked, 'nothing asked of YouTube or TikTok before a tap').toEqual([]);
  const play = new RegExp(`^${ru['tg.video']}`);
  if (!nv) { await expect(news.getByRole('button', { name: play })).toHaveCount(0); return; }

  await yt.scrollIntoViewIfNeeded();
  await yt.getByRole('button', { name: play }).click();
  await expect(yt.locator('iframe.ready')).toBeVisible();
  expect(asked).toEqual(['https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?autoplay=1&playsinline=1&rel=0']);
  await expect(yt.getByRole('heading', { name: YT })).toBeVisible(); // look 2's title leaves the cover for the post
  await shot(page, `${width}-${name}-playing`);
  // one at a time: the next video takes the first one's player away, and its cover is back
  await tt.getByRole('button', { name: play }).click();
  await expect(tt.locator('iframe.ready')).toBeVisible();
  await expect(yt.locator('iframe')).toHaveCount(0);
  await expect(yt.getByRole('button', { name: play })).toBeVisible();
  expect(asked[1]).toBe('https://www.tiktok.com/player/v1/7412345678901234567?autoplay=1&rel=0&description=0&music_info=0');
  await tt.locator('iframe').scrollIntoViewIfNeeded();
  await shot(page, `${width}-${name}-playing-tiktok`);
});
