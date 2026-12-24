// The assistant's second opening (ui/dropA.ts) shows only behind ?open=a, opens the assistant, leaves nothing of its
// own behind, and Back works at rest and in the middle of the opening.
import { test, expect } from './fixtures';
import ru from '../src/lib/i18n/ru';

test.use({ qaArgs: ['--demo'] });
const tr = (k: keyof typeof ru) => ru[k] as string;

for (const look of ['a', 'today'] as const) test(`the assistant opens and closes, look ${look}`, async ({ page, open }) => {
  await page.addInitScript(() => localStorage.setItem('kb-lang', 'ru'));
  const phone = await open('Ali', look === 'a' ? { path: '/?open=a' } : {});
  const button = page.getByRole('button', { name: tr('as.askAi'), exact: true });
  const sheet = page.getByRole('dialog', { name: tr('as.title'), exact: true });
  const ours = page.locator('.kra, .kra-ring'), todays = page.locator('.kri-drop, .kri-ring');
  await expect(button).toBeVisible();
  await page.evaluate(() => { // which drop was on the page, whenever it was
    const w = window as unknown as { __seen: Set<string> };
    w.__seen = new Set();
    new MutationObserver((all) => { for (const m of all) for (const n of m.addedNodes) if (n instanceof HTMLElement) w.__seen.add(n.className); }).observe(document.body, { childList: true, subtree: true });
  });
  const seen = () => page.evaluate(() => [...(window as unknown as { __seen: Set<string> }).__seen].join(' '));

  await button.click();
  await expect(sheet).toBeVisible();
  await expect(sheet.getByRole('textbox').first()).toBeEditable(); // the words can be typed
  await expect(ours).toHaveCount(0); await expect(todays).toHaveCount(0); // at rest nothing of the opening is left
  await phone.back.press();
  await expect(sheet).toHaveCount(0);
  await expect(ours).toHaveCount(0); await expect(todays).toHaveCount(0);
  expect(await seen()).toContain(look === 'a' ? 'kra-ring' : 'kri-ring');
  expect(await seen()).not.toContain(look === 'a' ? 'kri-ring' : 'kra-ring');

  // Back in the middle of the opening
  await button.click(); await expect(sheet).toBeAttached(); await phone.back.press();
  await expect(sheet).toHaveCount(0);
  await expect(ours).toHaveCount(0); await expect(todays).toHaveCount(0);
  await expect(button).toBeVisible();
});
