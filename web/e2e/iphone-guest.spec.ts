// A guest in the iPhone app (signed in with Apple, no KBTU yet), as an App Store reviewer: the Terms once before the first
// post, an author blocked and a post reported right in the Forum, no donations anywhere (App Store 1.2 and 3.1.1).
import { test, expect } from './fixtures';
import ru from '../src/lib/i18n/ru';
import words from '../src/lib/i18n/forumb.ru';

const all = { ...ru, ...words };
const s = (k: keyof typeof all) => all[k] as string;

test.use({ userAgent: 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 KBTUApp/3' });

test('a guest accepts the Terms once, blocks an author and reports, and sees no donations', async ({ page, qa }) => {
  qa.sql(`DELETE FROM students WHERE user_id = 2;
    INSERT INTO identities (provider, subject, user_id, consent, created_at) SELECT 'apple', 'e2e', id, 'ios1', created_at FROM users WHERE id = 2;`);
  const auth = new URLSearchParams(new URL(qa.link('Ali')).hash.slice(1)).get('tgWebAppData')!;
  await page.addInitScript(() => {
    localStorage.setItem('kb-open', '1'); localStorage.setItem('kb-lang', 'ru');
    Object.assign(window, { kbNative: { v: 3, caps: [] }, webkit: { messageHandlers: { kb: { postMessage: async () => null } } } });
  });
  await page.route('**/api/**', (route) => route.continue({ headers: { ...route.request().headers(), Authorization: `tma ${auth}` } }));
  await page.goto(qa.url);
  await page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: s('tab.forum') }).click();
  const post = page.locator('article', { hasText: 'Who wants to team up for the hackathon' });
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
