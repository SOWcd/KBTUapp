// How sharp the campus map stays while it moves, frame by frame in real time (not the held clock of map-motion.spec.ts:
// tiles arrive on their own time). Chromium as an Android phone at 3x, CPU not slowed (the frames are the compositor's
// own, CDP's screencast). Run by the `map-motion` workflow (what: ["sharp"]) on main's code and the branch's:
//   xvfb-run -a npx playwright test -c sheet-open.config.ts map-sharp --project=android-375-light --repeat-each=1
// Each move: its frames (e2e/results/motion/sharp/<move>/NNNN_<ms>.jpg, ms after the tap) and one line MAPSHARP with
//   first:   ms from the tap to the first frame on screen that differs from the old one
//   double:  ms the still picture of the floor left is half seen over the new one (.was between 3% and 97%)
//   scaled:  ms the plan is drawn scaled (the canvas' transform is not 1)
//   soft:    floor moves: ms a frame on screen, no longer the old one, is under 93% of the final frame's edge energy
//   mapSoft: ms the map's own canvas (a square in its middle) is under 93% of its final edge energy once every move is over
//   mapTail: ms from the end of every move (camera, animations) until the map's canvas stops changing
//   cam, moved: ms the camera moved; ms from the tap until camera and animations stood
//   final:   ms from the tap to the last frame on screen that changed; tiles, lastTile: fetched after the tap, the last one's ms
// cold: every tile 150 ms away (routed: the browser's cache is off for it); warm: the move once before, filmed the second time.
import type { Page } from '@playwright/test';
import { mkdirSync, writeFileSync } from 'node:fs';
import { test, settled, expect, type Phone } from './fixtures';
import { MOVES, toMap } from './map-moves';
import ru from '../src/lib/i18n/ru';

test.use({ deviceScaleFactor: 3 });
const s = (k: keyof typeof ru) => ru[k] as string;
const rail = (page: Page, floor: number) => page.getByRole('group', { name: s('map.floors') }).first().locator('button').nth(floor);
const centre = { x: 187, y: 430 };
const dbl = async (page: Page) => { await page.mouse.click(centre.x, centre.y); await page.waitForTimeout(120); await page.mouse.click(centre.x, centre.y); };
const byName = (n: string) => MOVES.find((m) => m.name === n)!;

type Move = { name: string; ready: (p: Phone) => Promise<void>; move: (p: Phone) => Promise<void>; undo?: (p: Phone) => Promise<void>; floor?: boolean };
const SHARP: Move[] = [
  { name: 'floor-up', ready: toMap, move: ({ page }) => rail(page, 2).click(), undo: ({ page }) => rail(page, 1).click(), floor: true },
  { name: 'floor-down', ready: toMap, move: ({ page }) => rail(page, 0).click(), undo: ({ page }) => rail(page, 1).click(), floor: true },
  { name: 'three-taps', ready: toMap, floor: true, undo: ({ page }) => rail(page, 1).click(),
    move: async ({ page }) => { for (const f of [0, 1, 2]) { await rail(page, f).click(); await page.waitForTimeout(250); } } },
  { name: 'zoom-in', ready: toMap, move: ({ page }) => dbl(page), undo: ({ page }) => dbl(page) },
  { name: 'zoom-out', ready: async (p) => { await toMap(p); await dbl(p.page); await p.page.waitForTimeout(1500); }, move: ({ page }) => dbl(page), undo: ({ page }) => dbl(page) },
  { ...byName('h-room-found'), name: 'fly-to-room', floor: true },
  { ...byName('m-step-next'), name: 'route-next', floor: true },
];

for (const cold of [true, false]) for (const m of SHARP) {
  if (!cold && !m.undo) continue;
  const name = `${m.name}-${cold ? 'cold' : 'warm'}`;
  test(`map sharp: ${name}`, async ({ page, open }) => {
    test.setTimeout(150_000);
    if (cold) await page.route(/\/map\/.+\.webp$/, async (r) => { await new Promise((ok) => setTimeout(ok, 150)); await r.continue(); });
    const p = await settled(await open('Ali', { beforeOpen: (pg) => pg.addInitScript(() => {
      // the map's own picture read back each frame (below): WebGL keeps it only with this
      const g = HTMLCanvasElement.prototype.getContext as (this: HTMLCanvasElement, t: string, o?: object) => RenderingContext | null;
      (HTMLCanvasElement.prototype as unknown as { getContext: typeof g }).getContext = function (t, o) { return g.call(this, t, /^webgl/.test(t) ? { ...o, preserveDrawingBuffer: true } : o); };
    }) }));
    p.allow(/\/api\/map\/rooms|Failed to load resource/); // no free rooms on the test server
    const cdp = await page.context().newCDPSession(page);
    await cdp.send('Emulation.setCPUThrottlingRate', { rate: 1 });
    await page.bringToFront();
    await m.ready(p);
    if (!cold) { await m.move(p); await page.waitForTimeout(2000); await m.undo!(p); await page.waitForTimeout(2000); }
    await page.waitForTimeout(800);
    const tiles: number[] = [];
    page.on('requestfinished', (r) => { if (/\/map\/.+\.webp$/.test(r.url())) tiles.push(Date.now()); });
    // what the page does each frame: the still picture's opacity, the plan's scale, the camera, running animations,
    // and the map's own picture (a square in the middle of its canvas): its edge energy and, at the end, its change
    await page.evaluate(() => {
      type F = { t: number; was: number; sc: number; cam: string; anim: number; edge: number; d?: number };
      const w = window as unknown as { __sharp: F[]; __stop: boolean; __greys: Float32Array[] };
      w.__sharp = []; w.__greys = []; w.__stop = false;
      const N = 360, c = new OffscreenCanvas(N, N), g = c.getContext('2d', { willReadFrequently: true })!;
      const frame = () => {
        const was = document.querySelector<HTMLElement>('.was'), cv = document.querySelector<HTMLCanvasElement>('.maplibregl-canvas'), first = document.querySelector<HTMLElement>('.first');
        const tf = cv ? getComputedStyle(cv).transform : 'none', sc = tf === 'none' ? 1 : new DOMMatrix(tf).a;
        const anim = document.getAnimations().filter((a) => a.playState === 'running' && Number.isFinite(Number(a.effect?.getComputedTiming().endTime))).length;
        let edge = 0;
        if (cv) {
          g.clearRect(0, 0, N, N); g.drawImage(cv, (cv.width - N) / 2, (cv.height - N) / 2, N, N, 0, 0, N, N);
          const { data } = g.getImageData(0, 0, N, N), v = new Float32Array(N * N);
          for (let i = 0; i < v.length; i++) v[i] = (data[i * 4] * 0.3 + data[i * 4 + 1] * 0.59 + data[i * 4 + 2] * 0.11) * data[i * 4 + 3] / 255;
          for (let i = N; i < v.length; i++) edge += Math.abs(v[i] - v[i - 1]) + Math.abs(v[i] - v[i - N]);
          edge /= v.length; w.__greys.push(v);
        }
        w.__sharp.push({ t: Date.now(), was: !was || was.hidden ? -1 : +getComputedStyle(was).opacity, sc, cam: first?.style.transform ?? '', anim, edge });
        if (!w.__stop) requestAnimationFrame(frame);
      };
      requestAnimationFrame(frame);
    });
    const shots: { t: number; data: string }[] = [];
    cdp.on('Page.screencastFrame', (f) => { shots.push({ t: f.metadata.timestamp! * 1000, data: f.data }); void cdp.send('Page.screencastFrameAck', { sessionId: f.sessionId }).catch(() => {}); });
    await cdp.send('Page.startScreencast', { format: 'jpeg', quality: 90, maxWidth: 1125, maxHeight: 2436, everyNthFrame: 1 });
    await page.waitForTimeout(400);
    const t0 = await page.evaluate(() => Date.now()), n0 = Date.now(); // the page's clock (settled() installed a fake one) and ours
    await m.move(p);
    await page.waitForTimeout(cold ? 3000 : 2200);
    await cdp.send('Page.stopScreencast');
    const probe = await page.evaluate(() => {
      const w = window as unknown as { __sharp: { t: number; d?: number; edge: number }[]; __stop: boolean; __greys: Float32Array[] };
      w.__stop = true;
      const last = w.__greys.at(-1)!;
      w.__sharp.forEach((f, i) => { const v = w.__greys[i]; if (!v) return; let s = 0; for (let j = 0; j < v.length; j += 2) s += Math.abs(v[j] - last[j]); f.d = s / (v.length / 2); });
      return { frames: w.__sharp as { t: number; was: number; sc: number; cam: string; anim: number; edge: number; d: number }[] };
    });
    expect(shots.length, 'the screencast sent frames').toBeGreaterThan(5);

    const dir = `e2e/results/motion/sharp/${name}`;
    mkdirSync(dir, { recursive: true });
    const film = shots.filter((f) => f.t >= n0 - 300);
    film.forEach((f, i) => writeFileSync(`${dir}/${String(i).padStart(4, '0')}_${Math.round(f.t - n0)}.jpg`, Buffer.from(f.data, 'base64')));

    // each frame against the first (the old picture) and the last (settled): mean grey difference, and its edge energy
    const a = await page.context().newPage();
    const px = await a.evaluate(async (datas) => {
      const grey = async (d: string) => {
        const im = new Image(); im.src = `data:image/jpeg;base64,${d}`; await im.decode();
        const c = new OffscreenCanvas(im.width, im.height), g = c.getContext('2d')!; g.drawImage(im, 0, 0);
        const y0 = Math.round(im.height * 0.15), y1 = Math.round(im.height * 0.8), { data } = g.getImageData(0, y0, im.width, y1 - y0);
        const out = new Float32Array(data.length / 4); for (let i = 0; i < out.length; i++) out[i] = data[i * 4] * 0.3 + data[i * 4 + 1] * 0.59 + data[i * 4 + 2] * 0.11;
        return { v: out, w: im.width };
      };
      const first = await grey(datas[0]), last = await grey(datas[datas.length - 1]);
      const diff = (p: Float32Array, q: Float32Array) => { let s = 0; for (let i = 0; i < p.length; i += 3) s += Math.abs(p[i] - q[i]); return s / (p.length / 3); };
      const edge = ({ v, w }: { v: Float32Array; w: number }) => { let s = 0, n = 0; for (let i = w; i < v.length - 1; i += 2) { s += Math.abs(v[i] - v[i - 1]) + Math.abs(v[i] - v[i - w]); n++; } return s / n; };
      const e1 = edge(last), out: { dS: number; dE: number; sharp: number }[] = [];
      for (const d of datas) { const f = await grey(d); out.push({ dS: diff(f.v, first.v), dE: diff(f.v, last.v), sharp: edge(f) / e1 }); }
      return out;
    }, film.map((f) => f.data));
    await a.close();

    const rel = (t: number) => Math.round(t - n0), relP = (t: number) => Math.round(t - t0), dur = (i: number) => (film[i + 1]?.t ?? film[i].t + 16) - film[i].t;
    const eps = 0.35;
    let final = 0; for (let i = film.length - 1; i > 0; i--) if (px[i].dE > eps || px[i - 1].dE > eps) { final = rel(film[i].t); break; }
    const firstAt = film.findIndex((f, i) => f.t > n0 && px[i].dS > eps), first = firstAt < 0 ? 0 : rel(film[firstAt].t); // the tap's first visible answer on the map
    let soft = 0; if (m.floor) film.forEach((_, i) => { if (film[i].t > n0 && px[i].dS > eps && px[i].dE > eps && px[i].sharp < 0.93) soft += dur(i); });
    const pf = probe.frames.filter((f) => f.t >= t0), span = (on: (f: (typeof pf)[number]) => boolean) => {
      let ms = 0; pf.forEach((f, i) => { if (on(f) && pf[i + 1]) ms += pf[i + 1].t - f.t; }); return Math.round(ms);
    };
    const camAt = pf.filter((f, i) => i > 0 && f.cam !== pf[i - 1].cam).map((f) => f.t), animEnd = Math.max(t0, ...pf.filter((f) => f.anim > 0).map((f) => f.t));
    const moved = Math.max(animEnd, camAt.at(-1) ?? t0), e1 = pf.at(-1)!.edge;
    // the map's picture: the last frame it still changed, and how long it was under 93% of its final edge energy once the camera stood
    let mapFinal = t0; for (let i = pf.length - 1; i > 0; i--) if (pf[i].d > eps || pf[i - 1].d > eps) { mapFinal = pf[i].t; break; }
    const row = { move: name, first, double: span((f) => f.was > 0.03 && f.was < 0.97), scaled: span((f) => Math.abs(f.sc - 1) > 0.002), soft: Math.round(soft),
      mapSoft: span((f) => f.t >= moved && f.edge < 0.93 * e1), mapTail: Math.max(0, relP(mapFinal) - relP(moved)),
      cam: camAt.length ? Math.round(camAt.at(-1)! - camAt[0]) : 0, moved: relP(moved), final, tiles: tiles.filter((t) => t > n0).length,
      lastTile: Math.max(0, ...tiles.filter((t) => t > n0).map(rel)), frames: film.length, rafs: pf.length };
    console.log(`MAPSHARP ${JSON.stringify(row)}`);
    writeFileSync(`${dir}/frames.csv`, ['ms,dS,dE,sharp', ...film.map((f, i) => `${rel(f.t)},${px[i].dS.toFixed(2)},${px[i].dE.toFixed(2)},${px[i].sharp.toFixed(3)}`)].join('\n'));
    writeFileSync(`${dir}/probe.json`, JSON.stringify({ t0, n0, tiles: tiles.map(rel), frames: probe.frames.map(({ t, was, sc, anim, edge, d }) => ({ t: t - t0, was, sc, anim, edge, d })), row }));
  });
}
