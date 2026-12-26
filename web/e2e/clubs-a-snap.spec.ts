// The Clubs tab made from scratch, version A (?clubs=a, src/versions/clubs-a): the hand of three with my clubs above
// it, the whole index, no clubs at all and the loading screen, at 375 px in both themes, and a short recording. For a
// person to look at (e2e/results/ux, CI's artifact `ux-*`: never compared, never committed).
import { mkdirSync } from 'node:fs';
import type { Page, TestInfo } from '@playwright/test';
import { test, expect, type Phone } from './fixtures';
import ru from '../src/lib/i18n/ru';

const OUT = 'e2e/results/ux';
const tr = (k: keyof typeof ru) => ru[k] as string;
// at the file's top: a recording option inside a describe is refused (it forces a new worker)
test.use({ video: { mode: 'on', size: { width: 375, height: 812 } } });

// qa.py's clubs have no words of their own: each gets a made-up line; `list`: what the tab gets instead (no clubs)
const WORDS = ['We build things on weekends and show them on Fridays. Beginners sit next to seniors.', 'Rehearsals twice a week, a big stage twice a year.',
  'Cases from real companies, solved in teams of four.', 'We play, we argue about rules, we bring snacks.', ''];
async function dress(page: Page, list?: () => unknown[]): Promise<void> {
  await page.route((u) => u.pathname === '/api/orgs', async (route) => {
    const r = await route.fetch();
    const orgs = ((await r.json()) as { description: string }[]).map((o, i) => ({ ...o, description: o.description || WORDS[i % WORDS.length] }));
    await route.fulfill({ response: r, json: list ? list() : orgs });
  });
}
const toClubs = (p: Phone) => p.page.getByRole('navigation', { name: tr('nav.label') }).getByRole('button', { name: tr('page.clubs'), exact: true }).click();
const pictures = (page: Page) => page.evaluate(() => Promise.all([...document.images].map((i) => Promise.race([i.decode().catch(() => {}), new Promise((r) => setTimeout(r, 3000))]))));
async function save(page: Page, info: TestInfo, name: string): Promise<void> {
  if (!process.env.PW_WS) return;
  mkdirSync(OUT, { recursive: true });
  await page.screenshot({ path: `${OUT}/clubs-a-${name}-${info.project.metadata.theme}.png`, animations: 'disabled' });
}

test('version A: my club and a hand of three', async ({ open, page }, info) => {
  await dress(page);
  const p = await open('Ali', { path: '/?clubs=a' });
  await toClubs(p);
  await expect(page.locator('.cla .card')).toHaveCount(3);
  await page.clock.fastForward(10_000); // the launch's greeting come and gone
  await expect(page.locator('.toast')).toHaveCount(0);
  await pictures(page);
  await p.look('clubs-a full');
  await save(page, info, 'full');
  // nothing stands twice: a club of mine is never dealt
  const names = await page.locator('.cla .own .nm, .cla .card .big').allTextContents();
  expect(new Set(names).size).toBe(names.length);
  // an interest lit: the hand is dealt again, clubs of that kind first
  await page.locator('.cla .word').first().click();
  await expect(page.locator('.cla .word').first()).toHaveAttribute('aria-pressed', 'true');
  // "not for me": the club leaves the hand and another takes its place
  const first = await page.locator('.cla .card .big').first().textContent();
  await page.locator('.cla .card .pass button').first().click();
  await expect(page.locator('.cla .card')).toHaveCount(3);
  await expect(page.locator('.cla .card .big', { hasText: first! })).toHaveCount(0);
  await page.locator('.cla').evaluate((el) => el.scrollBy(0, 560));
  await pictures(page);
  await save(page, info, 'full-2');
  // every club by name, on demand
  await page.locator('.cla .more button').first().click();
  await expect(page.locator('.cla .names .name').first()).toBeVisible();
  await page.locator('.cla .names').evaluate((el) => el.scrollIntoView({ block: 'start' }));
  await pictures(page);
  await save(page, info, 'index');
  // the switch is kept for the session: a reload without it in the address stays on version A
  await page.goto(page.url().replace('?clubs=a', ''));
  await toClubs(p);
  await expect(page.locator('.cla')).toBeVisible();
});

test('version A: no clubs', async ({ open, page }, info) => {
  await dress(page, () => []);
  const p = await open('Ali', { path: '/?clubs=a' });
  await toClubs(p);
  await expect(page.locator('.cla .quiet')).toBeVisible();
  await page.clock.fastForward(10_000);
  await expect(page.locator('.toast')).toHaveCount(0);
  await p.look('clubs-a empty');
  await save(page, info, 'empty');
});

test('version A: loading', async ({ open, page }, info) => {
  let go = () => {};
  const held = new Promise<void>((done) => { go = done; });
  await page.route((u) => u.pathname === '/api/orgs', async (route) => { await held; await route.continue().catch(() => {}); });
  const p = await open('Ali', { path: '/?clubs=a' });
  await toClubs(p);
  await expect(page.locator('.cla [aria-busy]')).toBeVisible();
  await save(page, info, 'loading');
  go();
  await expect(page.locator('.cla .card').first()).toBeVisible();
});

test.describe('version A, moving', () => {
  test.use({ reducedMotion: 'no-preference' });
  test('a short recording', async ({ open, page }, info) => {
    test.skip(!process.env.PW_WS, 'a recording for a person: only in the Linux image');
    await dress(page);
    const p = await open('Ali', { path: '/?clubs=a' });
    await toClubs(p);
    await expect(page.locator('.cla .card').first()).toBeVisible();
    await page.waitForTimeout(2000);
    await page.locator('.cla .word').nth(1).click(); // an interest lit: the hand changes
    await page.waitForTimeout(1500);
    await page.locator('.cla').evaluate((el) => el.scrollBy({ top: 300, behavior: 'smooth' }));
    await page.waitForTimeout(900);
    await page.locator('.cla .card .pass button').first().click(); // not for me: the next club steps in
    await page.waitForTimeout(1400);
    await page.locator('.cla').evaluate((el) => el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' }));
    await page.waitForTimeout(900);
    await page.locator('.cla .row button').last().click(); // three more
    await page.waitForTimeout(1600);
    await page.locator('.cla').evaluate((el) => el.scrollTo({ top: 0, behavior: 'smooth' }));
    await page.waitForTimeout(1000);
    await page.locator('.cla .card .open').first().click(); // a club opens
    await page.waitForTimeout(2500);
    const video = page.video();
    await page.close();
    mkdirSync(OUT, { recursive: true });
    await video?.saveAs(`${OUT}/clubs-a-${info.project.metadata.theme}.webm`);
  });
});
