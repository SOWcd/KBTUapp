// The launch has no seam: from the Afisha's first shown frame nothing on the screen moves, resizes or leaves because an
// answer landed late. Each launch request is held back in turn, with the last copy on the phone and without one; the
// hero goes from one card to several; an event called off since the copy leaves. Chromium's own layout-shift records
// say what moved (an element that moved under 3 px is not recorded). The films (results/start-seam/*.webm, 375 px): a
// cold start with slow answers, without a copy and then on it, for a person to look at.
import type { Page } from '@playwright/test';
import { mkdirSync, writeFileSync } from 'node:fs';
import { test, expect, reload } from './fixtures';
import ru from '../src/lib/i18n/ru';
import type { ChannelFeedPage, EventCard } from '../src/lib/api';

test.use({ qaArgs: ['--demo'] });
const DEMO = 'qa-demo-code-for-a-plain-browser-0123456789', ALI = 2;
const HOLD = 600; // a held answer comes this much after it was asked for: after every other one, inside the splash's own limit
const OUT = 'e2e/results/start-seam';

type Shift = { at: number; value: number; what: string[] };
type Launch = { shifts: Shift[]; first: number; out: number; shown: number; gone: number; cover: number };
type Box = { card: number[]; dots: number[]; next: number | null; cards: number };

// the launch's reads, by name; a test fails if one of them is no longer asked for (a renamed route)
const READS: [string, (u: URL) => boolean][] = [
  ['me', (u) => u.pathname === '/api/me'],
  ['events', (u) => u.pathname === '/api/events'],
  ['orgs', (u) => u.pathname === '/api/orgs'],
  ['schedule', (u) => u.pathname === '/api/me/schedule'],
  ['posts', (u) => u.pathname === '/api/posts' && u.searchParams.get('scope') === 'all'],
  ['news', (u) => u.pathname === '/api/posts' && u.searchParams.get('scope') !== 'all'],
  ['castings', (u) => u.pathname === '/api/castings'],
  ['past', (u) => u.pathname === '/api/events/past'],
  ['forum', (u) => u.pathname === '/api/forum-posts/feed/page'],
  ['chats', (u) => u.pathname === '/api/chats'],
];
type Wire = { last?: string; slow?: number; one?: boolean; cancel?: () => string | undefined };

/** The launch's answers as this test wants them: `last` held back, all of them `slow`, the day cut down to `one` card,
 *  an event called off. The forum's feed always has a post warm enough for the hero: the card that used to come late. */
async function wire(page: Page, w: Wire) {
  const seen = new Set<string>();
  await page.route('**/api/**', async (route) => {
    const u = new URL(route.request().url()), name = READS.find(([, is]) => is(u))?.[0];
    if (route.request().method() !== 'GET' || !name) return route.fallback();
    seen.add(name);
    if (w.slow) await new Promise((r) => setTimeout(r, w.slow));
    if (name === w.last) await new Promise((r) => setTimeout(r, HOLD));
    const now = Date.now() / 1000;
    const patch = name === 'forum' ? (page: ChannelFeedPage) => {
      const p = page.posts.find((x) => x.status === 'live');
      if (p) { p.hearts = 9; p.at = now - 600; }
      return page;
    } : name === 'events' && (w.one || w.cancel?.()) ? (events: EventCard[]) => {
      const off = w.cancel?.();
      for (const e of events) if (e.title === off) e.status = 'cancelled';
      return w.one ? events.filter((e) => e.status === 'published' && e.startsAt > now).slice(0, 1) : events;
    } : (w.one || w.cancel) && (name === 'news' || name === 'schedule') ? () => [] : null;
    if (!patch) return route.fallback();
    try {
      const response = await route.fetch();
      await route.fulfill({ response, json: patch(await response.json()) });
    } catch { /* the page left meanwhile */ }
  });
  return seen;
}

async function record(page: Page) {
  await page.addInitScript(() => {
    const rec: Launch = { shifts: [], first: 0, out: 0, shown: 0, gone: 0, cover: 0 };
    (window as unknown as { launch: Launch }).launch = rec;
    const box = (r?: DOMRectReadOnly) => (r ? [r.x, r.y, r.width, r.height].map(Math.round).join(',') : '');
    const name = (n: Node | null) => (n instanceof Element ? `${n.tagName.toLowerCase()}.${[...n.classList].join('.')}` : String(n?.nodeName));
    try {
      new PerformanceObserver((list) => {
        for (const e of list.getEntries() as unknown as { startTime: number; value: number; hadRecentInput: boolean;
          sources?: { node: Node | null; previousRect: DOMRectReadOnly; currentRect: DOMRectReadOnly }[] }[]) {
          // (the capsule grows on purpose 2.5 s in, into the room Telegram's own button gives up: not an answer landing)
          const what = (e.sources ?? []).filter((s) => !(s.node instanceof Element && s.node.matches('.cap')))
            .map((s) => `${name(s.node)} ${box(s.previousRect)} -> ${box(s.currentRect)}`);
          if (!e.hadRecentInput && (what.length || !e.sources?.length)) rec.shifts.push({ at: e.startTime, value: e.value, what });
        }
      }).observe({ type: 'layout-shift', buffered: true });
    } catch { /* not Chromium: nothing recorded, the test says so */ }
    const look = () => {
      const now = performance.now(), boot = document.getElementById('boot');
      const up = !!boot && getComputedStyle(boot).display !== 'none';
      if (up && !rec.first) rec.first = now;
      if (up && !rec.out && boot?.classList.contains('o')) rec.out = now;
      if (rec.first && !up && !rec.gone) rec.gone = now;
      // shown: the Afisha's own content is on the page and the splash no longer covers it whole
      if (!rec.shown && document.querySelector('.tab.home .t26') && (!up || boot?.classList.contains('o'))) rec.shown = now;
      const img = document.querySelector<HTMLImageElement>('.tab.home .t26 .heroes img');
      if (!rec.cover && img?.complete && img.naturalWidth) rec.cover = now;
      requestAnimationFrame(look);
    };
    requestAnimationFrame(look);
  });
}
const launch = (page: Page) => page.evaluate(() => (window as unknown as { launch: Launch }).launch);
/** the hero's first card, the dots' room and where the block under them begins */
const hero = (page: Page): Promise<Box> => page.evaluate(() => {
  const r = (el: Element | null) => { const b = el?.getBoundingClientRect(); return b ? [b.x, b.y, b.width, b.height].map(Math.round) : []; };
  const t = document.querySelector('.tab.home .t26')!, dots = t.querySelector('.dots');
  return { card: r(t.querySelector('.heroes > .slot')), dots: r(dots), next: dots?.nextElementSibling ? r(dots.nextElementSibling)[1] : null,
    cards: t.querySelectorAll('.heroes > .slot').length };
});

/** The launch over: every read asked for and answered, and time for whatever would still pop in. Then what moved. */
async function moved(page: Page, seen: Set<string>): Promise<Shift[]> {
  await page.waitForFunction(() => (window as unknown as { launch: Launch }).launch.shown > 0, null, { timeout: 30_000 });
  await expect.poll(() => READS.map(([n]) => n).filter((n) => !seen.has(n)), { timeout: 20_000, message: 'every launch read is asked for' }).toEqual([]);
  await page.waitForTimeout(HOLD + 1500);
  const l = await launch(page);
  expect(await page.evaluate(() => PerformanceObserver.supportedEntryTypes.includes('layout-shift')), 'this browser records layout shifts').toBe(true);
  return l.shifts.filter((s) => s.at > l.shown + 1 && s.value > 0);
}
const kept = (page: Page) => expect.poll(() => page.evaluate(() => Object.keys(localStorage).some((k) => k.endsWith(':snapshot')))).toBe(true);

for (const copy of [false, true]) {
  for (const [last] of READS) {
    test(`nothing moves after the first frame: ${last} answers last, ${copy ? 'on the last copy' : 'no copy'}`, async ({ page, open }, info) => {
      test.skip(info.project.name.includes('320'), 'one width for the reads in turn; the hero itself is checked at both');
      await record(page);
      const seen = await wire(page, { last });
      await page.bringToFront();
      await open('Ali', { platform: 'ios' });
      if (copy) { await kept(page); await moved(page, seen); seen.clear(); await reload(page); }
      const shifts = await moved(page, seen), l = await launch(page);
      // (when it fails: the splash's own times and when each read was answered, to tell a late answer from a late draw)
      const reads = await page.evaluate(() => performance.getEntriesByType('resource').filter((e) => e.name.includes('/api/'))
        .map((e) => `${Math.round(e.startTime)}-${Math.round((e as PerformanceResourceTiming).responseEnd)} ${new URL(e.name).pathname}${new URL(e.name).search}`));
      expect(shifts, JSON.stringify({ splash: Math.round(l.first), leaves: Math.round(l.out), shown: Math.round(l.shown), reads })).toEqual([]);
    });
  }

  test(`one card, then the forum's: the hero holds its box, ${copy ? 'on the last copy' : 'no copy'}`, async ({ page, open }) => {
    await record(page);
    const seen = await wire(page, { one: true, last: 'forum' });
    await page.bringToFront();
    await open('Ali', { platform: 'ios' });
    if (copy) { await kept(page); await moved(page, seen); seen.clear(); await reload(page); }
    await page.waitForFunction(() => !!document.querySelector('.tab.home .t26 .heroes > .slot'));
    const before = await hero(page);
    expect(before.cards).toBe(1);
    expect(await moved(page, seen)).toEqual([]);
    expect(await hero(page), 'the late card changes nothing in view').toEqual(before);
    // out of sight the new set goes in: the same box for the first card, the same room for the dots
    const tab = (k: 'tab.forum' | 'tab.afisha') => page.locator('nav').getByRole('button', { name: new RegExp(`^${ru[k]}`) });
    await tab('tab.forum').click();
    await expect(tab('tab.forum')).toHaveAttribute('aria-current', 'page');
    await tab('tab.afisha').click();
    await expect(page.locator('.tab.home .t26 .heroes > .slot')).toHaveCount(2);
    await expect.poll(() => hero(page)).toEqual({ ...before, cards: 2 });
  });
}

// (a shift within half a second of a tap is the tap's own answer and is not recorded: what is left came in late)
test('the first open of every other tab: nothing comes in after the tap has been answered', async ({ page, open }) => {
  await record(page);
  const seen = await wire(page, {});
  await page.bringToFront();
  await open('Ali', { platform: 'ios' });
  await moved(page, seen);
  const tabs = page.locator('nav').getByRole('button'), late: Record<string, Shift[]> = {};
  for (let i = 1; i < await tabs.count(); i++) {
    const from = await page.evaluate(() => performance.now());
    await tabs.nth(i).click();
    await page.waitForTimeout(1500);
    const here = (await launch(page)).shifts.filter((s) => s.at > from && s.value > 0);
    if (here.length) late[(await tabs.nth(i).textContent()) ?? String(i)] = here;
  }
  expect(late).toEqual({});
});

test('an event called off since the last copy leaves the hero', async ({ page, open }) => {
  await record(page);
  let off: string | undefined;
  const seen = await wire(page, { cancel: () => off });
  await page.bringToFront();
  await open('Ali', { platform: 'ios' });
  await kept(page);
  await moved(page, seen);
  const lead = page.locator('.tab.home .t26 .heroes > .slot').first().locator('.title');
  off = (await lead.textContent())!;
  expect(off).toBeTruthy();
  await reload(page);
  await expect(page.locator('.tab.home .t26 .heroes .title').filter({ hasText: off })).toHaveCount(0);
  await expect(page.locator('.tab.home .t26 .heroes .title').first(), 'the next pick takes its place').toBeVisible();
});

// a film of every run in this file (it may only be asked for at the top of a file); the films below are the ones kept
test.use({ video: { mode: 'on', size: { width: 375, height: 812 } } });

// ---- the films: a browser's session (the home-screen app's way in, with the opening screen), slow answers
test.describe('film', () => {
  // system: the phone's own theme when it is not the app's (the launch picture is the phone's: black, then a light app)
  for (const system of [undefined, 'dark'] as const) {
    test(`a cold start with slow answers${system ? `, the phone ${system} and the app light` : ''}`, async ({ page, qa }, info) => {
      const theme = info.project.metadata.theme as string;
      test.skip(!info.project.name.includes('375') || (!!system && theme !== 'light'), 'one width, and the mixed start once');
      if (system) await page.emulateMedia({ colorScheme: system });
      await record(page);
      await page.addInitScript((theme) => {
        for (const [k, v] of [['kb-theme', theme], ['kb-open', '1'], ['kb-install', '1'], ['kb-push-offered', '1']]) localStorage.setItem(k, v);
      }, theme);
      expect((await page.request.get(`${qa.url}/play-demo?k=${DEMO}`, { maxRedirects: 0 })).status()).toBe(303);
      // the cookie's session is Ali's (the demo account gets no lists and keeps no copy)
      qa.sql(`UPDATE web_sessions SET user_id = ${ALI}`);
      const me = await (await page.request.get(`${qa.url}/api/me`, { headers: { 'X-KBTU': '1' } })).json();
      const mine = { ...me, demo: false, unlocked: [], student: { studentId: '23B030000', firstName: 'Ali', lastName: 'N', course: 3, school: 'fit', ...me.student, ms: true, manual: false } };
      await page.route(/\/api\/me(?:\?|$)/, async (route) => { await new Promise((r) => setTimeout(r, 350)); await route.fulfill({ json: mine }); });
      const seen = await wire(page, { slow: 350 });
      seen.add('me'); seen.add('chats'); // answered above; a browser's session asks for the chats with the Clubs tab
      await page.bringToFront();
      const times: Record<string, Launch> = {}, shifts: Record<string, Shift[]> = {};
      for (const run of ['no copy', 'on the copy']) {
        if (run === 'no copy') await page.goto(qa.url); else { await kept(page); seen.clear(); seen.add('me'); seen.add('chats'); await page.reload(); }
        shifts[run] = await moved(page, seen);
        times[run] = await launch(page);
      }
      const name = `${info.project.name}${system ? `-phone-${system}` : ''}`;
      const ms = Object.fromEntries(Object.entries(times).map(([run, l]) => [run, { splash: Math.round(l.first), leaves: Math.round(l.out), afisha: Math.round(l.shown), cover: Math.round(l.cover), gone: Math.round(l.gone) }]));
      console.log(`START ${name} ${JSON.stringify(ms)}`); // ms since the navigation began: the splash's first frame, its leaving, the Afisha shown, its cover in, the splash gone
      mkdirSync(OUT, { recursive: true });
      writeFileSync(`${OUT}/${name}.json`, JSON.stringify({ ms, shifts }, null, 1));
      const video = page.video();
      await page.close();
      await video?.saveAs(`${OUT}/${name}.webm`);
      // On the copy nothing moves. Without one the splash lets go at its limit when these slow answers chain past it (a
      // fast start over a whole one), so what then came in is in the json for a person, and the reads in turn above judge it.
      expect(shifts['on the copy']).toEqual([]);
    });
  }
});
