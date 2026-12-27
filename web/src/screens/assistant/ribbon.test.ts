import { expect, it } from 'vitest';
import { makeRibbon, nextPose, POSES } from './ribbon';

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

it('reads well from every angle, all through its sway: never a line, never past its box', () => {
  let xs: number[] = [], ys: number[] = [];
  const point = (x: number, y: number) => { xs.push(x); ys.push(y); };
  const none = () => {};
  const ctx = { clearRect: none, beginPath: none, closePath: none, fill: none, stroke: none, fillRect: none, moveTo: point, lineTo: point };
  for (const pose of POSES) {
    const paint = makeRibbon(ctx as unknown as CanvasRenderingContext2D, 256, pose);
    for (let phase = 0; phase < 60; phase += 0.5) {
      xs = []; ys = [];
      paint(phase, false);
      const n = xs.length, mx = xs.reduce((a, b) => a + b) / n, my = ys.reduce((a, b) => a + b) / n;
      let a = 0, b = 0, c = 0;
      for (let i = 0; i < n; i++) { const x = xs[i] - mx, y = ys[i] - my; a += x * x; b += x * y; c += y * y; }
      const mid = (a + c) / 2, half = Math.hypot((a - c) / 2, b); // its spread along its longest and its narrowest way
      expect(Math.sqrt((mid - half) / (mid + half)), `${pose} at ${phase}`).toBeGreaterThan(0.5);
      expect(Math.min(...xs, ...ys)).toBeGreaterThanOrEqual(0);
      expect(Math.max(...xs, ...ys)).toBeLessThanOrEqual(256);
    }
  }
});
