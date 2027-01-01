// KRI must take every tap from the Forum while its drop spreads and gathers, and cover it at rest; the map opens from the menu. CI keeps these pictures
// for review (the motion stopped at moments of its way, an answer on its way, the chat); the conversation is a fixture,
// never a student's question or an AI provider call.
import type { Page } from '@playwright/test';
import { test, expect, settled, mapItem, stopClock } from './fixtures';
import ru from '../src/lib/i18n/ru';
import { DOING } from '../src/lib/i18n/kri';

test.use({ qaArgs: ['--demo'] });
const tr = (k: keyof typeof ru) => ru[k] as string;
const reply = 'The library is on the second floor.';

const DOOR = '.sheet, .ground, .kri-drop, .kri-wake, .panel:has(> .stage)'; // the assistant's sheet, its ground, the drop and its second ripple (ui/drop.ts), the map
const MOMENTS = [0, 50, 100, 160, 240];

async function holdMotion(page: Page) {
  await page.evaluate((sel) => {
    const animate = Element.prototype.animate;
    Element.prototype.animate = function (frames, options) {
      const a = animate.call(this, frames, options);
      if (this.closest(sel)) a.pause();
      return a;
    };
  }, DOOR);
}

/** the opening's own animations (script-made, never a CSS loop) moved to `at` ms; null: to their end */
async function moveMotion(page: Page, at: number | null) {
  await page.evaluate(({ sel, at }) => {
    for (const a of document.getAnimations()) {
      if (a instanceof CSSAnimation || !(a.effect as KeyframeEffect).target?.closest(sel)) continue;
      if (at == null) a.finish(); else a.currentTime = at;
    }
  }, { sel: DOOR, at });
}
const finishMotion = (page: Page) => moveMotion(page, null);

for (const host of ['ios', 'android', 'standalone'] as const) for (const width of [375, 320]) {
  test(`KRI covers the Forum on ${host} at ${width}`, async ({ open, page, qa }, info) => {
    await page.setViewportSize({ width, height: width === 320 ? 568 : 812 });
    const theme = info.project.metadata.theme as string;
    await page.addInitScript(({ theme, standalone }) => {
      localStorage.setItem('kb-lang', 'ru');
      localStorage.setItem('kb-theme', theme);
      for (const k of ['kb-install', 'kb-open']) localStorage.setItem(k, '1');
      if (standalone) Object.defineProperty(navigator, 'standalone', { value: true });
    }, { theme, standalone: host === 'standalone' });

    let back: () => Promise<unknown>;
    if (host === 'standalone') {
      expect((await page.request.get(`${qa.url}/play-demo?k=qa-demo-code-for-a-plain-browser-0123456789`, { maxRedirects: 0 })).status()).toBe(303);
      // Bind the test cookie to qa.py's student Ali; a store reviewer is deliberately not a student and has no KRI.
      qa.sql('UPDATE web_sessions SET user_id = 2');
      const me = await (await page.request.get(`${qa.url}/api/me`)).json();
      for (const award of me.unlocked ?? []) {
        expect((await page.request.post(`${qa.url}/api/me/unlocked`, { headers: { 'X-KBTU': '1' }, data: award })).ok()).toBe(true);
      }
      // an award earned on this launch (e.g. the early bird) would cover the Forum: none are announced here
      await page.route(/\/api\/me(\?|$)/, async (r) => {
        const res = await r.fetch();
        await r.fulfill({ response: res, json: { ...(await res.json()), unlocked: [] } });
      });
      await page.clock.install({ time: (info.project.metadata.now as number) * 1000 });
      await page.goto(qa.url);
      back = () => page.getByRole('button', { name: tr('web.back'), exact: true }).click();
      await expect(page.getByRole('button', { name: 'Board games night', exact: true }).first()).toBeVisible();
      await page.locator('.toast').waitFor({ timeout: 5000 }).catch(() => {});
      await page.clock.fastForward(10_000);
      // the demo cookie's launch sheet ("sign in with KBTU") is modal: close it so the tab bar takes taps
      const launch = page.getByRole('dialog');
      if (await launch.first().waitFor({ timeout: 5000 }).then(() => true, () => false)) await back();
      await expect(launch).toHaveCount(0);
    } else {
      const p = await settled(await open('Ali', { platform: host }));
      back = p.back.press;
    }
    await page.bringToFront();
    await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
    await page.getByRole('navigation', { name: tr('nav.label') }).getByRole('button', { name: tr('tab.forum') }).click();
    const forum = page.locator('section[aria-hidden="false"]');
    await expect(forum.getByRole('article').first()).toBeVisible();
    // the answer waits for the picture of it on its way
    let answer!: () => void;
    const asked = new Promise<void>((r) => { answer = r; });
    await page.route('**/api/assistant/stream', async (r) => {
      await asked;
      const events = [{ type: 'step', step: 'thinking' }, { type: 'thought', ms: 2100 }, { type: 'done', answer: { text: reply, actions: [] } }];
      await r.fulfill({ contentType: 'text/event-stream', body: events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join('') });
    });
    await page.emulateMedia({ reducedMotion: 'no-preference' });
    await holdMotion(page);
    const sheet = page.getByRole('dialog', { name: tr('as.title'), exact: true });
    const ground = page.locator('.ground');
    const openKri = async () => {
      await page.getByRole('button', { name: tr('as.askAi'), exact: true }).click();
      await expect(sheet).toBeAttached();
      await expect.poll(() => page.evaluate(() => [...document.querySelectorAll('.sheet, .kri-drop')].flatMap((el) => el.getAnimations()).length)).toBeGreaterThan(0);
    };
    const covered = async (phase: string, moving = false) => {
      await expect(ground).toHaveCSS('background-color', theme === 'dark' ? 'rgb(0, 0, 0)' : 'rgb(242, 242, 247)');
      if (!moving) await expect(ground).toHaveCSS('opacity', '1'); // on its way the drop is the ground
      expect(await ground.boundingBox()).toEqual({ x: 0, y: 0, ...page.viewportSize()! });
      expect(await forum.evaluate((el) => {
        for (const x of [1, innerWidth / 2, innerWidth - 1]) for (const y of [1, innerHeight / 2, innerHeight - 1]) {
          if (el.contains(document.elementFromPoint(x, y))) return true;
        }
        return false;
      }), 'no tap reaches the Forum').toBe(false);
      await page.screenshot({ path: `e2e/results/assistant-forum/${host}-${width}-${theme}-${phase}.png` });
    };
    const frames = async (phase: string) => {
      for (const at of MOMENTS) {
        await moveMotion(page, at);
        await covered(`${phase}-${at}`, true);
      }
      await finishMotion(page);
    };
    await openKri();
    await frames('open');
    await sheet.getByPlaceholder(tr('as.ph')).fill('Where is the library?');
    await sheet.getByRole('button', { name: tr('cm.send'), exact: true }).click();
    await expect.poll(async () => DOING.ru.thinking.includes((await sheet.locator('.status .st').last().textContent()) ?? '')).toBe(true); // which of its words is chance
    await expect(sheet.locator('.q')).toHaveText('Where is the library?'); // my own message, on my side
    await covered('generating');
    answer();
    await expect(sheet.getByText(reply, { exact: true })).toBeVisible();
    // the status's cross-fade is held like the door's motion, and each fade is two animations in a row: ended till the old words are gone
    await expect(async () => {
      await finishMotion(page);
      await expect(sheet.locator('.status')).toHaveText(tr('as.thought').replace('{n}', '2'), { timeout: 500 });
    }).toPass();
    await expect(sheet.getByRole('button', { name: tr('cm.send'), exact: true })).toBeVisible(); // the stop square is the arrow again
    await covered('answer');
    await stopClock(page); // before Back: a held exit never fires onfinish, so the sweep must not either
    await back();
    await frames('close');
    await page.clock.resume();
    await expect(sheet).toHaveCount(0);
    await expect(ground).toHaveCount(0);
    // Closed by hand and ten minutes on (AGAIN), the conversation is over: the welcome again.
    await page.clock.fastForward('11:00');
    await openKri();
    await frames('reopen');
    await expect(sheet.locator('.q, .ans')).toHaveCount(0);
    await expect(sheet.locator('.sculpture canvas')).toBeVisible();
    await stopClock(page);
    await back();
    await frames('close-again');
    await page.clock.resume();
    await expect(sheet).toHaveCount(0);
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await openKri();
    await finishMotion(page);
    await covered('reduced-motion');
    await back();
    await finishMotion(page);
    await expect(sheet).toHaveCount(0);
    await expect(ground).toHaveCount(0);
    await expect(forum.getByRole('article').first()).toBeVisible();
  });
}

// six openings: the figure never stands as it did at the last one, and the first is always the compared pictures' own
test('the figure stands at another angle at each opening', async ({ open, page }, info) => {
  const p = await settled(await open('Ali'));
  const sheet = page.getByRole('dialog', { name: tr('as.title'), exact: true }), canvas = sheet.locator('.sculpture canvas');
  let before = '';
  for (let i = 1; i <= 6; i++) {
    await page.getByRole('button', { name: tr('as.askAi'), exact: true }).click();
    await expect(canvas).toBeVisible();
    await expect.poll(() => sheet.evaluate((el) => el.getAnimations().length)).toBe(0); // the quiet fade is over
    const now = await canvas.evaluate((c: HTMLCanvasElement) => c.toDataURL());
    expect(now === before, `opening ${i} is not the one before`).toBe(false);
    before = now;
    await page.screenshot({ path: `e2e/results/assistant-forum/pose-${info.project.metadata.theme}-${i}.png` });
    await p.back.press();
    await expect(sheet).toHaveCount(0);
  }
});

// the map's opening and closing from the menu, stopped at moments of its way
test('the map opens from the menu and closes', async ({ open, page }, info) => {
  const theme = info.project.metadata.theme as string;
  await page.addInitScript((theme) => { localStorage.setItem('kb-lang', 'ru'); localStorage.setItem('kb-theme', theme); }, theme);
  const p = await settled(await open('Ali'));
  await page.route('**/api/map/rooms', (r) => r.fulfill({ json: { updated: '', rooms: {} } }));
  await page.bringToFront();
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  const item = await mapItem(page, tr('map.open'));
  await holdMotion(page);
  const floors = page.getByRole('group', { name: tr('map.floors') });
  const frames = async (phase: string) => {
    for (const at of MOMENTS) {
      await moveMotion(page, at);
      await page.screenshot({ path: `e2e/results/assistant-forum/map-${theme}-${phase}-${at}.png` });
    }
    await finishMotion(page);
  };
  await item.click();
  await frames('open');
  await expect(floors).toBeVisible();
  await p.back.press();
  await frames('close');
  await expect(floors).toHaveCount(0);
});
