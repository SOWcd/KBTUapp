import { expect, it, vi } from 'vitest';
import type { Map as GLMap, StyleSpecification } from 'maplibre-gl';
import { FRAME, STEPS, zoomFor } from '../../lib/mapgl';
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
