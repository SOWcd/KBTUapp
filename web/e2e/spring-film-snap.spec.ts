// A short recording of the spring builder (e2e/results/ux/spring/film.webm), for a person to look at: from the first
// use to a kept main week, on qa.py --spring's made-up courses (startapp=sp). Its own file: a recording is a setting
// of the whole file, not of one group.
import { readFileSync } from 'node:fs';
import { test, expect } from './fixtures';

const words = readFileSync(new URL('../src/lib/i18n/spring.ts', import.meta.url), 'utf8');
const w = (key: string) => (JSON.parse(`[${new RegExp(`^  \\["${key}", (.+)\\],$`, 'm').exec(words)![1]}]`) as string[])[0];

test.use({ qaArgs: ['--spring'], viewport: { width: 375, height: 812 }, deviceScaleFactor: 2, reducedMotion: 'no-preference', video: { mode: 'on', size: { width: 375, height: 812 } } });
test('from the first use to a main week', async ({ page, open }, info) => {
  test.skip(info.project.metadata.theme !== 'dark' || !process.env.PW_WS, 'one recording, from the Linux image');
  // the machine is slow, the phone in the film is not: no power saving
  await page.addInitScript(() => { try { localStorage.setItem('kb-power', JSON.stringify({ mode: 'off' })); localStorage.setItem('kb-lang', 'ru'); } catch { /* storage blocked */ } });
  const p = await open('Ali', { path: '/?startapp=sp' });
  const agree = page.getByRole('button', { name: w('cOk'), exact: true });
  await expect(agree).toBeVisible();
  await page.waitForTimeout(1500);
  await agree.click();
  await page.waitForTimeout(900);
  await page.getByRole('button', { name: w('add'), exact: true }).click();
  const pick = page.getByRole('dialog', { name: w('capSubjects'), exact: true });
  await expect(pick).toBeVisible();
  await page.waitForTimeout(800);
  for (const name of ['Calculus II', 'Physics II', 'Algorithms and Data Structures', 'Databases', 'Academic Writing']) {
    await pick.getByRole('button', { name: new RegExp(name) }).click();
    await page.waitForTimeout(450);
  }
  await p.back.press();
  await expect(page.locator('.tile').first()).toBeVisible();
  await page.waitForTimeout(1300);
  for (const i of [1, 2, 3]) { await page.locator('.tile').nth(i).click(); await page.waitForTimeout(800); }
  await page.getByRole('button', { name: w('keepMain'), exact: true }).click();
  await page.waitForTimeout(1800);
  const video = page.video();
  await page.close();
  await video?.saveAs('e2e/results/ux/spring/film.webm');
});
