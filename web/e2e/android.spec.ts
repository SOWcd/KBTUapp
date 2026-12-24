// Telegram on Android (issue #71), the `android` project: the app opened the way Telegram for Android opens it
// (tgWebAppPlatform=android, Telegram's Android user agent with its performance class), 360x800 (the most common
// Android width), the CPU 4x slower (a mid phone). It checks where the tab bar sits under Telegram's insets (gesture
// and 3-button navigation), that a LOW phone gets the light look, and measures what the stats say stutters on Android
// (`admin stats-week`: sheet.news the slowest, p75 under 2 s): a 100-post News, its tap to the first frame and how long
// it holds the main thread after. The numbers go to the job summary, to compare a change before and after.
import { appendFileSync } from 'node:fs';
import type { Page } from '@playwright/test';
import { test, expect, mapItem, type Phone } from './fixtures';
import en from '../src/lib/i18n/en';

const tr = (k: keyof typeof en) => en[k] as string;
const report = (lines: string[]) => {
  const text = lines.join('\n');
  console.log(text);
  test.info().annotations.push({ type: 'android numbers', description: text });
  if (process.env.GITHUB_STEP_SUMMARY) appendFileSync(process.env.GITHUB_STEP_SUMMARY, `${text}\n\n`);
};
const english = (page: Page) => page.addInitScript(() => { try { localStorage.setItem('kb-lang', 'en'); } catch { /* storage blocked */ } });
const tgEvent = (page: Page, type: string, data: unknown) => page.evaluate(([t, d]) =>
  (window as unknown as { Telegram: { WebView: { receiveEvent: (e: string, d: unknown) => void } } }).Telegram.WebView.receiveEvent(t as string, d), [type, data]);

test('the tab bar sits 10 px over the bottom under any Telegram inset', async ({ open }) => {
  const p = await open('Ali');
  await expect(p.page.locator('html')).toHaveAttribute('data-android', '');
  const nav = p.page.locator('nav.nav');
  await expect(nav).toBeVisible();
  const gaps: string[] = [];
  // what Telegram for Android reports (stats-layout: 0, 9-16 with gestures, 33-48 with the 3 buttons); its web view
  // already ends above the system bar, so the bar stays where it is (tokens.css [data-android])
  for (const bottom of [0, 16, 48]) {
    await tgEvent(p.page, 'safe_area_changed', { top: 32, bottom, left: 0, right: 0 });
    await tgEvent(p.page, 'content_safe_area_changed', { top: 48, bottom: 0, left: 0, right: 0 });
    await p.page.waitForTimeout(400);
    const gap = await p.page.evaluate(() => Math.round(innerHeight - document.querySelector('nav.nav')!.parentElement!.getBoundingClientRect().bottom));
    gaps.push(`inset ${bottom}: ${gap} px`);
    expect(gap, `the tab bar's gap with Telegram's bottom inset ${bottom}`).toBe(10);
  }
  report([`**Android tab bar gap** (10 by design): ${gaps.join(' · ')}`]);
});

// the app's one question (ui/Ask) in the light theme: a solid card (it showed the club's page through itself), and its
// answer sends the application. The picture is CI's artifact `android-alert`
test('the apply question is solid in the light theme, and applies', async ({ page, qa, open }) => {
  qa.sql(`DELETE FROM rounds; DELETE FROM org_members WHERE org_id = 1 AND user_id = 2; DELETE FROM join_requests WHERE user_id = 2;
    UPDATE orgs SET recruiting = 1 WHERE id = 1;`);
  await english(page);
  const p = await open('Ali', { path: '/?startapp=cl_1' });
  await tgEvent(page, 'theme_changed', { theme_params: { bg_color: '#ffffff', text_color: '#000000' } });
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
  const apply = page.getByRole('dialog').getByRole('button', { name: tr('join.apply'), exact: true });
  await apply.click();
  const ask = p.page.getByRole('alertdialog');
  await expect(ask).toBeVisible();
  await page.waitForTimeout(600); // the pop and the theme switch over
  const look = await ask.evaluate((el) => ({ bg: getComputedStyle(el).backgroundColor, blur: getComputedStyle(el).backdropFilter,
    fading: el.parentElement!.getAnimations().length }));
  expect(Number(look.bg.match(/[\d.]+/g)![3] ?? 1), `the card's body: ${look.bg}`).toBe(1);
  expect(look.blur, 'no live blur on Android').toBe('none');
  expect(look.fading, 'no animation on the parent of the glass').toBe(0);
  await page.screenshot({ path: 'e2e/results/alert-android-light.png' });
  const sent = page.waitForResponse((r) => r.url().endsWith('/api/orgs/1/join-requests') && r.request().method() === 'POST');
  await ask.getByRole('button', { name: tr('join.apply'), exact: true }).click();
  expect((await sent).ok(), 'the application is sent').toBe(true);
  await expect(page.getByRole('dialog').getByRole('button', { name: tr('join.sent'), exact: true })).toBeVisible();
});

test('News with 100 posts: tap to first frame, main thread after', async ({ page, qa, open }) => {
  // a hundred club posts, as on production (the server's cap), each long enough to fold
  qa.sql(`INSERT INTO posts (org_id, author_id, title, body, created_at)
    WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 100)
    SELECT 1, 1, 'Club news ' || i, substr(replace(hex(zeroblob(20)), '00', 'Rehearsal moves to the Atrium this week, bring friends. '), 1, 400),
      CAST(strftime('%s', 'now') AS INTEGER) - i * 3600 FROM n;`);
  await english(page);
  const p: Phone = await open('Ali');
  const more = p.page.locator('.mapb'); // News opens from KRI's places menu (held, or a right click)
  await expect(more).toBeVisible();
  await p.page.waitForTimeout(4000); // the News chunk warmed in an idle moment (App warmPages), as on a phone a few seconds in
  await p.page.evaluate(() => {
    const w = window as unknown as { __long: { start: number; duration: number }[] };
    w.__long = [];
    new PerformanceObserver((l) => { for (const e of l.getEntries()) w.__long.push({ start: e.startTime, duration: e.duration }); }).observe({ type: 'longtask' });
  });
  // five opens (one run's single number wobbles by tens of ms), each: the tap to the frame after the sheet's first post
  // is on the screen (lib/stats.ts timed()), the long tasks in the 3 s after, the last post scrolled to, then Back
  const runs: { tti: number; max: number; tbt: number; posts: number; last: number; all: number; frames: number }[] = [];
  for (let i = 0; i < 5; i++) {
    await more.click({ button: 'right' }); // the menu first, outside the measure: the tap timed is the one on "News"
    await expect(p.page.getByRole('menuitem', { name: tr('page.news'), exact: true })).toBeVisible();
    const { tti, t0 } = await p.page.evaluate(async (label) => {
      const b = [...document.querySelectorAll<HTMLElement>('[role="menuitem"]')].find((x) => x.textContent?.trim() === label)!;
      const t0 = performance.now();
      b.click();
      await new Promise<void>((done) => {
        const tick = () => document.querySelector('[role="dialog"] article.post') ? requestAnimationFrame(() => done()) : requestAnimationFrame(tick);
        requestAnimationFrame(tick);
      });
      // then, frame by frame, until the hundredth post is on the page: when, and in how many frames
      const w = window as unknown as { __all: { ms: number; frames: number } };
      w.__all = { ms: 0, frames: 0 };
      const all = () => { w.__all.frames++; if (document.querySelectorAll('[role="dialog"] article.post').length >= 100) w.__all.ms = performance.now() - t0; else requestAnimationFrame(all); };
      requestAnimationFrame(all);
      return { tti: performance.now() - t0, t0 };
    }, tr('page.news'));
    await p.page.waitForTimeout(3000);
    const after = await p.page.evaluate(async (t0) => {
      const long = (window as unknown as { __long: { start: number; duration: number }[] }).__long.filter((e) => e.start >= t0);
      const posts = document.querySelectorAll('[role="dialog"] article.post').length;
      // scrolled to the end: is the last post shown at once (not still fading in on a delay)?
      const body = document.querySelector<HTMLElement>('[role="dialog"] .body')!;
      body.scrollTop = body.scrollHeight;
      await new Promise((r) => setTimeout(r, 300));
      const cards = document.querySelectorAll<HTMLElement>('[role="dialog"] article.post');
      const w = window as unknown as { __all: { ms: number; frames: number } };
      return { max: Math.max(0, ...long.map((e) => e.duration)), tbt: long.reduce((s, e) => s + e.duration - 50, 0), posts,
        all: w.__all.ms || 9999, frames: w.__all.frames,
        last: Number(getComputedStyle(cards[cards.length - 1].parentElement!).opacity) };
    }, t0);
    runs.push({ tti, ...after });
    await p.back.press();
    await expect(p.page.locator('[role="dialog"]')).toHaveCount(0);
    await p.page.waitForTimeout(1000);
  }
  type K = 'tti' | 'max' | 'tbt' | 'all' | 'frames';
  const med = (k: K) => Math.round(runs.map((r) => r[k]).sort((x, y) => x - y)[2]);
  const all = (k: K) => runs.map((r) => Math.round(r[k])).join('/');
  report([
    `**Android News, 100 posts, CPU 4x, median of 5** · tap → first frame ${med('tti')} ms (${all('tti')}) · in the 3 s after: the longest task ${med('max')} ms (${all('max')}), blocking ${med('tbt')} ms (${all('tbt')}) · all 100 posts on the page ${med('all')} ms (${all('all')}) in ${med('frames')} frames (${all('frames')}) · the last post's opacity 0.3 s after scrolling to it: ${runs.map((r) => r.last).join('/')}`,
  ]);
  for (const r of runs) {
    expect(r.posts, 'every post drawn within 3 s').toBe(100);
    expect(r.last, 'the last post is there when scrolled to, not fading in on a delay').toBe(1);
  }
});

test.describe('a phone Telegram marks LOW', () => {
  test.use({ userAgent: 'Mozilla/5.0 (Linux; Android 11; SM-A125F Build/RP1A.200720.012; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/131.0.6778.135 Mobile Safari/537.36 Telegram-Android/11.5.3 (Samsung SM-A125F; Android 11; SDK 30; LOW)' });
  test('gets the light look: no live blur anywhere', async ({ open }) => {
    const p = await open('Ali');
    await expect(p.page.locator('html')).toHaveClass(/lowfx/);
    const blurred = await p.page.evaluate(() => [...document.querySelectorAll('*')].filter((el) => {
      const s = getComputedStyle(el);
      return (s.backdropFilter && s.backdropFilter !== 'none') || ((s as unknown as Record<string, string>).webkitBackdropFilter ?? 'none') !== 'none';
    }).length);
    expect(blurred, 'elements with a live blur on a LOW phone').toBe(0);
  });
});

// The Google Play banner (lib/play.ts, PlayBanner): nothing at the entry in Telegram for Android; after the person did
// something (a heart on a post) a small card stands in the Afisha; closed once, never again on this phone; its counts go
// in the anonymous totals. Pictures at 375 and 320 px in both themes: CI's artifact `android-alert`
test.describe('the Google Play banner', () => {
  const stats = (page: Page) => page.waitForRequest((r) => r.url().endsWith('/api/stats') && r.method() === 'POST');
  const flush = async (page: Page) => {
    const sent = stats(page);
    await page.evaluate(() => dispatchEvent(new Event('pagehide')));
    return JSON.parse((await sent).postData() ?? '{}') as Record<string, number>;
  };
  const tab = (page: Page, k: 'tab.afisha' | 'tab.forum') => page.locator('nav.nav').getByRole('button', { name: tr(k) }).click(); // "Forum, unread" with its dot
  /** something useful: a heart on a forum post, then back to the Afisha */
  const act = async (page: Page) => {
    await tab(page, 'tab.forum');
    const heart = page.locator('article', { hasText: 'Lost a black umbrella' }).getByRole('button', { name: new RegExp(`^${tr('fc.appHearts')}: `) });
    await heart.scrollIntoViewIfNeeded();
    await heart.click(); // the five come up; the heart is the first of them
    await page.getByRole('group', { name: tr('fc.reactChoose'), exact: true }).getByRole('button').first().click();
    await tab(page, 'tab.afisha');
  };
  const links = (page: Page) => page.evaluate(() => (window as unknown as { __tg: { events: [string, { url?: string }][] } }).__tg.events
    .filter(([type]) => type === 'web_app_open_link').map(([, d]) => d?.url ?? ''));

  test('not at entry; after an action it stands in the Afisha; closed once, never again', async ({ page, open }) => {
    test.setTimeout(120_000);
    await english(page);
    const p = await open('Ali', { moments: 'offers' });
    const banner = page.locator('.pb');
    await expect(p.page.locator('nav.nav')).toBeVisible();
    await page.waitForTimeout(8000); // the launch's moments have had their turn: no sheet, no banner
    await expect(page.getByRole('dialog').filter({ hasText: tr('andr.title') })).toHaveCount(0);
    await expect(banner).toHaveCount(0);

    await act(page);
    await expect(banner).toBeVisible({ timeout: 20_000 });
    await expect(banner).toContainText(tr('andr.row'));
    const shot = async (w: number, theme: string) => {
      await page.setViewportSize({ width: w, height: 812 });
      await page.waitForTimeout(700);
      // in the page's flow, clear of the tab bar: it covers neither the bar nor a button
      const [b, n] = [await banner.boundingBox(), await page.locator('nav.nav').boundingBox()];
      expect(b!.y + b!.height, `the banner ends above the tab bar at ${w} px`).toBeLessThanOrEqual(n!.y);
      await page.screenshot({ path: `e2e/results/play/banner-${w}-${theme}.png` });
    };
    await shot(375, 'dark');
    await shot(320, 'dark');
    await tgEvent(page, 'theme_changed', { theme_params: { bg_color: '#ffffff', text_color: '#000000' } });
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
    await shot(320, 'light');
    await shot(375, 'light');
    expect(await page.evaluate(() => localStorage.getItem('play.shown')), 'shown is not closed: no mark yet').toBeNull();

    await banner.getByRole('button', { name: tr('common.close'), exact: true }).click();
    await expect(banner).toHaveCount(0);
    expect(await page.evaluate(() => Number(localStorage.getItem('play.shown'))), 'the close is kept on this phone').toBeGreaterThan(0);
    const got = await flush(page);
    expect(got['andr.ban'], 'shown, counted').toBe(1);
    expect(got['andr.banx'], 'closed, counted').toBe(1);
    expect(got['andr.bango'], 'no tap').toBeUndefined();
    expect((await links(page)).some((u) => u.includes('play.google.com')), 'the cross opens nothing').toBe(false);

    await page.reload(); // the next launch: the same person does something again, and nothing comes
    await expect(p.page.locator('nav.nav')).toBeVisible();
    await act(page);
    await page.waitForTimeout(3000);
    await expect(banner).toHaveCount(0);
  });

  test('a phone that saw the old entry sheet gets no banner', async ({ page, open }) => {
    await english(page);
    await page.addInitScript(() => { try { localStorage.setItem('play.shown', '1765000000000'); } catch { /* storage blocked */ } });
    const p = await open('Ali', { moments: 'offers' });
    await expect(p.page.locator('nav.nav')).toBeVisible();
    await act(page);
    await page.waitForTimeout(3000);
    await expect(page.locator('.pb')).toHaveCount(0);
  });

  test('its tap opens the app on Google Play outside Telegram, counted, and ends it', async ({ page, open }) => {
    await english(page);
    const p = await open('Ali', { moments: 'offers' });
    await expect(p.page.locator('nav.nav')).toBeVisible();
    await act(page);
    const banner = page.locator('.pb');
    await expect(banner).toBeVisible({ timeout: 20_000 });
    await banner.getByText(tr('andr.banSub')).click();
    await expect(banner).toHaveCount(0);
    const urls = await links(page);
    expect(urls.some((u) => u.startsWith('https://play.google.com/store/apps/details?id=kz.sow.kbtu&referrer=') && u.includes('banner')), urls.join(' ')).toBe(true);
    const got = await flush(page);
    expect(got['andr.ban']).toBe(1);
    expect(got['andr.bango']).toBe(1);
    expect(got['andr.banx'], 'a tap is no close').toBeUndefined();
    expect(await page.evaluate(() => Number(localStorage.getItem('play.shown'))), 'gone for good').toBeGreaterThan(0);
  });

  // the sheet stays for whoever asks for it: the bot's link (and the floating button)
  test('the bot\'s link still opens the sheet, and its button goes to Google Play', async ({ page, open }) => {
    await english(page);
    await open('Ali', { path: '/?startapp=android' });
    const sheet = page.getByRole('dialog').filter({ hasText: tr('andr.title') });
    await expect(sheet).toBeVisible({ timeout: 20_000 });
    await sheet.getByRole('button', { name: tr('andr.go'), exact: true }).click();
    await expect(sheet).toHaveCount(0);
    const urls = await links(page);
    expect(urls.some((u) => u.startsWith('https://play.google.com/store/apps/details?id=kz.sow.kbtu&referrer=')), urls.join(' ')).toBe(true);
    const got = await flush(page);
    expect(got['andr.sheet']).toBe(1);
    expect(got['andr.go']).toBe(1);
    expect(got['andr.later'], 'a tap is no dismiss').toBeUndefined();
  });
});

// A student's first launch on a slow phone and network: an empty cache, the CPU 4x slower (this project) and slow 4G
// (150 ms round trip, 1.6 Mbit/s down). What the app downloads and runs before its first screen (the tab bar drawn),
// what it asks the API for in the first 6 s, and the same for the next launch from the browser's cache. The numbers go
// to the job summary; the budget below fails the run when the first screen asks for more (bytes as sent, brotli).
const SLOW = { firstKb: 360, firstRequests: 40, apiFirst6s: 30 }; // Dec 22: 337 KB, 30 requests, 24 calls (80 requests, 408 KB before the event sheet waited)
test('slow phone, slow network: bytes, requests and main thread before the first screen', async ({ page, open }) => {
  const cdp = await page.context().newCDPSession(page);
  await cdp.send('Network.enable');
  await cdp.send('Network.emulateNetworkConditions', { offline: false, latency: 150, downloadThroughput: 1_600_000 / 8, uploadThroughput: 750_000 / 8 });
  await page.addInitScript(() => {
    const w = window as unknown as { __long: number[]; __nav: number };
    w.__long = [];
    new PerformanceObserver((l) => { for (const e of l.getEntries()) w.__long.push(e.duration); }).observe({ type: 'longtask' });
    const tick = () => { if (document.querySelector('nav.nav')) w.__nav = performance.now(); else requestAnimationFrame(tick); };
    requestAnimationFrame(tick);
  });
  type Launch = { nav: number; first: { n: number; kb: number; own: string[] }; api: string[]; long: number; tbt: number; kb6: number };
  const measure = async (): Promise<Launch> => {
    await expect(page.locator('nav.nav')).toBeVisible({ timeout: 30_000 });
    await page.waitForTimeout(6000);
    return page.evaluate(() => {
      const w = window as unknown as { __long: number[]; __nav: number };
      const res = performance.getEntriesByType('resource') as PerformanceResourceTiming[];
      const nav = performance.getEntriesByType('navigation')[0] as PerformanceNavigationTiming;
      const before = res.filter((r) => r.startTime < w.__nav);
      const name = (r: PerformanceResourceTiming) => new URL(r.name).pathname.replace(/-[\w-]{8}\.(js|css|woff2)$/, '.$1');
      const kb = (rs: PerformanceResourceTiming[]) => Math.round((nav.transferSize + rs.reduce((s, r) => s + r.transferSize, 0)) / 1024);
      return {
        nav: Math.round(w.__nav),
        first: { n: before.length + 1, kb: kb(before), own: before.filter((r) => r.name.startsWith(location.origin)).map(name) },
        api: res.filter((r) => r.name.includes('/api/')).map((r) => `${name(r)} ${Math.round(r.startTime)}`),
        long: Math.round(w.__long.reduce((s, d) => s + d, 0)), tbt: Math.round(w.__long.reduce((s, d) => s + Math.max(0, d - 50), 0)),
        kb6: kb(res),
      };
    });
  };
  await open('Ali');
  const cold = await measure();
  await page.reload();
  const warm = await measure();
  const line = (what: string, l: Launch) => `${what}: first screen at ${l.nav} ms after ${l.first.n} requests, ${l.first.kb} KB · main thread in long tasks ${l.long} ms (blocking ${l.tbt} ms) · in 6 s: ${l.kb6} KB, ${l.api.length} API calls`;
  report([
    `**Slow phone (CPU 4x) on slow 4G (150 ms, 1.6 Mbit/s)**`, '', `- ${line('first launch', cold)}`, `- ${line('next launch (browser cache)', warm)}`,
    `- before the first screen: ${cold.first.own.join(', ')}`, `- API in the first 6 s (path, start ms): ${cold.api.join(', ')}`,
  ]);
  expect(cold.first.kb, `KB before the first screen (budget ${SLOW.firstKb})`).toBeLessThanOrEqual(SLOW.firstKb);
  expect(cold.first.n, `requests before the first screen (budget ${SLOW.firstRequests})`).toBeLessThanOrEqual(SLOW.firstRequests);
  expect(cold.api.length, `API calls in the first 6 s (budget ${SLOW.apiFirst6s})`).toBeLessThanOrEqual(SLOW.apiFirst6s);
});

// What the app does by itself in the first seconds after a cold launch, with nobody touching it, on a mid phone (Telegram's
// AVERAGE) and on a cheap one (LOW), the CPU 4x slower on an ordinary mobile network: requests, bytes, full-size pictures
// and long tasks in the first 5 s, and up to 15 s. Then what the warm-ups are for: the first tap on Profile and on the map.
const LOW_UA = 'Mozilla/5.0 (Linux; Android 11; SM-A125F Build/RP1A.200720.012; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/131.0.6778.135 Mobile Safari/537.36 Telegram-Android/11.5.3 (Samsung SM-A125F; Android 11; SDK 30; LOW)';
// Times differ by 20% from runner to runner: to compare two versions, build both on one and take turns, RUNS=3. The budget
// is on what doesn't: a cheap phone downloads no map unasked, and little else (Dec 24: 467 KB in 5 s, 1516 KB before).
const RUNS = Number(process.env.RUNS ?? 1); // cold launches; the numbers are their medians
const CHEAP_KB5 = 600;
for (const cheap of [false, true]) test.describe(cheap ? 'a cheap phone' : 'a mid phone', () => {
  if (cheap) test.use({ userAgent: LOW_UA });
  test('what nobody asked for, and the first taps', async ({ page, qa, open }) => {
    test.setTimeout(60_000 + RUNS * 60_000);
    // the club's news and events with pictures, as on production
    qa.sql(`INSERT INTO posts (org_id, author_id, title, body, photo_file_id, created_at)
        SELECT 1, 1, 'Club news ' || id, 'Bring friends.', id, CAST(strftime('%s', 'now') AS INTEGER) - id * 60 FROM files WHERE kind = 'event_photo' ORDER BY id LIMIT 8;
      INSERT INTO events (org_id, status, title, place, starts_at, ends_at, emoji, color, tint, seats, cover_file_id, created_by, created_at, updated_at, published_at)
        SELECT 1, 'published', 'Concert ' || id, 'Atrium', t + id * 86400, t + id * 86400 + 7200, 'microphone_3d', '#7A2253', '#5C193E', 60, id, 1, t, t, t
        FROM (SELECT id, CAST(strftime('%s', 'now') AS INTEGER) + 86400 AS t FROM files WHERE kind = 'event_photo' ORDER BY id DESC LIMIT 6);`);
    const cdp = await page.context().newCDPSession(page);
    await cdp.send('Network.enable');
    await cdp.send('Network.emulateNetworkConditions', { offline: false, latency: 60, downloadThroughput: 9_000_000 / 8, uploadThroughput: 3_000_000 / 8 });
    await english(page);
    await page.addInitScript(() => {
      performance.setResourceTimingBufferSize(2000);
      const w = window as unknown as { __tasks: { at: number; ms: number }[]; __nav: number };
      w.__tasks = [];
      new PerformanceObserver((l) => { for (const e of l.getEntries()) w.__tasks.push({ at: e.startTime, ms: e.duration }); }).observe({ type: 'longtask', buffered: true });
      const tick = () => { if (document.querySelector('nav.nav')) w.__nav = performance.now(); else requestAnimationFrame(tick); };
      requestAnimationFrame(tick);
    });
    const runs: Record<string, number>[] = [];
    let p!: Phone;
    for (let i = 0; i < RUNS; i++) {
      if (!i) {
        p = await open('Ali');
        p.allow(/\/api\/map\/rooms 404$/); // "free now" is off on this server (client.ts mapRooms)
        p.allow(/status of 404 \(Not Found\)$/);
      } else {
        await page.evaluate(() => localStorage.clear());
        await cdp.send('Network.clearBrowserCache');
        await page.reload();
      }
      await expect(page.locator('nav.nav')).toBeVisible({ timeout: 30_000 });
      await page.waitForFunction(() => performance.now() > 15_000, undefined, { timeout: 30_000 });
      const idle = await page.evaluate(() => {
        const w = window as unknown as { __tasks: { at: number; ms: number }[]; __nav: number };
        const res = performance.getEntriesByType('resource') as PerformanceResourceTiming[];
        const out: Record<string, number> = { screen: w.__nav };
        for (const s of [5, 15]) {
          const rs = res.filter((r) => r.startTime < s * 1000), ts = w.__tasks.filter((x) => x.at < s * 1000);
          const kb = (list: PerformanceResourceTiming[]) => list.reduce((n, r) => n + r.transferSize, 0) / 1024;
          out[`requests${s}`] = rs.length;
          out[`kb${s}`] = kb(rs);
          out[`mapKb${s}`] = kb(rs.filter((r) => /maplibre|CampusMap|\/map\//.test(r.name)));
          out[`fullPics${s}`] = rs.filter((r) => /\/media\/.*(?<!\.t)\.webp$/.test(r.name)).length;
          out[`long${s}`] = ts.reduce((n, x) => n + x.ms, 0);
          out[`blocking${s}`] = ts.reduce((n, x) => n + x.ms - 50, 0);
          out[`longest${s}`] = Math.max(0, ...ts.map((x) => x.ms));
        }
        return out;
      });
      // the first tap on a tab never opened: to the frame after its page is on the screen
      const tab = await page.locator('nav.nav').getByRole('button', { name: tr('tab.profile') }).evaluate((b: HTMLElement) => new Promise<number>((done) => {
        const t0 = performance.now();
        b.click();
        const tick = () => b.getAttribute('aria-current') === 'page' && document.querySelector('.tab.on .page')
          ? requestAnimationFrame(() => done(performance.now() - t0)) : requestAnimationFrame(tick);
        requestAnimationFrame(tick);
      }));
      await page.waitForTimeout(1000);
      // the map, out of the menu a finger has just opened: its first frame, then MapLibre's own tiles in place of the stand-in
      const item = await mapItem(page, tr('map.open'));
      await expect(item).toBeVisible();
      await page.waitForTimeout(500);
      const map = await item.evaluate((b: HTMLElement) => new Promise<{ mapFirst: number; mapLoaded: number }>((done) => {
        const t0 = performance.now();
        let first = 0;
        b.click();
        const tick = () => {
          if (!first && document.querySelector('.stage .first img')) first = performance.now() - t0;
          if (first && document.querySelector('.maplibregl-canvas') && !document.querySelector('.first .q')) done({ mapFirst: first, mapLoaded: performance.now() - t0 });
          else requestAnimationFrame(tick);
        };
        requestAnimationFrame(tick);
      }));
      runs.push({ ...idle, tab, ...map });
    }
    const med = (k: string) => Math.round(runs.map((r) => r[k]).sort((x, y) => x - y)[runs.length >> 1]);
    const span = (s: number) => `first ${s} s: ${med(`requests${s}`)} requests, ${med(`kb${s}`)} KB (the map ${med(`mapKb${s}`)} KB, full-size pictures ${med(`fullPics${s}`)}) · long tasks ${med(`long${s}`)} ms, blocking ${med(`blocking${s}`)} ms, the longest ${med(`longest${s}`)} ms`;
    report([
      `**${cheap ? 'Cheap phone (Telegram LOW)' : 'Mid phone (Telegram AVERAGE)'}, CPU 4x, 9 Mbit/s, untouched, median of ${RUNS}** · first screen ${med('screen')} ms`,
      '', `- ${span(5)}`, `- ${span(15)}`, `- first tap on Profile ${med('tab')} ms · on the map: first frame ${med('mapFirst')} ms, loaded ${med('mapLoaded')} ms`,
      `- every run: ${JSON.stringify(runs.map((r) => Object.fromEntries(Object.entries(r).map(([k, v]) => [k, Math.round(v)]))))}`,
    ]);
    if (!cheap) return;
    expect(med('mapKb15'), 'KB of the map on a cheap phone before anyone opened its menu').toBe(0);
    expect(med('kb5'), `KB in a cheap phone's first 5 s (budget ${CHEAP_KB5})`).toBeLessThanOrEqual(CHEAP_KB5);
  });
});
