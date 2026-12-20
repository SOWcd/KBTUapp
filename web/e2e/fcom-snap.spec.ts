// The Forum post's comments sheet as it ships and in its three new looks (lib/ux.ts fcomLook), for the owner to pick
// from: at an iPhone's 390x844 in both themes (the snap-* projects), the talk with my comment still on its way, then a
// comment of someone else's pressed, its menu (or, look 3, its actions under it) beside it. Saved as review artifacts
// (e2e/results/ux: looked at, never compared, never committed); each look also checks that the menu leaves the pressed
// comment and mine in sight. Goes with the looks once he picks.
import type { Locator } from '@playwright/test';
import { test, expect, settled } from './fixtures';
import ru from '../src/lib/i18n/ru';

const s = (k: keyof typeof ru) => ru[k] as string;
const POST = 'Who wants to team up for the hackathon';
const ASKED = 'Is there a team chat already?';
const MINE = 'Count me in for the backend, I know FastAPI';

/** two boxes overlap by more than a hairline */
async function covers(a: Locator, b: Locator): Promise<boolean> {
  const [x, y] = [await a.boundingBox(), await b.boundingBox()];
  if (!x || !y) return false;
  return Math.min(x.x + x.width, y.x + y.width) - Math.max(x.x, y.x) > 1 && Math.min(x.y + x.height, y.y + y.height) - Math.max(x.y, y.y) > 1;
}

test.describe("a forum post's comments, as it ships and its three looks", () => {
  test.use({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
  for (const [v, name] of [['0', 'before'], ['1', 'v1'], ['2', 'v2'], ['3', 'v3']] as const) test(name, async ({ open }, info) => {
    const p = await settled(await open('Ali', { path: `/?fcom=${v}` }));
    const page = p.page, theme = info.project.metadata.theme as string;
    const save = async (step: string) => {
      await p.look(`fcom ${name} ${step}`);
      if (process.env.PW_WS) await page.screenshot({ path: `e2e/results/ux/${name}-${step}-${theme}.png`, animations: 'disabled' });
    };
    await page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: s('tab.forum') }).click();
    await page.locator('article', { hasText: POST }).getByRole('button', { name: `${s('fc.discuss')} 4 · ${s('fc.comments')}` }).click();
    const thread = page.getByRole('dialog', { name: s('fct.title') });
    await expect(thread.getByText(ASKED)).toBeVisible();
    // mine, sent: it stays on its way (qa's bot sends nothing), the pale one the menu must never cover
    await thread.getByRole('textbox').fill(MINE);
    await thread.getByRole('button', { name: s('cm.send') }).click();
    await expect(thread.getByText(MINE)).toBeVisible();
    await page.clock.fastForward(2000);
    await save('thread');

    const row = v === '0' ? thread.locator('.c', { hasText: ASKED }) : thread.locator('[data-k]', { hasText: ASKED });
    const mine = v === '0' ? thread.locator('.c.mine', { hasText: MINE }) : thread.locator('[data-k]', { hasText: MINE });
    if (v === '2') await row.getByRole('button', { name: s('common.more') }).click();
    else await row.locator('.b').click();
    if (v === '3') {
      // no menu floats: Reply, Copy and Report open under the comment, in the flow
      const strip = row.getByRole('group');
      await expect(strip.getByRole('button')).toHaveText([s('fct.reply'), s('tgc.copy'), s('cm.report')]);
      await expect(page.getByRole('menu')).toHaveCount(0);
    } else {
      const menu = page.getByRole('menu');
      await expect(menu.getByRole('menuitem')).toHaveText([s('fct.reply'), s('tgc.copy'), s('cm.report')]);
      if (v !== '0') {
        expect(await covers(menu, row), 'the menu covers the pressed comment').toBe(false);
        expect(await covers(menu, mine), 'the menu covers my comment on its way').toBe(false);
      }
    }
    await save('menu');
  });
});
