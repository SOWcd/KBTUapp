// The talk under a post with an iPhone's keyboard (e2e/kb.ts), for a person to look at: one recording of the whole road
// (results/ux/comments-calm.webm: read, Reply, a tap puts the keyboard away, a drag too, several in a row, Back) and the
// comments as pictures in both themes. A grey dot is the finger. Nothing is compared: e2e/forum.spec.ts checks it.
import { test, expect, settled } from './fixtures';
import type { Locator } from '@playwright/test';
import { iosKeyboard } from './kb';
import ru from '../src/lib/i18n/ru';
import words from '../src/lib/i18n/forumb.ru';

const all = { ...ru, ...words };
const s = (k: keyof typeof all) => all[k] as string;

test.use({ viewport: { width: 375, height: 812 }, deviceScaleFactor: 2, reducedMotion: 'no-preference', video: { mode: 'on', size: { width: 375, height: 812 } } });
test('the talk is as calm as Threads', async ({ open, qa, page: phone }, info) => {
  test.skip(!process.env.PW_WS, 'from the Linux image');
  const theme = info.project.metadata.theme as string, shot = (n: string) => page.screenshot({ path: `e2e/results/ux/comments-calm-${n}-${theme}.png` });
  const said = ['Count me in for the backend', 'What about the design?', 'We could meet in the library at six', 'I have a projector', 'Is it only for third years?', 'No, anyone can join',
    'Then I will bring a friend', 'How many of us are there now?', 'Four, one more place is free', 'Taking it!', 'See you on Friday'];
  qa.sql(said.map((b, i) => `INSERT INTO fchan_comments (msg_id, post_id, user_id, at, body, name) SELECT ${700 + i}, 1, ${i % 2 ? 1 : 3}, max(at) + 1, '${b}', 'Someone' FROM fchan_comments;`).join('\n'));
  await iosKeyboard(phone);
  const p = await open('Ali', { platform: 'ios' }), page = p.page, wait = (ms: number) => page.waitForTimeout(ms);
  await settled(p);
  await page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: new RegExp(`^${s('tab.forum')}`) }).click();
  await expect(page.locator('[data-post="1"] article')).toContainText('hackathon');
  await page.evaluate(() => {
    const dot = document.createElement('i');
    dot.style.cssText = 'position:fixed;left:-17px;top:-17px;width:34px;height:34px;border-radius:50%;z-index:2147483647;background:rgba(128,128,128,.45);border:1.5px solid rgba(255,255,255,.8);box-sizing:border-box;pointer-events:none;opacity:0;transition:opacity .15s';
    document.body.append(dot);
    const at = (e: PointerEvent) => { dot.style.transform = `translate(${e.clientX}px,${e.clientY}px)`; };
    addEventListener('pointerdown', (e) => { at(e); dot.style.opacity = '1'; }, true);
    addEventListener('pointermove', at, true);
    addEventListener('pointerup', () => setTimeout(() => { dot.style.opacity = '0'; }, 180), true);
  });
  const tap = async (l: Locator) => { const b = (await l.boundingBox())!; await page.mouse.move(b.x + Math.min(b.width / 2, 90), b.y + b.height / 2); await page.mouse.down(); await wait(70); await page.mouse.up(); };
  await page.locator('[data-post="1"] .open').click({ position: { x: 200, y: 22 } });
  const thread = page.getByRole('dialog', { name: s('fct.title'), exact: true }), box = thread.getByRole('textbox'), row = (t: string) => thread.locator('.row', { hasText: t });
  await expect(row('See you on Friday')).toBeAttached();
  await wait(1200);
  await thread.locator('.sc').evaluate((el) => el.scrollBy({ top: 520, behavior: 'smooth' }));
  await wait(1000);
  await shot('rows');
  await tap(row('No, anyone can join').locator('.body')); // starts nothing
  await wait(800);
  await tap(row('Then I will bring a friend').locator('.reply'));
  await wait(900);
  await shot('reply');
  await box.pressSequentially('Bring two', { delay: 60 });
  await tap(row('Is it only for third years?').locator('.body')); // puts the keyboard away
  await wait(1100);
  await shot('put-away');
  await tap(box);
  await wait(900);
  for (const w of [', we have pizza', 'And a kettle', 'And tea']) {
    await box.pressSequentially(w, { delay: 45 });
    await tap(thread.getByRole('button', { name: s('forumb.send'), exact: true }));
    await wait(700);
  }
  await shot('several');
  await page.mouse.move(190, 260); await page.mouse.down(); // a drag down
  for (let i = 1; i <= 12; i++) { await page.mouse.move(190, 260 + i * 8); await wait(16); }
  await page.mouse.up();
  await wait(1100);
  await shot('end');
  await p.back.press();
  await expect(thread).toHaveCount(0);
  await wait(2500); // the recorder loses its last second or two
  const video = page.video();
  await page.close();
  await video?.saveAs(`e2e/results/ux/comments-calm-${theme}.webm`);
});
