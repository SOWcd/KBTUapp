// The Forum's two roads from a heart to a word (src/screens/forum/Post.svelte): the empty field in the row of a post
// nobody answered, the "Reply" button after my own reaction, both on one post (the field, lit), the answer they open
// and the writing field with its poll offer, at 375 and 320 px in both themes. Review pictures (e2e/results/ux: looked
// at, never compared, never committed), and the checks of what the two promise.
import { test, expect, settled, type Phone } from './fixtures';
import ru from '../src/lib/i18n/ru';
import words from '../src/lib/i18n/forumb.ru';

const all = { ...ru, ...words };
const s = (k: keyof typeof all) => all[k] as string;

async function forum(p: Phone) {
  const page = p.page;
  await page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: new RegExp(`^${s('tab.forum')}`) }).click();
  await expect(page.locator('[data-compose]')).toBeVisible();
  return page;
}
const heart = async (page: Phone['page'], id: number) => {
  await page.locator(`[data-post="${id}"] .rx`).click();
  await page.locator(`[data-post="${id}"] .five button`).first().click();
};

for (const [width, height] of [[375, 812], [320, 568]] as const) test.describe(`at ${width}`, () => {
  test.use({ viewport: { width, height }, deviceScaleFactor: 2 });
  test('the feed, the answer and the writing field', async ({ open }, info) => {
    const p = await settled(await open('Ali'));
    const page = await forum(p), theme = info.project.metadata.theme as string;
    const save = async (step: string) => {
      await page.clock.fastForward(3000);
      await p.look(`forum alive ${step}`);
      if (process.env.PW_WS) await page.screenshot({ path: `e2e/results/ux/forum-alive-${step}-${width}-${theme}.png`, animations: 'disabled' });
    };
    // the unanswered post's row and the answered one's in one picture, clear of the plus
    const both = () => page.locator('[data-post="2"]').evaluate((el) => { const s = el.closest('.scroll')!; s.scrollTop += el.getBoundingClientRect().bottom - innerHeight + 170; });
    // post 3 has no answers, post 2 has two
    const first = page.locator('[data-post="3"] .say'), next = page.locator('[data-post="2"] .say');
    await expect(first).toHaveText(s('forumb.first'));
    await expect(first).not.toHaveClass(/\blit\b/);
    await expect(page.locator('.say')).toHaveCount(1);
    const row = (await page.locator('[data-post="3"]').boundingBox())!.height;
    await heart(page, 2);
    await expect(next).toContainText(s('forumb.reply'));
    await both();
    await save('feed');
    // both on one post are one thing: the same field, lit; no row grows
    await heart(page, 3);
    await expect(first).toHaveText(s('forumb.first'));
    await expect(first).toHaveClass(/\blit\b/);
    await expect(page.locator('[data-post="3"] footer button')).toHaveCount(2);
    expect((await page.locator('[data-post="3"]').boundingBox())!.height).toBe(row);
    await both();
    await save('feed-lit');

    // one tap: the post is the screen and its field has the focus
    const thread = page.getByRole('dialog', { name: s('fct.title'), exact: true }), box = thread.getByRole('textbox');
    const back = async () => { await p.back.press(); await expect(thread).toHaveCount(0); };
    await next.click();
    await expect(box).toBeFocused();
    await back();
    await expect(next).toHaveCount(0); // offered once
    await first.click();
    await expect(box).toBeFocused();
    await box.fill('I saw one at the front desk this morning');
    await save('answer');
    await thread.getByRole('button', { name: s('forumb.send'), exact: true }).click();
    await expect(thread.locator('.row.sending')).toHaveCount(0);
    await expect(thread.locator('.row.mine')).toContainText('front desk');
    await back();

    // a new post: the poll is offered in words once they ask something
    await page.locator('[data-compose]').click();
    const write = page.getByRole('dialog', { name: s('fc.new'), exact: true }), offer = write.getByRole('button', { name: s('forumb.pollAsk'), exact: true });
    const text = write.getByRole('textbox', { name: s('fc.ph') });
    await text.fill('Board games on Friday evening, who is in');
    await expect(offer).toHaveCount(0);
    await save('write');
    await text.fill('Board games on Friday evening, who is in?');
    await expect(offer).toBeVisible();
    await save('write-ask');
    await offer.click();
    await expect(offer).toHaveCount(0);
    await write.getByRole('textbox', { name: s('forumb.option').replace('{n}', '1') }).fill('I am in');
    await write.getByRole('button', { name: s('forumb.poll'), exact: true }).click(); // the tool takes it off again
    await text.fill('');
    await p.back.press();
    await expect(write).toHaveCount(0);
  });
});

test('a post about distress and an ask for help are never prompted', async ({ open, page }) => {
  await page.route('**/api/forum-posts/feed/page*', async (r) => {
    const res = await r.fetch(), feed = await res.json() as { posts: { id: number; comments: number; sensitive?: boolean; help?: object }[] };
    for (const post of feed.posts) {
      if (post.id === 3) post.sensitive = true;
      if (post.id === 2) Object.assign(post, { comments: 0, help: { until: 4e9, coming: 0, me: false } });
    }
    await r.fulfill({ response: res, json: feed });
  });
  const p = await forum(await settled(await open('Ali')));
  await expect(p.locator('[data-post="2"] .coming')).toBeVisible();
  await heart(p, 3);
  await expect(p.locator('[data-post="3"] .rx')).toHaveAttribute('aria-pressed', 'true');
  await expect(p.locator('.say')).toHaveCount(0);
  await page.unrouteAll({ behavior: 'wait' }); // a feed read still on its way fails when the page closes
});
