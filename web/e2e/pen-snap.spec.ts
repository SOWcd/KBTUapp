// The Forum's way to write while reading, as it ships and in its two looks (lib/ux.ts penLook), for the owner to pick
// from: at an iPhone's 390x844 in both themes (the snap-* projects), at rest and scrolled; look 1 also where the top
// corners are ours (the side pills). Saved as review artifacts (e2e/results/ux: looked at, never compared, never
// committed). Each look also checks what it is for: scrolled, the pen is up there and opens the writing window. Goes
// with the looks once he picks.
import { test, expect, settled } from './fixtures';
import ru from '../src/lib/i18n/ru';

const s = (k: keyof typeof ru) => ru[k] as string;

test.describe('Forum, the pen while reading: as it ships and its two looks', () => {
  test.use({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
  for (const [v, name, pills] of [['0', 'before', false], ['1', 'v1', false], ['1', 'v1-web', true], ['2', 'v2', false]] as const) test(name, async ({ open, qa }, info) => {
    // qa.py's feed is three posts: older ones under them give it room to scroll
    qa.sql(`WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 8)
      INSERT INTO fchan_posts (user_id, body, anon, status, tg_msg, created_at, posted_at, sign)
      SELECT 3, 'An older post about the campus, long enough to wrap over a few lines of the feed. #' || i, 0, 'live', 100 - i,
        (SELECT created_at FROM fchan_posts WHERE id = 1) - i * 3600, (SELECT posted_at FROM fchan_posts WHERE id = 1) - i * 3600, 'Bota'
      FROM n;`);
    const p = await settled(await open('Ali', { path: `/?pen=${v}`, ...(pills ? { platform: 'tdesktop' as const } : {}) }));
    const page = p.page, theme = info.project.metadata.theme as string;
    const save = async (step: string) => {
      await page.clock.fastForward(5000);
      await p.look(`pen ${name} ${step}`);
      if (process.env.PW_WS) await page.screenshot({ path: `e2e/results/ux/${name}-${step}-${theme}.png`, animations: 'disabled' });
    };
    await page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: s('tab.forum') }).click();
    await expect(page.locator('article', { hasText: 'Who wants to team up for the hackathon' })).toBeVisible();
    await save('rest');
    await page.locator('.tab.on .page.scroll').evaluate((el) => el.scrollTo(0, 700));
    const pen = pills ? page.locator('header').getByRole('button', { name: s('fc.new'), exact: true })
      : page.locator('.cap').getByRole('button', { name: s(v === '2' ? 'fo.write' : 'fc.new'), exact: true });
    if (v === '0') await expect(pen).toHaveCount(0);
    else await expect(pen).toBeVisible();
    await save('scrolled');
    if (v === '0') return;
    await pen.click();
    await expect(page.getByRole('dialog', { name: s('fc.new') })).toBeVisible();
  });
});
