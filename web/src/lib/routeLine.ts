// How a way is drawn. It is found over points that each stand in the middle of the corridor where they are, so a niche or
// a column moves them off one line; drawn, it runs along the corridor's one middle line (Graph.a), turns where two of
// them cross, and leaves for a door, a lift or a staircase once, straight at it. Where no line runs (a round hall, the
// yard) it goes point to point.
export type UV = { u: number; v: number };
type Point = UV & { on?: number[]; node?: { k?: string } };

// fractions of the plan's width
const SAME = 0.0006; // two points closer than this are one, a bend smaller than this is none
const HOOK = 0.012; // a staircase's or a lift's middle this near the line, anything else half as near: the line ends beside it
const TURN = 0.015; // a turn is worth this long a way round
const SLANT = 1; // off the lines: only where nothing else goes

/** pts: the points of a floor's part of the way; lines: the middle lines; ar: the plan's height to its width */
export function drawn(pts: Point[], lines: number[][], ar: number): UV[] {
  if (!pts.length) return [];
  const gap = (p: UV, q: UV) => Math.hypot(p.u - q.u, (p.v - q.v) * ar);
  /** a point's foot on a line, held to its ends; its own place on none (-1) */
  const foot = (p: UV, i: number): UV => {
    if (i < 0) return p;
    const [u1, v1, u2, v2] = lines[i], dx = u2 - u1, dy = (v2 - v1) * ar;
    const t = Math.max(0, Math.min(1, ((p.u - u1) * dx + (p.v - v1) * ar * dy) / (dx * dx + dy * dy)));
    return { u: u1 + (u2 - u1) * t, v: v1 + (v2 - v1) * t };
  };
  /** where two lines cross, if both reach there */
  const cross = (i: number, j: number): UV | null => {
    if (i < 0 || j < 0) return null;
    const [a, b, c, d] = lines[i], [e, f, g, h] = lines[j], den = (c - a) * (h - f) - (d - b) * (g - e);
    if (Math.abs(den) < 1e-9) return null;
    const t = ((e - a) * (h - f) - (f - b) * (g - e)) / den, s = ((e - a) * (d - b) - (f - b) * (c - a)) / den;
    return t >= 0 && t <= 1 && s >= 0 && s <= 1 ? { u: a + (c - a) * t, v: b + (d - b) * t } : null;
  };
  const on = pts.map((p) => (p.on?.length ? p.on : [-1]));
  type Step = { cost: number; from: number; via: UV[] };
  /** from point i - 1 on line a to point i on line b: where they cross, else over a third line, else straight across */
  const step = (i: number, a: number, b: number): Step => {
    const p = foot(pts[i - 1], a), q = foot(pts[i], b), long = (via: UV[]) => [...via, q].reduce(([s, x], y) => [s + gap(x, y), y] as [number, UV], [0, p] as [number, UV])[0];
    if (a === b) return { cost: gap(p, q), from: a, via: a < 0 ? [p] : [] };
    const ways = [cross(a, b)].filter((x) => !!x).map((x) => [x]);
    for (const l of [...on[i - 1], ...on[i]]) { const x = cross(a, l), y = cross(l, b); if (x && y) ways.push([x, y]); }
    return ways.map((via) => ({ cost: long(via) + TURN * via.length, from: a, via })).sort((x, y) => x.cost - y.cost)[0]
      ?? { cost: gap(p, q) + 2 * TURN + (a < 0 || b < 0 ? 0 : SLANT), from: a, via: [p, q] };
  };
  // the shortest line with the fewest turns: the best way to each point on each of its lines
  const best: Map<number, Step>[] = [new Map(on[0].map((l) => [l, { cost: 0, from: -1, via: [] }]))];
  for (let i = 1; i < pts.length; i++) best.push(new Map(on[i].map((b) => [b, on[i - 1].map((a) => { const s = step(i, a, b); return { ...s, cost: s.cost + best[i - 1].get(a)!.cost }; }).sort((x, y) => x.cost - y.cost)[0]])));
  const last = pts.length - 1, end = [...best[last]].sort((x, y) => x[1].cost - y[1].cost)[0][0];
  const out: UV[] = [pts[last], foot(pts[last], end)];
  let l = end;
  for (let i = last; i > 0; i--) { const s = best[i].get(l)!; out.push(...[...s.via].reverse()); l = s.from; }
  out.push(foot(pts[0], l), pts[0]);
  out.reverse();
  // what the line ends right beside is reached: no hook to its middle
  const hook = (p: Point, q: UV) => gap(p, q) < (p.node?.k === 's' || p.node?.k === 'l' ? HOOK : HOOK / 2);
  if (last && hook(pts[last], out[out.length - 2])) out.pop();
  if (last && hook(pts[0], out[1])) out.shift();
  return straight(out, ar);
}

/** without the points that turn nothing: doubles, ones on the way between their neighbours, there-and-backs */
function straight(pts: UV[], ar: number): UV[] {
  const out: UV[] = [];
  for (const p of pts) {
    for (;;) {
      const b = out[out.length - 1], a = out[out.length - 2];
      if (b && Math.hypot(p.u - b.u, (p.v - b.v) * ar) < SAME) { out.pop(); continue; }
      if (!a) break;
      const dx = p.u - a.u, dy = (p.v - a.v) * ar, L = Math.hypot(dx, dy);
      if (L && Math.abs((b.u - a.u) * dy - (b.v - a.v) * ar * dx) / L >= SAME) break;
      out.pop();
    }
    out.push(p);
  }
  return out.map(({ u, v }) => ({ u, v }));
}

/** the line as an SVG path of a drawing 1000 wide, its corners rounded; ar: the drawing's height to its width */
export function linePath(line: UV[], ar: number, r = 6): string {
  const P = line.map((p) => [p.u * 1000, p.v * 1000 * ar]), at = (p: number[]) => `${+p[0].toFixed(2)} ${+p[1].toFixed(2)}`;
  return P.map((p, i) => {
    if (!i) return `M${at(p)}`;
    const next = P[i + 1];
    if (!next) return `L${at(p)}`;
    const to = (q: number[]) => { const d = Math.hypot(q[0] - p[0], q[1] - p[1]), k = Math.min(r, d / 2) / d; return [p[0] + (q[0] - p[0]) * k, p[1] + (q[1] - p[1]) * k]; };
    return `L${at(to(P[i - 1]))}Q${at(p)} ${at(to(next))}`;
  }).join('');
}

/** the line goes up the plan close by its first point: a word over that point would lie on it, so it stands under */
export function goesUp(line: UV[], ar: number): boolean {
  for (let i = 1; i < line.length; i++) {
    if (Math.abs(line[i].u - line[0].u) > 0.1) return false; // a word is no wider than this
    const d = (line[i].v - line[i - 1].v) * ar;
    if (Math.abs(d) > HOOK) return d < 0;
  }
  return false;
}
