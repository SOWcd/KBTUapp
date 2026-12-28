// Telegram on a computer, the `desktop` project: the app opened the way Telegram Desktop opens it
// (tgWebAppPlatform=tdesktop) in its Mini App window's size, with a mouse. Telegram's Close, Back and menu are in that
// window's own header there, above the page, so the corners beside the capsule are the app's: the web app's side pills
// stand in them (ui/StandaloneBar), the same bar as the web app, its Back included (owner, Nov 29).
import { test, expect, fullscreen, settled, type Phone } from './fixtures';
import ru, { type Key } from '../src/lib/i18n/ru';

const tr = (k: Key) => ru[k] as string;
// the bar's header (its glass pills), not a screen's own header (Today's)
const pill = (p: Phone, k: Key) => p.page.locator('header').filter({ has: p.page.locator('.glass-pill') }).getByRole('button', { name: tr(k), exact: true });

// the Gallery is a tile of the right pill's shelf; without the bar, KRI's places menu (a right click)
async function gallery(p: Phone) {
  const shelf = p.page.locator('header').getByRole('button', { name: tr('web.menu'), exact: true }), places = p.page.locator('.mapb');
  await shelf.or(places).first().waitFor(); // isVisible doesn't wait: right after a reload the bar isn't drawn yet
  if (await shelf.isVisible()) await shelf.click();
  else await places.click({ button: 'right' });
  await p.page.getByRole('menuitem', { name: tr('gallery.title'), exact: true }).click();
  return p.page.getByRole('region', { name: tr('gallery.title'), exact: true });
}

/** the screen checked, then (in the Linux browser) compared with its picture, as e2e/snap.spec.ts does */
async function shot(p: Phone, name: string) {
  await p.look(name);
  if (!process.env.PW_WS) return;
  await p.page.clock.fastForward(5000);
  await expect(p.page).toHaveScreenshot(`${name}.png`, { style: '* { --gx: 0 !important; --gy: 0 !important; }' });
}

test('the home screen', async ({ open }) => {
  const p = await settled(await open('Ali'));
  await expect(p.page.locator('html')).toHaveAttribute('data-pills', '');
  await expect(pill(p, 'web.search')).toBeVisible();
  await expect(pill(p, 'web.menu')).toBeVisible(); // the right pill is the places menu
  await expect(p.page.locator('[data-map]')).toHaveCount(0);
  await shot(p, 'desktop-home');
  // the left pill is the tab's search: it stretches into the bar's field and filters the Afisha
  await pill(p, 'web.search').click();
  await p.page.locator('header').getByRole('searchbox').fill('Board games');
  await expect(p.page.getByText('Open Mic: stand-up and music')).toHaveCount(0);
  await expect(p.page.getByText('Board games night').first()).toBeVisible();
  // KRI held (a right click with a mouse): the app's places in one menu; its Search opens the bar's field again
  await p.page.locator('header').getByRole('button', { name: tr('common.close'), exact: true }).click();
  await p.page.getByRole('button', { name: tr('as.askAi'), exact: true }).click({ button: 'right' });
  // (the pull-down's own item: the bar's closed shelf keeps a tile of the same name)
  await expect(p.page.locator('.menu').getByRole('menuitem', { name: tr('page.news'), exact: true })).toBeVisible();
  await expect(p.page.getByRole('dialog', { name: tr('as.title') })).toHaveCount(0); // held is not also a tap
  await shot(p, 'desktop-menu');
  await p.page.getByRole('menuitem', { name: tr('web.search'), exact: true }).click();
  await expect(p.page.locator('header').getByRole('searchbox')).toBeFocused();
  // on Profile too the Search pill is the bar's field, the app's global search under it, never another tab or a sheet
  await p.page.locator('header').getByRole('button', { name: tr('common.close'), exact: true }).click();
  await p.page.locator('nav').getByRole('button', { name: tr('tab.profile'), exact: true }).click();
  await pill(p, 'web.search').click();
  const field = p.page.locator('header').getByRole('searchbox');
  await expect(field).toBeFocused();
  await expect(p.page.getByRole('dialog')).toHaveCount(0);
  await field.fill('Board games');
  await expect(p.page.locator('.found').getByText('Board games night').first()).toBeVisible();
  await p.page.locator('header').getByRole('button', { name: tr('common.close'), exact: true }).click();
  await expect(p.page.locator('nav').getByRole('button', { name: tr('tab.profile'), exact: true })).toHaveAttribute('aria-current', 'page');
});

// the capsule and the pills beside it are one material: the same body and the same blur, clear over a page, solid over a
// sheet's dimmed one (base.css .top-glass)
test('the top row is one material over a tab, a story, comments and a sheet', async ({ open, page, qa }) => {
  qa.sql("INSERT INTO posts (id, org_id, author_id, title, body, tag, created_at) VALUES (901, 1, 1, 'Open rehearsal', 'Bring friends.', 'news', 1795575600);");
  const row = () => page.evaluate(() => [...new Set([...document.querySelectorAll('.cap, header .side.left, header .side.more')].map((el) => {
    const s = getComputedStyle(el), b = getComputedStyle(el.querySelector('.tone-base')!);
    return [s.backdropFilter === 'none' ? 'solid' : 'clear', s.backdropFilter, s.color, b.backgroundColor, b.backgroundImage, b.opacity].join(' ');
  }))]);
  const one = async (is: 'clear' | 'solid') => {
    await expect.poll(async () => (await row()).length).toBe(1);
    expect((await row())[0]).toMatch(new RegExp(`^${is} `));
  };
  const p = await open('Ali', { path: '/?startapp=np_1_901' });
  await expect(page.getByRole('dialog', { name: 'Open Mic Club', exact: true })).toBeVisible();
  for (const theme of ['light', 'dark']) { await page.evaluate((x) => { document.documentElement.dataset.theme = x; }, theme); await one('clear'); }
  await pill(p, 'web.back').click();
  await settled(p);
  await one('clear');
  await page.getByRole('button', { name: 'Open Mic: stand-up and music', exact: true }).first().click();
  await expect(page.getByRole('dialog').filter({ hasText: 'Atrium' })).toBeVisible();
  for (const theme of ['light', 'dark']) { await page.evaluate((x) => { document.documentElement.dataset.theme = x; }, theme); await one('solid'); }
  await pill(p, 'web.back').click();
  await expect(page.getByRole('dialog').filter({ hasText: 'Atrium' })).toHaveCount(0);
  await page.locator('nav').getByRole('button', { name: new RegExp(`^${tr('tab.forum')}`) }).click();
  await page.locator('[data-post="1"] .open').click({ position: { x: 200, y: 22 } });
  await expect(page.getByRole('dialog', { name: tr('fct.title'), exact: true })).toBeVisible();
  await one('clear');
});

// the map's own look (its menu's first tile): the side pills over it and the menu turn with it, never a theme behind
test('the campus map: the pills take the map\'s look', async ({ open }) => {
  const p = await settled(await open('Ali'));
  await p.page.route('**/api/map/rooms', (r) => r.fulfill({ json: { updated: '', rooms: {} } }));
  await pill(p, 'web.menu').click();
  await p.page.locator('header').getByRole('menuitem', { name: tr('map.open'), exact: true }).click();
  await expect(p.page.getByRole('group', { name: tr('map.floors') })).toBeVisible();
  await pill(p, 'common.more').click();
  await p.page.getByRole('menuitem', { name: tr('theme.light'), exact: true }).click();
  await expect(p.page.locator('header.theme-light')).toBeVisible();
  await shot(p, 'desktop-map-light');
  await pill(p, 'common.more').click();
  await expect(p.page.getByRole('menuitem', { name: tr('theme.dark'), exact: true })).toBeVisible();
  await shot(p, 'desktop-map-light-menu');
});

// one tap to the whole screen and one back; there the bar keeps clear of Telegram's own buttons (its Back in the left
// corner's 52 px, its menu and Close in the right one's 104)
test('full screen and back', async ({ open, page }) => {
  const p = await settled(await open('Ali'));
  const asked = () => page.evaluate(() => (window as unknown as { __tg: { events: [string, unknown][] } }).__tg.events.map(([e]) => e).filter((e) => e.endsWith('_fullscreen')));
  expect(await asked(), 'never by itself').toEqual([]);
  await pill(p, 'reg.full').click();
  expect(await asked()).toEqual(['web_app_request_fullscreen']);
  for (const width of [900, 1280, 1920]) {
    await fullscreen(page, true, { width, height: 800 });
    await expect(pill(p, 'reg.full')).toHaveCount(0);
    for (const k of ['web.search', 'full.exit', 'web.menu'] as Key[]) await expect.poll(async () => {
      const b = (await pill(p, k).boundingBox())!;
      return b.x >= 52 && b.x + b.width <= width - 104;
    }, { message: `${k} clear of Telegram's buttons at ${width}` }).toBe(true);
  }
  await pill(p, 'full.exit').click();
  expect(await asked()).toEqual(['web_app_request_fullscreen', 'web_app_exit_fullscreen']);
  await fullscreen(page, false, { width: 384, height: 640 });
  await expect(pill(p, 'reg.full')).toBeVisible();
});

test('search results stand clear of the side rail', async ({ open, page }) => {
  await page.setViewportSize({ width: 900, height: 640 });
  const p = await settled(await open('Ali'));
  await page.locator('nav').getByRole('button', { name: tr('tab.profile'), exact: true }).click();
  await pill(p, 'web.search').click();
  await page.locator('header').getByRole('searchbox').fill('Board games');
  const found = page.locator('.found');
  await expect(found.getByText('Board games night').first()).toBeVisible();
  if (process.env.PW_WS) await page.screenshot({ path: 'e2e/results/ux/cut-search-rail.png', animations: 'disabled' });
  const rail = (await page.locator('nav.nav').boundingBox())!;
  expect((await found.boundingBox())!.x).toBeGreaterThan(rail.x + rail.width);
});

test('no full screen where Telegram is older than 8.0', async ({ open, page }) => {
  let p = await settled(await open('Ali'));
  await page.evaluate(() => { for (const k of Object.keys(sessionStorage)) sessionStorage.setItem(k, sessionStorage.getItem(k)!.replace('"tgWebAppVersion":"9.1"', '"tgWebAppVersion":"7.10"'));
    history.replaceState(null, '', location.href.replace('tgWebAppVersion=9.1', 'tgWebAppVersion=7.10')); });
  await page.reload();
  p = await settled(p);
  await expect(pill(p, 'web.menu')).toBeVisible();
  expect(await page.evaluate(() => (window as unknown as { Telegram: { WebApp: { version: string } } }).Telegram.WebApp.version)).toBe('7.10');
  await expect(pill(p, 'reg.full')).toHaveCount(0);
});

test('an event open', async ({ open }) => {
  const p = await settled(await open('Ali', { path: '/?startapp=ev_1' })); // the Open Mic by its link
  await expect(p.page.getByRole('dialog').filter({ hasText: 'Atrium' })).toBeVisible();
  await expect.poll(() => p.back.shown(), { message: 'Telegram\'s Back, in its window header' }).toBe(true);
  // exactly the web app's bar (owner, Nov 29): the left pill turns into Back; the right one is the event's Share
  await expect(p.page.getByRole('button', { name: tr('web.back'), exact: true })).toHaveCount(1);
  await expect(p.page.getByRole('dialog').filter({ hasText: 'Atrium' }).locator('.acts button')).toHaveCount(1); // the save; Share is the pill
  await expect(pill(p, 'event.share')).toBeVisible();
  await shot(p, 'desktop-event');
  await p.page.getByRole('button', { name: tr('web.back'), exact: true }).click();
  await expect(pill(p, 'web.menu')).toBeVisible();
});

test('a photo open in old Telegram: no Save, the report flag opens the report sheet directly', async ({ open }) => {
  const p = await settled(await open('Ali', { version: '7.10' }));
  await gallery(p);
  // Gallery's "+" is the top-right pill, not a button floating over the photos (owner, Dec 8)
  await expect(pill(p, 'album.addMine')).toBeVisible();
  await expect(p.page.getByRole('button', { name: tr('album.addMine'), exact: true })).toHaveCount(1);
  const opened = p.page.waitForEvent('filechooser');
  await pill(p, 'album.addMine').click();
  const picker = await opened;
  expect(picker.isMultiple()).toBe(true);
  expect(await picker.element().getAttribute('accept')).toBe('image/*');
  for (const theme of ['dark', 'light']) {
    if (theme === 'light') {
      await p.page.evaluate(() => localStorage.setItem('kb-theme', 'light'));
      await p.page.reload();
      await settled(p);
      await gallery(p);
    }
    await expect(p.page.locator('html')).toHaveAttribute('data-theme', theme);
    await p.page.getByRole('button', { name: new RegExp(`^${tr('fc.photo')} \\d+$`) }).first().click();
    const report = pill(p, 'cm.report');
    await expect(p.page.getByRole('button', { name: tr('common.save'), exact: true })).toHaveCount(0);
    await expect(report).toBeVisible();
    await expect(report.locator('.lucide-flag')).toHaveCount(1);
    await expect(report).not.toHaveAttribute('aria-haspopup');
    await expect(pill(p, 'common.more')).toHaveCount(0);
    for (const width of [375, 320]) {
      await p.page.setViewportSize({ width, height: width === 375 ? 812 : 568 });
      const name = `photo-viewer-flag-${theme}-${width}`;
      await p.look(name);
      await p.page.screenshot({ path: `e2e/results/gallery/${name}.png`, animations: 'disabled' });
    }
    await report.click();
    await expect(p.page.getByRole('dialog', { name: tr('rep.title') })).toBeVisible();
    await expect(p.page.locator('.menu[role="menu"]')).toHaveCount(0);
  }
});

test('Gallery waits for current posting permission even with the older permission in its launch copy', async ({ open, page }) => {
  const p = await settled(await open('Ali'));
  await gallery(p);
  await expect(pill(p, 'album.addMine')).toBeVisible();
  await expect.poll(() => page.evaluate(() => {
    const key = Object.keys(localStorage).find((k) => k.endsWith(':snapshot'));
    return key ? JSON.parse(localStorage.getItem(key)!).value.gallery.length : 0;
  })).toBeGreaterThan(0);
  await page.addInitScript(() => {
    const key = Object.keys(localStorage).find((k) => k.endsWith(':snapshot'));
    if (!key) return;
    const snap = JSON.parse(localStorage.getItem(key)!);
    snap.value.galleryPost = { placeConsent: false };
    localStorage.setItem(key, JSON.stringify(snap));
  });
  const pending = Promise.withResolvers<void>();
  await page.route('**/api/gallery', async (route) => {
    await pending.promise;
    const response = await route.fetch();
    const body = await response.json();
    delete body.post;
    await route.fulfill({ response, json: body });
  });
  try {
    await page.reload();
    const view = await gallery(p);
    await expect(view.getByRole('button', { name: new RegExp(`^${tr('fc.photo')} \\d+$`) }).first()).toBeVisible();
    await expect(p.page.getByRole('button', { name: tr('album.addMine'), exact: true })).toHaveCount(0);
    const readOnly = page.waitForResponse((response) => response.url().endsWith('/api/gallery'));
    pending.resolve();
    await readOnly;
    await expect(view.getByText(tr('gallery.note'))).toBeVisible();
    await expect(p.page.getByRole('button', { name: tr('album.addMine'), exact: true })).toHaveCount(0);
  } finally {
    pending.resolve();
  }
});

test('Gallery keeps the floating picker when the desktop bar fails to load', async ({ open, page, faults }) => {
  await page.addInitScript(() => { try { sessionStorage.setItem('kb-reloaded', String(Date.now())); } catch { /* storage blocked */ } });
  await page.route('**/assets/StandaloneBar-*.js', (route) => route.abort());
  faults.allow.push(/StandaloneBar-.*\.js/, /net::ERR_FAILED/);
  const p = await settled(await open('Ali'));
  const view = await gallery(p);
  const add = view.getByRole('button', { name: tr('album.addMine'), exact: true });
  await expect(add).toBeVisible();
  const opened = page.waitForEvent('filechooser');
  await add.click();
  expect((await opened).isMultiple()).toBe(true);
});

test('wide Events page: the tabs a side rail left of the page, featured cards above the agenda', async ({ page, open }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  const p = await settled(await open('Ali'));
  const nav = p.page.locator('nav.nav');
  const cards = p.page.locator('.heroes');
  const agenda = p.page.locator('.agenda');
  await expect(nav).toBeVisible();
  await expect(cards).toBeVisible();
  await expect(agenda).toBeVisible();
  const [dock, rail, list] = await Promise.all([nav.boundingBox(), cards.boundingBox(), agenda.boundingBox()]);
  expect(dock!.x + dock!.width).toBeLessThan(list!.x);
  expect(dock!.height).toBeGreaterThan(dock!.width);
  expect(rail!.y + rail!.height).toBeLessThan(list!.y);
});

// the photo viewer's still panel (its second look) stands still: another photo moves the ring, never the thumbnails;
// the counter follows and Escape (Back) leaves
test("the photo viewer's panel stands still", async ({ open }) => {
  const p = await settled(await open('Ali'));
  const page = p.page;
  await page.evaluate(() => localStorage.setItem('kb-film', 'still'));
  await gallery(p);
  // several photos share a name ("Photo 1"): the first one will do
  await page.getByRole('button', { name: new RegExp(`^${tr('fc.photo')} \\d+$`) }).first().click();
  const tabs = page.locator('.film').getByRole('tab');
  await expect(tabs.and(page.locator('[aria-selected="true"]'))).toHaveCount(1);
  const centres = () => tabs.evaluateAll((els) => els.map((el) => { const r = el.getBoundingClientRect(); return Math.round(r.left + r.width / 2); }));
  const before = await centres();
  expect(before.length).toBeGreaterThan(3);
  await tabs.nth(3).click();
  await expect(tabs.nth(3)).toHaveAttribute('aria-selected', 'true');
  await expect(page.getByText((await tabs.nth(3).getAttribute('aria-label'))!, { exact: true })).toBeVisible(); // the capsule's "4 / 12"
  expect(await centres()).toEqual(before);
  await page.keyboard.press('Escape');
  await expect(page.locator('.film')).toHaveCount(0);
});
