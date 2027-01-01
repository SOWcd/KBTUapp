// GPA Quest (screens/afisha/GpaQuest.svelte), an outside study game in a frame over the app, behind its server switch
// (ENABLE_GPAQUEST + GPAQUEST_TESTERS; qa.py --gpaquest: Ali alone). The outside page is a stub here. Each of its three
// entries on Today opens it, Telegram's Back closes it onto the same screen; off, or not a tester: nothing of it at all.
// Also pictures for a person at 375 and 320 px in both themes (e2e/results/gpaquest, CI's artifact `gpaquest-<n>`).
import { mkdirSync } from 'node:fs';
import type { Page, Request } from '@playwright/test';
import { test, expect, type Phone } from './fixtures';
import ru, { type Key } from '../src/lib/i18n/ru';

const FULL = /^https:\/\/gpaquest\.web\.app\/\?top=(\d+)&bottom=(\d+)$/; // the two insets, nothing else
const OUT = 'e2e/results/gpaquest';
const STUB = `<!doctype html><meta name="viewport" content="width=device-width"><title>stub</title>
<body style="margin:0;background:#101733;color:#fff;font:600 20px system-ui;display:grid;place-items:center;height:100vh">
<header style="position:fixed;inset:0 0 auto;height:104px;background:#0f2738"></header><nav style="position:fixed;inset:auto 0 0;height:63px;background:#fff"></nav>
<p id="stub">GPA Quest (stub)</p><script>addEventListener('message', () => { window.got = (window.got || 0) + 1; });</script>`;

/** the outside page answered by the stub; every request to it kept */
async function stub(page: Page, seen: Request[], fail = false) {
  await page.route(/^https:\/\/gpaquest\.web\.app\//, (r) => { seen.push(r.request()); return fail ? r.abort() : r.fulfill({ contentType: 'text/html', body: STUB }); });
}
const frame = (page: Page) => page.locator('iframe[title="GPA Quest"]');
const scrollTop = (page: Page) => page.evaluate(() => document.querySelector('.tab.on .page')?.scrollTop ?? -1);

/** the window from one entry: open, the stub in it, Back, the same screen again */
async function openAndBack(p: Phone, entry: () => Promise<void>, seen: Request[]) {
  const { page } = p;
  await expect(p.back.shown()).resolves.toBe(false); // Today, nothing over it
  const at = await scrollTop(page);
  await entry();
  await expect(frame(page)).toBeVisible();
  await expect(page.frameLocator('iframe[title="GPA Quest"]').locator('#stub')).toBeVisible();
  await expect.poll(() => p.back.shown(), { message: "Telegram's Back shown over the window" }).toBe(true);
  await page.waitForTimeout(500); // the pane's push in over
  await p.back.press();
  await expect(frame(page)).toHaveCount(0);
  await expect.poll(() => p.back.shown(), { message: 'one Back closed the window alone: Back hidden, nothing else closed' }).toBe(false);
  await expect(page.locator('section.tab.on')).toHaveCount(1);
  expect(await scrollTop(page), 'the same screen, where it was').toBe(at);
  expect(seen.length, 'the page was asked for').toBeGreaterThan(0);
}

async function shots(page: Page, name: string) {
  mkdirSync(OUT, { recursive: true });
  const was = await page.evaluate(() => document.documentElement.dataset.theme!);
  for (const [w, h] of [[375, 812], [320, 568]] as const) {
    await page.setViewportSize({ width: w, height: h });
    for (const theme of ['dark', 'light']) {
      await page.evaluate((x) => { document.documentElement.dataset.theme = x; }, theme);
      await page.waitForTimeout(250);
      await page.screenshot({ path: `${OUT}/${name}-${w}-${theme}.png`, animations: 'disabled' });
    }
  }
  await page.evaluate((x) => { document.documentElement.dataset.theme = x; }, was);
  await page.setViewportSize({ width: 375, height: 812 });
}

test.describe('on, for a tester', () => {
  test.use({ qaArgs: ['--gpaquest'] });

  test('each of the three entries opens the window, Back closes it onto the same screen', async ({ open, page }) => {
    const seen: Request[] = [];
    const ali = await open('Ali', { beforeOpen: (pg) => stub(pg, seen) });
    await page.bringToFront(); // animations and requestAnimationFrame need a visible page
    const circle = page.getByRole('button', { name: ru['gq.name'], exact: true });
    const card = page.getByRole('button', { name: ru['gq.title'], exact: true });
    const row = page.getByRole('button', { name: ru['gq.row'] });
    await expect(circle).toBeVisible();
    await expect(card).toBeVisible();
    await expect(row).toBeVisible();
    await ali.look('GPA Quest entries');
    await page.locator('.tab.on .page').evaluate((el) => { el.scrollTop = 0; });
    await shots(page, '1-today');
    await row.scrollIntoViewIfNeeded();
    await shots(page, '2-row');
    await page.locator('.tab.on .page').evaluate((el) => { el.scrollTop = 0; });

    await openAndBack(ali, () => circle.click(), seen);
    await openAndBack(ali, () => card.click(), seen);
    await row.scrollIntoViewIfNeeded();
    await openAndBack(ali, () => row.click(), seen);

    // nothing of ours reaches the page: two insets in the address, no referrer, no message, a sandbox without the app's window
    for (const r of seen) {
      expect(r.url()).toMatch(FULL);
      expect(r.headers()['referer'], 'no referrer').toBeUndefined();
    }
    await circle.click();
    await expect(page.frameLocator('iframe[title="GPA Quest"]').locator('#stub')).toBeVisible();
    const el = frame(page);
    await expect(el).toHaveAttribute('referrerpolicy', 'no-referrer');
    await expect(el).toHaveAttribute('allow', 'clipboard-write; web-share; autoplay; fullscreen');
    await expect(el).toHaveAttribute('sandbox', 'allow-scripts allow-same-origin allow-forms allow-popups allow-popups-to-escape-sandbox');
    const inside = page.frame({ url: FULL })!;
    await page.waitForTimeout(300);
    expect(await inside.evaluate(() => [document.referrer, location.href, (window as unknown as { got?: number }).got ?? 0])).toEqual(['', inside.url(), 0]);
    // the game has the whole screen, and is told where our capsule ends
    const box = (await el.boundingBox())!, view = page.viewportSize()!, cap = (await page.locator('.cap').first().boundingBox())!;
    expect([box.x, box.y, box.width, box.height]).toEqual([0, 0, view.width, view.height]);
    const top = +FULL.exec(inside.url())![1];
    expect(top).toBeGreaterThanOrEqual(Math.floor(cap.y + cap.height));
    expect(top).toBeLessThanOrEqual(cap.y + cap.height + 12);
    await ali.look('GPA Quest window');
    await shots(page, '3-window');
    await ali.back.press();
    await expect(frame(page)).toHaveCount(0);
    // vertical swipes: boot turned them off, the window turned nothing back on
    const swipes = await page.evaluate(() => (window as unknown as { __tg: { events: [string, { allow_vertical_swipe?: boolean } | null][] } }).__tg.events
      .filter(([type, d]) => type === 'web_app_setup_swipe_behavior' && d?.allow_vertical_swipe));
    expect(swipes).toEqual([]);
  });

  test('no network: a plain "could not open" with a retry that opens it', async ({ open, page, context }) => {
    const seen: Request[] = [];
    const ali = await open('Ali', { beforeOpen: (pg) => stub(pg, seen) });
    await page.bringToFront();
    const circle = page.getByRole('button', { name: ru['gq.name'], exact: true });
    await expect(circle).toBeVisible();
    await page.locator('.tab.on .page').evaluate((el) => { el.scrollTop = 0; }); // Today still filling in can hold a passing offset
    await openAndBack(ali, () => circle.click(), seen); // its chunk in, as after a first open
    ali.allow(/INTERNET_DISCONNECTED|Failed to fetch|Load failed|network/i);
    await context.setOffline(true);
    await circle.click();
    await expect(page.getByText(ru['gq.failed'], { exact: true })).toBeVisible();
    await expect(frame(page)).toHaveCount(0);
    await shots(page, '4-failed');
    await context.setOffline(false);
    await page.getByRole('button', { name: ru['common.retry'], exact: true }).click();
    await expect(page.frameLocator('iframe[title="GPA Quest"]').locator('#stub')).toBeVisible();
    await ali.back.press();
    await expect(frame(page)).toHaveCount(0);
  });

  test('not a tester: nothing of it', async ({ open, page }) => {
    const seen: Request[] = [];
    const dana = await open('Dana', { beforeOpen: (pg) => stub(pg, seen) });
    await page.bringToFront();
    await expect(page.locator('.tab.on .heroes, .tab.on .row').first()).toBeVisible();
    await expect(page.getByText(ru['gq.name'])).toHaveCount(0);
    await expect(page.getByText(ru['gq.title'])).toHaveCount(0);
    expect((await dana.api('/api/me') as { gpaquest?: boolean }).gpaquest).toBeUndefined();
    expect(seen).toEqual([]);
  });
});

test('switched off: nothing of it, the page never asked for', async ({ open, page }) => {
  const seen: Request[] = [], pics: string[] = [];
  page.on('request', (r) => { if (/gpaquest|\/assets\/(badge|banner)-[\w-]+\.webp/.test(r.url())) pics.push(r.url()); });
  const ali = await open('Ali', { beforeOpen: (pg) => stub(pg, seen) });
  await page.bringToFront();
  await expect(page.locator('.tab.on .heroes, .tab.on .row').first()).toBeVisible();
  await expect(page.getByText(ru['gq.name'])).toHaveCount(0);
  await expect(page.getByText(ru['gq.title'])).toHaveCount(0);
  expect((await ali.api('/api/me') as { gpaquest?: boolean }).gpaquest).toBeUndefined();
  await page.waitForTimeout(500);
  expect(seen).toEqual([]);
  expect(pics, 'none of its pictures loaded').toEqual([]);
  await page.locator('.tab.on .page').evaluate((el) => { el.scrollTop = 0; });
  await shots(page, '0-off');
});

// Its sign-in (ENABLE_GPAQUEST_SIGNIN, qa.py --gpaquest-signin): a stub of the game that says it is ready on load and
// keeps every message it gets; `ready()` says it again. A second frame of the same site and the app's own window
// saying "ready" get nothing.
const READY = `<!doctype html><title>stub</title><p id="stub">GPA Quest (stub)</p><script>
window.got = []; addEventListener('message', (e) => { window.got.push({ origin: e.origin, data: e.data }); });
window.ready = () => parent.postMessage({ type: 'gpaquest-ready' }, '*'); ready();</script>`;
type Got = { origin: string; data: { type: string; pass: string | null } }[];
const got = (page: Page) => page.frameLocator('iframe[title="GPA Quest"]').locator('#stub').evaluate(() => (window as unknown as { got: Got }).got);
const header = (page: Page) => page.evaluate(() => (window as unknown as { __tg: { events: [string, { color?: string } | null][] } }).__tg.events
  .filter(([type]) => type === 'web_app_set_header_color').at(-1)?.[1]?.color?.toUpperCase());
const claims = (pass: string) => JSON.parse(Buffer.from(pass.split('.')[1], 'base64url').toString()) as Record<string, unknown>;

test.describe('its sign-in on, for a tester', () => {
  test.use({ qaArgs: ['--gpaquest-signin'] });

  async function opened(open: (who: 'Ali') => Promise<Phone>, page: Page, passes: string[]) {
    await page.route(/^https:\/\/gpaquest\.web\.app\//, (r) => r.fulfill({ contentType: 'text/html', body: READY }));
    page.on('request', (r) => { if (r.url().endsWith('/api/gpaquest/pass')) passes.push(r.method()); });
    const ali = await open('Ali');
    await page.bringToFront();
    await page.getByRole('button', { name: ru['gq.name'], exact: true }).click();
    await expect(page.getByRole('heading', { name: ru['gq.siTitle'] })).toBeVisible();
    await expect(frame(page), 'nothing of the game under our sheet').toHaveCount(0);
    await expect.poll(() => header(page), "Telegram's own bar is the scene's colour before any answer").toBe('#0F2738'); // once the door covers the top
    return ali;
  }

  test('ready, after the yes: a pass; again: a new one; another window or site: nothing; later opens ask nothing', async ({ open, page }) => {
    const passes: string[] = [];
    const ali = await opened(open, page, passes);
    await page.getByRole('button', { name: ru['gq.siOk'], exact: true }).click();
    await expect.poll(async () => (await got(page)).length).toBe(1);
    const [first] = await got(page);
    expect(first.origin).toBe(new URL(page.url()).origin);
    expect(first.data.type).toBe('kbtu-pass');
    const c1 = claims(first.data.pass!);
    expect(Object.keys(c1).sort()).toEqual(['aud', 'exp', 'iat', 'iss', 'jti', 'name', 'sub']);
    expect([c1.iss, c1.aud, c1.name]).toEqual(['kbtuapp', 'gpaquest', 'Ali N.']);
    // a second ready: a new pass, the same number
    await page.frameLocator('iframe[title="GPA Quest"]').locator('#stub').evaluate(() => (window as unknown as { ready: () => void }).ready());
    await expect.poll(async () => (await got(page)).length).toBe(2);
    const c2 = claims((await got(page))[1].data.pass!);
    expect(c2.jti).not.toBe(c1.jti);
    expect(c2.sub).toBe(c1.sub);
    // "ready" from the app's own window, and from a second frame of the game's own site: no answer, no pass asked for
    const before = passes.length;
    await page.evaluate(() => {
      window.postMessage({ type: 'gpaquest-ready' }, '*');
      const f = document.createElement('iframe');
      f.src = 'https://gpaquest.web.app/other'; f.title = 'other'; document.body.append(f);
    });
    const other = page.frameLocator('iframe[title="other"]').locator('#stub');
    await expect(other).toBeAttached();
    await page.waitForTimeout(800);
    expect(await other.evaluate(() => (window as unknown as { got: Got }).got)).toEqual([]);
    expect((await got(page)).length).toBe(2);
    expect(passes.length).toBe(before);
    await page.evaluate(() => document.querySelector('iframe[title="other"]')?.remove());
    // nothing of the pass kept by the page
    expect(await page.evaluate((p) => JSON.stringify({ ...localStorage }).includes(p) || JSON.stringify({ ...sessionStorage }).includes(p), first.data.pass!)).toBe(false);
    await ali.back.press();
    await expect(frame(page)).toHaveCount(0);
    // later opens: no sheet, a pass at once
    await page.getByRole('button', { name: ru['gq.name'], exact: true }).click();
    await expect.poll(async () => (await got(page).catch(() => [])).length).toBe(1);
    await expect(page.getByRole('heading', { name: ru['gq.siTitle'] })).toHaveCount(0);
    expect((await got(page))[0].data.pass).toBeTruthy();
    await ali.back.press();
    await expect(frame(page)).toHaveCount(0);
    // too many asks at a new frame: told "guest", never left waiting
    ali.allow(/429/);
    await page.route('**/api/gpaquest/pass', (r) => r.fulfill({ status: 429, json: { error: 'rate_limited' } }));
    await page.getByRole('button', { name: ru['gq.name'], exact: true }).click();
    await expect.poll(async () => (await got(page).catch(() => [])).length).toBe(1);
    expect((await got(page))[0].data.pass).toBeNull();
    await ali.back.press();
  });

  test('a frame inside the game, or the game frame gone to another site: "ready" gets nothing, no pass asked for', async ({ open, page }) => {
    const passes: string[] = [];
    await opened(open, page, passes);
    await page.getByRole('button', { name: ru['gq.siOk'], exact: true }).click();
    await expect.poll(async () => (await got(page)).length).toBe(1);
    const before = passes.length;
    // says "ready" to the app's own window from wherever it is
    const TOP = `<!doctype html><p id="stub">top</p><script>top.postMessage({ type: 'gpaquest-ready' }, '*');</script>`;
    await page.route('https://gpaquest.web.app/nested', (r) => r.fulfill({ contentType: 'text/html', body: TOP }));
    await page.route(/^https:\/\/elsewhere\.test\//, (r) => r.fulfill({ contentType: 'text/html', body: TOP }));
    const game = page.frameLocator('iframe[title="GPA Quest"]');
    const nested = page.waitForRequest('https://gpaquest.web.app/nested');
    await game.locator('#stub').evaluate(() => { const f = document.createElement('iframe'); f.src = 'https://gpaquest.web.app/nested'; document.body.append(f); });
    await nested;
    await page.waitForTimeout(800);
    expect((await got(page)).length, 'the game itself got nothing more').toBe(1);
    const away = page.waitForRequest(/^https:\/\/elsewhere\.test\//);
    await game.locator('#stub').evaluate(() => { location.href = 'https://elsewhere.test/'; });
    await away;
    await expect(game.locator('#stub')).toHaveText('top');
    await page.waitForTimeout(800);
    expect(passes.length, 'neither the nested frame nor the other site made a pass be asked for').toBe(before);
  });

  test('turned off in Settings: the yes and the number go, and the next open asks again', async ({ open, page }) => {
    const passes: string[] = [];
    const ali = await opened(open, page, passes);
    await page.getByRole('button', { name: ru['gq.siOk'], exact: true }).click();
    await expect.poll(async () => (await got(page)).length).toBe(1);
    await ali.back.press();
    await expect(frame(page)).toHaveCount(0);
    expect((await ali.api<{ gqConsent?: boolean }>('/api/me')).gqConsent).toBe(true);
    const tr = (k: Key) => (ru[k] as string).replace(/\u00ad/g, '');
    await page.locator('nav').getByRole('button', { name: new RegExp(`^${tr('tab.profile')}`) }).click();
    await page.getByRole('button', { name: tr('me.settings'), exact: true }).click();
    await page.getByRole('region', { name: tr('me.settings'), exact: true }).getByRole('button', { name: new RegExp(`^${tr('set.privacy')}`) }).click();
    const sw = page.getByRole('region', { name: tr('set.privacy'), exact: true }).getByRole('switch', { name: tr('gq.siRow'), exact: true });
    await expect(sw).toBeChecked();
    await sw.locator('xpath=..').click(); // where a finger lands: its label
    await expect(sw).toHaveCount(0); // the row goes with the yes
    await expect.poll(async () => (await ali.api<{ gqConsent?: boolean }>('/api/me')).gqConsent).toBeUndefined();
    await expect(ali.api('/api/gpaquest/pass', {})).rejects.toThrow(/403/);
    for (let i = 0; i < 4 && await ali.back.shown(); i++) { await ali.back.press(); await page.waitForTimeout(400); }
    await page.locator('nav').getByRole('button', { name: new RegExp(`^${tr('tab.afisha')}`) }).click();
    await page.getByRole('button', { name: ru['gq.name'], exact: true }).click();
    await expect(page.getByRole('heading', { name: ru['gq.siTitle'] })).toBeVisible();
    await expect(frame(page)).toHaveCount(0);
    await ali.back.press();
  });

  test('play without signing in: null, never asked again while open; asked again next time', async ({ open, page }) => {
    const passes: string[] = [];
    const ali = await opened(open, page, passes);
    await page.getByRole('button', { name: ru['gq.siGuest'], exact: true }).click();
    await expect.poll(async () => (await got(page)).length).toBe(1);
    expect((await got(page))[0].data).toEqual({ type: 'kbtu-pass', pass: null });
    await page.frameLocator('iframe[title="GPA Quest"]').locator('#stub').evaluate(() => (window as unknown as { ready: () => void }).ready());
    await expect.poll(async () => (await got(page)).length).toBe(2);
    expect((await got(page))[1].data.pass).toBeNull();
    await expect(page.getByRole('heading', { name: ru['gq.siTitle'] })).toHaveCount(0);
    expect(passes).toEqual([]);
    await ali.back.press();
    await expect(frame(page)).toHaveCount(0);
    await page.getByRole('button', { name: ru['gq.name'], exact: true }).click();
    await expect(page.getByRole('heading', { name: ru['gq.siTitle'] })).toBeVisible();
    await ali.back.press();
    await expect(page.getByRole('heading', { name: ru['gq.siTitle'] })).toHaveCount(0);
    expect(await header(page), "Telegram's bar is the app's again").not.toBe('#0F2738');
  });
});

test.describe('its sign-in off (the game on)', () => {
  test.use({ qaArgs: ['--gpaquest'] });

  test('no sheet, no listener: a ready gets nothing', async ({ open, page }) => {
    const passes: string[] = [];
    await page.route(/^https:\/\/gpaquest\.web\.app\//, (r) => r.fulfill({ contentType: 'text/html', body: READY }));
    page.on('request', (r) => { if (r.url().includes('/api/gpaquest/')) passes.push(r.url()); });
    const ali = await open('Ali');
    await page.bringToFront();
    await page.getByRole('button', { name: ru['gq.name'], exact: true }).click();
    await expect(page.frameLocator('iframe[title="GPA Quest"]').locator('#stub')).toBeVisible();
    await expect(page.getByRole('heading', { name: ru['gq.siTitle'] })).toHaveCount(0);
    await page.waitForTimeout(800);
    expect(await got(page)).toEqual([]);
    expect(passes).toEqual([]);
    expect(await ali.api('/api/me')).not.toHaveProperty('gqSignin');
    await ali.back.press();
  });
});

// The opening's faults, one test each; each failed on the code before its fix (the workflow gpaquest-motion runs them on
// main's code too, and films every case). Power saving held off where a move is the point: a slow machine turns it on.
const powerOff = (pg: Page) => pg.addInitScript(() => { try { localStorage.setItem('kb-power', JSON.stringify({ mode: 'off', told: true })); } catch { /* blocked */ } });
const hang = (pg: Page) => pg.route(/^https:\/\/gpaquest\.web\.app\//, () => {}); // never answers: it is still loading
const scene = (page: Page) => page.locator('.gq .scene');

test.describe('the opening, its faults', () => {
  test.use({ qaArgs: ['--gpaquest'] });

  test('the game\'s page does not load: our "could not open", never the browser\'s error page', async ({ open, page }) => {
    const seen: Request[] = [];
    const ali = await open('Ali', { beforeOpen: (pg) => stub(pg, seen, true) });
    ali.allow(/gpaquest\.web\.app|net::ERR_FAILED/);
    await page.bringToFront();
    await page.getByRole('button', { name: ru['gq.name'], exact: true }).click();
    await expect(page.getByText(ru['gq.failed'], { exact: true })).toBeVisible({ timeout: 8000 });
    await expect(frame(page)).toHaveCount(0);
    await ali.back.press();
  });

  test('a double tap on the card: one pane, one Back closes it', async ({ open, page }) => {
    const seen: Request[] = [];
    const ali = await open('Ali', { beforeOpen: async (pg) => { await powerOff(pg); await stub(pg, seen); } });
    await page.bringToFront();
    const card = page.getByRole('button', { name: ru['gq.title'], exact: true });
    await expect(card).toBeVisible();
    // the second tap lands beside the badge, where the growing pane does not cover the card yet
    await card.evaluate((b) => { b.dispatchEvent(new MouseEvent('click', { bubbles: true })); b.dispatchEvent(new MouseEvent('click', { bubbles: true })); });
    await expect(page.frameLocator('iframe[title="GPA Quest"]').locator('#stub')).toBeVisible();
    await page.waitForTimeout(600);
    await expect(page.locator('.pane:has(.gq)')).toHaveCount(1);
    await ali.back.press();
    await expect(frame(page)).toHaveCount(0);
    await expect.poll(() => ali.back.shown()).toBe(false);
  });

  test('closed and opened again at once: Telegram\'s bars stay the game\'s', async ({ open, page }) => {
    let answers = true; // the second opening still loading: nothing of the game repaints the bars after the first pane goes
    const ali = await open('Ali', { beforeOpen: async (pg) => { await powerOff(pg); await pg.route(/^https:\/\/gpaquest\.web\.app\//, (r) => (answers ? r.fulfill({ contentType: 'text/html', body: STUB }) : undefined)); } });
    await page.bringToFront();
    const card = page.getByRole('button', { name: ru['gq.title'], exact: true });
    await card.click();
    await expect(page.frameLocator('iframe[title="GPA Quest"]').locator('#stub')).toBeVisible();
    await page.waitForTimeout(600);
    answers = false;
    await ali.back.press();
    await card.evaluate((b) => b.dispatchEvent(new MouseEvent('click', { bubbles: true }))); // while the first still goes back into its badge
    await expect(page.locator('.pane:has(.gq)')).toHaveCount(1); // the first gone
    await page.waitForTimeout(300);
    expect(await header(page), 'the header is the game\'s').toBe('#0F2738');
    await ali.back.press();
  });

  test('time in another app does not count toward the 20 s', async ({ open, page }) => {
    const ali = await open('Ali', { beforeOpen: async (pg) => { await hang(pg); await pg.clock.install(); } });
    await page.bringToFront();
    await page.getByRole('button', { name: ru['gq.name'], exact: true }).click();
    await expect(scene(page)).toHaveClass(/busy/);
    const away = (hidden: boolean) => page.evaluate((h) => { Object.defineProperty(document, 'hidden', { configurable: true, get: () => h }); document.dispatchEvent(new Event('visibilitychange')); }, hidden);
    await away(true);
    await page.clock.runFor(25_000);
    await away(false);
    await page.clock.runFor(1000);
    await expect(page.getByText(ru['gq.failed'], { exact: true })).toHaveCount(0);
    await expect(scene(page)).toHaveClass(/busy/);
    await page.clock.runFor(20_000); // in view, it still gives up
    await expect(page.getByText(ru['gq.failed'], { exact: true })).toBeVisible();
    await ali.back.press();
  });

  for (const how of ['reduced motion', 'power saving'] as const) test(`${how}: the badge stands still while it loads`, async ({ open, page }) => {
    if (how === 'reduced motion') await page.emulateMedia({ reducedMotion: 'reduce' });
    const ali = await open('Ali', { beforeOpen: async (pg) => {
      await hang(pg);
      if (how === 'power saving') await pg.addInitScript(() => { try { localStorage.setItem('kb-power', JSON.stringify({ mode: 'on', told: true })); } catch { /* blocked */ } });
    } });
    await page.bringToFront();
    await page.getByRole('button', { name: ru['gq.name'], exact: true }).click();
    await expect(scene(page)).toHaveClass(/busy/);
    await expect.poll(() => page.locator('.gq .mark').evaluate((m) => { const b = m.getBoundingClientRect(); return Math.abs(b.y + b.height / 2 - innerHeight / 2); }), 'the badge is in the middle of the screen').toBeLessThan(2);
    expect(await page.locator('.gq .dot').evaluateAll((ds) => ds.map((d) => getComputedStyle(d).animationName))).toEqual(['none', 'none']);
    await ali.back.press();
  });

  test('a game that comes at once waits for the opening to end', async ({ open, page }) => {
    const seen: Request[] = [];
    await open('Ali', { beforeOpen: async (pg) => { await powerOff(pg); await stub(pg, seen); } });
    await page.bringToFront();
    await page.evaluate(() => {
      const w = window as unknown as { early: number };
      w.early = 0;
      new MutationObserver(() => { const s = document.querySelector('.gq .scene'); if (s?.classList.contains('off') && s.closest('.pane')?.classList.contains('growing')) w.early++; })
        .observe(document.body, { subtree: true, attributes: true, attributeFilter: ['class'] });
    });
    await page.getByRole('button', { name: ru['gq.name'], exact: true }).click();
    await expect(scene(page)).toHaveClass(/off/);
    expect(await page.evaluate(() => (window as unknown as { early: number }).early), 'the scene left while the pane still grew').toBe(0);
  });
});

test.describe('the opening, its faults, with sign-in', () => {
  test.use({ qaArgs: ['--gpaquest-signin'] });

  test('Back as the badge glides after the answer: it stays where it stands', async ({ open, page }) => {
    await page.route(/^https:\/\/gpaquest\.web\.app\//, (r) => r.fulfill({ contentType: 'text/html', body: READY }));
    await open('Ali', { beforeOpen: powerOff });
    await page.bringToFront();
    await page.getByRole('button', { name: ru['gq.name'], exact: true }).click();
    await expect(page.getByRole('heading', { name: ru['gq.siTitle'] })).toBeVisible();
    await page.waitForTimeout(800); // the pane's opening over
    const [before, after, moving] = await page.evaluate(async (ok) => {
      const mark = document.querySelector('.gq .mark')!;
      [...document.querySelectorAll('button')].find((b) => b.textContent?.trim() === ok)!.click();
      await new Promise((r) => requestAnimationFrame(r)); // a frame of the glide
      const y = mark.getBoundingClientRect().y;
      (window as unknown as { Telegram: { WebView: { receiveEvent: (e: string) => void } } }).Telegram.WebView.receiveEvent('back_button_pressed');
      for (let i = 0; i < 3; i++) await Promise.resolve(); // Back's effects, before the way back's first frame moves anything
      return [y, mark.getBoundingClientRect().y, mark.getAnimations().filter((a) => a.id === 'glide').length];
    }, ru['gq.siOk'] as string);
    expect(moving, 'the glide stopped as Back began').toBe(0);
    expect(Math.abs(after - before), 'and the badge stayed where it stood').toBeLessThan(2);
    await expect(frame(page)).toHaveCount(0);
  });
});
