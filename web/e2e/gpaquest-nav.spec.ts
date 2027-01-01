// GPA Quest's Back and cross (screens/afisha/GpaQuest.svelte): the game in its frame says {type:'gpaquest-back', can};
// our Back posts {type:'kbtu-back'} while it can, the web app's top-right cross closes the game from any screen.
// The game is a stub that keeps a stack of screens and every message it gets; never the real one.
import type { Page } from '@playwright/test';
import { test, expect, type Phone } from './fixtures';
import ru from '../src/lib/i18n/ru';

const GAME = /^https:\/\/gpaquest\.web\.app\//;
// `answer`: 'yes' steps back; 'ask' asks "really leave?" first (the same can again), 'count' answers and stays (a duel's
// countdown), 'never' says nothing back (a stuck game). `quiet`: it never says a word at all (a game that knows nothing).
const stubOf = (o: { answer?: 'yes' | 'ask' | 'count' | 'never'; quiet?: boolean; screens?: string[] } = {}) => `<!doctype html><title>stub</title>
<p id="stub"></p><script>
window.got = []; window.screens = ${JSON.stringify(o.screens ?? ['home'])}; let asked = false;
const show = () => { document.getElementById('stub').textContent = screens.at(-1); };
window.say = () => parent.postMessage({ type: 'gpaquest-back', can: screens.length > 1 }, '*');
window.go = (s) => { screens.push(s); show(); say(); };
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

  test("our Back pill steps back too", async ({ open, page }) => {
    await opened(open, page, [stubOf({ screens: ['home', 'deep'] })], 'tdesktop');
    const pill = page.locator('header .glass-pill').getByRole('button', { name: ru['web.back'], exact: true });
    await pill.click();
    await expect(game(page)).toHaveText('home');
    await pill.click();
    await expect(frame(page)).toHaveCount(0);
  });
});

test.describe('the cross of a mini app', () => {
  test.use({ qaArgs: ['--gpaquest'] });

  test('closes the game at once from deep inside it, asking it nothing; then our menu is back', async ({ open, page }) => {
    await opened(open, page, [stubOf({ answer: 'ask', screens: ['home', 'deep'] })], 'tdesktop');
    const corner = page.locator('header button.more');
    await expect(corner).toHaveAccessibleName(ru['common.close']);
    await inGame(page, "window.parent.postMessage({ type: 'gpaquest-menu', items: [{ id: 'rating', label: 'Rating', icon: 'trophy' }] }, '*')"); // the live game still sends its menu
    await page.waitForTimeout(300);
    await expect(corner).toHaveAccessibleName(ru['common.close']);
    expect(await backs(page)).toBe(0);
    await corner.click();
    await expect(frame(page)).toHaveCount(0);
    await expect(corner).toHaveAccessibleName(ru['web.menu']);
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
