// Every kind of floating surface as a picture, for a before/after sheet when the glass changes (DESIGN.md §6): the
// bars, a toast, the tile menu, a context menu, the places panel, an alert, a sheet with its island, a card over the
// map, the assistant's bar; and the tab bar's place over each kind of screen bottom. Pictures only, never compared and
// never committed: `scroll-perf.yml` runs it on main's code and on the branch's (GLASS=1) and uploads both sets.
//   GLASS=1 xvfb-run -a npx playwright test e2e/glass-snap.spec.ts --project=snap-dark --project=snap-light
import type { Page, TestInfo } from '@playwright/test';
import { test, expect, settled, mapItem, type Phone } from './fixtures';
import ru from '../src/lib/i18n/ru';
import kk from '../src/lib/i18n/kk';

test.skip(!process.env.GLASS, 'pictures for a glass change only (scroll-perf.yml)');
test.use({ deviceScaleFactor: 2 });

const tr = (k: keyof typeof ru) => ru[k] as string;

/** a bright drawn photo (paper, colours, black letters) laid under the glass: in the open tab, or as the first thing
 *  in the layer `under` (a menu's or an alert's own layer, when it opens over a sheet or a page) */
const photo = (page: Page, under = '.tab.on', dark = false) => page.evaluate(([under, dark]) => {
  document.querySelector('img[data-ground]')?.remove();
  // a dark photo: night, a few lit windows and a pale word, for the other end of the glass
  const svg = dark ? `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 375 812"><rect width="375" height="812" fill="#000"/><circle cx="290" cy="150" r="90" fill="#16233f"/>
    <rect x="30" y="90" width="70" height="200" fill="#0c0c0e"/><rect x="44" y="110" width="14" height="18" fill="#ffd27a"/><rect x="72" y="170" width="14" height="18" fill="#ffd27a"/>
    <text x="14" y="420" font-family="sans-serif" font-weight="800" font-size="96" fill="#2a2a2e">NIGHT</text><rect x="-40" y="600" width="460" height="30" fill="#3a0d10" transform="rotate(-8 187 615)"/></svg>` : `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 375 812"><rect width="375" height="812" fill="#fbfaf5"/><circle cx="130" cy="40" r="74" fill="#ffe45c"/>
    <rect x="-40" y="120" width="460" height="34" fill="#e5322d" transform="rotate(-14 187 137)"/><circle cx="300" cy="420" r="120" fill="#2f6bff"/>
    <text x="14" y="300" font-family="sans-serif" font-weight="800" font-size="96" fill="#111">POSTER</text>
    <text x="14" y="640" font-family="sans-serif" font-weight="800" font-size="110" fill="#111">GAMES</text>
    <rect x="-40" y="742" width="460" height="30" fill="#e5322d" transform="rotate(-6 187 757)"/><circle cx="300" cy="790" r="46" fill="#ffe45c"/>
    <text x="14" y="800" font-family="sans-serif" font-weight="800" font-size="76" fill="#111">NIGHT</text></svg>`;
  const im = Object.assign(new Image(), { src: `data:image/svg+xml,${encodeURIComponent(svg)}`, alt: '' });
  im.dataset.ground = '';
  im.style.cssText = `position:absolute;inset:0;width:100%;height:100%;object-fit:cover;pointer-events:none;z-index:${under === '.tab.on' ? 1 : 'auto'}`;
  const host = document.querySelector(under)!;
  if (under === '.tab.on') host.append(im); else host.prepend(im);
  return im.decode();
}, [under, dark] as const);

/** the picture: the glass's tilt light held still; `rest` lets the app's own timers run out first (a toast must not) */
async function take(page: Page, info: TestInfo, name: string, rest = true) {
  if (rest) await page.clock.fastForward(5000);
  await page.waitForTimeout(600); // a menu's spring, a sheet's rise
  await page.screenshot({ path: `e2e/results/glass/${name}-${info.project.metadata.theme}.png`, style: '* { --gx: 0 !important; --gy: 0 !important; }' });
}

const ali = async (open: (who: 'Ali', opts?: { platform?: 'tdesktop' }) => Promise<Phone>, opts?: { platform?: 'tdesktop' }) => settled(await open('Ali', opts));

test('the bars over a photo', async ({ open }, info) => {
  const p = await ali(open);
  await photo(p.page);
  await take(p.page, info, '1-bars');
});

test('a toast over a photo', async ({ open }, info) => {
  const p = await open('Ali');
  await expect(p.page.getByRole('button', { name: 'Board games night', exact: true }).first()).toBeVisible();
  await photo(p.page);
  await p.page.locator('.toast').waitFor({ timeout: 10_000 }); // the launch's greeting
  await take(p.page, info, '2-toast', false);
});

test('the tile menu, over a photo and over the page', async ({ open }, info) => {
  const p = await ali(open, { platform: 'tdesktop' });
  const bar = p.page.locator('header').filter({ has: p.page.locator('.glass-pill') });
  await bar.getByRole('button', { name: tr('web.menu'), exact: true }).click();
  await expect(bar.getByRole('menuitem', { name: tr('map.open'), exact: true })).toBeVisible();
  await take(p.page, info, '3-tile-menu-page');
  await photo(p.page);
  await take(p.page, info, '3-tile-menu');
  await photo(p.page, '.tab.on', true);
  await take(p.page, info, '3-tile-menu-night');
});

test('the tile menu in Kazakh: its longest names inside the glass', async ({ open, page }, info) => {
  await page.addInitScript(() => { try { localStorage.setItem('kb-lang', 'kk'); } catch { /* storage blocked */ } });
  const p = await ali(open, { platform: 'tdesktop' });
  const bar = page.locator('header').filter({ has: page.locator('.glass-pill') });
  await bar.getByRole('button', { name: kk['web.menu'] as string, exact: true }).click();
  await expect(bar.getByRole('menuitem', { name: kk['anthem.title'] as string, exact: true })).toBeVisible();
  await photo(p.page);
  await take(p.page, info, '3-tile-menu-kk');
});

test("the app's menu in Telegram on a phone, over the page, a photo and a dark one", async ({ open }, info) => {
  const p = await ali(open);
  await p.page.getByRole('button', { name: tr('web.menu'), exact: true }).click();
  await expect(p.page.getByRole('menuitem', { name: tr('page.news'), exact: true })).toBeVisible();
  await take(p.page, info, '3-app-menu-page');
  await photo(p.page);
  await take(p.page, info, '3-app-menu');
  await photo(p.page, '.tab.on', true);
  await take(p.page, info, '3-app-menu-night');
});

test('the places panel over a photo', async ({ open }, info) => {
  const p = await ali(open);
  await photo(p.page);
  await expect(await mapItem(p.page, tr('games.title'))).toBeVisible();
  await take(p.page, info, '4-panel');
});

test('a context menu over a photo', async ({ open }, info) => {
  const p = await settled(await open('Ali', { path: '/?startapp=u_3' }));
  const sheet = p.page.getByRole('dialog', { name: tr('cap.person') });
  await sheet.getByRole('button', { name: tr('common.more'), exact: true }).click();
  await expect(p.page.getByRole('menu').getByRole('menuitem', { name: tr('person.report'), exact: true })).toBeVisible();
  await take(p.page, info, '5-menu-sheet'); // where it really opens: over the person's sheet
  await photo(p.page, '.layer:has(> .menu)'); // in the menu's own layer, over the sheet
  await take(p.page, info, '5-menu');
});

test('an alert over a photo', async ({ open }, info) => {
  const p = await settled(await open('Ali', { path: '/?startapp=u_3' }));
  await p.page.getByRole('dialog', { name: tr('cap.person') }).getByRole('button', { name: tr('common.more'), exact: true }).click();
  await p.page.getByRole('menu').getByRole('menuitem', { name: tr('person.block'), exact: true }).click(); // it asks first (ui/Ask)
  await expect(p.page.getByRole('alertdialog')).toBeVisible();
  await photo(p.page, '.layer:has(> .alert)'); // in the alert's own layer, under its dim
  await take(p.page, info, '6-alert');
});

test('a sheet and its island', async ({ open }, info) => {
  const p = await ali(open);
  await p.page.getByRole('button', { name: 'Open Mic: stand-up and music', exact: true }).first().click();
  await expect(p.page.getByRole('dialog').filter({ hasText: 'Atrium' })).toBeVisible();
  await take(p.page, info, '7-sheet');
});

test('the map: its bars and a step card', async ({ open }, info) => {
  const p = await ali(open), { page } = p;
  p.allow(/\/api\/map\/rooms 404$/);
  p.allow(/status of 404 \(Not Found\)$/);
  const type = async (room: string) => { for (const d of room) await page.locator('.pad').getByRole('button', { name: d, exact: true }).click(); };
  await (await mapItem(page, tr('map.open'))).click();
  await expect(page.getByRole('group', { name: tr('map.floors') })).toBeVisible();
  await take(page, info, '8-map');
  await page.getByRole('button', { name: tr('map.find') }).click();
  await type('47');
  await page.getByRole('button', { name: tr('pad.find'), exact: true }).click();
  await page.getByRole('button', { name: tr('map.routeHere') }).click();
  await type('305');
  await page.getByRole('button', { name: tr('pad.showWays'), exact: true }).click();
  await page.locator('button.row.best').click();
  await expect(page.getByRole('button', { name: tr('route.next'), exact: true })).toBeVisible();
  await take(page, info, '9-map-card');
});

test("the assistant's bar", async ({ open }, info) => {
  const p = await ali(open);
  await p.page.getByRole('button', { name: tr('as.askAi'), exact: true }).click();
  await expect(p.page.getByRole('dialog', { name: tr('as.title') })).toBeVisible();
  await take(p.page, info, '10-assistant');
});

// The top row with our own pills (the web app's bar): one material over a tab, a story, a post's comments, a sheet and a
// full sheet. The poll under the post: its line at 375 and 320 px.
const POST = `INSERT INTO posts (id, org_id, author_id, title, body, tag, created_at)
  VALUES (901, 1, 1, 'Open rehearsal on Friday', 'Come and listen, bring friends.', 'news', 1795575600);`;
test('the top row over a story', async ({ open, page, qa }, info) => {
  qa.sql(POST);
  const svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 375 812"><rect width="375" height="812" fill="#2f6bff"/><circle cx="60" cy="30" r="60" fill="#ffe45c"/><circle cx="330" cy="40" r="50" fill="#e5322d"/><rect y="24" width="375" height="10" fill="#fff"/></svg>';
  await page.route('**/top-row.svg', (r) => r.fulfill({ contentType: 'image/svg+xml', body: svg }));
  await page.route('**/api/posts?scope=*', async (r) => {
    const posts = await (await r.fetch()).json() as { id: number; photo: unknown }[];
    for (const p of posts) if (p.id === 901) p.photo = { url: '/top-row.svg', thumb: '/top-row.svg', w: 375, h: 812, blur: '' };
    await r.fulfill({ json: posts });
  });
  await open('Ali', { platform: 'tdesktop', path: '/?startapp=np_1_901' });
  await expect(page.getByRole('dialog', { name: 'Open Mic Club', exact: true })).toBeVisible();
  await take(page, info, '11-top-story');
});

for (const [width, height] of [[375, 812], [320, 568]] as const) test(`the top row over comments, and a poll, ${width}`, async ({ open, page }, info) => {
  await page.setViewportSize({ width, height });
  await page.route('**/api/forum-posts/feed/page*', async (r) => {
    const response = await r.fetch(), feed = await response.json();
    for (const p of feed.posts) if (p.id === 1) p.poll = { options: ['Library', 'At home', 'In a cafe'], days: 7, closes: p.at + 5 * 86400, closed: false, voted: true, total: 128, counts: [64, 40, 24] };
    await r.fulfill({ response, json: feed });
  });
  await ali(open, { platform: 'tdesktop' });
  await page.getByRole('navigation', { name: tr('nav.label') }).getByRole('button', { name: new RegExp(`^${tr('tab.forum')}`) }).click();
  await page.locator('[data-post="1"] .open').click({ position: { x: 200, y: 22 } });
  const thread = page.getByRole('dialog', { name: tr('fct.title'), exact: true });
  await expect(thread.getByText('I can do the design, count me in')).toBeVisible();
  await take(page, info, `12-top-comments-${width}`);
  await thread.locator('.poll').evaluate((el) => el.scrollIntoView({ block: 'center' }));
  await take(page, info, `13-poll-${width}`);
});

test('the top row over a sheet', async ({ open, page }, info) => {
  await ali(open, { platform: 'tdesktop' });
  await photo(page);
  await take(page, info, '14-top-tab');
  await page.getByRole('button', { name: 'Open Mic: stand-up and music', exact: true }).first().dispatchEvent('click');
  await expect(page.getByRole('dialog').filter({ hasText: 'Atrium' })).toBeVisible();
  await take(page, info, '15-top-sheet');
});

// The tab bar's place (tokens.css --float-bottom) over each kind of screen bottom. The strip the system keeps is set
// by hand (--safe-bottom: what env() or Telegram would report on that phone) and its line drawn where the system
// draws it: this shows the rule's answer for each number, not a real phone.
const BOTTOMS = [
  ['iphone-home-bar', 34, 'width:134px;height:5px;bottom:8px;border-radius:3px'],
  ['iphone-button', 0, ''],
  ['telegram-iphone', 34, 'width:134px;height:5px;bottom:8px;border-radius:3px'],
  ['telegram-android', 0, ''],
  ['android-gesture-line', 24, 'width:108px;height:4px;bottom:10px;border-radius:2px'],
] as const;
test("the tab bar's place", async ({ open, page }, info) => {
  const p = await ali(open);
  await p.page.evaluate(() => {
    const line = Object.assign(document.createElement('i'), { id: 'sysline' });
    document.body.append(line);
  });
  for (const [name, inset, line] of BOTTOMS) {
    await p.page.evaluate(({ name, inset, line }) => {
      const root = document.documentElement;
      root.style.setProperty('--safe-bottom', `${inset}px`);
      root.toggleAttribute('data-android', name === 'telegram-android');
      document.getElementById('sysline')!.style.cssText = line
        ? `position:fixed;z-index:999;left:50%;translate:-50%;background:#888;${line}` : 'display:none';
    }, { name, inset, line });
    await page.clock.fastForward(1000);
    const gap = await p.page.evaluate(() => Math.round(innerHeight - document.querySelector('nav.nav')!.getBoundingClientRect().bottom));
    console.log(`BAR ${name}: the system's strip ${inset} px, the bar's foot ${gap} px off the edge`);
    await page.screenshot({ path: `e2e/results/glass/bar-${name}-${info.project.metadata.theme}.png`, clip: { x: 0, y: 812 - 150, width: 375, height: 150 },
      style: '* { --gx: 0 !important; --gy: 0 !important; }' });
  }
});
