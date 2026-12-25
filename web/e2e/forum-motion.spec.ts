// The Forum's transitions as recordings, for a person to step through frame by frame (e2e/results/motion/<clip>.webm;
// CI's artifact `forum-motion`): the feed to a post and back, the plus to the writing window and its closing, the
// keyboard put away, the anonymous switch in the window and under a post. WebKit, as on an iPhone, with an iPhone's
// keyboard stood in for (e2e/kb.ts). One clip a test, one test at a time (its own CI part, one worker: a busy machine
// drops the recording's frames); a dot in the corner turns white in the frame the move is asked for, which is how a
// clip is cut. The recorder loses its last second or two: each clip stands still for three after its move.
// The recorder shows a busy machine's frames, not the phone's: it repeats one while the page works. So each move is
// also taken as a film (e2e/results/motion/film/<clip>/NN.png): the page's clock and every animation stand still and
// are stepped 40 ms at a time, one picture a step. Exact places for every frame; what it cannot show is real pace.
// Also here, for the same eye: a short sheet with a field closed while the keyboard is up (the report sheet) and a News
// story pulled down and let go.
// Nothing is compared: what a transition must hold is checked in e2e/forum.spec.ts.
import { test, expect, settled, type Phone } from './fixtures';
import { iosKeyboard, kbDone } from './kb';
import ru from '../src/lib/i18n/ru';
import words from '../src/lib/i18n/forumb.ru';

const all = { ...ru, ...words };
const s = (k: keyof typeof all) => all[k] as string;

test.use({ viewport: { width: 375, height: 812 }, deviceScaleFactor: 2, reducedMotion: 'no-preference', video: { mode: 'on', size: { width: 375, height: 812 } } });

const STEP = 40, FRAMES = 26; // a film: so many ms of the page's own time a picture, so many pictures
type Stage = { p: Phone; page: Phone['page']; thread: ReturnType<Phone['page']['getByRole']>; write: ReturnType<Phone['page']['getByRole']> };
/** `next`, `at` frames (40 ms each) into the move: a second move in the middle of the first */
const CLIPS: { name: string; ready: (st: Stage) => Promise<void>; move: (st: Stage) => Promise<void>; at?: number; next?: (st: Stage) => Promise<void> }[] = [
  { name: 'a-feed-to-post', ready: async () => {}, move: ({ page }) => openPost(page) },
  { name: 'a2-feed-to-post-back-midway', ready: async () => {}, move: ({ page }) => openPost(page), at: 3, next: ({ p }) => p.back.press() },
  { name: 'b-post-to-feed', ready: async ({ page, thread }) => { await openPost(page); await expect(thread.getByText('I can do the design, count me in')).toBeVisible(); }, move: ({ p }) => p.back.press() },
  { name: 'b2-post-to-feed-scrolled', ready: async ({ page, thread }) => {
    await page.locator('[data-post="1"]').evaluate((el) => el.closest('.scroll')!.scrollBy(0, 34));
    await openPost(page); await expect(thread.getByText('I can do the design, count me in')).toBeVisible();
  }, move: ({ p }) => p.back.press() },
  { name: 'b3-post-to-feed-answers-scrolled', ready: async ({ page, thread }) => {
    await openPost(page); await expect(thread.getByText('I can do the design, count me in')).toBeVisible();
    // (a long talk stood in for: four answers leave nothing to scroll, so the answers get room under them)
    await thread.locator('.sc').evaluate((el) => { el.querySelector<HTMLElement>('.rest')!.style.paddingBottom = '700px'; el.scrollBy(0, 260); });
  }, move: ({ p }) => p.back.press() },
  { name: 'c-plus-to-write', ready: async () => {}, move: ({ page }) => page.locator('[data-compose]').click() },
  { name: 'd-write-close', ready: ({ page, write }) => compose(page, write), move: ({ p }) => p.back.press() },
  { name: 'e-write-switch', ready: ({ page, write }) => compose(page, write), move: ({ write }) => write.getByRole('switch').click() },
  { name: 'f-write-keyboard-away', ready: ({ page, write }) => compose(page, write), move: ({ page }) => kbDone(page) },
  { name: 'g-answer-switch', ready: async ({ page, thread }) => { await openPost(page); await thread.getByRole('textbox').click(); await page.waitForTimeout(900); },
    move: ({ thread }) => thread.getByRole('switch').click() },
  // a short sheet the keyboard has lifted (the report sheet's note), closed by Back
  { name: 'h-sheet-field-close', ready: async ({ page }) => {
    await page.locator('[data-post] article', { hasText: 'Is the library open on Sunday' }).getByRole('button', { name: s('common.more'), exact: true }).click();
    await page.getByRole('menuitem', { name: s('cm.report'), exact: true }).click();
    await page.getByRole('dialog', { name: s('rep.title'), exact: true }).getByRole('textbox').click();
    await page.waitForTimeout(900); // the keyboard stands, the phone has told of it
  }, move: ({ p }) => p.back.press() },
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
  if (clip.next) { await page.waitForTimeout((clip.at ?? 0) * STEP); await clip.next(st); }
  await page.waitForTimeout(1800);
  await page.evaluate(() => { document.getElementById('clip-dot')!.style.background = '#0f0'; }); // the move is over
  await page.waitForTimeout(3000);
  const video = page.video();
  await page.close();
  await video?.saveAs(`e2e/results/motion/${clip.name}.webm`);
});

// ---- the same moves as films: every 40 ms of the page's own time, one picture ----
// The main ones again in the light theme (film/<clip>-light) and with the phone's Reduce Motion on (film/<clip>-reduced)
const AGAIN = ['a-feed-to-post', 'b-post-to-feed', 'c-plus-to-write', 'd-write-close', 'h-sheet-field-close'];
const FILMS = [...CLIPS.map((clip) => ({ clip, look: '' })), ...CLIPS.filter((c) => AGAIN.includes(c.name)).flatMap((clip) => [{ clip, look: '-light' }, { clip, look: '-reduced' }])];
for (const { clip, look } of FILMS) test(`film: ${clip.name}${look}`, async ({ open, page }, info) => {
  test.skip(info.project.name !== (look === '-light' ? 'webkit-375-light' : 'webkit-375-dark') || !process.env.PW_WS, 'one film each, WebKit from the Linux image');
  if (look === '-reduced') await page.emulateMedia({ reducedMotion: 'reduce' });
  await iosKeyboard(page);
  const p = await settled(await open('Ali', { platform: 'ios' }));
  await page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: new RegExp(`^${s('tab.forum')}`) }).click();
  await expect(page.locator('[data-post="1"] article')).toContainText('hackathon');
  await page.locator('[data-post="1"] .open').scrollIntoViewIfNeeded();
  const st: Stage = { p, page, thread: page.getByRole('dialog', { name: s('fct.title'), exact: true }), write: page.getByRole('dialog', { name: s('fc.new'), exact: true }) };
  await clip.ready(st);
  await page.waitForTimeout(1200); // at rest
  const step = await held(page);
  await clip.move(st);
  for (let i = 0; i < FRAMES; i++) {
    if (clip.next && i === clip.at) await clip.next(st);
    await page.screenshot({ path: `e2e/results/motion/film/${clip.name}${look}/${String(i).padStart(2, '0')}.png`, scale: 'css' });
    await step(STEP);
  }
});

/** From here every animation is held where it starts and moved by hand; timers and frames run on the stepped clock.
 *  Gives the step: so many ms of the page's own time. */
async function held(page: Phone['page']): Promise<(ms: number) => Promise<void>> {
  await page.evaluate(() => {
    const seen = new Map<Animation, number>();
    // endless ones (a skeleton's breath) run on; one WebKit won't hold is left alone
    const hold = (a: Animation) => {
      if (seen.has(a)) return;
      seen.set(a, -1);
      try { if (Number.isFinite(Number(a.effect?.getComputedTiming().endTime))) { a.pause(); a.currentTime = 0; seen.set(a, 0); } } catch { /* left to run */ }
    };
    const sweep = () => document.getAnimations().forEach(hold);
    const animate = Element.prototype.animate;
    Element.prototype.animate = function (...args: Parameters<Element['animate']>) { const a = animate.apply(this, args); hold(a); return a; };
    for (const e of ['transitionrun', 'animationstart']) document.addEventListener(e, sweep, true);
    (window as unknown as { __film: (ms: number) => void }).__film = (ms) => {
      sweep();
      for (const [a, t] of seen) {
        if (t < 0) continue;
        const end = Number(a.effect?.getComputedTiming().endTime ?? 0), next = t + ms;
        try { if (next >= end) { seen.set(a, -1); a.finish(); } else { a.currentTime = next; seen.set(a, next); } } catch { seen.set(a, -1); }
      }
    };
  });
  await page.clock.install();
  await page.clock.pauseAt(Date.now() + 2000);
  return async (ms) => {
    await page.clock.runFor(ms);
    await page.evaluate((n) => (window as unknown as { __film: (ms: number) => void }).__film(n), ms);
  };
}

// ---- a comment swiped to be answered, in both themes: the finger (a dot) goes a frame at a time ----
// WebKit has no touch to inject: a held mouse goes through the same handlers. Once in real time (swipe-<theme>.webm), once
// as a film of exact places, 33 ms a picture (film/swipe-<theme>/NNN.png)
const S = 33; // ms a frame
const ease = (k: number) => (k < 0.5 ? 2 * k * k : 1 - (2 - 2 * k) ** 2 / 2);
/** where the finger is at each frame, px to the left; null: off the glass. One let go too early, then one that answers */
const SWIPE: (number | null)[] = [
  ...Array<null>(8).fill(null), 0, 0, ...Array.from({ length: 9 }, (_, i) => 36 * ease((i + 1) / 9)), 36, 36, ...Array<null>(16).fill(null),
  0, 0, ...Array.from({ length: 14 }, (_, i) => 96 * ease((i + 1) / 14)), 96, 96, 96, 96, 96, 96, ...Array<null>(36).fill(null)];
for (const how of ['motion', 'film'] as const) test(`${how}: swipe to answer`, async ({ open, page }, info) => {
  test.skip(!/^webkit-375-/.test(info.project.name) || !process.env.PW_WS, 'one a theme, WebKit from the Linux image');
  test.slow();
  await iosKeyboard(page);
  await settled(await open('Ali', { platform: 'ios' }));
  await page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: new RegExp(`^${s('tab.forum')}`) }).click();
  await expect(page.locator('[data-post="1"] article')).toContainText('hackathon');
  await page.locator('[data-post="1"] .open').scrollIntoViewIfNeeded();
  await openPost(page);
  const thread = page.getByRole('dialog', { name: s('fct.title'), exact: true }), row = thread.locator('.row', { hasText: 'Is there a team chat already?' });
  await expect(row).toBeVisible();
  await page.waitForTimeout(1200); // at rest
  const name = `swipe-${info.project.metadata.theme as string}`, b = (await row.boundingBox())!, x = b.x + 290, y = b.y + b.height / 2;
  await page.evaluate(() => {
    const dot = document.createElement('i');
    dot.id = 'finger'; dot.style.cssText = 'position:fixed;left:-17px;top:-17px;width:34px;height:34px;border-radius:50%;z-index:2147483647;background:rgba(128,128,128,.45);border:1.5px solid rgba(255,255,255,.8);box-sizing:border-box;pointer-events:none;opacity:0';
    document.body.append(dot);
  });
  const step = how === 'film' ? await held(page) : (ms: number) => page.waitForTimeout(ms);
  let down = false;
  for (const [i, dx] of SWIPE.entries()) {
    if (dx != null) { await page.mouse.move(x - dx, y); if (!down) { await page.mouse.down(); down = true; } }
    else if (down) { await page.mouse.up(); down = false; }
    await page.evaluate(([fx, fy, on]) => { const d = document.getElementById('finger')!; d.style.opacity = String(on); if (on) d.style.transform = `translate(${fx}px,${fy}px)`; }, [x - (dx ?? 0), y, dx == null ? 0 : 1]);
    if (how === 'film') await page.screenshot({ path: `e2e/results/motion/film/${name}/${String(i).padStart(3, '0')}.png` });
    await step(how === 'film' ? S : S / 2);
  }
  await expect(thread.locator('.to')).toContainText('Is there a team chat already?');
  if (how === 'film') return;
  await page.waitForTimeout(3000); // the recorder loses its last second or two
  const video = page.video();
  await page.close();
  await video?.saveAs(`e2e/results/motion/${name}.webm`);
});

// ---- a News story pulled down and let go: once short of closing (it springs back), once past it (it goes on down) ----
// The finger is a held mouse, a frame at a time, as in the swipe above (film/story/NNN.png, story.webm)
/** how far down the finger is at each frame; null: off the glass */
const PULL: (number | null)[] = [
  ...Array<null>(6).fill(null), 0, 0, ...Array.from({ length: 8 }, (_, i) => 70 * ease((i + 1) / 8)), 70, 70, ...Array<null>(14).fill(null),
  0, 0, ...Array.from({ length: 10 }, (_, i) => 220 * ease((i + 1) / 10)), 220, ...Array<null>(16).fill(null)];
for (const how of ['motion', 'film'] as const) test(`${how}: a story pulled down`, async ({ open, page, qa }, info) => {
  test.skip(info.project.name !== 'webkit-375-dark' || !process.env.PW_WS, 'one each (a story is dark in both themes), WebKit from the Linux image');
  test.slow();
  // the seed has no club news, so no circles: seven clubs say something an hour ago (his own is among them)
  qa.sql(`INSERT INTO posts (org_id, author_id, title, body, created_at)
    SELECT id, 1, 'Club news', 'Rehearsal moves to the Atrium this week, bring friends.', CAST(strftime('%s','now') AS INTEGER) - 3600 FROM orgs WHERE kind = 'club' AND official = 1 ORDER BY id LIMIT 7;
    INSERT OR IGNORE INTO subscriptions (user_id, org_id, created_at) SELECT 2, org_id, CAST(strftime('%s','now') AS INTEGER) FROM posts;`); // Ali's circles: clubs he follows
  await settled(await open('Ali', { platform: 'ios' }));
  await page.locator('.row.hscroll button.s:not(.more)').first().click();
  const story = page.locator('.st[role="dialog"]');
  await expect(story).toBeVisible();
  await page.waitForTimeout(1200); // at rest
  const name = 'story', x = 250, y = 300;
  await page.evaluate(() => {
    const dot = document.createElement('i');
    dot.id = 'finger'; dot.style.cssText = 'position:fixed;left:-17px;top:-17px;width:34px;height:34px;border-radius:50%;z-index:2147483647;background:rgba(128,128,128,.45);border:1.5px solid rgba(255,255,255,.8);box-sizing:border-box;pointer-events:none;opacity:0';
    document.body.append(dot);
  });
  const step = how === 'film' ? await held(page) : (ms: number) => page.waitForTimeout(ms);
  let down = false;
  for (const [i, dy] of PULL.entries()) {
    if (dy != null) { await page.mouse.move(x, y + dy); if (!down) { await page.mouse.down(); down = true; } }
    else if (down) { await page.mouse.up(); down = false; }
    await page.evaluate(([fx, fy, on]) => { const d = document.getElementById('finger')!; d.style.opacity = String(on); if (on) d.style.transform = `translate(${fx}px,${fy}px)`; }, [x, y + (dy ?? 0), dy == null ? 0 : 1]);
    if (how === 'film') await page.screenshot({ path: `e2e/results/motion/film/${name}/${String(i).padStart(3, '0')}.png`, scale: 'css' });
    await step(how === 'film' ? S : S / 2);
  }
  await expect(story).toHaveCount(0);
  if (how === 'film') return;
  await page.waitForTimeout(3000); // the recorder loses its last second or two
  const video = page.video();
  await page.close();
  await video?.saveAs(`e2e/results/motion/${name}.webm`);
});
