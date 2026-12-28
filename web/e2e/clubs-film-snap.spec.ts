// TEMPORARY (removed before the merge): the Clubs tab as it is on main and as this branch makes it, on the same people:
// pictures and one film each, for a person to look at.
import { mkdirSync, copyFileSync } from 'node:fs';
import type { TestInfo } from '@playwright/test';
import { test, expect, settled, type Phone, type Qa } from './fixtures';
import { held } from './film';
import ru from '../src/lib/i18n/ru';

const on = !!process.env.CLUBS_FILM, OUT = 'e2e/results/clubs';
const tr = (k: keyof typeof ru) => ru[k] as string;
test.use({ deviceScaleFactor: 2 });
type Who = 'president' | 'member' | 'none';
function seed(qa: Qa, info: TestInfo, who: Who): void {
  const now = info.project.metadata.now as number, start = now + 2 * 86400 + 8 * 3600, id = (s: string) => `(SELECT id FROM orgs WHERE slug = '${s}')`;
  const mine = who === 'none' ? [] : [['tumarorchestrakbtu', 'member'], ['literatureclub', 'member'], ...(who === 'president' ? [['cybersportkbtu', 'president']] : [])];
  qa.sql([
    `UPDATE orgs SET description = 'Projects that earn money and help people, from the idea to the national final.' WHERE slug = 'enactuskbtu';`,
    `UPDATE orgs SET description = 'Cases from real companies, solved in teams of four.' WHERE slug = 'caseclubkbtu';`,
    `UPDATE orgs SET description = 'We dance, film it and show it at every big evening.' WHERE slug = 'shadekbtu';`,
    `UPDATE orgs SET description = 'CS2, Dota and Valorant teams, a cup every month. Beginners train on Sundays.' WHERE slug = 'cybersportkbtu';`,
    `INSERT INTO events (org_id, status, title, place, starts_at, ends_at, emoji, color, tint, seats, created_by, created_at, updated_at, published_at)
      VALUES (${id('tumarorchestrakbtu')}, 'published', 'Autumn concert', 'Atrium', ${start}, ${start + 7200}, 'microphone_3d', '#2B4C9A', '#1E3770', 80, 1, ${now - 86400}, ${now - 86400}, ${now - 86400});`,
    ...mine.map(([s, role]) => `INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (${id(s)}, 2, '${role}', ${now - 30 * 86400});`),
    ...(who === 'president' ? [`INSERT INTO join_requests (org_id, user_id, created_at) SELECT ${id('cybersportkbtu')}, user_id, ${now - 3600} FROM students WHERE user_id NOT IN (SELECT user_id FROM org_members WHERE org_id = ${id('cybersportkbtu')}) LIMIT 3;`] : []),
    ...(who === 'none' ? ['DELETE FROM subscriptions WHERE user_id = 2;'] : []),
  ].join('\n'));
}
const go = (p: Phone) => p.page.getByRole('navigation', { name: tr('nav.label') }).getByRole('button', { name: tr('page.clubs'), exact: true }).click();
async function save(p: Phone, name: string): Promise<void> {
  await p.page.clock.fastForward(5000);
  await p.page.evaluate(() => Promise.all([...document.images].map((i) => Promise.race([i.decode().catch(() => {}), new Promise((r) => setTimeout(r, 3000))]))));
  await p.page.waitForTimeout(600);
  mkdirSync(OUT, { recursive: true });
  await p.page.screenshot({ path: `${OUT}/${name}.png`, animations: 'disabled', caret: 'hide' });
}
for (const who of ['president', 'member', 'none'] as const) for (const w of [375, 320]) test(`Clubs pictures: ${who} ${w}`, async ({ open, page, qa }, info) => {
  const theme = info.project.metadata.theme as string;
  test.skip(!on || (w === 320 && theme === 'light'), 'for a person');
  if (w === 320) await page.setViewportSize({ width: 320, height: 568 });
  seed(qa, info, who);
  const p = await settled(await open('Ali'));
  await go(p);
  await save(p, `${who}-${w}-${theme}`);
  if (who !== 'president') return;
  const page1 = page.locator('.tab.on .scroll').first();
  await page1.evaluate((el) => el.scrollTo(0, el.clientHeight * 0.8));
  await save(p, `${who}-down-${w}-${theme}`);
  await page1.evaluate((el) => el.scrollTo(0, 1e6));
  await save(p, `${who}-end-${w}-${theme}`);
  await page1.evaluate((el) => el.scrollTo(0, 0));
  await page.locator('.tab.on').getByPlaceholder(tr('clubs.search')).fill('club');
  await save(p, `search-${w}-${theme}`);
});
test.describe('film', () => {
  test.use({ reducedMotion: 'no-preference' });
  test('Clubs film', async ({ open, page, qa }, info) => {
    test.skip(!on || info.project.name !== 'snap-dark', 'for a person');
    test.setTimeout(400_000);
    seed(qa, info, 'president');
    const p = await settled(await open('Ali'));
    await go(p);
    await page.waitForTimeout(2500);
    const tab = page.locator('.tab.on'), fresh = !!(await tab.locator('.shelf .badge').count());
    mkdirSync(`${OUT}/film`, { recursive: true });
    let n = 0;
    const file = (i: number) => `${OUT}/film/${String(i).padStart(4, '0')}.png`;
    const shot = () => page.screenshot({ path: file(n++), caret: 'hide' });
    const still = (k: number) => { for (let i = 0; i < k; i++, n++) copyFileSync(file(n - 1), file(n)); };
    const step = await held(page);
    const slide = async (sel: string, side: 'scrollLeft' | 'scrollTop', to: number, frames = 16) => {
      const box = tab.locator(sel).first(), from = await box.evaluate((el, s) => { (el as HTMLElement).style.scrollSnapType = 'none'; return el[s]; }, side);
      for (let i = 1; i <= frames; i++) { const u = 1 - (1 - i / frames) ** 3; await box.evaluate((el, [s, v]) => { el[s as 'scrollLeft'] = v as number; }, [side, from + (to - from) * u] as const); await step(40); await shot(); }
    };
    const play = async (frames: number) => { for (let i = 0; i < frames; i++) { await shot(); await step(40); } };
    await shot(); still(35);
    if (fresh) { await slide('.shelf', 'scrollLeft', 270); still(18); await slide('.shelf', 'scrollLeft', 0); still(10); }
    else { await slide('.scroll', 'scrollTop', 330); still(18); }
    await tab.getByRole('button', { name: /^(KBTU Cybersport, |KBTU Cybersport|Cyber)/ }).first().click(); // my badge; today: my clubs' first mark
    await play(20); await step(1500); await shot(); still(25);
    await expect(page.getByRole('region', { name: 'KBTU Cybersport' })).toBeVisible();
    await p.back.press();
    await play(18); await step(600); await shot(); still(25);
    if (fresh) { await slide('.scroll', 'scrollTop', 420, 20); still(25); }
  });
});
