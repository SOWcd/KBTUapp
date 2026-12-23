// A reported forum post in Admin's queue, as pictures for the owner to pick from (lib/ux reportLook): the card as it
// ships and its two looks, an anonymous post and a signed one, 390x844 in both themes (e2e/results/ux, CI's artifact
// `ux-*`: looked at, never compared, never committed). Each card says whose the post is and never who an anonymous
// author is. Goes with the losing looks once he picks.
import { mkdirSync } from 'node:fs';
import { test, expect, settled } from './fixtures';
import ru from '../src/lib/i18n/ru';
import sru from '../src/lib/i18n/staff.ru';

const OUT = 'e2e/results/ux';

const WIDTHS = [[375, 812], [320, 640]] as const;
for (const [width, height] of WIDTHS) for (const [v, name] of [['0', 'before'], ['1', 'v1'], ['2', 'v2']] as const) test(`a reported forum post in Admin's queue, ${name} ${width}`, async ({ open }, info) => {
  // qa.py's channel: post 2 is Dana's anonymous one, post 1 Ali's signed one with two photos; Bota moderates
  await (await open('Ali')).api('/api/reports', { target: 'fpost', id: 2, reason: 'insult', note: 'Reads like a dig at the librarians.' });
  await (await open('Dana')).api('/api/reports', { target: 'fpost', id: 1, reason: 'spam', note: 'The same invitation for the third time this week.' });
  await (await open('Bota')).api('/api/reports', { target: 'fpost', id: 2, reason: 'spam' });
  const p = await settled(await open('Bota', { path: `/?startapp=capps&rq=${v}` }));
  const page = p.page; // each person opens on a page of their own
  await page.setViewportSize({ width, height });
  // the report's card, not the held reply that quotes the same post
  const card = (words: string) => page.locator('.card').filter({ hasText: words }).filter({ hasText: sru['adm.rep.fpost'] });
  const shot = async (which: string, words: string) => {
    await expect(card(words)).toBeVisible();
    await card(words).evaluate((el) => el.scrollIntoView({ block: 'center' }));
    await page.clock.fastForward(3000);
    await page.evaluate(() => Promise.all([...document.images].map((i) => Promise.race([i.decode().catch(() => {}), new Promise((r) => setTimeout(r, 3000))]))));
    await p.look(`${width}-${name}-${which}`);
    if (process.env.PW_WS) { mkdirSync(OUT, { recursive: true }); await page.screenshot({ path: `${OUT}/${width}-${name}-${which}-${info.project.metadata.theme}.png`, animations: 'disabled' }); }
  };
  await shot('anon', 'Is the library open on Sunday');
  await expect(card('Is the library open on Sunday')).toContainText(ru['fc.anon']);
  await expect(card('Is the library open on Sunday')).not.toContainText('Dana');
  await shot('named', 'Who wants to team up for the hackathon');
  await expect(card('Who wants to team up for the hackathon')).toContainText('Ali');
});
