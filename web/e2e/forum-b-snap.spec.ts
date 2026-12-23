// The Forum's second look (the address ?forum=b; src/versions/forum-b) at 375 px in both themes (the snap-* projects):
// the feed, a post as the whole screen with its answers, the field flipped to a mask, the new post's field; the feed
// empty and still loading; and one recording of it in motion. Review pictures only (e2e/results/ux: looked at, never
// compared, never committed). Checks what the look promises: no filters, a post opens and Back closes it, the field
// says who signs.
import { test, expect, settled, type Phone } from './fixtures';
import ru from '../src/lib/i18n/ru';
import words from '../src/lib/i18n/forumb.ru';

const all = { ...ru, ...words };
const s = (k: keyof typeof all) => all[k] as string;
const FEED = '**/api/forum-posts/feed/page*';
test.use({ viewport: { width: 375, height: 812 }, deviceScaleFactor: 2, video: { mode: 'on', size: { width: 375, height: 812 } } });

async function forum(p: Phone) {
  const page = p.page;
  await page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: new RegExp(`^${s('tab.forum')}`) }).click();
  await expect(page.getByRole('button', { name: s('forumb.new'), exact: true })).toBeVisible();
  return page;
}
const saver = (p: Phone, theme: string) => async (step: string) => {
  await p.page.clock.fastForward(3000);
  await p.look(`forum-b ${step}`);
  if (process.env.PW_WS) await p.page.screenshot({ path: `e2e/results/ux/forum-b-${step}-${theme}.png`, animations: 'disabled' });
};

test('the feed, a post with its answers, the field', async ({ open }, info) => {
  const p = await settled(await open('Dana', { path: '/?forum=b' }));
  const page = await forum(p), save = saver(p, info.project.metadata.theme as string);
  await expect(page.locator('[data-post]')).not.toHaveCount(0);
  await expect(page.getByRole('button', { name: /hackathon/ })).toBeVisible();
  await save('feed');

  // a post becomes the screen: its answers under it, the field at the end
  await page.locator('[data-post="1"] .open').click({ position: { x: 200, y: 22 } }); // on its first line: a photo in the row is a button of its own
  const thread = page.getByRole('region', { name: s('forumb.post'), exact: true });
  await expect(thread.getByText('I can do the design, count me in')).toBeVisible();
  await expect(thread.getByRole('textbox')).toHaveAttribute('placeholder', new RegExp(s('forumb.answerAs').replace('{name}', '.+')));
  await save('post');

  // the face flips to a mask, and the field says so in words
  await thread.getByRole('switch', { name: s('forumb.face'), exact: true }).click();
  await expect(thread.getByRole('textbox')).toHaveAttribute('placeholder', s('forumb.answerAnon'));
  await thread.getByRole('textbox').fill('Count me in too');
  await save('post-mask');
  await thread.getByRole('switch', { name: s('forumb.face'), exact: true }).click();
  await thread.getByRole('textbox').fill('');

  // Telegram's Back is the only way out
  await p.back.press();
  await expect(thread).toHaveCount(0);

  // a new post is written over the feed
  await page.getByRole('button', { name: s('forumb.new'), exact: true }).click();
  const write = page.getByRole('dialog', { name: s('forumb.new'), exact: true });
  await write.getByRole('textbox').fill('Anyone up for table tennis after classes today?');
  await save('write');
  await write.getByRole('button', { name: s('forumb.poll'), exact: true }).click();
  await write.getByRole('textbox', { name: s('forumb.option').replace('{n}', '1') }).fill('Yes');
  await write.getByRole('textbox', { name: s('forumb.option').replace('{n}', '2') }).fill('Tomorrow');
  await save('write-poll');
  await write.getByRole('textbox').first().fill('');
  await p.back.press();
  await expect(write).toHaveCount(0);
});

test('the feed with nothing in it', async ({ open, page }, info) => {
  await page.route(FEED, (r) => r.fulfill({ json: { posts: [], cursor: null } }));
  const p = await settled(await open('Dana', { path: '/?forum=b' }));
  await forum(p);
  await expect(page.getByRole('heading', { name: s('forumb.empty'), exact: true })).toBeVisible();
  await saver(p, info.project.metadata.theme as string)('empty');
});

test('the feed while it loads', async ({ open, page }, info) => {
  await page.route(FEED, () => { /* never answered: the feed stays on its way */ });
  const p = await settled(await open('Dana', { path: '/?forum=b' }));
  await forum(p);
  await expect(page.locator('.page .sk')).toHaveCount(5);
  await saver(p, info.project.metadata.theme as string)('loading');
});

test.describe('in motion', () => {
  test.use({ reducedMotion: 'no-preference' });
  test('a post rises out of its row, the face flips, the field opens from the plus', async ({ open }, info) => {
    test.skip(info.project.metadata.theme !== 'dark' || !process.env.PW_WS, 'one recording, from the Linux image');
    const p = await settled(await open('Dana', { path: '/?forum=b' }));
    const page = await forum(p), wait = (ms: number) => page.waitForTimeout(ms);
    await wait(900);
    await page.locator('[data-post="2"] .open').click({ position: { x: 200, y: 22 } }); // on its first line: a photo in the row is a button of its own
    const thread = page.getByRole('region', { name: s('forumb.post'), exact: true });
    await expect(thread.getByText('It was open last Sunday till six')).toBeVisible();
    await wait(1300);
    await thread.getByRole('switch').click();
    await wait(900);
    await thread.getByRole('textbox').pressSequentially('Until six, I checked', { delay: 45 });
    await wait(700);
    await thread.getByRole('switch').click();
    await wait(700);
    await thread.getByRole('textbox').fill('');
    await p.back.press();
    await expect(thread).toHaveCount(0);
    await wait(900);
    await page.getByRole('button', { name: s('forumb.new'), exact: true }).click();
    const write = page.getByRole('dialog', { name: s('forumb.new'), exact: true });
    await write.getByRole('textbox').pressSequentially('Table tennis after classes?', { delay: 45 });
    await wait(600);
    await write.getByRole('switch').click();
    await wait(1100);
    await write.getByRole('switch').click();
    await write.getByRole('textbox').fill('');
    await p.back.press();
    await expect(write).toHaveCount(0);
    await wait(700);
    const video = page.video();
    await page.close();
    await video?.saveAs('e2e/results/ux/forum-b.webm');
  });
});
