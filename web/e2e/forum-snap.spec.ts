// The Forum (src/screens/forum: Feed, Post, Thread, Field, Write) for a person to look at, at 375 and 320 px in both
// themes (the snap-* projects): the feed, a post as the whole screen with its answers, the writing field, three of my
// own answers in a row, a post the AI refused, an anonymous post; the feed empty, loading and offline (the recording:
// e2e/forum-film-snap.spec.ts). Review pictures only (e2e/results/ux: looked at, never compared, never committed).
// Checks what the Forum promises: no filters, a post opens and Back closes it, the field says who signs, the plus
// stands clear of the corners.
import { test, expect, settled, type Phone } from './fixtures';
import ru from '../src/lib/i18n/ru';
import words from '../src/lib/i18n/forumb.ru';
import kk from '../src/lib/i18n/kk';
import kkWords from '../src/lib/i18n/forumb.kk';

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
    await save('write-empty');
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

  // the writing field as its author meets it: signed and under a mask, the keyboard down and up. No browser here has
  // an on-screen keyboard: the phone's report is stood in (as in keyboard.spec.ts) and a plain slab is drawn where it
  // would be, so a person sees what it leaves of the field
  test('the writing field: signed and anonymous, the keyboard down and up', async ({ open, page }, info) => {
    const KB = width < 360 ? 253 : 291; // an iPhone's own, with its suggestions' bar
    await page.addInitScript(() => {
      const real = window.visualViewport!, ev = new EventTarget(), w = window as unknown as { __kb: (px: number) => void };
      let kb = 0;
      const fake = {
        get width() { return real.width; }, get height() { return innerHeight - kb; }, offsetTop: 0, offsetLeft: 0,
        get pageTop() { return scrollY; }, pageLeft: 0, scale: 1,
        addEventListener: ev.addEventListener.bind(ev), removeEventListener: ev.removeEventListener.bind(ev),
      };
      Object.defineProperty(window, 'visualViewport', { get: () => fake, configurable: true });
      w.__kb = (px) => {
        kb = px; ev.dispatchEvent(new Event('resize'));
        document.getElementById('kb-slab')?.remove();
        if (!px) return;
        const slab = document.createElement('div');
        slab.id = 'kb-slab'; slab.setAttribute('aria-hidden', 'true');
        slab.style.cssText = `position:fixed;left:0;right:0;bottom:0;height:${px}px;z-index:2147483647;pointer-events:none;background:${document.documentElement.dataset.theme === 'light' ? '#d2d5db' : '#2b2b2d'}`;
        document.body.append(slab);
      };
    });
    const p = await settled(await open('Ali'));
    await forum(p);
    const save = saver(p, width, info.project.metadata.theme as string);
    const keyboard = (px: number) => page.evaluate((h) => (window as unknown as { __kb: (px: number) => void }).__kb(h), px);
    await page.locator('[data-compose]').click();
    const write = page.getByRole('dialog', { name: s('fc.new'), exact: true });
    const box = write.getByRole('textbox', { name: s('fc.ph') }), mask = write.getByRole('switch', { name: s('forumb.face'), exact: true });
    // no keyboard yet (a computer, a phone with a real one): the card rests at the screen's end
    await box.fill('Anyone up for table tennis after classes today?');
    await save('write-signed-kbdown');
    // signed: the name stands by the words, the switch is off
    await expect(mask).toHaveAttribute('aria-checked', 'false');
    await expect(write.locator('.as')).toHaveText('Ali N');
    await mask.click();
    await save('write-anon-kbdown');
    await write.getByRole('button', { name: s('fc.about'), exact: true }).click();
    await save('write-anon-about-kbdown');
    await write.getByRole('button', { name: s('fc.about'), exact: true }).click();
    await mask.click();
    await keyboard(KB);
    // the keyboard covers neither the words nor Send, and the card is no taller than its own things
    const clear = async (grown = false) => {
      await expect.poll(() => page.evaluate(() => Math.round(document.querySelector('.write .pen')!.getBoundingClientRect().bottom) - (innerHeight - Math.round(innerHeight - window.visualViewport!.height)))).toBe(-8);
      const edge = height - KB, card = (await write.locator('.pen').boundingBox())!;
      for (const el of [...(grown ? [] : [box]), write.getByRole('button', { name: s('fc.post'), exact: true }), mask]) {
        const b = (await el.boundingBox())!;
        expect(b.y, 'under the top').toBeGreaterThanOrEqual(card.y);
        expect(b.y + b.height, 'over the keyboard').toBeLessThanOrEqual(edge);
      }
      expect(card.y, 'the card stays on the screen').toBeGreaterThan(0);
      if (grown) return; // with the mask's text open the words scroll; Send and the switch stay
      expect(await page.evaluate(() => { const w = document.querySelector('.write .words')!; return w.scrollHeight - w.clientHeight; }), 'nothing but its own things in the card').toBeLessThanOrEqual(1);
    };
    await clear();
    await save('write-signed-kbup');
    // one switch: the face turns to a mask and the line says "Anonymous", with the honest line about it under the words
    await mask.click();
    await expect(mask).toHaveAttribute('aria-checked', 'true');
    await expect(box).toBeFocused();
    await expect(write.locator('.as')).toHaveText(s('forumb.anon'));
    await expect(write.getByText(s('fc.anonHidden'))).toBeVisible();
    await save('write-anon-kbup');
    // who can ever learn the author: one tap away, in full
    await write.getByRole('button', { name: s('fc.about'), exact: true }).click();
    await expect(write.getByText(s('fc.asAnon'))).toBeVisible();
    await clear(true);
    await save('write-anon-about-kbup');

    // the keyboard put away: the window goes with it. Words under a mask stay under it: a draft, the phone's choice
    // turned back to my name in an answer's field, and the post's field opens as it was left
    await keyboard(0);
    await expect(write).toHaveCount(0);
    await open1(page, 1);
    const thread = page.getByRole('dialog', { name: s('fct.title'), exact: true }), face = thread.getByRole('switch', { name: s('forumb.face'), exact: true });
    await expect(face).toHaveAttribute('aria-checked', 'true');
    await face.click();
    await expect(face).toHaveAttribute('aria-checked', 'false');
    await p.back.press();
    await expect(thread).toHaveCount(0);
    await page.locator('[data-compose]').click();
    await expect(box).toHaveValue('Anyone up for table tennis after classes today?');
    await expect(mask).toHaveAttribute('aria-checked', 'true');
    await expect(write.locator('.as')).toHaveText(s('forumb.anon'));
    await mask.click();
    await box.fill('');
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

  // the team's daily question as the server's card gives it (test_forum_question.py): no person, the app's sign
  test('the question from the app', async ({ open, page }, info) => {
    await page.route('**/api/forum-posts/visit', (r) => (r.request().method() === 'PUT' ? r.fulfill({ status: 204 }) : r.continue())); // the server has no message 190 to mark as seen
    await page.route(FEED, async (r) => {
      const response = await r.fetch(), feed = await response.json();
      const ask = { ...feed.posts[0], id: 90, msg: 190, thread: null, status: 'live', human: false, review: undefined, body: 'Where do you study best before an exam?', topic: 'team', sign: 'KBTU App', person: null, anon: false, nick: null, mine: false,
        photos: [], comments: 0, faces: [], reactions: [], picks: [], pick: null, hot: false, poll: { options: ['Library', 'At home', 'In a cafe'], days: 1, closes: feed.posts[0].at + 86400, closed: false, voted: false, total: 0, counts: null } };
      await r.fulfill({ response, json: { ...feed, posts: [ask, ...feed.posts] } });
    });
    const p = await settled(await open('Dana'));
    await forum(p);
    await expect(page.locator('[data-post="90"] .name')).toHaveText('KBTU App');
    await expect(page.locator('[data-post="90"] .face .mask')).toHaveCount(0);
    await saver(p, 375, info.project.metadata.theme as string)('question');
  });

  test('while it loads', async ({ open, page }, info) => {
    await page.route(FEED, () => { /* never answered: the feed stays on its way */ });
    const p = await settled(await open('Dana'));
    await forum(p);
    await expect(page.locator('.page .sk')).toHaveCount(5);
    await saver(p, 375, info.project.metadata.theme as string)('loading');
  });

  // The Student Government takes no appeals: nobody is offered to write one. Who sent one before still reads and deletes it
  test('no way to the Student Government, but an old appeal stays its author\'s', async ({ open }, info) => {
    const theme = info.project.metadata.theme as string;
    const places = (page: Phone['page']) => page.getByRole('button', { name: s('fc.places'), exact: true }).click();
    // one place left (qa.py has no subjects): the dots become that place's own button (ui/menu.ts)
    const only = async (page: Phone['page']) => {
      await expect(page.getByRole('button', { name: s('research.title'), exact: true })).toBeVisible();
      await expect(page.getByRole('button', { name: s('fc.places'), exact: true })).toHaveCount(0);
    };
    const none = await settled(await open('Bota'));
    await forum(none);
    await only(none.page);
    await saver(none, 375, theme)('tab');

    const p = await settled(await open('Dana')), page = p.page, save = saver(p, 375, theme);
    await forum(p);
    await places(page);
    await save('places-author');
    await page.getByRole('menuitem', { name: s('apl.mine') }).click();
    const list = page.getByRole('dialog', { name: s('apl.mine'), exact: true });
    await expect(list.getByRole('textbox')).toHaveCount(0); // nothing to write in
    await save('my-appeals');
    await list.getByRole('button', { name: new RegExp(s('apl.st.closed')) }).click();
    const one = page.getByRole('dialog', { name: s('cap.appeal'), exact: true });
    await expect(one.getByText(s('apl.answer'))).toBeVisible();
    await save('my-appeal');
    await one.getByRole('button', { name: s('apl.delete'), exact: true }).click();
    await page.getByRole('alertdialog').getByRole('button', { name: s('apl.delete'), exact: true }).click();
    await expect(page.getByText(s('apl.deleted'), { exact: true }).first()).toBeVisible();
    await expect(one).toHaveCount(0);
    await expect(list).toHaveCount(0); // it was the last one
    await only(page);
  });

  test('a failed load offers Retry, and the retry brings the feed', async ({ open, page }, info) => {
    let down = true;
    await page.route(FEED, (r) => (down ? r.abort('failed') : r.continue()));
    const p = await settled(await open('Dana'));
    p.allow(/forum-posts|ERR_FAILED|Failed to load resource/);
    await forum(p);
    const retry = page.locator('section[aria-hidden="false"]').getByRole('button', { name: s('common.retry'), exact: true });
    await expect(retry).toBeVisible({ timeout: 20_000 }); // the client waits a restart out first, 8-11 s
    await saver(p, 375, info.project.metadata.theme as string)('offline');
    down = false;
    await retry.click();
    await expect(page.locator('[data-post="1"]')).toBeVisible();
  });
});

// Comments from the Telegram group that are no words, in a Kazakh app (made-up stickers, e2e/stickers): a static and a
// moving sticker stand by themselves, the rest are named; no word of the server's comes through
test('stickers and other wordless comments, in Kazakh', async ({ open, qa, page }, info) => {
  const theme = info.project.metadata.theme as string, at = info.project.metadata.now as number;
  const pic = (c: string) => `${c}${c}/${c.repeat(64)}`;
  qa.sql(`UPDATE fchan_posts SET nick_a = NULL, nick_n = NULL WHERE id = 2;
    INSERT INTO fchan_comments (msg_id, post_id, user_id, at, body, name, media, reply_to) VALUES
      (701, 3, 1, ${at - 900}, '', 'D', 'sticker', NULL), (702, 3, 2, ${at - 800}, '', 'A', 'sticker', 701),
      (703, 3, 1, ${at - 700}, '', 'D', 'voice', NULL), (704, 3, 2, ${at - 600}, '', 'A', NULL, NULL);
    INSERT INTO fchan_comment_photos (path, comment_id, width, height, created_at) VALUES ('${pic('a')}', 701, 240, 240, 0), ('${pic('b')}', 702, 240, 240, 0);`);
  await page.route('**/api/forum-comment-photos/*', (r) => {
    const u = r.request().url();
    return r.fulfill({ contentType: 'image/webp', path: `e2e/stickers/${u.includes('/aaaa') ? 'still' : u.includes('thumb=1') ? 'moving-still' : 'moving'}.webp` });
  });
  await page.addInitScript(() => { try { localStorage.setItem('kb-lang', 'kk'); } catch { /* storage blocked */ } });
  const p = await settled(await open('Ali'));
  await page.emulateMedia({ reducedMotion: 'no-preference' }); // the moving one moves
  await page.getByRole('navigation', { name: kk['nav.label'] as string }).getByRole('button', { name: new RegExp(`^${kk['tab.forum'] as string}`) }).click();
  await expect(page.locator('[data-post="2"]')).toContainText(kkWords['forumb.anon'] as string); // an anonymous post from before nicks
  await open1(page, 3);
  const thread = page.getByRole('dialog', { name: kk['fct.title'] as string, exact: true });
  const stickers = thread.getByRole('img', { name: kk['fct.kind.sticker'] as string });
  await expect(stickers).toHaveCount(2);
  await expect(thread.getByText(kk['fct.kind.voice'] as string)).toBeVisible();
  await expect(thread.getByText(kk['fct.kind.other'] as string)).toBeVisible();
  await expect(thread.locator('.q')).toContainText(kk['fct.kind.sticker'] as string);
  await expect(thread.locator('.rest .shot')).toHaveCount(0);
  await p.look('forum stickers');
  await stickers.nth(1).evaluate((el) => el.scrollIntoView({ block: 'center' })); // both clear of the reply field
  const frames = new Set<string>();
  await expect.poll(async () => frames.add((await stickers.nth(1).screenshot()).toString('base64')).size, 'the video sticker moves').toBeGreaterThan(1);
  if (process.env.PW_WS) await page.screenshot({ path: `e2e/results/ux/forum-stickers-kk-${theme}.png` });
});

// my own anonymous post: the field starts under its mask, and off once signs one answer with my name
test.describe('at 375: the field under my own anonymous post', () => {
  test.use({ viewport: { width: 375, height: 812 }, deviceScaleFactor: 2 });
  test('masked, then my name', async ({ open }, info) => {
    const p = await settled(await open('Dana')), page = await forum(p), save = saver(p, 375, info.project.metadata.theme as string);
    await page.locator('[data-post] article', { hasText: 'Is the library open on Sunday' }).locator('.open').click({ position: { x: 200, y: 22 } });
    const thread = page.getByRole('dialog', { name: s('fct.title'), exact: true }), face = thread.getByRole('switch', { name: s('forumb.face'), exact: true });
    await thread.getByRole('textbox').fill('Thanks, found the hours');
    await expect(face).toHaveAttribute('aria-checked', 'true');
    await save('own-masked');
    await face.click();
    await expect(face).toHaveAttribute('aria-checked', 'false');
    await save('own-signed');
  });
});
