import { expect, it, vi } from 'vitest';
import type { StyleSpecification } from 'maplibre-gl';
import { FRAMES, STEPS, zoomFor } from '../../lib/mapgl';
import { makeMap, pinData } from './mapLayers';

const { style } = vi.hoisted(() => ({ style: vi.fn() }));
vi.mock('maplibre-gl', () => ({
  Map: class {
    touchZoomRotate = { disableRotation() {} };
    constructor(options: { style: StyleSpecification }) { style(options.style); }
    once() {}
  },
}));

it('fades detail labels to zero before removing them from collision placement', () => {
  vi.stubGlobal('devicePixelRatio', 1);
  try {
    const fr = FRAMES.kbtu, view = { center: [0, 0] as [number, number], zoom: zoomFor(fr, 320) };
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
