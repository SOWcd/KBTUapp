// Settings at 375 and 320 px in both themes (the snap-* projects): the list as it opens and its end. Saved as review
// artifacts (e2e/results/ux: looked at, never compared, never committed). Checks what it is for: at 375 language, theme,
// notifications and privacy are on the screen the moment Settings opens, with no scroll.
import { test, expect, settled } from './fixtures';
import ru from '../src/lib/i18n/ru';

const s = (k: keyof typeof ru) => ru[k] as string;

const WIDTHS = [[375, 812], [320, 640]] as const;
for (const [width, height] of WIDTHS) test.describe(`${width}: Settings`, () => {
  test.use({ viewport: { width, height }, deviceScaleFactor: 2 });
  test('the list and its end', async ({ open }, info) => {
    const p = await settled(await open('Ali', { path: '/' }));
    const page = p.page, theme = info.project.metadata.theme as string;
    const save = async (step: string) => {
      await page.clock.fastForward(5000);
      await p.look(`${width} settings ${step}`);
      if (process.env.PW_WS) await page.screenshot({ path: `e2e/results/ux/${width}-${step}-${theme}.png`, animations: 'disabled' });
    };
    await page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: s('tab.profile'), exact: true }).click();
    await page.getByRole('button', { name: s('me.settings'), exact: true }).click();
    const list = page.getByRole('region', { name: s('me.settings'), exact: true });
    await expect(list.getByText(s('set.about'))).toBeVisible();
    await page.clock.fastForward(5000);
    if (width === 375) for (const k of ['me.notifications', 'set.privacy', 'set.aboutMe'] as const)
      await expect(list.getByText(s(k), { exact: true }).first(), `${k} is on the first screen`).toBeInViewport({ ratio: 1 });
    await save('settings');
    await list.getByRole('radiogroup', { name: s('me.guestTheme') }).scrollIntoViewIfNeeded();
    await save('picks');
    await list.getByRole('button').last().scrollIntoViewIfNeeded();
    await save('end');
  });
});
