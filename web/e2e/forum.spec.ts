// The Forum tab (FORUM_CHANNEL on in qa.py): writing a post, a post as the whole screen with its answers (read and
// written in the app), the app's own heart, an edit, a refusal with its reason and the way to a moderator, the guest. In qa there is no AI model (no --fake-ai) and the bot's sends are off: a new post is published at
// once (the AI only looks after), waits for the bot's send, and nothing about Telegram may show as an error to the person.
import { test, expect, type Phone, type Qa, reload } from './fixtures';
import type { Locator, Page } from '@playwright/test';
import type { ChannelFeedPost } from '../src/lib/api';
import { iosKeyboard, kbAway, kbDone, kbUp } from './kb';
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

test('my delete confirmation: optional reasons, one extra day, and immediate deletion', async ({ page, qa, open }) => {
  qa.sql(`DELETE FROM fchan_comments WHERE post_id = 1;
    UPDATE fchan_posts SET comments = 0, anon = 1, nick_a = 3, nick_n = 7 WHERE id = 1;`);
  const ali = await openAli(page, qa, open), p = await forum(ali);
  const dialog = p.getByRole('alertdialog', { name: s('fc.deleteWhy') });
  const confirm = async (id: number) => {
    await p.locator(`[data-post="${id}"]`).getByRole('button', { name: s('common.more'), exact: true }).click();
    await p.getByRole('menuitem', { name: s('fc.delete'), exact: true }).click();
    await expect(dialog).toBeVisible();
    await expect(dialog.getByRole('button', { name: s('fc.delete'), exact: true })).toBeEnabled();
  };
  const unanswered = dialog.getByRole('button', { name: s('fc.deleteReason.unanswered'), exact: true });
  await confirm(1);
  await expect(dialog.getByRole('button', { pressed: true })).toHaveCount(0);
  await unanswered.click();
  await expect(unanswered).toHaveAttribute('aria-pressed', 'true');
  await unanswered.click();
  await expect(unanswered).toHaveAttribute('aria-pressed', 'false');
  await unanswered.click();
  await ali.back.press();
  await expect(dialog).toHaveCount(0);
  await confirm(1);
  await expect(unanswered).toHaveAttribute('aria-pressed', 'false');
  let release = () => {};
  const held = new Promise<void>((resolve) => { release = resolve; });
  await p.route('**/api/forum-posts/1/keep', async (r) => { await held; await r.continue(); });
  const kept = p.waitForResponse((r) => r.url().endsWith('/api/forum-posts/1/keep'));
  await dialog.getByRole('button', { name: s('fc.keepDay'), exact: true }).click();
  try { await expect(dialog).toHaveCount(0); } finally { release(); }
  const response = await kept;
  expect(response.ok()).toBe(true);
  expect((await response.json()).until).toBeGreaterThan(0);
  await expect(p.locator('.toast')).toContainText(s('fc.keepUntil').split('{until}')[0]);
  await confirm(1);
  await expect(dialog.getByRole('button', { name: s('fc.keepDay'), exact: true })).toHaveCount(0);
  await unanswered.click();
  const deleted = p.waitForRequest((r) => r.method() === 'DELETE' && r.url().endsWith('/api/forum-posts/1'));
  await dialog.getByRole('button', { name: s('fc.delete'), exact: true }).click();
  expect((await deleted).postData()).toBeNull(); // the reason never travels with the post
  await expect(p.locator('[data-post="1"]')).toHaveCount(0);
  await confirm(4); // held: no offer; no reason required
  await expect(dialog.getByRole('button', { name: s('fc.keepDay'), exact: true })).toHaveCount(0);
  await dialog.getByRole('button', { name: s('fc.delete'), exact: true }).click();
  await expect(p.locator('[data-post="4"]')).toHaveCount(0);
});

test('an old lifted row does not mark newer posts below the viewport as seen', async ({ page, qa, open }) => {
  let seen = 100;
  const marked: number[] = [];
  await page.route('**/api/forum-posts/visit', async (route) => {
    if (route.request().method() === 'PUT') {
      const { msg } = route.request().postDataJSON() as { msg: number };
      marked.push(msg); seen = Math.max(seen, msg);
      await route.fulfill({ status: 204 });
    } else await route.fulfill({ json: { seen, latest: 200 } });
  });
  await page.route('**/api/live*', (route) => route.fulfill({ json: { seq: 1, posts: [], gone: [], topics: {}, latest: 200 } }));
  await page.route('**/api/forum-posts/feed/page*', async (route) => {
    const res = await route.fetch(), feed = await res.json() as { posts: ChannelFeedPost[] };
    const post = (id: number): ChannelFeedPost => ({ ...feed.posts[0], id, msg: id, status: 'live', mine: false,
      body: `Synthetic post ${id}`, anon: false, topic: null, comments: id === 101 ? 0 : 1, photos: [], poll: undefined, help: undefined });
    await route.fulfill({ json: { posts: [post(101), post(200), post(99)], cursor: null } });
  });
  const ali = await openAli(page, qa, open);
  await expect.poll(() => page.locator('[data-compose]').count()).toBe(0);
  expect(marked).toEqual([]); // prefetch does not read anything
  await page.addStyleTag({ content: '[data-post="101"] { min-height: 120vh; }' });
  await page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: s('tab.forum') }).click();
  await expect.poll(() => marked.includes(101)).toBe(true);
  expect(marked).not.toContain(200);
  await expect(page.locator('.read + [data-post]')).toHaveAttribute('data-post', '99');
  await page.locator('[data-post="200"]').scrollIntoViewIfNeeded();
  await expect.poll(() => marked.includes(200)).toBe(true);
  await ali.look('newer publication below lifted row');
});

/** Controlled publications, with the real browser deciding which rows enter the viewport. */
const readPost = (id: number, body = `Read check ${id}`): ChannelFeedPost => ({
  id, msg: id, body, status: 'live', at: Math.floor(Date.now() / 1000) - 3600, mine: false, anon: false,
  nick: null, sign: 'Synthetic student', person: null, comments: 1, thread: null, faces: [], reactions: [],
  hearts: 0, hearted: false, hot: false, photos: [],
});
async function readVisits(page: Page) {
  const state = { seen: 100, marked: [] as number[], news: [] as ChannelFeedPost[] };
  await page.route('**/api/forum-posts/visit', async (route) => {
    if (route.request().method() === 'PUT') {
      const { msg } = route.request().postDataJSON() as { msg: number };
      state.marked.push(msg); state.seen = Math.max(state.seen, msg);
      await route.fulfill({ status: 204 });
    } else await route.fulfill({ json: { seen: state.seen, latest: 200 } });
  });
  await page.route('**/api/live*', (route) => {
    const since = Number(new URL(route.request().url()).searchParams.get('since') ?? 1);
    // A request only acknowledges a publication once the client asks from its sequence.
    return route.fulfill({ json: { seq: 1 + state.news.length, posts: state.news.slice(since - 1), gone: [], topics: {}, latest: 200 } });
  });
  return state;
}

test('rows arriving after the reader opens are marked without another redraw or scroll', async ({ page, qa, open }) => {
  const visits = await readVisits(page);
  let land!: () => void;
  const landed = new Promise<void>((done) => { land = done; });
  await page.route('**/api/forum-posts/feed/page*', async (route) => {
    await landed;
    await route.fulfill({ json: { posts: [readPost(101), readPost(200)], cursor: null } });
  });
  await openAli(page, qa, open);
  await page.addStyleTag({ content: '[data-post="101"] { min-height: 120vh; }' });
  await page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: s('tab.forum') }).click();
  await expect(page.locator('.tab.on .sk').first()).toBeVisible();
  expect(visits.marked).toEqual([]);
  land();
  await expect.poll(() => visits.marked.includes(101)).toBe(true);
  expect(visits.marked).not.toContain(200);
});

test('a row added by paging is read when it enters the viewport', async ({ page, qa, open }) => {
  const visits = await readVisits(page);
  let land!: () => void;
  const landed = new Promise<void>((done) => { land = done; });
  await page.route('**/api/forum-posts/feed/page*', async (route) => {
    if (new URL(route.request().url()).searchParams.has('cursor')) {
      await landed;
      await route.fulfill({ json: { posts: [readPost(150, 'Keep paged row')], cursor: null } });
    } else await route.fulfill({ json: { posts: [readPost(101, 'Keep lifted row'), readPost(200)], cursor: 'next' } });
  });
  await openAli(page, qa, open);
  await page.addStyleTag({ content: '[data-post="101"] { min-height: 120vh; }' });
  await page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: s('tab.forum') }).click();
  await expect.poll(() => visits.marked.includes(101)).toBe(true);
  // Search leaves the newer row unread, so the paged row must advance the watermark itself.
  await page.locator('.tab.on .page.scroll').evaluate((el) => { el.scrollTop = 0; });
  await page.getByRole('searchbox', { name: s('fc.search'), exact: true }).fill('Keep');
  await expect(page.locator('[data-post="200"]')).toHaveCount(0);
  await page.locator('.tab.on .more').scrollIntoViewIfNeeded();
  land();
  await page.locator('[data-post="150"]').scrollIntoViewIfNeeded();
  await expect.poll(() => visits.marked.includes(150)).toBe(true);
  expect(visits.marked).not.toContain(200);
});

test('the new-post pill admits a row that is then read in the viewport', async ({ page, qa, open }) => {
  const visits = await readVisits(page);
  let posts = [readPost(101), readPost(99), readPost(98)];
  await page.route('**/api/forum-posts/feed/page*', (route) => route.fulfill({ json: { posts, cursor: null } }));
  await openAli(page, qa, open);
  await page.addStyleTag({ content: '[data-post] { min-height: 120vh; }' });
  await page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: s('tab.forum') }).click();
  await expect.poll(() => visits.marked.includes(101)).toBe(true);
  const older = page.locator('[data-post="98"]');
  await older.scrollIntoViewIfNeeded();
  await expect(older).toBeInViewport();
  const incoming = readPost(200);
  posts = [incoming, ...posts];
  visits.news.push(incoming);
  const pill = page.locator('.tab.on .pill button');
  await expect(pill).toBeVisible();
  await expect(page.locator('[data-post="200"]')).toHaveCount(0);
  expect(visits.marked).not.toContain(200);
  await pill.click();
  await expect.poll(() => visits.marked.includes(200)).toBe(true);
});

/** a small picture drawn in the page, as a file the phone's picker would hand over */
async function picture(p: Page) {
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
  return { name: 'landscape.png', mimeType: 'image/png', buffer: Buffer.from(image, 'base64') };
}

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

// The search above the title is hidden by a scroll (ui/PullSearch): a page with little on it must have that scroll too
test('opened before its posts are in: the title stands in its place, and stays there as they land', async ({ page, open }) => {
  let land!: () => void;
  const landed = new Promise<void>((r) => { land = r; });
  await page.route('**/api/forum-posts/feed/page?*', async (route) => { await landed; await route.continue(); });
  const p = (await open('Ali')).page;
  await p.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: s('tab.forum') }).click();
  const feed = p.locator('section[aria-hidden="false"] .page.scroll'), title = p.getByRole('heading', { name: s('tab.forum'), exact: true });
  await expect(feed.locator('.sk').first()).toBeVisible();
  const at = async () => ({ scrolled: await feed.evaluate((el) => el.scrollTop), title: (await title.boundingBox())!.y });
  await expect.poll(async () => (await at()).scrolled, { message: 'the search is out of sight over the grey rows' }).toBe(56);
  const before = await at();
  land();
  await expect(p.locator('article', { hasText: HACK })).toBeVisible();
  expect(await at(), 'nothing moved as the posts came').toEqual(before);
});

test('a new post is published at once, with no moderator and no error', async ({ page, qa, open }) => {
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
  // no AI here, and no hold: it is live at once, the app says nothing about a moderator
  await expect(p.getByText(s('common.error'))).toHaveCount(0);
  await expect(p.getByText(s('fc.heldSay'))).toHaveCount(0);
  const mine = row(p, POST);
  await expect(mine).toBeVisible();
  await expect(p.locator('[data-post] article').first(), 'my post is at the top').toContainText(POST);
  // live, waiting only for the bot's send (off in qa): no reactions, no answers, no way into it, no Telegram link yet
  await expect(mine.getByText(s('fc.publishing'))).toBeVisible();
  await expect(mine.locator('footer')).toHaveCount(0);
  await expect(mine.locator('.open')).toHaveCount(0);
  await ali.look('post publishing');

  const { posts } = await ali.api<{ posts: { body: string; status: string }[] }>('/api/forum-posts/feed/page'); // my post is in my own feed
  expect(posts.find((x) => x.body === POST)?.status).toBe('live');
  expect(await asked(p, 'web_app_open_tg_link'), 'nothing opened in Telegram').toEqual([]);

  // a reload keeps it at the top of my feed (the server's copy, not the stand-in)
  await reload(p);
  await forum(ali);
  await expect(row(p, POST)).toBeVisible();
  await expect(p.getByText(s('common.error'))).toHaveCount(0);
  await ali.look('post publishing after reload');
});

test('a photo in an answer can be removed and sent without words', async ({ page, qa, open }, info) => {
  const ali = await openAli(page, qa, open);
  const p = await forum(ali);
  const thread = await openPost(p, HACK);
  const payload = await picture(p);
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
  await expect(send).toHaveClass(/\bready\b/); // the photo is up: a tap before that only says it is still on its way
  await send.click();
  await expect(thread.locator('.row.mine').getByRole('button', { name: s('fc.photo') })).toBeVisible();
  await expect(remove).toHaveCount(0);
  await expect(thread.getByRole('textbox')).toHaveValue('');
});

// The AI's look after publishing (a hide with the author told, a note for moderators) is covered by the server's
// test_forum_open.py: qa has no AI model.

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
  // the plain Reply under an answer does the same; cancelling leaves a plain answer
  await again.locator('.row', { hasText: 'I can do the design' }).locator('.reply').click();
  await expect(again.locator('.to')).toContainText('I can do the design');
  await again.locator('.to').getByRole('button', { name: s('common.cancel') }).click();
  await expect(again.locator('.to')).toHaveCount(0);
});

/** A finger on the glass: Chromium's own touch input, which scrolls and is taken by the browser as a real one is; WebKit
 *  has none to inject, so there a held mouse goes through the same handlers. */
async function finger(p: Page, browserName: string) {
  const cdp = browserName === 'chromium' ? await p.context().newCDPSession(p) : null;
  const touch = (type: 'touchStart' | 'touchMove' | 'touchEnd', x = 0, y = 0) => cdp!.send('Input.dispatchTouchEvent', { type, touchPoints: type === 'touchEnd' ? [] : [{ x, y, id: 1 }] });
  return {
    /** down at the first point, through the others a frame at a time, and up unless it is held */
    async go(points: [number, number][], hold = false) {
      let [x, y] = points[0];
      if (cdp) await touch('touchStart', x, y); else { await p.mouse.move(x, y); await p.mouse.down(); }
      for (const [nx, ny] of points.slice(1)) {
        for (let i = 1; i <= 10; i++) {
          await p.waitForTimeout(16);
          const at = [x + (nx - x) * i / 10, y + (ny - y) * i / 10] as const;
          if (cdp) await touch('touchMove', ...at); else await p.mouse.move(...at);
        }
        [x, y] = [nx, ny];
      }
      if (!hold) await this.up();
    },
    async up() { if (cdp) await touch('touchEnd'); else await p.mouse.up(); },
  };
}
const shift = (row: Locator) => row.evaluate((el) => new DOMMatrix(getComputedStyle(el).transform).e);
const ticks = async (p: Page) => (await asked(p, 'web_app_trigger_haptic_feedback') as { impact_style?: string }[]).filter((h) => h.impact_style === 'light').length;

test('a comment swiped to the left is answered: the field opens with it quoted, who signs stays, one tick', async ({ page, qa, open, browserName }) => {
  const ali = await openAli(page, qa, open);
  const p = await forum(ali);
  const thread = await openPost(p, HACK), chip = thread.locator('.to'), box = thread.getByRole('textbox'), who = thread.getByRole('switch');
  const question = thread.locator('.row', { hasText: 'Is there a team chat already?' }), design = thread.locator('.row', { hasText: 'I can do the design' });
  await expect(question).toBeVisible();
  await expect(thread).toHaveClass(/\bset\b/); // the screen has come to rest
  const f = await finger(p, browserName);
  const mid = async (row: Locator) => { const b = (await row.boundingBox())!; return [b.x + 260, b.y + b.height / 2] as [number, number]; };

  // a short one goes back and answers nothing
  let [x, y] = await mid(question);
  await f.go([[x, y], [x - 34, y]], true);
  await expect.poll(() => shift(question), { message: 'the comment follows the finger' }).toBeLessThan(-5);
  await expect(question.locator('.arrow')).toHaveCount(1);
  await expect(question.locator('.arrow.full')).toHaveCount(0);
  await f.up();
  await expect(question.locator('.arrow')).toHaveCount(0);
  expect(await shift(question)).toBe(0);
  await expect(chip).toHaveCount(0);
  await expect(box).not.toBeFocused();

  // past the point: the arrow is full, one light tick however long it is held, and letting go answers
  const before = await ticks(p);
  await f.go([[x, y], [x - 110, y + 14], [x - 90, y + 14], [x - 120, y + 14]], true);
  await expect(question.locator('.arrow.full')).toHaveCount(1);
  expect(await shift(question), 'past the point it gives less and less').toBeGreaterThan(-81);
  await ali.look('swipe held');
  await expect(chip, 'nothing is answered under a held finger').toHaveCount(0);
  await f.up();
  await expect(chip).toContainText('Is there a team chat already?');
  await expect(chip).toContainText('Bota');
  await expect(box).toBeFocused();
  await expect(who).toHaveAttribute('aria-checked', 'false');
  await expect(question.locator('.arrow')).toHaveCount(0);
  expect(await shift(question)).toBe(0);
  expect(await ticks(p) - before, 'one light tick').toBe(1);

  // under a mask it stays a mask, and the quote moves to the other comment; motion not wanted: no spring
  await who.click();
  await expect(who).toHaveAttribute('aria-checked', 'true');
  await p.emulateMedia({ reducedMotion: 'reduce' });
  [x, y] = await mid(design);
  await f.go([[x, y], [x - 90, y]], true);
  await f.up();
  await expect(chip).toContainText('I can do the design');
  expect(await design.evaluate((el) => el.getAnimations().length)).toBe(0);
  await expect(who).toHaveAttribute('aria-checked', 'true');

  // sent, it is an answer to that comment; mine still on its way can't be answered, so it doesn't move
  await box.fill('Good, then we have a designer');
  await thread.getByRole('button', { name: s('forumb.send'), exact: true }).click();
  const mine = thread.locator('.row.mine', { hasText: 'Good, then we have a designer' });
  await expect(mine.locator('.q')).toContainText('I can do the design');
  await expect(thread.locator('.row.sending')).toHaveCount(0);
  await expect(mine.locator('.reply')).toHaveCount(0);
  await p.waitForTimeout(400); // the page has scrolled to it
  [x, y] = await mid(mine);
  await f.go([[x, y], [x - 90, y]], true);
  expect(await shift(mine)).toBe(0);
  await f.up();
  await expect(chip).toHaveCount(0);
});

test('a scroll, a swipe from the left edge and one to the right are never a swipe to answer', async ({ page, qa, open, browserName }) => {
  test.skip(browserName !== 'chromium', 'real touch input is Chromium only');
  qa.sql(`WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 24)
    INSERT INTO fchan_comments (msg_id, post_id, user_id, at, body, name) SELECT 700 + i, 1, CASE i % 2 WHEN 0 THEN 1 ELSE 3 END,
      (SELECT max(at) FROM fchan_comments) + i, 'Comment number ' || i || ', long enough to be read on a phone', 'Someone' FROM n;`);
  const ali = await openAli(page, qa, open);
  const p = await forum(ali);
  const thread = await openPost(p, HACK), sc = thread.locator('.sc');
  await expect(thread.getByText('Comment number 24,')).toBeAttached();
  await expect(thread).toHaveClass(/\bset\b/);
  const f = await finger(p, browserName), top = () => sc.evaluate((el) => el.scrollTop), before = await ticks(p);
  // any row that moves sideways or takes an arrow, however briefly
  await sc.evaluate((el) => {
    const w = window as unknown as { __swiped: number };
    w.__swiped = 0;
    new MutationObserver((l) => { for (const m of l) if ((m.target as HTMLElement).style?.transform || [...m.addedNodes].some((n) => (n as Element).classList?.contains('arrow'))) w.__swiped++; })
      .observe(el, { subtree: true, childList: true, attributes: true, attributeFilter: ['style'] });
  });
  const quiet = async (what: string) => {
    expect(await p.evaluate(() => (window as unknown as { __swiped: number }).__swiped), what).toBe(0);
    await expect(thread.locator('.to'), what).toHaveCount(0);
    await expect(thread, what).toBeVisible();
  };
  // up and down, straight and with a thumb's slant to the left; and one that turns left once the page moves
  for (const [what, path] of [
    ['straight up', [[200, 600], [200, 400]]], ['slanted', [[260, 600], [190, 420]]], ['back down', [[200, 420], [170, 600]]],
    ['up, then left', [[300, 600], [300, 520], [120, 500]]],
  ] as [string, [number, number][]][]) {
    const was = await top();
    await f.go(path);
    await expect.poll(async () => Math.abs(await top() - was), { message: `${what}: the page scrolls` }).toBeGreaterThan(40);
    await quiet(what);
    await p.waitForTimeout(400); // its glide is over
  }
  // the phone's Back from the edge, and a plain swipe to the right
  for (const [what, path] of [['from the edge', [[3, 500], [240, 505]]], ['to the right', [[120, 500], [300, 500]]]] as [string, [number, number][]][]) {
    await f.go(path);
    await quiet(what);
  }
  expect(await ticks(p)).toBe(before);
  // and the same rows still take a swipe to the left
  await f.go([[300, 500], [190, 500]]);
  await expect(thread.locator('.to')).toContainText('Comment number');
});

// ---- the talk and the keyboard, as calm as Threads (the owner, Dec 26)
/** the hackathon's talk, long: 24 answers more, one with a link, the first with a photo, the post with a poll; an
 *  iPhone's keyboard stood in for; the screen at rest */
async function longTalk(page: Page, qa: Qa, open: (who: 'Ali', o?: { platform: 'ios' }) => Promise<Phone>) {
  qa.sql(`WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 24)
    INSERT INTO fchan_comments (msg_id, post_id, user_id, at, body, name) SELECT 700 + i, 1, CASE i % 2 WHEN 0 THEN 1 ELSE 3 END, (SELECT max(at) FROM fchan_comments) + i,
      CASE i WHEN 3 THEN 'The rules are at https://example.com/rules' ELSE 'Comment number ' || i || ', long enough to be read on a phone' END, 'Someone' FROM n;`);
  await page.route(/\/api\/forum-posts\/1\/thread(\?|$)/, async (r) => {
    if (r.request().method() !== 'GET') return r.fallback(); // an answer sent goes to the same address
    const res = await r.fetch(), page = await res.json() as { items: { body: string; photos?: unknown[] }[] };
    for (const c of page.items) if (c.body.startsWith('I can do the design')) c.photos = [{ url: FACE, thumb: FACE, w: 1, h: 1, blur: '' }];
    await r.fulfill({ response: res, json: page });
  });
  await page.route('**/api/forum-posts/feed/page?*', async (r) => {
    const res = await r.fetch(), feed = await res.json() as { posts: { id: number; poll?: unknown }[] };
    for (const x of feed.posts) if (x.id === 1) x.poll = { options: ['Friday', 'Saturday'], days: 3, closes: Math.floor(Date.now() / 1000) + 86400, closed: false, voted: false, total: 0, counts: null };
    await r.fulfill({ response: res, json: feed });
  });
  await iosKeyboard(page);
  const ali = await open('Ali', { platform: 'ios' });
  const p = await forum(ali), thread = await openPost(p, HACK);
  await expect(thread.getByText('Comment number 24,')).toBeAttached();
  await expect(thread).toHaveClass(/\bset\b/);
  return { ali, p, thread, sc: thread.locator('.sc'), box: thread.getByRole('textbox'), chip: thread.locator('.to'), bar: thread.locator('.pen'),
    line: (text: string) => thread.locator('.row', { hasText: text }) };
}
/** the talk brought to where this stands in the middle of what the keyboard leaves */
const bring = (l: Locator) => l.evaluate((el) => { const sc = el.closest('.sc')!; sc.scrollTop += el.getBoundingClientRect().top - 240; });

test('with the keyboard up a tap on the talk only hides it: the words and whom they answer stay, nothing opens', async ({ page, qa, open }) => {
  const { p, thread, box, chip, line } = await longTalk(page, qa, open);
  await line('Is there a team chat already?').locator('.reply').click();
  await expect(chip).toContainText('Is there a team chat already?');
  await expect(box).toBeFocused();
  await box.pressSequentially('Half a thought');
  const layers = await p.getByRole('dialog').count();
  const design = line('I can do the design'), post = thread.locator('article.post');
  for (const [what, l, at] of [
    ['a comment', line('Comment number 8,').locator('.body'), undefined], ['the empty space beside one', line('Comment number 8,'), { x: 24, y: 30 }],
    ['the post', post.locator('.body'), undefined], ['a link', line('The rules are at').getByRole('link'), undefined],
    ['a photo in a comment', design.locator('.shot'), undefined], ["the post's photo", post.locator('.shot').first(), undefined], ["the post's poll", post.locator('.opt').first(), undefined],
    ['reactions', post.locator('.rx'), undefined], ['a face', design.locator('.face button'), undefined], ['a name', design.locator('.name'), undefined],
    ['the dots', design.locator('.dots'), undefined],
  ] as [string, Locator, { x: number; y: number } | undefined][]) {
    await box.click();
    await expect.poll(() => kbUp(p), what).toBe(true);
    await p.waitForTimeout(450); // it stands
    await bring(l);
    await l.hover({ position: at });
    expect(await kbUp(p), `${what}: the pointer passing over is no press`).toBe(true);
    await l.click({ position: at });
    await expect.poll(() => kbUp(p), `${what}: the keyboard goes`).toBe(false);
    await expect(box, what).not.toBeFocused();
    await expect(box, what).toHaveValue('Half a thought');
    await expect(chip, what).toContainText('Is there a team chat already?');
    await p.waitForTimeout(150);
    expect(await p.getByRole('dialog').count(), `${what}: nothing opened`).toBe(layers);
    await expect(p.getByRole('menu'), what).toHaveCount(0);
    await expect(thread.locator('.five'), what).toHaveCount(0);
  }
  expect(await asked(p, 'web_app_open_link')).toEqual([]);
  // whom it answers can be taken off with no keyboard too, and that brings none
  await chip.getByRole('button', { name: s('common.cancel') }).click();
  await expect(chip).toHaveCount(0);
  await expect(box).toHaveValue('Half a thought');
  expect(await kbUp(p)).toBe(false);
});

test('a drag down hides the keyboard, a drag up reads on over it; a talk at its end comes down with the field', async ({ page, qa, open, browserName }) => {
  const { p, thread, sc, box, chip, line } = await longTalk(page, qa, open);
  const f = await finger(p, browserName);
  await box.click();
  await box.pressSequentially('Half a thought');
  await p.waitForTimeout(500);
  // WebKit has no touch to inject and a mouse's own press takes the focus: there the finger's events alone are sent
  const drag = (a: [number, number], b: [number, number]) => browserName === 'chromium' ? f.go([a, b]) : p.evaluate(([[x, y], [x2, y2]]) => {
    const el = document.elementFromPoint(x, y)!, send = (type: string, k: number) => el.dispatchEvent(new PointerEvent(type, { bubbles: true, isPrimary: true, pointerId: 9, pointerType: 'touch', clientX: x + (x2 - x) * k, clientY: y + (y2 - y) * k }));
    send('pointerdown', 0);
    for (let i = 1; i <= 10; i++) send('pointermove', i / 10);
    send('pointerup', 1);
  }, [a, b] as const);
  await drag([200, 380], [200, 240]);
  await p.waitForTimeout(300);
  expect(await kbUp(p), 'reading on keeps it').toBe(true);
  await expect(box).toBeFocused();
  await drag([200, 240], [204, 340]);
  await expect.poll(() => kbUp(p)).toBe(false);
  await expect(box).toHaveValue('Half a thought');
  await expect(chip).toHaveCount(0);
  // read to the end: the last answer stands over the field, up with the keyboard and down without it, no hole left
  await box.click();
  await p.waitForTimeout(500);
  await sc.evaluate((el) => { el.scrollTop = el.scrollHeight; });
  const gap = async () => { const a = (await line('Comment number 24,').boundingBox())!, b = (await thread.locator('.pen').boundingBox())!; return Math.round(b.y - a.y - a.height); };
  await expect.poll(gap).toBeGreaterThanOrEqual(8);
  expect(await gap()).toBeLessThan(60);
  await line('Comment number 22,').locator('.body').click();
  await expect.poll(() => kbUp(p)).toBe(false);
  await p.waitForTimeout(500);
  expect(await gap()).toBeGreaterThanOrEqual(8);
  expect(await gap()).toBeLessThan(60);
});

test('only Reply (or a swipe) answers: a tap with no keyboard starts nothing; the comment answered and the last ones stay over the field', async ({ page, qa, open, browserName }) => {
  const { ali, p, thread, sc, box, chip, bar, line } = await longTalk(page, qa, open);
  const over = async (l: Locator) => { const a = await l.boundingBox(), b = (await bar.boundingBox())!; return a ? Math.round(b.y - a.y - a.height) : -999; }; // (no box: its row is made anew as the answer goes out)
  const eight = line('Comment number 8,');
  await bring(eight);
  await eight.locator('.body').click();
  await p.waitForTimeout(200);
  await expect(chip).toHaveCount(0);
  await expect(box).not.toBeFocused();
  expect(await kbUp(p)).toBe(false);
  // a comment low on the screen, where the keyboard will be: it comes up to stand over the field
  await eight.evaluate((el) => { el.closest('.sc')!.scrollTop += el.getBoundingClientRect().top - (innerHeight - 220); });
  await eight.locator('.reply').click();
  await expect(chip).toContainText('Comment number 8,');
  await expect.poll(() => kbUp(p)).toBe(true);
  await expect.poll(() => over(eight), 'the one answered stands over the field').toBeGreaterThanOrEqual(0);
  await p.waitForTimeout(500);
  expect(await over(eight)).toBeGreaterThanOrEqual(0);
  expect((await eight.boundingBox())!.y).toBeGreaterThan(60);
  // Reply under another one with the keyboard up: it only moves on, the keyboard stays
  await line('Comment number 7,').locator('.reply').click();
  await expect(chip).toContainText('Comment number 7,');
  await expect(box).toBeFocused();
  expect(await kbUp(p)).toBe(true);
  // a swipe with the keyboard up, too
  const f = await finger(p, browserName), b = (await line('Comment number 6,').boundingBox())!;
  await f.go([[b.x + 300, b.y + 14], [b.x + 190, b.y + 16]]);
  await expect(chip).toContainText('Comment number 6,');
  await expect(box).toBeFocused();
  // several in a row: each stands over the field, the keyboard never goes; the field growing hides none
  for (const w of ['One', 'Two of them', 'Three, the last']) {
    await box.fill(w);
    await thread.getByRole('button', { name: s('forumb.send'), exact: true }).click();
    const mine = thread.locator('.row.mine', { hasText: w });
    await expect.poll(() => over(mine), `${w} is in sight`).toBeGreaterThanOrEqual(0);
    await expect(box).toBeFocused();
    expect(await kbUp(p)).toBe(true);
  }
  await p.waitForTimeout(500);
  await box.fill('A line\nand another\nand a third');
  await expect.poll(() => over(thread.locator('.row.mine').last()), 'over a taller field').toBeGreaterThanOrEqual(0);
  // put away, then up again by the field itself: the last ones in sight ride up with it
  await sc.evaluate((el) => { el.scrollTop = el.scrollHeight; });
  await line('Three, the last').locator('.body').click();
  await expect.poll(() => kbUp(p)).toBe(false);
  await p.waitForTimeout(500);
  await box.click();
  await expect.poll(() => kbUp(p)).toBe(true);
  await p.waitForTimeout(500);
  expect(await over(line('Three, the last'))).toBeGreaterThanOrEqual(0);
  // words begun as a reply are still one after Back
  await line('Comment number 24,').locator('.reply').click();
  await expect(chip).toContainText('Comment number 24,');
  await ali.back.press();
  await expect(thread).toHaveCount(0);
  const again = await openPost(p, HACK);
  await expect(again.getByRole('textbox')).toHaveValue('A line\nand another\nand a third');
  await expect(again.locator('.to')).toContainText('Comment number 24,');
});

test('with no keyboard the first tap works: a link, photos, a poll, the reactions, a name, a face, the dots', async ({ page, qa, open }) => {
  const { ali, p, thread, line } = await longTalk(page, qa, open);
  const design = line('I can do the design'), post = thread.locator('article.post'), viewer = p.locator('.viewer');
  // even right after the keyboard went
  await thread.getByRole('textbox').click();
  await expect.poll(() => kbUp(p)).toBe(true);
  await kbDone(p);
  await p.waitForTimeout(500);
  const link = line('The rules are at').getByRole('link');
  await bring(link);
  await link.click();
  await expect.poll(() => asked(p, 'web_app_open_link')).toEqual([expect.objectContaining({ url: 'https://example.com/rules' })]);
  for (const shot of [design.locator('.shot'), post.locator('.shot').first()]) {
    await bring(shot);
    await shot.click();
    await expect(viewer).toBeVisible();
    await ali.back.press();
    await expect(viewer).toHaveCount(0);
  }
  await post.locator('.rx').click();
  await expect(thread.locator('.five')).toBeVisible();
  await post.locator('.rx').click();
  await bring(design);
  await design.locator('.dots').click();
  await expect(p.getByRole('menu')).toBeVisible();
  await ali.back.press();
  await expect(p.getByRole('menu')).toHaveCount(0);
  const layers = await p.getByRole('dialog').count();
  for (const who of [design.locator('.name'), design.locator('.face button')]) {
    await who.click();
    await expect(p.getByRole('dialog')).not.toHaveCount(layers);
    await ali.back.press();
    await expect(p.getByRole('dialog')).toHaveCount(layers);
  }
  const vote = p.waitForRequest((r) => r.method() === 'PUT' && /vote/.test(r.url()));
  await page.route(/\/api\/forum-posts\/1\/vote$/, (r) => r.fulfill({ json: { options: ['Friday', 'Saturday'], days: 3, closes: 4e9, closed: false, voted: true, total: 1, counts: null } }));
  await bring(post.locator('.opt').first());
  await post.locator('.opt').first().click();
  await vote;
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

test("a post's photos slide sideways in the feed: the strip itself takes the finger (an iPhone asks the strip, not its photos)", async ({ page, qa, open }) => {
  const p = await forum(await openAli(page, qa, open));
  const strip = p.locator('article.post .shots:not(.one)').first();
  await strip.scrollIntoViewIfNeeded();
  await expect(strip).toHaveCSS('pointer-events', 'auto');
  expect(await strip.evaluate((e) => e.scrollWidth > e.clientWidth)).toBe(true);
});

test('a reaction on a post: the five come up on a tap, the heart one of them; it answers at once and the server keeps it', async ({ page, qa, open }) => {
  const ali = await openAli(page, qa, open);
  const p = await forum(ali);
  const heart = row(p, 'Lost a black umbrella').getByRole('button', { name: new RegExp(`^${s('fc.appHearts')}: `) });
  await heart.scrollIntoViewIfNeeded();
  await expect(heart).toHaveAttribute('aria-pressed', 'false');
  // the count is the app's and Telegram's together
  const n = Number(/\d+$/.exec((await heart.getAttribute('aria-label'))!)![0]);
  // no "like" apart from the rest: a tap offers the five, none of them mine yet
  const five = p.getByRole('group', { name: s('fc.reactChoose'), exact: true });
  await heart.click();
  await expect(five.getByRole('button')).toHaveCount(5);
  await expect(five.getByRole('button', { pressed: true })).toHaveCount(0);
  // each emoji in the middle of its button: the picked one's circle is drawn round it
  const off = await five.getByRole('button').evaluateAll((all) => all.map((b) => {
    const range = document.createRange(), box = b.getBoundingClientRect();
    range.selectNodeContents(b);
    const glyph = range.getBoundingClientRect();
    return Math.abs(glyph.left + glyph.width / 2 - box.left - box.width / 2);
  }));
  expect(Math.max(...off)).toBeLessThan(1);
  await five.getByRole('button').first().click();
  await expect(five).toHaveCount(0);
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

  // mine is lit among the five, and a tap on it takes it back
  await p.bringToFront(); // Dana's phone was opened last; Ali's tap needs a visible page.
  await heart.click();
  await expect(five.getByRole('button', { pressed: true })).toHaveCount(1);
  await five.getByRole('button', { pressed: true }).click();
  await expect(heart).toHaveAttribute('aria-pressed', 'false');
  await expect(heart).toHaveAccessibleName(`${s('fc.appHearts')}: ${n}`);
  await expect.poll(mine).toMatchObject({ hearts: 0, hearted: false });
  await ali.look('heart taken back');
});

test('in the feed a tap opens the post and a double tap is a heart: the post goes home to its row, nothing else is tapped; the plane by the title opens the channel', async ({ page, qa, open }) => {
  const ali = await openAli(page, qa, open);
  const p = await forum(ali);
  const post = row(p, 'Lost a black umbrella'), heart = post.getByRole('button', { name: new RegExp(`^${s('fc.appHearts')}: `) });
  const thread = p.getByRole('dialog', { name: s('fct.title'), exact: true });
  await expect(heart).toHaveAttribute('aria-pressed', 'false');
  await post.locator('.open').dblclick({ position: { x: 200, y: 22 } });
  await expect(heart).toHaveAttribute('aria-pressed', 'true');
  await expect(thread).toHaveCount(0);
  // a keyboard's press opens it, and is never half of a double tap
  await post.locator('.open').press('Enter');
  await expect(thread).toBeVisible();
  await ali.back.press();
  await expect(thread).toHaveCount(0);
  // Share went behind the dots; the row keeps the reactions and the answers
  await expect(post.locator('footer').getByRole('button')).toHaveCount(2);
  await p.getByRole('button', { name: s('fct.tg'), exact: true }).click();
  await expect.poll(() => asked(p, 'web_app_open_tg_link')).toEqual([{ path_full: '/KBTUappForum' }]);
});

test('a heart only as it was meant: not after Back, not after a drag; one pressed while another choice fails is not taken back', async ({ page, qa, open }) => {
  const ali = await openAli(page, qa, open);
  const p = await forum(ali);
  const post = row(p, 'Lost a black umbrella'), rx = post.locator('.rx'), thread = p.getByRole('dialog', { name: s('fct.title'), exact: true });
  await expect(rx).toHaveAttribute('aria-pressed', 'false');
  // a tap, Back at once, a tap at the same place
  const box = (await post.locator('.open').boundingBox())!, x = box.x + 200, y = box.y + 22;
  await p.mouse.click(x, y);
  await p.keyboard.press('Escape');
  await p.mouse.click(x, y);
  await expect(rx).toHaveAttribute('aria-pressed', 'false');
  await p.waitForTimeout(600); // the film's end, whichever way the second tap sent it
  if (await thread.count()) await ali.back.press();
  await expect(thread).toHaveCount(0);

  // on the post's own screen: a drag that ends where a tap follows
  const full = (await openPost(p, 'Lost a black umbrella')).locator('.post.full');
  await p.waitForTimeout(600);
  const words = (await full.locator('.body').boundingBox())!, wx = words.x + 20, wy = words.y + 10;
  await p.mouse.move(wx, wy);
  await p.mouse.down();
  await p.mouse.move(wx + 50, wy, { steps: 3 });
  await p.mouse.up();
  await p.mouse.click(wx + 50, wy);
  await expect(full.locator('.rx')).toHaveAttribute('aria-pressed', 'false');
  await p.waitForTimeout(350);
  await p.mouse.dblclick(wx + 50, wy);
  await expect(full.locator('.rx')).toHaveAttribute('aria-pressed', 'true');
  await ali.back.press();
  await expect(thread).toHaveCount(0);

  // mine is the heart; the fire is on its way as the finger goes down on the heart, and fails before it lifts
  ali.allow(/\/react|Failed to load resource/);
  let fail = () => {};
  const failing = new Promise<void>((r) => { fail = r; }), sent: unknown[] = [];
  await page.route(/\/api\/forum-posts\/\d+\/react$/, async (r) => {
    sent.push(r.request().postDataJSON().emoji);
    await failing;
    await r.fulfill({ status: 503, json: { error: 'unavailable', message: '' } });
  });
  const five = p.getByRole('group', { name: s('fc.reactChoose'), exact: true }), on = five.getByRole('button', { pressed: true });
  await rx.click();
  await five.getByRole('button').last().click();
  await rx.click();
  await expect(on).toHaveText('\u{1f525}');
  await five.getByRole('button').first().hover();
  await p.mouse.down();
  fail();
  await expect(on).toHaveText('\u2764\ufe0f');
  await p.mouse.up();
  await expect(five).toHaveCount(0);
  await expect(rx).toHaveAttribute('aria-pressed', 'true');
  expect(sent).toEqual(['\u{1f525}']);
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
  await expect(p.getByRole('status').filter({ hasText: s('fc.editedSay') })).toBeVisible(); // the toast is short: look for it first
  await expect(dialog).toHaveCount(0);
  await expect(mine).toContainText('2000 tenge');
  await expect(mine).toContainText(s('fc.edited'));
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
  // its dots hold nothing about its author: Copy, Share and Report, as on anyone's
  await anon.getByRole('button', { name: s('common.more'), exact: true }).click();
  await expect(p.getByRole('menu').getByRole('menuitem')).toHaveText([s('tgc.copy'), s('event.share'), s('cm.report')]);
  await p.keyboard.press('Escape');
  const thread = await openPost(p, 'Is the library open on Sunday');
  await expect(thread.locator('article.post .face .mask')).toBeVisible();
  await expect(thread.locator('article.post .face img, article.post .face button')).toHaveCount(0);
  await ali.look('anonymous post');
});

test('on a post\'s own screen Share stands by the answers, one tap passes the post on; its dots no longer hold it', async ({ page, qa, open }) => {
  const ali = await openAli(page, qa, open);
  ali.allow(/\/api\/share 503$/); // qa has no bot to prepare the message with
  ali.allow(/status of 503/);
  const p = await forum(ali);
  const thread = await openPost(p, 'Is the library open on Sunday');
  const post = thread.locator('article.post'), share = post.locator('footer').getByRole('button', { name: s('event.share'), exact: true });
  await expect(share).toBeVisible();
  const sent = p.waitForRequest((r) => r.method() === 'POST' && new URL(r.url()).pathname === '/api/share');
  await share.click();
  expect((await sent).postDataJSON()).toMatchObject({ kind: 'fp' });
  await post.getByRole('button', { name: s('common.more'), exact: true }).click();
  await expect(p.getByRole('menu').getByRole('menuitem', { name: s('event.share'), exact: true })).toHaveCount(0);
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

// ---- the writing window lives with the keyboard; who signs is one switch in sight (the owner, Dec 24) ----
// An iPhone's keyboard is stood in for (e2e/kb.ts): it comes with the focus, goes with it, and can be put away while
// the field keeps the focus (Android's Back).
const KB = 336;
/** how far over the screen's end the writing card's foot stands */
const over = (p: Page) => p.evaluate(() => Math.round(innerHeight - document.querySelector('.write .pen')!.getBoundingClientRect().bottom));

test('the writing window lives with the keyboard: the switch and the poll keep it, the keyboard put away takes the window, the words stay under their mask', async ({ page, open }) => {
  await iosKeyboard(page);
  const ali = await open('Ali', { platform: 'ios' });
  const p = await forum(ali);
  const plus = p.locator('[data-compose]'), bar = p.getByRole('navigation', { name: s('nav.label') });
  await plus.click();
  const w = field(p), box = w.getByRole('textbox', { name: s('fc.ph') }), mask = w.getByRole('switch', { name: s('forumb.face'), exact: true });
  await expect(box).toBeFocused();
  await expect.poll(() => kbUp(p)).toBe(true);
  await expect.poll(() => over(p), 'the card stands on the keyboard').toBe(KB + 8);
  await box.pressSequentially('Words under a mask');

  // a phone that moves the focus on a tool's press all the same: the field has it back by the tap's end, and the card
  // never left its place meanwhile
  const dipped = await p.evaluate(async () => {
    const sw = document.querySelector<HTMLElement>('.write [role=switch]')!, ta = document.querySelector<HTMLElement>('.write textarea')!;
    const foot = () => Math.round(document.querySelector('.write .pen')!.getBoundingClientRect().bottom);
    const was = foot();
    sw.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }));
    ta.blur();
    await new Promise((r) => setTimeout(r, 120));
    const mid = foot();
    sw.dispatchEvent(new PointerEvent('pointerup', { bubbles: true }));
    sw.click();
    return { moved: mid - was, back: document.activeElement === ta };
  });
  expect(dipped).toEqual({ moved: 0, back: true });
  await expect(mask).toHaveAttribute('aria-checked', 'true');
  await p.waitForTimeout(700); // past the keyboard's own time: nothing closed late
  await expect(w).toBeVisible();
  expect(await kbUp(p)).toBe(true);

  // a real tap on the switch, twice, and on the poll: the focus and the keyboard stay
  for (const on of ['false', 'true']) {
    await mask.click();
    await expect(mask).toHaveAttribute('aria-checked', on);
    await expect(box).toBeFocused();
  }
  const poll = w.getByRole('button', { name: s('forumb.poll'), exact: true });
  await poll.click();
  await expect(w.getByRole('textbox', { name: s('forumb.option').replace('{n}', '1') })).toBeVisible();
  await expect(box).toBeFocused();
  await poll.click();
  await expect(box).toBeFocused();
  expect(await kbUp(p)).toBe(true);
  await expect.poll(() => over(p)).toBe(KB + 8);
  await ali.look('writing on the keyboard');

  // the keyboard put away while the field keeps the focus (Android's Back): the window goes with it, the tab bar and
  // the plus are there, the words wait
  await kbAway(p);
  await expect(w).toHaveCount(0);
  await expect(bar).toBeInViewport({ ratio: 1 });
  await expect(plus).toBeVisible();
  await plus.click();
  await expect(box).toHaveValue('Words under a mask');
  await expect(mask).toHaveAttribute('aria-checked', 'true');
  await expect.poll(() => over(p)).toBe(KB + 8);

  // the keyboard's own check (the field loses the focus): the same
  await kbDone(p);
  await expect(w).toHaveCount(0);
  await expect(bar).toBeInViewport({ ratio: 1 });

  // the phone's choice turned back to my name under a post: words written under the mask stay under it, and go out so
  const thread = await openPost(p, HACK), choice = thread.getByRole('switch', { name: s('forumb.face'), exact: true });
  await expect(choice).toHaveAttribute('aria-checked', 'true');
  await choice.click();
  await expect(choice).toHaveAttribute('aria-checked', 'false');
  await ali.back.press();
  await expect(thread).toHaveCount(0);
  await plus.click();
  await expect(box).toHaveValue('Words under a mask');
  await expect(mask).toHaveAttribute('aria-checked', 'true');
  await box.pressSequentially(', sent after the window came and went');
  const sent = p.waitForRequest((r) => r.method() === 'POST' && new URL(r.url()).pathname === '/api/forum-posts');
  await w.getByRole('button', { name: s('fc.post'), exact: true }).click();
  expect((await sent).postDataJSON()).toMatchObject({ body: 'Words under a mask, sent after the window came and went', anon: true });
  await expect(w).toHaveCount(0);
  const mine = row(p, 'Words under a mask');
  await expect(mine.locator('.face .mask')).toBeVisible();
  await expect(mine.getByText('Ali N')).toHaveCount(0);
});

test('the photo picker takes the keyboard, not the window: the photo lands in it, and it waits in the draft with the words', async ({ page, open }) => {
  await iosKeyboard(page);
  const ali = await open('Ali', { platform: 'ios' });
  const p = await forum(ali);
  const plus = p.locator('[data-compose]');
  await plus.click();
  const w = field(p), box = w.getByRole('textbox', { name: s('fc.ph') }), off = w.getByRole('button', { name: s('fc.photoOff') });
  await box.pressSequentially('With a photo');
  await expect.poll(() => over(p)).toBe(KB + 8);
  const asked = p.waitForEvent('filechooser');
  await w.getByRole('button', { name: s('fc.addPhoto') }).click();
  const picker = await asked;
  await kbDone(p); // the picker has the screen: the field loses the focus and the keyboard goes
  await p.waitForTimeout(700);
  await expect(w, 'the window waits for the picker').toBeVisible();
  await picker.setFiles(await picture(p));
  await expect(off).toBeVisible();
  await expect(w.locator('.thumb.busy')).toHaveCount(0);
  // it waits at the screen's end, whole
  await expect.poll(() => over(p)).toBeLessThan(60);
  await expect(w.locator('.pen')).toBeInViewport({ ratio: 1 });
  await ali.look('writing after the picker');
  // the next tap in the words brings the keyboard, and the window lives with it again
  await box.click();
  await expect.poll(() => over(p)).toBe(KB + 8);
  await kbDone(p);
  await expect(w).toHaveCount(0);
  await plus.click();
  await expect(box).toHaveValue('With a photo');
  await expect(off).toBeVisible();
  // and goes out with the post
  const sent = p.waitForRequest((r) => r.method() === 'POST' && new URL(r.url()).pathname === '/api/forum-posts');
  await w.getByRole('button', { name: s('fc.post'), exact: true }).click();
  expect((await sent).postDataJSON().photos).toHaveLength(1);
});

test("a private answer is offered under a person's post, not under the team's question", async ({ page, qa, open }) => {
  await page.route(/\/api\/me(\?|$)/, async (r) => { const res = await r.fetch(); await r.fulfill({ response: res, json: { ...(await res.json()), forumPlus: true } }); });
  await page.route(/\/api\/forum-posts\/feed\/page/, async (r) => {
    const res = await r.fetch(), feed = await res.json();
    await r.fulfill({ response: res, json: { ...feed, posts: feed.posts.map((x: { body: string }) => (x.body.includes(HACK) ? { ...x, topic: 'team' } : x)) } });
  });
  const ali = await openAli(page, qa, open), p = await forum(ali);
  const secret = (t: Locator) => t.getByRole('button', { name: s('fplus.replyPrivate'), exact: true });
  const team = await openPost(p, HACK);
  await expect(team.getByRole('textbox')).toBeVisible();
  await expect(secret(team)).toHaveCount(0);
  await ali.back.press();
  await expect(team).toHaveCount(0);
  await expect(secret(await openPost(p, 'Is the library open on Sunday'))).toBeVisible();
});

test('under a post the switch is in the field, in sight: an answer sent with it on is anonymous, and the server keeps it so', async ({ page, qa, open }) => {
  const ali = await openAli(page, qa, open);
  const p = await forum(ali);
  const thread = await openPost(p, HACK), box = thread.getByRole('textbox'), mask = thread.getByRole('switch', { name: s('forumb.face'), exact: true });
  // one switch, with its word, whole on the screen before a single tap
  await expect(thread.getByRole('switch')).toHaveCount(1);
  await expect(mask).toContainText(s('forumb.anon'));
  await expect(mask).toBeInViewport({ ratio: 0.99 }); // WebKit counts a hair of a pixel out (0.9999)
  await expect(mask).toHaveAttribute('aria-checked', 'false');
  await expect(box).toHaveAttribute('placeholder', new RegExp(s('forumb.answerAs').replace('{name}', '.+')));
  // the face says who signs: never the mask over a name (WebKit draws a side that is only turned away)
  const mySide = thread.locator('.coin .side:not(.back)'), maskSide = thread.locator('.coin .back');
  await expect(mySide).toBeVisible();
  await expect(maskSide).toBeHidden();
  await box.click();
  await mask.click();
  await expect(box).toBeFocused(); // the keyboard stays
  await expect(mask).toHaveAttribute('aria-checked', 'true');
  await expect(box).toHaveAttribute('placeholder', s('forumb.answerAnon'));
  await expect(maskSide).toBeVisible();
  await expect(mySide).toBeHidden();
  await ali.look('answer under a mask');
  const text = 'Nobody should know I asked this';
  await box.fill(text);
  const sent = p.waitForRequest((r) => r.method() === 'POST' && /\/api\/forum-posts\/\d+\/thread$/.test(new URL(r.url()).pathname));
  await thread.getByRole('button', { name: s('forumb.send'), exact: true }).click();
  expect((await sent).postDataJSON()).toMatchObject({ body: text, anon: true });
  const mine = thread.locator('.row.mine', { hasText: text });
  await expect(mine.locator('.face .mask')).toBeVisible();
  await expect(mine.getByText('Ali N')).toHaveCount(0);
  await expect(thread.locator('.row.sending')).toHaveCount(0);
  await expect(mask, 'the next one is under the mask too, and says so').toHaveAttribute('aria-checked', 'true');
  // the server's own copy, read again
  await ali.back.press();
  await expect(thread).toHaveCount(0);
  const again = (await openPost(p, HACK)).locator('.row', { hasText: text });
  await expect(again.locator('.face .mask')).toBeVisible();
  await expect(again.getByText('Ali N')).toHaveCount(0);
});

test('under a masked post everyone starts masked, its author or not; a stranger who signs once is asked no more', async ({ page, qa, open }) => {
  const ali = await openAli(page, qa, open), p = await forum(ali);
  const thread = await openPost(p, 'Is the library open on Sunday'), mask = thread.getByRole('switch');
  await expect(mask).toBeChecked();
  await expect(thread.getByRole('textbox')).toHaveAttribute('placeholder', s('forumb.answerAnon'));
  await mask.click();
  await expect(mask).not.toBeChecked();
  await ali.back.press();
  await expect(thread).toHaveCount(0);
  const named = await openPost(p, HACK);
  await expect(named.getByRole('switch')).not.toBeChecked();
  await ali.back.press();
  await expect(named).toHaveCount(0);
  await openPost(p, 'Is the library open on Sunday');
  await expect(mask, 'my own face is remembered').not.toBeChecked();
  await expect(thread.getByRole('textbox')).not.toHaveAttribute('placeholder', s('forumb.answerAnon'));
  await ali.back.press();
  await expect(thread).toHaveCount(0);
  await openPost(p, HACK);
  await named.getByRole('switch').click(); // the mask chosen anywhere is back under the masked post too
  await ali.back.press();
  await expect(named).toHaveCount(0);
  await openPost(p, 'Is the library open on Sunday');
  await expect(mask).toBeChecked();
});

test('an answer sent masked never leaves the next one under my name, and my own face goes with the session', async ({ page, qa, open }) => {
  qa.sql('UPDATE fchan_posts SET anon = 1, sign = NULL, nick_a = 4, nick_n = 9 WHERE id = 3'); // a second stranger's masked post
  const ali = await openAli(page, qa, open), p = await forum(ali);
  const face = () => p.evaluate(() => localStorage.getItem('kbtu.fb.face'));
  const thread = await openPost(p, 'Is the library open on Sunday'), mask = thread.getByRole('switch'), box = thread.getByRole('textbox');
  await box.fill('I think it is open until six'); // under the mask, and put away
  await ali.back.press();
  await expect(thread).toHaveCount(0);
  await openPost(p, 'Lost a black umbrella');
  await mask.click();
  await expect(mask).not.toBeChecked();
  expect(await face()).toBe('1');
  await ali.back.press();
  await expect(thread).toHaveCount(0);
  await openPost(p, 'Is the library open on Sunday');
  await expect(mask, 'the words keep the mask they were typed under').toBeChecked();
  await thread.getByRole('button', { name: s('forumb.send'), exact: true }).click();
  await expect(box).toHaveValue('');
  await expect(mask, 'and so does the next answer').toBeChecked();
  expect(await face()).toBeNull();
  await mask.click();
  expect(await face()).toBe('1');
  expect(await p.evaluate(() => { dispatchEvent(new Event('kb:web-session-ended')); return localStorage.getItem('kbtu.fb.face'); })).toBeNull();
});

test('my own anonymous post: the switch starts on every time, off once signs one comment under my name, the phone\'s choice untouched', async ({ open }) => {
  const dana = await open('Dana');
  const p = await forum(dana);
  const face = () => p.evaluate(() => [localStorage.getItem('kbtu.fb.face'), localStorage.getItem('kbtu.fb.anon')]);
  const was = await face();
  const thread = await openPost(p, 'Is the library open on Sunday'), box = thread.getByRole('textbox'), mask = thread.getByRole('switch');
  const send = thread.getByRole('button', { name: s('forumb.send'), exact: true });
  const route = () => p.waitForRequest((r) => r.method() === 'POST' && /\/api\/forum-posts\/\d+\/(replies|thread)$/.test(new URL(r.url()).pathname));
  await expect(mask).toBeChecked();
  await expect(box).toHaveAttribute('placeholder', s('forumb.answerAnon'));
  // off: my name, to the comments' route, unmasked
  await mask.click();
  await expect(mask).not.toBeChecked();
  expect(await face(), 'the phone keeps its own choice').toEqual(was);
  await box.fill('Signed under my own post');
  // refused once: the words come back under the face they were sent with
  dana.allow(/\/api\/forum-posts|Failed to load resource/);
  let refuse = true;
  await p.route(/\/api\/forum-posts\/\d+\/thread$/, (r) => { if (r.request().method() !== 'POST' || !refuse) return r.continue(); refuse = false; return r.fulfill({ status: 500, json: { error: 'server' } }); });
  await send.click();
  await expect(box).toHaveValue('Signed under my own post');
  await expect(mask, 'a retry keeps the face it was written with').not.toBeChecked();
  let sent = route();
  await send.click();
  const req = await sent;
  expect(new URL(req.url()).pathname).toMatch(/\/thread$/);
  expect(req.postDataJSON().anon).toBe(false);
  await expect(mask, 'the next one starts masked again').toBeChecked();
  // off and put away unsent: on again when the post opens next
  await mask.click();
  await expect(mask).not.toBeChecked();
  await dana.back.press();
  await expect(thread).toHaveCount(0);
  await openPost(p, 'Is the library open on Sunday');
  await expect(mask, 'on again after it was turned off').toBeChecked();
  expect(await face()).toEqual(was);
  // on: the mask's own route, nothing of my name on it
  await box.fill('Thanks, found the hours');
  sent = route();
  await send.click();
  expect(new URL((await sent).url()).pathname, "the mask's own route").toMatch(/\/replies$/);
  await expect(thread.locator('.row.mine', { hasText: 'Thanks, found the hours' }).getByText('Dana', { exact: false })).toHaveCount(0);
});

// ---- motion: what comes after the screen comes in, what goes goes out; opacity and transform alone, the scroll's
// place kept. (What the moves look like: e2e/forum-motion.spec.ts.)
test('nothing under a post swaps in one frame: late answers fade in, mine rises into the end, the five fold away and a tap brings them back', async ({ page, qa, open }) => {
  // every script-driven move, by its element's classes; the five's way out made long enough to be met half-way
  await page.addInitScript(() => {
    const seen: { on: string; props: string[] }[] = [];
    (window as unknown as { __moves: typeof seen }).__moves = seen;
    const animate = Element.prototype.animate;
    Element.prototype.animate = function (frames: Keyframe[] | PropertyIndexedKeyframes | null, opts?: number | KeyframeAnimationOptions) {
      const on = String(this.getAttribute('class') ?? ''), list = Array.isArray(frames) ? frames : [frames ?? {}];
      seen.push({ on, props: [...new Set(list.flatMap((f) => Object.keys(f)))].filter((k) => !['offset', 'easing', 'composite'].includes(k)).sort() });
      if (/\bfive\b/.test(on) && typeof opts === 'object') opts = { ...opts, duration: Number(opts.duration) * 25 };
      return animate.call(this, frames, opts);
    };
  });
  let go = () => {};
  const held = new Promise<void>((free) => { go = free; });
  await page.route('**/forum-posts/*/thread*', async (route) => { await held; await route.continue(); }); // a slow network: the answers wait
  const ali = await openAli(page, qa, open);
  const p = await forum(ali);
  const moves = (cls: string) => p.evaluate((c) => (window as unknown as { __moves: { on: string; props: string[] }[] }).__moves
    .filter((m) => m.on.split(' ').includes(c) && m.props.includes('opacity')).map((m) => m.props.join('+')), cls); // (the keyboard's own ride is a bare transform)
  await row(p, HACK).getByRole('button', { name: `${s('fc.comments')}: 4`, exact: true }).click();
  const thread = p.getByRole('dialog', { name: s('fct.title'), exact: true }), sc = thread.locator('.sc');
  await expect(thread.locator('.row.sk').first()).toBeVisible();
  expect(await moves('rest')).toEqual([]);
  const place = await sc.evaluate((el) => el.scrollTop);
  go();
  await expect(thread.getByText('I can do the design, count me in')).toBeVisible();
  expect(await moves('rest'), 'the answers fade in').toEqual(['opacity+transform']);
  expect(await sc.evaluate((el) => el.scrollTop), 'the scroll stays where it was').toBe(place);

  // mine: in the talk in the tap's frame, rising into its place; the server's own copy of it then moves nothing
  await thread.getByRole('textbox').fill('Count me in too');
  await thread.getByRole('button', { name: s('forumb.send'), exact: true }).click();
  await expect(thread.locator('.row.mine', { hasText: 'Count me in too' })).toBeVisible();
  expect(await moves('sending')).toEqual(['opacity+transform']);
  await expect(thread.locator('.row.sending')).toHaveCount(0);
  expect(await moves('sending')).toEqual(['opacity+transform']);
  expect(await moves('rest'), 'answers read again come in no second time').toEqual(['opacity+transform']);

  // the five: they go on a move of their own, and the counter tapped meanwhile has them back whole
  // Sending keeps the field focused. Put the keyboard away first: while it is up the talk's first tap only hides it.
  await thread.getByRole('textbox').blur();
  await expect(thread).toHaveCSS('--kb', '0px');
  const heart = thread.locator('article.post').getByRole('button', { name: new RegExp(`^${s('fc.appHearts')}: `) }), five = thread.locator('.five');
  await heart.click();
  await expect(five).toBeVisible();
  await five.locator('button').first().click();
  await expect(heart).toHaveAttribute('aria-pressed', 'true'); // answered in the tap's frame, the five still on their way out
  await expect(five).toHaveCount(1);
  expect(await moves('five')).toEqual(['opacity+transform']);
  await heart.click();
  await expect.poll(() => five.evaluate((el) => !(el as HTMLElement).inert && el.getAnimations().length === 0)).toBe(true);
  await expect(five.locator('button')).toHaveCount(5);
});

for (const incoming of [false, true]) test(`returning to Forum keeps older pages and the reading position, new post: ${incoming}`, async ({ page, qa, open }) => {
  await readVisits(page);
  const first = Array.from({ length: 50 }, (_, i) => readPost(200 - i));
  const older = Array.from({ length: 50 }, (_, i) => readPost(150 - i));
  let refresh = false, reads = 0;
  await page.route('**/api/forum-posts/feed/page*', (route) => {
    if (new URL(route.request().url()).searchParams.has('cursor')) return route.fulfill({ json: { posts: older, cursor: null } });
    reads++;
    const current = refresh ? [{ ...first[0], body: 'Updated while away' }, ...first.slice(1)] : first;
    return route.fulfill({ json: { posts: refresh && incoming ? [readPost(201), ...current.slice(0, 49)] : current, cursor: 'older' } });
  });
  await openAli(page, qa, open);
  await page.bringToFront();
  const nav = page.getByRole('navigation', { name: s('nav.label') });
  await nav.getByRole('button', { name: s('tab.forum') }).click();
  await page.locator('[data-post="151"]').scrollIntoViewIfNeeded();
  await expect(page.locator('[data-post="101"]')).toBeAttached();
  const anchor = page.locator('[data-post="130"]');
  await anchor.scrollIntoViewIfNeeded();
  await expect(anchor).toBeInViewport();
  const before = (await anchor.boundingBox())!.y;
  await nav.getByRole('button', { name: s('tab.afisha') }).click();
  refresh = true;
  const was = reads;
  await nav.getByRole('button', { name: s('tab.forum') }).click();
  await expect.poll(() => reads).toBeGreaterThan(was);
  await expect(page.locator('[data-post="200"]')).toContainText('Updated while away');
  await expect(page.locator('[data-post="101"]')).toBeAttached();
  await expect(anchor).toBeInViewport();
  await expect.poll(async () => Math.abs((await anchor.boundingBox())!.y - before)).toBeLessThanOrEqual(1);
  if (incoming) {
    await expect(page.locator('.tab.on .pill button')).toBeVisible();
    await expect(page.locator('[data-post="201"]')).toHaveCount(0);
  }
});

test('loading 100 earlier comments keeps the previously visible comment in place', async ({ page, qa, open }) => {
  qa.sql(`DELETE FROM fchan_comments WHERE post_id = 1;
    WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 205)
    INSERT INTO fchan_comments (msg_id, post_id, user_id, at, body, name)
    SELECT 700 + i, 1, CASE i % 2 WHEN 0 THEN 1 ELSE 3 END,
      (SELECT MAX(created_at) FROM fchan_posts) + i, 'Earlier comment ' || i, 'Synthetic student' FROM n;
    UPDATE fchan_posts SET comments = 205 WHERE id = 1;`);
  const ali = await openAli(page, qa, open), p = await forum(ali), thread = await openPost(p, HACK);
  await page.bringToFront();
  await expect(thread).toHaveClass(/\bset\b/);
  await expect(thread.locator('[data-c]')).toHaveCount(100);
  const earlier = thread.getByRole('button', { name: s('fc.earlier'), exact: true });
  await earlier.scrollIntoViewIfNeeded();
  const anchor = thread.locator('[data-c]').first(), key = await anchor.getAttribute('data-c');
  const before = (await anchor.boundingBox())!.y;
  await earlier.click();
  await expect(thread.locator('[data-c]')).toHaveCount(200);
  const held = thread.locator(`[data-c="${key}"]`);
  await expect.poll(async () => Math.abs((await held.boundingBox())!.y - before)).toBeLessThanOrEqual(1);
});
