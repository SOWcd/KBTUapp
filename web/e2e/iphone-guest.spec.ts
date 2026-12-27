// A guest in the iPhone app (signed in with Apple, no KBTU yet), as an App Store reviewer: the Terms once before the first
// post, an author blocked and a post reported right in the Forum, no donations anywhere (App Store 1.2 and 3.1.1).
import type { Page } from '@playwright/test';
import { test, expect, type Qa } from './fixtures';
import ru from '../src/lib/i18n/ru';
import words from '../src/lib/i18n/forumb.ru';

const all = { ...ru, ...words };
const s = (k: keyof typeof all) => all[k] as string;

test.use({ userAgent: 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 KBTUApp/3' });

/** Ali on an iPhone, signed in with Apple and not confirmed as a student */
async function guest(page: Page, qa: Qa) {
  qa.sql(`DELETE FROM students WHERE user_id = 2;
    INSERT INTO identities (provider, subject, user_id, consent, created_at) SELECT 'apple', 'e2e', id, 'ios1', created_at FROM users WHERE id = 2;`);
  const auth = new URLSearchParams(new URL(qa.link('Ali')).hash.slice(1)).get('tgWebAppData')!;
  await page.addInitScript(() => {
    localStorage.setItem('kb-open', '1'); localStorage.setItem('kb-lang', 'ru');
    Object.assign(window, { kbNative: { v: 3, caps: [] }, webkit: { messageHandlers: { kb: { postMessage: async () => null } } } });
  });
  await page.route('**/api/**', (route) => route.continue({ headers: { ...route.request().headers(), Authorization: `tma ${auth}` } }));
}

test('a guest accepts the Terms once, blocks an author and reports, and sees no donations', async ({ page, qa }) => {
  await guest(page, qa);
  await page.goto(qa.url);
  await page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: s('tab.forum') }).click();
  const post = page.locator('article', { hasText: 'Lost a black umbrella' });
  await expect(post).toBeVisible();

  // the first try to write: the Terms, with a no that keeps things as they are; then the yes, and never again
  const write = page.getByRole('button', { name: s('fc.new') }), terms = page.getByRole('alertdialog', { name: s('terms.title') });
  await write.click();
  await expect(terms).toContainText(s('terms.text'));
  await terms.getByRole('button', { name: s('common.cancel') }).click();
  await expect(terms).toHaveCount(0);
  await write.click();
  const kept = page.waitForResponse((r) => r.url().endsWith('/api/me/terms'));
  await terms.getByRole('button', { name: s('terms.ok') }).click();
  expect((await kept).status()).toBe(204);
  await expect(page.getByRole('dialog', { name: s('cap.login') })).toBeVisible();

  // from the start again: nothing asked about the Terms, no donations in what the server sends
  const me = page.waitForResponse((r) => /\/api\/me(\?|$)/.test(r.url()));
  await page.goto(qa.url);
  const seen = await (await me).json() as Record<string, unknown>;
  expect(seen.terms).toBeUndefined();
  expect(seen.donate).toBeUndefined();
  await page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: s('tab.forum') }).click();

  // the report sheet opens here, not a letter; then the author is blocked and their post is gone at once
  await post.getByRole('button', { name: s('common.more') }).click();
  await page.getByRole('menuitem', { name: s('cm.report') }).click();
  await expect(page.getByRole('dialog').last()).toBeVisible();
  await page.goto(qa.url);
  await page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: s('tab.forum') }).click();
  await post.getByRole('button', { name: s('common.more') }).click();
  await page.getByRole('menuitem', { name: s('person.block') }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: s('person.block') }).click();
  await expect(post).toHaveCount(0);
});

test('a guest reports club news; in an open post a blocked answer goes, Undo brings it back, a blocked author closes it', async ({ page, qa }) => {
  await guest(page, qa);
  qa.sql(`INSERT INTO posts (id, org_id, author_id, title, body, created_at) SELECT 900, id, 1, 'Robots on Friday', 'Come and see', CAST(strftime('%s', 'now') AS INTEGER) FROM orgs WHERE status = 'active' ORDER BY id LIMIT 1;
    INSERT INTO fchan_replies (id, post_id, body, status, tg_msg, created_at) VALUES (800, 3, 'Ask at the front desk', 'live', 801, CAST(strftime('%s', 'now') AS INTEGER));
    INSERT INTO fchan_signed (reply_id, user_id) VALUES (800, 1);`);
  await page.goto(`${qa.url}/?startapp=news`);
  const news = page.locator('article', { hasText: 'Robots on Friday' });
  await expect(news.getByRole('button', { name: s('cm.report') })).toBeVisible(); // a menu of one is that one's own button

  await page.goto(qa.url);
  await page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: s('tab.forum') }).click();
  await page.locator('[data-post="3"] .open').click({ position: { x: 200, y: 22 } }); // above its photo
  const thread = page.getByRole('dialog', { name: s('fct.title'), exact: true }), answer = thread.locator('[data-c="a800"]');
  const block = async () => {
    await page.getByRole('menuitem', { name: s('person.block') }).click();
    await page.getByRole('alertdialog').getByRole('button', { name: s('person.block') }).click();
  };
  await answer.getByRole('button', { name: s('common.more') }).click();
  await block();
  await expect(answer).toHaveCount(0);
  await page.getByRole('button', { name: s('fc.undo') }).click();
  await expect(answer).toBeVisible();
  await thread.getByRole('button', { name: s('common.more') }).first().click();
  await block();
  await expect(thread).toHaveCount(0);
});
