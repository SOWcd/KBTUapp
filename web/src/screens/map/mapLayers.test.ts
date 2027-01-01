import { expect, it, vi } from 'vitest';
import type { Map as GLMap, StyleSpecification } from 'maplibre-gl';
import { Interpolate, createPropertyExpression, latest } from '@maplibre/maplibre-gl-style-spec';
import { BANDS, FLOORS, FRAME, STEPS, ems, labelsOf, zoomFor } from '../../lib/mapgl';
import { wordKey } from '../../lib/map';
import ru from '../../lib/i18n/ru';
import kk from '../../lib/i18n/kk';
import en from '../../lib/i18n/en';
import rows from '../../assets/map/labels.json';
import boxes from '../../assets/map/boxes.json';
import { makeMap, pinData, mapErrorOnce, wireMap } from './mapLayers';

const { style } = vi.hoisted(() => ({ style: vi.fn() }));
vi.mock('maplibre-gl', () => ({
  Map: class {
    touchZoomRotate = { disableRotation() {} };
    constructor(options: { style: StyleSpecification }) { style(options.style); }
    once() {}
  },
}));

it('reports repeated tile errors and retry errors only once per map visit', () => {
  const handlers = new Map<string, () => void>();
  const report = vi.fn(), error = mapErrorOnce(report);
  const map = { on: (name: string, callback: () => void) => handlers.set(name, callback), once: vi.fn() };
  wireMap(map as unknown as GLMap, { first: {} as HTMLElement, follow: vi.fn(), rest: vi.fn(), tap: vi.fn(), ready: vi.fn(), error });
  expect(report).not.toHaveBeenCalled();
  handlers.get('error')!(); handlers.get('error')!(); error();
  expect(report).toHaveBeenCalledTimes(1);
  mapErrorOnce(report)();
  expect(report).toHaveBeenCalledTimes(2);
});

it('fades detail labels to zero before removing them from collision placement', () => {
  vi.stubGlobal('devicePixelRatio', 1);
  try {
    const fr = FRAME, view = { center: [0, 0] as [number, number], zoom: zoomFor(fr, 320) };
    makeMap({ container: {} as HTMLElement, fr, ver: 'kbtu', dark: false, cur: 1, view,
      constrain: (center, zoom) => ({ center, zoom }), words: { type: 'FeatureCollection', features: [] }, pins: pinData(fr, []), found: { type: 'FeatureCollection', features: [] } });
    const { layers } = style.mock.calls[0][0] as StyleSpecification;
    // a found room's light lies over the plan and under every word
    const ids = layers.map((l) => l.id);
    expect(ids.indexOf('foundFill')).toBeGreaterThan(ids.indexOf('plan'));
    expect(ids.indexOf('foundEdge')).toBeLessThan(ids.indexOf('words3'));
    for (const [i, width] of STEPS.entries()) {
      const layer = layers.find((l) => l.id === `nums${i}`);
      const minzoom = zoomFor(fr, width);
      expect(layer?.minzoom, `room numbers at ${width}px`).toBe(minzoom);
      if (i > 0 && layer?.type === 'symbol') {
        expect(layer.paint?.['text-opacity']).toEqual(['interpolate', ['linear'], ['zoom'], minzoom, 0, zoomFor(fr, width * 1.02), 1]);
      }
    }
  } finally {
    vi.unstubAllGlobals();
  }
});

// Our map, every floor, three languages, the plan from the smallest phone's opening view (320 px wide) to the closest
// zoom on a 375 px one (3000 px, mapCamera MAX): each label as MapLibre sizes it (symbol_size.ts: a tile of zoom z bakes
// the size at the stops round [z, z+1] and draws it between them) must stay inside its room, the free space round it
// read off the plan (boxes.json, by bands of half-height BANDS). Its box: the words' width by ems() (the app's own
// measure of Inter), by the em's height (taller than the ink); 5% leeway, as the numbers' steps allow (stepOf).
// A zone's name (tier 3) spans its block by its own sum and isn't checked; a label without a box can't be.
it('our map: no label crosses its room\'s walls at any zoom, and every readable one shows at the closest zoom', () => {
  vi.stubGlobal('devicePixelRatio', 1);
  try {
    makeMap({ container: {} as HTMLElement, fr: FRAME, ver: 'kbtu', dark: false, cur: 1, view: { center: [0, 0], zoom: 6 },
      constrain: (center, zoom) => ({ center, zoom }), words: { type: 'FeatureCollection', features: [] }, pins: pinData(FRAME, []), found: { type: 'FeatureCollection', features: [] } });
    type Expr = { kind: string; zoomStops: number[]; interpolationType: never; evaluate: (g: { zoom: number }, f?: unknown) => number };
    const expr = (v: unknown, spec: unknown, key: string) => {
      const r = createPropertyExpression(v, key, spec as never);
      if (r.result !== 'success') throw new Error(JSON.stringify(r.value));
      return r.value as unknown as Expr;
    };
    const layers = (style.mock.calls.at(-1)![0] as StyleSpecification).layers.filter((l) => /^(words|nums)\d/.test(l.id))
      .map((l) => l as unknown as { filter: unknown[]; minzoom?: number; layout: Record<string, unknown>; paint: Record<string, unknown> })
      .map((l) => ({ tier: l.filter[2] as number, min: l.minzoom ?? 0, size: expr(l.layout['text-size'], latest.layout_symbol['text-size'], 'layers.layout.text-size'),
        fade: expr(l.paint['text-opacity'] ?? 1, latest.paint_symbol['text-opacity'], 'layers.paint.text-opacity') }));
    const sizeAt = (e: Expr, zoom: number, f: unknown) => {
      if (e.kind !== 'composite') return e.evaluate({ zoom }, f);
      const st = e.zoomStops, z = Math.floor(zoom);
      let lo = 0; while (lo < st.length && st[lo] <= z) lo++;
      lo = Math.max(0, lo - 1);
      let up = lo; while (up < st.length && st[up] < z + 1) up++;
      up = Math.min(st.length - 1, up);
      const t = Math.min(1, Math.max(0, Interpolate.interpolationFactor(e.interpolationType, zoom, st[lo], st[up])));
      const a = e.evaluate({ zoom: st[lo] }, f), b = e.evaluate({ zoom: st[up] }, f);
      return a + (b - a) * t;
    };
    const CLOSEST = 3000, WIDTHS = Array.from({ length: 25 }, (_, i) => 320 * (CLOSEST / 320) ** (i / 24)), TOL = 1.05;
    const crossed: string[] = [], missing: string[] = [];
    let seen = 0, unboxed = 0;
    for (const [lang, dict] of Object.entries({ ru, kk, en })) for (const floor of FLOORS) {
      const drawn = (rows as unknown as Record<string, number[][]>)[floor], bx = (boxes as unknown as Record<string, number[][]>)[floor];
      for (const l of labelsOf(floor, false, (k) => ((dict as unknown as Record<string, string>)[wordKey(k)] ?? ru[wordKey(k)]) as string)) {
        if (l.tier === 3) continue;
        const box = bx[drawn.findIndex((r) => r[0] === l.u && r[1] === l.v)];
        const layer = layers.find((y) => y.tier === l.tier);
        const f = { type: 'Point', properties: l };
        const shown = (w: number) => !!layer && zoomFor(FRAME, w) >= layer.min && layer.fade.evaluate({ zoom: zoomFor(FRAME, w) }, f) > 0;
        if ((l.s * CLOSEST) / 1000 >= 6 && !shown(CLOSEST)) missing.push(`${lang} floor ${floor} "${l.t}"`);
        if (!box?.some(Boolean)) { unboxed++; continue; }
        for (const w of WIDTHS) {
          if (!shown(w)) continue;
          seen++;
          const px = sizeAt(layer!.size, zoomFor(FRAME, w), f), em = (px * 1000) / w, lines = l.t.split('\n');
          const wide = Math.max(...lines.map((t) => ems(t, l.space))) * em, half = (0.5 + 0.6 * (lines.length - 1)) * em;
          const inside = BANDS.some((h, i) => h * TOL >= half && (l.left ? box[i * 2 + 1] : 2 * Math.min(box[i * 2], box[i * 2 + 1])) * TOL >= wide);
          if (!inside) crossed.push(`${lang} floor ${floor} "${l.t.replace('\n', ' / ')}" at ${Math.round(w)} px: ${px.toFixed(1)} px`);
        }
      }
    }
    console.log(`map walls: ${seen} label views checked, ${crossed.length} cross a wall, ${missing.length} readable labels missing at the closest zoom, ${unboxed} without a box (not checked)`);
    expect(crossed).toEqual([]);
    expect(missing).toEqual([]);
  } finally {
    vi.unstubAllGlobals();
  }
});
