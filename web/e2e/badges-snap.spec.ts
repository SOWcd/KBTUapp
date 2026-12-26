// Seven medals' pictures drawn anew, two ways the owner picks from (?badges=a|b, src/ui/MedallionLooks), beside
// today's: small in a row on my profile's shelf (375 and 320 px) and each one big on its own screen. Pictures for a
// person to look at (e2e/results/badges; the snapshots workflow's artifact `badges`): never compared, never committed.
// Goes with the way not picked.
import { test, expect, settled } from './fixtures';
import ru from '../src/lib/i18n/ru';

test.use({ deviceScaleFactor: 2 });

// a level each, one of every metal; the Forum's medal (its own PR is not in yet) is the Streak's row under its code, and
// in the new ways the First 500 coin is a drawn medal too
const LEVEL: Record<string, number> = { creator_found: 1, streak: 2, regular: 3, coder: 1, first_in: 1, forum: 2, first50: 1, first500: 1 };
type Ach = { code: string; emoji: string; level: number; at?: number | null; levels: { reached?: boolean }[] };

for (const v of ['now', 'a', 'b']) test(`the medals, ${v}`, async ({ open }, info) => {
  test.setTimeout(120_000);
  const p = await open('Ali', v === 'now' ? {} : { path: `/?badges=${v}` });
  const { page } = p;
  const coin = v === 'now' ? 'first50' : 'first500';
  let shelf = ['creator_found', 'streak', 'regular', 'coder', 'first_in', coin];
  await page.route(/\/api\/users\/\d+$/, async (route) => {
    const r = await route.fetch(), card = await r.json();
    for (const a of (card?.awards?.achievements ?? []) as Ach[]) {
      if (a.code === 'first50' && v !== 'now') { a.code = 'first500'; a.emoji = 'star_3d'; }
      if (!(a.code in LEVEL)) continue;
      a.level = Math.min(LEVEL[a.code], a.levels.length);
      a.at ??= 1766000000;
      a.levels.forEach((l, i) => (l.reached = i < a.level));
    }
    const all = (card?.awards?.achievements ?? []) as Ach[], streak = all.find((a) => a.code === 'streak');
    if (streak && !all.some((a) => a.code === 'forum')) all.push({ ...streak, code: 'forum' });
    if (card?.awards) card.shelf = shelf;
    await route.fulfill({ response: r, json: card });
  });
  const shot = (name: string, o: Parameters<typeof page.screenshot>[0] = {}) =>
    page.screenshot({ path: `e2e/results/badges/${v}-${name}-${info.project.name}.png`, ...o });
  const row = page.locator('.shelf'), medals = row.locator('.row > button');
  let got = 0;
  page.on('response', (r) => { if (r.url().includes('/medals/sm/')) got++; });
  const load = async () => {
    got = 0;
    await page.reload();
    await settled(p);
    await page.getByRole('navigation', { name: ru['nav.label'] }).getByRole('button', { name: ru['tab.profile'], exact: true }).click();
    await expect(medals).toHaveCount(6);
    await page.clock.fastForward(5000);
    // a: the objects are pictures, fetched as the shelf mounts (polled from here: the page's clock is stopped)
    await expect.poll(async () => got >= (await row.locator('image').count()), { timeout: 4000 }).toBe(true).catch(() => {}); // from the cache: no response to count
    await page.waitForTimeout(400);
  };
  const box = async () => { await row.scrollIntoViewIfNeeded(); const b = (await row.boundingBox())!; return { x: 0, y: Math.max(0, b.y - 12), width: page.viewportSize()!.width, height: b.height + 24 }; };
  // one medal on its own screen: the medal and the light round it, nothing else
  const big = async (i: number, name: string) => {
    await medals.nth(i).click();
    const art = page.locator('.stage .pop');
    await expect(art).toBeVisible();
    await page.clock.fastForward(3000);
    await page.waitForTimeout(600); // the dark behind it fades in on the compositor's clock
    const b = (await art.boundingBox())!, w = page.viewportSize()!.width;
    await shot(`big-${name}`, { clip: { x: 0, y: Math.max(0, b.y + b.height / 2 - w / 2), width: w, height: w } });
    await p.back.press();
    await expect(art).toHaveCount(0);
  };

  await load();
  await shot('row', { clip: await box() });
  await page.setViewportSize({ width: 320, height: 568 });
  await shot('row-320', { clip: await box() });
  await page.setViewportSize({ width: 375, height: 812 });
  for (const [i, code] of shelf.entries()) await big(i, code === coin ? 'first500' : code);

  shelf = ['forum', ...shelf.slice(0, 5)];
  await load();
  await shot('row2', { clip: await box() });
  await big(0, 'forum');
});
