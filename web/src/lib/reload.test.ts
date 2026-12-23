import { describe, expect, it } from 'vitest';
import { RELOAD_GAP, reloadsOnChunkError } from './reload';

describe('reloadsOnChunkError', () => {
  it('reloads into a new build online, at most once a gap, never offline', () => {
    expect(reloadsOnChunkError(true, 0, 1_000_000)).toBe(true);
    expect(reloadsOnChunkError(true, 1_000_000, 1_000_000 + RELOAD_GAP - 1)).toBe(false);
    expect(reloadsOnChunkError(true, 1_000_000, 1_000_000 + RELOAD_GAP)).toBe(true);
    expect(reloadsOnChunkError(false, 0, 1_000_000)).toBe(false);
  });
});
