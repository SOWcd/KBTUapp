// GPA Quest's Back and menu (screens/afisha/GpaQuest.svelte): the game in its frame says {type:'gpaquest-back', can} and
// {type:'gpaquest-menu', items}; our Back posts {type:'kbtu-back'} while it can, a tile of the game's posts {type:'kbtu-menu', id}.
// The game is a stub that keeps a stack of screens and every message it gets; never the real one.
import type { Page } from '@playwright/test';
import { test, expect, type Phone } from './fixtures';
import ru from '../src/lib/i18n/ru';

const GAME = /^https:\/\/gpaquest\.web\.app\//;
// `answer`: 'yes' steps back; 'ask' asks "really leave?" first (the same can again), 'count' answers and stays (a duel's
// countdown), 'never' says nothing back (a stuck game). `quiet`: it never says a word at all (a game that knows nothing).
const stubOf = (o: { answer?: 'yes' | 'ask' | 'count' | 'never'; quiet?: boolean; screens?: string[]; menu?: unknown } = {}) => `<!doctype html><title>stub</title>
<p id="stub"></p><script>
window.got = []; window.screens = ${JSON.stringify(o.screens ?? ['home'])}; let asked = false;
const show = () => { document.getElementById('stub').textContent = screens.at(-1); };
window.say = () => parent.postMessage({ type: 'gpaquest-back', can: screens.length > 1 }, '*');
window.go = (s) => { screens.push(s); show(); say(); };
window.menu = (items) => parent.postMessage({ type: 'gpaquest-menu', items }, '*');
addEventListener('message', (e) => {
  window.got.push(e.data);
  if (e.data?.type !== 'kbtu-back') return;
  const a = ${JSON.stringify(o.answer ?? 'yes')};
  if (a === 'never') return;
  if (a === 'ask' && !asked) { asked = true; return say(); }
  if (a !== 'count') { asked = false; if (screens.length > 1) screens.pop(); show(); }
  say();
});
show();
${o.quiet ? '' : 'say();'}
${o.menu ? `menu(${JSON.stringify(o.menu)});` : ''}
</script>`;

const frame = (page: Page) => page.locator('iframe[title="GPA Quest"]');
const game = (page: Page) => page.frameLocator('iframe[title="GPA Quest"]').locator('#stub');
const inGame = <T>(page: Page, fn: string) => game(page).evaluate((_, f) => (0, eval)(f), fn) as Promise<T>;
const backs = (page: Page) => inGame<{ type: string }[]>(page, 'window.got').then((g) => g.filter((m) => m.type === 'kbtu-back').length);

async function opened(open: (who: 'Ali', o?: { platform?: 'tdesktop'; beforeOpen?: (p: Page) => Promise<void> }) => Promise<Phone>, page: Page, bodies: string[], platform?: 'tdesktop') {
  let n = 0; // each load of the frame takes the next body, the last one again after them
  const p = await open('Ali', { platform, beforeOpen: (pg) => pg.route(GAME, (r) => r.fulfill({ contentType: 'text/html', body: bodies[Math.min(n++, bodies.length - 1)] })) });
  page = p.page; // a second open() is a second person: their own page
  await page.bringToFront();
  await page.getByRole('button', { name: ru['gq.name'], exact: true }).first().click();
  await expect(game(page)).toBeVisible();
  await page.waitForTimeout(600); // the pane's push in over
  return p;
}

test.describe('Back inside the game', () => {
  test.use({ qaArgs: ['--gpaquest'] });

  test("steps back through the game's screens, then closes from its first one", async ({ open, page }) => {
    const p = await opened(open, page, [stubOf()]);
    await inGame(page, "go('rating'); go('stats')");
    await p.back.press();
    await expect(game(page)).toHaveText('rating');
    await p.back.press();
    await expect(game(page)).toHaveText('home');
    expect(await backs(page)).toBe(2);
    await expect.poll(() => p.back.shown(), { message: "Telegram's Back stays while the game is open" }).toBe(true);
    await p.back.press();
    await expect(frame(page)).toHaveCount(0);
  });

  test('"really leave?": the first Back only asks, the same can is an answer, the second steps back; a countdown keeps it open', async ({ open, page }) => {
    const p = await opened(open, page, [stubOf({ answer: 'ask', screens: ['home', 'question'] })]);
    await p.back.press();
    await page.waitForTimeout(1300); // past the second: it answered, so this is no stuck game
    await expect(game(page)).toHaveText('question');
    await p.back.press();
    await expect(game(page)).toHaveText('home');
    await expect(frame(page)).toHaveCount(1);
    await p.back.press();
    await expect(frame(page)).toHaveCount(0);

    const q = await opened(open, page, [stubOf({ answer: 'count', screens: ['home', 'duel'] })]);
    for (let i = 0; i < 3; i++) { await q.back.press(); await q.page.waitForTimeout(1100); }
    await expect(frame(q.page), 'a countdown answers every Back: the game stays').toHaveCount(1);
    expect(await backs(q.page)).toBe(3);
  });

  test('a game that says nothing: Back closes at once', async ({ open, page }) => {
    const p = await opened(open, page, [stubOf({ quiet: true, screens: ['home', 'deep'] })]);
    await p.back.press();
    await expect(frame(page)).toHaveCount(0);
  });

  test('a game that said it can but never answers: the next Back after a second closes', async ({ open, page }) => {
    const p = await opened(open, page, [stubOf({ answer: 'never', screens: ['home', 'deep'] })]);
    await p.back.press();
    await page.waitForTimeout(300);
    await expect(frame(page)).toHaveCount(1);
    await page.waitForTimeout(900);
    await p.back.press();
    await expect(frame(page)).toHaveCount(0);
  });

  test('a word from the app itself, a nested frame or another site counts for nothing', async ({ open, page }) => {
    const NESTED = `<!doctype html><p>nested</p><script>top.postMessage({ type: 'gpaquest-back', can: true }, '*');</script>`;
    await page.route('https://gpaquest.web.app/nested', (r) => r.fulfill({ contentType: 'text/html', body: NESTED }));
    const p = await opened(open, page, [stubOf({ quiet: true })]);
    const nested = page.waitForRequest('https://gpaquest.web.app/nested');
    await inGame(page, "document.body.append(Object.assign(document.createElement('iframe'), { src: 'https://gpaquest.web.app/nested' }))");
    await nested;
    await page.evaluate(() => window.postMessage({ type: 'gpaquest-back', can: true }, '*'));
    await page.waitForTimeout(400);
    await p.back.press();
    await expect(frame(page), 'none of them made Back stay').toHaveCount(0);

    // another site in the frame: its word is not the game's
    const q = await opened(open, page, [stubOf({ quiet: true })]);
    await q.page.route(/^https:\/\/elsewhere\.test\//, (r) => r.fulfill({ contentType: 'text/html', body: NESTED.replace('nested', 'other') }));
    const away = q.page.waitForRequest(/^https:\/\/elsewhere\.test\//);
    await inGame(q.page, "location.href = 'https://elsewhere.test/'");
    await away;
    await q.page.waitForTimeout(600);
    await q.back.press();
    await expect(frame(q.page)).toHaveCount(0);

  });

  test("our Back pill steps back too; a sheet over the game closes first", async ({ open, page }) => {
    await opened(open, page, [stubOf({ screens: ['home', 'deep'] })], 'tdesktop');
    const pill = page.locator('header .glass-pill').getByRole('button', { name: ru['web.back'], exact: true });
    // News from our menu, over the game: Back closes it, the game keeps its screen
    await page.locator('header').getByRole('button', { name: ru['web.menu'], exact: true }).click();
    await page.locator('header .tile').filter({ hasText: ru['page.news'] }).click();
    const news = page.getByRole('dialog', { name: ru['page.news'] });
    await expect(news).toBeVisible();
    await page.waitForTimeout(700);
    await pill.click();
    await expect(news).toHaveCount(0);
    await expect(frame(page)).toHaveCount(1);
    expect(await backs(page)).toBe(0);
    await page.waitForTimeout(700);
    await pill.click();
    await expect(game(page)).toHaveText('home');
    await pill.click();
    await expect(frame(page)).toHaveCount(0);
  });
});

test.describe('a page from our menu over the game', () => {
  test.use({ qaArgs: ['--gpaquest'] });
  const head = (page: Page) => page.evaluate(() => (window as unknown as { __tg: { events: [string, { color?: string } | null][] } }).__tg.events
    .filter(([t]) => t === 'web_app_set_header_color').at(-1)?.[1]?.color);
  const place = (page: Page, icon: string) => page.locator(`header .tile:has(svg.lucide-${icon})`).click();

  test("the bars stay the game's until the page has crossed the top, and are the game's again once the map is gone", async ({ open, page }) => {
    await page.route('**/api/map/rooms', (r) => r.fulfill({ json: { updated: '', rooms: {} } })); // qa has no timetable
    await opened(open, page, [stubOf()], 'tdesktop');
    const navy = await head(page);
    const pill = page.locator('header .glass-pill').getByRole('button', { name: ru['web.back'], exact: true });
    const dots = page.locator('header').getByRole('button', { name: ru['web.menu'], exact: true });
    // lib/state/sheets.ts cross: a page on its way in is behind the bars first (data-behind), then in front of them
    await page.evaluate(() => { const w = window as unknown as { behind: number }; w.behind = 0;
      new MutationObserver((ms) => { for (const m of ms) if ((m.target as Element).hasAttribute('data-behind')) w.behind++; })
        .observe(document.body, { attributes: true, attributeFilter: ['data-behind'], subtree: true }); });
    await dots.click();
    await place(page, 'newspaper');
    await expect(page.getByRole('dialog', { name: ru['page.news'] })).toBeVisible();
    await expect.poll(() => page.evaluate(() => (window as unknown as { behind: number }).behind)).toBeGreaterThan(0);
    await expect(page.locator('[data-behind]')).toHaveCount(0);
    await page.waitForTimeout(700);
    await pill.click();
    await expect(page.getByRole('dialog', { name: ru['page.news'] })).toHaveCount(0);
    await page.waitForTimeout(700);
    // the map paints the bars its own ground, and its teardown the app's: the game, still open, takes them back
    await dots.click();
    await place(page, 'map');
    await expect.poll(() => head(page), { timeout: 5000 }).not.toBe(navy);
    await page.waitForTimeout(400);
    await pill.click();
    await expect(page.locator('.panel')).toHaveCount(0);
    await expect.poll(() => head(page)).toBe(navy);
    await expect(frame(page)).toHaveCount(1);
  });
});

test.describe('the four dots belong to the game', () => {
  test.use({ qaArgs: ['--gpaquest'] });
  const MENU = [{ id: 'subject', label: 'Subject', icon: 'book' }, { id: 'rating', label: 'Rating', icon: 'trophy' },
    { id: 'stats', label: 'Stats', icon: 'chart' }, { id: 'settings', label: 'Settings', icon: 'settings' }, { id: 'report', label: 'Report', icon: 'flag' }];
  const dots = (page: Page) => page.locator('header').getByRole('button', { name: ru['web.menu'], exact: true });
  const tiles = (page: Page) => page.locator('header .tile .lb').allTextContents();

  test('its list in our shelf, a tap sent, a new list replaces it while open, closing brings ours back', async ({ open, page }) => {
    const p = await opened(open, page, [stubOf({ menu: MENU })], 'tdesktop');
    await dots(page).click();
    await expect.poll(() => tiles(page)).toEqual(MENU.map((x) => x.label));
    // the game's language changed: the new words, the shelf still open
    await inGame(page, `menu(${JSON.stringify(MENU.map((x) => ({ ...x, label: x.label + '!' })))})`);
    await expect.poll(() => tiles(page)).toEqual(MENU.map((x) => x.label + '!'));
    await expect(dots(page)).toHaveAttribute('aria-expanded', 'true');
    await page.locator('header .tile').filter({ hasText: 'Rating!' }).click();
    await expect.poll(() => inGame(page, "window.got.filter((m) => m.type === 'kbtu-menu')")).toEqual([{ type: 'kbtu-menu', id: 'rating' }]);
    await expect(dots(page)).toHaveAttribute('aria-expanded', 'false');
    await expect(page.getByRole('dialog'), 'nothing of ours opened').toHaveCount(0);
    await p.back.press();
    await expect(frame(page)).toHaveCount(0);
    await page.waitForTimeout(600);
    await dots(page).click();
    await expect.poll(() => tiles(page)).toContain(ru['page.news']);
  });

  test("bad items are dropped, six at most, a strange icon a dot, words as text; none good or a foreign word: ours", async ({ open, page }) => {
    const bad = [{ id: 'Bad_ID', label: 'x', icon: 'book' }, { id: 'long', label: 'x'.repeat(25), icon: 'book' }, { id: 'empty', label: ' ', icon: 'book' },
      { id: 'num', label: 5, icon: 'book' }, null, 'rating', { id: 'html', label: '<b>Bold</b>', icon: 'rocket' }];
    const seven = Array.from({ length: 7 }, (_, i) => ({ id: `n${i}`, label: `N${i}`, icon: 'home' }));
    await opened(open, page, [stubOf({ menu: bad })], 'tdesktop');
    await dots(page).click();
    await expect.poll(() => tiles(page)).toEqual(['<b>Bold</b>']);
    await expect(page.locator('header .tile b')).toHaveCount(0);
    await expect(page.locator('header .tile svg.lucide-circle-small')).toHaveCount(1);
    await dots(page).click();
    await inGame(page, `menu(${JSON.stringify(seven)})`);
    await dots(page).click();
    await expect.poll(() => tiles(page)).toEqual(seven.slice(0, 6).map((x) => x.label));
    await dots(page).click();
    // nothing good: ours
    await inGame(page, "menu([{ id: 'x', label: '' }])");
    await dots(page).click();
    await expect.poll(() => tiles(page)).toContain(ru['page.news']);
    await dots(page).click();
    // from the app's own window or a nested frame: nothing
    await page.route('https://gpaquest.web.app/nested', (r) => r.fulfill({ contentType: 'text/html', body: `<script>top.postMessage({ type: 'gpaquest-menu', items: ${JSON.stringify(seven)} }, '*')</script>` }));
    await inGame(page, "document.body.append(Object.assign(document.createElement('iframe'), { src: 'https://gpaquest.web.app/nested' }))");
    await page.evaluate((items) => window.postMessage({ type: 'gpaquest-menu', items }, '*'), seven);
    await page.waitForTimeout(600);
    await dots(page).click();
    await expect.poll(() => tiles(page)).toContain(ru['page.news']);
  });
});

test.describe("the browser's Back", () => {
  test.use({ qaArgs: ['--gpaquest', '--demo'] });
  const DEMO = 'qa-demo-code-for-a-plain-browser-0123456789'; // server/tools/qa.py DEMO

  // outside Telegram Android's Back, its edge swipe and a browser's Back walk history (lib/tg.ts); Chromium alone: WebKit
  // drops the __Host- cookie on plain http
  test('steps back inside the game, then closes', async ({ page, qa }, info) => {
    test.skip(!info.project.name.startsWith('chromium'), 'a plain browser: Chromium');
    await page.route(GAME, (r) => r.fulfill({ contentType: 'text/html', body: stubOf({ screens: ['home', 'deep'] }) }));
    await page.addInitScript(() => { try { for (const k of ['kb-install', 'kb-open', 'kb-push-offered']) localStorage.setItem(k, '1'); } catch { /* no storage */ } });
    expect((await page.request.get(`${qa.url}/play-demo?k=${DEMO}`, { maxRedirects: 0 })).status()).toBe(303);
    // the demo account never gets the game: its browser session is handed to Ali (1002, the tester)
    qa.sql('UPDATE web_sessions SET user_id = (SELECT id FROM users WHERE tg_id = 1002);');
    await page.goto(qa.url);
    await page.bringToFront();
    await page.getByRole('button', { name: ru['gq.name'], exact: true }).first().click();
    await expect(game(page)).toHaveText('deep');
    await page.waitForTimeout(800);
    await page.evaluate(() => history.back());
    await expect(game(page)).toHaveText('home');
    await expect(frame(page)).toHaveCount(1);
    await page.waitForTimeout(800); // its history entry stepped forward to again
    await page.evaluate(() => history.back());
    await expect(frame(page)).toHaveCount(0);
  });
});

// The assistant opens its own way out of its button (ui/drop.ts), with no door to cross the bars: its name still takes the capsule.
test.describe('the assistant from its button', () => {
  test.use({ qaArgs: ['--fake-ai'], reducedMotion: 'no-preference' });
  test('names the capsule, and Back gives it back', async ({ open }) => {
    const p = await open('Ali'), name = p.page.locator('.cap .ttl:not(.old)');
    await p.page.getByRole('button', { name: ru['as.askAi'], exact: true }).click();
    await expect(p.page.getByRole('dialog', { name: ru['as.title'], exact: true })).toBeVisible();
    await expect(name).toHaveText(ru['as.title']);
    await p.back.press();
    await expect(name).not.toHaveText(ru['as.title']);
  });
});
