import { test, expect, reload } from './fixtures';
import { DEFAULT_LINKS } from '../src/lib/brand';
import ru from '../src/lib/i18n/ru';
import kk from '../src/lib/i18n/kk';
import en from '../src/lib/i18n/en';
import staffRu from '../src/lib/i18n/staff.ru';
import staffKk from '../src/lib/i18n/staff.kk';
import staffEn from '../src/lib/i18n/staff.en';

// The phone projects cover 320/375 px in both themes. Telegram's bridge records the handoff without opening a chat.
test('Studio: the forwarding hint opens the bot chat in ru, kk and en; + still opens the editor', async ({ open }) => {
  const dana = await open('Dana');
  const p = dana.page;
  const languages = [
    { lang: 'ru', words: ru, staff: staffRu },
    { lang: 'kk', words: kk, staff: staffKk },
    { lang: 'en', words: en, staff: staffEn },
  ];
  for (const { lang, words, staff } of languages) {
    if (lang !== 'ru') {
      await p.evaluate((value) => localStorage.setItem('kb-lang', value), lang);
      await reload(p);
    }
    await expect(p.locator('html')).toHaveAttribute('lang', lang);
    await p.getByRole('navigation', { name: words['nav.label'] }).getByRole('button', { name: words['page.clubs'] }).click();
    await p.getByRole('button', { name: /^Open Mic Club\b/ }).first().click();
    const studio = p.getByRole('region', { name: 'Open Mic Club' });
    const create = studio.getByRole('button', { name: words['studio.create'], exact: true });
    const hint = studio.getByRole('link', { name: staff['studio.forwardHint'], exact: true });
    await expect(hint).toBeVisible();
    await expect(hint).toHaveAttribute('href', `https://t.me/${DEFAULT_LINKS.botUsername}`);
    // measured once the screen has come in: while it still grows every box reads a little small
    await expect(async () => {
      const plusBox = await create.boundingBox();
      const hintBox = await hint.boundingBox();
      expect(hintBox!.y).toBeGreaterThanOrEqual(plusBox!.y + plusBox!.height);
      expect(Math.round(hintBox!.height)).toBeGreaterThanOrEqual(44); // a sub-pixel offset reads 43.99998
    }).toPass({ timeout: 5000 });
    await dana.look(`forwarding hint ${lang}`);

    await hint.click();
    await expect.poll(() => p.evaluate(() =>
      (window as unknown as { __tg: { events: [string, unknown][] } }).__tg.events
        .filter(([type]) => type === 'web_app_open_tg_link').map(([, data]) => data),
    )).toEqual([{ path_full: `/${DEFAULT_LINKS.botUsername}` }]);
    await expect(studio).toBeVisible();
    await create.click();
    const title = p.getByRole('textbox', { name: words['ex.name'] });
    await expect(title).toBeVisible();
    await dana.back.press();
    await expect(title).toBeHidden();
  }
});
