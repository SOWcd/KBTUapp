// A club's own voice in the Forum (`admin forum clubs on`) for a person to look at, at 375 px in both themes: the
// choice in the writing window, the club's post in the feed, the choice in an answer's field, a club's answer. Review
// pictures only (e2e/results/ux: never compared, never committed). Checks what it promises: a leader starts as
// themselves, a club and a mask are never both, the club's name opens the club, a reader is told nothing of who wrote it.
import { test, expect, settled, type Phone } from './fixtures';
import ru from '../src/lib/i18n/ru';
import words from '../src/lib/i18n/forumb.ru';

const all = { ...ru, ...words };
const s = (k: keyof typeof all) => all[k] as string;
test.use({ viewport: { width: 375, height: 812 }, deviceScaleFactor: 2 });

const CLUB = 'Open Mic Club';
const saver = (p: Phone, theme: string) => async (step: string) => {
  await p.page.clock.fastForward(3000);
  await p.look(`clubs ${step}`);
  if (process.env.PW_WS) await p.page.screenshot({ path: `e2e/results/ux/forum-clubs-${step}-375-${theme}.png`, animations: 'disabled' });
};
const forum = (p: Phone) => p.page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: new RegExp(`^${s('tab.forum')}`) }).click();

test('a leader writes as the club, in the same window', async ({ open, qa }, info) => {
  qa.sql("INSERT OR REPLACE INTO meta (key, value) VALUES ('forum_clubs', 'on');");
  const p = await settled(await open('Dana')), page = p.page, save = saver(p, info.project.metadata.theme as string);
  await forum(p);
  await expect(page.locator('[data-post="1"]')).toBeVisible();
  await page.getByRole('button', { name: s('fc.new'), exact: true }).click();
  const write = page.getByRole('dialog', { name: s('fc.new'), exact: true });
  const from = write.getByRole('group', { name: s('forumb.from') }), as = (n: string) => from.getByRole('button', { name: n, exact: true });
  const mask = write.getByRole('switch', { name: s('forumb.face') });
  await expect(as(s('cm.asMe'))).toHaveAttribute('aria-pressed', 'true');
  await as(CLUB).click();
  await expect(write.getByText(s('forumb.clubNote'))).toBeVisible();
  await mask.click(); // a mask lets go of the club, and the club of the mask
  await expect(as(CLUB)).toHaveAttribute('aria-pressed', 'false');
  await as(CLUB).click();
  await expect(mask).toHaveAttribute('aria-checked', 'false');
  await write.getByRole('textbox', { name: s('fc.ph') }).fill('Open stage this Friday at 18:30. Five minutes each, first time is welcome. Who is in?');
  await save('write');
  await write.getByRole('button', { name: s('fc.post'), exact: true }).click();
  await expect(write).toHaveCount(0);
  await expect(page.locator('article', { hasText: 'Open stage this Friday' }).getByRole('button', { name: CLUB }).first()).toBeVisible();

  await page.locator('[data-post="1"] .open').click({ position: { x: 200, y: 22 } });
  const thread = page.getByRole('dialog', { name: s('fct.title'), exact: true }), box = thread.getByRole('textbox');
  await box.click();
  await thread.getByRole('button', { name: CLUB, exact: true }).click();
  await box.fill('We have a projector and a stage, take them');
  await save('answer-write');
});

test('a reader sees the club, its answer too, and not who wrote them', async ({ open, qa }, info) => {
  qa.sql(`INSERT OR REPLACE INTO meta (key, value) VALUES ('forum_clubs', 'on');
    INSERT INTO fchan_posts (id, user_id, body, anon, status, tg_msg, created_at, posted_at, sign, org_id) SELECT 60, 1,
      'Open stage this Friday at 18:30. Five minutes each, first time is welcome. Who is in?', 0, 'live', 160, max(created_at), max(created_at), '${CLUB}', 1 FROM fchan_posts;
    INSERT INTO meta (key, value) VALUES ('fchcopy:160', '460');
    INSERT INTO fchan_comments (msg_id, post_id, user_id, at, body, name) SELECT 760, 60, 3, max(at) + 1, 'Can I come with a guitar?', 'Bota A.' FROM fchan_comments;
    INSERT INTO fchan_replies (id, post_id, comment_msg, body, status, tg_msg, created_at, published_at) SELECT 90, 60, 760, 'Yes, and we have an amplifier. Come at six for a sound check.', 'live', 761, max(at), max(at) + 1 FROM fchan_comments;
    INSERT INTO fchan_signed (reply_id, user_id, anon, org_id) VALUES (90, 1, 0, 1);`);
  const p = await settled(await open('Ali')), page = p.page, save = saver(p, info.project.metadata.theme as string);
  await forum(p);
  const row = page.locator('[data-post="60"]');
  await expect(row.getByRole('button', { name: CLUB }).first()).toBeVisible();
  await expect(row).not.toContainText('Dana');
  await save('feed');
  await row.locator('.open').click({ position: { x: 300, y: 22 } });
  const thread = page.getByRole('dialog', { name: s('fct.title'), exact: true });
  await expect(thread.locator('.row', { hasText: 'amplifier' }).getByRole('button', { name: CLUB }).first()).toBeVisible();
  await expect(thread.getByRole('group', { name: s('forumb.from') })).toHaveCount(0); // no club of mine: the field as always
  await expect(thread).not.toContainText('Dana');
  await save('thread');
  await thread.locator('.row', { hasText: 'amplifier' }).locator('button.name').click();
  await expect(page.getByRole('dialog').filter({ hasText: CLUB }).last()).toBeVisible();
});
