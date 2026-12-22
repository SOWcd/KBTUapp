// People you may know: a card's mutual friends opens their list (server logic/pymk.py NAMES, ENABLE_MUTUAL_NAMES via
// qa.py --mutual-names). Bota (suggested) and Dana each say yes in Settings → Privacy through its own question; two more mutual friends never
// did and stay a number. The list at 390x844 goes to e2e/results/mutual for a person to look at.
import fs from 'node:fs';
import { test, expect } from './fixtures';
import ru, { type Key } from '../src/lib/i18n/ru';

const tr = (k: Key) => (ru[k] as string).replace(/­/g, '');
const ALI = 2, BOTA = 3;
const three = (ru['pymk.mutualFriends'] as { few: string }).few.replace('{n}', '3');

test.use({ qaArgs: ['--mutual-names'] });

test('a suggestion\'s mutual friends: named only with their own yes, the rest a number', async ({ open, qa, page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  // Ali and Bota both suggested, Dana and two made-up people (no yes) friends of both
  qa.sql(`INSERT INTO pymk_consents (user_id, version, at) VALUES (${ALI}, 'pymk2', 0), (${BOTA}, 'pymk2', 0);
    INSERT INTO mutual_names (user_id, version, at) VALUES (${BOTA}, 'mutual1', 0); -- Bota's own yes: the friendships are hers too
    INSERT INTO pymk (user_id, other_id, clubs, score) VALUES (${ALI}, ${BOTA}, 0, 6);
    INSERT INTO users (id, tg_id, tg_first_name, created_at, seen_at) VALUES (901, 9901, 'Hidden', 0, 0), (902, 9902, 'Private', 0, 0);
    INSERT INTO friendships (a, b, created_at) VALUES (${ALI}, 901, 0), (${BOTA}, 901, 0), (${ALI}, 902, 0), (${BOTA}, 902, 0);`);

  const ali = await open('Ali'); // the first phone is the test's own page, 390x844
  const dana = await open('Dana');
  await dana.page.getByRole('navigation', { name: tr('nav.label') }).getByRole('button', { name: tr('tab.profile'), exact: true }).click();
  await dana.page.getByRole('button', { name: tr('me.settings'), exact: true }).click();
  await dana.page.getByRole('region', { name: tr('me.settings'), exact: true }).getByRole('button', { name: tr('set.privacy'), exact: true }).click();
  const sw = dana.page.getByRole('region', { name: tr('set.privacy'), exact: true }).getByRole('switch', { name: tr('set.mutualNames'), exact: true });
  await expect(sw).not.toBeChecked();
  await sw.locator('xpath=..').click();
  await dana.page.getByRole('alertdialog', { name: tr('pymk.namesAskTitle'), exact: true }).getByRole('button', { name: tr('pymk.on'), exact: true }).click();
  await expect.poll(async () => (await dana.api<{ settings: { mutualNames: boolean } }>('/api/me')).settings.mutualNames).toBe(true);

  const card = (await ali.api<{ suggest: { mutualFriends: number; mutualNamed: { name: string }[] }[] }>('/api/friends')).suggest[0];
  expect(card.mutualFriends).toBe(3);
  expect(card.mutualNamed.map((p) => p.name)).toEqual([expect.stringMatching(/^Dana/)]);
  await ali.page.getByRole('navigation', { name: tr('nav.label') }).getByRole('button', { name: tr('tab.profile'), exact: true }).click();
  await ali.page.getByRole('button', { name: new RegExp(`^${tr('page.friends')}`) }).first().click();
  const friends = ali.page.getByRole('dialog', { name: tr('page.friends'), exact: true });
  await friends.getByRole('button', { name: three, exact: true }).click();
  const list = ali.page.getByRole('dialog', { name: tr('pymk.mutualTitle'), exact: true });
  await expect(list.getByRole('button', { name: /Dana/ })).toBeVisible();
  await expect(list.getByText(tr('pymk.andMore').replace('{n}', '2'), { exact: true })).toBeVisible();
  await expect(list.getByText(/Hidden|Private/)).toHaveCount(0);
  await ali.page.waitForTimeout(600); // the sheet's rise settled
  fs.mkdirSync('e2e/results/mutual', { recursive: true });
  fs.writeFileSync('e2e/results/mutual/mutual-390x844-dark.png', await ali.page.screenshot());
});
