// The medals in the looks the owner picks from (?badges=a|b|c, src/ui/MedallionLooks) beside today's: five of them
// small in a row on my profile's shelf (375 and 320 px) and one big on its own screen. Pictures for a person to look
// at (e2e/results/badges; the snapshots workflow's artifact `badges`): never compared, never committed. Goes with the
// looks not picked.
import { test, expect, settled } from './fixtures';
import ru from '../src/lib/i18n/ru';

test.use({ deviceScaleFactor: 2 });

// one of each metal: the one-time gold, silver, gold, bronze, the last level
const FIVE: Record<string, number> = { creator_found: 1, streak: 2, regular: 3, coder: 1, referral: 9 };
type Ach = { code: string; level: number; at?: number | null; levels: { reached?: boolean }[] };

for (const v of ['now', 'a', 'b', 'c']) test(`the medals, look ${v}`, async ({ open }, info) => {
  const p = await open('Ali', v === 'now' ? {} : { path: `/?badges=${v}` });
  const { page } = p;
  await page.route(/\/api\/users\/\d+$/, async (route) => {
    const r = await route.fetch(), card = await r.json();
    for (const a of (card?.awards?.achievements ?? []) as Ach[]) {
      if (!(a.code in FIVE)) continue;
      a.level = Math.min(FIVE[a.code], a.levels.length);
      a.at ??= 1766000000;
      a.levels.forEach((l, i) => (l.reached = i < a.level));
    }
    if (card?.awards) card.shelf = Object.keys(FIVE);
    await route.fulfill({ response: r, json: card });
  });
  await page.reload();
  await settled(p);
  await page.getByRole('navigation', { name: ru['nav.label'] }).getByRole('button', { name: ru['tab.profile'], exact: true }).click();
  const shelf = page.locator('.shelf');
  const art = shelf.locator(v === 'now' ? 'svg.md' : 'svg.mdl');
  await expect(art).toHaveCount(5);
  await page.clock.fastForward(5000);
  const shot = (name: string, o: Parameters<typeof page.screenshot>[0] = {}) =>
    page.screenshot({ path: `e2e/results/badges/${v}-${name}-${info.project.name}.png`, ...o });
  const box = async () => { await shelf.scrollIntoViewIfNeeded(); const b = (await shelf.boundingBox())!; return { x: 0, y: Math.max(0, b.y - 12), width: page.viewportSize()!.width, height: b.height + 24 }; };
  await shot('row', { clip: await box() });
  await page.setViewportSize({ width: 320, height: 568 });
  await shot('row-320', { clip: await box() });
  await page.setViewportSize({ width: 375, height: 812 });

  await shelf.getByRole('button', { name: ru['ach.creator_found.name'], exact: true }).click();
  await expect(page.getByRole('heading', { name: ru['ach.creator_found.name'], exact: true })).toBeVisible();
  await page.clock.fastForward(3000);
  await shot('big');
});
