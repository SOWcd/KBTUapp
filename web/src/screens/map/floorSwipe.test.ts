import { describe, expect, it, vi } from 'vitest';
import { liftFrames } from './floorSwipe';

vi.mock('../../ui/motion', () => ({ motion: () => ({ fast: 150 }) })); // its times come from the page's styles

const x = 187.5, y = 406;
const size = (k: Keyframe) => +/^scale\(([\d.]+)\)$/.exec(String(k.transform))![1]; // a scale alone: the building never travels

describe('the floor change', () => {
  it('up: the new floor settles from a hair nearer, the old one stands and dims', () => {
    const f = liftFrames(1, false, x, y, true);
    expect(size(f.come[0])).toBeGreaterThan(1);
    expect(size(f.come[0])).toBeLessThanOrEqual(1.05);
    expect(f.leave.every((k) => !('transform' in k))).toBe(true);
    expect(f.dim[1].opacity).toBeLessThan(1);
  });
  it('down: the top floor lifts off, the one below is in its place already', () => {
    const f = liftFrames(-1, false, x, y);
    expect(f.come.map(size)).toEqual([1, 1]);
    expect(size(f.leave[0])).toBe(1);
    expect(size(f.leave[1])).toBeGreaterThan(1);
  });
  it.each([1, -1])('the marks move with the picture about the middle and end where they stand (up: %d)', (up) => {
    const f = liftFrames(up, false, x, y), s = +f.marks[0].scale!, [tx, ty] = String(f.marks[0].translate).split(' ').map(parseFloat);
    expect(s).toBe(size(f.come[0]));
    expect(tx + s * x).toBeCloseTo(x);
    expect(ty + s * y).toBeCloseTo(y);
    expect(f.marks[1]).toMatchObject({ scale: '1', translate: '0px 0px', opacity: 1 });
    expect(f.leave.at(-1)!.opacity).toBe(0);
  });
  it.each([1, -1])('reduced motion: a fade, nothing changes size (up: %d)', (up) => {
    const f = liftFrames(up, true, x, y);
    expect([...f.come, ...f.leave.filter((k) => 'transform' in k)].map(size).every((s) => s === 1)).toBe(true);
    expect(f.dim[1].opacity).toBe(1);
  });
});
