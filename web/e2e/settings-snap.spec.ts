// Settings as it ships and in its three new looks (lib/ux.ts setLook), for the owner to pick from: at an iPhone's
// 390x844 in both themes (the snap-* projects), the list as it opens and its end. Saved as review artifacts
// (e2e/results/ux: looked at, never compared, never committed). Each new look also checks what it is for: language,
// theme, notifications and privacy are on the screen the moment Settings opens, with no scroll. Goes with the looks
// once he picks.
import { test, expect, settled } from './fixtures';
import ru from '../src/lib/i18n/ru';

const s = (k: keyof typeof ru) => ru[k] as string;

test.describe('Settings, as it ships and its three looks', () => {
  test.use({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
  for (const [v, name] of [['0', 'before'], ['1', 'v1'], ['2', 'v2'], ['3', 'v3']] as const) test(name, async ({ open }, info) => {
    const p = await settled(await open('Ali', { path: `/?set=${v}` }));
    const page = p.page, theme = info.project.metadata.theme as string;
    const save = async (step: string) => {
      await page.clock.fastForward(5000);
      await p.look(`settings ${name} ${step}`);
      if (process.env.PW_WS) await page.screenshot({ path: `e2e/results/ux/${name}-${step}-${theme}.png`, animations: 'disabled' });
    };
    await page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: s('tab.profile'), exact: true }).click();
    await page.getByRole('button', { name: s('me.settings'), exact: true }).click();
    const list = page.getByRole('region', { name: s('me.settings'), exact: true });
    await expect(list.getByText(s('set.about'))).toBeVisible();
    await page.clock.fastForward(5000);
    if (v !== '0') for (const k of ['me.guestLang', 'me.guestTheme', 'me.notifications', 'set.privacy'] as const)
      await expect(list.getByText(s(k), { exact: true }).first(), `${k} is on the first screen`).toBeInViewport({ ratio: 1 });
    await save('settings');
    await list.getByRole('button').last().scrollIntoViewIfNeeded();
    await save('end');
  });
});
