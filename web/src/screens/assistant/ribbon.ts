// A ruled surface: following either edge for one lap brings it to the other edge.
// Project its two edges once per section. Everything between them, including the
// moving grains, can then be drawn by interpolation on the canvas.
const TAU = 2 * Math.PI;
const silver = Array.from({ length: 256 }, (_, v) => `rgb(${v},${v},${v})`);

function edge(angle: number, side: number) {
  const fold = angle / 2 + 0.48;
  const radius = 0.65 + 0.055 * Math.cos(2 * angle) + side * 0.29 * Math.cos(fold);
  return {
    x: radius * Math.cos(angle), y: radius * Math.sin(angle),
    z: 0.19 * Math.sin(2 * angle - 0.4) + side * 0.29 * Math.sin(fold),
    sx: 0, sy: 0, depth: 0,
  };
}

// Where the figure may stand as the assistant opens: turned round (yaw), leaned (tilt), rolled on the screen. In each,
// with the slow sway below, the loop stays open: never edge-on, where it falls into a line (ribbon.test.ts).
export const POSES = [
  [0.28, 0.76, -0.44], [0.28, -0.76, -0.44], [3.42, -0.76, 0.5], [3.42, 0.76, -0.44],
  [5.78, -0.3, 0.9], [2.64, 0.76, -1.3], [3.42, -0.2, -1.7], [5.78, -0.76, 1.4],
] as const;
let last = -1;
/** this opening's pose: any but the last one's; a phone's first opening is always the first (the compared pictures') */
export function nextPose() {
  try { last = Number(localStorage.getItem('kri.pose') ?? last); } catch { /* storage blocked: this launch remembers */ }
  last = POSES[last] ? (last + 1 + Math.floor(Math.random() * (POSES.length - 1))) % POSES.length : 0;
  try { localStorage.setItem('kri.pose', String(last)); } catch { /* the same */ }
  return POSES[last];
}

export function makeRibbon(ctx: CanvasRenderingContext2D, size: number, [turned, leaned, roll]: (typeof POSES)[number] = POSES[0]) {
  const small = size < 64;
  const slices = small ? 40 : 96;
  const lanes = small ? 3 : 11;
  const sections = Array.from({ length: slices + 1 }, (_, i) => {
    const u = TAU * i / slices;
    return { a: edge(u, -1), b: edge(u, 1), depth: 0 };
  });
  // The tangent along the loop and the vector across it give each face its normal.
  const faces = Array.from({ length: slices }, (_, i) => {
    const { a, b } = sections[i], next = sections[i + 1];
    const tx = next.a.x + next.b.x - a.x - b.x;
    const ty = next.a.y + next.b.y - a.y - b.y;
    const tz = next.a.z + next.b.z - a.z - b.z;
    const wx = b.x - a.x, wy = b.y - a.y, wz = b.z - a.z;
    const nx = ty * wz - tz * wy, ny = tz * wx - tx * wz, nz = tx * wy - ty * wx;
    const length = Math.hypot(nx, ny, nz);
    return { i, nx: nx / length, ny: ny / length, nz: nz / length };
  });
  const offsets = new Float32Array(lanes);
  const cr = Math.cos(roll), sr = Math.sin(roll);

  return (phase: number, light: boolean) => {
    const yaw = turned + 0.54 * Math.sin(phase * 0.48);
    const tilt = leaned + 0.21 * Math.sin(phase * 0.63);
    const cy = Math.cos(yaw), sy = Math.sin(yaw), ct = Math.cos(tilt), st = Math.sin(tilt);
    for (const s of sections) {
      project(s.a);
      project(s.b);
      s.depth = (s.a.depth + s.b.depth) / 2;
    }
    function project(p: ReturnType<typeof edge>) {
      const x = cy * p.x + sy * p.z, z = cy * p.z - sy * p.x;
      const y = ct * p.y - st * z;
      p.depth = st * p.y + ct * z;
      const scale = size * 0.47 / (1 - p.depth * 0.17);
      p.sx = size / 2 + (x * cr - y * sr) * scale;
      p.sy = size / 2 - (x * sr + y * cr) * scale;
    }

    faces.sort((a, b) => sections[a.i].depth - sections[b.i].depth);
    for (let lane = 0; lane < lanes; lane++) offsets[lane] = (lane * 0.382 + phase * 1.7) % 1;
    ctx.clearRect(0, 0, size, size);
    for (const { i, nx, ny, nz } of faces) {
      const s = sections[i], next = sections[i + 1];
      const { a, b } = s;
      const c = next.b, d = next.a;
      // Reflect two studio lights in the surface. The same normal works on
      // both sides of the fold because the reflection is unchanged by its sign.
      const normalX = cy * nx + sy * nz, turnedZ = cy * nz - sy * nx;
      const normalY = ct * ny - st * turnedZ, normalZ = st * ny + ct * turnedZ;
      const reflectedX = 2 * normalZ * normalX, reflectedY = 2 * normalZ * normalY;
      const strip = Math.max(0, 1 - Math.abs(0.82 * reflectedX + 0.45 * reflectedY - 0.2));
      const reflection = strip ** 7;
      const depth = (s.depth + 1) / 2;
      const tone = Math.round((light ? 26 : 14) + 36 * depth + 34 * (1 + reflectedY) + 117 * reflection);
      ctx.fillStyle = silver[tone];
      ctx.beginPath();
      ctx.moveTo(a.sx, a.sy);
      ctx.lineTo(b.sx, b.sy);
      ctx.lineTo(c.sx, c.sy);
      ctx.lineTo(d.sx, d.sy);
      ctx.closePath();
      ctx.fill();

      ctx.lineWidth = small ? 0.65 : 1;
      ctx.strokeStyle = silver[Math.min(255, tone + 48 + Math.round(40 * reflection))];
      ctx.beginPath();
      ctx.moveTo(a.sx, a.sy);
      ctx.lineTo(d.sx, d.sy);
      ctx.moveTo(b.sx, b.sy);
      ctx.lineTo(c.sx, c.sy);
      ctx.stroke();

      // Stagger adjacent strands. Back sections are painted first, so the fold
      // hides their grains wherever the ribbon crosses itself in projection.
      ctx.fillStyle = silver[Math.min(255, tone + 55 + Math.round(depth * 65))];
      const dot = small ? 0.48 : 0.72 + depth * 0.64;
      for (let lane = 0; lane < lanes; lane++) {
        const across = (lane + 0.5) / lanes;
        const along = offsets[lane];
        const ax = a.sx + along * (d.sx - a.sx), ay = a.sy + along * (d.sy - a.sy);
        const bx = b.sx + along * (c.sx - b.sx), by = b.sy + along * (c.sy - b.sy);
        ctx.fillRect(ax + across * (bx - ax) - dot / 2, ay + across * (by - ay) - dot / 2, dot, dot);
      }
    }
  };
}
