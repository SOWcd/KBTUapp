import { afterEach, describe, expect, it, vi } from 'vitest';
import { curve, tapped, way, type Start } from './rise';

// no DOM here: an element is its box
const box = (left: number, top: number, width: number, height: number) => ({ left, top, width, height, right: left + width, bottom: top + height });
type Box = ReturnType<typeof box>;
const kid = (b: Box) => ({ offsetLeft: b.left, offsetTop: b.top, offsetWidth: b.width, offsetHeight: b.height });
const el = (b: Box, on = true, mark?: Box, children: Box[] = []) => ({ isConnected: on, getBoundingClientRect: () => b, querySelector: () => (mark ? { getBoundingClientRect: () => mark } : null), children: children.map(kid) });
const go = (panel: ReturnType<typeof el>, from: ReturnType<typeof el>) => tapped(panel as unknown as HTMLElement, from as unknown as Element);
// a keyframe's `translate(x, y) scale(a, b)` about the middle of a box w by h, applied to a point of that box
function put(frame: Keyframe, w: number, h: number, x: number, y: number) {
  const [tx, ty, a, b] = String(frame.transform).match(/-?[\d.]+(?:e-?\d+)?/g)!.map(Number);
  return { x: w / 2 + tx + a * (x - w / 2), y: h / 2 + ty + b * (y - h / 2) };
}

describe('rise', () => {
  afterEach(() => vi.unstubAllGlobals());
  const stub = () => { vi.stubGlobal('innerWidth', 375); vi.stubGlobal('innerHeight', 812); };

  it('starts the sheet on the tapped thing: its place, its width, its shape', () => {
    stub();
    const g = go(el(box(0, 58, 375, 754)), el(box(16, 300, 343, 60)))!;
    expect(g).toMatchObject({ l: 16, t: 242, w: 343, h: 60, pw: 375, ph: 754 });
    expect(g.k).toBeCloseTo(343 / 375);
    expect(g.x).toBeCloseTo(16); expect(g.y).toBeCloseTo(242); // the sheet's own top left corner on the thing's
  });
  it('lays the marked part on the thing, its middle cut to the shape', () => {
    stub();
    const g = go(el(box(0, 0, 375, 812), true, box(16, 100, 343, 196)), el(box(16, 200, 165, 198)))!, w = (196 * 165) / 198;
    expect(g.k).toBeCloseTo(165 / w);
    // the part's middle strip (w wide, from 100 down) stands on the thing
    expect(g.x + g.k * (16 + (343 - w) / 2)).toBeCloseTo(16); expect(g.y + g.k * 100).toBeCloseTo(200);
  });
  it('is the plain way when the thing is gone, off the screen, or its part scrolled away', () => {
    stub();
    const p = box(0, 58, 375, 754);
    expect(go(el(p), el(box(16, 300, 343, 60), false))).toBeNull();
    expect(go(el(p), el(box(16, 900, 343, 60)))).toBeNull();
    expect(go(el(p), el(box(16, -80, 343, 60)))).toBeNull();
    expect(go(el(p, true, box(0, -200, 375, 211)), el(box(16, 300, 343, 60)))!.k).toBeCloseTo(343 / 375); // the sheet's top stands in
  });

  it('the panel is the cut and its children undo the stretch: the content only moves and grows whole', () => {
    const g: Start = { l: 16, t: 242, w: 343, h: 60, x: -40, y: 180, k: 0.8, pw: 375, ph: 754 }, c = box(10, 20, 355, 700);
    const [panel, child] = way(el(box(0, 58, 375, 754), true, undefined, [c]) as unknown as HTMLElement, g, (u) => ({ open: u, solid: 1 }));
    expect(panel).toHaveLength(child.length);
    // closed: the panel's box is the thing
    const a = put(panel[0], 375, 754, 0, 0), b = put(panel[0], 375, 754, 375, 754);
    expect(a.x).toBeCloseTo(16); expect(a.y).toBeCloseTo(242); expect(b.x - a.x).toBeCloseTo(343); expect(b.y - a.y).toBeCloseTo(60);
    // a point of the child, through the child's frame and then the panel's, at every step: where the content's own way puts it
    panel.forEach((f, i) => {
      const open = i / (panel.length - 1), mix = (from: number, to: number) => from + (to - from) * open;
      const inChild = put(child[i], c.width, c.height, 30, 50), at = put(f, 375, 754, c.left + inChild.x, c.top + inChild.y);
      expect(at.x).toBeCloseTo(mix(g.x, 0) + mix(g.k, 1) * (c.left + 30)); expect(at.y).toBeCloseTo(mix(g.y, 0) + mix(g.k, 1) * (c.top + 50));
    });
    // open: nothing is moved
    const p = put(panel.at(-1)!, 375, 754, 100, 100), q = put(child.at(-1)!, c.width, c.height, 30, 50);
    expect(p.x).toBeCloseTo(100); expect(p.y).toBeCloseTo(100); expect(q.x).toBeCloseTo(30); expect(q.y).toBeCloseTo(50);
  });
  it('reads the app\'s curve', () => {
    const line = curve('cubic-bezier(0, 0, 1, 1)'), spring = curve('cubic-bezier(.32, .72, 0, 1)');
    expect(line(0.3)).toBeCloseTo(0.3, 3);
    expect(spring(0)).toBeCloseTo(0, 3); expect(spring(1)).toBeCloseTo(1, 3);
    expect(spring(0.25)).toBeGreaterThan(0.5); // out fast, then it settles
    expect(curve('ease-out')(1)).toBeCloseTo(1, 3); // no numbers: the sheet's own
  });
});
