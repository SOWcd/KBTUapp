// The Forum tab (FORUM_CHANNEL on in qa.py): writing a post, a post as the whole screen with its answers (read and
// written in the app), the app's own heart, an edit, a refusal with its reason and the way to a moderator, the guest. In qa there is no AI model (no --fake-ai) and the bot's sends are off: a new post is held for a
// moderator, and nothing about Telegram may show as an error to the person.
import { test, expect, type Phone, type Qa, reload } from './fixtures';
import type { Page } from '@playwright/test';
import ru from '../src/lib/i18n/ru';
import words from '../src/lib/i18n/forumb.ru';

const all = { ...ru, ...words };
const s = (k: keyof typeof all) => all[k] as string; // qa's people are Russian-speaking: the app opens in Russian
const FACE = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==';
const POST = 'Does anyone have a spare laptop charger in the library today? Mine died before the exam.';

/** Ali, qa's student, with the launch's moments out of the way: a few seconds in they open over whatever is on
 *  screen, one at a time (lib/moments.ts): his new award (qa.py checked him in yesterday), then the home-screen offer.
 *  This phone has seen both: the award marked celebrated on the server (as the app does once it's shown), the offer
 *  marked shown in its storage. */
async function openAli(page: Page, qa: Qa, open: (who: 'Ali') => Promise<Phone>): Promise<Phone> {
  const init = new URLSearchParams(qa.link('Ali').split('#')[1]).get('tgWebAppData')!;
  const call = (path: string, body?: unknown) => page.request.fetch(`${qa.url}/api${path}`, {
    method: body ? 'POST' : 'GET', headers: { Authorization: `tma ${init}`, 'Content-Type': 'application/json' }, data: body ? JSON.stringify(body) : undefined });
  const me = await (await call('/me?reportLog=false')).json() as { unlocked: { code: string; level: number }[] };
  for (const u of me.unlocked) expect((await call('/me/unlocked', u)).ok()).toBe(true);
  await page.addInitScript(() => { try { localStorage.setItem('kb-install', '1'); } catch { /* storage blocked */ } });
  return open('Ali');
}

async function forum(phone: Phone): Promise<Page> {
  const p = phone.page;
  await p.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: s('tab.forum') }).click();
  await expect(p.locator('article', { hasText: 'Who wants to team up for the hackathon' })).toBeVisible();
  return p;
}

/** what the app asked Telegram to do, by event type */
const asked = (p: Page, type: string) => p.evaluate((ty) => (window as unknown as { __tg: { events: [string, unknown][] } }).__tg.events
  .filter(([e]) => e === ty).map(([, d]) => d), type);

const HACK = 'Who wants to team up for the hackathon';
/** a post's row in the feed, and its own screen: the row is tapped on its first line (a photo or a poll further down
 *  is a button of its own) */
const row = (p: Page, text: string) => p.locator('[data-post] article', { hasText: text });
async function openPost(p: Page, text: string) {
  await row(p, text).locator('.open').click({ position: { x: 200, y: 22 } });
  const thread = p.getByRole('dialog', { name: s('fct.title'), exact: true });
  await expect(thread).toBeVisible();
  return thread;
}
const field = (p: Page) => p.getByRole('dialog', { name: s('fc.new'), exact: true });

/** write a post through the field and send it */
async function write(ali: Phone, p: Page, text: string) {
  await p.locator('[data-compose]').click();
  const dialog = field(p);
  await expect(dialog).toBeVisible();
  await expect.poll(() => ali.back.shown(), { message: 'Telegram Back shows while writing' }).toBe(true);
  await dialog.getByRole('textbox', { name: s('fc.ph') }).fill(text);
  await ali.look('compose filled');
  await dialog.getByRole('button', { name: s('fc.post') }).click();
  await expect(dialog).toHaveCount(0);
}

test('a new post is held for a moderator and says so, with no error', async ({ page, qa, open }) => {
  const ali = await openAli(page, qa, open);
  const p = await forum(ali);
  await ali.look('forum feed');

  // Back closes the field and keeps the words
  await p.locator('[data-compose]').click();
  const dialog = field(p);
  await dialog.getByRole('textbox', { name: s('fc.ph') }).fill('A draft');
  await ali.back.press();
  await expect(dialog).toHaveCount(0);
  await expect.poll(() => ali.back.shown()).toBe(false);
  await p.locator('[data-compose]').click();
  await expect(dialog.getByRole('textbox', { name: s('fc.ph') })).toHaveValue('A draft');
  await ali.back.press();
  await expect(dialog).toHaveCount(0);

  await write(ali, p, POST);
  // no AI here: the server holds it for a person, and the app says so once
  await expect(p.getByRole('status').filter({ hasText: s('fc.heldSay') })).toBeVisible();
  await expect(p.getByText(s('common.error'))).toHaveCount(0);
  const mine = row(p, POST);
  await expect(mine).toBeVisible();
  await expect(p.locator('[data-post] article').first(), 'my post is at the top').toContainText(POST);
  // held: no reactions, no answers, no way into it, no Telegram link on it yet
  await expect(mine.locator('footer')).toHaveCount(0);
  await expect(mine.locator('.open')).toHaveCount(0);
  await ali.look('post held');

  const { posts } = await ali.api<{ posts: { body: string; status: string }[] }>('/api/forum-posts/feed/page'); // my held post is in my own feed
  expect(posts.find((x) => x.body === POST)?.status).toBe('held');
  expect(await asked(p, 'web_app_open_tg_link'), 'nothing opened in Telegram').toEqual([]);

  // a reload keeps it at the top of my feed (the server's copy, not the stand-in)
  await reload(p);
  await forum(ali);
  await expect(row(p, POST)).toBeVisible();
  await expect(p.getByText(s('common.error'))).toHaveCount(0);
  await ali.look('post held after reload');
});

test('a photo in an answer can be removed and sent without words', async ({ page, qa, open }, info) => {
  const ali = await openAli(page, qa, open);
  const p = await forum(ali);
  const thread = await openPost(p, HACK);
  const image = await p.evaluate(async () => {
    const canvas = document.createElement('canvas');
    canvas.width = 160;
    canvas.height = 100;
    const g = canvas.getContext('2d')!;
    g.fillStyle = '#d9b58a';
    g.fillRect(0, 0, 160, 100);
    g.fillStyle = '#76846b';
    g.beginPath();
    g.moveTo(0, 92);
    g.lineTo(66, 28);
    g.lineTo(115, 76);
    g.lineTo(142, 45);
    g.lineTo(160, 67);
    g.lineTo(160, 100);
    g.lineTo(0, 100);
    g.fill();
    return canvas.toDataURL('image/png').split(',')[1];
  });
  const payload = { name: 'landscape.png', mimeType: 'image/png', buffer: Buffer.from(image, 'base64') };
  const library = thread.locator('input[type=file][multiple]');
  const send = thread.getByRole('button', { name: s('forumb.send'), exact: true });
  await expect(thread.getByRole('button', { name: s('fc.addPhoto') })).toBeVisible();
  await expect(send).toBeDisabled(); // nothing to send yet
  await library.setInputFiles(payload);
  const remove = thread.getByRole('button', { name: s('fc.photoOff') });
  await expect(remove).toBeVisible();
  await expect(send).toBeEnabled();
  await p.bringToFront();
  expect(await p.evaluate(() => document.hidden)).toBe(false);
  const original = p.viewportSize()!;
  for (const width of [375, 320]) {
    await p.setViewportSize({ width, height: width === 375 ? 812 : 568 });
    for (const theme of ['dark', 'light']) {
      await p.evaluate((dark) => {
        const w = window as unknown as { Telegram: { WebView: { receiveEvent: (type: string, data: unknown) => void } } };
        w.Telegram.WebView.receiveEvent('theme_changed', { theme_params: { bg_color: dark ? '#000000' : '#ffffff', text_color: dark ? '#ffffff' : '#000000' } });
      }, theme === 'dark');
      await expect(p.locator('html')).toHaveAttribute('data-theme', theme);
      await ali.look(`answer with a photo at ${width} in ${theme}`);
      await p.screenshot({ path: `e2e/results/forum-photos/${info.project.name}-${width}-${theme}.png`, animations: 'disabled' });
    }
  }
  await p.setViewportSize(original);
  await remove.click();
  await expect(remove).toHaveCount(0);
  await expect(send).toBeDisabled();
  await library.setInputFiles(payload);
  await expect(send).toBeEnabled();
  await send.click();
  await expect(thread.locator('.row.mine').getByRole('button', { name: s('fc.photo') })).toBeVisible();
  await expect(remove).toHaveCount(0);
  await expect(thread.getByRole('textbox')).toHaveValue('');
});

// A held post the AI never answered about reads "Waiting for a moderator" to its author once the look is over (60 s,
// fchannel.CHECK_OVER): the server test test_fchannel.py covers it with a moved clock, which a browser can't.

test('a post becomes the screen: read the talk, write an answer, see it there', async ({ page, qa, open }) => {
  // Ali with a photo (qa's people have none): his new answer shows it at once, as the face on the field does
  await page.route(/\/api\/me(\?|$)/, async (r) => { const res = await r.fetch(); await r.fulfill({ response: res, json: { ...(await res.json()), avatar: FACE } }); });
  const ali = await openAli(page, qa, open);
  const p = await forum(ali);
  const post = row(p, HACK);
  // the reactions (the app's and Telegram's, one count), then the way to the talk with its count
  await expect(post.getByRole('button', { name: new RegExp(`^${s('fc.appHearts')}: [1-9]\\d*$`) })).toBeVisible();
  const talk = post.getByRole('button', { name: `${s('fc.comments')}: 4`, exact: true });
  await talk.scrollIntoViewIfNeeded();
  await ali.look('post with answers');
  console.log('FEEDEND', JSON.stringify(await p.evaluate(() => { // temporary: where the feed's end rests
    const s = document.querySelector<HTMLElement>('.page.scroll')!, r = (q: string) => { const b = document.querySelector(q)?.getBoundingClientRect(); return b && [Math.round(b.top), Math.round(b.bottom)]; };
    s.scrollTop = s.scrollHeight;
    return { top: s.scrollTop, h: s.scrollHeight, ch: s.clientHeight, box: [Math.round(s.getBoundingClientRect().top), Math.round(s.getBoundingClientRect().bottom)], tail: r('.tail'), plus: r('.plus'), act: r('[data-post="1"] .act:nth-of-type(2)'), vh: innerHeight, bottom: getComputedStyle(document.documentElement).getPropertyValue('--bottom') };
  })));
  await talk.click();
  // the post is the screen, Telegram's comments in it under their app names; no jump to Telegram
  const thread = p.getByRole('dialog', { name: s('fct.title'), exact: true });
  await expect(thread).toBeVisible();
  await expect(thread.getByText('I can do the design, count me in')).toBeVisible();
  await expect(thread.getByText('Bota A', { exact: true }).first()).toBeVisible();
  await expect(thread.getByRole('textbox')).toHaveAttribute('placeholder', new RegExp(s('forumb.answerAs').replace('{name}', '.+')));
  expect(await asked(p, 'web_app_open_tg_link')).toEqual([]);
  await ali.look('post thread');
  // write one: it stands at the end at once, mine, and stays there once the server has it
  const text = 'Count me in for the backend, I know FastAPI';
  await thread.getByRole('textbox').fill(text);
  await thread.getByRole('button', { name: s('forumb.send'), exact: true }).click();
  await expect(thread.getByText(text)).toBeVisible();
  await expect(thread.locator('.row', { hasText: text }).locator('.face img')).toHaveAttribute('src', FACE);
  await expect(thread.getByRole('textbox')).toHaveValue('');
  await expect(p.getByText(s('common.error'))).toHaveCount(0);
  // the server kept it: closed and opened again, it is still in the thread
  await ali.back.press();
  await expect(thread).toHaveCount(0);
  const again = await openPost(p, HACK);
  await expect(again.getByText(text)).toBeVisible();
  // Telegram stays one quiet tap away: behind the post's dots
  await again.locator('article.post').getByRole('button', { name: s('common.more'), exact: true }).click();
  await p.getByRole('menu').getByRole('menuitem', { name: s('fct.tg') }).click();
  await expect.poll(() => asked(p, 'web_app_open_tg_link')).toEqual([{ path_full: expect.stringMatching(/^\/KBTUappForum\/101(\?comment=\d+)?$/) }]);
});

test("Reply to someone's answer: quoted above the field, sent as a reply, quoted in its row, kept by the server", async ({ page, qa, open }) => {
  const ali = await openAli(page, qa, open);
  const p = await forum(ali);
  const thread = await openPost(p, HACK);
  const question = 'Is there a team chat already?';
  // the answer's menu: Reply first, then Copy and Report
  await thread.locator('.row', { hasText: question }).getByRole('button', { name: s('common.more'), exact: true }).click();
  const items = p.getByRole('menu').getByRole('menuitem');
  await expect(items).toHaveText([s('fct.reply'), s('tgc.copy'), s('cm.report')]);
  await items.first().click();
  // whom it answers, over the field, with a way to drop it
  const chip = thread.locator('.to');
  await expect(chip).toContainText(question);
  await expect(chip).toContainText('Bota');
  await expect(thread.getByRole('textbox')).toBeFocused();
  await ali.look('thread replying');
  const text = 'Not yet, I will make one tonight';
  await thread.getByRole('textbox').fill(text);
  await thread.getByRole('button', { name: s('forumb.send'), exact: true }).click();
  const mine = thread.locator('.row.mine', { hasText: text });
  await expect(mine.locator('.q')).toContainText(question);  // the row quotes what it answers
  await expect(chip).toHaveCount(0);                         // the chip goes with the send
  await expect(p.getByText(s('common.error'))).toHaveCount(0);
  await ali.look('thread reply sent');
  // the server kept what it answers: closed and opened again, the quote is still there
  await ali.back.press();
  await expect(thread).toHaveCount(0);
  const again = await openPost(p, HACK);
  await expect(again.locator('.row.mine', { hasText: text }).locator('.q')).toContainText(question);
  // a tap on an answer answers it; cancelling leaves a plain answer
  await again.locator('.row', { hasText: 'I can do the design' }).locator('.open').click({ position: { x: 120, y: 12 } });
  await expect(again.locator('.to')).toContainText('I can do the design');
  await again.locator('.to').getByRole('button', { name: s('common.cancel') }).click();
  await expect(again.locator('.to')).toHaveCount(0);
});

test('answers one after another: the field keeps the focus, they go in order and read as one person', async ({ page, qa, open }) => {
  const ali = await openAli(page, qa, open);
  const p = await forum(ali);
  const thread = await openPost(p, HACK), box = thread.getByRole('textbox'), send = thread.getByRole('button', { name: s('forumb.send'), exact: true });
  const three = ['First thought of the evening', 'A second one right after', 'And the third, same minute'];
  for (const w of three) {
    await box.fill(w); // not waiting for the last one's answer
    await send.click();
    await expect(box).toBeFocused(); // the phone's keyboard stays up
    await expect(box).toHaveValue('');
  }
  const mine = thread.locator('.row.mine').filter({ hasText: /First thought|A second one|And the third/ });
  await expect(mine.locator('.body')).toHaveText(three);
  await expect(thread.locator('.row.sending')).toHaveCount(0); // all three are in
  await expect(mine.locator('.body')).toHaveText(three);
  await expect(mine.nth(0)).not.toHaveClass(/next/);
  await expect(mine.nth(1)).toHaveClass(/next/);
  await expect(mine.nth(2)).toHaveClass(/next/);
  await expect(mine.locator('.face > *')).toHaveCount(1); // the face once, at the first
  await expect(mine.locator('header')).toHaveCount(1);    // and the name
  expect(await mine.locator('.st').count(), 'where they stand is said once, under the last').toBeLessThanOrEqual(1);
  await ali.look('thread three in a row');
  await p.screenshot({ path: 'e2e/results/forum-photos/three-in-a-row.png', animations: 'disabled' }); // for a person to look at
});

test('a heart on a post answers at once and the server keeps it', async ({ page, qa, open }) => {
  const ali = await openAli(page, qa, open);
  const p = await forum(ali);
  const heart = row(p, 'Lost a black umbrella').getByRole('button', { name: new RegExp(`^${s('fc.appHearts')}: `) });
  await heart.scrollIntoViewIfNeeded();
  await expect(heart).toHaveAttribute('aria-pressed', 'false');
  // the count is the app's and Telegram's together
  const n = Number(/\d+$/.exec((await heart.getAttribute('aria-label'))!)![0]);
  await heart.click();
  await expect(heart).toHaveAttribute('aria-pressed', 'true');
  await expect(heart).toHaveAccessibleName(`${s('fc.appHearts')}: ${n + 1}`);
  await expect(heart).toContainText(String(n + 1));
  await ali.look('hearted');

  type Feed = { posts: { id: number; hearts: number; hearted: boolean }[] };
  const mine = async () => (await ali.api<Feed>('/api/forum-posts/feed/page?order=new')).posts.find((x) => x.id === 3);
  await expect.poll(mine).toMatchObject({ hearts: 1, hearted: true });

  // another person gets the count, not my pick (asked of the server: Dana's own phone opens with the home-screen
  // offer over it, whose close trips a WebKit error, see the report)
  const dana = await open('Dana');
  const theirs = (await dana.api<Feed>('/api/forum-posts/feed/page?order=new')).posts.find((x) => x.id === 3);
  expect(theirs).toMatchObject({ hearts: 1, hearted: false });

  // and a second tap takes it back
  await p.bringToFront(); // Dana's phone was opened last; Ali's tap needs a visible page.
  await heart.click();
  await expect(heart).toHaveAttribute('aria-pressed', 'false');
  await expect(heart).toHaveAccessibleName(`${s('fc.appHearts')}: ${n}`);
  await expect.poll(mine).toMatchObject({ hearts: 0, hearted: false });
  await ali.look('heart taken back');
});

test('my live post can be edited from its dots: the words come back in the field and land on the row', async ({ page, qa, open }) => {
  qa.sql(`INSERT INTO fchan_posts (id, user_id, body, anon, status, tg_msg, created_at, posted_at, sign)
    VALUES (950, 2, 'Selling a calculus textbook, almost new', 0, 'live', 950, 1, strftime('%s', 'now'), 'Ali');`); // Ali's own, out in the channel
  const ali = await openAli(page, qa, open);
  const p = await forum(ali);
  const mine = p.locator('[data-post="950"] article');
  await expect(mine).toBeVisible();
  await page.route(/\/api\/forum-posts\/950\/edit$/, (r) => r.fulfill({ json: { id: 1, post: 950, state: 'done' } }));
  await mine.getByRole('button', { name: s('common.more'), exact: true }).click();
  await p.getByRole('menu').getByRole('menuitem', { name: s('fc.editPost'), exact: true }).click();
  const dialog = p.getByRole('dialog', { name: s('fc.editTitle'), exact: true });
  const box = dialog.getByRole('textbox', { name: s('fc.editTitle') });
  await expect(box).toHaveValue('Selling a calculus textbook, almost new');
  // an edit that changes nothing is held, and says why on the tap
  await dialog.getByRole('button', { name: s('fc.post') }).click();
  await expect(dialog.getByText(s('fc.editSame'))).toBeVisible();
  await box.fill('Selling a calculus textbook, almost new, 2000 tenge');
  await ali.look('editing a post');
  await dialog.getByRole('button', { name: s('fc.post') }).click();
  await expect(dialog).toHaveCount(0);
  await expect(mine).toContainText('2000 tenge');
  await expect(mine).toContainText(s('fc.edited'));
  await expect(p.getByRole('status').filter({ hasText: s('fc.editedSay') })).toBeVisible();
});

test('a post the AI refused stays in my feed with the reason; Edit brings the words back, a moderator can be asked', async ({ page, qa, open }) => {
  const ali = await openAli(page, qa, open);
  const p = await forum(ali);
  const text = 'asdf qwer zxcv uiop hjkl';
  await page.route(/\/api\/forum-posts$/, (r) => (r.request().method() === 'POST'
    ? r.fulfill({ status: 400, json: { error: 'bad_input', message: 'noise', post: 951, appeal: true } }) : r.continue()));
  await page.route(/\/api\/forum-posts\/951\/why$/, (r) => r.fulfill({ json: { explain: { quote: 'qwer zxcv', reason: 'These look like random letters, not a message.', fix: 'Say what you wanted to ask in a sentence.' } } }));
  await page.route(/\/api\/forum-posts\/951\/appeal$/, (r) => r.fulfill({ json: { id: 951, status: 'held', at: 1, nick: null } }));
  ali.allow(/\/api\/forum-posts|Failed to load resource/);
  await write(ali, p, text);
  const mine = row(p, text);
  await expect(mine).toContainText(s('fc.refused'));
  await expect(mine).toContainText('These look like random letters');
  await expect(mine.locator('mark')).toHaveText('qwer zxcv'); // the piece the AI stopped at
  await expect(mine.locator('footer')).toHaveCount(0);
  await ali.look('post refused');
  // Edit: the same words in the field, with the reason and the advice
  await mine.getByRole('button', { name: s('fc.edit'), exact: true }).click();
  const dialog = field(p);
  await expect(dialog.getByRole('textbox', { name: s('fc.ph') })).toHaveValue(text);
  await expect(dialog).toContainText('Say what you wanted to ask in a sentence.');
  await ali.back.press();
  await expect(dialog).toHaveCount(0);
  await expect(mine, 'the refused row waits until its words are sent again').toBeVisible();
  // or a human decides
  await mine.getByRole('button', { name: s('fc.appeal'), exact: true }).click();
  await expect(p.getByRole('status').filter({ hasText: s('fc.appealedSay') })).toBeVisible();
  await expect(mine).toContainText(s('fc.human'));
  await expect(mine).toContainText(s('fc.appealedWhy'));
  await expect(mine.getByRole('button', { name: s('fc.appeal'), exact: true })).toHaveCount(0);
});

test('an anonymous post is a mask and a nick: no face, no way to a profile, the same dots as any post', async ({ page, qa, open }) => {
  const ali = await openAli(page, qa, open);
  const p = await forum(ali);
  const anon = row(p, 'Is the library open on Sunday');
  await expect(anon.locator('.face .mask')).toBeVisible();
  await expect(anon.locator('.face img, .face button, .face a')).toHaveCount(0);
  await expect(anon.locator('header').getByRole('button')).toHaveCount(1); // the dots alone
  // its dots hold nothing about its author: Copy and Report, as on anyone's
  await anon.getByRole('button', { name: s('common.more'), exact: true }).click();
  await expect(p.getByRole('menu').getByRole('menuitem')).toHaveText([s('tgc.copy'), s('cm.report')]);
  await p.keyboard.press('Escape');
  const thread = await openPost(p, 'Is the library open on Sunday');
  await expect(thread.locator('article.post .face .mask')).toBeVisible();
  await expect(thread.locator('article.post .face img, article.post .face button')).toHaveCount(0);
  await ali.look('anonymous post');
});

test('a guest reads the Forum; writing asks to sign in first', async ({ page, qa, open }) => {
  await page.route(/\/api\/me(\?|$)/, async (r) => { const res = await r.fetch(); await r.fulfill({ response: res, json: { ...(await res.json()), student: null } }); });
  const ali = await openAli(page, qa, open);
  const p = await forum(ali);
  const thread = await openPost(p, HACK);
  await expect(thread.getByText('I can do the design, count me in')).toBeVisible();
  await expect(thread.getByRole('textbox'), 'no field for a guest').toHaveCount(0);
  await ali.back.press();
  await expect(thread).toHaveCount(0);
  await p.locator('[data-compose]').click();
  await expect(field(p), 'the writing field waits for a sign-in').toHaveCount(0);
  await expect(p.getByRole('dialog').first()).toBeVisible(); // the sign-in
});
