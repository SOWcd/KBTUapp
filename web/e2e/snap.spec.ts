// The key screens as pictures, at 375 px in both themes (the snap-* projects): qa.py's people on a fixed clock,
// motion reduced, each compared with its baseline in e2e/snapshots/ by a few pixels at most. Bugs a flow can't see
// reach phones otherwise: a glass oval over a footer, a card past the screen's edges, a badge at the wrong size.
// Pixels differ between machines (fonts, the GPU), so the pictures are taken only by Chromium from Playwright's Linux
// image (`npm run e2e:snap`: e2e/linux.sh sets PW_WS); without it a test still checks the layout (fixtures.ts `look`: nothing
// wider than the screen, no text out of its button). Accepting a change: e2e/README.md.
import { appendFileSync } from 'node:fs';
import type { Locator, Page, TestInfo } from '@playwright/test';
import { test, expect, settled, mapItem, type Phone } from './fixtures';
import main from '../src/lib/i18n/ru';
import kk from '../src/lib/i18n/kk';
import en from '../src/lib/i18n/en';
import clubWords from '../src/lib/i18n/club.ru';
import forumWords from '../src/lib/i18n/forumb.ru';
import { RU_SPOTS } from '../src/lib/i18n/spots';

const ru = { ...main, ...clubWords };

const tr = (k: keyof typeof ru) => ru[k] as string;
const nav = (page: Page) => page.getByRole('navigation', { name: tr('nav.label') });

/** What runs past the screen's sides: an element wider than the screen, or past an edge, that no sideways scroller (a
 *  carousel) or clip box inside the screen's margins keeps in. The app's pages clip at the screen's own edges, so a card
 *  running past both is cut there without scrolling the page, and `look` alone wouldn't see it. */
function sticksOut(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const vw = document.documentElement.clientWidth, out: string[] = [];

    for (const el of document.body.querySelectorAll<HTMLElement>('*')) {
      const r = el.getBoundingClientRect(), cs = getComputedStyle(el);
      // (.pane-under: the page a pushed one covers, drifted left on purpose, base.css; [role=img]: a picture that pans,
      // the campus map's plan, zoomed past the screen's sides on purpose)
      if (!r.width || !r.height || cs.visibility === 'hidden' || el.closest('[aria-hidden="true"], [inert], .pane-under, [role="img"]')) continue;
      if (r.left >= -1 && r.right <= vw + 1) continue;
      let clipped = false;
      for (let a = el.parentElement; a && a !== document.body; a = a.parentElement) {
        const ox = getComputedStyle(a).overflowX, ar = a.getBoundingClientRect();
        if (ox === 'auto' || ox === 'scroll' || (ox !== 'visible' && ar.left >= 1 && ar.right <= vw - 1)) { clipped = true; break; }
      }
      if (clipped) continue;
      const name = (el.getAttribute('aria-label') || el.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 30);
      out.push(`${el.tagName.toLowerCase()}.${[...el.classList].join('.')} "${name}" ${Math.round(r.left)}..${Math.round(r.right)}`);
    }
    return out;
  });
}

/** `el` scrolled (to its end, or to the top of the screen), and again until the page holds still for two frames: rows,
 *  pictures and fonts arriving after a scroll moved what it showed, a fraction of a pixel was enough to miss the picture */
function scrolled(el: Locator, to: 'end' | 'top') {
  return el.evaluate(async (e, to) => {
    const frame = () => new Promise(requestAnimationFrame);
    const where = () => `${e.scrollHeight} ${e.scrollTop} ${e.getBoundingClientRect().top}`;
    for (let i = 0; i < 60; i++) { // ~2 s: what still moves after that fails the picture as it is
      if (to === 'end') e.scrollTo(0, e.scrollHeight); else e.scrollIntoView({ block: 'start' });
      const at = where();
      await frame(); await frame();
      if (where() === at) return;
    }
  }, to);
}

/** the screen checked, then (in the Linux browser) compared with its picture: the whole screen, or only `part`.
 *  `place`: a scroll the picture needs, set first and set again once everything is in */
async function shot(p: Phone, name: string, part?: Locator, stopped = false, place?: () => Promise<void>) {
  await place?.();
  await p.look(name);
  expect.soft(await sticksOut(p.page), `${name}: past the screen's sides`).toEqual([]);
  if (!process.env.PW_WS) return;
  // stopped: the test holds the page's clock (Spy's countdown), and the screen has no pictures to wait for
  if (!stopped) {
    // the app's own timers run out first: the capsule, rested, shows the live class instead of the tab's name. A glyph
    // still loading or a transition's last frame: toHaveScreenshot waits for two frames alike.
    await p.page.clock.fastForward(5000);
    // every picture in, <img> and CSS (the badge's art comes a moment after its card), as Hero.svelte waits for a lanyard
    await p.page.evaluate(() => {
      const urls = new Set<string>();
      for (const el of document.querySelectorAll('*')) for (const ps of [null, '::before', '::after'])
        for (const m of getComputedStyle(el, ps).backgroundImage.matchAll(/url\("?([^")]+)"?\)/g)) urls.add(m[1]);
      const css = [...urls].map((u) => { const im = new Image(); im.src = u; return im; });
      // a lazy <img> out of view never decodes: each wait has its ceiling
      const decoded = (i: HTMLImageElement) => Promise.race([i.decode().catch(() => {}), new Promise((r) => setTimeout(r, 3000))]);
      return Promise.all([...document.images, ...css].map(decoded));
    });
  }
  await place?.();
  // the light on the glass and the badge's sheen (glass.ts: --gx/--gy, the phone's tilt or a slow drift) held still
  await expect(part ?? p.page).toHaveScreenshot(`${name}.png`, { style: '* { --gx: 0 !important; --gy: 0 !important; }' });
}

const ali = async (open: (who: 'Ali') => Promise<Phone>) => settled(await open('Ali'));

for (const [lang, words] of [['ru', main], ['kk', kk], ['en', en]] as const) {
  test(`Forum delete reasons and extra day, ${lang}`, async ({ open, page, qa }) => {
    qa.sql(`DELETE FROM fchan_comments WHERE post_id = 1;
      UPDATE fchan_posts SET comments = 0, anon = 1, nick_a = 3, nick_n = 7 WHERE id = 1;`);
    await page.addInitScript((l) => localStorage.setItem('kb-lang', l), lang);
    const p = await ali(open);
    await page.getByRole('navigation', { name: words['nav.label'] }).getByRole('button', { name: words['tab.forum'] }).click(); // not exact: its name may tell of new posts
    await page.locator('[data-post="1"]').getByRole('button', { name: words['common.more'], exact: true }).click();
    await page.getByRole('menuitem', { name: words['fc.delete'], exact: true }).click();
    const dialog = page.getByRole('alertdialog', { name: words['fc.deleteWhy'] });
    await expect(dialog).toBeVisible();
    await dialog.getByRole('button', { name: words['fc.deleteReason.unanswered'], exact: true }).click();
    for (const [width, height] of [[375, 812], [320, 568], [430, 932]]) {
      await page.setViewportSize({ width, height });
      await shot(p, `forum-delete-why-${lang}-${width}`);
    }
  });
}

test('Afisha, the top', async ({ open }) => {
  await shot(await ali(open), 'afisha');
});

// the day's cards page sideways: the forum's warmest post of the day, swiped to
test('Afisha, the forum card', async ({ open }) => {
  const p = await ali(open);
  const card = p.page.locator('.heroes .slot', { hasText: tr('tab.forum') }).first();
  // its feed comes after the launch, and the set in view never changes: the card joins while the Afisha is out of sight
  const tab = (k: 'tab.forum' | 'tab.afisha') => p.page.locator('nav').getByRole('button', { name: new RegExp(`^${tr(k)}`) });
  await expect(async () => {
    await tab('tab.forum').click();
    await tab('tab.afisha').click();
    await expect(card).toBeAttached({ timeout: 1000 });
  }).toPass();
  await shot(p, 'afisha-forum-card', undefined, false, () => card.evaluate((el) => el.scrollIntoView({ inline: 'start', block: 'nearest', behavior: 'instant' })));
});

// The Afisha's first screen in its three new looks (lib/ux.ts), for the owner to pick from: at 390x844, over qa.py's
// coverless events and over a drawn poster, saved as review artifacts (e2e/results/ux: looked at, never compared,
// never committed). Goes with the looks once he picks.
test.describe('the first screen, its three looks', () => {
  test.use({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
  for (const v of ['a', 'b', 'c'] as const) test(`look ${v}`, async ({ open }, info) => {
    let p = await settled(await open('Ali', { path: `/?ux=${v}` }));
    for (const name of ['plain', 'cover'] as const) {
      if (name === 'cover') p = await covered(p, 'cover');
      await expect(p.page.locator('.heroes')).toBeVisible(); // the looks are a lazy chunk
      await p.page.clock.fastForward(5000);
      await p.page.evaluate(() => Promise.all([...document.images].map((i) => Promise.race([i.decode().catch(() => {}), new Promise((r) => setTimeout(r, 3000))]))));
      await p.look(`ux-${v}-${name}`);
      expect.soft(await sticksOut(p.page), `ux-${v}-${name}: past the screen's sides`).toEqual([]);
      if (process.env.PW_WS) await p.page.screenshot({ path: `e2e/results/ux/afisha-${v}-${name}-${info.project.name}.png`, animations: 'disabled' });
    }
  });
});

// Telegram's app menu (the four dots beside the tabs, ui/Nav) in its three looks, for the owner to pick from: open, and the install
// steps it leads to, saved as review artifacts (e2e/results/ux: looked at, never compared, never committed).
test.describe('the app menu in Telegram, its three looks', () => {
  const dots = (p: Phone) => p.page.getByRole('button', { name: tr('web.menu'), exact: true });
  for (const v of ['a', 'b', 'c'] as const) test(`assist ${v}`, async ({ open }, info) => {
    const p = await settled(await open('Ali', { path: `/?assist=${v}` }));
    const save = async (name: string) => {
      await p.look(name);
      expect.soft(await sticksOut(p.page), `${name}: past the screen's sides`).toEqual([]);
      if (process.env.PW_WS) await p.page.screenshot({ path: `e2e/results/ux/${name}-${info.project.name}.png`, animations: 'disabled' });
    };
    await dots(p).click();
    await expect(p.page.getByRole('menuitem', { name: tr('page.news') })).toBeVisible();
    await save(`assist-${v}`);
    await p.page.getByRole('menuitem', { name: new RegExp(`${tr('assist.app')}|${tr('assist.get')}`) }).click();
    await expect(p.page.getByRole('button', { name: new RegExp(`${tr('inst.safari')}|${tr('inst.browser')}`) })).toBeVisible();
    if (v === 'c') await save('assist-install');
  });
});

// KBTU's psychologist: the service's page with booking as its one filled button, then the booking sheet in its two looks
// (screens/sheets/Psych.svelte: the strip of days, ?psy=b the days down the page) and the booked hour, for the owner to
// pick from (e2e/results/ux: looked at, never compared, never committed). The free hours are made up here: qa.py's
// server would ask the service's real page.
test.describe('booking the psychologist, its two looks', () => {
  const day = (n: number, ...hours: number[]) => hours.map((h) => Date.UTC(2026, 10, 25 + n, h - 5) / 1000); // Almaty's hours
  const slots = [...day(1, 10, 11, 14, 15, 16), ...day(2, 9, 10, 14), ...day(5, 10, 11, 12, 14, 15, 16, 17), ...day(6, 11, 14, 15), ...day(7, 10, 14, 16), ...day(8, 12, 14)];
  for (const v of ['a', 'b'] as const) test(`psy ${v}`, async ({ open, page, qa }, info) => {
    qa.sql("UPDATE orgs SET slug = 'psy', kind = 'office', name = 'Psychological service' WHERE id = 1");
    await page.route((u) => u.pathname === '/api/me', async (route) => {
      if (route.request().method() !== 'GET') return route.continue();
      const r = await route.fetch();
      await route.fulfill({ response: r, json: { ...(await r.json()), psych: true } });
    });
    let booked: number | null = null;
    await page.route((u) => u.pathname === '/api/slots', (route) => {
      if (route.request().method() === 'POST') booked = route.request().postDataJSON().at;
      return route.fulfill({ json: booked ? { booked } : { booked: null, slots, questions: [{ id: 'q', text: 'Format', options: ['Online', 'Offline'] }], needEmail: true,
        name: 'Ali Nurlanov', phone: '+77010000000', email: 'ali@kbtu.kz' } });
    });
    const p = await settled(await open('Ali', { path: `/?psy=${v}` }));
    const save = async (name: string) => {
      await p.look(name);
      expect.soft(await sticksOut(p.page), `${name}: past the screen's sides`).toEqual([]);
      if (process.env.PW_WS) await p.page.screenshot({ path: `e2e/results/ux/${name}-${info.project.name}.png`, animations: 'disabled' });
    };
    await p.page.getByRole('button', { name: 'Open Mic: stand-up and music', exact: true }).first().click();
    await p.page.getByRole('dialog').getByRole('button', { name: /^Psychological service/ }).click();
    const go = p.page.getByRole('dialog').last().getByRole('button', { name: tr('as.psych'), exact: true });
    await expect(go).toBeVisible();
    await expect(p.page.getByRole('dialog').last().locator('.more')).toBeAttached(); // its page is in
    if (v === 'a') await save('psy-entry');
    await go.click();
    const sheet = p.page.getByRole('dialog', { name: tr('psy.head'), exact: true });
    await sheet.getByRole('button', { name: '14:00', exact: true }).first().click();
    await sheet.getByRole('radio', { name: tr('psy.offline'), exact: true }).click();
    await save(`psy-${v}`);
    await sheet.getByRole('note').scrollIntoViewIfNeeded();
    await save(`psy-${v}-end`);
    await sheet.getByRole('button', { name: new RegExp(`^${tr('psy.go')}`) }).click();
    await expect(sheet.getByRole('button', { name: tr('psy.forget'), exact: true })).toBeVisible();
    expect(booked).toBe(slots[2]);
    if (v === 'a') await save('psy-booked');
  });
});

// Today on the design system (screens/afisha/Today26.svelte) with its big card in each of its three looks (lib/ux.ts:
// ?ux=26 fit, 26b bleed, 26c stage), looked at like the three above: on a tall iPhone and on a budget Android's short
// screen (the card must end above the island), without covers, over a dark poster, and over a near-white one under a
// title of several lines (the words must hold on it).
for (const [size, viewport] of [['tall', { width: 390, height: 844 }], ['short', { width: 360, height: 640 }]] as const) test.describe(`Today, ${size}`, () => {
  test.use({ viewport, deviceScaleFactor: 2 });
  for (const v of ['26', '26b', '26c'] as const) test(`look ${v}`, async ({ open }, info) => {
    let p = await settled(await open('Ali', { path: `/?ux=${v}` }));
    for (const name of ['plain', 'cover', 'cover-bright'] as const) {
      if (name !== 'plain') p = await covered(p, name, 
        (e) => (name === 'cover-bright' && e.title !== 'Board games night' ? { title: `${e.title}: a long evening of games, quizzes and a title that never ends` } : {}));
      await expect(p.page.locator('.heroes')).toBeVisible(); // the look is a lazy chunk
      await p.page.clock.fastForward(5000);
      await p.page.evaluate(() => Promise.all([...document.images].map((i) => Promise.race([i.decode().catch(() => {}), new Promise((r) => setTimeout(r, 3000))]))));
      await p.look(`ux-${v}-${size}-${name}`);
      expect.soft(await sticksOut(p.page), `ux-${v}-${size}-${name}: past the screen's sides`).toEqual([]);
      // the card, the screen's one big thing, ends above the tab bar: its action is never under it
      const bar = await nav(p.page).boundingBox(), cards = await p.page.locator('.heroes').boundingBox();
      if (bar && cards) expect.soft(cards.y + cards.height, `ux-${v}-${size}-${name}: the card ends above the bar`).toBeLessThanOrEqual(bar.y);
      if (process.env.PW_WS) await p.page.screenshot({ path: `e2e/results/ux/today${v}-${size}-${name}-${info.project.name}.png`, animations: 'disabled' });
    }
  });
});

// qa.py's events have no cover: one drawn here is put on them, so the hero's glass is seen over a picture. Two posters:
// a dark colourful one, and a near-white one (white words on the slab must hold on it)
const POSTER = {
  cover: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 1200"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#ff5a3c"/><stop offset=".55" stop-color="#c2185b"/><stop offset="1" stop-color="#2a0f4f"/></linearGradient></defs>
    <rect width="900" height="1200" fill="url(#g)"/><circle cx="640" cy="330" r="250" fill="#ffd23f"/><circle cx="640" cy="330" r="250" fill="none" stroke="#fff" stroke-opacity=".35" stroke-width="40"/>
    <rect x="-80" y="760" width="1100" height="90" fill="#fff" fill-opacity=".9" transform="rotate(-9 450 800)"/>
    <text x="70" y="1010" font-family="sans-serif" font-weight="800" font-size="170" fill="#fff">OPEN MIC</text><text x="76" y="1090" font-family="sans-serif" font-weight="600" font-size="44" letter-spacing="8" fill="#fff">STAND-UP AND MUSIC</text></svg>`,
  'cover-bright': `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 1200"><rect width="900" height="1200" fill="#fbfaf5"/><circle cx="250" cy="300" r="170" fill="#ffe45c"/>
    <rect x="-80" y="520" width="1100" height="70" fill="#e5322d" transform="rotate(-14 450 560)"/>
    <text x="60" y="900" font-family="sans-serif" font-weight="800" font-size="210" fill="#111">GAMES</text><text x="64" y="1060" font-family="sans-serif" font-weight="800" font-size="150" fill="#111">NIGHT</text>
    <text x="68" y="1130" font-family="sans-serif" font-weight="600" font-size="40" letter-spacing="8" fill="#555">BOARD GAMES · ROOM 305</text></svg>`,
  // words from its very top edge to its bottom one, as the clubs' own posters have them
  'cover-top': `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 1200"><rect width="900" height="1200" fill="#5a4030"/><circle cx="450" cy="700" r="300" fill="#e9c9a4"/><circle cx="450" cy="640" r="130" fill="#7a2f2a"/>
    <g font-family="sans-serif" text-anchor="middle"><text x="450" y="62" font-weight="800" font-size="62" fill="#ffe3b0">HOW TO FINISH THE TERM</text><text x="450" y="136" font-weight="800" font-size="62" fill="#ffe3b0">WITHOUT BURNING OUT</text>
    <text x="450" y="200" font-weight="600" font-size="36" fill="#fff">An open talk with the psychologists</text>
    <rect y="1110" width="900" height="90" fill="#fff"/><text x="450" y="1170" font-weight="700" font-size="40" fill="#111">27.11 · 18:30 · ATRIUM</text></g></svg>`,
  'cover-wide': `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 900"><defs><linearGradient id="w" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#3f8fe0"/><stop offset=".6" stop-color="#f3a45c"/><stop offset="1" stop-color="#3b2a20"/></linearGradient></defs>
    <rect width="1600" height="900" fill="url(#w)"/><circle cx="1250" cy="230" r="120" fill="#fff3c4"/><rect x="250" y="430" width="1100" height="330" fill="#e8d9bd"/><rect x="250" y="400" width="1100" height="40" fill="#b9a47f"/>
    <text x="800" y="660" text-anchor="middle" font-family="sans-serif" font-weight="800" font-size="230" fill="#17346b">CAMPUS</text></svg>`,
};
type Ev = { startsAt: number; title: string; org: object };
/** every event as `change` makes it (what qa.py's seed has none of) */
async function changed(p: Phone, change: (e: Ev) => object) {
  await p.page.route((u) => u.pathname === '/api/events', async (route) => {
    const r = await route.fetch();
    await route.fulfill({ response: r, json: ((await r.json()) as Ev[]).map((e) => ({ ...e, ...change(e) })) });
  });
  // its details say the same: the sheet brings the card up to them
  await p.page.route((u) => /^\/api\/events\/\d+$/.test(u.pathname), async (route) => {
    if (route.request().method() !== 'GET') return route.fallback();
    const r = await route.fetch(), e = await r.json() as Ev;
    await route.fulfill({ response: r, json: { ...e, ...change(e) } });
  });
  await p.page.reload();
  return settled(p);
}
/** every event wears the drawn poster `name` */
async function covered(p: Phone, name: keyof typeof POSTER, more: object | ((e: Ev) => object) = {}) {
  const wide = name === 'cover-wide';
  const cover = { url: `fx/${name}.svg`, thumb: `fx/${name}.svg`, w: wide ? 1600 : 900, h: wide ? 900 : 1200, blur: '', color: { cover: '#c2185b', 'cover-bright': '#f4f1e6', 'cover-top': '#5a4030', 'cover-wide': '#3f8fe0' }[name] };
  await p.page.route((u) => u.pathname.endsWith(`/fx/${name}.svg`), (route) => route.fulfill({ contentType: 'image/svg+xml', body: POSTER[name] }));
  return changed(p, (e) => ({ cover, ...(typeof more === 'function' ? more(e) : more) }));
}
// The Today card for the owner to look at (e2e/results/ux: looked at, never compared, never committed): with no
// picture, over a near-white poster under a long Kazakh title, over a dark poster and over a wide one. The contrast of
// its words is measured on the picture taken: each word's colour against every pixel of the ground under it.
test('the Today card, to look at', async ({ open }, info) => {
  let p = await ali(open);
  const kk = '\u049a\u0430\u0437\u0430\u049b\u0441\u0442\u0430\u043d-\u0411\u0440\u0438\u0442\u0430\u043d \u0442\u0435\u0445\u043d\u0438\u043a\u0430\u043b\u044b\u049b \u0443\u043d\u0438\u0432\u0435\u0440\u0441\u0438\u0442\u0435\u0442\u0456 \u0441\u0442\u0443\u0434\u0435\u043d\u0442\u0442\u0435\u0440\u0456\u043d\u0456\u04a3 \u0436\u0430\u04a3\u0430 \u0436\u044b\u043b\u0434\u044b\u049b \u049b\u0430\u0439\u044b\u0440\u044b\u043c\u0434\u044b\u043b\u044b\u049b \u043a\u043e\u043d\u0446\u0435\u0440\u0442\u0456';
  for (const name of ['plain', 'cover-bright', 'cover', 'cover-wide'] as const) {
    if (name !== 'plain') p = await covered(p, name);
    const page = p.page, card = page.locator('.heroes .hc').first();
    await expect(card).toBeVisible();
    // the long title is written into the card itself: settled() knows the first card by its seeded name
    if (name === 'cover-bright') await card.evaluate((el, kk) => { el.classList.add('lengthy'); el.querySelector('.title')!.textContent = kk; }, kk);
    await page.clock.fastForward(5000);
    await page.evaluate(() => Promise.all([...document.images].map((i) => Promise.race([i.decode().catch(() => {}), new Promise((r) => setTimeout(r, 3000))]))));
    await p.look(`card-${name}`);
    if (!process.env.PW_WS) continue;
    await page.screenshot({ path: `e2e/results/ux/card-${name}-${info.project.name}.png`, animations: 'disabled' });
    // the same screen with the words unpainted is the ground under them
    const words = await card.evaluate((c) => [...c.querySelectorAll<HTMLElement>('.eye, .title, .meta, .sub, .tag .badge, .action button')].map((el) => {
      const r = el.getBoundingClientRect(), ink = getComputedStyle(el).color;
      for (const e of [el, ...el.querySelectorAll<HTMLElement>('*')]) e.style.setProperty('color', 'transparent', 'important');
      // a pill: its round ends and the pixel its edge shares with the card are not the word's ground
      const round = el.matches('.badge, button') ? r.height / 2 : 0, edge = round ? 1 : 0;
      return { what: el.className.split(' ')[0] || el.tagName.toLowerCase(), ink, x: r.x + round, y: Math.ceil(r.y) + edge, w: r.width - 2 * round, h: Math.floor(r.height) - 2 * edge - 1 };
    }));
    const ground = (await page.screenshot({ animations: 'disabled', scale: 'css' })).toString('base64');
    const low = await page.evaluate(async ({ words, ground }) => {
      const pic = await createImageBitmap(await (await fetch(`data:image/png;base64,${ground}`)).blob());
      const cv = new OffscreenCanvas(pic.width, pic.height), cx = cv.getContext('2d', { willReadFrequently: true })!;
      const lum = (r: number, g: number, b: number) => [r, g, b].map((v) => (v /= 255) <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4).reduce((s, v, i) => s + v * [0.2126, 0.7152, 0.0722][i], 0);
      let low = { what: '', ratio: 99 };
      for (const w of words) {
        cx.clearRect(0, 0, 1, 1); cx.fillStyle = w.ink; cx.fillRect(0, 0, 1, 1); // the ink as the browser reads it, its alpha kept
        const [ir, ig, ib, ia] = cx.getImageData(0, 0, 1, 1).data;
        cx.drawImage(pic, 0, 0);
        const x = Math.max(0, Math.floor(w.x)), y = Math.max(0, Math.floor(w.y)), d = cx.getImageData(x, y, Math.max(1, Math.min(pic.width - x, Math.ceil(w.w))), Math.max(1, Math.ceil(w.h))).data;
        for (let i = 0; i < d.length; i += 4) {
          const a = ia / 255, over = (c: number, g: number) => c * a + g * (1 - a);
          const l1 = lum(over(ir, d[i]), over(ig, d[i + 1]), over(ib, d[i + 2])), l2 = lum(d[i], d[i + 1], d[i + 2]);
          const ratio = (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
          if (ratio < low.ratio) low = { what: w.what, ratio };
        }
      }
      return low;
    }, { words, ground });
    appendFileSync('e2e/results/ux/card-contrast.txt', `${info.project.name} ${name}: lowest ${low.ratio.toFixed(2)} (${low.what})\n`);
    expect.soft(low.ratio, `card-${name}: the words hold 4.5:1 (${low.what})`).toBeGreaterThanOrEqual(4.5);
  }
});

for (const name of ['cover', 'cover-bright'] as const) test(`Afisha, the hero over a poster (${name})`, async ({ open }) => {
  await shot(await covered(await open('Ali'), name), `afisha-${name}`); // the whole first screen: the card among the circles and the list
});

// the first screen with little to show and with much: the recap's door and one club (a line of pills) over a tall
// poster; no recap, a row of clubs' circles and a wide poster, which stands in its card with no empty bands
for (const [name, poster, few] of [['few-tall', 'cover', true], ['many-wide', 'cover-wide', false]] as const) test(`Afisha, the first screen whole (${name})`, async ({ open, qa }, info) => {
  const now = info.project.metadata.now as number;
  qa.sql(`${few ? "INSERT OR REPLACE INTO meta (key, value) VALUES ('recap', 'on');" : ''}
    INSERT INTO posts (org_id, author_id, title, body, created_at)
    SELECT id, 1, 'Club news', 'Rehearsal moves to the Atrium this week, bring friends.', ${now} - id * 3600 FROM orgs WHERE kind = 'club' AND official = 1 AND ${few ? "slug = 'enactuskbtu'" : '1'} ORDER BY id LIMIT 7;
    INSERT OR IGNORE INTO subscriptions (user_id, org_id, created_at) SELECT 2, org_id, ${now} FROM posts;`);
  const p = await covered(await open('Ali'), poster);
  await shot(p, `afisha-${name}`);
  const card = (await p.page.locator('.heroes .hc').first().boundingBox())!, pic = (await p.page.locator('.heroes .hc').first().locator('.top img').boundingBox())!;
  // the poster lies on its card whole; a wide one as wide as the card's inset lets it
  expect.soft(pic.width / pic.height, 'the poster keeps its shape').toBeCloseTo(few ? 3 / 4 : 16 / 9, 1);
  if (!few) expect.soft(card.width - pic.width, 'a wide poster is as wide as its card lets it').toBeLessThanOrEqual(25);
  expect.soft(card.height, 'the card stays within 55% of the screen').toBeLessThanOrEqual(812 * 0.55 + 1);
});

/** the Open Mic's sheet, alone: the Afisha under it scrolls to the card the tap found */
async function eventSheet(p: Phone, name: string, end = false, linked = false) {
  if (!linked) await p.page.getByRole('button', { name: 'Open Mic: stand-up and music', exact: true }).first().click();
  const sheet = p.page.getByRole('dialog').filter({ hasText: 'Atrium' });
  await expect(sheet).toBeVisible();
  if (end) await expect(sheet.getByRole('button', { name: tr('cm.report') })).toBeAttached(); // its last row is in
  await shot(p, name, sheet, false, end ? () => scrolled(sheet.locator('.body').first(), 'end') : undefined);
}
test('an event', async ({ open }) => eventSheet(await ali(open), 'event'));
// under a dark poster and a near-white one
for (const name of ['cover', 'cover-bright'] as const) test(`an event over a poster (${name})`, async ({ open }) => eventSheet(await covered(await open('Ali'), name), `event-${name}`));
// a poster with words at its top edge, an official service's event with a long title: nothing of ours lies on the
// picture, and on a small phone the title, the time and the place still stand clear of the bar's button
test('an event over a poster with words at its top', async ({ open }, info) => {
  const p = await covered(await open('Ali', { path: '/?startapp=ev_1' }), 'cover-top', (e) => (e.title.startsWith('Open Mic') ? { title: 'How to finish the term without burning out?', org: { ...e.org, kind: 'office', official: true } } : {}));
  await eventSheet(p, 'event-cover-top', false, true);
  const sheet = p.page.getByRole('dialog').filter({ hasText: 'Atrium' });
  await p.page.setViewportSize({ width: 320, height: 568 });
  await p.page.clock.fastForward(5000);
  await p.look('event-cover-top-320');
  expect.soft(await sticksOut(p.page), "event-cover-top-320: past the screen's sides").toEqual([]);
  if (process.env.PW_WS) await p.page.screenshot({ path: `e2e/results/ux/event-cover-top-320-${info.project.name}.png`, animations: 'disabled' });
  await expect.soft(sheet.locator('.hero button')).toHaveCount(1); // the picture's own tap
  const place = (await sheet.locator('.slab .where').first().boundingBox())!, go = (await sheet.locator('.foot button').first().boundingBox())!;
  expect.soft(place.y + place.height, 'the place above the button').toBeLessThanOrEqual(go.y);
});
// called off: its cover goes grey. By its link: the Afisha lists no cancelled event to tap
test('a cancelled event', async ({ open }) => eventSheet(await covered(await open('Ali', { path: '/?startapp=ev_1' }), 'cover', { status: 'cancelled' }), 'event-cancelled', false, true));
// the island with a note in it (a sign-up deadline), the sheet scrolled to its end: the last row stays clear of the island
// an event's own questions at sign-up: my name is the profile's, shown and never a field, and still sent under its label
test("an event's questions", async ({ open, qa }) => {
  const Q = [{ label: 'Chess.com username', kind: 'text', required: true }, { label: 'Full name', kind: 'text', required: true }, { label: 'Your level', kind: 'choice', options: ['Beginner', 'I play sometimes', 'Rated player'], required: false }];
  qa.sql(`UPDATE events SET questions = '${JSON.stringify(Q)}' WHERE id = 2; DELETE FROM registrations WHERE event_id = 2 AND user_id = 2;`);
  const p = await settled(await open('Ali', { path: '/?startapp=ev_2' }));
  await p.page.getByRole('dialog').last().getByRole('button', { name: tr('event.go'), exact: true }).click();
  const form = p.page.getByRole('dialog').filter({ hasText: tr('qs.sub') });
  await expect(form.getByText('Ali Nurlanov', { exact: true })).toBeVisible();
  await expect(form.getByRole('textbox')).toHaveCount(1);
  await shot(p, 'event-form', form);
  await form.getByRole('button', { name: tr('event.go'), exact: true }).click(); // the required one is empty
  await expect(form.getByText(tr('ed.need'))).toHaveCount(1);
  await expect(form.getByRole('textbox')).toBeFocused();
  await form.getByRole('textbox').fill('ali_plays');
  await form.getByRole('button', { name: 'Rated player', exact: true }).click();
  const sent = p.page.waitForRequest((r) => !!r.postData()?.includes('ali_plays'));
  await form.getByRole('button', { name: tr('event.go'), exact: true }).click();
  expect((await sent).postDataJSON().answers).toEqual([{ q: 'Chess.com username', a: 'ali_plays' }, { q: 'Full name', a: 'Ali Nurlanov' }, { q: 'Your level', a: 'Rated player' }]);
});
test('an event, its end over the island', async ({ open }) => eventSheet(await changed(await open('Ali'), (e) => ({ regUntil: e.startsAt - 3600 })), 'event-end', true));
// The event's sheet in its three looks (lib/ux eventLook), for the owner to pick from: with no cover, over a dark poster
// and over a near-white one, saved as review artifacts (e2e/results/ux: looked at, never compared, never committed).
// Goes with the looks once he picks.
for (const v of ['poster', 'ticket', 'card'] as const) test(`an event, look ${v}`, async ({ open }, info) => {
  let p = await settled(await open('Ali', { path: `/?look=${v}` }));
  // (clip: a vertical video over the dark poster; its file never comes here, so its still stands in)
  await p.page.route((u) => u.pathname.endsWith('/fx/clip.mp4'), (route) => route.fulfill({ contentType: 'video/mp4', body: '' }));
  for (const name of ['plain', 'cover', 'cover-bright', 'clip'] as const) {
    if (name !== 'plain') p = await covered(p, name === 'clip' ? 'cover' : name, name === 'clip' ? { video: { id: 1, status: 'ready', url: 'fx/clip.mp4', duration: 9, poster: null, error: null } } : {});
    await p.page.getByRole('button', { name: 'Open Mic: stand-up and music', exact: true }).first().click();
    await expect(p.page.getByRole('dialog').filter({ hasText: 'Atrium' }).getByRole('button', { name: tr('cm.report') })).toBeAttached(); // its last row is in
    await p.page.clock.fastForward(5000);
    await p.page.evaluate(() => Promise.all([...document.images].map((i) => Promise.race([i.decode().catch(() => {}), new Promise((r) => setTimeout(r, 3000))]))));
    await p.look(`event-${v}-${name}`);
    expect.soft(await sticksOut(p.page), `event-${v}-${name}: past the screen's sides`).toEqual([]);
    if (process.env.PW_WS) await p.page.screenshot({ path: `e2e/results/ux/event-${v}-${name}-${info.project.name}.png`, animations: 'disabled' });
  }
  if (v !== 'poster') return;
  // the default look on a small phone, then a tap on the picture: the whole poster in the photo viewer
  await p.page.setViewportSize({ width: 320, height: 568 });
  p = await covered(p, 'cover');
  await p.page.getByRole('button', { name: 'Open Mic: stand-up and music', exact: true }).first().click();
  const sheet = p.page.getByRole('dialog').filter({ hasText: 'Atrium' });
  await expect(sheet.getByRole('button', { name: tr('cm.report') })).toBeAttached();
  await p.page.clock.fastForward(5000);
  await p.look('event-poster-320');
  expect.soft(await sticksOut(p.page), "event-poster-320: past the screen's sides").toEqual([]);
  if (process.env.PW_WS) await p.page.screenshot({ path: `e2e/results/ux/event-poster-320-${info.project.name}.png`, animations: 'disabled' });
  await sheet.getByRole('button', { name: tr('fc.photo'), exact: true }).click();
  await expect(p.page.locator('.viewer img').first()).toBeVisible();
  await p.page.clock.fastForward(5000);
  await p.look('event-poster-viewer');
  if (process.env.PW_WS) await p.page.screenshot({ path: `e2e/results/ux/event-poster-viewer-${info.project.name}.png`, animations: 'disabled' });
});

// a club's sheet, opened from its event's: the list's card and the footer at once, then its page in one piece under
// them. The page is held back first: the footer's button must already stand where it stays (it went from one wide
// button to two as the page landed, and rows already shown were pushed down by the ones coming in above them)
test('a club', async ({ open }) => {
  const p = await ali(open);
  let land = () => {};
  const held = new Promise<void>((r) => (land = r));
  await p.page.route((u) => u.pathname === '/api/orgs/1', async (route) => { await held; await route.continue(); });
  await p.page.getByRole('button', { name: 'Open Mic: stand-up and music', exact: true }).first().click();
  await p.page.getByRole('dialog').getByRole('button', { name: 'Open Mic Club', exact: true }).click();
  const sheet = p.page.getByRole('dialog').last();
  // "Message the club" (the list's word that there is someone to write to) and the footer's own button
  const write = sheet.getByRole('button', { name: tr('join.write'), exact: true }), apply = sheet.getByRole('button', { name: tr('join.apply'), exact: true });
  const lead = sheet.getByText(tr('club.lead'), { exact: true });
  await expect(write).toBeVisible();
  await expect(apply).toBeVisible();
  await expect(lead).toHaveCount(0);
  const before = [await write.boundingBox(), await apply.boundingBox()];
  land();
  await expect(lead).toBeVisible();
  expect([await write.boundingBox(), await apply.boundingBox()]).toEqual(before);
  await shot(p, 'club', sheet);
});

/** the Clubs tab's list opened: every club by name (closed until its row is tapped) */
const everyClub = (page: Page) => page.getByRole('button', { name: new RegExp(`^${tr('clubs.allN').split('{')[0]}\\d`) }).click();
// a club with a lanyard of its own, from Clubs: its badge is the cover
test('a club on its own badge', async ({ open }) => {
  const p = await ali(open);
  await nav(p.page).getByRole('button', { name: tr('page.clubs'), exact: true }).click();
  await everyClub(p.page);
  await p.page.locator('.tab.on .row .rt', { hasText: 'KBTU Cybersport' }).click();
  const sheet = p.page.getByRole('dialog').last();
  await expect(sheet.locator('.more')).toBeAttached(); // its page is in
  await shot(p, 'club-badge', sheet);
});

// applying to a club's round (one with questions: a round with none is sent by the one tap): the form, then where it stands
test('applying to a club', async ({ open }) => {
  await (await open('Dana')).api('/api/orgs/1/round', { title: 'Spring casting', closesAt: 1796216400, departments: [], nextText: 'Auditions in the Atrium, bring your own song.',
    questions: [{ kind: 'one', text: 'Which team?', options: ['Stage', 'Sound', 'Media'], required: true }, { kind: 'short', text: 'Why us?', required: true }, { kind: 'long', text: 'About you', required: false }] });
  const p = await ali(open);
  await p.page.getByRole('button', { name: 'Open Mic: stand-up and music', exact: true }).first().click();
  await p.page.getByRole('dialog').getByRole('button', { name: 'Open Mic Club', exact: true }).click();
  await p.page.getByRole('dialog').last().getByRole('button', { name: tr('join.apply'), exact: true }).click();
  const form = p.page.getByRole('dialog').filter({ has: p.page.getByRole('heading', { name: 'Spring casting' }) });
  await form.getByRole('button', { name: 'Stage', exact: true }).click();
  await form.getByLabel('Why us?').fill('I host the open mic at my dorm');
  await form.getByLabel('Why us?').blur(); // no keyboard: the island back at the sheet's foot
  await shot(p, 'club-apply', form, false, () => form.getByRole('heading', { name: 'Spring casting' }).scrollIntoViewIfNeeded());
  await form.getByRole('button', { name: tr('cast.send') }).click();
  await expect(form.getByText(tr('cast.botTells'))).toBeVisible();
  await shot(p, 'club-applied', form);
});

test('Clubs', async ({ open }) => {
  const p = await ali(open);
  await nav(p.page).getByRole('button', { name: tr('page.clubs'), exact: true }).click();
  await expect(p.page.getByRole('heading', { name: new RegExp(`^${tr('clubs.allClubs')}`) })).toBeVisible();
  await shot(p, 'clubs');
});

test('Clubs, every club in its list', async ({ open }) => {
  const p = await ali(open);
  await nav(p.page).getByRole('button', { name: tr('page.clubs'), exact: true }).click();
  // the card's top clear of the capsule (its scroll margin)
  await everyClub(p.page);
  const list = p.page.getByRole('heading', { name: new RegExp(`^${tr('clubs.allClubs')}`) }).locator('xpath=ancestor::section[1]');
  await shot(p, 'clubs-list', undefined, false, () => scrolled(list, 'top'));
});

test('Clubs, its end', async ({ open }) => {
  const p = await ali(open);
  await nav(p.page).getByRole('button', { name: tr('page.clubs'), exact: true }).click();
  await p.page.getByRole('button', { name: tr('create.button'), exact: true }).evaluate((el) => el.closest('.scroll')!.scrollTo(0, 1e6)); // the list's row, the chats, News, a new club
  await shot(p, 'clubs-end');
});

test('Clubs, with my own', async ({ open }) => {
  const p = await settled(await open('Dana'));
  await nav(p.page).getByRole('button', { name: tr('page.clubs'), exact: true }).click();
  await expect(p.page.getByRole('group', { name: tr('clubs.mineTitle') })).toBeVisible();
  await shot(p, 'clubs-mine');
});

// the feed's row in its states at once: the hackathon post is being talked about, the library one wears my reaction
const lively = (page: Page) => page.route('**/api/forum-posts/feed/page*', async (r) => {
  const res = await r.fetch(), feed = await res.json() as { posts: { id: number; hot: boolean; reactions: { emoji: string }[]; pick: string; picks: { emoji: string; n: number }[] }[] };
  for (const post of feed.posts) {
    if (post.id === 1) post.hot = true;
    if (post.id === 2) { post.pick = post.reactions[0].emoji; post.picks = [{ emoji: post.pick, n: 1 }]; }
  }
  await r.fulfill({ response: res, json: feed });
});

test('Forum', async ({ open, page }) => {
  await lively(page);
  const p = await ali(open);
  await nav(p.page).getByRole('button', { name: tr('tab.forum') }).click();
  await expect(p.page.locator('section[aria-hidden="false"]').getByRole('article').first()).toBeVisible();
  await shot(p, 'forum');
  // a long post over its photo: four lines, an ellipsis, More right under the words
  const long = p.page.locator('article', { hasText: 'Who wants to team up' });
  await shot(p, 'forum-long', undefined, false, () => long.evaluate((el: HTMLElement) => el.closest('.scroll')!.scrollTo(0, el.offsetTop - 120)));
});

// after my own reaction: the empty field of a post nobody answered is lit, an answered post says "Reply"
test('Forum, after my reactions', async ({ open }) => {
  const p = await ali(open);
  await nav(p.page).getByRole('button', { name: tr('tab.forum') }).click();
  for (const id of [3, 2]) {
    await p.page.locator(`[data-post="${id}"] .rx`).click();
    await p.page.locator(`[data-post="${id}"] .five button`).first().click();
    await expect(p.page.locator(`[data-post="${id}"] .say.lit`)).toBeVisible();
  }
  await shot(p, 'forum-reply', undefined, false, () => p.page.locator('[data-post="2"]').evaluate((el: HTMLElement) => { const s = el.closest('.scroll')!; s.scrollTop += el.getBoundingClientRect().bottom - innerHeight + 170; })); // both rows, clear of the plus
});

// Telegram fullscreen on an iPhone (its insets as Telegram sets them): the top fades from under the clock into the page,
// and the capsules' glass takes the photo's colour behind it
test('Forum, Telegram fullscreen', async ({ open, page }) => {
  const p = await ali(open);
  const insets = () => p.page.evaluate(() => {
    document.documentElement.style.setProperty('--tg-safe-area-inset-top', '59px');
    document.documentElement.style.setProperty('--tg-content-safe-area-inset-top', '46px');
  });
  await insets();
  await nav(p.page).getByRole('button', { name: tr('tab.forum') }).click();
  const post = p.page.locator('article', { hasText: 'Who wants to team up' });
  await expect(post).toBeVisible();
  // its photos (~190 px into the card) right under the clock and the capsules
  const under = () => post.evaluate((el: HTMLElement) => { const s = el.closest('.scroll')!; s.scrollTo(0, s.scrollTop + el.getBoundingClientRect().top + 120); });
  await shot(p, 'forum-fullscreen', undefined, false, under);
  await page.setViewportSize({ width: 320, height: 568 });
  await shot(p, 'forum-fullscreen-320', undefined, false, under);
});

// the Forum at 320 px, then its writing field out of the round plus
test('Forum, narrow, and writing', async ({ open, page }) => {
  await page.setViewportSize({ width: 320, height: 568 });
  await lively(page);
  const p = await ali(open);
  await nav(p.page).getByRole('button', { name: tr('tab.forum') }).click();
  await expect(p.page.locator('section[aria-hidden="false"]').getByRole('article').first()).toBeVisible();
  await shot(p, 'forum-320');
  // the row under a post at 320: with answers and their faces, with my reaction, one being talked about (a taller
  // window, so the three rows are in one picture)
  await page.setViewportSize({ width: 320, height: 900 });
  const mine = p.page.locator('article', { hasText: 'Is the library open on Sunday' });
  await shot(p, 'forum-rows-320', undefined, false, () => mine.evaluate((el: HTMLElement) => el.closest('.scroll')!.scrollTo(0, el.offsetTop - 220)));
  await page.setViewportSize({ width: 375, height: 812 });
  await p.page.locator('[data-compose]').click();
  await p.page.getByRole('dialog', { name: tr('fc.new') }).getByRole('textbox', { name: tr('fc.ph') }).fill('Does anyone have a spare laptop charger in the library today?');
  await shot(p, 'forum-write');
});

// who answered, by the count: under the masked post two masks and a face, under the signed one a mask and two faces (the
// mask is Bota's own second voice there: a mask and a face, never one of them), at 375 and 320 px
test('Forum, who answered', async ({ open, page, qa }) => {
  qa.sql(`INSERT INTO fchan_replies (id, post_id, body, status, tg_msg, created_at, published_at)
      SELECT msg, post, 'Said under a mask', 'live', msg, at, at FROM (SELECT MAX(at) + 60 AS at FROM fchan_comments), (SELECT 611 AS msg, 1 AS post UNION SELECT 612, 2 UNION SELECT 613, 2);
    INSERT INTO fchan_signed (reply_id, user_id, anon, nick_a, nick_n) VALUES (611, 3, 1, 4, 2), (612, 3, 1, 4, 2), (613, 2, 1, 6, 9);
    UPDATE fchan_posts SET comments = CASE id WHEN 1 THEN 3 ELSE 4 END WHERE id IN (1, 2);`);
  await page.setViewportSize({ width: 375, height: 1000 });
  const p = await ali(open);
  await nav(p.page).getByRole('button', { name: tr('tab.forum') }).click();
  const masked = p.page.locator('[data-post="2"]'), named = p.page.locator('[data-post="1"]');
  await expect(named).toBeVisible();
  const both = () => masked.evaluate((el: HTMLElement) => { const s = el.closest('.scroll')!; s.scrollTop += el.getBoundingClientRect().top - 110; });
  await shot(p, 'forum-faces', undefined, false, both);
  await page.setViewportSize({ width: 320, height: 1000 });
  await shot(p, 'forum-faces-320', undefined, false, both);
  await expect(masked.locator('.faces > *')).toHaveCount(3);
  await expect(masked.locator('.faces > .mask')).toHaveCount(2);
  await expect(named.locator('.faces > *')).toHaveCount(3);
  await expect(named.locator('.faces > .mask')).toHaveCount(1);
  // a tap on them opens the comments, as the icon does
  await masked.locator('.faces').click();
  await expect(p.page.getByRole('dialog', { name: tr('fct.title') }).getByText('Same question here')).toBeVisible();
});

// a forum post as the whole screen with its answers (mine among them), the field with words in it, and the face flipped to a mask
test("Forum, a post's comments", async ({ open }) => {
  const p = await ali(open);
  await nav(p.page).getByRole('button', { name: tr('tab.forum') }).click();
  await p.page.locator('[data-post="2"] .open').click({ position: { x: 200, y: 22 } });
  const thread = p.page.getByRole('dialog', { name: tr('fct.title') });
  await expect(thread.getByText('Same question here')).toBeVisible();
  await shot(p, 'forum-thread'); // a masked post: the field starts masked
  await thread.getByRole('textbox').fill('The reading room on the third floor is open till eight');
  await thread.getByRole('switch', { name: forumWords['forumb.face'], exact: true }).click();
  await shot(p, 'forum-thread-write');
  await thread.getByRole('switch', { name: forumWords['forumb.face'], exact: true }).click();
  await shot(p, 'forum-thread-anon');
});

test('Forum translation on the feed and in a thread', async ({ open, page }) => {
  await page.addInitScript(() => localStorage.setItem('kb-lang', 'ru'));
  await page.route(/\/api\/me(?:\?|$)/, async (r) => {
    const response = await r.fetch(), me = await response.json() as { off?: string[] };
    await r.fulfill({ response, json: { ...me, off: me.off?.filter((area) => area !== 'translate') } });
  });
  const post = 'Is the library open on Sunday during the exam weeks? The site says nothing.';
  const comment = 'Same question here';
  const translated = '\u0411\u0438\u0431\u043b\u0438\u043e\u0442\u0435\u043a\u0430 \u043e\u0442\u043a\u0440\u044b\u0442\u0430 \u0432 \u0432\u043e\u0441\u043a\u0440\u0435\u0441\u0435\u043d\u044c\u0435?';
  const answer = '\u0423 \u043c\u0435\u043d\u044f \u0442\u043e\u0442 \u0436\u0435 \u0432\u043e\u043f\u0440\u043e\u0441';
  const taps: unknown[] = [];
  await page.route('**/api/forum-posts/2/translate', async (r) => {
    const tap = r.request().postDataJSON() as { comments: boolean };
    taps.push(tap);
    await r.fulfill({ json: { p: { source: post, text: translated }, ...(tap.comments ? { c604: { source: comment, text: answer } } : {}) } });
  });
  const p = await ali(open);
  await nav(page).getByRole('button', { name: tr('tab.forum') }).click();
  const row = page.locator('[data-post="2"]');
  await row.getByRole('button', { name: tr('fch.tr'), exact: true }).click();
  await expect(row.getByText(translated, { exact: true })).toBeVisible();
  await shot(p, 'forum-translate');
  await page.setViewportSize({ width: 320, height: 568 });
  await shot(p, 'forum-translate-320');
  await row.locator('.open').click({ position: { x: 200, y: 22 } });
  const thread = page.getByRole('dialog', { name: tr('fct.title') });
  await expect(thread.getByText(translated, { exact: true })).toBeVisible();
  await expect(thread.getByText(comment, { exact: true })).toBeVisible();
  await thread.getByRole('button', { name: tr('fch.tr'), exact: true }).click();
  await expect(thread.getByText(answer, { exact: true })).toBeVisible();
  await shot(p, 'forum-translate-thread-320');
  await page.setViewportSize({ width: 375, height: 812 });
  await shot(p, 'forum-translate-thread');
  await thread.getByRole('button', { name: tr('fch.trOrig'), exact: true }).click();
  await expect(thread.getByText(post, { exact: true })).toBeVisible();
  await expect(thread.getByText(comment, { exact: true })).toBeVisible();
  expect(taps).toEqual([{ to: 'ru', comments: false }, { to: 'ru', comments: true }]);
});

// The creator's lanyard in its three looks (ui/SowerArt), for the owner to pick from: saved as review artifacts
// (e2e/results/ux: looked at, never compared, never committed). Goes with the two looks he doesn't pick.
for (const v of ['seed', 'orbit', 'horizon'] as const) test(`SOWER, look ${v}`, async ({ open, qa }, info) => {
  qa.sql('UPDATE users SET is_founder = 1');
  const p = await settled(await open('Ali', { path: `/?sower=${v}` }));
  await nav(p.page).getByRole('button', { name: tr('tab.profile'), exact: true }).click();
  await expect(p.page.locator(`.hang.sower .badge .sa.${v}`)).toBeVisible();
  await p.page.clock.fastForward(5000);
  await p.look(`sower-${v}`);
  if (process.env.PW_WS) await p.page.screenshot({ path: `e2e/results/ux/sower-${v}-${info.project.name}.png`, animations: 'disabled' });
});

// The corner is the emblem of the lanyard worn, on every card; my own has the QR key at the strip's end: the Creator, a
// club's President, a student in two clubs, one in none in the school's lanyard and in KBTU's; each one's own card, its QR side, the QR full screen and the invite, then the same
// person seen by someone else. Saved as review artifacts (e2e/results/ux: looked at, never compared, never committed).
test.describe('the badge\'s corner', () => {
  test.use({ deviceScaleFactor: 2 });
  const club = "INSERT OR REPLACE INTO org_members (org_id, user_id, role, joined_at) SELECT id, 2, 'president', 0 FROM orgs WHERE slug = 'enactuskbtu'";
  const two = "INSERT OR REPLACE INTO org_members (org_id, user_id, role, joined_at) SELECT id, 2, 'member', 0 FROM orgs WHERE slug IN ('enactuskbtu', 'shadekbtu')";
  for (const [who, sql, sealed] of [['creator', 'UPDATE users SET is_founder = 1 WHERE id = 2', true], ['president', club, false], ['member', two, false],
    ['student', '', false], ['student-kbtu', "UPDATE users SET skin_pick = 'kbtu' WHERE id = 2", false],
    // each archive look, the Creator's to wear
    ...(['dota_ancient', 'dota_clash', 'dota_rune', 'sigil', 'autograph'] as const).map((k) => [k, `UPDATE users SET is_founder = 1, skin_look = '${k}' WHERE id = 2`, false] as const)] as const) test(who, async ({ open, qa }, info) => {
    if (sql) qa.sql(sql);
    const save = async (p: Phone, name: string) => {
      await p.page.clock.fastForward(5000);
      await p.page.evaluate(() => Promise.all([...document.images].map((i) => Promise.race([i.decode().catch(() => {}), new Promise((r) => setTimeout(r, 3000))]))));
      await p.look(`corner-${who}-${name}`);
      expect.soft(await sticksOut(p.page), `corner-${who}-${name}: past the screen's sides`).toEqual([]);
      if (process.env.PW_WS) await p.page.screenshot({ path: `e2e/results/ux/corner-${who}-${name}-${info.project.name}.png`, animations: 'disabled' });
    };
    const p = await ali(open), { page } = p;
    await nav(page).getByRole('button', { name: tr('tab.profile'), exact: true }).click();
    const key = page.getByRole('button', { name: tr('me.qr'), exact: true });
    await expect(key).toBeVisible();
    await expect(page.locator('.hang .badge > .medal')).toHaveCount(1);
    await save(p, 'own');
    await page.setViewportSize({ width: 320, height: 568 }); // the narrowest phone: the emblem, the name and the key all fit
    await save(p, 'own-320');
    await page.setViewportSize({ width: 375, height: 812 });
    await key.click();
    const plate = page.locator('.back .plate');
    await expect(plate.locator('.qr > svg')).toBeVisible();
    await save(p, 'back');
    await plate.click();
    await expect(page.locator('.stage .plate .qr > svg')).toBeInViewport();
    await save(p, 'full');
    await p.back.press();
    await expect(page.locator('.stage')).toHaveCount(0);
    await p.back.press();
    await page.getByRole('button', { name: new RegExp(`^${tr('ref.title')}`) }).first().click();
    const invite = page.getByRole('dialog', { name: tr('ref.title') });
    await expect(invite.locator('.plate .qr > svg')).toBeVisible();
    await expect(invite.locator('.bmed')).toHaveCount(sealed ? 0 : 1);
    await save(p, 'invite');
    const bota = await settled(await open('Bota', { path: '/?startapp=u_2' }));
    const card = (await person(bota)).locator('.hang');
    await expect(card.locator('.badge > .medal')).toHaveCount(1);
    await expect(card.getByRole('button', { name: tr('me.qr'), exact: true })).toHaveCount(0);
    await save(bota, 'other');
  });
});

test('Profile with the badge', async ({ open }) => {
  const p = await ali(open);
  await nav(p.page).getByRole('button', { name: tr('tab.profile'), exact: true }).click();
  await expect(p.page.getByRole('button', { name: tr('look.photo'), exact: true })).toBeVisible();
  await shot(p, 'profile');
});

// the cards under the badge: the two squares, the weeks in a row, games, the term; then the page's end
for (const [name, at] of [['profile-cards', 'duo'], ['profile-end', 'end']] as const) {
  test(`Profile, ${name}`, async ({ open }) => {
    const p = await ali(open);
    await nav(p.page).getByRole('button', { name: tr('tab.profile'), exact: true }).click();
    const friends = p.page.getByRole('button', { name: new RegExp(`^${tr('page.friends')}`) }).first();
    await expect(p.page.getByRole('button', { name: new RegExp(`^${tr('set.schedule')}`) })).toBeVisible();
    await shot(p, name, undefined, false, () => friends.evaluate((el: HTMLElement, at) => el.closest('.scroll')!.scrollTo(0, at === 'end' ? 1e6 : el.offsetTop - 180), at));
  });
}

// the streak board (the streak card's right half): the podium over the list, my place on its island; made-up people
// here, as qa.py's three have one run between them. Equals share a place; one name too long for its column. Then at
// 320 px, and the Friends tab
test('the streak board', async ({ open, page }) => {
  const p = await ali(open);
  const names = ['Madina K', 'Timur A', 'Aigerim Zh', 'Alexander-Konstantin B', 'Dias N', 'Zhanel S', 'Arman T', 'Kamila O', 'Yerlan M', 'Saule D'];
  const runs = [[14, 16, 1], [11, 11, 2], [9, 12, 3], [9, 9, 4], [7, 9, 5], [6, 6, 6], [6, 6, 6], [4, 8, 8], [3, 3, 9], [2, 5, 10]];
  await p.page.route((u) => u.pathname === '/api/streaks/board', (route) => route.fulfill({ json: {
    top: names.map((name, i) => ({ person: { id: 9000 + i, name, avatar: null }, now: runs[i][0], best: runs[i][1], place: runs[i][2] })),
    me: { place: 37 }, total: 112 } }));
  // Profile draws the card only for a lit flame of tier 1+: Ali's run lit at the first tier
  await p.page.route(/\/api\/users\/\d+$/, async (route) => {
    const r = await route.fetch(), card = await r.json();
    for (const a of card?.awards?.achievements ?? []) if (a.code === 'streak') Object.assign(a, { now: Math.max(a.now ?? 0, 3), level: Math.max(a.level ?? 0, 1) });
    await route.fulfill({ response: r, json: card });
  });
  await p.page.reload();
  await settled(p);
  await nav(p.page).getByRole('button', { name: tr('tab.profile'), exact: true }).click();
  await p.page.getByRole('button', { name: tr('streak.board'), exact: true }).click();
  const sheet = p.page.getByRole('dialog', { name: tr('streak.board') });
  await expect(sheet.getByText('Madina K')).toBeVisible();
  await shot(p, 'streak-board', sheet);
  await page.setViewportSize({ width: 320, height: 568 });
  await shot(p, 'streak-board-320', sheet);
  await page.setViewportSize({ width: 375, height: 812 });
  await sheet.getByRole('radio', { name: tr('page.friends'), exact: true }).click();
  await expect(sheet.getByText(tr('fr.isMe'))).toBeVisible();
  await shot(p, 'streak-friends', sheet);
});

// a guest (Ali's own answer with no student in it): the sign-in card, the gear in its corner
test('Profile, a guest', async ({ open }) => {
  const p = await ali(open);
  await p.page.route((u) => u.pathname === '/api/me', async (route) => {
    if (route.request().method() !== 'GET') return route.continue();
    const r = await route.fetch();
    await route.fulfill({ response: r, json: { ...(await r.json()), student: null } });
  });
  await p.page.reload();
  await settled(p);
  await nav(p.page).getByRole('button', { name: tr('tab.profile'), exact: true }).click();
  await expect(p.page.getByRole('heading', { level: 1, name: tr('guest.title'), exact: true })).toBeVisible();
  await shot(p, 'profile-guest');
});

// someone else's profile, by its link (what a tap on any name opens). Bota is a stranger to Ali: the one friend action,
// the awards card with the note on what a stranger can't see, the ⋯ beside the strap and its menu (report, block).
// Dana is his friend: the pair of pills, her clubs. Once more at 320 px: the pills and the six empty places must fit
async function person(p: Phone) {
  const sheet = p.page.getByRole('dialog', { name: tr('cap.person') });
  await expect(sheet.getByRole('heading', { name: tr('person.awards') })).toBeVisible(); // the cards under the badge are in
  // on a whole pixel: standing on a fraction, its words are at times drawn half a pixel off (ui/Sheet.svelte)
  await expect.poll(() => sheet.evaluate((el) => el.getBoundingClientRect().top % 1), { message: 'the sheet stands on a whole pixel' }).toBe(0);
  return sheet;
}
// A club's list has Ali's phone, school and year: "is this you?" on Profile (made-up number), then "not me"; at 320 px too
test('a list asks if this is me', async ({ open, page, qa }) => {
  qa.sql(`UPDATE students SET phone = NULL, school = NULL WHERE first_name = 'Ali';
    INSERT INTO import_batches (id, org_id, sheet, sha256, n_rows, created_at) SELECT 1, MIN(id), 'csv', x'00', 1, 0 FROM orgs WHERE kind = 'club';
    INSERT INTO pending_claims (batch_id, user_id, student_id, fields, created_at)
      SELECT 1, user_id, student_id, '{"phone":"+77000000012","school":"SITE"}', 0 FROM students WHERE first_name = 'Ali';`);
  const p = await ali(open);
  await nav(p.page).getByRole('button', { name: tr('tab.profile'), exact: true }).click();
  const card = p.page.locator('[data-claim]');
  await expect(card).toBeVisible();
  await shot(p, 'claim', card);
  await page.setViewportSize({ width: 320, height: 640 });
  await shot(p, 'claim-320', card, false, () => card.evaluate((e) => e.scrollIntoView({ block: 'center' })));
  await card.getByRole('button').last().click();
  await expect(card).toHaveCount(0);
  await expect.poll(() => p.api<{ claims: unknown[] }>('/api/me').then((m) => m.claims.length)).toBe(0);
});

test('a person, a stranger', async ({ open }) => {
  const p = await settled(await open('Ali', { path: '/?startapp=u_3' }));
  const sheet = await person(p);
  await expect(sheet.getByRole('button', { name: tr('person.addFriend'), exact: true })).toBeVisible();
  await shot(p, 'person', sheet);
  await sheet.getByRole('button', { name: tr('common.more'), exact: true }).click();
  const menu = p.page.getByRole('menu');
  await expect(menu.getByRole('menuitem', { name: tr('person.report'), exact: true })).toBeVisible();
  await expect(menu.getByRole('menuitem', { name: tr('person.block'), exact: true })).toBeVisible();
  await shot(p, 'person-menu');
});
test('a person, a friend', async ({ open }) => {
  const p = await settled(await open('Ali', { path: '/?startapp=u_1' }));
  const sheet = await person(p);
  await expect(sheet.getByRole('button', { name: tr('inv.toButton'), exact: true })).toBeVisible();
  await shot(p, 'person-friend', sheet);
});
// two pills share the row: Bota asked first, Ali answers
test('a person, their request to answer', async ({ open }) => {
  await (await open('Bota')).api('/api/friends/requests', { userId: 2 });
  const p = await settled(await open('Ali', { path: '/?startapp=u_3' }));
  const sheet = await person(p);
  await expect(sheet.getByRole('button', { name: tr('fr.acceptReq'), exact: true })).toBeVisible();
  await shot(p, 'person-incoming', sheet);
});
test('a person on the smallest phone', async ({ open, page }) => {
  await page.setViewportSize({ width: 320, height: 568 });
  const p = await settled(await open('Ali', { path: '/?startapp=u_3' }));
  await shot(p, 'person-320', await person(p));
});

// About me: the bio written in its one-line sheet (the counter under it), then its row beside the nick
test('About me, the bio', async ({ open }) => {
  const p = await ali(open);
  await nav(p.page).getByRole('button', { name: tr('tab.profile'), exact: true }).click();
  await p.page.getByRole('button', { name: tr('me.settings'), exact: true }).click();
  await p.page.getByRole('region', { name: tr('me.settings'), exact: true }).getByRole('button', { name: new RegExp(`^${tr('set.aboutMe')}`) }).click();
  const about = p.page.getByRole('region', { name: tr('set.aboutMe'), exact: true });
  await about.getByRole('button', { name: new RegExp(`^${tr('look.bio')}`) }).click();
  const ask = p.page.getByRole('dialog').filter({ has: p.page.getByRole('heading', { name: tr('look.bio'), exact: true }) });
  await ask.getByRole('textbox').fill('Second year, codes at night, plays chess on Fridays');
  await shot(p, 'bio-edit', ask);
  await ask.getByRole('button', { name: tr('common.save'), exact: true }).click();
  await expect(ask).toBeHidden();
  await expect(about).toContainText('codes at night');
  await shot(p, 'bio-row');
});

// About me, the birth date: typed in its sheet (the capsule still names About me), then its row
test('About me, the birth date', async ({ open }) => {
  const p = await ali(open);
  await nav(p.page).getByRole('button', { name: tr('tab.profile'), exact: true }).click();
  await p.page.getByRole('button', { name: tr('me.settings'), exact: true }).click();
  await p.page.getByRole('region', { name: tr('me.settings'), exact: true }).getByRole('button', { name: new RegExp(`^${tr('set.aboutMe')}`) }).click();
  const about = p.page.getByRole('region', { name: tr('set.aboutMe'), exact: true });
  await shot(p, 'about-me');
  await about.getByRole('button', { name: new RegExp(`^${tr('birthday.date')}`) }).click();
  const sheet = p.page.getByRole('dialog', { name: tr('birthday.date'), exact: true });
  await expect(sheet.getByRole('textbox')).toBeFocused();
  await shot(p, 'birthday-open');
  await sheet.getByRole('textbox').fill('14122008');
  await shot(p, 'birthday-filled');
  await sheet.getByRole('button', { name: tr('birthday.save'), exact: true }).click();
  await expect(sheet).toBeHidden();
  await about.getByRole('button', { name: new RegExp(`^${tr('birthday.date')}`) }).click();
  await shot(p, 'birthday-saved'); // a saved date: read first, "clear" under the save
});

test('Settings, About', async ({ open }) => {
  const p = await ali(open);
  await nav(p.page).getByRole('button', { name: tr('tab.profile'), exact: true }).click();
  // Settings > About: the app's card, the papers (they left Profile, Dec 10)
  await p.page.getByRole('button', { name: tr('me.settings'), exact: true }).click();
  await p.page.getByRole('region', { name: tr('me.settings'), exact: true }).getByRole('button', { name: new RegExp(`^${tr('set.about')}`) }).click();
  const about = p.page.getByRole('region', { name: tr('set.about'), exact: true });
  await expect(about.getByRole('button', { name: new RegExp(`^${tr('set.terms')}`) })).toBeVisible();
  await shot(p, 'settings-about');
});

test('the anthem', async ({ open }) => {
  const p = await ali(open);
  await (await mapItem(p.page, tr('anthem.title'))).click(); // the app's menu (ui/places.ts)
  const sheet = p.page.getByRole('dialog', { name: tr('anthem.title') });
  await expect(sheet).toBeVisible();
  // the words are on top where they stand, not under the light (it covered them whole once)
  expect(await sheet.getByRole('heading', { name: tr('anthem.title') }).evaluate((h) => { const r = h.getBoundingClientRect(); return h.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)); })).toBe(true);
  await shot(p, 'anthem', sheet); // the sheet alone: the page dimmed above it settles at its own pace
});

// the app's menu in both its homes (the four dots beside the tabs; the web bar's shelf), in each language: every name whole,
// the rows even (three and two; pairs), the anthem's tile the last and its sheet out of it and back. Looked at, never compared
for (const lang of ['ru', 'kk', 'en'] as const) for (const [home, platform, rows] of [['dots', 'ios', [3, 2]], ['shelf', 'tdesktop', [2, 2, 1]]] as const)
  test(`the app's menu, ${home}, ${lang}`, async ({ open, page }, info) => {
    await page.addInitScript((l) => localStorage.setItem('kb-lang', l), lang);
    const p = await settled(await open('Ali', { platform }));
    const root = page.locator(home === 'dots' ? '.panel[role=menu]' : 'header .grid'), tiles = root.locator('.tile');
    await page.locator(home === 'dots' ? '.menub' : 'header .more').click();
    await expect(tiles.last()).toBeVisible();
    await page.waitForTimeout(900); // the tiles have landed
    const at = await tiles.evaluateAll((all) => all.map((x) => ({ y: Math.round(x.getBoundingClientRect().top), cut: x.querySelector('.lb')!.scrollWidth > x.querySelector('.lb')!.clientWidth })));
    expect.soft(at.filter((x) => x.cut)).toEqual([]);
    expect.soft([...new Set(at.map((x) => x.y))].map((y) => at.filter((x) => x.y === y).length)).toEqual(rows);
    if (process.env.PW_WS) await page.screenshot({ path: `e2e/results/ux/menu-${home}-${lang}-${info.project.name}.png` });
    await tiles.last().click();
    await expect(page.getByRole('dialog').locator('.seek')).toBeVisible();
    await p.back.press();
    await expect(page.getByRole('dialog')).toHaveCount(0);
  });

// The looks still being chosen between (src/lib/variant.ts), for the owner to pick from: saved as review artifacts
// (e2e/results/ux: looked at, never compared, never committed). Go with the losing looks once he picks.
const looked = async (p: Phone, name: string, info: TestInfo) => {
  await p.look(name);
  expect.soft(await sticksOut(p.page), `${name}: past the screen's sides`).toEqual([]);
  if (process.env.PW_WS) await p.page.screenshot({ path: `e2e/results/ux/${name}-${info.project.name}.png` });
};
// the one filter (ui/Filter) in its three looks, on the Afisha's events and in the Clubs' directory: opened, one choice made
for (const v of ['sheet', 'menu', 'words'] as const) {
  test(`the filter, look ${v}`, async ({ open }, info) => {
    const p = await settled(await open('Ali', { path: `/?v=filter:${v}` }));
    const head = p.page.getByRole('heading', { name: tr('list.title'), exact: true });
    await head.evaluate((el) => el.scrollIntoView({ block: 'start', behavior: 'instant' }));
    await p.page.clock.fastForward(5000);
    await looked(p, `filter-${v}-afisha`, info);
    if (v !== 'words') await p.page.getByRole('button', { name: tr('list.f.label'), exact: true }).first().click();
    const free = p.page.getByRole(v === 'menu' ? 'menuitemradio' : 'button', { name: new RegExp(`^${tr('list.f.free')}`) }).last();
    if (v !== 'words') { await expect(free).toBeVisible(); await p.page.clock.fastForward(1000); await looked(p, `filter-${v}-open`, info); }
    await free.click();
    if (v === 'sheet') await p.back.press();
    await expect(p.page.locator('[aria-pressed="true"], .fb.on').first()).toBeVisible();
    await p.page.clock.fastForward(1000);
    await looked(p, `filter-${v}-picked`, info);
  });
}
// the event's one Check-in in its two looks (screens/club/CheckIn.svelte), a free event's from Studio: Guests by the QR
// (the roll call's code), by the scanner, then the team's two ways
for (const v of ['dock', 'top'] as const) {
  test(`Check-in, look ${v}`, async ({ open }, info) => {
    const p = await settled(await open('Dana', { path: `/?v=checkin:${v}` }));
    await nav(p.page).getByRole('button', { name: tr('page.clubs'), exact: true }).click();
    await p.page.getByRole('button', { name: /^Open Mic Club\b/ }).first().click();
    await expect(p.page.getByRole('region', { name: 'Open Mic Club' })).toBeVisible();
    await p.page.clock.fastForward(1000);
    await p.page.getByRole('region', { name: 'Open Mic Club' }).getByText('Board games night', { exact: true }).first().click();
    await expect(p.page.getByRole('dialog', { name: tr('mg.title') })).toBeVisible();
    await p.page.clock.fastForward(2000); // the sheet's spring runs on the page's clock: in place before its button is tapped
    await p.page.getByRole('button', { name: tr('mk.title'), exact: true }).filter({ visible: true }).last().click();
    const page = p.page.getByRole('region', { name: tr('mk.title'), exact: true });
    await expect(page.locator('button.plate:not(.wait)')).toBeVisible(); // the code is drawn
    await p.page.clock.fastForward(1000);
    await looked(p, `checkin-${v}-guests-qr`, info);
    for (const [radio, name] of [[tr('studio.scanner'), 'guests-scanner'], [tr('evr.team'), 'team-scanner'], ['QR', 'team-qr']] as const) {
      await page.getByRole('radio', { name: radio, exact: true }).click();
      if (name === 'team-qr') await expect(page.locator('button.plate:not(.wait)')).toBeVisible();
      else await expect(name === 'team-scanner' ? page.getByRole('button', { name: tr('scan.open') }) : page.locator('form.manual')).toBeVisible(); // no camera here
      await p.page.clock.fastForward(1000);
      await looked(p, `checkin-${v}-${name}`, info);
    }
  });
}
// the assistant out of what was tapped and back into it (ui/drop.ts), from its button and from a card's "Ask AI" row:
// stopped at moments of the opening and of Back, then Back mid-opening, then the quiet fade under power saving
for (const from of ['button', 'card'] as const) {
  test(`the assistant opens out of the ${from} and closes back into it`, async ({ open }, info) => {
    const p = await settled(await open('Ali'));
    await p.page.emulateMedia({ reducedMotion: 'no-preference' });
    if (from === 'card') await p.page.getByRole('button', { name: 'Board games night', exact: true }).first().click();
    const door = (from === 'card' ? p.page.getByRole('dialog', { name: tr('cap.event') }) : p.page).getByRole('button', { name: tr('as.askAi'), exact: true });
    await door.scrollIntoViewIfNeeded();
    const sheet = p.page.getByRole('dialog', { name: tr('as.title'), exact: true }), drop = p.page.locator('.kri-drop');
    const stills = async (name: string, at: number[]) => {
      for (const ms of at) {
        await p.page.evaluate((t) => { for (const a of document.getAnimations()) {
          const el = (a.effect as KeyframeEffect).target;
          if (a instanceof CSSAnimation || !el?.closest('.kri-drop, .kri-wake, .ground, [role=dialog]')) continue;
          a.pause(); a.currentTime = t;
        } }, ms);
        if (process.env.PW_WS) await p.page.screenshot({ path: `e2e/results/ux/kri-${from}-${name}-${ms}-${info.project.name}.png` });
      }
      await p.page.evaluate(() => { for (const a of document.getAnimations()) try { a.finish(); } catch { /* an endless one */ } });
    };
    const gone = async () => {
      await expect(sheet).toHaveCount(0);
      await expect(p.page.locator('.kri-drop, .kri-wake, .kri-ring, .ground')).toHaveCount(0);
      await expect(door).toBeVisible();
    };
    await door.click();
    await expect(drop).toBeAttached();
    await stills('open', [60, 130, 240]);
    await expect(sheet).toBeVisible();
    await expect(drop).toHaveCount(0); // at rest the screen has its own ground back
    await p.page.keyboard.press('Escape');
    await stills('back', [80, 180, 260]);
    await gone();
    // Back mid-opening
    await door.click();
    await drop.waitFor({ state: 'attached' });
    await p.page.keyboard.press('Escape');
    await gone();
    // power saving: no drop, a fade in and out
    await p.page.evaluate(() => {
      document.documentElement.classList.add('lowfx');
      new MutationObserver(() => { if (document.querySelector('.kri-drop')) document.documentElement.dataset.dropped = '1'; }).observe(document.body, { childList: true, subtree: true });
    });
    await door.click();
    await expect(sheet).toBeVisible();
    await p.page.keyboard.press('Escape');
    await gone();
    await expect(p.page.locator('html')).not.toHaveAttribute('data-dropped');
  });
}

test('the assistant\'s welcome', async ({ open }) => {
  const p = await ali(open);
  await p.page.getByRole('button', { name: tr('as.askAi'), exact: true }).click();
  await expect(p.page.getByRole('dialog', { name: tr('as.title') })).toBeVisible();
  await shot(p, 'assistant');
  await p.page.setViewportSize({ width: 320, height: 568 });
  await shot(p, 'assistant-320');
});

// the map as it opens (the floors, the small search in the middle), its search open (a room typed, "Find the exit"
// beside "Find"), then its menu: three preview choices and two independent switches (this server has no timetable rooms)
test('the campus map', async ({ open }) => {
  const p = await ali(open);
  await p.page.route('**/api/map/rooms', (r) => r.fulfill({ json: { updated: '', rooms: {} } }));
  await (await mapItem(p.page, tr('map.open'))).click(); // the map opens from the Afisha's "More"
  await expect(p.page.getByRole('group', { name: tr('map.floors') })).toBeVisible();
  await expect(p.page.locator('.first .q')).toHaveCount(0); // MapLibre has drawn its own floor over the stand-in
  await shot(p, 'map');
  await p.page.getByRole('button', { name: tr('map.find') }).click();
  for (const k of '305') await p.page.locator('.pad').getByRole('button', { name: k, exact: true }).click();
  const pad = p.page.getByRole('dialog', { name: tr('pad.findTitle') });
  await expect(pad.getByRole('button', { name: tr('route.out'), exact: true })).toBeVisible();
  await shot(p, 'map-search');
  await pad.getByRole('button', { name: tr('common.close'), exact: true }).click();
  await p.page.locator('.side + .more').getByRole('button', { name: tr('common.more'), exact: true }).click();
  await expect(p.page.getByRole('menuitemcheckbox', { name: tr('map.freeNow'), exact: true })).toBeVisible();
  await shot(p, 'map-menu');
});

// the map's menu in the web app's bar (the Home Screen app's, and Telegram's on a computer): the right pill opens the
// same glass shelf as the app menu over the Afisha, with three map previews and separate switches.
// Then Uni-Q's plan picked: its row checked, the plan inverted in the dark look, Uni-Q's credit under it
test('the campus map: its menu in the web app\'s shelf', async ({ open }) => {
  const p = await settled(await open('Ali', { platform: 'tdesktop' }));
  await p.page.route('**/api/map/rooms', (r) => r.fulfill({ json: { updated: '', rooms: {} } }));
  const bar = p.page.locator('header').filter({ has: p.page.locator('.glass-pill') });
  await bar.getByRole('button', { name: tr('web.menu'), exact: true }).click();
  await shot(p, 'web-menu');
  await bar.getByRole('menuitem', { name: tr('map.open'), exact: true }).click();
  await expect(p.page.getByRole('group', { name: tr('map.floors') })).toBeVisible();
  await bar.getByRole('button', { name: tr('common.more'), exact: true }).click();
  await expect(bar.getByRole('group', { name: tr('map.versionsTitle'), exact: true })).toBeVisible();
  await expect(bar.getByRole('menuitemcheckbox', { name: tr('map.darkMap'), exact: true })).toBeVisible();
  await shot(p, 'map-web-menu');
  await bar.getByRole('menuitemradio', { name: tr('map.ver.main'), exact: true }).click();
  await expect(p.page.getByText(tr('map.noteMain'), { exact: true })).toBeVisible();
  await shot(p, 'map-web-uniq');
  await bar.getByRole('button', { name: tr('common.more'), exact: true }).click();
  await expect(bar.getByRole('menuitemradio', { name: tr('map.ver.main'), exact: true })).toHaveAttribute('aria-checked', 'true');
  await shot(p, 'map-web-uniq-menu');
});

/** a double tap on the plan's north-east wing: 2.5 times closer, the numbers that had no room yet come in */
async function closer(p: Phone) {
  const { width, height } = p.page.viewportSize()!;
  for (let i = 0; i < 2; i++) await p.page.mouse.click(width * 0.86, height * 0.37);
}

// a big phone (430 px): room numbers one quiet size, each inside its room, the staff zone under its name; floor 2
// (the hall), then closer
test('the campus map at 430 px', async ({ open, page }) => {
  await page.setViewportSize({ width: 430, height: 932 });
  const p = await ali(open);
  p.allow(/\/api\/map\/rooms 404$/);
  p.allow(/status of 404 \(Not Found\)$/);
  await (await mapItem(p.page, tr('map.open'))).click();
  const floors = p.page.getByRole('group', { name: tr('map.floors') });
  await expect(floors).toBeVisible();
  await expect(p.page.locator('.first .q')).toHaveCount(0);
  await shot(p, 'map-430');
  await floors.locator('button').nth(2).click(); // basement, 1, 2
  await shot(p, 'map-430-f2');
  await closer(p);
  await shot(p, 'map-430-f2-zoom');
});

// a way over several floors, the basement the last: every step stays on our map (it handed over to another one there)
test('the campus map: a way down to the basement', async ({ open }) => {
  const p = await ali(open), { page } = p;
  p.allow(/\/api\/map\/rooms 404$/);
  p.allow(/status of 404 \(Not Found\)$/);
  // (level 6, a floor's whole sheet in one small picture, is fetched ahead for all three maps)
  const others: string[] = [], floors = new Set<string>();
  page.on('request', (r) => {
    const m = /\/map\/([^/]+)\/f(\d)\//.exec(r.url());
    if (m && !r.url().includes(`/f${m[2]}/6/`)) (/^k8d?$/.test(m[1]) ? floors.add(m[2]) : others.push(r.url()));
  });
  const type = async (room: string) => { for (const d of room) await page.locator('.pad').getByRole('button', { name: d, exact: true }).click(); };
  await (await mapItem(page, tr('map.open'))).click();
  await page.getByRole('button', { name: tr('map.find') }).click();
  await type('47');
  await page.getByRole('button', { name: tr('pad.find'), exact: true }).click();
  await expect(page.getByRole('img', { name: tr('map.basement'), exact: true })).toBeVisible();
  await page.getByRole('button', { name: tr('map.routeHere') }).click();
  await type('305');
  await page.getByRole('button', { name: tr('pad.showWays'), exact: true }).click();
  await page.locator('button.row.best').click();
  await expect(page.getByRole('img', { name: tr('map.title').replace('{n}', '3'), exact: true })).toBeVisible();
  await shot(p, 'map-way'); // the first step: the steps' bars, "Next"
  const next = page.getByRole('button', { name: tr('route.next'), exact: true });
  while (await next.isVisible()) await next.click();
  await expect(page.getByRole('img', { name: tr('map.basement'), exact: true })).toBeVisible();
  await shot(p, 'map-way-f0');
  expect(others).toEqual([]);
  expect(floors).toContain('0');
  await page.setViewportSize({ width: 320, height: 568 });
  await shot(p, 'map-way-f0-320');
});

// a way of one step (two rooms on one floor): the step card with no count of steps and no bars, then at 320 px
test('the campus map: a way on one floor', async ({ open }) => {
  const p = await ali(open), { page } = p;
  p.allow(/\/api\/map\/rooms 404$/);
  p.allow(/status of 404 \(Not Found\)$/);
  const type = async (room: string) => { for (const d of room) await page.locator('.pad').getByRole('button', { name: d, exact: true }).click(); };
  await (await mapItem(page, tr('map.open'))).click();
  await page.getByRole('button', { name: tr('map.find') }).click();
  await type('111');
  await page.getByRole('button', { name: tr('pad.find'), exact: true }).click();
  await page.getByRole('button', { name: tr('map.routeHere') }).click();
  await type('117');
  await page.getByRole('button', { name: tr('pad.showWays'), exact: true }).click();
  await page.locator('button.row.best').click();
  await expect(page.getByRole('button', { name: tr('pad.arrived'), exact: true })).toBeVisible();
  await shot(p, 'map-way-one');
  await page.setViewportSize({ width: 320, height: 568 });
  await shot(p, 'map-way-one-320');
});

// a way asked for while Uni-Q's plan is shown: ours comes back by itself with the way on it, and until the way is over the
// two old maps wait in the menu with the reason. At 390x844, saved as a review artifact (e2e/results/ux: looked at,
// never compared, never committed)
test.describe('the campus map: a way is drawn on ours only', () => {
  test.use({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
  test('asked for on Uni-Q\'s plan', async ({ open }, info) => {
    const p = await ali(open), { page } = p;
    await page.route('**/api/map/rooms', (r) => r.fulfill({ json: { updated: '', rooms: {} } }));
    const type = async (room: string) => { for (const d of room) await page.locator('.pad').getByRole('button', { name: d, exact: true }).click(); };
    await (await mapItem(page, tr('map.open'))).click();
    const more = page.locator('.side + .more').getByRole('button', { name: tr('common.more'), exact: true });
    const version = (v: 'kbtu' | 'main' | 'old') => page.getByRole('menuitemradio', { name: tr(`map.ver.${v}`), exact: true });
    await more.click();
    await version('main').click();
    await expect(page.locator('.panel.paper')).toBeVisible();
    // a room is still found on it
    await page.getByRole('button', { name: tr('map.find') }).click();
    await type('251');
    await page.getByRole('button', { name: tr('pad.find'), exact: true }).click();
    await expect(page.locator('.panel.paper')).toBeVisible();
    await page.getByRole('button', { name: tr('map.routeHere') }).click();
    await expect(page.locator('.panel:not(.paper)')).toBeVisible();
    await type('305');
    await page.getByRole('button', { name: tr('pad.showWays'), exact: true }).click();
    await page.locator('button.row.best').click();
    await expect(page.locator('.was ~ .plan svg.way path.now')).toBeVisible();
    await more.click();
    await expect(version('kbtu')).toHaveAttribute('aria-checked', 'true');
    for (const v of ['main', 'old'] as const) {
      await expect(version(v)).toBeDisabled();
      await expect(version(v)).toHaveAccessibleDescription(tr('map.versionRoute'));
    }
    if (process.env.PW_WS) await page.screenshot({ path: `e2e/results/ux/map-way-menu-${info.project.name}.png`, animations: 'disabled' });
  });
});

// Telegram fullscreen on an iPhone: the floors in Telegram's own row, then a place found (its card, one name on the plan)
test('the campus map, Telegram fullscreen', async ({ open, page }) => {
  const p = await ali(open);
  p.allow(/\/api\/map\/rooms 404$/);
  p.allow(/status of 404 \(Not Found\)$/);
  await p.page.evaluate(() => {
    document.documentElement.style.setProperty('--tg-safe-area-inset-top', '59px');
    document.documentElement.style.setProperty('--tg-content-safe-area-inset-top', '46px');
  });
  await (await mapItem(p.page, tr('map.open'))).click();
  await expect(p.page.getByRole('group', { name: tr('map.floors') })).toBeVisible();
  await shot(p, 'map-fullscreen');
  await p.page.getByRole('button', { name: tr('map.find') }).click();
  await p.page.getByRole('radio', { name: tr('pad.entranceOrPlace') }).click();
  await p.page.locator('.tiles .tile').first().click();
  await p.page.getByRole('button', { name: tr('pad.find'), exact: true }).click();
  await expect(p.page.getByRole('button', { name: tr('map.other') })).toBeVisible();
  await shot(p, 'map-found');
  await page.setViewportSize({ width: 320, height: 568 });
  await shot(p, 'map-found-320');
});

// a room found on our map: its whole floor lit and its number bright in it, no ring; the library is three halls, all
// lit. The three looks the owner picks from (?found=): glow is the default
for (const look of ['glow', 'spot', 'ink']) test(`the campus map, a found room's floor lit: ${look}`, async ({ open }) => {
  const p = await ali(open);
  p.allow(/\/api\/map\/rooms 404$/);
  p.allow(/status of 404 \(Not Found\)$/);
  if (look !== 'glow') await p.page.evaluate((v) => history.replaceState(history.state, '', `${location.pathname}?found=${v}${location.hash}`), look);
  await (await mapItem(p.page, tr('map.open'))).click();
  await expect(p.page.getByRole('group', { name: tr('map.floors') })).toBeVisible();
  await p.page.getByRole('button', { name: tr('map.find') }).click();
  for (const k of '251') await p.page.locator('.pad').getByRole('button', { name: k, exact: true }).click();
  await p.page.getByRole('button', { name: tr('pad.find'), exact: true }).click();
  await expect(p.page.getByRole('button', { name: tr('map.other') })).toBeVisible();
  await shot(p, `map-room-${look}`);
  await p.page.getByRole('button', { name: tr('map.other') }).click();
  await p.page.getByRole('radio', { name: tr('pad.entranceOrPlace') }).click();
  await p.page.locator('.tiles .tile', { hasText: RU_SPOTS['route.spot.library'] }).first().click();
  await p.page.getByRole('button', { name: tr('pad.find'), exact: true }).click();
  await expect(p.page.getByRole('button', { name: tr('map.other') })).toBeVisible();
  await shot(p, `map-library-${look}`);
});

test('a club\'s Studio', async ({ open }) => {
  const p = await settled(await open('Dana')); // Dana runs the Open Mic Club
  await nav(p.page).getByRole('button', { name: tr('page.clubs'), exact: true }).click();
  await p.page.getByRole('button', { name: /^Open Mic Club\b/ }).first().click();
  await expect(p.page.getByRole('region', { name: 'Open Mic Club' })).toBeVisible();
  await shot(p, 'studio');
});

// the organisations' circles lead Today (qa.py's seed has no club news, so no circles): seven clubs each with a post
for (const w of [375, 320]) test(`Afisha, the clubs' circles at the top (${w})`, async ({ open, page, qa }, info) => {
  qa.sql(`INSERT INTO posts (org_id, author_id, title, body, created_at)
    SELECT id, 1, 'Club news', 'Rehearsal moves to the Atrium this week, bring friends.', ${info.project.metadata.now as number} - id * 3600 FROM orgs WHERE kind = 'club' AND official = 1 ORDER BY id LIMIT 7;
    INSERT OR IGNORE INTO subscriptions (user_id, org_id, created_at) SELECT 2, org_id, ${info.project.metadata.now as number} FROM posts;`); // Ali's circles: clubs he follows
  if (w === 320) await page.setViewportSize({ width: 320, height: 568 });
  await shot(await ali(open), `afisha-circles-${w}`);
});

test('Afisha on the smallest phone', async ({ open, page }) => {
  await page.setViewportSize({ width: 320, height: 568 }); // the one 320 px picture: what fits at 375 may not here
  await shot(await ali(open), 'afisha-320');
});

// Spy (screens/games/Spy.svelte): each state from a made-up room the test answers the API with. A real room's code,
// roles and place differ every run; its clock here is the page's own, stopped ten minutes in, so each picture has the
// same seconds left. The whole round against the real server: spy.spec.ts.
const SPY_PEOPLE = ['Ali N', 'Dana S', 'Bota A', 'Timur K', 'Aigerim B'].map((name, i) => ({ id: i + 1, name, avatar: null, founder: false }));
const SPY_PAUSE = 1795582800 + 600; // playwright.config.ts SNAP_AT, ten minutes on
type SpyRoom = { phase: string; span?: number } & Record<string, unknown>;

async function spy(p: Phone, room?: SpyRoom) {
  const { page } = p;
  if (room) await page.route('**/api/rooms**', async (route) => {
    if (route.request().method() === 'GET') return route.fulfill({ status: 204 }); // the poll: nothing moved
    const { span, ...r } = room;
    await route.fulfill({ json: { id: 7, game: 'spy', code: '0427', v: 3, me: 1, host: 1, live: false, players: SPY_PEOPLE, minutes: 5,
      now: await page.evaluate(() => Date.now() / 1000), deadline: span ? SPY_PAUSE + span - 0.5 : null, ...r } });
  });
  await (await mapItem(page, tr('games.title'))).click(); // the app's menu (ui/places.ts)
  await page.locator('[data-game=spy]').click(); // the Games picker
  const sheet = page.getByRole('dialog').filter({ has: page.locator('.home, .phase') });
  await expect(sheet.locator('.home')).toBeVisible();
  if (room) {
    await sheet.locator('.home .btn.k-primary').click();
    await expect(sheet.locator('.phase')).toBeVisible();
    await page.clock.pauseAt(SPY_PAUSE * 1000);
  }
  return sheet;
}

test('Games, the picker', async ({ open }) => {
  const p = await ali(open), { page } = p;
  const games = await mapItem(page, tr('games.title')); // the app's menu (ui/places.ts): KRI held
  await expect(games).toBeVisible();
  await shot(p, 'places-menu');
  await games.click();
  await expect(page.locator('[data-game=chess]')).toBeVisible();
  await expect.poll(() => page.evaluate(() => [...document.querySelectorAll<HTMLImageElement>('[data-game] img')].every((i) => i.complete && i.naturalWidth > 0))).toBe(true); // the covers' pictures
  // the sheet alone: the page behind it settles at a scroll a few px apart from run to run
  await shot(p, 'games', page.getByRole('dialog').filter({ has: page.locator('[data-game=chess]') }));
});

// Alias: its setup and a team's turn about to start (the words are drawn at random: no picture of one)
test('Alias, the setup and the first team', async ({ open }) => {
  const p = await ali(open), { page } = p;
  await (await mapItem(page, tr('games.title'))).click(); // the app's menu (ui/places.ts)
  await page.locator('[data-game=alias]').click();
  const sheet = page.getByRole('dialog').filter({ has: page.locator('.home, .phase') });
  await expect(sheet.locator('.home')).toBeVisible();
  await shot(p, 'alias-home');
  await sheet.locator('.foot .island .btn').click();
  await expect(sheet.locator('.who')).toBeVisible();
  await shot(p, 'alias-ready');
  await sheet.locator('.foot .island .btn').click();
  await sheet.locator('.foot .island .btn').click(); // one word guessed
  await expect(sheet.locator('.word')).toBeVisible();
  await page.clock.fastForward(61_000); // the minute runs out: the second team's turn, the first one's point kept
  await expect(sheet.locator('.rows li').first().locator('b')).toHaveText('1');
});

// Mafia: its setup and a player's sealed plate; then the phone goes round and the host marks a player out (the
// roles are dealt at random: no picture of the host's table)
test('Mafia, the setup, the plate and the host', async ({ open }) => {
  const p = await ali(open), { page } = p;
  await (await mapItem(page, tr('games.title'))).click(); // the app's menu (ui/places.ts)
  await page.locator('[data-game=mafia]').click();
  const sheet = page.getByRole('dialog').filter({ has: page.locator('.home, .phase') });
  const main = sheet.locator('.foot .island .btn');
  await expect(sheet.locator('.home')).toBeVisible();
  await shot(p, 'mafia-home');
  await main.click();
  await expect(main).toBeDisabled(); // nobody passes the phone on unseen
  await shot(p, 'mafia-plate');
  for (let i = 0; i < 6; i++) {
    await sheet.locator('.plate').press('Enter');
    await main.click();
  }
  await main.click(); // the gate: the host opens the roles
  await expect(sheet.locator('.rows li')).toHaveCount(6);
  await sheet.locator('.rows button').first().click();
  await expect(sheet.locator('.rows button').first()).toHaveAttribute('aria-pressed', 'true');
});

test('Spy, no room yet', async ({ open }) => {
  const p = await ali(open);
  await spy(p);
  await shot(p, 'spy-home');
});

test('Spy, the host\'s lobby', async ({ open }) => {
  const p = await ali(open);
  const sheet = await spy(p, { phase: 'lobby', players: SPY_PEOPLE.slice(0, 3) });
  await expect(sheet.locator('.plate .qm')).toBeVisible();
  await shot(p, 'spy-lobby', undefined, true);
});

test('Spy, the sealed role and the role held open', async ({ open }) => {
  const p = await ali(open);
  const sheet = await spy(p, { phase: 'play', span: 272, role: 'local', location: 'library', first: 3, calls: [3] });
  await shot(p, 'spy-envelope', undefined, true);
  const box = (await sheet.locator('.env').boundingBox())!;
  await p.page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await p.page.mouse.down();
  await expect(sheet.locator('.env .big')).toBeVisible();
  await shot(p, 'spy-role', undefined, true);
  await p.page.mouse.up();
  await expect(sheet.locator('.env .big')).toHaveCount(0); // let go: the role is out of the page
});

test('Spy, the vote', async ({ open }) => {
  const p = await ali(open);
  await spy(p, { phase: 'vote', span: 41, role: 'local', location: 'library', voted: [2, 4], myVote: 3 });
  await shot(p, 'spy-vote', undefined, true);
});

test('Spy, the caught spy names the place', async ({ open }) => {
  const p = await ali(open);
  await spy(p, { phase: 'guess', span: 22, role: 'spy', accused: 1 });
  await shot(p, 'spy-guess', undefined, true);
});

test('Spy, the reveal', async ({ open }) => {
  const p = await ali(open);
  await spy(p, { phase: 'reveal', role: 'local', location: 'library',
    result: { spy: 3, accused: 3, guess: 'coworking', winner: 'locals', why: 'wrong_guess', votes: [{ from: 1, to: 3 }, { from: 2, to: 3 }, { from: 3, to: 4 }, { from: 4, to: 3 }, { from: 5, to: 2 }] } });
  await shot(p, 'spy-reveal', undefined, true);
});


// The New Year pen pal's sheet in its four states (server off by default: /api/me is told it's on, /api/penpal is
// answered here), at 375 in both themes, saved beside the baselines (e2e/snapshots/penpal: looked at by the owner
// before ENABLE_PENPAL goes on, never compared, never committed). The masks only: no person anywhere on it.
const PENPAL = {
  rules: { consent: false, joinsLeft: 2, open: true },
  waiting: { consent: true, joinsLeft: 1, open: true, waiting: 1795618800 },
  chat: { consent: true, joinsLeft: 1, open: true, pair: { me: 0, other: 7, at: 1795600000, ended: null, msgs: [
    { id: 1, mine: false, text: 'Hi! How is the exam session going?', at: 1795600100 },
    { id: 2, mine: true, text: 'Hi 🙂 Almost done, only calculus left. Which year are you in?', at: 1795600200 },
    { id: 3, mine: false, text: 'A secret 😄 I had calculus too, ask if you need tips', at: 1795600300 },
    { id: 4, mine: true, text: 'Send me your ••• , easier there', at: 1795600400 }] } },
  left: { consent: true, joinsLeft: 2, open: true, pair: { me: 0, other: 7, at: 1795600000, ended: 'left', msgs: [] } },
};
for (const [name, state] of Object.entries(PENPAL)) test(`the pen pal: ${name}`, async ({ open, page }, info) => {
  await page.route((u) => u.pathname === '/api/me', async (route) => {
    if (route.request().method() !== 'GET') return route.continue();
    const r = await route.fetch(), me = await r.json();
    await route.fulfill({ response: r, json: { ...me, off: (me.off ?? []).filter((a: string) => a !== 'penpal') } });
  });
  await page.route((u) => u.pathname === '/api/penpal', (route) => route.fulfill({ json: state }));
  const p = await ali(open);
  await nav(page).getByRole('button', { name: tr('tab.profile'), exact: true }).click();
  await page.getByRole('button', { name: tr('pp.row'), exact: true }).click();
  const sheet = page.getByRole('dialog').last();
  await expect(sheet.getByText(name === 'rules' ? tr('pp.rules1') : name === 'waiting' ? tr('pp.waitT') : name === 'chat' ? 'calculus too' : tr('pp.left'), { exact: false }).first()).toBeVisible();
  await page.clock.fastForward(5000);
  await p.look(`penpal-${name}`);
  expect.soft(await sticksOut(page), `penpal-${name}: past the screen's sides`).toEqual([]);
  if (process.env.PW_WS) await page.screenshot({ path: `e2e/snapshots/penpal/penpal-${name}-${info.project.name}.png`, animations: 'disabled' });
});

// The glass over a bright photo: the capsule and the tab bar each over the poster's paper, a colour and black letters,
// so the glass shows what it does to what is behind, and its words must hold on near-white. The photo is laid over the
// Afisha's page, under the bars.
test('the glass bars over a bright photo', async ({ open }) => {
  const p = await ali(open);
  await p.page.evaluate(() => {
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 375 812"><rect width="375" height="812" fill="#fbfaf5"/><circle cx="130" cy="40" r="74" fill="#ffe45c"/>
      <rect x="-40" y="120" width="460" height="34" fill="#e5322d" transform="rotate(-14 187 137)"/><circle cx="300" cy="420" r="120" fill="#2f6bff"/>
      <text x="14" y="640" font-family="sans-serif" font-weight="800" font-size="110" fill="#111">GAMES</text>
      <rect x="-40" y="742" width="460" height="30" fill="#e5322d" transform="rotate(-6 187 757)"/><circle cx="300" cy="790" r="46" fill="#ffe45c"/>
      <text x="14" y="800" font-family="sans-serif" font-weight="800" font-size="76" fill="#111">NIGHT</text></svg>`;
    const im = Object.assign(new Image(), { src: `data:image/svg+xml,${encodeURIComponent(svg)}`, alt: '' });
    im.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;object-fit:cover;z-index:1';
    document.querySelector('.tab.on')!.append(im);
  });
  await shot(p, 'glass-photo');
});
