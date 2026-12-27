// The policy gate, every frame: a cold start with an old policy goes from the splash to one whole screen, and accepting
// lifts it off a main screen that is already drawn. A recorder in the page notes each frame what is on the screen.
import type { Page } from '@playwright/test';
import { test, expect, reload } from './fixtures';

test.use({ qaArgs: ['--demo'], video: { mode: 'on', size: { width: 375, height: 812 } } });
const DEMO = 'qa-demo-code-for-a-plain-browser-0123456789', OLD = '2026-11-28', NOW = '2026-12-22', ALI = 2;
const ME = /\/api\/me(?:\?|$)/;

/** seen: what covers the screen; parts: the gate's own pieces (place in it, opacity); chrome: the bars and buttons under it */
type Frame = { at: number; seen: 'nothing' | 'splash' | 'gate' | 'waiting' | 'app'; top: number | null; opacity: number; parts: string; chrome: string };

async function record(page: Page) {
  await page.addInitScript(() => {
    localStorage.setItem('kb-lang', 'en');
    localStorage.setItem('kb-push-offered', '1');
    const frames: Frame[] = [];
    (window as unknown as { gateFrames: Frame[] }).gateFrames = frames;
    const alpha = (el: Element, top: Element | null) => {
      let o = 1;
      for (let e: Element | null = el; e && e !== top; e = e.parentElement) o *= Number(getComputedStyle(e).opacity);
      return o;
    };
    const box = (el: Element) => { const r = el.getBoundingClientRect(); return [r.x, r.y, r.width, r.height].map(Math.round); };
    const look = () => {
      const boot = document.getElementById('boot'), gate = document.querySelector('.gate[role=dialog]'), app = document.querySelector('main.app');
      const splash = boot && getComputedStyle(boot).display !== 'none' ? Number(getComputedStyle(boot).opacity) : 0;
      const hits = [0.15, 0.5, 0.97].map((y) => document.elementFromPoint(innerWidth / 2, innerHeight * y)); // (the splash takes no hits)
      const all = (sel: string) => hits.every((h) => h?.closest(sel));
      const at = gate ? box(gate)[1] : 0;
      const parts = !gate ? '' : [...gate.querySelectorAll('h1, .grp .tile, .grp .tt, .btn, .seal, .seal path')].map((el) => {
        const [x, y, w, h] = box(el);
        return `${el.tagName}.${(el.textContent ?? '').trim().slice(0, 16)} ${x},${y - at},${w},${h} ${alpha(el, gate).toFixed(2)} ${parseFloat(getComputedStyle(el).strokeDashoffset) || 0}`;
      }).join('\n');
      const chrome = !app ? '' : [...app.querySelectorAll('nav, .cap, header.bar, .toast, [role=dialog]:not(.gate)')]
        .filter((el) => getComputedStyle(el).visibility !== 'hidden')
        .map((el) => `${el.tagName}.${el.classList[0]} ${box(el)} ${alpha(el, null).toFixed(2)}`).join('\n');
      frames.push({ at: performance.now(), top: gate ? at : null, opacity: gate ? alpha(gate, null) : 0, parts, chrome,
        seen: splash > 0.99 ? 'splash' : !app ? 'nothing' : all('.gate') ? 'gate' : all('.waiting') ? 'waiting' : 'app' });
      requestAnimationFrame(look);
    };
    requestAnimationFrame(look);
  });
}
const frames = (page: Page) => page.evaluate(() => (window as unknown as { gateFrames: Frame[] }).gateFrames);
const now = (page: Page) => page.evaluate(() => performance.now());

/** the gate comes up whole, stays as it is, and lifts off a finished main screen */
async function through(page: Page) {
  const ok = page.locator('.gate .foot .btn').first();
  await expect(ok).toBeVisible();
  await page.waitForTimeout(2000); // whatever would still pop in has had its time
  const opening = await frames(page);
  expect.soft(opening.filter((f) => f.seen === 'app'), 'the main screen never shows before the policy').toEqual([]);
  const up = opening.filter((f) => f.seen === 'gate');
  expect.soft(up.length).toBeGreaterThan(20);
  expect.soft([...new Set(up.map((f) => `${f.top} ${f.opacity.toFixed(2)}`))], 'the gate covers the screen from its first frame').toEqual(['0 1.00']);
  expect.soft([...new Set(up.map((f) => f.parts))], 'text and buttons in the same frame, none moves or fades in').toHaveLength(1);

  await ok.click();
  const tapped = await now(page);
  await expect(page.locator('.gate')).toHaveCount(0);
  await page.waitForTimeout(500);
  const closing = (await frames(page)).filter((f) => f.at > tapped);
  const first = closing.findIndex((f) => f.top !== 0 || f.opacity < 1);
  const leaving = closing.slice(first), moving = leaving.filter((f) => f.top !== null);
  expect(moving.length, 'the step is a motion, not a cut').toBeGreaterThan(3);
  moving.forEach((f, i) => {
    expect.soft(f.opacity, 'glass never sits in a fading parent').toBe(1);
    if (i) expect.soft(f.top!, 'one way').toBeLessThanOrEqual(moving[i - 1].top!);
  });
  expect.soft(leaving[0].chrome).toContain('NAV');
  expect.soft([...new Set(leaving.map((f) => f.chrome))], 'the bars and buttons under it stand still').toHaveLength(1);
}

const oldPolicy = `UPDATE users SET policy_version = '${OLD}' WHERE id = ${ALI}; UPDATE students SET consent_version = '${OLD}' WHERE user_id = ${ALI};`;
const slowMe = (page: Page) => page.route(ME, async (route) => { await new Promise((r) => setTimeout(r, 900)); await route.continue(); });

test('Telegram, no copy on the phone: splash, whole gate, main screen', async ({ page, qa, open }) => {
  qa.sql(oldPolicy);
  await record(page);
  await slowMe(page);
  await open('Ali');
  await through(page);
});

test('Telegram, a copy kept under the old policy: the copy never shows first', async ({ page, qa, open }) => {
  await record(page);
  await open('Ali');
  await expect.poll(() => page.evaluate(() => Object.keys(localStorage).some((k) => k.endsWith('snapshot')))).toBe(true);
  qa.sql(oldPolicy);
  await page.addInitScript(({ OLD, NOW }) => {
    for (const k of Object.keys(localStorage)) if (k.endsWith('snapshot')) localStorage.setItem(k, localStorage.getItem(k)!.replaceAll(NOW, OLD));
  }, { OLD, NOW });
  await slowMe(page);
  await reload(page);
  await through(page);
});

test('a browser session: splash, whole gate, main screen', async ({ page, qa }, info) => {
  await record(page);
  await page.addInitScript((theme) => { localStorage.setItem('kb-theme', theme); localStorage.setItem('kb-open', '1'); }, info.project.metadata.theme as string);
  expect((await page.request.get(`${qa.url}/play-demo?k=${DEMO}`, { maxRedirects: 0 })).status()).toBe(303);
  // the cookie's session is Ali's (the demo account gets no lists): a student who accepted the policy before this one
  qa.sql(`UPDATE web_sessions SET user_id = ${ALI}`);
  const me = await (await page.request.get(`${qa.url}/api/me`, { headers: { 'X-KBTU': '1' } })).json();
  let accepted = false;
  const mine = () => ({ ...me, demo: false, consentNow: NOW, consentAccepted: accepted, unlocked: [], student: { studentId: '23B030000', firstName: 'Ali', lastName: 'N', course: 3, school: 'fit', consent: OLD, ...me.student, ms: true, manual: false } });
  await page.route(ME, async (route) => { await new Promise((r) => setTimeout(r, 900)); await route.fulfill({ json: mine() }); });
  await page.route('**/api/me/consent', (route) => { accepted = true; return route.fulfill({ json: mine() }); });
  await page.goto(qa.url);
  await through(page);
});

test('a failed check keeps asking and lets nobody past, a link opens after the yes', async ({ page, qa, open }) => {
  qa.sql(oldPolicy);
  await record(page);
  let since = 0; // longer than the client itself waits out a restart (api/client.ts RESTART)
  await page.route(ME, (route) => (Date.now() - (since ||= Date.now()) < 11_000 ? route.abort() : route.continue()));
  const ali = await open('Ali', { path: '/?startapp=ev_1' });
  ali.allow(/\/api\/me\b|ERR_FAILED/);
  await expect(page.locator('.gate')).toBeVisible({ timeout: 30_000 });
  const all = await frames(page);
  expect(all.filter((f) => f.seen === 'waiting').length, 'it says why it waits').toBeGreaterThan(0);
  expect(all.filter((f) => f.seen === 'app')).toEqual([]);
  const event = page.getByRole('dialog').filter({ hasText: 'Atrium' });
  await page.waitForTimeout(1500);
  await expect(event).toHaveCount(0);
  await page.locator('.gate .foot .btn').first().click();
  await expect(page.locator('.gate')).toHaveCount(0);
  await expect(event).toBeVisible();
});

test('accepted already: the copy opens at once, before the server answers', async ({ page, open }) => {
  await record(page);
  await open('Ali');
  await expect.poll(() => page.evaluate(() => Object.keys(localStorage).some((k) => k.endsWith('snapshot')))).toBe(true);
  let release!: () => void;
  const held = new Promise<void>((r) => { release = r; });
  await page.route(ME, async (route) => { await held; await route.continue(); });
  await reload(page);
  await expect(page.getByRole('button', { name: 'Board games night', exact: true }).first()).toBeVisible();
  expect([...new Set((await frames(page)).map((f) => f.seen))].filter((s) => s !== 'nothing'), 'no splash, no gate').toEqual(['app']);
  release();
});
