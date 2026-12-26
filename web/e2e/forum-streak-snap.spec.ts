// The Forum's flame (server logic/fchannel_streak: days in a row under one's own name) for a person to look at, before
// and after its switch, at 375 and 320 px in both themes: the feed, the comments, the profile, the medal. Review
// pictures only (e2e/results/ux). Checks what it promises: no row by a name grows or wraps, a mask carries none.
import { test, expect, settled, reload, type Phone } from './fixtures';
import ru from '../src/lib/i18n/ru';
import words from '../src/lib/i18n/forumb.ru';

const all = { ...ru, ...words };
const s = (k: keyof typeof all) => all[k] as string;
// Ali 5 days, Dana 23, Bota 128 (the widest a year is likely to bring), all under an old post of Bota's
const days = (uid: number, n: number) => `
  WITH RECURSIVE d(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM d WHERE i < ${n - 1})
  INSERT INTO fchan_comments (msg_id, post_id, user_id, at, body, name) SELECT ${uid * 1000 + 5000} + i, 90, ${uid}, (SELECT max(created_at) FROM fchan_posts WHERE id = 3) - i * 86400, 'Hello', 'Someone' FROM d;`;
const SEED = `
  INSERT INTO fchan_posts (id, user_id, body, anon, status, tg_msg, created_at, posted_at, sign) SELECT 90, 3, 'An old post', 0, 'live', 190, created_at - 130 * 86400, created_at - 130 * 86400, 'Bota' FROM fchan_posts WHERE id = 3;
  UPDATE users SET tg_first_name = 'Aleksandr-Nurmukhammed', tg_last_name = 'Konstantinopolsky' WHERE id = 2;
  UPDATE students SET first_name = 'Aleksandr-Nurmukhammed', last_name = 'Konstantinopolsky' WHERE user_id = 2;
  ${days(1, 23)}${days(2, 5)}${days(3, 128)}
  INSERT INTO fchan_comments (msg_id, post_id, user_id, at, body, name) SELECT 4999, 1, 2, max(at) + 1, 'Friday at six then', 'Someone' FROM fchan_comments WHERE post_id = 1;`;
const ON = `
  INSERT OR REPLACE INTO meta (key, value) VALUES ('forum_streak', 'medal');
  INSERT OR REPLACE INTO achievement_levels (user_id, code, level, reached_at, seen) SELECT id, 'forum', 3, created_at, 3 FROM users WHERE id = 1;`;

for (const [width, height] of [[375, 812], [320, 568]] as const) test.describe(`at ${width}`, () => {
  test.use({ viewport: { width, height }, deviceScaleFactor: 2 });
  test('the flame and its medal, before and after', async ({ open, qa }, info) => {
    test.slow(); // the whole road twice
    qa.sql(SEED);
    const p: Phone = await settled(await open('Dana')), page = p.page, theme = info.project.metadata.theme as string;
    const tab = (k: 'tab.forum' | 'tab.profile') => page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: new RegExp(`^${s(k)}`) }).click();
    const rounds: Record<string, number[]> = {};
    for (const step of ['before', 'after'] as const) {
      const on = step === 'after', heights: number[] = [];
      const save = async (what: string) => {
        await page.clock.fastForward(3000);
        await p.look(`streak ${what} ${step}`);
        if (process.env.PW_WS) await page.screenshot({ path: `e2e/results/ux/forum-streak-${what}-${step}-${width}-${theme}.png`, animations: 'disabled' });
      };
      const tall = async (sel: string) => { heights.push(...await page.locator(sel).evaluateAll((els) => els.map((e) => Math.round(e.getBoundingClientRect().height * 10) / 10))); };
      if (on) { qa.sql(ON); await reload(page); await settled(p); }

      await tab('tab.forum');
      const post = (id: number) => page.locator(`[data-post="${id}"]`);
      await expect(post(1)).toContainText('hackathon');
      await expect(post(1).locator('.days')).toHaveCount(on ? 1 : 0);
      await expect(post(2).locator('.days')).toHaveCount(0); // a mask, Dana's own
      await tall('[data-post="1"] header, [data-post="2"] header, [data-post="3"] header');
      await save('feed');

      await post(1).locator('.open').click({ position: { x: 200, y: 22 } });
      const thread = page.getByRole('dialog', { name: s('fct.title'), exact: true });
      await expect(thread.getByText('Friday at six then')).toBeVisible();
      await expect(thread.locator('.row .days')).toHaveCount(on ? 3 : 0);
      await tall('.row header');
      await thread.locator('.sc').evaluate((el) => el.scrollTo(0, el.scrollHeight));
      await save('comments');
      await p.back.press();
      await expect(thread).toHaveCount(0);

      await tab('tab.profile');
      await expect(page.locator('.hang .nm .days')).toHaveCount(on ? 1 : 0);
      await tall('.hang .nm');
      await save('profile');
      if (on) {
        await page.locator('.hang .nm .lit').click();
        await expect(page.locator('.toast')).toContainText('23');
        await page.clock.fastForward(10_000);
      }
      await page.locator('.shelf .sh').click();
      const awards = page.getByRole('dialog', { name: s('page.awards') });
      const medal = awards.locator('.ach', { hasText: s('ach.forum.name') }).first();
      await expect(awards.locator('.ach').first()).toBeVisible();
      await expect(awards.locator('.ach', { hasText: s('ach.forum.name') })).toHaveCount(on ? 1 : 0);
      if (on) await medal.scrollIntoViewIfNeeded();
      await save('awards');
      if (on) {
        await medal.click();
        await expect(page.getByText(s('ach.forum.how'))).toBeVisible();
        await save('medal');
      }
      rounds[step] = heights;
    }
    expect(rounds.after).toEqual(rounds.before); // the flame makes no row by a name taller
  });
});
