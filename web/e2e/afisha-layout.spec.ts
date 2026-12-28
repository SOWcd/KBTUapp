// CI regression checks for the shared layout: real seeded pages in both shells, with explicit iPhone insets.
// Desktop Chromium cannot reproduce SpringBoard or Telegram's native webview; the fixture values are not phone measurements.
import type { Page } from '@playwright/test';
import { writeFileSync } from 'node:fs';
import { test, expect } from './fixtures';
import ru from '../src/lib/i18n/ru';
import type { EventCard } from '../src/lib/api';

const NOW = 1795582800; // A teaching Wednesday, shared by the browser and seeded server.
test.use({ qaArgs: ['--demo', '--clubs', '--now', String(NOW)] });
const DEMO = 'qa-demo-code-for-a-plain-browser-0123456789';
type FirstHero = { text: string; opacity: number; visible: boolean; titleBottom: number; wordsBottom: number; cardBottom: number; height: number };

async function measure(page: Page) {
  return page.evaluate(() => {
    const rect = (el: Element) => {
      const r = el.getBoundingClientRect();
      return { top: r.top, bottom: r.bottom, height: r.height, width: r.width };
    };
    const content = document.querySelector<HTMLElement>('.tab.home .page')!;
    // The current page groups use display:contents. Find its last rendered block, excluding the trailing spacer.
    const lastBlock = (el: Element): Element | null => {
      for (const child of [...el.children].reverse()) {
        if (child.classList.contains('tail')) continue;
        const css = getComputedStyle(child);
        if (css.display === 'none' || css.visibility === 'hidden') continue;
        if (css.display === 'contents') { const last = lastBlock(child); if (last) return last; }
        else if (child.getBoundingClientRect().height > 0) return child;
      }
      return null;
    };
    const last = lastBlock(content)!;
    const tokens = (el: Element) => {
      const css = getComputedStyle(el);
      return Object.fromEntries(['--safe-top', '--safe-bottom', '--tg-head', '--bottom', '--nav-h',
        '--island-clearance', '--app-h', '--tg-viewport-stable-height'].map((key) => [key, css.getPropertyValue(key)]));
    };
    const probe = document.createElement('div');
    probe.style.cssText = 'position:fixed;visibility:hidden;pointer-events:none;height:env(safe-area-inset-bottom,0px);width:env(safe-area-inset-top,0px)';
    document.body.append(probe);
    const envInsets = { top: probe.getBoundingClientRect().width, bottom: probe.getBoundingClientRect().height };
    probe.remove();
    const vv = visualViewport;
    const tg = (window as unknown as { Telegram?: { WebApp?: {
      viewportStableHeight: number; safeAreaInset: unknown; contentSafeAreaInset: unknown;
    } } }).Telegram?.WebApp;
    return {
      root: rect(document.getElementById('app')!), bar: rect(document.querySelector('nav.nav')!),
      content: { ...rect(content), paddingBottom: getComputedStyle(content).paddingBottom,
        scrollTop: content.scrollTop, scrollHeight: content.scrollHeight, clientHeight: content.clientHeight },
      last: { ...rect(last), tag: last.tagName, className: last.className },
      heroes: rect(content.querySelector('.t26 .heroes')!), envInsets,
      rootTokens: tokens(document.documentElement), cardTokens: tokens(content.querySelector('.ds')!),
      innerHeight, visualViewport: vv ? { height: vv.height, width: vv.width, offsetTop: vv.offsetTop, scale: vv.scale } : null,
      telegram: document.documentElement.hasAttribute('data-web') ? null : {
        viewportStableHeight: tg?.viewportStableHeight, safeAreaInset: tg?.safeAreaInset, contentSafeAreaInset: tg?.contentSafeAreaInset,
      },
    };
  });
}

test.beforeEach(async ({ page, qa, open }, info) => {
  await page.clock.install({ time: NOW * 1000 });
  const standalone = info.project.name.startsWith('standalone-');
  const theme = info.project.metadata.theme as string;
  qa.sql(`INSERT INTO posts (org_id, author_id, title, body, created_at)
    SELECT id, 1, 'Club news', 'Rehearsal moves to the Atrium this week, bring friends.', ${NOW} - id * 60
    FROM orgs WHERE kind = 'club' AND official = 1 ORDER BY id LIMIT 2;
    INSERT OR IGNORE INTO subscriptions (user_id, org_id, created_at) SELECT 2, org_id, ${NOW} FROM posts;`); // Ali's circles: clubs he follows
  await page.addInitScript(({ standalone, theme }) => {
    if (location.protocol === 'about:') return; // about:blank between sign-ins has no storage: reading it logs an error
    for (const key of ['kb-install', 'kb-open', 'kb-push-offered']) localStorage.setItem(key, '1');
    localStorage.setItem('kb-theme', theme);
    localStorage.setItem('kb-lang', 'ru');
    // Read the first attached card before its first paint; waiting for boot/animations would miss an empty entrance.
    const observer = new MutationObserver(() => {
      const card = document.querySelector<HTMLElement>('.tab.home.on .hc');
      const words = card?.querySelector<HTMLElement>('.words');
      const title = words?.querySelector<HTMLElement>('.title');
      if (!card || !words || !title) return;
      let opacity = 1, visible = true;
      // The shell fades as a whole; the card's text must not have a separate delayed entrance inside it.
      for (let el: HTMLElement | null = words; el && !el.classList.contains('tab'); el = el.parentElement) {
        const css = getComputedStyle(el);
        opacity *= Number(css.opacity);
        visible &&= css.visibility !== 'hidden' && css.display !== 'none';
      }
      const box = card.getBoundingClientRect();
      (window as unknown as { firstHero: FirstHero }).firstHero = {
        text: title.textContent ?? '', opacity, visible, titleBottom: title.getBoundingClientRect().bottom,
        wordsBottom: words.getBoundingClientRect().bottom, cardBottom: box.bottom, height: box.height,
      };
      observer.disconnect();
    });
    observer.observe(document, { childList: true, subtree: true, attributes: true, attributeFilter: ['class'] });
    if (!standalone) return;
    Object.defineProperty(navigator, 'standalone', { value: true });
    const media = matchMedia.bind(window);
    window.matchMedia = (query) => {
      const result = media(query);
      if (query === '(display-mode: standalone)') Object.defineProperty(result, 'matches', { value: true });
      return result;
    };
    document.addEventListener('DOMContentLoaded', () => {
      const style = document.createElement('style');
      style.textContent = ':root[data-web]{--safe-top:47px;--safe-bottom:34px}';
      document.head.append(style);
    });
  }, { standalone, theme });
  await page.bringToFront();
  if (standalone) {
    expect((await page.request.get(`${qa.url}/play-demo?k=${DEMO}`, { maxRedirects: 0 })).status()).toBe(303);
    // The demo guest has no timetable. Point this test's cookie session at QA's made-up student Ali.
    qa.sql(`UPDATE web_sessions SET user_id = 2 WHERE user_id IN (SELECT id FROM users WHERE tg_id = ${2 ** 52})`);
    expect((await page.request.get(`${qa.url}/api/me`, { headers: { 'X-KBTU': '1' } })).ok()).toBe(true);
    qa.sql('UPDATE achievement_levels SET seen = level WHERE user_id = 2');
    // A web session asks for Microsoft confirmation once (App: LoginSheet); Ali has done it, so no sheet covers the page.
    qa.sql("UPDATE students SET ms_oid = 'qa-ali' WHERE user_id = 2");
    await page.goto(qa.url);
  } else {
    await open('Ali', { platform: 'ios' });
    await page.evaluate(() => {
      const receive = (window as unknown as { Telegram: { WebView: { receiveEvent: (type: string, data: unknown) => void } } }).Telegram.WebView.receiveEvent;
      receive('viewport_changed', { height: innerHeight, is_state_stable: true, is_expanded: true });
      receive('safe_area_changed', { top: 47, bottom: 20, left: 0, right: 0 });
      receive('content_safe_area_changed', { top: 56, bottom: 0, left: 0, right: 0 });
    });
  }
  await expect(page.locator('#boot')).toHaveCount(0);
  await expect(page.locator('.t26 .heroes')).toBeVisible();
  await expect(page.locator('.row.top .s:not(.more)').first()).toBeVisible();
  await expect(page.locator('nav.nav')).toBeVisible();
  await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
  await expect.poll(() => page.evaluate(() => document.visibilityState)).toBe('visible');
});

test('Afisha clears the bottom bar and has only organisation circles', async ({ page }, info) => {
  const top = await measure(page);
  await page.screenshot({ path: info.outputPath('afisha-top.png') });
  // Reach the real end even when content-visibility resolves the lower sections during the scroll.
  const content = page.locator('.tab.home .page');
  await expect.poll(async () => {
    await content.evaluate((el) => { el.scrollTop = el.scrollHeight; });
    return content.evaluate((el) => el.scrollHeight - el.clientHeight - el.scrollTop);
  }).toBeLessThanOrEqual(1);
  // Let content-visibility finish laying out the final blocks, then assert their actual geometry.
  await expect.poll(async () => {
    await content.evaluate((el) => { el.scrollTop = el.scrollHeight; });
    const end = await measure(page);
    return end.last.bottom - end.bar.top;
  }).toBeLessThanOrEqual(0);
  const end = await measure(page);
  await page.screenshot({ path: info.outputPath('afisha-end.png') });
  writeFileSync(info.outputPath('afisha-geometry.json'), JSON.stringify({ project: info.project.name, top, end }, null, 2));
  expect.soft(top.heroes.height, 'hero stays within 55% of the viewport').toBeLessThanOrEqual(page.viewportSize()!.height * 0.55 + 1);
  if (page.viewportSize()!.width === 375) {
    expect.soft(top.heroes.bottom, 'the first card and its action fit above the bar at 375 px').toBeLessThanOrEqual(top.bar.top);
  }
  expect(Number.parseFloat(end.content.paddingBottom), 'shared padding reserves the bar and its full safe-area offset')
    .toBeGreaterThanOrEqual(end.root.bottom - end.bar.top);
  expect.soft(end.last.bottom, 'the last Afisha block clears the bottom bar at the end of the scroll').toBeLessThanOrEqual(end.bar.top);
  await expect.soft(page.locator('.row.top [data-more]'), 'no More circle in either shell').toHaveCount(0);
});

test('Hero text is present on the first frame, within the capped card', async ({ page }, info) => {
  const first = await page.evaluate(() => (window as unknown as { firstHero: FirstHero }).firstHero);
  await info.attach('first-hero.json', { body: JSON.stringify(first), contentType: 'application/json' });
  expect(first.text.trim()).not.toBe('');
  expect(first.opacity).toBe(1);
  expect(first.visible).toBe(true);
  expect(first.height).toBeGreaterThan(0);
  expect(first.height).toBeLessThanOrEqual(page.viewportSize()!.height * 0.55 + 1);
  expect(first.titleBottom).toBeLessThanOrEqual(first.cardBottom);
  expect(first.wordsBottom).toBeLessThanOrEqual(first.cardBottom);
});

test('Hero keeps its picks, fills upcoming covers up to eight and lights only the current dot', async ({ page }) => {
  // Keep the seeded club news as the non-event pick, independent of the forum's background refresh.
  await page.route((u) => u.pathname === '/api/forum-posts/feed/page', (route) => route.fulfill({ json: { posts: [], cursor: null } }));
  const cover = { url: 'fx/hero-cap.svg', thumb: 'fx/hero-cap.svg', w: 900, h: 1200, blur: '', color: '#303030' };
  await page.route((u) => u.pathname.endsWith('/fx/hero-cap.svg'), (route) => route.fulfill({
    contentType: 'image/svg+xml', body: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 1200"><rect width="900" height="1200" fill="#303030"/></svg>',
  }));
  let count = 3;
  await page.route((u) => u.pathname === '/api/events', async (route) => {
    const response = await route.fetch();
    const [base] = await response.json() as EventCard[];
    const event = (id: number, more: Partial<EventCard> = {}) => ({ ...base, id, title: `Hero cap ${id}`, i18n: undefined, orig: undefined,
      status: 'published', startsAt: NOW + id * 3600, endsAt: NOW + (id + 1) * 3600, cover, video: null, my: null, friends: [], taken: 1,
      ...more });
    await route.fulfill({ response, json: [
      ...Array.from({ length: count }, (_, i) => event(i + 1)),
      event(20, { startsAt: NOW + 9000, cover: null }),
      event(21, { startsAt: NOW + 9000, status: 'draft' }),
      event(22, { startsAt: NOW + 9000, status: 'cancelled' }),
      event(23, { startsAt: NOW - 7200, endsAt: NOW - 3600 }),
    ] });
  });
  const titles = page.locator('.t26 .heroes .title');
  const reload = async () => {
    // Warm the launch copy with this event count and the club news first. A response arriving after the
    // carousel is shown must not add cards; one-event-once.spec.ts checks that separate arrival case.
    await page.reload();
    await page.bringToFront();
    await expect.poll(() => page.evaluate((count) => {
      const key = Object.keys(localStorage).find((k) => k.endsWith('snapshot'));
      if (!key) return false;
      const snapshot = JSON.parse(localStorage.getItem(key)!).value;
      return snapshot.events.filter((e: { title: string }) => e.title.startsWith('Hero cap ')).length === count + 4
        && snapshot.news?.posts.some((p: { title: string }) => p.title === 'Club news');
    }, count)).toBe(true);
    await page.evaluate(() => localStorage.removeItem('kbtu.hero'));
    await page.reload();
    await page.bringToFront();
    await expect(titles.first()).toHaveText('Hero cap 1');
    await expect(titles.filter({ hasText: /^Club news$/ }).first()).toBeAttached();
  };
  await reload();
  const first = (await titles.allTextContents()).slice(0, 3);
  const expected = (n: number) => [...first, ...Array.from({ length: n }, (_, i) => `Hero cap ${i + 1}`).filter((s) => !first.includes(s))].slice(0, 8);
  await expect(titles).toHaveText(expected(3));
  count = 9;
  await reload();
  await expect(titles).toHaveText(expected(9));
  await expect(titles).toHaveCount(8);
  const dots = page.locator('.t26 .dots i');
  await expect(dots).toHaveCount(8);
  for (const index of [0, 3, 7, 0]) {
    await page.locator('.t26 .heroes').evaluate((el, i) => {
      const slots = el.querySelectorAll<HTMLElement>('.slot');
      el.scrollTo({ left: i * (slots[1].offsetLeft - slots[0].offsetLeft), behavior: 'instant' });
    }, index);
    await expect(page.locator('.t26 .dots i.on')).toHaveCount(1);
    await expect(dots.nth(index)).toHaveClass(/\bon\b/);
    await expect(titles).toHaveText(expected(9)); // recording a show must not reshuffle the expanded rail
    await expect.poll(async () => {
      const shades = await dots.evaluateAll((els) => els.map((el) => getComputedStyle(el).backgroundColor));
      return shades.filter((s) => s === shades[index]).length;
    }).toBe(1);
  }
});

test('Classes switch hides and restores classes independently of event filters', async ({ page, qa }, info) => {
  const toggle = page.getByRole('switch', { name: ru['list.classes'], exact: true });
  const rows = page.locator('.day .cl');
  const events = page.locator('.day .row:not(.cl)');
  await expect(toggle).toBeChecked();
  await expect(rows.first()).toBeAttached();
  await expect(events.first()).toBeAttached();
  const count = await events.count();
  await toggle.scrollIntoViewIfNeeded();
  const heading = (await page.getByRole('heading', { name: ru['list.title'], exact: true }).boundingBox())!;
  const control = (await toggle.locator('..').boundingBox())!;
  const filter = (await page.getByRole('button', { name: ru['list.f.label'], exact: true }).boundingBox())!;
  expect(control.x).toBeGreaterThanOrEqual(heading.x + heading.width);
  expect(control.x + control.width).toBeLessThanOrEqual(filter.x);
  expect(Math.abs(control.y + control.height / 2 - filter.y - filter.height / 2)).toBeLessThanOrEqual(1);
  await toggle.uncheck();
  await expect(toggle).not.toBeChecked();
  await expect(rows).toHaveCount(0);
  await expect(events).toHaveCount(count);
  await page.getByRole('button', { name: ru['list.f.label'], exact: true }).click();
  const filters = page.getByRole('dialog');
  await expect(filters).toBeVisible();
  await expect(filters.getByText(ru['list.classes'], { exact: true })).toHaveCount(0);
  await page.reload();
  await expect(toggle).not.toBeChecked();
  await expect(rows).toHaveCount(0);
  if (!info.project.name.startsWith('standalone-')) {
    // the links differ only after '#': a fresh document each time, or the app stays signed in as the last person
    await page.goto('about:blank');
    await page.goto(qa.link('Bota'));
    await expect(page.getByRole('heading', { name: ru['list.title'], exact: true })).toBeVisible();
    await expect(toggle).toHaveCount(0); // no timetable of hers in the seed: no classes switch at all
    await page.goto('about:blank');
    await page.goto(qa.link('Ali'));
    await expect(toggle).not.toBeChecked();
  }
  await toggle.check();
  await expect(rows.first()).toBeAttached();
  await expect(events).toHaveCount(count);
});
