// Review pictures only: the consent screen of Sign in with KBTU App (server logic/oidc.py) and the button other sites
// copy (docs/signin/button.html), phone and laptop, both themes. The QA account and the second site are made up.
import { readFileSync } from 'node:fs';
import { test, expect } from './fixtures';
import { browserSession } from './gpaquest-browser';
import { signinDoor } from './signin';

test.use({ qaArgs: ['--signin'] });
// docs/signin/button.html's words (Cyrillic as escapes in tests)
const WORDS = { en: 'Sign in with KBTU App', ru: '\u0412\u043e\u0439\u0442\u0438 \u0447\u0435\u0440\u0435\u0437 KBTU App', kk: 'KBTU App \u0430\u0440\u049b\u044b\u043b\u044b \u043a\u0456\u0440\u0443' };

for (const lang of ['ru', 'kk', 'en'] as const) {
  test(`Sign in with KBTU App, consent and button in ${lang}`, async ({ page, context, qa }, info) => {
    const theme = String(info.project.metadata.theme);
    await page.addInitScript((l) => localStorage.setItem('kb-lang', l), lang);
    await browserSession(qa, context);
    await page.bringToFront();
    for (const app of ['notes', 'gpaquest'] as const) {
      for (const [width, height] of [[375, 812], [1280, 800]]) {
        await page.setViewportSize({ width, height });
        await page.goto(signinDoor(qa, app));
        await expect(page.locator('#si-title')).toBeVisible();
        await page.evaluate(() => document.fonts.ready.then(() => undefined));
        await page.screenshot({ path: `e2e/results/signin/consent-${app}-${lang}-${width}-${theme}.png`, animations: 'disabled' });
      }
    }
    const button = readFileSync('../docs/signin/button.html', 'utf8').replace(`<span>${WORDS.en}</span>`, `<span>${WORDS[lang]}</span>`);
    await page.emulateMedia({ colorScheme: theme === 'dark' ? 'dark' : 'light' });
    for (const [width, height] of [[375, 200], [1280, 200]]) {
      await page.setViewportSize({ width, height });
      await page.setContent(`<body style="margin:0;display:grid;place-items:center;height:100vh;background:${theme === 'dark' ? '#000' : '#fff'}">${button}</body>`);
      await page.screenshot({ path: `e2e/results/signin/button-${lang}-${width}-${theme}.png` });
    }
  });
}
