// The Forum's trial of two ways from a heart to a word (src/screens/forum/shared.svelte.ts TRY), for the owner to pick
// from: today's feed, ?forum=a and ?forum=b at 375 px in both themes; the answer each opens and the writing field with
// its poll offer. Review pictures only (e2e/results/ux: looked at, never compared, never committed); the recordings:
// e2e/forum-alive-film-snap.spec.ts. Checks what the trial promises: nothing of it without the link, the answer button
// opens the post with its field focused, an answer sent that way is in the thread, the poll offer adds the poll.
import { test, expect, settled, type Phone } from './fixtures';
import ru from '../src/lib/i18n/ru';
import words from '../src/lib/i18n/forumb.ru';

const all = { ...ru, ...words };
const s = (k: keyof typeof all) => all[k] as string;

async function forum(p: Phone) {
  const page = p.page;
  await page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: new RegExp(`^${s('tab.forum')}`) }).click();
  await expect(page.locator('[data-compose]')).toBeVisible();
  return page;
}
const heart = async (page: Phone['page'], id: number) => {
  await page.locator(`[data-post="${id}"] .rx`).click();
  await page.locator(`[data-post="${id}"] .five button`).first().click();
};

test.use({ viewport: { width: 375, height: 812 }, deviceScaleFactor: 2 });
for (const v of ['today', 'a', 'b'] as const) test(`the feed, the answer and the writing field: ${v}`, async ({ open }, info) => {
  const p = await settled(await open('Ali', v === 'today' ? {} : { path: `/?forum=${v}` }));
  const page = await forum(p), theme = info.project.metadata.theme as string;
  const save = async (step: string) => {
    await page.clock.fastForward(3000);
    await p.look(`forum alive ${v} ${step}`);
    if (process.env.PW_WS) await page.screenshot({ path: `e2e/results/ux/forum-alive-${step}-${v}-${theme}.png`, animations: 'disabled' });
  };
  // post 3 has no answers, post 2 has two
  const first = page.locator('[data-post="3"] .say'), next = page.locator('[data-post="2"] .say');
  await expect(page.locator('[data-post="3"] article')).toContainText('umbrella');
  if (v === 'today') await expect(page.locator('.say')).toHaveCount(0);
  if (v === 'b') { await expect(first).toHaveText(s('forumb.first')); await expect(next).toHaveCount(0); }
  if (v === 'a') {
    // nothing until my own reaction is on; then that row offers the word
    await expect(page.locator('.say')).toHaveCount(0);
    await heart(page, 3);
    await expect(first).toHaveText(s('forumb.first'));
    await heart(page, 2);
    await expect(next).toContainText(s('forumb.reply'));
  }
  await save('feed');

  if (v !== 'today') {
    // one tap: the post is the screen and its field has the focus
    await first.click();
    const thread = page.getByRole('dialog', { name: s('fct.title'), exact: true }), box = thread.getByRole('textbox');
    await expect(box).toBeFocused();
    await box.fill('I saw one at the front desk this morning');
    await save('answer');
    await thread.getByRole('button', { name: s('forumb.send'), exact: true }).click();
    await expect(thread.locator('.row.sending')).toHaveCount(0);
    await expect(thread.locator('.row.mine')).toContainText('front desk');
    await p.back.press();
    await expect(thread).toHaveCount(0);
  }

  // a new post: the poll is offered in words (a: once the words ask something; b: from the start)
  await page.locator('[data-compose]').click();
  const write = page.getByRole('dialog', { name: s('fc.new'), exact: true }), offer = write.getByRole('button', { name: s('forumb.pollAsk'), exact: true });
  const box = write.getByRole('textbox', { name: s('fc.ph') });
  await expect(offer).toHaveCount(v === 'b' ? 1 : 0);
  await box.fill('Board games on Friday evening, who is in');
  await expect(offer).toHaveCount(v === 'b' ? 1 : 0);
  await box.fill('Board games on Friday evening, who is in?');
  await expect(offer).toHaveCount(v === 'today' ? 0 : 1);
  await save('write');
  if (v !== 'today') {
    await offer.click();
    await expect(offer).toHaveCount(0);
    await write.getByRole('textbox', { name: s('forumb.option').replace('{n}', '1') }).fill('I am in');
    await write.getByRole('textbox', { name: s('forumb.option').replace('{n}', '2') }).fill('Next week');
    await save('write-poll');
    await write.getByRole('button', { name: s('forumb.poll'), exact: true }).click(); // the tool takes it off again
  }
  await box.fill('');
  await p.back.press();
  await expect(write).toHaveCount(0);
});
