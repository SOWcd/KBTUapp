import { describe, expect, it } from 'vitest';
import { liftFrames } from './floorSwipe';

const W = 375, H = 812, x = W / 2, y = H / 2;
const move = (k: Keyframe) => { const m = /translate\(0px, (-?[\d.e-]+)px\) scale\(([\d.]+)\)/.exec(String(k.transform))!; return { dy: +m[1], s: +m[2] }; };

describe('the floor lift', () => {
  it.each([1, -1])('a storey leaves and the next arrives, plain to see, the way it went (up: %d)', (up) => {
    const f = liftFrames(up, false, x, y, H);
    const come = move(f.come[0]), gone = move(f.leave.at(-1)!);
    // going up the new floor comes down from above, nearer; the one left sinks below, smaller. Down: the other way
    expect(Math.sign(come.dy)).toBe(-up);
    expect(Math.sign(gone.dy)).toBe(up);
    expect(Math.sign(come.s - 1)).toBe(up);
    expect(Math.sign(gone.s - 1)).toBe(-up);
    // big enough to be seen on a phone: a fifth of its size and a tenth of the screen's height at least
    for (const m of [come, gone]) { expect(Math.abs(m.s - 1)).toBeGreaterThanOrEqual(0.2); expect(Math.abs(m.dy)).toBeGreaterThanOrEqual(0.1 * H); }
    expect(f.timing.duration).toBeGreaterThanOrEqual(500);
  });

  it.each([1, -1])('every part ends exactly where it stands, and they move as one (up: %d)', (up) => {
    const k = 0.6, f = liftFrames(up, false, x, y, H, k);
    expect(move(f.come.at(-1)!)).toEqual({ dy: 0, s: 1 });
    expect(move(f.img.at(-1)!)).toEqual({ dy: 0, s: 1 });
    expect(f.marks.at(-1)).toMatchObject({ scale: '1', translate: '0px 0px', opacity: 1 });
    expect(f.come.at(-1)!.opacity).toBe(1);
    expect(f.leave.at(-1)!.opacity).toBe(0);
    // the picture moves in its own units: the same height on the screen as the canvas
    expect(move(f.img[0]).dy * k).toBeCloseTo(move(f.come[0]).dy);
    expect(move(f.img[0]).s).toBe(move(f.come[0]).s);
    // the marks scale about the screen's middle and travel the same height: the middle lands where the canvas puts it
    const s = +f.marks[0].scale!, [tx, ty] = String(f.marks[0].translate).split(' ').map(parseFloat);
    expect(tx + s * x).toBeCloseTo(x);
    expect(ty + s * y).toBeCloseTo(y + move(f.come[0]).dy);
  });
});
