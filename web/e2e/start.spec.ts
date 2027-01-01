import { readFileSync } from 'node:fs';
import type { Page } from '@playwright/test';
import { test, expect, reload } from './fixtures';
import ru from '../src/lib/i18n/ru';
import type { EventCard, Me, Post } from '../src/lib/api';

test('launch reads followed-club news once after the Afisha', async ({ open, page }) => {
  let release!: () => void;
  const held = new Promise<void>((resolve) => { release = resolve; });
  await page.route((u) => u.pathname === '/api/events', async (route) => { await held; await route.continue(); });
  let subs = 0;
  page.on('request', (r) => {
    const u = new URL(r.url());
    if (u.pathname === '/api/posts' && u.searchParams.get('scope') === 'subs') subs++;
  });
  await page.bringToFront();
  try {
    await open('Ali', { platform: 'ios' });
    await expect(page.locator('#boot')).toHaveCount(0);
    expect(subs).toBe(0);
    const mine = page.waitForResponse((r) => new URL(r.url()).pathname === '/api/friends');
    release();
    await mine;
    await expect.poll(() => subs).toBe(1);
  } finally { release(); }
});

async function waitForCopy(page: Page, field: 'ratings' | 'scheduleReady') {
  await expect.poll(() => page.evaluate((key) => Object.keys(localStorage).some((k) => {
    if (!k.endsWith(':snapshot')) return false;
    const value = JSON.parse(localStorage.getItem(k)!).value;
    return key === 'ratings' ? value.ratings?.some((e: { title: string }) => e.title === 'Karaoke night') : value.scheduleReady === true;
  }), field)).toBe(true);
}

test('the timetable prompt is already on the saved launch with an empty timetable', async ({ open, page, qa }) => {
  qa.sql('DELETE FROM schedule_classes WHERE user_id = 2');
  await open('Ali', { platform: 'ios' });
  const prompt = page.getByText(ru['sched.cardTitle'], { exact: true });
  await expect(prompt).toBeVisible();
  await waitForCopy(page, 'scheduleReady');
  let release!: () => void;
  const held = new Promise<void>((resolve) => { release = resolve; });
  await page.route('**/api/me/schedule', async (route) => { await held; await route.continue(); });
  try {
    await reload(page);
    await expect(prompt).toBeVisible();
  } finally { release(); }
});

test('the rating prompt is already on the saved launch while both past lists are held', async ({ open, page }) => {
  await open('Ali', { platform: 'ios' });
  const prompt = page.locator('.tab.home .rate').getByText('Karaoke night', { exact: true });
  await expect(prompt).toBeVisible();
  await waitForCopy(page, 'ratings');
  let release!: () => void;
  const held = new Promise<void>((resolve) => { release = resolve; });
  await page.route((u) => u.pathname === '/api/events/past', async (route) => { await held; await route.continue(); });
  try {
    await reload(page);
    await expect(prompt).toBeVisible();
  } finally { release(); }
});

test('posting in a new Gallery month keeps the existing thumbnail nodes', async ({ open, page, qa }) => {
  qa.sql(`UPDATE files SET created_at = 1704067200 WHERE kind = 'event_photo';
    UPDATE gallery_photos SET created_at = 1704067200;
    INSERT INTO gallery_consents (user_id, version, allowed, at) VALUES (2, 'place1', 0, 1704067200);`);
  await open('Ali', { platform: 'ios' });
  await page.getByRole('button', { name: ru['gallery.title'], exact: true }).first().click();
  const wall = page.getByRole('region', { name: ru['gallery.title'], exact: true }).locator('.sq.wall');
  const older = wall.locator('img').first();
  await expect(older).toBeAttached();
  await expect(wall).toHaveCount(1);
  const thumbnail = (await older.elementHandle())!;
  await expect(page.getByRole('button', { name: ru['album.addMine'], exact: true })).toBeVisible();
  await page.locator('input[type=file][multiple]').setInputFiles({ name: 'example.png', mimeType: 'image/png',
    buffer: readFileSync(new URL('../public/icon-512.png', import.meta.url)) });
  await expect(wall).toHaveCount(2);
  await expect(wall.first().locator('.c.mine:not(.wait)')).toBeAttached();
  expect(await thumbnail.evaluate((el) => el.isConnected)).toBe(true);
});


for (const action of ['rate', 'dismiss']) for (const rated of [false, true]) test(`a cached ${action} tap replays once only if still unrated (already rated: ${rated})`, async ({ open, page, qa }) => {
  const phone = await open('Ali', { platform: 'ios' });
  await waitForCopy(page, 'ratings');
  const past = await phone.api<EventCard[]>('/api/events/past?attended=1');
  const event = past.find((e) => e.title === 'Karaoke night')!;
  expect(event).toBeTruthy();
  if (rated) await phone.api(`/api/events/${event.id}/rating`, { score: 5, comment: 'Comment from the other device' }, 'PUT');
  let release!: () => void;
  const held = new Promise<void>((r) => { release = r; });
  await page.route((u) => u.pathname === '/api/events/past', async (r) => { await held; await r.continue(); });
  let writes = 0;
  page.on('request', (r) => { if (r.method() === 'PUT' && r.url().includes('/rating')) writes++; });
  try {
    await reload(page);
    const prompt = page.locator('.tab.home .rate');
    await expect(prompt.getByText(event.title, { exact: true })).toBeVisible();
    await prompt.locator('.rate-stars button').first().click({ trial: true });
    const before = await prompt.boundingBox();
    await prompt.locator('.rate-stars button').first().click();
    await expect(prompt.locator('.rate-stars button[aria-pressed=true]')).toHaveCount(1);
    if (action === 'rate') {
      await prompt.locator('.rate-stars button').last().click();
      await expect(prompt.locator('.rate-stars button[aria-pressed=true]')).toHaveCount(5);
      expect(await prompt.boundingBox()).toEqual(before);
    } else {
      await prompt.locator('.rate-x').click();
      await expect(prompt.getByText(event.title, { exact: true })).toHaveCount(0);
    }
    await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
    expect(writes).toBe(0);
    const written = rated ? null : page.waitForResponse((r) => r.request().method() === 'PUT' && r.url().includes('/rating'));
    const attended = page.waitForResponse((r) => { const u = new URL(r.url()); return u.pathname === '/api/events/past' && u.searchParams.has('attended'); });
    release();
    await (await attended).finished();
    await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
    if (written) expect((await written).ok()).toBe(true);
    await expect(prompt.getByText(event.title, { exact: true })).toHaveCount(0);
    const fresh = (await phone.api<EventCard[]>('/api/events/past?attended=1')).find((e) => e.id === event.id)!;
    expect(writes).toBe(rated ? 0 : 1);
    expect(fresh.my).toMatchObject(rated || action === 'rate' ? { rating: 5 } : { ratingDismissed: true });
    // A fresh rating from elsewhere is authoritative; no queued tap replaces it.
    if (rated) qa.sql(`CREATE TEMP TABLE rating_preserved (ok INTEGER CHECK(ok = 1));
      INSERT INTO rating_preserved SELECT count(*) FROM event_ratings WHERE event_id = ${event.id}
        AND user_id = 2 AND score = 5 AND comment = 'Comment from the other device';`);
  } finally { release(); }
});

for (const status of [200, 503]) test(`a browser account switch before the bundle arrives discards early answers (/me ${status})`, async ({ page, qa }) => {
  const auth = (who: 'Ali' | 'Dana') => new URLSearchParams(qa.link(who).split('#')[1]).get('tgWebAppData')!;
  const headers = (who: 'Ali' | 'Dana') => ({ Authorization: `tma ${auth(who)}` });
  const expected = await (await page.request.get(`${qa.url}/api/events`, { headers: headers('Dana') })).json() as EventCard[];
  let who: 'Ali' | 'Dana' = 'Ali', accountReads = 0, scripts = 0;
  const requests: string[] = [];
  let release!: () => void;
  const held = new Promise<void>((r) => { release = r; });
  await page.addInitScript(() => { localStorage.setItem('kb-open', '1'); localStorage.setItem('kb-install', '1'); });
  await page.route((u) => u.origin === qa.url && u.pathname.endsWith('.js'), async (r) => { scripts++; await held; await r.continue(); });
  await page.route('**/api/**', async (r) => {
    const path = new URL(r.request().url()).pathname;
    requests.push(path);
    if (path === '/api/me' && ++accountReads === 1 && status === 503) {
      await r.fulfill({ status: 503, json: { error: 'unavailable' } }); return;
    }
    await r.continue({ headers: { ...r.request().headers(), ...headers(who) } });
  });
  const earlyPaths = ['/api/me', '/api/events', '/api/orgs', '/api/me/schedule', '/api/posts', '/api/events/past', '/api/events/past']; // (the past lists: everyone's and mine)
  const early = earlyPaths.map((path) => page.waitForResponse((r) => new URL(r.url()).pathname === path));
  try {
    await page.goto(qa.url, { waitUntil: 'commit' });
    await expect.poll(() => scripts).toBeGreaterThan(0);
    await page.waitForFunction(() => !!document.querySelector('script[type="module"]'));
    const responses = await Promise.all(early);
    await Promise.all(responses.map((r) => r.finished()));
    expect(requests.slice().sort()).toEqual(earlyPaths.slice().sort());
    expect(accountReads).toBe(1);
    const before = await responses[1].json() as EventCard[];
    expect(before.map((e) => [e.id, e.my])).not.toEqual(expected.map((e) => [e.id, e.my]));
    who = 'Dana'; // another tab changed the cookie before the entry bundle could run
    await page.evaluate(() => localStorage.setItem('kb-web-session-change', 'second-account'));
    release();
    await expect.poll(() => accountReads).toBeGreaterThanOrEqual(2);
    await expect.poll(() => page.evaluate(() => Object.keys(localStorage).filter((k) => k.endsWith(':snapshot')).map((k) => {
      const saved = JSON.parse(localStorage.getItem(k)!).value;
      return { viewer: saved.me.id, events: saved.events.map((e: EventCard) => [e.id, e.my]) };
    }))).toEqual([{ viewer: 1, events: expected.map((e) => [e.id, e.my]) }]);
    for (const path of earlyPaths) expect(requests.filter((p) => p === path).length).toBeGreaterThanOrEqual(2);
  } finally { release(); }
});

for (const retry of ['while open', 'on return', 'deep link'] as const) test(`Clubs recovers a joined chats failure ${retry}`, async ({ open, page, faults }) => {
  faults.allow.push(/\/api\/chats 500$/, /status of 500/);
  let release!: () => void, calls = 0;
  const held = new Promise<void>((r) => { release = r; });
  await page.route('**/api/chats', async (r) => {
    const n = ++calls;
    if (n === 1) await held;
    if (n <= (retry === 'on return' ? 2 : 1)) await r.fulfill({ status: 500, json: { error: 'unavailable' } });
    else await r.fulfill({ json: { forYou: [], all: [{ id: 91, title: 'Example directory chat', kind: 'group', url: 'https://t.me/example', members: 10, photo: null, school: null, course: null, opened: false, section: null, sectionAi: false }] } });
  });
  try {
    await open('Ali', { platform: 'ios', ...(retry === 'deep link' ? { path: '/?startapp=chats' } : {}) });
    const clubs = page.locator('nav').getByRole('button', { name: new RegExp(`^${ru['page.clubs']}`) });
    if (retry !== 'deep link') await clubs.click();
    await expect(clubs).toHaveAttribute('aria-current', 'page');
    const failedAgain = retry === 'on return' ? page.waitForResponse((r) => new URL(r.url()).pathname === '/api/chats' && calls === 2) : null;
    release();
    if (retry === 'on return') {
      await (await failedAgain!).finished();
      await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
      await page.locator('nav').getByRole('button', { name: new RegExp(`^${ru['tab.afisha']}`) }).click();
      await clubs.click();
    }
    if (retry === 'deep link') await expect(page.getByRole('dialog').getByText('Example directory chat', { exact: true })).toBeVisible();
    else await expect(page.locator('.tab.on button').filter({ has: page.getByText(ru['chats.sheet'], { exact: true }) })).toBeVisible();
    expect(calls).toBe(retry === 'on return' ? 3 : 2);
  } finally { release(); }
});

test('news retries on reconnection without changing the student or leaving Afisha', async ({ open, page, faults }) => {
  faults.allow.push(/\/api\/events (?:net::ERR_FAILED|Load failed|Failed)$/, /\/api\/posts\?scope=subs 500$/, /status of 500/, /Failed to load resource/);
  let offline = true, subs = 0;
  await page.route((u) => u.pathname === '/api/events', (r) => offline ? r.abort('failed') : r.continue());
  await page.route((u) => u.pathname === '/api/posts' && u.searchParams.get('scope') === 'subs', async (r) => {
    subs++;
    if (offline) await r.fulfill({ status: 500, json: { error: 'unavailable' } });
    else await r.continue();
  });
  const failed = page.waitForResponse((r) => {
    const u = new URL(r.url());
    return u.pathname === '/api/posts' && u.searchParams.get('scope') === 'subs' && r.status() === 500;
  });
  await open('Ali', { platform: 'ios' });
  await (await failed).finished();
  await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
  expect(subs).toBe(1);
  const fresh = page.waitForResponse((r) => {
    const u = new URL(r.url());
    return u.pathname === '/api/posts' && u.searchParams.get('scope') === 'subs' && r.ok();
  });
  offline = false;
  await page.evaluate(() => window.dispatchEvent(new Event('online')));
  await (await fresh).finished();
  expect(subs).toBe(2);
  await expect(page.locator('.tab.home')).toHaveClass(/on/);
});

test('a held timetable cannot postpone personalized news until the request timeout', async ({ open, page }) => {
  let release!: () => void, subs = 0;
  const held = new Promise<void>((r) => { release = r; });
  await page.route('**/api/me/schedule', async (r) => { await held; await r.continue(); });
  page.on('request', (r) => { const u = new URL(r.url()); if (u.pathname === '/api/posts' && u.searchParams.get('scope') === 'subs') subs++; });
  try {
    await open('Ali', { platform: 'ios' });
    await expect.poll(() => subs, { timeout: 10_000 }).toBe(1);
  } finally { release(); }
});

test('held events release personal news within five seconds of me, without a second load when events arrive', async ({ open, page }) => {
  let release!: () => void, subs = 0;
  const held = new Promise<void>((r) => { release = r; });
  await page.route((u) => u.pathname === '/api/events', async (r) => { await held; await r.continue(); });
  page.on('request', (r) => { const u = new URL(r.url()); if (u.pathname === '/api/posts' && u.searchParams.get('scope') === 'subs') subs++; });
  await page.clock.install();
  try {
    const me = page.waitForResponse((r) => new URL(r.url()).pathname === '/api/me' && r.ok());
    await open('Ali', { platform: 'ios' });
    await (await me).finished();
    await expect(page.locator('#boot')).toHaveCount(0);
    expect(subs).toBe(0);
    await page.clock.runFor(5100);
    await expect.poll(() => subs).toBe(1);
    const events = page.waitForResponse((r) => new URL(r.url()).pathname === '/api/events');
    release();
    await (await events).finished();
    await page.clock.runFor(5100);
    expect(subs).toBe(1);
  } finally { release(); }
});

for (const meFailure of [false, true]) test(`saved broadcasts stay hidden through an unconfirmed membership and its loss (me fails: ${meFailure})`, async ({ open, page, qa, faults }) => {
  const phone = await open('Ali', { platform: 'ios' });
  await waitForCopy(page, 'ratings');
  await page.evaluate(() => {
    const key = Object.keys(localStorage).find((k) => k.endsWith(':snapshot'))!;
    const copy = JSON.parse(localStorage.getItem(key)!);
    const post: Post = { id: 99001, org: copy.value.orgs[0], audience: 'clubs', title: 'Restricted launch broadcast', body: '',
      tag: null, photo: null, pinned: false, featured: false, commentsOn: false, comments: 0,
      reactions: { fire: 0, heart: 0 }, mine: { fire: false, heart: false }, read: true,
      createdAt: Date.now() / 1000, canDelete: false, canEdit: false, editedAt: null };
    copy.value.news = { casts: [post], posts: [] };
    localStorage.setItem(key, JSON.stringify(copy));
  });
  qa.sql('DELETE FROM org_members WHERE user_id = 2');
  let release!: () => void, releaseMe!: () => void, failOnce = meFailure;
  const held = new Promise<void>((r) => { release = r; });
  const account = new Promise<void>((r) => { releaseMe = r; });
  faults.allow.push(/\/api\/me\?[^ ]* 500$/, /status of 500/);
  await page.route((u) => u.pathname === '/api/me', async (r) => {
    await account;
    if (failOnce) { failOnce = false; await r.fulfill({ status: 500, json: { error: 'unavailable' } }); }
    else await r.continue();
  });
  await page.route((u) => u.pathname === '/api/events' || u.pathname === '/api/posts' && u.searchParams.get('scope') !== 'all', async (r) => { await held; await r.continue(); });
  try {
    const fresh = page.waitForResponse((r) => new URL(r.url()).pathname === '/api/me' && r.ok());
    await reload(page);
    await page.locator('.mapb').click({ button: 'right' });
    await page.getByRole('menuitem', { name: ru['page.news'], exact: true }).click();
    const news = page.getByRole('dialog', { name: ru['page.news'], exact: true });
    await expect(news).toBeVisible();
    await expect(news.getByText('Restricted launch broadcast', { exact: true })).toHaveCount(0);
    await phone.back.press();
    await expect(news).toHaveCount(0);
    await page.locator('.tab.home .page.scroll').evaluate((el) => { el.scrollTop = 0; });
    await page.locator('.tab.home').getByRole('searchbox').fill('Restricted launch broadcast');
    await expect(page.locator('.tab.home .all')).toBeVisible();
    await expect(page.locator('.tab.home .all').getByText('Restricted launch broadcast', { exact: true })).toHaveCount(0);
    const failed = meFailure ? page.waitForResponse((r) => new URL(r.url()).pathname === '/api/me' && r.status() === 500) : null;
    releaseMe();
    if (failed) {
      await (await failed).finished();
      await expect(page.locator('.tab.home .all').getByText('Restricted launch broadcast', { exact: true })).toHaveCount(0);
    }
    expect(((await (await fresh).json()) as Me).memberships).toEqual([]);
    await expect.poll(() => page.evaluate(() => {
      const key = Object.keys(localStorage).find((k) => k.endsWith(':snapshot'))!;
      const copy = JSON.parse(localStorage.getItem(key)!).value;
      return { member: copy.me.memberships.length, casts: copy.news?.casts.map((p: Post) => p.id) };
    })).toEqual({ member: 0, casts: [] });
    await page.locator('.tab.home .page.scroll').evaluate((el) => { el.scrollTop = 0; });
    await page.locator('.tab.home').getByRole('searchbox').fill('Restricted launch broadcast');
    await expect(page.locator('.tab.home .all')).toBeVisible();
    await expect(page.locator('.tab.home .all').getByText('Restricted launch broadcast', { exact: true })).toHaveCount(0);
  } finally { releaseMe(); release(); }
});
