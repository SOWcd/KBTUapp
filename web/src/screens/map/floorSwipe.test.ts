import { describe, expect, it, vi } from 'vitest';
import { liftFrames } from './floorSwipe';

vi.mock('../../ui/motion', () => ({ motion: () => ({ fast: 120 }) })); // its times come from the page's styles

describe('the floor change', () => {
  it.each([false, true])('a short fade, nothing scaled or moved (reduced motion: %s)', (quiet) => {
    const f = liftFrames(quiet);
    expect(f.timing.duration).toBeLessThanOrEqual(200);
    for (const k of [...f.leave, ...f.marks]) expect(Object.keys(k)).toEqual(['opacity']);
    expect(f.leave.map((k) => k.opacity)).toEqual([1, 0]);
    expect(f.marks.map((k) => k.opacity)).toEqual([0, 1]);
  });
});
