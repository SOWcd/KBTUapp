// Important news (server newsfeed.IMPORTANT, qa.py --important-news): the author's form with the last day, the post in
// News, and the bot's link opening it. Pictures for a person to look at (e2e/results/ux, CI's artifact `ux-*`).
import { mkdirSync } from 'node:fs';
import type { Page } from '@playwright/test';
import { test, expect } from './fixtures';
import ru from '../src/lib/i18n/ru';
import staff from '../src/lib/i18n/staff.ru';

const OUT = 'e2e/results/ux/important-news';
const tr = (k: keyof typeof ru) => ru[k] as string;
const sw = (k: keyof typeof staff) => staff[k] as string;
const line = tr('news.lastDay').replace('{day}', '10 \u0434\u0435\u043a\u0430\u0431\u0440\u044f');

test.use({ qaArgs: ['--important-news'] });

async function shot(page: Page, name: string, theme: string) {
  await page.clock.fastForward(3000);
  await page.waitForTimeout(400);
  if (process.env.PW_WS) { mkdirSync(OUT, { recursive: true }); await page.screenshot({ path: `${OUT}/${name}-${theme}.png`, animations: 'disabled' }); }
}

const AT = 1795575600, UNTIL = 1796929199; // Nov 25, 08:00 and the end of Dec 10, Almaty
const POST = `INSERT INTO posts (id, org_id, author_id, title, body, tag, created_at, important_until, important_at)
  VALUES (901, 1, 1, 'Academic mobility: applications are open', 'The spring semester at a partner university. You need a transcript and a letter in English.', 'important', ${AT}, ${UNTIL}, ${AT});`;

test('a Head\'s form asks for the last day', async ({ open, page, qa }, info) => {
  qa.sql("UPDATE org_members SET role = 'head', role_id = (SELECT id FROM org_roles WHERE org_id = 1 AND level = 'head') WHERE org_id = 1 AND user_id = 1;");
  const p = await open('Dana', { path: '/?startapp=st_1' });
  await page.getByRole('button', { name: sw('studio.write'), exact: true }).click();
  await page.getByRole('menuitem', { name: sw('studio.postShort'), exact: true }).click();
  const form = page.getByRole('dialog', { name: sw('post.new'), exact: true });
  await form.getByLabel(sw('post.title')).fill('Academic mobility: applications are open');
  await form.getByRole('button', { name: tr('tag.important'), exact: true }).click();
  const publish = form.getByRole('button', { name: sw('post.publish'), exact: true });
  await publish.click();
  await expect(form.getByText(sw('post.needDay'))).toBeVisible(); // no day: said, nothing sent
  await form.getByLabel(sw('post.lastDay')).fill('2026-12-10');
  await expect(form.getByText(sw('post.needDay'))).toHaveCount(0);
  await form.getByText(sw('post.importantFollow')).evaluate((el) => el.scrollIntoView({ block: 'center' }));
  await shot(page, '1-form', info.project.metadata.theme);
  await p.look('important news form');
  await publish.click();
  await expect(form).toHaveCount(0);
  const posts = await p.api<{ tag: string; importantUntil: number }[]>('/api/posts?scope=org:1');
  expect(posts.filter((x) => x.tag === 'important').map((x) => x.importantUntil)).toEqual([UNTIL]);
});

test('the bot\'s link opens the post and marks it read', async ({ open, page, qa }, info) => {
  qa.sql(POST);
  const p = await open('Ali', { path: '/?startapp=np_1_901' });
  const story = page.getByRole('dialog', { name: 'Open Mic Club', exact: true });
  await expect(story.getByText(line)).toBeVisible();
  await shot(page, '2-opened', info.project.metadata.theme);
  await expect.poll(async () => (await p.api<{ id: number; read: boolean }[]>('/api/posts?scope=org:1')).find((x) => x.id === 901)?.read).toBe(true);
});

test('a long post unfolded in News is read, its last day or not', async ({ open, page, qa }) => {
  qa.sql(`INSERT INTO posts (id, org_id, author_id, title, body, tag, created_at)
    VALUES (902, 1, 1, 'A long story', '${'A long line of words. '.repeat(20)}', 'news', ${AT});`); // may become important after this list loads
  const p = await open('Ali', { path: '/?startapp=news' });
  await page.getByRole('article').filter({ hasText: 'A long story' }).getByRole('button', { name: tr('news.more'), exact: true }).click();
  await expect.poll(async () => (await p.api<{ id: number; read: boolean }[]>('/api/posts?scope=org:1')).find((x) => x.id === 902)?.read).toBe(true);
});

test('News says the last day', async ({ open, page, qa }, info) => {
  qa.sql(POST);
  const p = await open('Ali', { path: '/?startapp=news' });
  const news = page.getByRole('dialog', { name: tr('page.news'), exact: true });
  await expect(news.getByText(line)).toBeVisible();
  await shot(page, '3-news', info.project.metadata.theme);
  await p.look('important news post');
});
