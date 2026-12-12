import { describe, expect, it } from 'vitest';
import { gameAccuracy } from './chessAccuracy';

describe('chess game accuracy', () => {
  it('uses the move player’s perspective and keeps unavailable colors empty', () => {
    expect(gameAccuracy([0])).toEqual([null, null]);
    expect(gameAccuracy([15, 79])).toEqual([100, null]);
    expect(gameAccuracy([15, 100, 0])).toEqual([100, 100]);
  });

  it('caps mate positions and keeps the harmonic mean defined for a blunder', () => {
    expect(gameAccuracy([0, -9999, 9999])).toEqual(gameAccuracy([0, -1000, 1000]));
    const result = gameAccuracy([1000, -1000, 1000]);
    expect(result).toEqual([0.5, 0.5]);
  });
});
