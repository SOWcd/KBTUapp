// Short recordings of the birthday card in motion, one per look (e2e/results/ux/bday-<look>-<card|sign>.webm), for a
// person to look at: the owner's card opening, and a signature landing. Its own file: a recording is a setting of the
// whole file, not of one group.
import { readFileSync } from 'node:fs';
import { test, expect } from './fixtures';

const words = readFileSync(new URL('../src/lib/i18n/bday.ts', import.meta.url), 'utf8');
const b = (key: string) => words.match(new RegExp(`^  \\['${key}', '([^']+)'`, 'm'))![1];

test.use({ qaArgs: ['--bday'], viewport: { width: 375, height: 812 }, deviceScaleFactor: 2, reducedMotion: 'no-preference', video: { mode: 'on', size: { width: 375, height: 812 } } });
for (const k of ['a', 'b', 'c']) {
  test(`look ${k}: my card opens`, async ({ open, qa }, info) => {
    test.skip(info.project.metadata.theme !== 'dark' || !process.env.PW_WS, 'one recording, from the Linux image');
    qa.sql('INSERT INTO bday_signs (card_id, user_id, wish, at) VALUES (1, 2, 4, 1)'); // Ali too: two signatures rise
    const { page } = await open('Dana', { path: `/?startapp=bday&bdlook=${k}` });
    const card = page.getByRole('dialog', { name: b('title'), exact: true });
    await expect(card.getByText(b('w2'))).toBeVisible();
    await page.waitForTimeout(4500);
    const video = page.video();
    await page.close();
    await video?.saveAs(`e2e/results/ux/bday-${k}-card.webm`);
  });
  test(`look ${k}: a signature lands`, async ({ open }, info) => {
    test.skip(info.project.metadata.theme !== 'dark' || !process.env.PW_WS, 'one recording, from the Linux image');
    const { page } = await open('Ali', { path: `/?startapp=bd_qa-birthday-today&bdlook=${k}` });
    const sign = page.getByRole('dialog', { name: b('sign'), exact: true });
    await expect(sign.getByRole('button', { name: b('w1'), exact: true })).toBeVisible();
    await page.waitForTimeout(2500);
    await sign.getByRole('button', { name: b('w4'), exact: true }).click();
    await page.waitForTimeout(1200);
    await sign.getByRole('button', { name: b('w2'), exact: true }).click();
    await page.waitForTimeout(1800);
    const video = page.video();
    await page.close();
    await video?.saveAs(`e2e/results/ux/bday-${k}-sign.webm`);
  });
}
