// Two phones side by side (lib/state/wire.ts, server live.py): what one does shows on the other within a couple of
// seconds, nothing being touched; the text being read never moves; back from no network everything missed is there; my
// own post stays with a retry when the network drops it. qa.py has no bot: "in the channel" is set in its database, as
// the bot does once Telegram answered.
import { test, expect, type Phone } from './fixtures';
import type { Page } from '@playwright/test';
import ru from '../src/lib/i18n/ru';

const s = (k: keyof typeof ru) => ru[k] as string;
const SOON = { timeout: 3000 }; // about 2 s on a phone; a CI machine running two browsers gets one more

async function forum(p: Phone): Promise<Page> {
  await p.page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: s('tab.forum') }).click();
  await expect(p.page.locator('article', { hasText: 'Who wants to team up for the hackathon' })).toBeVisible();
  return p.page;
}
/** the phone has its first number from /api/live and waits for the next */
const waits = (p: Page) => p.waitForRequest((r) => /\/api\/live\?since=/.test(r.url()));
const live = (id: number, body: string) => `INSERT INTO fchan_posts (id, user_id, body, anon, status, tg_msg, created_at, posted_at, sign)
  VALUES (${id}, 3, '${body}', 1, 'live', ${id}, 1, strftime('%s', 'now'), NULL);`;
const older = `WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 20)
  INSERT INTO fchan_posts (user_id, body, anon, status, tg_msg, created_at, posted_at, sign)
  SELECT 3, 'An older post about the campus, long enough to wrap over a few lines of the feed. #' || i, 0, 'live', 100 - i, 1000 - i, 1000 - i, 'Bota' FROM n;`;

test('a post, a reaction, an edit, a comment and a deletion show on the other phone by themselves', async ({ open, qa }) => {
  const ali = await open('Ali'), waiting = waits(ali.page);
  const dana = await open('Dana');
  const a = await forum(ali), d = await forum(dana);
  await waiting;
  qa.sql(live(900, 'Free pizza at the canteen now'));
  const mine = a.locator('[data-post="900"]'), theirs = d.locator('[data-post="900"]');
  await expect(mine).toBeVisible(SOON);
  await expect(theirs).toBeVisible(SOON);

  await dana.api('/api/forum-posts/900/react', { emoji: '\u{1f525}' }, 'PUT');
  await expect(mine.getByText('\u{1f525}')).toBeVisible(SOON);

  qa.sql("UPDATE fchan_posts SET body = 'The pizza is gone, sorry', edited_at = 5 WHERE id = 900;");
  await expect(mine).toContainText('The pizza is gone, sorry', SOON);
  await expect(mine).toContainText(s('fc.edited'));

  await mine.locator('.open').click({ position: { x: 200, y: 22 } });
  const thread = a.getByRole('dialog', { name: s('fct.title') });
  await expect(thread.getByText(s('fct.empty'))).toBeVisible();
  qa.sql("INSERT INTO fchan_comments (msg_id, post_id, user_id, at, body, name) VALUES (9001, 900, 3, strftime('%s', 'now'), 'There is one slice left', 'Bota');");
  await expect(thread.getByText('There is one slice left')).toBeVisible(SOON);
  await ali.back.press();

  qa.sql("UPDATE fchan_posts SET status = 'gone', body = '', tg_msg = NULL WHERE id = 900;");
  await expect(mine).toHaveCount(0, SOON);
  await expect(theirs).toHaveCount(0, SOON);
});

test('further down the text stays where it is: new posts wait behind the pill', async ({ open, qa }) => {
  qa.sql(older + live(901, 'A post above that will go away'));
  const ali = await open('Ali'), waiting = waits(ali.page), a = await forum(ali);
  await waiting;
  const reading = a.locator('article', { hasText: 'feed. #12' });
  await reading.scrollIntoViewIfNeeded();
  await expect.poll(() => a.locator('.tab.on .page.scroll').evaluate((el) => el.scrollTop)).toBeGreaterThan(300);
  const y = () => reading.evaluate((el) => Math.round(el.getBoundingClientRect().top));
  await a.waitForTimeout(500); // the scroll settled
  const was = await y();
  qa.sql(live(902, 'Something new at the top'));
  const pill = a.locator('.pill').getByRole('button');
  await expect(pill).toBeVisible(SOON);
  await expect(a.locator('[data-post="902"]')).toHaveCount(0);
  expect(Math.abs(await y() - was)).toBeLessThanOrEqual(1);
  qa.sql("UPDATE fchan_posts SET status = 'gone', body = '', tg_msg = NULL WHERE id = 901;"); // one above goes: its room closes, the text stays
  await expect(a.locator('[data-post="901"]')).toHaveCount(0, SOON);
  expect(Math.abs(await y() - was)).toBeLessThanOrEqual(1);
  await ali.look('pill over the feed');
  await pill.click();
  await expect(a.locator('[data-post="902"]')).toBeInViewport();
});

test('back from the background with no network, then with it: what was missed is there', async ({ open, qa, page }) => {
  const ali = await open('Ali'), waiting = waits(page);
  ali.allow(/ERR_INTERNET_DISCONNECTED|Failed to load resource|Unable to preload CSS|dynamically imported module/); // offline, as meant: a chunk warmed just then too
  const a = await forum(ali);
  await waiting;
  const hide = (hidden: boolean) => a.evaluate((h) => {
    Object.defineProperty(document, 'hidden', { configurable: true, get: () => h });
    document.dispatchEvent(new Event('visibilitychange'));
  }, hidden);
  await hide(true);
  await page.context().setOffline(true);
  qa.sql(live(903, 'Written while you were away'));
  await hide(false);
  await a.waitForTimeout(1500);
  await expect(a.locator('[data-post="903"]')).toHaveCount(0);
  await page.context().setOffline(false);
  await expect(a.locator('[data-post="903"]')).toBeVisible(SOON);
});

test('my post stands at once; dropped by the network it stays, "not sent", and the retry sends it', async ({ open, page }) => {
  const ali = await open('Ali'), a = await forum(ali), text = 'Is the gym open on Saturday this week?';
  ali.allow(/\/api\/forum-posts |ERR_FAILED|Failed to load resource/);
  let down = true;
  await page.route(/\/api\/forum-posts$/, (r) => (down ? r.abort('failed') : r.continue()));
  await a.locator('[data-compose]').click();
  const dialog = a.getByRole('dialog', { name: s('fc.new') });
  await dialog.getByRole('textbox', { name: s('fc.ph') }).fill(text);
  await dialog.getByRole('button', { name: s('fc.post') }).click();
  const mine = a.locator('article', { hasText: text });
  await expect(mine).toContainText(s('fc.unsent'));
  await ali.look('post not sent');
  down = false;
  await mine.getByRole('button', { name: s('common.retry') }).click();
  await expect(mine.getByRole('progressbar', { name: s('fc.publishing') })).toBeVisible(); // live at once, waiting for the bot's send
  await expect(mine).toHaveCount(1);
  await expect(mine).not.toContainText(s('fc.unsent'));
});
