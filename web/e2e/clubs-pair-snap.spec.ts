// The Clubs tab's versions side by side: today's, A (?clubs=a) and B (?clubs=b), each where this branch has it. The same
// file on both branches, so all three stand on the same people, clubs and words: with my clubs, with none of mine, an
// open search, loading, at 375 px in both themes, and a short recording of each being used. For a person to look at
// (e2e/results/ux, CI's artifact `ux-*`: never compared, never committed).
import { existsSync, mkdirSync } from 'node:fs';
import type { Locator, Page, TestInfo } from '@playwright/test';
import { test, expect, settled, type Phone, type Qa } from './fixtures';
import ru from '../src/lib/i18n/ru';

const OUT = 'e2e/results/ux';
const tr = (k: keyof typeof ru) => ru[k] as string;
const VERSIONS = [
  { v: 'today', path: '/' },
  { v: 'a', path: '/?clubs=a' },
  { v: 'b', path: '/?clubs=b' },
].filter(({ v }) => v === 'today' || existsSync(`src/versions/clubs-${v}`));

// at the file's top: a recording option inside a describe is refused (it forces a new worker)
test.use({ deviceScaleFactor: 2, video: { mode: 'on', size: { width: 375, height: 812 } } });

// what each club says of itself (qa.py's clubs have no words of their own)
const WORDS: Record<string, string> = {
  cybersportkbtu: 'CS2, Dota and Valorant teams, a cup every month. Beginners train on Sundays.',
  enactuskbtu: 'Projects that earn money and help people, from the idea to the national final.',
  tumarorchestrakbtu: 'Folk and modern music, rehearsals twice a week, a big stage twice a year.',
  caseclubkbtu: 'Cases from real companies, solved in teams of four.',
  diceanddestinykbtu: 'Board and role-playing games. We explain the rules, bring a friend.',
  shadekbtu: 'We dance, film it and show it at every big evening.',
  web: 'We write smart contracts and take them to hackathons.',
  literatureclub: 'One book a month and a loud argument about it.',
  qoloner: 'Volunteers: shelters, clean-ups, help at the big events.',
  knlknolimits: 'Street workout and calisthenics, any level.',
  kbtucinema: 'We shoot short films and watch long ones.',
};
/** Ali with two clubs of his own (one with an evening ahead) and one he follows, or with none; the clubs are the same. */
function seed(qa: Qa, info: TestInfo, mine: boolean): void {
  const now = info.project.metadata.now as number, start = now + 2 * 86400 + 8 * 3600; // Friday, 18:00
  const id = (slug: string) => `(SELECT id FROM orgs WHERE slug = '${slug}')`;
  qa.sql([
    ...Object.entries(WORDS).map(([slug, words]) => `UPDATE orgs SET description = '${words}' WHERE slug = '${slug}';`),
    `INSERT INTO events (org_id, status, title, place, starts_at, ends_at, emoji, color, tint, seats, created_by, created_at, updated_at, published_at)
      VALUES (${id('tumarorchestrakbtu')}, 'published', 'Autumn concert', 'Atrium', ${start}, ${start + 7200}, 'microphone_3d', '#2B4C9A', '#1E3770', 80, 1, ${now - 86400}, ${now - 86400}, ${now - 86400});`,
    ...(mine ? ['tumarorchestrakbtu', 'literatureclub'].map((s) => `INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (${id(s)}, 2, 'member', ${now - 30 * 86400});`)
      : ['DELETE FROM subscriptions WHERE user_id = 2;']),
  ].join('\n'));
}

const toClubs = (p: Phone) => p.page.getByRole('navigation', { name: tr('nav.label') }).getByRole('button', { name: tr('page.clubs'), exact: true }).click();
const tab = (page: Page): Locator => page.locator('.tab.on');
/** the scrolling page of whichever version is on (the one its search field is in) */
const sheet = (page: Page): Locator => tab(page).locator('.scroll').filter({ has: page.getByPlaceholder(tr('clubs.search')) }).last();
const field = (page: Page): Locator => sheet(page).getByPlaceholder(tr('clubs.search'));
const scroll = (page: Page, top: number, behavior: 'smooth' | 'instant' = 'smooth') => sheet(page).evaluate((el, o) => el.scrollTo(o), { top, behavior });
const ready = (page: Page) => expect(tab(page).getByText('KBTU Cybersport').first()).toBeVisible();

async function save(page: Page, info: TestInfo, name: string): Promise<void> {
  await page.evaluate(() => Promise.all([...document.images].map((i) => Promise.race([i.decode().catch(() => {}), new Promise((r) => setTimeout(r, 3000))]))));
  await page.waitForTimeout(500); // the lanyards near the view mount as they come
  if (!process.env.PW_WS) return;
  mkdirSync(OUT, { recursive: true });
  await page.screenshot({ path: `${OUT}/${name}-${info.project.metadata.theme}.png`, animations: 'disabled', caret: 'hide' });
}

for (const { v, path } of VERSIONS) {
  test(`Clubs ${v}: with my clubs, then an open search`, async ({ open, page, qa }, info) => {
    seed(qa, info, true);
    const p = await settled(await open('Ali', { path }));
    await toClubs(p);
    await ready(page);
    await save(page, info, `${v}-mine`);
    await scroll(page, 0, 'instant'); // today's field is pulled down from above the page
    await field(page).fill('club');
    await expect(tab(page).getByText('Case Club KBTU').first()).toBeVisible();
    await save(page, info, `${v}-search`);
  });

  test(`Clubs ${v}: none of mine`, async ({ open, page, qa }, info) => {
    seed(qa, info, false);
    const p = await settled(await open('Ali', { path }));
    await toClubs(p);
    await ready(page);
    await save(page, info, `${v}-none`);
  });

  test(`Clubs ${v}: loading`, async ({ open, page, qa }, info) => {
    seed(qa, info, true);
    let go = () => {};
    const held = new Promise<void>((done) => { go = done; });
    await page.route((u) => ['/api/orgs', '/api/events'].includes(u.pathname), async (route) => { await held; await route.continue().catch(() => {}); });
    const p = await open('Ali', { path });
    await toClubs(p);
    await expect(tab(page).locator('.scroll').first()).toBeVisible();
    await expect(page.getByText('Algorithms and D').filter({ visible: true }).first()).toBeVisible(); // the capsule back at the lesson, as on the other pictures
    await save(page, info, `${v}-loading`);
    go();
    await ready(page);
  });

  test.describe('moving', () => {
    test.use({ reducedMotion: 'no-preference' });
    test(`Clubs ${v}: a short recording`, async ({ open, page, qa }, info) => {
      test.skip(!process.env.PW_WS, 'a recording for a person: only in the Linux image');
      seed(qa, info, true);
      const p = await settled(await open('Ali', { path }));
      await toClubs(p);
      await ready(page);
      await page.waitForTimeout(2000);
      await scroll(page, 520); // down the page and back
      await page.waitForTimeout(1500);
      await scroll(page, v === 'today' ? 56 : 0); // today's page rests just past its hidden field
      await page.waitForTimeout(1200);
      // each version's own way to narrow the clubs
      if (v === 'today') {
        await tab(page).locator('.calls').evaluate((el) => el.scrollBy({ left: 330, behavior: 'smooth' }));
        await page.waitForTimeout(1500);
      } else if (v === 'a') {
        await tab(page).getByRole('button', { name: tr('clubs.cat.art'), exact: true }).click();
        await page.waitForTimeout(1500);
        await tab(page).getByRole('button', { name: tr('cla.more' as keyof typeof ru), exact: true }).click();
        await page.waitForTimeout(1500);
      } else {
        await tab(page).getByRole('button', { name: tr('clubs.recruitingNow') }).click();
        await page.waitForTimeout(1500);
        await tab(page).getByRole('button', { name: tr('clubs.allClubs') }).click();
        await page.waitForTimeout(800);
      }
      // the search, then a club opened from it
      await scroll(page, 0);
      await page.waitForTimeout(700);
      await field(page).pressSequentially('club', { delay: 150 });
      await page.waitForTimeout(1500);
      await tab(page).getByRole('button', { name: /Case Club KBTU/ }).first().click();
      await page.waitForTimeout(2500);
      const video = page.video();
      await page.close();
      mkdirSync(OUT, { recursive: true });
      await video?.saveAs(`${OUT}/${v}-${info.project.metadata.theme}.webm`);
    });
  });
}
