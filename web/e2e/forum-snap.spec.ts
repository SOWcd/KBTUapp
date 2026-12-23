// The Forum (src/screens/forum: Feed, Post, Thread, Field, Write) for a person to look at, at 375 and 320 px in both
// themes (the snap-* projects): the feed, a post as the whole screen with its answers, the writing field, three of my
// own answers in a row, a post the AI refused, an anonymous post; the feed empty, loading and offline; and one
// recording of it in motion. Review pictures only (e2e/results/ux: looked at, never compared, never committed).
// Checks what the Forum promises: no filters, a post opens and Back closes it, the field says who signs, the plus
// stands clear of the corners.
import { test, expect, settled, type Phone } from './fixtures';
import ru from '../src/lib/i18n/ru';
import words from '../src/lib/i18n/forumb.ru';

const all = { ...ru, ...words };
const s = (k: keyof typeof all) => all[k] as string;
const FEED = '**/api/forum-posts/feed/page*';
const SIZES = [[375, 812], [320, 568]] as const;

async function forum(p: Phone) {
  const page = p.page;
  await page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: new RegExp(`^${s('tab.forum')}`) }).click();
  await expect(page.locator('[data-compose]')).toBeVisible();
  return page;
}
const saver = (p: Phone, width: number, theme: string) => async (step: string) => {
  await p.page.clock.fastForward(3000);
  await p.look(`forum ${step}`);
  if (process.env.PW_WS) await p.page.screenshot({ path: `e2e/results/ux/forum-${step}-${width}-${theme}.png`, animations: 'disabled' });
};
const open1 = (page: Phone['page'], id: number) => page.locator(`[data-post="${id}"] .open`).click({ position: { x: 200, y: 22 } }); // on its first line: a photo in the row is a button of its own

for (const [width, height] of SIZES) test.describe(`at ${width}`, () => {
  test.use({ viewport: { width, height }, deviceScaleFactor: 2 });

  test('the feed, a post with its answers, three of mine in a row, an anonymous post, the field', async ({ open }, info) => {
    const p = await settled(await open('Ali'));
    const page = await forum(p), save = saver(p, width, info.project.metadata.theme as string);
    await expect(page.locator('[data-post]')).not.toHaveCount(0);
    await expect(page.locator('[data-post="1"] article')).toContainText('hackathon');
    // the plus stands in the middle, clear of both corners (the menu button's) and of the bar under it
    const plus = (await page.locator('[data-compose]').boundingBox())!, bar = (await page.getByRole('navigation', { name: s('nav.label') }).boundingBox())!;
    expect(plus.x).toBeGreaterThan(width / 4);
    expect(plus.x + plus.width).toBeLessThan(width * 3 / 4);
    expect(plus.y + plus.height).toBeLessThanOrEqual(bar.y);
    await save('feed');

    // a post becomes the screen: its answers under it, the field at the end
    await open1(page, 1);
    const thread = page.getByRole('dialog', { name: s('fct.title'), exact: true });
    await expect(thread.getByText('I can do the design, count me in')).toBeVisible();
    await save('post');

    // three of mine one after another: the face and the name once
    const box = thread.getByRole('textbox'), send = thread.getByRole('button', { name: s('forumb.send'), exact: true });
    for (const w of ['I can take the backend', 'FastAPI and Postgres', 'Free on both days']) { await box.fill(w); await send.click(); await expect(box).toBeFocused(); }
    await expect(thread.locator('.row.sending')).toHaveCount(0);
    expect(await thread.locator('.row.mine.next').count()).toBeGreaterThanOrEqual(2);
    await save('three-in-a-row');

    // the face flips to a mask, and the field says so in words
    await thread.getByRole('switch', { name: s('forumb.face'), exact: true }).click();
    await expect(box).toHaveAttribute('placeholder', s('forumb.answerAnon'));
    await box.fill('Count me in too');
    await save('post-mask');
    await thread.getByRole('switch', { name: s('forumb.face'), exact: true }).click();
    await box.fill('');

    // Telegram's Back is the only way out
    await p.back.press();
    await expect(thread).toHaveCount(0);

    // an anonymous post: a mask and a nick, in the feed's row and on its own screen
    await open1(page, 2);
    await expect(thread.getByText('Same question here')).toBeVisible();
    await expect(thread.locator('article.post .face .mask')).toBeVisible();
    await save('anonymous');
    await p.back.press();
    await expect(thread).toHaveCount(0);

    // a new post is written over the feed
    await page.locator('[data-compose]').click();
    const write = page.getByRole('dialog', { name: s('fc.new'), exact: true });
    await write.getByRole('textbox', { name: s('fc.ph') }).fill('Anyone up for table tennis after classes today?');
    await save('write');
    await write.getByRole('switch', { name: s('forumb.face'), exact: true }).click();
    await save('write-mask');
    await write.getByRole('switch', { name: s('forumb.face'), exact: true }).click();
    await write.getByRole('button', { name: s('forumb.poll'), exact: true }).click();
    await write.getByRole('textbox', { name: s('forumb.option').replace('{n}', '1') }).fill('Yes');
    await write.getByRole('textbox', { name: s('forumb.option').replace('{n}', '2') }).fill('Tomorrow');
    await save('write-poll');
    await write.getByRole('button', { name: s('forumb.poll'), exact: true }).click();
    await write.getByRole('textbox', { name: s('fc.ph') }).fill('');
    await p.back.press();
    await expect(write).toHaveCount(0);
  });

  test('a post the AI refused, and one waiting for a moderator with its reason', async ({ open, page }, info) => {
    await page.route(/\/api\/forum-posts$/, (r) => (r.request().method() === 'POST'
      ? r.fulfill({ status: 400, json: { error: 'bad_input', message: 'ad', post: 951, appeal: true } }) : r.continue()));
    await page.route(/\/api\/forum-posts\/951\/why$/, (r) => r.fulfill({ json: { explain: { quote: 'half price', reason: 'This reads as an advertisement for a shop.', fix: 'Tell what you are looking for or giving away, without prices.' } } }));
    const p = await settled(await open('Ali'));
    p.allow(/\/api\/forum-posts|Failed to load resource/);
    await forum(p);
    await page.locator('[data-compose]').click();
    const write = page.getByRole('dialog', { name: s('fc.new'), exact: true });
    await write.getByRole('textbox', { name: s('fc.ph') }).fill('Coffee at half price near the main gate, come by today');
    await write.getByRole('button', { name: s('fc.post') }).click();
    const mine = page.locator('[data-post] article', { hasText: 'Coffee at half price' });
    await expect(mine).toContainText(s('fc.refused'));
    await expect(mine).toContainText('This reads as an advertisement');
    const save = saver(p, width, info.project.metadata.theme as string);
    await save('refused');
    // my own held post (qa's seed): "with a moderator" and the AI's reason, to me alone
    const held = page.locator('[data-post="4"] article');
    await held.scrollIntoViewIfNeeded();
    await expect(held).toContainText('physics teacher');
    await save('held');
  });
});

test.describe('at 375: the feed with nothing to show', () => {
  test.use({ viewport: { width: 375, height: 812 }, deviceScaleFactor: 2 });
  test('nothing in it', async ({ open, page }, info) => {
    await page.route(FEED, (r) => r.fulfill({ json: { posts: [], cursor: null } }));
    const p = await settled(await open('Dana'));
    await forum(p);
    await expect(page.getByRole('heading', { name: s('forumb.empty'), exact: true })).toBeVisible();
    await saver(p, 375, info.project.metadata.theme as string)('empty');
  });

  test('while it loads', async ({ open, page }, info) => {
    await page.route(FEED, () => { /* never answered: the feed stays on its way */ });
    const p = await settled(await open('Dana'));
    await forum(p);
    await expect(page.locator('.page .sk')).toHaveCount(5);
    await saver(p, 375, info.project.metadata.theme as string)('loading');
  });

  test('a failed load offers Retry, and the retry brings the feed', async ({ open, page }, info) => {
    let down = true;
    await page.route(FEED, (r) => (down ? r.abort('failed') : r.continue()));
    const p = await settled(await open('Dana'));
    p.allow(/forum-posts|ERR_FAILED|Failed to load resource/);
    await forum(p);
    const retry = page.locator('section[aria-hidden="false"]').getByRole('button', { name: s('common.retry'), exact: true });
    await expect(retry).toBeVisible();
    await saver(p, 375, info.project.metadata.theme as string)('offline');
    down = false;
    await retry.click();
    await expect(page.locator('[data-post="1"]')).toBeVisible();
  });
});

test.describe('in motion', () => {
  test.use({ viewport: { width: 375, height: 812 }, deviceScaleFactor: 2, reducedMotion: 'no-preference', video: { mode: 'on', size: { width: 375, height: 812 } } });
  test('a post rises out of its row, three answers go in a row, the face flips, the field opens from the plus', async ({ open }, info) => {
    test.skip(info.project.metadata.theme !== 'dark' || !process.env.PW_WS, 'one recording, from the Linux image');
    const p = await settled(await open('Ali'));
    const page = await forum(p), wait = (ms: number) => page.waitForTimeout(ms);
    await wait(900);
    await open1(page, 2);
    const thread = page.getByRole('dialog', { name: s('fct.title'), exact: true });
    await expect(thread.getByText('Same question here')).toBeVisible();
    await wait(1300);
    const box = thread.getByRole('textbox');
    for (const w of ['Until six, I checked', 'The third floor is quieter', 'Bring your ID']) {
      await box.pressSequentially(w, { delay: 40 });
      await thread.getByRole('button', { name: s('forumb.send'), exact: true }).click();
      await wait(500);
    }
    await wait(700);
    await thread.getByRole('switch').click();
    await wait(900);
    await thread.getByRole('switch').click();
    await wait(600);
    await p.back.press();
    await expect(thread).toHaveCount(0);
    await wait(900);
    await page.locator('[data-compose]').click();
    const write = page.getByRole('dialog', { name: s('fc.new'), exact: true });
    await write.getByRole('textbox', { name: s('fc.ph') }).pressSequentially('Table tennis after classes?', { delay: 45 });
    await wait(600);
    await write.getByRole('switch').click();
    await wait(1100);
    await write.getByRole('switch').click();
    await write.getByRole('textbox', { name: s('fc.ph') }).fill('');
    await p.back.press();
    await expect(write).toHaveCount(0);
    await wait(700);
    const video = page.video();
    await page.close();
    await video?.saveAs('e2e/results/ux/forum.webm');
  });
});
