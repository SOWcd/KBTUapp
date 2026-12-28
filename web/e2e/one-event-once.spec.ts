// CI only: an event has one place across the entire Afisha, including cards reached by a swipe or scroll.
import { test, expect, reload } from './fixtures';
import { cases, EVENT_AT, seedOnce, SMP, SECOND } from './oneEventOnce';
import ru from '../src/lib/i18n/ru';
import type { EventCard } from '../src/lib/api';

for (const scenario of cases) test.describe(`one event once: ${scenario.name}`, () => {
  test.use({ qaArgs: ['--now', String(scenario.now)] });

  test('has one place and opens a nearby ticket in one tap', async ({ open, page, qa }) => {
    await page.clock.install({ time: scenario.now * 1000 });
    await seedOnce(qa, page, scenario);
    const ali = await open('Ali', { platform: 'ios' });
    await page.bringToFront();
    const home = page.locator('.tab.home .page');
    await expect(home.locator('.t26')).toBeAttached();
    await expect(home.getByText(SMP, { exact: true })).toHaveCount(1);
    await expect(home.getByRole('heading', { name: ru['studio.upcoming'], exact: true })).toHaveCount(0);
    await expect(home.locator('.agenda').getByText(SMP, { exact: true })).toHaveCount(scenario.near ? 0 : 1);
    if (scenario.two) {
      await expect(home.getByText(SECOND, { exact: true })).toHaveCount(1);
      await expect(home.locator('.agenda').getByText(SECOND, { exact: true })).toHaveCount(1);
    }
    if (scenario.near) {
      await home.getByRole('button', { name: ru['event.ticket'], exact: true }).click();
      const ticket = page.getByRole('group', { name: ru['event.ticket'] });
      await expect(ticket).toBeVisible();
      await expect(ticket.getByText('QA-T2', { exact: true })).toBeVisible();
      await ali.back.press();
      await expect(ticket).toBeHidden();
      await expect(home.getByText(SMP, { exact: true })).toHaveCount(1);
    }
    await ali.look(`one event once ${scenario.name}`);
  });
});

test.describe('one event once: returning student', () => {
  const scenario = cases[0];
  test.use({ qaArgs: ['--now', String(scenario.now)] });

  test('the cached dated row keeps its position when the events response arrives', async ({ open, page, qa }) => {
    await page.clock.install({ time: scenario.now * 1000 });
    await seedOnce(qa, page, scenario);
    await open('Ali', { platform: 'ios' });
    await page.bringToFront();
    const home = page.locator('.tab.home .page');
    const row = home.locator('.agenda .row').filter({ hasText: SMP });
    await expect(row).toBeVisible();
    await expect.poll(() => page.evaluate(() => Object.keys(localStorage).some((k) => k.endsWith('snapshot')))).toBe(true);
    let release!: () => void;
    const held = new Promise<void>((resolve) => { release = resolve; });
    await page.route((u) => u.pathname === '/api/events', async (route) => { await held; await route.continue(); });
    try {
      const requested = page.waitForRequest((r) => new URL(r.url()).pathname === '/api/events');
      await reload(page);
      await requested;
      await expect(row).toBeVisible();
      await expect(home.locator('.t26')).toBeAttached();
      await page.clock.fastForward(2000);
      const before = await row.boundingBox();
      const answered = page.waitForResponse((r) => new URL(r.url()).pathname === '/api/events');
      release();
      await answered;
      await page.clock.fastForward(2000);
      await expect(home.getByText(SMP, { exact: true })).toHaveCount(1);
      await expect(home.getByRole('heading', { name: ru['studio.upcoming'], exact: true })).toHaveCount(0);
      expect(await row.boundingBox()).toEqual(before);
    } finally { release(); }
  });
});

test.describe('one event once: two tickets today', () => {
  const scenario = cases[3];
  test.use({ qaArgs: ['--now', String(scenario.now)] });

  test('the second Today card has no second ticket row or dated row', async ({ open, page, qa }) => {
    await page.clock.install({ time: scenario.now * 1000 });
    await seedOnce(qa, page, { ...cases[1], now: scenario.now });
    qa.sql(`UPDATE events SET starts_at = ${EVENT_AT + 3600}, ends_at = ${EVENT_AT + 4 * 3600} WHERE id = 1;
      INSERT INTO registrations (event_id, user_id, status, ticket_code, created_at, updated_at)
      VALUES (1, 2, 'going', 'QA-SECOND', ${scenario.now}, ${scenario.now});`);
    await open('Ali', { platform: 'ios' });
    await page.bringToFront();
    const home = page.locator('.tab.home .page');
    await expect(home.getByText(SMP, { exact: true })).toHaveCount(1);
    await expect(home.getByText(SECOND, { exact: true })).toHaveCount(1);
    await expect(home.locator('.agenda .row')).toHaveCount(0);
    const second = home.locator('.heroes .slot').filter({ hasText: SECOND });
    await second.scrollIntoViewIfNeeded();
    await second.getByRole('button', { name: ru['event.ticket'], exact: true }).click();
    await expect(page.getByRole('group', { name: ru['event.ticket'] }).getByText('QA-SECOND', { exact: true })).toBeVisible();
  });
});

for (const [size, cached] of [[0, false], [1, false], [8, false], [8, true]] as const) test.describe(`one event once: late news, ${size} Today cards${cached ? ', cached' : ''}`, () => {
  const scenario = size ? cases[3] : cases[0];
  test.use({ qaArgs: ['--now', String(scenario.now)] });

  test('the dated row keeps its place when news arrives', async ({ open, page, qa }) => {
    await page.clock.install({ time: scenario.now * 1000 });
    await seedOnce(qa, page, scenario);
    qa.sql(`INSERT INTO posts (org_id, author_id, title, body, created_at)
      VALUES (1, 1, 'Late campus news', 'Rehearsal starts at six.', ${scenario.now});
      INSERT OR IGNORE INTO subscriptions (user_id, org_id, created_at) VALUES (2, 1, ${scenario.now});`);
    let release!: () => void;
    const held = new Promise<void>((resolve) => { release = resolve; });
    let returning = false, releaseEvents!: () => void;
    const heldEvents = new Promise<void>((resolve) => { releaseEvents = resolve; });
    await page.route((u) => u.pathname === '/api/posts' && u.searchParams.get('scope') === 'subs', async (route) => {
      await held;
      await route.continue();
    });
    if (size) {
      const cover = { url: 'fx/once.svg', thumb: 'fx/once.svg', w: 400, h: 600, color: '#303030', blur: '' };
      await page.route((u) => u.pathname.endsWith('/fx/once.svg'), (route) => route.fulfill({ contentType: 'image/svg+xml',
        body: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 600"><rect width="400" height="600" fill="#303030"/></svg>' }));
      await page.route((u) => u.pathname === '/api/events', async (route) => {
        if (returning) await heldEvents;
        const response = await route.fetch();
        const [base] = await response.json() as EventCard[];
        await route.fulfill({ response, json: Array.from({ length: size + 1 }, (_, i) => ({ ...base,
          id: i ? 100 + i : 2, title: `Nearby event ${i + 1}`, cover, friends: [], my: i ? null : base.my,
          startsAt: scenario.now + (size === 1 && i ? 3 * 86400 : (i + 1) * 1800),
          endsAt: scenario.now + (size === 1 && i ? 3 * 86400 + 3600 : (i + 3) * 1800),
        })) });
      });
    }
    try {
      await open('Ali', { platform: 'ios' });
      await page.bringToFront();
      const titles = page.locator('.t26 .heroes .title'), rows = page.locator('.agenda .row .title');
      await expect(titles).toHaveCount(size);
      await expect(rows).toHaveCount(1);
      if (cached) {
        await expect.poll(() => page.evaluate(() => {
          const key = Object.keys(localStorage).find((k) => k.endsWith('snapshot'));
          return key ? JSON.parse(localStorage.getItem(key)!).value.events.length : 0;
        })).toBe(9);
        returning = true;
        const requested = page.waitForRequest((r) => new URL(r.url()).pathname === '/api/events');
        await reload(page);
        await requested;
        await expect(titles).toHaveCount(size);
        await expect(rows).toHaveCount(1);
      }
      await page.clock.fastForward(5000);
      const beforeCards = await titles.allTextContents(), beforeRows = await rows.allTextContents();
      const beforeBox = await rows.boundingBox();
      const answered = page.waitForResponse((r) => {
        const u = new URL(r.url());
        return u.pathname === '/api/posts' && u.searchParams.get('scope') === 'subs';
      });
      release();
      const response = await answered;
      expect(await response.json()).toHaveLength(1);
      await page.clock.fastForward(2000);
      await expect(titles).toHaveText(beforeCards);
      await expect(rows).toHaveText(beforeRows);
      expect(await rows.boundingBox()).toEqual(beforeBox);
      if (cached) {
        const answered = page.waitForResponse((r) => new URL(r.url()).pathname === '/api/events');
        releaseEvents();
        await answered;
        await page.clock.fastForward(2000);
        await expect(titles).toHaveText(beforeCards);
        expect(await rows.boundingBox()).toEqual(beforeBox);
      }
    } finally { release(); releaseEvents(); }
  });
});
