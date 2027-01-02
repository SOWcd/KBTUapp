// Forum state regressions: real screens, synthetic catalogue and controlled network replies. CI only.
import { writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { test, expect } from './fixtures';
import type { ChannelFeedPost } from '../src/lib/api';
import ru from '../src/lib/i18n/ru';
import words from '../src/lib/i18n/forumb.ru';

const all = { ...ru, ...words };
const s = (k: keyof typeof all) => all[k] as string;
const SUBJECT = 'c0ffee0001', NAME = 'Synthetic Calculus';
const catalogue = { subjects: [{ id: SUBJECT, codes: ['TEST101'], names: { ru: NAME, kk: NAME, en: NAME }, alt: [], credits: 5, school: null }] };

for (const status of ['live', 'held'] as const) test(`a ${status} review refreshes its open card and retains its subject and anonymity`, async ({ page, qa, open }) => {
  writeFileSync(join(dirname(qa.db), 'subjects.json'), JSON.stringify(catalogue));
  await page.route('**/api/live*', (r) => r.fulfill({ json: { seq: 1, posts: [], gone: [], topics: {} } }));
  const phone = await open('Ali', { path: '/?startapp=rv' });
  const reviews = page.getByRole('dialog', { name: s('cap.reviews'), exact: true });
  await reviews.getByRole('searchbox').fill(NAME);
  await reviews.getByRole('button', { name: new RegExp(NAME) }).click();
  const card = page.getByRole('dialog', { name: NAME, exact: true });
  await expect(card.getByText(s('rv.none'))).toBeVisible();
  const joined = page.waitForResponse((r) => r.url().endsWith(`/api/subjects/${SUBJECT}/me`) && r.request().method() === 'PUT');
  await card.getByRole('switch', { name: s('sj.listMe') }).locator('xpath=..').click();
  await joined;
  const note = card.getByRole('textbox', { name: s('sj.note') });
  await note.fill('My unsaved study-partner note');
  let release!: () => void, sent: { body: string; anon: boolean; topic: string } | undefined;
  const gate = new Promise<void>((done) => { release = done; });
  let lists = 0;
  page.on('request', (r) => { if (new URL(r.url()).pathname === '/api/subjects') lists++; });
  await page.route('**/api/forum-posts', async (route) => {
    if (route.request().method() !== 'POST') return route.fallback();
    sent = route.request().postDataJSON();
    const response = await route.fetch(), post = await response.json() as { id: number };
    qa.sql(`UPDATE fchan_posts SET status = '${status}', tg_msg = ${status === 'live' ? '9901' : 'NULL'} WHERE id = ${post.id};`);
    await gate;
    await route.fulfill({ response, json: { ...post, status } });
  });
  await card.getByRole('button', { name: s('rv.write'), exact: true }).click();
  const write = page.getByRole('dialog', { name: s('fc.new'), exact: true });
  const body = 'Practice the sample problems before every class, they explain the final exam well.';
  await write.getByRole('textbox', { name: s('fc.ph'), exact: true }).fill(body);
  const before = lists;
  await write.getByRole('button', { name: s('fc.post'), exact: true }).click();
  const stand = page.locator('[data-post^="-"]');
  await expect(stand.locator('.subj')).toHaveText(NAME);
  await expect(stand).toContainText(body);
  await expect.poll(() => sent).toMatchObject({ body, anon: true, topic: `sj:${SUBJECT}` });
  release();
  await expect(write).toHaveCount(0);
  await expect(card.locator('.rt')).toHaveText(body);
  await expect(note).toHaveValue('My unsaved study-partner note');
  await expect.poll(() => lists).toBeGreaterThan(before);
  if (status === 'held') await expect(card.locator('.rm')).toContainText(s('fc.human'));
  await phone.back.press();
  await page.getByRole('alertdialog').getByRole('button', { name: s('ed.leaveGo'), exact: true }).click(); // the unsaved note asks first
  const subjectRow = reviews.getByRole('button', { name: new RegExp(NAME) }).first();
  if (status === 'live') await expect(subjectRow).toContainText(ru['rv.n'].one.replace('{n}', '1'));
  await phone.back.press();
  const landed = page.locator('[data-post] article', { hasText: body });
  await expect(landed.locator('.subj')).toHaveText(NAME);
  if (status === 'live') await expect(landed.locator('.open')).toHaveAttribute('aria-label', new RegExp(NAME));
  await expect(landed.locator('.body')).not.toContainText(NAME);
  const saved = await phone.api<{ posts: ChannelFeedPost[] }>('/api/forum-posts/feed/page?order=new');
  expect(saved.posts.find((p) => p.body.includes(body))).toMatchObject({ anon: true, person: null, topic: `sj:${SUBJECT}` });
});

test('review search clears previous results during debounce and after failure, ignoring late replies', async ({ page, qa, open }) => {
  writeFileSync(join(dirname(qa.db), 'subjects.json'), JSON.stringify(catalogue));
  const phone = await open('Ali', { path: '/?startapp=rv' });
  phone.allow(/\/api\/subjects\/reviews|503/);
  const reviews = page.getByRole('dialog', { name: s('cap.reviews'), exact: true });
  const search = reviews.getByRole('searchbox');
  const result = { id: 900, body: `\u{1f4da} ${NAME}\n\nPrevious review search match`, topic: `sj:${SUBJECT}` };
  let release!: () => void, waiting = false, failed = 0;
  const gate = new Promise<void>((done) => { release = done; });
  await page.route('**/api/subjects/reviews?*', async (route) => {
    const q = new URL(route.request().url()).searchParams.get('q');
    if (q === 'late') { waiting = true; await gate; }
    if (q === 'failure') { failed++; return route.fulfill({ status: 503, json: { error: 'unavailable' } }); }
    return route.fulfill({ json: [result] });
  });
  const match = reviews.getByText('Previous review search match', { exact: true });
  await search.fill('first');
  await expect(match).toBeVisible();
  await search.fill('late');
  await expect(match).toHaveCount(0);
  await expect.poll(() => waiting).toBe(true);
  await search.fill('failure');
  release();
  await expect.poll(() => failed).toBe(1);
  await expect(match).toHaveCount(0);
  await search.fill('first');
  await expect(match).toBeVisible();
  await search.fill('failure');
  await expect(match).toHaveCount(0);
  await expect.poll(() => failed).toBe(2);
  await expect(match).toHaveCount(0);
});

test('offering help adds an outgoing waiting row without reopening Find people', async ({ page, open }) => {
  const author = { person: { id: 1, name: 'Synthetic helper', photo: null }, name: 'Synthetic helper', course: null, skills: [] };
  let offered = false, reads = 0;
  await page.route('**/api/forum/me', (r) => r.fulfill({ json: { skills: [], open: false, pings: false } }));
  await page.route('**/api/forum/asks', (r) => r.fulfill({ json: [{ id: 901, kind: 'help', title: 'Synthetic request', body: 'Help test the project', skills: [],
    createdAt: 1, expiresAt: 2000000000, mine: false, author, matches: 0 }] }));
  await page.route('**/api/forum/contacts', (r) => {
    if (r.request().method() === 'POST') { offered = true; return r.fulfill({ json: { status: 'pending' } }); }
    reads++;
    return r.fulfill({ json: offered ? [{ ...author, id: 902, token: null, status: 'pending', incoming: false, ask: 'Synthetic request' }] : [] });
  });
  await open('Bota', { path: '/?startapp=fa_901' });
  const forum = page.getByRole('dialog', { name: s('fo.title'), exact: true });
  await expect.poll(() => reads).toBeGreaterThan(0);
  await expect(forum.getByText(s('fo.waiting'), { exact: true })).toHaveCount(0);
  const before = reads;
  await forum.getByRole('button', { name: s('fo.help'), exact: true }).click();
  await expect(forum.getByText(s('fo.waiting'), { exact: true })).toBeVisible();
  expect(reads).toBeGreaterThan(before);
  await expect(forum.getByRole('button', { name: s('fo.write'), exact: true })).toHaveCount(0);
});

test.describe('saved SMP builds', () => {
  test.use({ qaArgs: ['--forum-mc'] });
  for (const outcome of ['held', 'declined', 'failed'] as const) test(`a ${outcome} edit restores the saved build`, async ({ page, open }) => {
    const phone = await open('Ali', { path: '/?startapp=fp' });
    phone.allow(/\/api\/forum-posts\/11\/edit|503/);
    await page.getByRole('button', { name: new RegExp(s('forumb.mc.row')) }).click();
    const smp = page.getByRole('dialog', { name: 'KBTU SMP', exact: true });
    const post = smp.locator('[data-post="11"]');
    await expect(post).toContainText('Finished the library');
    let release!: () => void;
    const gate = new Promise<void>((done) => { release = done; });
    await page.route('**/api/forum-posts/11/edit', async (route) => {
      await gate;
      await route.fulfill(outcome === 'failed' ? { status: 503, json: { error: 'unavailable' } } : { json: { id: 1, post: 11, state: outcome } });
    });
    await post.getByRole('button', { name: s('common.more'), exact: true }).click();
    await page.getByRole('menuitem', { name: s('fc.editPost'), exact: true }).click();
    const edit = page.getByRole('dialog', { name: s('fc.editTitle'), exact: true });
    await edit.getByRole('textbox', { name: s('fc.editTitle') }).fill('The library now has an extra floor for all the books.');
    await edit.getByRole('button', { name: s('fc.post'), exact: true }).click();
    await expect(post).toContainText('extra floor');
    release();
    await expect(post).toContainText('Finished the library');
    await expect(post).not.toContainText('extra floor');
    if (outcome === 'held') await expect(post).toContainText(s('fc.editHeld'));
    if (outcome === 'failed') await expect(page.getByRole('dialog', { name: s('fc.editTitle'), exact: true }).getByRole('textbox', { name: s('fc.editTitle') }).last()).toHaveValue(/extra floor/);
  });
});
