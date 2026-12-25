import { afterEach, describe, expect, it, vi } from 'vitest';
import { tapped } from './rise';

// no DOM here: an element is its box
const box = (left: number, top: number, width: number, height: number) => ({ left, top, width, height, right: left + width, bottom: top + height });
const el = (b: ReturnType<typeof box>, on = true, mark?: ReturnType<typeof box>) => ({ isConnected: on, getBoundingClientRect: () => b, querySelector: () => (mark ? { getBoundingClientRect: () => mark } : null) });
const go = (panel: ReturnType<typeof el>, from: ReturnType<typeof el>) => tapped(panel as unknown as HTMLElement, from as unknown as Element);
// where the cut's corner lands on the screen: the panel turns about its middle
function corner(p: ReturnType<typeof box>, f: { transform: string; clipPath: string }) {
  const [tx, ty, k] = f.transform.match(/-?[\d.]+(?:e-?\d+)?/g)!.map(Number), [y, , , x] = f.clipPath.match(/-?[\d.]+(?:e-?\d+)?/g)!.map(Number);
  return { left: p.left + p.width / 2 + k * (x - p.width / 2) + tx, top: p.top + p.height / 2 + k * (y - p.height / 2) + ty, k, x, y };
}

describe('rise', () => {
  afterEach(() => vi.unstubAllGlobals());
  const stub = () => { vi.stubGlobal('innerWidth', 375); vi.stubGlobal('innerHeight', 812); vi.stubGlobal('getComputedStyle', () => ({ borderTopLeftRadius: '24px' })); };

  it('starts the sheet on the tapped thing: its place, its width, its shape', () => {
    stub();
    const p = box(0, 58, 375, 754), s = box(16, 300, 343, 60);
    const f = go(el(p), el(s))!, at = corner(p, f);
    expect(at.left).toBeCloseTo(16); expect(at.top).toBeCloseTo(300);
    expect(at.k).toBeCloseTo(343 / 375);
    expect(f.clipPath).toBe(`inset(0px 0px ${754 - (375 * 60) / 343}px 0px round ${24 / at.k}px)`);
  });
  it('lays the marked part on the thing, its middle cut to the shape', () => {
    stub();
    const p = box(0, 0, 375, 812), m = box(16, 100, 343, 196), s = box(16, 200, 165, 198);
    const f = go(el(p, true, m), el(s))!, at = corner(p, f), w = (196 * 165) / 198;
    expect(at.left).toBeCloseTo(16); expect(at.top).toBeCloseTo(200);
    expect(at.k).toBeCloseTo(165 / w);
    expect(at.y).toBeCloseTo(100); expect(at.x).toBeCloseTo(16 + (343 - w) / 2);
  });
  it('is the plain way when the thing is gone, off the screen, or its part scrolled away', () => {
    stub();
    const p = box(0, 58, 375, 754);
    expect(go(el(p), el(box(16, 300, 343, 60), false))).toBeNull();
    expect(go(el(p), el(box(16, 900, 343, 60)))).toBeNull();
    expect(go(el(p), el(box(16, -80, 343, 60)))).toBeNull();
    expect(go(el(p, true, box(0, -200, 375, 211)), el(box(16, 300, 343, 60)))!.clipPath.startsWith('inset(0px 0px ')).toBe(true);
  });
});
