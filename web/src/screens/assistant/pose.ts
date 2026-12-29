// How the assistant's sphere stands as its screen opens: leaned to or from me (tilt), its axis rolled on the screen,
// turned round it. The grains wind out of its two poles, so each of these is a different figure, never a line.
export const POSES = [
  [0.38, -0.35, 0.9], [0.95, 0.3, 2.1], [-0.5, 0.45, 4], [0.62, -0.7, 5.3],
  [-0.9, -0.25, 1.5], [0.2, 0.8, 3.1], [1.15, -0.5, 0.2], [-0.3, -0.9, 4.7],
] as const;
export type Pose = readonly [tilt: number, roll: number, turn: number];
let last = -1;
/** this opening's pose: any but the last one's; a phone's first opening is always the first (the compared pictures') */
export function nextPose(): Pose {
  try { last = Number(localStorage.getItem('kri.pose') ?? last); } catch { /* storage blocked: this launch remembers */ }
  last = POSES[last] ? (last + 1 + Math.floor(Math.random() * (POSES.length - 1))) % POSES.length : 0;
  try { localStorage.setItem('kri.pose', String(last)); } catch { /* the same */ }
  return POSES[last];
}
