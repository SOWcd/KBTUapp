// The Forum's transitions as recordings, for a person to step through frame by frame (e2e/results/motion/<clip>.webm;
// CI's artifact `forum-motion`): the feed to a post and back, the plus to the writing window and its closing, the
// keyboard put away, the anonymous switch in the window and under a post. WebKit, as on an iPhone, with an iPhone's
// keyboard stood in for (e2e/kb.ts). One clip a test, one test at a time (its own CI part, one worker: a busy machine
// drops the recording's frames); a dot in the corner turns white in the frame the move is asked for, which is how a
// clip is cut. The recorder loses its last second or two: each clip stands still for three after its move.
// Nothing is compared: what a transition must hold is checked in e2e/forum.spec.ts.
import { test, expect, settled, type Phone } from './fixtures';
import { iosKeyboard, kbDone } from './kb';
import ru from '../src/lib/i18n/ru';
import words from '../src/lib/i18n/forumb.ru';

const all = { ...ru, ...words };
const s = (k: keyof typeof all) => all[k] as string;

test.use({ viewport: { width: 375, height: 812 }, deviceScaleFactor: 2, reducedMotion: 'no-preference', video: { mode: 'on', size: { width: 375, height: 812 } } });

type Stage = { p: Phone; page: Phone['page']; thread: ReturnType<Phone['page']['getByRole']>; write: ReturnType<Phone['page']['getByRole']> };
const CLIPS: { name: string; ready: (st: Stage) => Promise<void>; move: (st: Stage) => Promise<void> }[] = [
  { name: 'a-feed-to-post', ready: async () => {}, move: ({ page }) => openPost(page) },
  { name: 'b-post-to-feed', ready: async ({ page, thread }) => { await openPost(page); await expect(thread.getByText('I can do the design, count me in')).toBeVisible(); }, move: ({ p }) => p.back.press() },
  { name: 'b2-post-to-feed-scrolled', ready: async ({ page, thread }) => {
    await page.locator('[data-post="1"]').evaluate((el) => el.closest('.scroll')!.scrollBy(0, 34));
    await openPost(page); await expect(thread.getByText('I can do the design, count me in')).toBeVisible();
  }, move: ({ p }) => p.back.press() },
  { name: 'c-plus-to-write', ready: async () => {}, move: ({ page }) => page.locator('[data-compose]').click() },
  { name: 'd-write-close', ready: ({ page, write }) => compose(page, write), move: ({ p }) => p.back.press() },
  { name: 'e-write-switch', ready: ({ page, write }) => compose(page, write), move: ({ write }) => write.getByRole('switch').click() },
  { name: 'f-write-keyboard-away', ready: ({ page, write }) => compose(page, write), move: ({ page }) => kbDone(page) },
  { name: 'g-answer-switch', ready: async ({ page, thread }) => { await openPost(page); await thread.getByRole('textbox').click(); await page.waitForTimeout(900); },
    move: ({ thread }) => thread.getByRole('switch').click() },
];
const openPost = (page: Phone['page']) => page.locator('[data-post="1"] .open').click({ position: { x: 200, y: 22 } });
async function compose(page: Phone['page'], write: Stage['write']) {
  await page.locator('[data-compose]').click();
  await write.getByRole('textbox', { name: s('fc.ph') }).pressSequentially('Table tennis after classes?', { delay: 20 });
}

for (const clip of CLIPS) test(`motion: ${clip.name}`, async ({ open, page }, info) => {
  test.skip(info.project.name !== 'webkit-375-dark' || !process.env.PW_WS, 'one recording each, WebKit from the Linux image');
  await iosKeyboard(page);
  await page.addInitScript(() => addEventListener('DOMContentLoaded', () => {
    const dot = document.createElement('i');
    dot.id = 'clip-dot'; dot.style.cssText = 'position:fixed;left:2px;top:2px;width:8px;height:8px;z-index:2147483647;background:#f0f;pointer-events:none';
    document.body.append(dot);
  }));
  const p = await settled(await open('Ali', { platform: 'ios' }));
  await page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: new RegExp(`^${s('tab.forum')}`) }).click();
  await expect(page.locator('[data-post="1"] article')).toContainText('hackathon');
  await page.locator('[data-post="1"] .open').scrollIntoViewIfNeeded(); // the tap itself must not scroll the feed
  const st: Stage = { p, page, thread: page.getByRole('dialog', { name: s('fct.title'), exact: true }), write: page.getByRole('dialog', { name: s('fc.new'), exact: true }) };
  await clip.ready(st);
  await page.waitForTimeout(1200); // at rest
  await page.evaluate(() => { document.getElementById('clip-dot')!.style.background = '#fff'; });
  await clip.move(st);
  await page.waitForTimeout(1800);
  await page.evaluate(() => { document.getElementById('clip-dot')!.style.background = '#0f0'; }); // the move is over
  await page.waitForTimeout(3000);
  const video = page.video();
  await page.close();
  await video?.saveAs(`e2e/results/motion/${clip.name}.webm`);
});
