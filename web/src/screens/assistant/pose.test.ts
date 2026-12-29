import { expect, it } from 'vitest';
import { nextPose, POSES } from './pose';

it('never stands as it did at the last opening, and starts from the first', () => {
  let last = nextPose();
  expect(last).toBe(POSES[0]);
  const seen = new Set([last]);
  for (let i = 0; i < 300; i++) {
    const pose = nextPose();
    expect(pose).not.toBe(last);
    seen.add(last = pose);
  }
  expect(seen.size).toBe(POSES.length);
});
