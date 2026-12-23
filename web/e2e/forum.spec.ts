// The Forum tab (FORUM_CHANNEL on in qa.py): writing a post, a post's comments (read and written in the app), the
// app's own heart. In qa there is no AI model (no --fake-ai) and the bot's sends are off: a new post is held for a
// moderator, and nothing about Telegram may show as an error to the person.
import { test, expect, type Phone, type Qa, reload } from './fixtures';
import type { Page } from '@playwright/test';
import ru from '../src/lib/i18n/ru';

const s = (k: keyof typeof ru) => ru[k] as string; // qa's people are Russian-speaking: the app opens in Russian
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

/** write a post through the composer and send it */
async function write(ali: Phone, p: Page, text: string) {
  await p.locator('[data-compose]').click();
  const dialog = p.getByRole('dialog', { name: s('fc.new') });
  await expect(dialog).toBeVisible();
  await expect.poll(() => ali.back.shown(), { message: 'Telegram Back shows while writing' }).toBe(true);
  await dialog.getByRole('textbox', { name: s('fc.ph') }).fill(text);
  await ali.look('compose filled');
  await dialog.getByRole('button', { name: s('fc.post') }).click();
  await expect(dialog).toBeHidden();
}

test('a new post is held for a moderator and says so, with no error', async ({ page, qa, open }) => {
  const ali = await openAli(page, qa, open);
  const p = await forum(ali);
  await ali.look('forum feed');

  // Back closes the window and keeps the words
  await p.locator('[data-compose]').click();
  const dialog = p.getByRole('dialog', { name: s('fc.new') });
  await dialog.getByRole('textbox', { name: s('fc.ph') }).fill('A draft');
  await ali.back.press();
  await expect(dialog).toBeHidden();
  await expect.poll(() => ali.back.shown()).toBe(false);
  await p.locator('[data-compose]').click();
  await expect(dialog.getByRole('textbox', { name: s('fc.ph') })).toHaveValue('A draft');
  await ali.back.press();
  await expect(dialog).toBeHidden();

  await write(ali, p, POST);
  // no AI here: the server holds it for a person, and the app says so once
  await expect(p.getByRole('status').filter({ hasText: s('fc.heldSay') })).toBeVisible();
  await expect(p.getByText(s('common.error'))).toHaveCount(0);
  const mine = p.locator('article', { hasText: POST });
  await expect(mine).toBeVisible();
  await expect(p.locator('article.post').first(), 'my post is at the top').toContainText(POST);
  // held: no heart, no comments, no Telegram link on it yet
  await expect(mine.getByRole('button', { name: new RegExp(`^${s('fc.appHearts')}`) })).toHaveCount(0);
  await expect(mine.getByRole('button', { name: new RegExp(`${s('fc.comments')}$`) })).toHaveCount(0);
  await ali.look('post held');

  const { posts } = await ali.api<{ posts: { body: string; status: string }[] }>('/api/forum-posts/feed/page'); // my held post is in my own feed
  expect(posts.find((x) => x.body === POST)?.status).toBe('held');
  expect(await asked(p, 'web_app_open_tg_link'), 'nothing opened in Telegram').toEqual([]);

  // a reload keeps it at the top of my feed (the server's copy, not the stand-in)
  await reload(p);
  await forum(ali);
  await expect(p.locator('article', { hasText: POST })).toBeVisible();
  await expect(p.getByText(s('common.error'))).toHaveCount(0);
  await ali.look('post held after reload');
});


test('a photo can be previewed, removed and sent without a caption', async ({ page, qa, open }, info) => {
  const ali = await openAli(page, qa, open);
  const p = await forum(ali);
  await p.locator('article', { hasText: 'Who wants to team up for the hackathon' }).locator('.tx').click();
  const thread = p.getByRole('dialog', { name: s('fct.title') });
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
  const send = thread.getByRole('button', { name: s('cm.send') });
  await expect(thread.getByRole('button', { name: s('fc.addPhoto') })).toBeVisible();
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
      await ali.look(`comment with attachment at ${width} in ${theme}`);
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
  await expect(thread.locator('.mine').getByRole('img', { name: s('fc.photo') })).toBeVisible();
  await expect(remove).toHaveCount(0);
  await expect(thread.getByRole('textbox')).toHaveValue('');
});

// A held post the AI never answered about reads "Waiting for a moderator" to its author once the look is over (60 s,
// fchannel.CHECK_OVER): the server test test_fchannel.py covers it with a moved clock, which a browser can't.

test("a post's comments open in the app: read the talk, write a comment, see it there", async ({ page, qa, open }) => {
  // Ali with a photo (qa's people have none): his new comment shows it at once, as the composer's "Send as" does
  await page.route(/\/api\/me(\?|$)/, async (r) => { const res = await r.fetch(); await r.fulfill({ response: res, json: { ...(await res.json()), avatar: FACE } }); });
  const ali = await openAli(page, qa, open);
  const p = await forum(ali);
  const post = p.locator('article', { hasText: 'Who wants to team up for the hackathon' });
  // who commented (faces), Telegram's reactions read-only, then the button to the talk with its count
  await expect(post.getByRole('img', { name: new RegExp(`^${s('fc.reactions')}: .*7`) })).toBeVisible();
  const talk = post.getByRole('button', { name: `${s('fc.discuss')} 4 · ${s('fc.comments')}` }); // what it shows, then what it is
  await talk.scrollIntoViewIfNeeded();
  await ali.look('post with comments');
  await talk.click();
  // the thread opens in the app, Telegram's comments in it under their app names; no jump to Telegram
  const thread = p.getByRole('dialog', { name: s('fct.title') });
  await expect(thread).toBeVisible();
  await expect(thread.getByText('I can do the design, count me in')).toBeVisible();
  await expect(thread.getByText('Bota A', { exact: true })).toBeVisible();
  expect(await asked(p, 'web_app_open_tg_link')).toEqual([]);
  await ali.look('post thread');
  // write one: it stands at the end at once, mine, and stays there once the server has it
  const text = 'Count me in for the backend, I know FastAPI';
  await thread.getByRole('textbox').fill(text);
  await thread.getByRole('button', { name: s('cm.send') }).click();
  const mine = thread.getByText(text);
  await expect(mine).toBeVisible();
  await expect(thread.locator('.c', { hasText: text }).locator('img')).toHaveAttribute('src', FACE);
  await expect(thread.getByRole('textbox')).toHaveValue('');
  await expect(p.getByText(s('common.error'))).toHaveCount(0);
  // the server kept it: closed and opened again, it is still in the thread
  await ali.back.press();
  await expect(thread).toBeHidden();
  // Threads-style: a tap on the words opens the thread again
  await post.locator('.tx').click();
  await expect(p.getByRole('dialog', { name: s('fct.title') }).getByText(text)).toBeVisible();
  // Telegram stays one quiet tap away
  await p.getByRole('dialog', { name: s('fct.title') }).getByRole('button', { name: s('fct.tg') }).click();
  await expect.poll(() => asked(p, 'web_app_open_tg_link')).toEqual([{ path_full: expect.stringMatching(/^\/KBTUappForum\/101(\?comment=\d+)?$/) }]);
});

test("Reply on someone's comment: quoted above the field, sent as a reply, quoted in its bubble, kept by the server", async ({ page, qa, open }) => {
  const ali = await openAli(page, qa, open);
  const p = await forum(ali);
  await p.locator('article', { hasText: 'Who wants to team up for the hackathon' }).getByRole('button', { name: `${s('fc.discuss')} 4 · ${s('fc.comments')}` }).click();
  const thread = p.getByRole('dialog', { name: s('fct.title') });
  const asked = 'Is there a team chat already?';
  // the comment's menu: Reply first, then Copy and Report
  await thread.locator('.c', { hasText: asked }).locator('.b').click();
  const items = p.getByRole('menu').getByRole('menuitem');
  await expect(items.first()).toHaveText(s('fct.reply'));
  await expect(items).toHaveText([s('fct.reply'), s('tgc.copy'), s('cm.report')]);
  await items.first().click();
  // the reply's chip over the field: whom it answers, with a way to drop it
  const chip = thread.locator('.to');
  await expect(chip).toContainText(asked);
  await expect(chip).toContainText('Bota');
  await expect(thread.getByRole('textbox')).toBeFocused();
  await ali.look('thread replying');
  const text = 'Not yet, I will make one tonight';
  await thread.getByRole('textbox').fill(text);
  await thread.getByRole('button', { name: s('cm.send') }).click();
  const mine = thread.locator('.c.mine', { hasText: text });
  await expect(mine.locator('.q')).toContainText(asked);   // the bubble quotes what it answers
  await expect(chip).toHaveCount(0);                       // the chip goes with the send
  await expect(p.getByText(s('common.error'))).toHaveCount(0);
  await ali.look('thread reply sent');
  // the server kept what it answers: closed and opened again, the quote is still there
  await ali.back.press();
  await expect(thread).toBeHidden();
  await p.locator('article', { hasText: 'Who wants to team up for the hackathon' }).locator('.tx').click();
  await expect(p.getByRole('dialog', { name: s('fct.title') }).locator('.c.mine', { hasText: text }).locator('.q')).toContainText(asked);
  // cancelling a reply leaves a plain comment
  await p.getByRole('dialog', { name: s('fct.title') }).locator('.c', { hasText: 'I can do the design' }).locator('.b').click();
  await p.getByRole('menu').getByRole('menuitem', { name: s('fct.reply') }).click();
  await p.getByRole('dialog', { name: s('fct.title') }).locator('.to').getByRole('button', { name: s('common.cancel') }).click();
  await expect(p.getByRole('dialog', { name: s('fct.title') }).locator('.to')).toHaveCount(0);
});

test('comments one after another: the field keeps the focus, they go in order and read as one person', async ({ page, qa, open }) => {
  const ali = await openAli(page, qa, open);
  const p = await forum(ali);
  await p.locator('article', { hasText: 'Who wants to team up for the hackathon' }).getByRole('button', { name: `${s('fc.discuss')} 4 · ${s('fc.comments')}` }).click();
  const thread = p.getByRole('dialog', { name: s('fct.title') }), field = thread.getByRole('textbox'), send = thread.getByRole('button', { name: s('cm.send') });
  const words = ['First thought of the evening', 'A second one right after', 'And the third, same minute'];
  for (const w of words) {
    await field.fill(w); // not waiting for the last one's answer
    await send.click();
    await expect(field).toBeFocused(); // the phone's keyboard stays up
    await expect(field).toHaveValue('');
  }
  const mine = thread.locator('.cw', { has: p.locator('.c.mine') }).filter({ hasText: /First thought|A second one|And the third/ });
  await expect(mine.locator('.tx')).toHaveText(words);
  await expect(mine.nth(1)).toHaveClass(/next/);
  await expect(mine.nth(2)).toHaveClass(/next/); // the face once, at the first
  await expect(mine.locator('.st')).toHaveCount(1); // the time and state once, under the last
  await expect(thread.locator('.b.new')).toHaveCount(0); // all three are in
  await expect(mine.locator('.tx')).toHaveText(words);
  await ali.look('thread three in a row');
  await p.screenshot({ path: 'e2e/results/forum-photos/three-in-a-row.png', animations: 'disabled' }); // for a person to look at
});

test('a heart on a post answers at once and the server keeps it', async ({ page, qa, open }) => {
  const ali = await openAli(page, qa, open);
  const p = await forum(ali);
  const post = p.locator('article', { hasText: 'Lost a black umbrella' });
  const heart = post.getByRole('button', { name: new RegExp(`^${s('fc.appHearts')}: `) });
  await heart.scrollIntoViewIfNeeded();
  await expect(heart).toHaveAttribute('aria-pressed', 'false');
  await expect(heart).toHaveAccessibleName(`${s('fc.appHearts')}: 0`);
  await heart.click();
  await expect(heart).toHaveAttribute('aria-pressed', 'true');
  await expect(heart).toHaveAccessibleName(`${s('fc.appHearts')}: 1`);
  await expect(heart).toContainText('1');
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
  await expect(heart).toHaveAccessibleName(`${s('fc.appHearts')}: 0`);
  await expect.poll(mine).toMatchObject({ hearts: 0, hearted: false });
  await ali.look('heart taken back');
});
