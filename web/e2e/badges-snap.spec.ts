// Seven medals as enamel badges (?badges=1, src/ui/badge3d) beside today's: small in a row on my profile's shelf and
// each one big on its own screen, where two of them are also filmed turning under a finger (frames; put together by
// hand). Pictures for a person to look at (e2e/results/badges; the snapshots workflow's artifact `badges`): never
// compared, never committed. Goes once the owner has picked.
import { test, expect, settled } from './fixtures';
import ru from '../src/lib/i18n/ru';

test.use({ deviceScaleFactor: 2 });

// a level each, one of every metal; the Forum's medal (its own PR is not in yet) is the Streak's row under its code
const LEVEL: Record<string, number> = { creator_found: 1, streak: 2, regular: 3, coder: 1, first_in: 4, forum: 2, first50: 1 };
const FILM = ['creator_found', 'streak'];
type Ach = { code: string; emoji: string; level: number; at?: number | null; levels: { reached?: boolean }[] };

for (const v of ['now', 'new']) test(`the medals, ${v}`, async ({ open }, info) => {
  test.setTimeout(240_000);
  const p = await open('Ali', v === 'now' ? {} : { path: '/?badges=1' });
  const { page } = p;
  let shelf = ['creator_found', 'streak', 'regular', 'coder', 'first_in', 'first50'];
  await page.route(/\/api\/users\/\d+$/, async (route) => {
    const r = await route.fetch(), card = await r.json();
    const all = (card?.awards?.achievements ?? []) as Ach[];
    for (const a of all) {
      if (!(a.code in LEVEL)) continue;
      a.level = Math.min(LEVEL[a.code], a.levels.length);
      a.at ??= 1766000000;
      a.levels.forEach((l, i) => (l.reached = i < a.level));
    }
    const streak = all.find((a) => a.code === 'streak');
    if (streak && !all.some((a) => a.code === 'forum')) all.push({ ...streak, code: 'forum' });
    if (card?.awards) card.shelf = shelf;
    await route.fulfill({ response: r, json: card });
  });
  const shot = (name: string, o: Parameters<typeof page.screenshot>[0] = {}) =>
    page.screenshot({ path: `e2e/results/badges/${v}-${name}-${info.project.name}.png`, ...o });
  const row = page.locator('.shelf'), medals = row.locator('.row > button');
  const load = async () => {
    await page.reload();
    await settled(p);
    await page.getByRole('navigation', { name: ru['nav.label'] }).getByRole('button', { name: ru['tab.profile'], exact: true }).click();
    await expect(medals).toHaveCount(6);
    await page.clock.fastForward(5000);
    // the badges are pictures, fetched as the shelf mounts
    await expect.poll(() => row.locator('img').evaluateAll((is) => (is as HTMLImageElement[]).every((i) => i.complete && i.naturalWidth > 0)), { timeout: 8000 }).toBe(true);
    await page.waitForTimeout(300);
  };
  const box = async () => { await row.scrollIntoViewIfNeeded(); const b = (await row.boundingBox())!; return { x: 0, y: Math.max(0, b.y - 12), width: page.viewportSize()!.width, height: b.height + 24 }; };
  // one medal on its own screen: the medal and the light round it, nothing else
  const big = async (i: number, name: string, film = false) => {
    await medals.nth(i).click();
    const art = page.locator('.stage .pop');
    await expect(art).toBeVisible();
    await page.clock.fastForward(3000);
    if (v === 'new') { await expect(page.locator('.stage .gl canvas')).toBeVisible(); await page.clock.fastForward(3000); }
    await page.waitForTimeout(600); // the dark behind it fades in on the compositor's clock
    const b = (await art.boundingBox())!, w = page.viewportSize()!.width;
    const clip = { x: 0, y: Math.max(0, b.y + b.height / 2 - w / 2), width: w, height: w };
    if (!film) await shot(`big-${name}`, { clip });
    else {
      // a finger drags it round once and lets go: a frame a step
      const x = b.x + b.width / 2 - 100, y = b.y + b.height / 2;
      let n = 0;
      const frame = async () => { await page.clock.runFor(34); await page.waitForTimeout(30); await shot(`turn-${name}-${String(n++).padStart(3, '0')}`, { clip }); };
      await page.mouse.move(x, y); await page.mouse.down();
      for (let k = 1; k <= 45; k++) { await page.mouse.move(x + k * 8, y); await frame(); }
      await page.mouse.up();
      for (let k = 0; k < 30; k++) await frame();
    }
    await p.back.press();
    await expect(art).toHaveCount(0);
  };

  await load();
  await shot('row', { clip: await box() });
  await page.setViewportSize({ width: 320, height: 568 });
  await shot('row-320', { clip: await box() });
  await page.setViewportSize({ width: 375, height: 812 });
  for (const [i, code] of shelf.entries()) await big(i, code);

  shelf = ['forum', ...shelf.slice(0, 5)];
  await load();
  await shot('row2', { clip: await box() });
  await big(0, 'forum');

  // the turn is motion: it stays still under the snapshot projects' reduced motion
  if (v === 'new' && info.project.name === 'snap-dark') {
    await page.emulateMedia({ reducedMotion: 'no-preference' });
    for (const code of FILM) await big(shelf.indexOf(code), code, true);
  }
});
