// The app's asks to come into its Telegram channel, its group and the Forum's channel (src/screens/join, server
// logic/appchats.py), in both looks, at 375 px in both themes (the snap-* projects). Review pictures only
// (e2e/results/ux: looked at, never compared, never committed). Checks what the asks promise: nothing while the switch
// is off, never at the entry, a "no" ends it on the server.
import { test, expect, settled, type Phone, type Qa } from './fixtures';
import ru from '../src/lib/i18n/ru';

const s = (k: keyof typeof ru) => ru[k] as string;
const ALI = 2, DAY = 86400;
type Look = 'a' | 'b';

/** The switch on; Telegram has said Ali is in none of the three; his account is days old; the bot can write to him (no
 *  other moment this launch). */
const on = (qa: Qa, look: Look, now: number) => qa.sql(`INSERT OR REPLACE INTO meta (key, value) VALUES ('join_ask', '${look}');
  INSERT INTO app_chats (user_id, known, checked_at) VALUES (${ALI}, 7, ${now}) ON CONFLICT (user_id) DO UPDATE SET known = 7, channel = 0, grp = 0, forum = 0, checked_at = ${now};
  UPDATE users SET created_at = created_at - 5 * ${DAY}, can_dm = 1 WHERE id = ${ALI};`);
/** He said no to the channel a month ago and is here most days: the group's turn. */
const active = (qa: Qa, look: Look, now: number) => qa.sql(`INSERT INTO join_asks (user_id, kind, look, said, at) VALUES (${ALI}, 'channel', '${look}', 'no', ${now - 30 * DAY});
  ${[0, 1, 2, 3, 4].map((i) => `INSERT OR IGNORE INTO visits (day, user_id) VALUES (${Math.floor((now + 5 * 3600) / DAY) - i}, ${ALI});`).join('\n')}
  INSERT INTO fchan_posts (user_id, body, status, created_at) VALUES (${ALI}, 'Who is going to the hackathon?', 'gone', ${now - DAY});`);
const shot = async (p: Phone, step: string, theme: string) => {
  await p.page.clock.fastForward(1500);
  await p.look(`come ${step}`);
  if (process.env.PW_WS) await p.page.screenshot({ path: `e2e/results/ux/come-${step}-${theme}.png`, animations: 'disabled' });
};
/** Something opened and closed: the first free screen after the entry. */
async function lookedAtSomething(p: Phone) {
  await p.page.getByRole('button', { name: 'Board games night', exact: true }).first().click();
  await expect(p.page.getByRole('dialog').first()).toBeVisible();
  await p.page.clock.fastForward(1000);
  await p.back.press();
  await expect(p.page.getByRole('dialog')).toHaveCount(0);
}
const forumTab = (p: Phone) => p.page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: new RegExp(`^${s('tab.forum')}`) }).click();
const due = async (p: Phone) => (await p.api<{ join?: unknown }>('/api/me')).join;
const card = (p: Phone, key: keyof typeof ru) => p.page.getByRole('region', { name: s(key), exact: true });
async function sheet(p: Phone) {
  const d = p.page.getByRole('dialog', { name: s('come.cap'), exact: true });
  for (let i = 0; i < 5 && !(await d.isVisible()); i++) await p.page.clock.fastForward(1000); // the moments' queue polls
  await expect(d).toBeVisible();
  return d;
}

test('off: nobody is asked anywhere', async ({ open, qa }, info) => {
  on(qa, 'a', info.project.metadata.now as number);
  qa.sql(`DELETE FROM meta WHERE key = 'join_ask';`);
  const p = await settled(await open('Ali'));
  expect(await due(p)).toBeUndefined();
  await lookedAtSomething(p);
  await forumTab(p);
  await p.page.clock.fastForward(3000);
  await expect(p.page.getByText(s('come.no'))).toHaveCount(0);
});

test('look A: a card in the flow, for the channel, the group and the Forum', async ({ open, qa }, info) => {
  const now = info.project.metadata.now as number, theme = info.project.metadata.theme as string;
  on(qa, 'a', now);
  let p = await settled(await open('Ali'));
  await expect(card(p, 'come.channel')).toHaveCount(0); // never the entry's first sight
  await lookedAtSomething(p);
  await expect(card(p, 'come.channel')).toBeVisible();
  await shot(p, 'a-channel', theme);
  await card(p, 'come.channel').getByRole('button', { name: s('come.no'), exact: true }).click();
  await expect(card(p, 'come.channel')).toHaveCount(0);
  await expect.poll(() => due(p)).toBeUndefined();

  // the Forum's own, on another day: there before the tab is opened, and a no is final
  qa.sql(`UPDATE join_asks SET at = at - 2 * ${DAY};`);
  p = await settled(await open('Ali'));
  await forumTab(p);
  await expect(card(p, 'come.forum')).toBeVisible();
  await shot(p, 'a-forum', theme);
  await card(p, 'come.forum').getByRole('button', { name: s('come.no'), exact: true }).click();
  await expect(card(p, 'come.forum')).toHaveCount(0);

  qa.sql(`DELETE FROM join_asks;`);
  active(qa, 'a', now);
  p = await settled(await open('Ali'));
  await lookedAtSomething(p);
  await expect(card(p, 'come.group')).toBeVisible();
  await shot(p, 'a-group', theme);
});

test('look B: a sheet once the screen is free, for the channel, the group and the Forum', async ({ open, qa }, info) => {
  const now = info.project.metadata.now as number, theme = info.project.metadata.theme as string;
  on(qa, 'b', now);
  let p = await settled(await open('Ali'));
  await p.page.clock.fastForward(5000);
  await expect(p.page.getByRole('dialog')).toHaveCount(0); // never at the entry
  await lookedAtSomething(p);
  let d = await sheet(p);
  await expect(d.getByText(s('come.channel2'))).toBeVisible();
  await shot(p, 'b-channel', theme);
  await d.getByRole('button', { name: s('come.no'), exact: true }).click();
  await expect(p.page.getByRole('dialog')).toHaveCount(0);
  await expect.poll(() => due(p)).toBeUndefined();

  qa.sql(`UPDATE join_asks SET at = at - 2 * ${DAY};`);
  p = await settled(await open('Ali'));
  await forumTab(p);
  d = await sheet(p);
  await expect(d.getByText(s('come.forumTgSub'))).toBeVisible();
  await shot(p, 'b-forum', theme);
  await d.getByRole('button', { name: s('come.no'), exact: true }).click();

  qa.sql(`DELETE FROM join_asks;`);
  active(qa, 'b', now);
  p = await settled(await open('Ali'));
  await lookedAtSomething(p);
  d = await sheet(p);
  await expect(d.getByText(s('come.group1'))).toBeVisible();
  await shot(p, 'b-group', theme);
});
