import { describe, expect, it } from 'vitest';
import { pickTurn, spring, turnFrames, TURN } from './turn';

const deg = (k: Keyframe) => +/rotateY\((-?[\d.]+)deg\)/.exec(String(k.transform))![1];

describe('the badge turn', () => {
  it('the spring starts at rest, ends exactly there, and overshoots a little', () => {
    for (const { zeta } of Object.values(TURN)) {
      const p = spring(zeta);
      expect(p[0]).toBe(0);
      expect(p.at(-1)).toBe(1);
      expect(p[1]).toBeLessThan(0.05); // no jump in the first frame
      expect(Math.max(...p)).toBeGreaterThan(1.02);
      expect(Math.max(...p)).toBeLessThan(1.12);
      expect(Math.abs(p.at(-2)! - 1)).toBeLessThan(0.01); // and none in the last
    }
  });

  it.each([true, false])('a turn (to the back: %s) rests on a side at both ends and swaps edge-on', (to) => {
    const f = turnFrames(to, 0.72, 44);
    expect(deg(f.card[0])).toBe(to ? 0 : 180);
    expect(deg(f.card.at(-1)!)).toBe(to ? 180 : 0);
    expect(f.edge).toBeGreaterThan(0.05);
    expect(f.edge).toBeLessThan(0.4);
    // the strap shows the same side at both ends, and is a line where it jumps
    expect(deg(f.hang[0])).toBe(0);
    expect(deg(f.hang.at(-1)!)).toBe(0);
    const jump = f.hang.filter((k) => k.offset === f.edge).map(deg);
    expect(jump.map(Math.abs)).toEqual([90, 90]);
    for (const set of [f.card, f.hang, f.shade, f.glint]) {
      const offs = set.map((k) => k.offset as number);
      expect(offs).toEqual([...offs].sort((a, b) => a - b));
      expect(offs[0]).toBe(0);
      expect(offs.at(-1)).toBe(1);
    }
    // no light left on either side at rest
    expect(f.shade[0].opacity).toBe(0);
    expect(f.shade.at(-1)!.opacity).toBe(0);
    expect(f.glint.at(-1)!.opacity).toBe(0);
  });

  it('an unknown turn is the default one', () => {
    expect(pickTurn('fold')).toBe('fold');
    expect(pickTurn('nope')).toBe('spring');
    expect(pickTurn(null)).toBe('spring');
  });
});
