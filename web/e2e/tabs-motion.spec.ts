// A switch of tab, measured and filmed (CI's artifact `motion-*`, e2e/results/motion/tabs; nothing is compared but the
// list's place): the Afisha and the Forum there and back, from the middle of both lists, the other tabs, a finger
// dragged along the bar, the first tap after the app opens.
//  - film: every 20 ms of the page's own time one picture (e2e/film.ts) and what stands where in it: each page's
//    opacity, the pill, the capsule's word, the plus. `dark`: ms with no page on the screen; `both`: ms with two.
//  - pace: Chromium, the CPU 4x slower, in real time, recorded: the frames made in the switch's first 700 ms against a
//    60 Hz screen's, its long tasks, the tap's time to the next picture, what shifted (a TABS line in the log).
// Its own CI parts (SHELL_MOTION), one worker for the pace: a busy machine drops frames.
import { mkdirSync, writeFileSync } from 'node:fs';
import { test, expect, settled, type Phone } from './fixtures';
import { held } from './film';
import ru from '../src/lib/i18n/ru';

const s = (k: keyof typeof ru) => ru[k] as string;
const OUT = 'e2e/results/motion/tabs';
const STEP = 20, FRAMES = 34;

test.use({ viewport: { width: 375, height: 812 }, deviceScaleFactor: 2, reducedMotion: 'no-preference', video: { mode: 'on', size: { width: 375, height: 812 } } });

type P = Phone['page'];
type Key = 'tab.afisha' | 'tab.forum' | 'page.clubs' | 'tab.profile';
type Clip = {
  name: string; ready?: (page: P) => Promise<void>; move: (page: P) => Promise<void>;
  /** the rest of a finger's path: frame by frame in a film, in real time in a pace */
  at?: (page: P, frame: number) => Promise<void>;
  /** tapped as soon as the bar is there: nothing warmed, nothing built ahead (a pace alone) */
  cold?: boolean; quiet?: boolean;
  /** both lists stand where they were left, after the switch too */
  kept?: boolean;
};

const tab = (page: P, key: Key) => page.getByRole('navigation', { name: s('nav.label') }).getByRole('button', { name: new RegExp(`^${s(key)}`) });
const rest = (page: P, ms = 900) => page.waitForTimeout(ms);
const go = async (page: P, key: Key) => { await tab(page, key).click(); await rest(page); };
// a tap as a finger makes it: down, 80 ms on the tab, up (a film lets go at its fourth picture, a pace 80 ms on)
const HOLD = 80;
const tap = (key: Key): Pick<Clip, 'move' | 'at'> => ({
  move: async (page) => { const [x, y] = await mid(page, key); await page.mouse.move(x, y); await page.mouse.down(); },
  at: async (page, i) => { if (i === HOLD / STEP) await page.mouse.up(); },
});
const scroller = (page: P) => page.locator('section.tab.on .page.scroll').first();
// into the middle of the list, as far as it goes
// by way of 350, as a finger goes: a day jumped over keeps its placeholder height (List.svelte .day) and moves the place later
const deep = async (page: P) => { for (const y of [350, 700]) { await scroller(page).evaluate((el, y) => { el.scrollTop = y; }, y); await rest(page, 400); } };
const mid = async (page: P, key: Key) => { const b = (await tab(page, key).boundingBox())!; return [b.x + b.width / 2, b.y + b.height / 2] as const; };

const CLIPS: Clip[] = [
  { name: 'a-afisha-forum', ready: async (page) => { await go(page, 'tab.forum'); await go(page, 'tab.afisha'); }, ...tap('tab.forum'), quiet: true },
  { name: 'b-forum-afisha', ready: (page) => go(page, 'tab.forum'), ...tap('tab.afisha') },
  { name: 'c-deep-afisha-forum', ready: async (page) => { await go(page, 'tab.forum'); await deep(page); await go(page, 'tab.afisha'); await deep(page); }, ...tap('tab.forum'), kept: true },
  { name: 'd-deep-forum-afisha', ready: async (page) => { await deep(page); await go(page, 'tab.forum'); await deep(page); }, ...tap('tab.afisha'), kept: true },
  { name: 'e-afisha-clubs', ready: async (page) => { await go(page, 'page.clubs'); await go(page, 'tab.afisha'); }, ...tap('page.clubs') },
  { name: 'f-clubs-profile', ready: async (page) => { await go(page, 'tab.profile'); await go(page, 'page.clubs'); }, ...tap('tab.profile') },
  { name: 'g-profile-afisha', ready: (page) => go(page, 'tab.profile'), ...tap('tab.afisha') },
  // a finger down on the Afisha, along the bar to the Forum, let go there (the mouse stands in for it)
  { name: 'h-drag-forum', ready: async (page) => { await go(page, 'tab.forum'); await go(page, 'tab.afisha'); },
    move: async (page) => { const [x, y] = await mid(page, 'tab.afisha'); await page.mouse.move(x, y); await page.mouse.down(); },
    at: async (page, i) => {
      const [a, y] = await mid(page, 'tab.afisha'), [b] = await mid(page, 'tab.forum');
      if (i >= 1 && i <= 6) await page.mouse.move(a + (b - a) * (i / 6), y);
      if (i === 8) await page.mouse.up();
    } },
  { name: 'i-cold-forum', cold: true, ...tap('tab.forum') },
];

async function stage({ open, page }: { open: (who: 'Ali', o?: { platform: 'ios' }) => Promise<Phone>; page: P }, clip: Clip) {
  const p = await open('Ali', { platform: 'ios' });
  if (clip.cold) { await expect(tab(page, 'tab.forum')).toBeVisible(); return; }
  await settled(p);
  await rest(page, 2600); // the launch's own work, the tabs built ahead in their idle moments
  await clip.ready?.(page);
  await rest(page, 600);
}

// what stands where, with no layout forced beyond the frame's own
const look = (page: P) => page.evaluate(() => {
  const q = (sel: string) => document.querySelector<HTMLElement>(sel);
  const op = (el: Element | null) => (el ? Math.round(Number(getComputedStyle(el).opacity) * 100) / 100 : null);
  const box = (el: Element | null) => { const r = el?.getBoundingClientRect(); return r ? [Math.round(r.x * 10) / 10, Math.round(r.y * 10) / 10, Math.round(r.width * 10) / 10] : null; };
  return {
    tabs: [...document.querySelectorAll('section.tab')].map(op),
    lens: box(q('nav .lens')), cap: box(q('.cap')), word: q('.cap .ttl:not(.old)')?.textContent ?? '',
    plus: [op(q('.plus')), box(q('.plus .fab'))], top: q('section.tab.on .page.scroll')?.scrollTop ?? null,
  };
});
type Look = Awaited<ReturnType<typeof look>>;
const sum = (name: string, looks: Look[]) => {
  const shown = looks.map((l) => l.tabs.filter((o) => (o ?? 0) > 0.05).length), best = looks.map((l) => Math.max(0, ...l.tabs.map((o) => o ?? 0)));
  const still = (get: (l: Look) => unknown) => { let i = looks.length - 1; const end = JSON.stringify(get(looks[i])); while (i > 0 && JSON.stringify(get(looks[i - 1])) === end) i--; return i * STEP; };
  return { clip: name, darkMs: best.filter((o) => o < 0.5).length * STEP, bothMs: shown.filter((n) => n > 1).length * STEP, lowest: Math.min(...best),
    pageMs: still((l) => l.tabs), pillMs: still((l) => l.lens), capMs: still((l) => l.cap), plusMs: still((l) => l.plus) };
};

async function film(page: P, clip: Clip, dir: string, frames = FRAMES) {
  const step = await held(page), looks: Look[] = [];
  await clip.move(page);
  for (let i = 0; i < frames; i++) {
    await clip.at?.(page, i);
    looks.push(await look(page));
    await page.screenshot({ path: `${dir}/${clip.name}/${String(i).padStart(2, '0')}.png`, scale: 'css' });
    await step(STEP);
  }
  const line = sum(clip.name, looks);
  console.log(`TABS film ${dir.split('/').pop()} ${JSON.stringify(line)}`);
  writeFileSync(`${dir}/${clip.name}/looks.json`, JSON.stringify({ ...line, looks }));
}

const on = !!process.env.SHELL_MOTION && !!process.env.PW_WS;

for (const clip of CLIPS.filter((c) => !c.cold)) test(`film: tabs ${clip.name}`, async ({ open, page }, info) => {
  const name = info.project.name;
  test.skip(!on || !(name === 'webkit-375-dark' || name === 'chromium-375-dark'), 'films: WebKit and Chromium, dark');
  await stage({ open, page }, clip);
  await film(page, clip, `${OUT}/${name}`);
});

// reduced motion, power saving: the switch whole in its first picture, nothing left half-way
for (const how of ['calm', 'low'] as const) for (const clip of CLIPS.filter((c) => c.quiet)) test(`film ${how}: tabs ${clip.name}`, async ({ open, page }, info) => {
  test.skip(!on || info.project.name !== 'webkit-375-dark', 'one each, WebKit');
  if (how === 'calm') await page.emulateMedia({ reducedMotion: 'reduce' });
  else await page.addInitScript(() => { try { localStorage.setItem('kb-power', JSON.stringify({ mode: 'on', told: true })); } catch { /* blocked */ } });
  await stage({ open, page }, clip);
  await film(page, clip, `${OUT}/${how}`, 10);
});

// in real time, recorded (the first run's recording is kept)
for (const run of [1, 2, 3]) for (const clip of CLIPS) test(`pace ${run}: tabs ${clip.name}`, async ({ open, page }, info) => {
  test.skip(!on || info.project.name !== 'chromium-375-dark', 'Chromium alone can slow its CPU');
  // the recording's own clock: magenta at rest, white from the tap, green once it is over
  await page.addInitScript(() => addEventListener('DOMContentLoaded', () => {
    const dot = document.createElement('i');
    dot.id = 'clip-dot'; dot.style.cssText = 'position:fixed;left:2px;top:2px;width:8px;height:8px;z-index:2147483647;background:#f0f;pointer-events:none';
    document.body.append(dot);
  }));
  await stage({ open, page }, clip);
  const cdp = await page.context().newCDPSession(page);
  await cdp.send('Emulation.setCPUThrottlingRate', { rate: 4 });
  await cdp.send('Performance.enable');
  // the main thread's own account, in ms: script, style, layout and all its tasks (the rest is paint and the frame's upkeep)
  const spent = async () => Object.fromEntries((await cdp.send('Performance.getMetrics')).metrics.filter((m) => /^(Script|RecalcStyle|Layout|Task)Duration$/.test(m.name)).map((m) => [m.name.replace('Duration', ''), m.value * 1000]));
  await page.bringToFront();
  if (!clip.cold) await rest(page, 500);
  const before = clip.kept ? await page.locator('section.tab .page.scroll').evaluateAll((els) => els.map((el) => el.scrollTop)) : null;
  await page.evaluate(() => {
    const w = window as unknown as { __p: { gaps: number[]; long: number[]; ev: { n: string; ms: number; work: number }[]; shift: number; muts: number; what: Record<string, number>; stop?: boolean } };
    const p = (w.__p = { gaps: [], long: [], ev: [], shift: 0, muts: 0, what: {} } as typeof w.__p);
    let last = performance.now();
    const frame = (now: number) => { p.gaps.push(now - last); last = now; if (!p.stop) requestAnimationFrame(frame); };
    requestAnimationFrame(frame);
    const watch = (type: string, fn: (e: PerformanceEntry) => void, more = {}) => { try { new PerformanceObserver((l) => l.getEntries().forEach(fn)).observe({ type, ...more }); } catch { /* not in this engine */ } };
    watch('longtask', (e) => p.long.push(Math.round(e.duration)));
    watch('event', (e) => { const x = e as PerformanceEventTiming; if (/^(pointerdown|pointerup|click)$/.test(x.name)) p.ev.push({ n: x.name, ms: Math.round(x.duration), work: Math.round(x.processingEnd - x.processingStart) }); }, { durationThreshold: 16 });
    watch('layout-shift', (e) => { p.shift += (e as PerformanceEntry & { value: number }).value; });
    // what the pages themselves rewrite while they change places (a list built again, a row gone): nodes touched
    const mo = new MutationObserver((l) => { p.muts += l.length; for (const m of l) { const el = m.target instanceof Element ? m.target : m.target.parentElement, k = `${m.type} ${el?.closest('[class]')?.className ?? ''}`.slice(0, 80); p.what[k] = (p.what[k] ?? 0) + 1; } });
    document.querySelectorAll('section.tab').forEach((el) => mo.observe(el, { subtree: true, childList: true, characterData: true }));
    document.getElementById('clip-dot')!.style.background = '#fff';
  });
  const t0 = await spent();
  await clip.move(page);
  if (clip.at) for (let i = 0; i < 10; i++) { await clip.at(page, i); await page.waitForTimeout(STEP); }
  await page.waitForTimeout(700);
  const got = await page.evaluate(() => { const w = window as unknown as { __p: { gaps: number[]; long: number[]; ev: { n: string; ms: number; work: number }[]; shift: number; muts: number; what: Record<string, number>; stop?: boolean } }; w.__p.stop = true; document.getElementById('clip-dot')!.style.background = '#0f0'; return w.__p; });
  const t1 = await spent(), main = Object.fromEntries(Object.keys(t1).map((k) => [k.toLowerCase() + 'Ms', Math.round(t1[k] - t0[k])]));
  const gaps = got.gaps.slice(1);
  const pace = { clip: clip.name, run, frames: gaps.length, late: gaps.filter((g) => g > 25).length, over33: gaps.filter((g) => g > 33.4).length, worstMs: Math.round(Math.max(0, ...gaps) * 10) / 10,
    long: got.long, tapToPaintMs: Math.max(0, ...got.ev.map((e) => e.ms)), tapWorkMs: Math.max(0, ...got.ev.map((e) => e.work)), ev: got.ev, shift: Math.round(got.shift * 1000) / 1000, muts: got.muts, what: got.what, ...main };
  console.log(`TABS pace ${JSON.stringify(pace)}`);
  mkdirSync(`${OUT}/pace`, { recursive: true });
  writeFileSync(`${OUT}/pace/${clip.name}-${run}.json`, JSON.stringify(pace));
  // the one left and the one come back to both stand where they were
  if (before) expect(await page.locator('section.tab .page.scroll').evaluateAll((els) => els.map((el) => el.scrollTop)), 'a tab keeps its place in the list').toEqual(before);
  await page.waitForTimeout(1200);
  const video = run === 1 ? page.video() : null;
  await page.close();
  await video?.saveAs(`${OUT}/pace/${clip.name}.webm`);
});
