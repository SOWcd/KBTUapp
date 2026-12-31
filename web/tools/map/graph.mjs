// The routes' graph for our map (kbtu-N), drawn from the floors' own geometry (floor-N.svg) so every way runs inside
// corridors: the walls, glass and columns as the map shows them (each raised H, so swept from its floor up), the doors
// as openings. Rooms are the spaces a room number sits in, with the doors shut; the rest indoors is corridor and hall,
// its points along the middle; a point at each door with the rooms it opens; stairs and lifts at their drawings, under
// Uni-Q's graph's ids (server/kbtu/map_graph.json: what links the floors, the exits and their hours). The basement's
// wings and south row likewise (floor-0.svg: floor 1's shell, Uni-Q's rooms); its yard, canteen and north hall as
// Uni-Q's graph has them. Writes server/kbtu/map_graph_kbtu.json in Uni-Q's fractions, as
// lib/route.ts routes (the app brings them over to ours exactly: planUnits.ts's FIT). By hand, after the floors change:
//   node tools/map/graph.mjs        (map.test.ts checks that no way crosses a wall)
import fs from 'node:fs';
import path from 'node:path';
import { STYLE } from './style.mjs';

const here = path.dirname(new URL(import.meta.url).pathname), web = path.join(here, '../..');
const OLD = JSON.parse(fs.readFileSync(path.join(web, '../server/kbtu/map_graph.json'), 'utf8'));
const ZONES = JSON.parse(fs.readFileSync(path.join(web, 'src/assets/map/zones.json'), 'utf8')); // blocks shut to students
const LABELS = JSON.parse(fs.readFileSync(path.join(web, 'src/assets/map/labels.json'), 'utf8'));
const UNIQ = JSON.parse(fs.readFileSync(path.join(web, 'src/assets/map/uniq-tiles.json'), 'utf8'));
const FIT = JSON.parse(/const FIT = (\[.*\]);/.exec(fs.readFileSync(path.join(web, 'src/screens/map/planUnits.ts'), 'utf8'))[1]);
const H = STYLE.H, R = 2, N = 1000 * R; // px per unit; the frame is (120, 130) + 1000 units square
export const CLEAR = 1.5, SEAM = 2; // SEAM: a gap narrower than 2 SEAM, where two walls' ends miss, splits spaces // units a way keeps off a wall (a door's own way: DOOR_CLEAR)
// shortcut: lobbies rooms open onto through arches (their numbers inside), walked through, and Independence Hall; add one when a lobby's exit goes missing
const LOBBIES = { 1: [[619, 995]], 2: [[621, 720], [694, 812]] };
// the doors the floor file doesn't mark. Floor 1, the ways out (a porch against a whole wall): Abylai Khan, Panfilov,
// Tole bi; the level door to the yard by Halyk Co-working, drawn there as an icon (the student amphitheater's
// three to Kazybek bi are icons too, and stay out: kept shut, the middle one open at some events). Floor 2: doorways of the 2023
// plan the owner's own graph (map_graph.json) walks through
export const ENTRANCES = {
  1: [[[207.5, 726], [207.5, 735]], [[1034, 726], [1034, 735]], [[611, 1011.5], [627, 1011.5]], [[538, 555], [549, 555]],
    [[689, 494], [689, 501]], // from Halyk Co-working's lobby to the corridor east of it: open, though the plan draws a wall
    [[774.5, 954], [774.5, 962]], [[827, 954], [827, 962]]], // the passage between the blocks by Tole bi and 143 (LINKS), where the plan draws windows; the one between 152 and 156 is shut
  2: [
    [[964, 648], [983, 648]], // the partition across the corridor by the lifts, between 231 and 232
    [[705.6, 494], [705.6, 506]], [[280, 304], [280, 316]], [[373, 946], [373, 956]], [[868, 946], [868, 956]], // the stairwells 9, 2, 6 and 7
    [[688, 627], [698, 637]], [[689, 794], [701, 803]], [[675.2, 835], [682.1, 831.1]], // Independence Hall: from the foyer, round it, out to the main stairs
  ],
  3: [[[603, 850], [603, 855]], [[645.5, 850], [645.5, 855]]], // 349b and 349a: their marks stand above the lobby's clear floor
  5: [[[394, 945], [408, 945]], [[836, 940], [840, 940]]], // the foot of the stairs 6 and 7: the wall's line runs under it
};
// doors marked no entry (a point at each): no way goes through. The DIT wing is reached by its own staircase, 2; floor 4's
// two doors one after the other west of the stairs by 462 are kept shut; so is floor 2's from the stairs and the lift by 252
// (156 on floor 1) into the Abylai Khan wing: to 264 one goes over floor 3 or along the basement
const BARRED = { 1: [[269.75, 482]], 2: [[373, 951]], 4: [[342, 915]] };
// shortcut: short ways the lattice misses, from one side to the other: a doorway with no door mark (1), a landing under a
// railing's line (3), both to the east stairs by Panfilov; the opening from Halyk Co-working's lobby to the
// corridor west of it, which its wall's rise covers (1); the passage between the blocks by Tole bi and 143, from door to door over
// a gap the plan leaves empty (1); add one when a staircase stands apart from its corridor
const LINKS = { 1: [[[941, 725], [960, 725]], [[547, 496], [561, 491.5]], [[774.5, 958], [827, 958]]], 3: [[[943, 750], [949.5, 750]]] };
// staircases kept shut (a point of ours on one of its floors): no way takes them, on any floor
const CLOSED = { 1: [[931, 314]] }; // east wing, between 105 and 110
// no walking across these lines, though the plan leaves gaps between their columns: the grand staircase by Press Center
// Abay is walked onto from its foot alone
const RAILS = { 2: [[[597.6, 546], [597.6, 415], [644.4, 415], [644.4, 546]]] };
// the way into the canteen as the owner walks it (Dec 30): up the steps, right past the storage room, in by the opening
// in the coworking's wall; Uni-Q's two points there (its ids) lead through both walls
const CANTEEN = { 432: [620.5, 811], 431: [676, 772.5] };
const DOOR_CLEAR = 0.75, STEP = 5, ROOMS = /^\d{3}[\p{L}]?$/u, ROOM0 = /^\d{1,3}\p{L}?$/u; // the basement's rooms: 1 to 99

/** Uni-Q's point (fractions of its sheet) in our frame's units, and back */
export const fromMain = (u, v) => { const px = u * UNIQ.w, py = v * UNIQ.h; return [px * FIT[0][0] + py * FIT[1][0] + FIT[2][0], px * FIT[0][1] + py * FIT[1][1] + FIT[2][1]]; };
export const toMain = (X, Y) => { const [[a, c], [b, d], [e, f]] = FIT, X0 = X - e, Y0 = Y - f, det = a * d - b * c; return [(d * X0 - b * Y0) / det / UNIQ.w, (a * Y0 - c * X0) / det / UNIQ.h]; };

// ---- the floor file: its shapes, as the map draws them ------------------------------------------------------------
const attr = (s, k) => { const m = new RegExp(`(?:^|\\s)${k}="([^"]*)"`).exec(s); return m ? m[1] : null; };
/** a path's polylines (absolute and relative M L H V A Z; an arc as short chords) */
function polylines(d) {
  const out = []; let cur = null, x = 0, y = 0, sx = 0, sy = 0;
  const toks = d.match(/[MLHVAZmlhvaz]|-?[\d.]+(?:e-?\d+)?/g) ?? [];
  let i = 0, cmd = '';
  const num = () => +toks[i++];
  while (i < toks.length) {
    if (/[A-Za-z]/.test(toks[i])) cmd = toks[i++];
    const rel = cmd === cmd.toLowerCase(), C = cmd.toUpperCase();
    if (C === 'Z') { if (cur) cur.push([sx, sy]); x = sx; y = sy; cur = null; continue; }
    if (C === 'M') { x = num() + (rel ? x : 0); y = num() + (rel ? y : 0); sx = x; sy = y; cur = [[x, y]]; out.push(cur); cmd = rel ? 'l' : 'L'; continue; }
    if (C === 'L') { x = num() + (rel ? x : 0); y = num() + (rel ? y : 0); }
    else if (C === 'H') x = num() + (rel ? x : 0);
    else if (C === 'V') y = num() + (rel ? y : 0);
    else if (C === 'A') {
      const r = num(); num(); num(); const large = num(), sweep = num(), ex = num() + (rel ? x : 0), ey = num() + (rel ? y : 0);
      // the circle through both ends (the map's arcs are circular)
      const mx = (x + ex) / 2, my = (y + ey) / 2, dx = ex - x, dy = ey - y, q = Math.hypot(dx, dy) / 2;
      const h = Math.sqrt(Math.max(0, r * r - q * q)) * (large === sweep ? -1 : 1), cx = mx - (h * dy) / (2 * q), cy = my + (h * dx) / (2 * q);
      let a0 = Math.atan2(y - cy, x - cx), a1 = Math.atan2(ey - cy, ex - cx);
      if (sweep && a1 < a0) a1 += 2 * Math.PI; if (!sweep && a1 > a0) a1 -= 2 * Math.PI;
      const n = Math.max(2, Math.ceil(Math.abs(a1 - a0) * r / 2));
      for (let k = 1; k < n; k++) cur.push([cx + r * Math.cos(a0 + ((a1 - a0) * k) / n), cy + r * Math.sin(a0 + ((a1 - a0) * k) / n)]);
      x = ex; y = ey;
    } else { i++; continue; }
    if (!cur) { cur = [[sx, sy]]; out.push(cur); }
    cur.push([x, y]);
  }
  return out;
}
const WALL = new Set(['$wall', '$warmWall', '$glass', '$outer']);
// what floor 1 draws its rooms and halls with (floors 2-5: $floor alone)
const INDOOR = new Set(['$floor', '$room', '$oak', '$ground', '$warm', '$library', '$food', '$work', '$lab', '$service', '$wcD', '$wcF', '$wcM', '$booth', '$counter', '$noEntry', '$stairs', '$step', '$cabin']);
/** A floor's shapes: walls [polyline, width] (filled ones as polygons), doors, stairs, lifts, lawns. Every wall is swept
 *  from its floor up by H, as the map draws it; icons (a translate other than the walls' rise) are no obstacles. */
export function shapes(src) {
  const walls = [], fills = [], doors = [], steps = [], lifts = [], lawns = [], floor = [];
  const stack = [{}];
  let defs = 0;
  for (const line of src.split('\n')) {
    if (/^<(defs|pattern|filter)\b/.test(line)) { defs++; continue; }
    if (/^<\/(defs|pattern|filter)>/.test(line)) { defs--; continue; }
    if (defs) continue;
    const top = stack[stack.length - 1];
    if (line.startsWith('<g')) {
      const tr = attr(line, 'transform'), icon = top.icon || (!!tr && !/^translate\(0 -\$H\)$/.test(tr));
      stack.push({ stroke: attr(line, 'stroke') ?? top.stroke, fill: attr(line, 'fill') ?? top.fill, sw: attr(line, 'stroke-width') ?? top.sw, icon, rise: top.rise || tr === 'translate(0 -$H)' });
      continue;
    }
    if (line.startsWith('</g')) { stack.pop(); continue; }
    if (top.icon || !/^<(path|rect|circle)\b/.test(line)) continue;
    const stroke = attr(line, 'stroke') ?? top.stroke, fill = attr(line, 'fill') ?? top.fill ?? '#000', sw = +(attr(line, 'stroke-width') ?? top.sw ?? 1);
    let polys, closed = false;
    if (line.startsWith('<path')) polys = polylines(attr(line, 'd') ?? '');
    else if (line.startsWith('<rect')) {
      const x = +attr(line, 'x'), y = +attr(line, 'y'), w = +attr(line, 'width'), h = +attr(line, 'height');
      polys = [[[x, y], [x + w, y], [x + w, y + h], [x, y + h], [x, y]]]; closed = true;
    } else {
      const cx = +attr(line, 'cx'), cy = +attr(line, 'cy'), r = +attr(line, 'r');
      polys = [Array.from({ length: 17 }, (_, k) => [cx + r * Math.cos((k * Math.PI) / 8), cy + r * Math.sin((k * Math.PI) / 8)])]; closed = true;
    }
    const lift = (p) => (top.rise ? p.map(([x, y]) => [x, y - H]) : p); // where the map shows it
    if (stroke === '$door') { for (const p of polys) doors.push(lift(p)); continue; }
    if (fill === '$step') steps.push(...polys);
    if (fill === '$cabin' || (fill === '$void' && stroke === '$wall')) lifts.push(...polys.map(lift));
    if (fill === '$lawn' || fill === '$tree') lawns.push(...polys);
    if (fill === '$void' && !line.startsWith('<rect')) floor.push({ rings: polys, open: true }); // open to the floor below: over Independence Hall (a rect is a shaft)
    if (INDOOR.has(fill) && (closed || /Z/i.test(attr(line, 'd') ?? ''))) floor.push({ rings: polys }); // a shape's rings together: its holes stay holes
    if (WALL.has(fill) && closed !== false) fills.push(...polys);
    else if (WALL.has(fill) && line.startsWith('<path') && /Z/i.test(attr(line, 'd') ?? '')) fills.push(...polys);
    if (WALL.has(stroke) && sw >= 0.9) for (const p of polys) walls.push([p, sw]);
  }
  return { walls, fills, doors, steps, lifts, lawns, floor };
}

// ---- a floor as pixels -----------------------------------------------------------------------------------------------
const px = (x, y) => [(x - 120) * R, (y - 130) * R];
function capsule(grid, a, b, r) { // every pixel within r units of the segment a-b (units)
  const [x1, y1] = px(...a), [x2, y2] = px(...b), rr = r * R;
  const lo = (v) => Math.max(0, Math.floor(v)), hi = (v) => Math.min(N - 1, Math.ceil(v));
  const dx = x2 - x1, dy = y2 - y1, L = dx * dx + dy * dy;
  for (let Y = lo(Math.min(y1, y2) - rr); Y <= hi(Math.max(y1, y2) + rr); Y++) for (let X = lo(Math.min(x1, x2) - rr); X <= hi(Math.max(x1, x2) + rr); X++) {
    const t = L ? Math.max(0, Math.min(1, ((X + 0.5 - x1) * dx + (Y + 0.5 - y1) * dy) / L)) : 0;
    if (Math.hypot(X + 0.5 - x1 - dx * t, Y + 0.5 - y1 - dy * t) <= rr) grid[Y * N + X] = 1;
  }
}
function polygon(grid, rings, value = 1) { // nonzero fill, as SVG's own, over all rings (a shape's holes included)
  const Ps = rings.map((p) => p.map(([x, y]) => px(x, y))), ys = Ps.flat().map((q) => q[1]);
  for (let Y = Math.max(0, Math.floor(Math.min(...ys))); Y <= Math.min(N - 1, Math.ceil(Math.max(...ys))); Y++) {
    const cy = Y + 0.5, cuts = [];
    for (const P of Ps) for (let k = 0; k + 1 < P.length; k++) { const [ax, ay] = P[k], [bx, by] = P[k + 1]; if ((ay <= cy) !== (by <= cy)) cuts.push([ax + ((cy - ay) / (by - ay)) * (bx - ax), by > ay ? 1 : -1]); }
    cuts.sort((a, b) => a[0] - b[0]);
    for (let k = 0, w = 0; k + 1 < cuts.length; k++) { w += cuts[k][1]; if (w) for (let X = Math.max(0, Math.round(cuts[k][0])); X < Math.min(N, Math.round(cuts[k + 1][0])); X++) grid[Y * N + X] = value; }
  }
}
/** indoors: the floor's own shapes, holes and all, one laid over another as they are drawn */
const onFloor = (s) => { const m = new Uint8Array(N * N); for (const { rings, open } of s.floor) polygon(m, rings, open ? 0 : 1); return m; };
/** swept from the floor up, as the map raises it */
const sweep = (draw) => { for (let t = 0; t <= H; t += 0.5) draw(t); };
function obstacles(s, shut) {
  const g = new Uint8Array(N * N);
  for (const [p, w] of s.walls) sweep((t) => { for (let k = 0; k + 1 < p.length; k++) capsule(g, [p[k][0], p[k][1] - t], [p[k + 1][0], p[k + 1][1] - t], w / 2); });
  for (const p of s.fills) sweep((t) => polygon(g, [p.map(([x, y]) => [x, y - t])]));
  // off the floor (the street, the courtyards' voids) is no way either
  const on = onFloor(s); for (let i = 0; i < N * N; i++) if (!on[i]) g[i] = 1;
  // a shut door: its mark down through the wall's height (the mark is drawn on the wall's top)
  if (shut) for (const p of s.doors) sweep((t) => { for (let k = 0; k + 1 < p.length; k++) capsule(g, [p[k][0], p[k][1] + t], [p[k + 1][0], p[k + 1][1] + t], 1); });
  return g;
}
/** each free pixel's distance to the nearest obstacle, in units (chamfer 3-4) */
function distance(g) {
  const d = new Float32Array(N * N);
  for (let i = 0; i < N * N; i++) d[i] = g[i] ? 0 : 1e9;
  const pass = (ys, xs, nb) => { for (const Y of ys) for (const X of xs) { const i = Y * N + X; if (!d[i]) continue; for (const [dx, dy, w] of nb) { const x = X + dx, y = Y + dy; const v = x < 0 || y < 0 || x >= N || y >= N ? w : d[y * N + x] + w; if (v < d[i]) d[i] = v; } } };
  const up = [...Array(N).keys()], down = [...up].reverse();
  pass(up, up, [[-1, 0, 3], [0, -1, 3], [-1, -1, 4], [1, -1, 4]]);
  pass(down, down, [[1, 0, 3], [0, 1, 3], [1, 1, 4], [-1, 1, 4]]);
  for (let i = 0; i < N * N; i++) d[i] /= 3 * R;
  return d;
}
function components(d) { // 4-connected free pixels; 0 is an obstacle
  const c = new Int32Array(N * N); let n = 0;
  for (let i = 0; i < N * N; i++) {
    if (c[i] || !d[i]) continue;
    const q = [i]; c[i] = ++n;
    while (q.length) { const j = q.pop(), x = j % N; for (const k of [j - 1, j + 1, j - N, j + N]) if (k >= 0 && k < N * N && Math.abs((k % N) - x) <= 1 && !c[k] && d[k]) { c[k] = n; q.push(k); } }
  }
  return c;
}
const at = (a, x, y) => { const [X, Y] = px(x, y).map(Math.floor); return X < 0 || Y < 0 || X >= N || Y >= N ? 0 : a[Y * N + X]; };
/** segments a-b and c-d cross (not just touch at a's or b's end) */
export function crosses(a, b, c, d) {
  const r = [b[0] - a[0], b[1] - a[1]], s = [d[0] - c[0], d[1] - c[1]], den = r[0] * s[1] - r[1] * s[0];
  if (!den) return false;
  const t = ((c[0] - a[0]) * s[1] - (c[1] - a[1]) * s[0]) / den, u = ((c[0] - a[0]) * r[1] - (c[1] - a[1]) * r[0]) / den;
  return t > 0 && t < 1 && u >= 0 && u <= 1;
}
/** a straight way from a to b keeps `clear` units off every wall of `d` */
const sees = (d, a, b, clear) => { const n = Math.ceil(Math.hypot(b.x - a.x, b.y - a.y) * R * 2); for (let k = 0; k <= n; k++) if (at(d, a.x + ((b.x - a.x) * k) / Math.max(n, 1), a.y + ((b.y - a.y) * k) / Math.max(n, 1)) < clear) return false; return true; };

// ---- the corridors' middle lines: what a way is drawn along ----------------------------------------------------------
/** The points stand in the middle of the corridor where each is, so a column, a niche or a hall beside it moves them off
 *  one line; the ways are found over them, but drawn along these (lib/routeLine.ts). A middle line is the longest
 *  straight clear run along the most points of a corridor; each point near one, with nothing between, gets it (n.on).
 *  [0: x = c, 1: y = c; c; its ends] */
function middles(nodes, shut, pub) {
  const gaps = nodes.filter((n) => n.door && n.pass).map((n) => n.pass); // a door across a corridor: walked through
  const free = (x, y, clear = CLEAR) => (at(shut, x, y) >= clear && pub(x, y)) || gaps.some((g) => Math.abs((x - g.x) * g.nx + (y - g.y) * g.ny) <= 14 && Math.abs((x - g.x) * g.ny - (y - g.y) * g.nx) <= g.half - 1);
  const xy = (dir, c, t) => (dir ? [t, c] : [c, t]), across = (dir, n) => (dir ? n.y : n.x), along = (dir, n) => (dir ? n.x : n.y);
  /** nothing stands between a point and its foot on the line */
  const sight = (dir, c, n, clear) => { const a = across(dir, n), t = along(dir, n), k = Math.ceil(Math.abs(c - a) * 2); for (let i = 0; i <= k; i++) if (!free(...xy(dir, a + ((c - a) * i) / Math.max(k, 1), t), clear)) return false; return true; };
  /** the clear run of a line through t, its ends */
  const runAt = (dir, c, t, clear) => { if (!free(...xy(dir, c, t), clear)) return null; let lo = t, hi = t; while (free(...xy(dir, c, lo - 0.5), clear)) lo -= 0.5; while (free(...xy(dir, c, hi + 0.5), clear)) hi += 0.5; return [dir, c, lo, hi]; };
  const axes = [], served = new Set();
  /** the lines that take in the most of `of(dir)`, one after another, each at least `least` long */
  function cover(of, reach, least, enough) {
    const runs = [];
    for (const dir of [0, 1]) for (let c = 120.25; c < 1130; c += 0.5) {
      const by = of(dir).filter((n) => Math.abs(across(dir, n) - c) <= reach).sort((a, b) => along(dir, a) - along(dir, b));
      for (let i = 0; i < by.length;) {
        const run = runAt(dir, c, along(dir, by[i]), CLEAR); let k = i + 1;
        if (run) { while (k < by.length && along(dir, by[k]) <= run[3]) k++; const on = by.slice(i, k).filter((n) => sight(dir, c, n, CLEAR)); if (run[3] - run[2] >= least && on.length > 1) runs.push({ dir, c, run, on }); }
        i = k;
      }
    }
    const worth = (r) => r.on.reduce((s, n) => s + (served.has(n) ? 0 : 1 - (Math.abs(across(r.dir, n) - r.c) / (reach + 1)) ** 2), 0);
    for (const r of runs) r.w = worth(r);
    for (;;) {
      let best = null;
      for (const r of runs) if (!best || r.w > best.w) { r.w = worth(r); if (!best || r.w > best.w) best = r; }
      if (!best || best.w < enough) break;
      // a little off the middle, if it goes on there through a doorway to more of the corridor
      const beyond = (r) => r.on.filter((n) => along(r.dir, n) < best.run[2] || along(r.dir, n) > best.run[3]).length;
      const longer = runs.filter((r) => r.dir === best.dir && Math.abs(r.c - best.c) <= 4.5 && r.run[2] <= best.run[2] + 5 && r.run[3] >= best.run[3] - 5 && beyond(r) > 1).sort((p, q) => Math.abs(p.c - best.c) - Math.abs(q.c - best.c))[0];
      best.w = 0; best = longer ?? best;
      for (const n of best.on) served.add(n);
      axes.push(best.run); best.w = 0;
    }
  }
  cover((dir) => nodes.filter((n) => n.mid === dir), 8, 12, 1.5); // the corridors
  const near = (dir, n, clear = CLEAR) => axes.some((a) => a[0] === dir && Math.abs(across(dir, n) - a[1]) <= 6 && along(dir, n) >= a[2] && along(dir, n) <= a[3] && sight(dir, a[1], n, clear));
  for (const dir of [0, 1]) { const hall = nodes.filter((n) => n.mid === null && !n.door && !n.k && !near(dir, n)); served.clear(); cover((d) => (d === dir ? hall : []), 4, 25, 2.5); } // the halls, both ways across
  for (const g of gaps) { const dir = Math.abs(g.nx) > Math.abs(g.ny) ? 1 : 0, r = Math.min(Math.abs(g.nx), Math.abs(g.ny)) < 0.02 && !near(dir, g) && runAt(dir, across(dir, g), along(dir, g), CLEAR); if (r) axes.push(r); } // straight through a door
  for (const n of nodes) if (n.k) for (const dir of [0, 1]) { const r = !near(dir, n, 0.5) && runAt(dir, across(dir, n), along(dir, n), 0.5); if (r && r[3] - r[2] >= 12) axes.push(r); } // straight at a staircase or a lift
  for (const n of nodes) n.on = axes.flatMap(([dir, c, lo, hi], i) => {
    const d = Math.abs(across(dir, n) - c), t = along(dir, n);
    if (t < lo || t > hi) return [];
    if (n.pass && Math.abs(dir ? n.pass.nx : n.pass.ny) > 0.9 && d <= n.pass.half - 1) return [i]; // through it
    // a door's way out is the one straight out of it; a staircase's flight is no corridor, its own point is off the walls
    if (n.door) return d <= 35 && n.outs.some((o) => Math.abs(along(dir, o) - t) < 1.5 && sight(dir, c, o, DOOR_CLEAR)) ? [i] : [];
    return d <= (n.k ? 35 : n.fixed ? 30 : n.wide ? 20 : 12) && sight(dir, c, n, n.k || n.fixed ? 0.5 : CLEAR) ? [i] : [];
  });
  return axes;
}

// ---- a floor's graph -------------------------------------------------------------------------------------------------
export function floorGraph(f, src, log) {
  const s = shapes(src); s.doors.push(...(ENTRANCES[f] ?? [])); s.walls.push(...(RAILS[f] ?? []).map((p) => [p, 1]));
  const open = distance(obstacles(s, false)), shut = distance(obstacles(s, true)), comp = components(shut.map((v) => (v < SEAM ? 0 : v)));
  const outside = new Set([comp[0], comp[N - 1], comp[N * N - 1], comp[N * (N - 1)]]);
  for (const p of s.lawns) outside.add(at(comp, p[0][0], p[0][1]));
  const rooms = new Map(); // component -> its numbers
  for (const l of LABELS[f]) {
    if (!(f ? ROOMS : ROOM0).test(l[2])) continue;
    const x = 120 + l[0] * 1000, y = 130 + l[1] * 1000; let c = at(comp, x, y);
    for (let r = 0.5; !c && r < 6; r += 0.5) for (const [dx, dy] of [[r, 0], [-r, 0], [0, r], [0, -r]]) c ||= at(comp, x + dx, y + dy);
    if (c && !outside.has(c)) rooms.set(c, [...(rooms.get(c) ?? []), l[2]]);
  }
  // a corridor may hold a number (an open alcove's), so a space doors open into from 4 others is a corridor
  // whatever is printed in it
  const touch = new Map();
  for (const p of s.doors) {
    const [a, b] = [p[0], p[p.length - 1]], len = Math.hypot(b[0] - a[0], b[1] - a[1]), nx = -(b[1] - a[1]) / len, ny = (b[0] - a[0]) / len, cs = [];
    if (len < 3) continue;
    for (const sgn of [1, -1]) { let t = 0.5; while (t < 14 && !at(comp, (a[0] + b[0]) / 2 + sgn * nx * t, (a[1] + b[1]) / 2 + sgn * ny * t)) t += 0.5; cs.push(at(comp, (a[0] + b[0]) / 2 + sgn * nx * t, (a[1] + b[1]) / 2 + sgn * ny * t)); }
    if (cs[0] && cs[1] && cs[0] !== cs[1]) for (const [u, v] of [cs, [cs[1], cs[0]]]) touch.set(u, new Set([...(touch.get(u) ?? []), v]));
  }
  for (const [c, n] of touch) if (n.size >= 4) rooms.delete(c);
  for (const [x, y] of LOBBIES[f] ?? []) rooms.delete(at(comp, x, y));
  for (const p of s.steps) rooms.delete(at(comp, (p[0][0] + p[2][0]) / 2, (p[0][1] + p[2][1]) / 2)); // a stairwell's number is its landing's: walked through
  const floorMask = onFloor(s);
  const pub = (c) => c && !outside.has(c) && !rooms.has(c);
  const nodes = [], edges = new Set(), key = (a, b) => (a < b ? `${a},${b}` : `${b},${a}`);
  const add = (x, y, o = {}) => { nodes.push({ id: nodes.length, x, y, f, ...o }); return nodes[nodes.length - 1]; };
  // exactly, too: the raster's half-unit grain can slip a way through a thin wall's end
  const lines = [...s.walls.map(([p]) => p), ...s.fills].flatMap((p) => p.slice(1).map((q, k) => [p[k], q]));
  const clean = (a, b) => !lines.some(([c, d]) => crosses([a.x, a.y], [b.x, b.y], c, d));
  const link = (a, b, door = false) => { if (a !== b && (door || clean(a, b))) edges.add(key(a.id, b.id)); };
  // corridor points: a lattice, each pulled to the middle of a corridor it is in, across the corridor
  const run = (x, y, dx, dy) => { let a = 0, b = 0; while (at(shut, x - dx * (a + 0.5), y - dy * (a + 0.5)) >= CLEAR && a < 200) a += 0.5; while (at(shut, x + dx * (b + 0.5), y + dy * (b + 0.5)) >= CLEAR && b < 200) b += 0.5; return [a, b]; };
  const seen = new Map();
  for (let y = 130 + STEP / 2; y < 1130; y += STEP) for (let x = 120 + STEP / 2; x < 1120; x += STEP) {
    if (at(shut, x, y) < CLEAR || !pub(at(comp, x, y))) continue;
    const [l, r] = run(x, y, 1, 0), [u, d] = run(x, y, 0, 1), w = l + r, h = u + d, wide = w > 30 && h > 30;
    if (wide && (Math.round((x - 120) / STEP - 0.5) % 3 || Math.round((y - 130) / STEP - 0.5) % 3)) continue; // a hall: a sparser lattice
    const X = w <= 0.6 * h && w < 40 ? x + (r - l) / 2 : x, Y = h <= 0.6 * w && h < 40 ? y + (d - u) / 2 : y;
    const k = `${Math.round(X / 2)},${Math.round(Y / 2)}`, mid = w <= 0.6 * h && w < 40 ? 0 : h <= 0.6 * w && h < 40 ? 1 : null; // the corridor it is in runs down the plan (0) or across it (1)
    if (!seen.has(k)) seen.set(k, add(X, Y, { c: at(comp, X, Y), wide, mid }));
  }
  const lattice = [...nodes];
  const near = (p, within, ok = () => true) => lattice.filter((q) => q.c && q !== p && Math.hypot(q.x - p.x, q.y - p.y) <= within && ok(q)).sort((a, b) => Math.hypot(a.x - p.x, a.y - p.y) - Math.hypot(b.x - p.x, b.y - p.y));
  for (const a of lattice) for (const b of near(a, STEP * (a.wide ? 4.5 : 1.6))) if (a.c === b.c && sees(shut, a, b, CLEAR)) link(a, b);
  /** join a fixed point to the corridor points it sees (the nearest few) */
  const join = (p, d = shut, clear = CLEAR, within = 25) => { let n = 0; for (const q of near(p, within)) if (n < 3 && sees(d, p, q, clear)) { link(p, q); n++; } return n; };
  // doors: a point at each, the rooms it opens, its way out to the middle of the corridor
  for (const p of s.doors) {
    const [a, b] = [p[0], p[p.length - 1]], x = (a[0] + b[0]) / 2, y = (a[1] + b[1]) / 2, len = Math.hypot(b[0] - a[0], b[1] - a[1]);
    if (len < 3 || (BARRED[f] ?? []).some(([X, Y]) => Math.hypot(X - x, Y - y) < 12)) continue;
    const nx = -(b[1] - a[1]) / len, ny = (b[0] - a[0]) / len, door = add(x, y, { door: true, r: [], sides: [], outs: [] });
    for (const sgn of [1, -1]) {
      let t = 0.5; while (t < 14 && !at(comp, x + sgn * nx * t, y + sgn * ny * t)) t += 0.5;
      const c = at(comp, x + sgn * nx * t, y + sgn * ny * t);
      if (!c) { if (!at(floorMask, x + sgn * nx * t, y + sgn * ny * t)) door.out = true; continue; } // opens off the floor: outdoors
      door.sides.push(c);
      if (rooms.has(c)) { door.r.push(...rooms.get(c)); continue; }
      if (!pub(c)) { door.out = true; continue; }
      // the middle of the corridor straight out of the door
      let best = t, bd = 0; for (let k = t; k < t + 30; k += 0.5) { const v = at(open, x + sgn * nx * k, y + sgn * ny * k); if (v < DOOR_CLEAR) break; if (v > bd) { bd = v; best = k; } }
      const stub = add(x + sgn * nx * best, y + sgn * ny * best, { c, fixed: true });
      door.outs.push(stub); link(door, stub, true); join(stub); // straight out through the door: the walls are drawn whole, the door a mark on them
    }
    if (door.outs.length === 2) door.pass = { x, y, nx, ny, half: len / 2 };
  }
  // stairs: a point in the middle of each drawing (flights that touch are one staircase)
  const blocks = [];
  for (const p of s.steps) {
    const xs = p.map((q) => q[0]), ys = p.map((q) => q[1]), b = [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
    const hit = blocks.find((o) => b[0] <= o[2] + 2 && o[0] <= b[2] + 2 && b[1] <= o[3] + 2 && o[1] <= b[3] + 2);
    if (hit) { hit[0] = Math.min(hit[0], b[0]); hit[1] = Math.min(hit[1], b[1]); hit[2] = Math.max(hit[2], b[2]); hit[3] = Math.max(hit[3], b[3]); } else blocks.push(b);
  }
  const stairs = blocks.filter((b) => (b[2] - b[0]) * (b[3] - b[1]) >= 60).map((b) => add((b[0] + b[2]) / 2, (b[1] + b[3]) / 2, { k: 's', fixed: true }));
  for (const st of stairs) if (!join(st, shut, 0.5)) join(st, open, 0.5, 35);
  for (const ends of LINKS[f] ?? []) {
    const [a, b] = ends.map(([x, y]) => nodes.find((n) => n.door && n.x === x && n.y === y) ?? add(x, y, { c: at(comp, x, y), fixed: true }));
    if ([a, b].some((n) => !n.door && !join(n))) throw new Error(`floor ${f}: a link's end at (${ends}) joins no corridor`);
    link(a, b, true);
  }
  // lifts: in front of the cabin, on the corridor's side
  const lifts = [];
  for (const p of s.lifts) {
    const cx = p.reduce((a, q) => a + q[0], 0) / p.length, cy = p.reduce((a, q) => a + q[1], 0) / p.length;
    if (lifts.some((l) => Math.hypot(l.ix - cx, l.iy - cy) < 6)) continue;
    let best = null;
    for (let r = 1; r < 16 && !best; r += 0.5) for (let a = 0; a < 16 && !best; a++) { const x = cx + r * Math.cos((a * Math.PI) / 8), y = cy + r * Math.sin((a * Math.PI) / 8); if (at(shut, x, y) >= CLEAR && pub(at(comp, x, y))) best = [x, y]; }
    if (!best) { log.push(`floor ${f}: a lift at (${cx.toFixed(0)}, ${cy.toFixed(0)}) with no corridor by it`); continue; }
    const l = add(...best, { k: 'l', fixed: true, ix: cx, iy: cy }); lifts.push(l); join(l);
  }
  /** the space a point stands in, or the nearest one to it (a flight's middle is on its railing) */
  function spaceAt({ x, y }) { for (let r = 0; r < 6; r += 0.5) for (const [dx, dy] of [[r, 0], [-r, 0], [0, r], [0, -r]]) { const c = at(comp, x + dx, y + dy); if (c) return c; } return 0; }
  /** joins one piece of space c to the nearest other one; false: it is one piece already */
  function bridge(c) {
    const piece = new Map(), next = new Map(nodes.map((n) => [n.id, []]));
    for (const e of edges) { const [a, b] = e.split(',').map(Number); next.get(a).push(b); next.get(b).push(a); }
    const mine = nodes.filter((n) => n.c === c), first = [mine[0].id];
    piece.set(mine[0].id, 1); while (first.length) for (const b of next.get(first.pop())) if (!piece.has(b)) { piece.set(b, 1); first.push(b); }
    if (mine.every((n) => piece.has(n.id))) return false;
    const pixel = (n) => { let best = -1, bd = 1e9; const [X, Y] = px(n.x, n.y).map(Math.floor); for (let dy = -12; dy <= 12; dy++) for (let dx = -12; dx <= 12; dx++) { const d = dx * dx + dy * dy; if (d < bd && comp[(Y + dy) * N + X + dx] === c) { bd = d; best = (Y + dy) * N + X + dx; } } return best; };
    const goal = new Map(), from = new Map(), q = [];
    for (const n of mine) { const i = pixel(n); if (piece.has(n.id)) { if (!from.has(i)) { from.set(i, n); q.push(i); } } else goal.set(i, n); }
    for (let k = 0; k < q.length; k++) {
      const i = q[k];
      if (goal.has(i)) {
        const way = []; let j = i; for (; typeof from.get(j) === 'number'; j = from.get(j)) way.unshift({ x: 120 + (j % N + 0.5) / R, y: 130 + (Math.floor(j / N) + 0.5) / R });
        // pulled straight: from each point to the farthest it sees
        let p = from.get(j), m = 0; const end = goal.get(i), free = (a, b) => sees(shut, a, b, CLEAR) && clean(a, b);
        while (m < way.length && !free(p, end)) { let far = m; for (let t = m; t < way.length; t++) if (free(p, way[t])) far = t; const w = add(way[far].x, way[far].y, { c, fixed: true }); link(p, w, true); p = w; m = far + 1; }
        link(p, end, true);
        return true;
      }
      for (const j of [i - 1, i + 1, i - N, i + N]) if (comp[j] === c && !from.has(j)) { from.set(j, i); q.push(j); }
    }
    throw new Error(`floor ${f}: a space in pieces with no way between them`);
  }
  // one space is one piece: where the lattice skipped a step (a hall narrowing to a corridor, a landing behind a
  // railing), the shortest free way through the space joins its pieces
  for (const c of new Set(nodes.map((n) => (n.c = n.door ? 0 : spaceAt(n))).filter(pub))) while (bridge(c));
  // a corridor beside an open landing: its points are pulled to the landing's middle, so the way swung round by it; where
  // two points see each other and the way between them is much longer than that, they are joined
  const next = new Map(nodes.map((n) => [n.id, new Map()])), far = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
  for (const e of edges) { const [a, b] = e.split(',').map(Number), d = far(nodes[a], nodes[b]); next.get(a).set(b, d); next.get(b).set(a, d); }
  const within = (a, b, most) => { // is there a way from a to b no longer than `most`
    const best = new Map([[a.id, 0]]), q = [a.id];
    while (q.length) { const i = q.shift(); for (const [j, d] of next.get(i)) { const w = best.get(i) + d; if (w <= most && w < (best.get(j) ?? Infinity)) { if (j === b.id) return true; best.set(j, w); q.push(j); } } }
    return false;
  };
  const walked = nodes.filter((n) => !n.door && !n.k && !n.wide && pub(n.c));
  const pairs = walked.flatMap((a) => walked.filter((b) => b.id > a.id && b.c === a.c && far(a, b) <= 25).map((b) => [a, b])).sort(([a, b], [c, d]) => far(a, b) - far(c, d));
  for (const [a, b] of pairs) { const d = far(a, b); if (within(a, b, d * 1.3) || !sees(shut, a, b, CLEAR) || !clean(a, b)) continue; link(a, b); next.get(a.id).set(b.id, d); next.get(b.id).set(a.id, d); }
  // corridors drawn straight: a point between two others it doesn't turn goes, while they see each other
  const adj = () => { const m = new Map(nodes.map((n) => [n.id, new Set()])); for (const e of edges) { const [a, b] = e.split(',').map(Number); m.get(a).add(b); m.get(b).add(a); } return m; };
  for (let changed = true; changed;) {
    changed = false; const m = adj();
    for (const n of nodes) {
      if (n.gone || n.fixed || n.door || n.k || m.get(n.id).size !== 2) continue;
      const [a, b] = [...m.get(n.id)].map((i) => nodes[i]);
      if (a.door || b.door || !sees(shut, a, b, CLEAR) || !clean(a, b)) continue;
      edges.delete(key(a.id, n.id)); edges.delete(key(b.id, n.id)); link(a, b); n.gone = true; m.get(a.id).delete(n.id); m.get(b.id).delete(n.id); m.get(a.id).add(b.id); m.get(b.id).add(a.id); changed = true;
    }
  }
  for (const n of nodes) if (!n.gone && !n.door && !n.k && !n.fixed && adj().get(n.id).size === 0) n.gone = true;
  const left = nodes.filter((n) => !n.gone), axes = middles(left, shut, (x, y) => pub(at(comp, x, y)));
  // between two points with no line in common, on no crossing ones, a way is drawn straight from line to line: where
  // that would cut a wall, the points keep to themselves
  const foot = (n, i) => { const [dir, c] = axes[i]; return dir ? { x: n.x, y: c } : { x: c, y: n.y }; };
  const meet = (i, j) => { const [a, b] = axes[i][0] ? [axes[j], axes[i]] : [axes[i], axes[j]]; return !a[0] && !!b[0] && a[1] >= b[2] && a[1] <= b[3] && b[1] >= a[2] && b[1] <= a[3]; };
  const ways = [...edges].map((e) => e.split(',').map((i) => nodes[i])).filter(([a, b]) => !a.gone && !b.gone && !a.door && !b.door);
  for (let changed = true; changed;) {
    changed = false;
    for (const [a, b] of ways) if (!a.on.some((l) => b.on.includes(l))) for (const i of a.on.length ? a.on : [-1]) for (const j of b.on.length ? b.on : [-1]) {
      if (i === j || (i >= 0 && j >= 0 && (meet(i, j) || [...a.on, ...b.on].some((l) => meet(i, l) && meet(l, j)))) || clean(i < 0 ? a : foot(a, i), j < 0 ? b : foot(b, j))) continue;
      a.on = a.on.filter((l) => l !== i); b.on = b.on.filter((l) => l !== j); changed = true;
    }
  }
  return { nodes: left, axes, edges: [...edges].map((e) => e.split(',').map(Number)), stairs, lifts, open, shut, comp, rooms, outside };
}

// ---- all floors, joined by Uni-Q's stairs, lifts and exits -----------------------------------------------------------
export function build(log = []) {
  const floors = {}, read = (f) => fs.readFileSync(path.join(here, `floor-${f}.svg`), 'utf8');
  for (let f = 0; f <= 5; f++) floors[f] = floorGraph(f, read(f), log);
  // the basement of ours: what is inside its shell (the floor file's "base"; a door's mark is drawn H up its wall)
  const base = polylines(/ id="base" d="([^"]*)"/.exec(read(0))[1])[0];
  const inBase = (x, y) => base.slice(1).reduce((odd, [bx, by], k) => { const [ax, ay] = base[k]; return (ay > y) !== (by > y) && x < ax + ((y - ay) * (bx - ax)) / (by - ay) ? !odd : odd; }, false);
  for (const k of ['nodes', 'stairs', 'lifts']) floors[0][k] = floors[0][k].filter((n) => inBase(n.x, n.y + (n.door ? H : 0)));
  const ours0 = (o) => o.f === 0 && inBase(...fromMain(o.u, o.v)), moved = new Map(); // Uni-Q's point -> ours
  const byId = new Map(); let id = 0;
  const out = { n: [], e: [], a: [] };
  const put = (n, extra) => { const [u, v] = toMain(n.x, n.y), o = { id: ++id, f: n.f, u: +u.toFixed(4), v: +v.toFixed(4), ...extra }; byId.set(n, o); out.n.push(o); return o; };
  // Uni-Q's floor-linking points, each moved to our drawing of it: same kind, nearest on its floor
  const taken = new Set();
  for (const o of OLD.n.filter((n) => (n.f >= 1 && (n.k || n.name || n.r?.some((r) => !/^\d/.test(r)))) || (n.k && ours0(n)))) {
    const [x, y] = fromMain(o.u, o.v), F = floors[o.f];
    const pool = o.k === 's' ? F.stairs : o.k === 'l' ? F.lifts : o.k === 'x' || o.s === 0 ? F.nodes.filter((n) => n.door && n.out) : F.nodes;
    const by = (p) => p.filter((n) => !taken.has(n)).sort((a, b) => Math.hypot(a.x - x, a.y - y) - Math.hypot(b.x - x, b.y - y))[0];
    let near = by(pool);
    if (pool !== F.nodes && !(near && Math.hypot(near.x - x, near.y - y) <= 40)) near = by(F.nodes.filter((n) => n.door)); // an exit onto a porch: the nearest door
    const dist = near ? Math.hypot(near.x - x, near.y - y) : Infinity;
    if (!near || dist > 40) { log.push(`floor ${o.f}: Uni-Q's ${o.k ?? 'point'} ${o.name ?? o.g ?? o.id} has nothing of ours within 40 units`); continue; }
    if (o.k) taken.add(near);
    moved.set(o.id, near);
    const { id: _i, f: _f, u: _u, v: _v, ...keep } = o;
    near.old = { ...(near.old ?? {}), ...keep, r: [...(near.old?.r ?? []), ...(o.r ?? [])] };
    if (dist > 15) log.push(`floor ${o.f}: Uni-Q's ${o.k ?? 'point'} ${o.name ?? o.g ?? o.id} moved ${dist.toFixed(0)} units to ours`);
  }
  // Uni-Q's rooms our map doesn't number: the doors of our room its point is in, else our door nearest it, not one out
  // (the basement's too: Uni-Q writes a room's letter in Cyrillic, our labels in Latin)
  const latin = (r) => r.replace(/[\u0430\u0431\u0432\u0441]/g, (c) => 'abvc'['\u0430\u0431\u0432\u0441'.indexOf(c)]);
  for (const o of OLD.n.filter((n) => (n.f >= 1 || ours0(n)) && n.r)) {
    const [x, y] = fromMain(o.u, o.v), ours = new Set(LABELS[o.f].map((l) => l[2])), ROOM = o.f ? ROOMS : ROOM0;
    const F = floors[o.f], c = at(F.comp, x, y), doors = F.nodes.filter((n) => n.door);
    const d = F.rooms.has(c) ? doors.filter((n) => n.sides.includes(c)) // inside a room of ours: its doors
      : doors.filter((n) => !n.out && Math.hypot(n.x - x, n.y - y) <= 25).sort((a, b) => Math.hypot(a.x - x, a.y - y) - Math.hypot(b.x - x, b.y - y)).slice(0, 1);
    for (const r of o.r.map(latin)) if (ROOM.test(r) && !ours.has(r)) for (const n of d) n.r = [...n.r, r];
  }
  // our stairs and lifts Uni-Q's graph lacks: a new id each, shared by the ones above each other
  let next = 100;
  for (const k of ['s', 'l']) for (let f = 0; f <= 5; f++) for (const n of floors[f][k === 's' ? 'stairs' : 'lifts']) {
    if (n.old?.g != null) continue;
    const same = [];
    for (let g = 0; g <= 5; g++) for (const m of floors[g][k === 's' ? 'stairs' : 'lifts']) if (Math.hypot(m.x - n.x, m.y - n.y) < 10) same.push(m);
    const g = same.find((m) => m.old?.g != null)?.old.g ?? next++;
    for (const m of same) if (m.old?.g == null) m.old = { ...(m.old ?? {}), k, g };
  }
  const shutStairs = new Set(Object.entries(CLOSED).flatMap(([f, pts]) => pts.map(([x, y]) => {
    const st = floors[f].stairs.find((n) => Math.hypot(n.x - x, n.y - y) < 10);
    if (!st) throw new Error(`floor ${f}: no staircase at (${x}, ${y}) to close`);
    return st.old.g;
  })));
  for (let f = 0; f <= 5; f++) {
    const F = floors[f], line = new Map(); // the floor's middle line -> its place in out.a, the ones points stand on
    const onLine = (i) => { if (!line.has(i)) { const [dir, c, lo, hi] = F.axes[i]; line.set(i, out.a.push([...toMain(...(dir ? [lo, c] : [c, lo])), ...toMain(...(dir ? [hi, c] : [c, hi]))].map((x) => +x.toFixed(5))) - 1); } return line.get(i); };
    for (const n of F.nodes) {
      if (n.k === 's' && shutStairs.has(n.old?.g)) continue;
      const r = [...new Set([...(n.r ?? []), ...(n.old?.r ?? [])])], { r: _r, ...old } = n.old ?? {};
      if ((n.k === 's' || n.k === 'l') && n.old?.g == null) continue; // a flight with no floor to lead to
      const shut = !n.k && ZONES.some(({ floor, box: [u0, v0, u1, v1] }) => floor === f && n.x >= 120 + u0 * 1000 && n.x <= 120 + u1 * 1000 && n.y >= 130 + v0 * 1000 && n.y <= 130 + v1 * 1000); // walked only to a room in it (route.ts BACKUP)
      put(n, { ...(n.k ? { k: n.k } : {}), ...(shut ? { b: true } : {}), ...old, ...(r.length ? { r } : {}), ...(n.on.length ? { on: n.on.map(onLine) } : {}) });
    }
    for (const [a, b] of F.edges) { const A = byId.get(F.nodes.find((n) => n.id === a)), B = byId.get(F.nodes.find((n) => n.id === b)); if (A && B) out.e.push([A.id, B.id]); }
  }
  // the yard, the canteen and the north hall as Uni-Q's graph has them; a way of theirs that comes indoors ends at our
  // drawing of its point (a staircase: the door out by it, not through its wall), else at our corridor point nearest it
  const yard = new Map(), old = new Map(OLD.n.map((n) => [n.id, n])), halls = floors[0].nodes.filter((n) => !n.door && byId.has(n)), outs = floors[0].nodes.filter((n) => n.door && n.out && byId.has(n));
  for (const o of OLD.n.filter((n) => n.f === 0 && !ours0(n))) {
    const c = { ...o, id: ++id }, level = moved.get(OLD.n.find((n) => n.s === 0 && n.g === o.g)?.id);
    if (level) { const [u, v] = toMain(level.x, level.y + 2 * H); Object.assign(c, { u: +u.toFixed(4), v: +v.toFixed(4) }); } // a level door's other side: out in front of our drawing of it
    if (CANTEEN[o.id]) { const [u, v] = toMain(...CANTEEN[o.id]); Object.assign(c, { u: +u.toFixed(4), v: +v.toFixed(4) }); }
    yard.set(o.id, c); out.n.push(c);
  }
  for (const pair of OLD.e) {
    const [a, b] = yard.has(pair[0]) ? pair : [pair[1], pair[0]], B = old.get(b);
    if (!yard.has(a) || B?.f !== 0) continue;
    if (yard.has(b)) { if (a === pair[0]) out.e.push([yard.get(a).id, yard.get(b).id]); continue; }
    const [x, y] = fromMain(B.u, B.v), to = moved.get(b) ?? halls.sort((p, q) => Math.hypot(p.x - x, p.y - y) - Math.hypot(q.x - x, q.y - y))[0];
    const by = to.k === 's' && outs.find((n) => Math.hypot(n.x - to.x, n.y - to.y) <= 40);
    if (byId.has(to)) out.e.push([yard.get(a).id, byId.get(by || to).id]);
  }
  // what no way reaches goes (a closed room's door, a wing walled off)
  const adj = new Map(out.n.map((n) => [n.id, []]));
  for (const [a, b] of out.e) { adj.get(a).push(b); adj.get(b).push(a); }
  const groups = new Map(); for (const n of out.n) if (n.g != null && n.k) groups.set(n.k + n.g, [...(groups.get(n.k + n.g) ?? []), n.id]);
  for (const ids of groups.values()) for (const a of ids) adj.get(a).push(...ids.filter((b) => b !== a));
  let reach = new Set(); // the largest piece
  for (const n of out.n) {
    if (reach.has(n.id) || reach.size > out.n.length / 2) continue;
    const got = new Set([n.id]), q = [n.id];
    while (q.length) for (const b of adj.get(q.pop())) if (!got.has(b)) { got.add(b); q.push(b); }
    if (got.size > reach.size) reach = got;
  }
  const lost = out.n.filter((n) => !reach.has(n.id));
  if (lost.some((n) => n.r?.length || n.k)) log.push(`unreached: ${lost.filter((n) => n.r?.length || n.k).map((n) => `${n.f}:${n.k ?? ''}${n.g ?? ''}${n.r?.join('/') ?? ''}`).join(' ')}`);
  out.n = out.n.filter((n) => reach.has(n.id));
  // the exits in Uni-Q's order (the app lists them so: the main entrance first)
  const rank = new Map(OLD.n.filter((n) => n.k === 'x').map((n, i) => [n.name, i]));
  out.n.sort((a, b) => (a.k === 'x' ? rank.get(a.name) ?? 99 : 99) - (b.k === 'x' ? rank.get(b.name) ?? 99 : 99)); out.e = out.e.filter(([a]) => reach.has(a));
  return { graph: out, floors };
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const log = [], { graph } = build(log);
  fs.writeFileSync(path.join(web, '../server/kbtu/map_graph_kbtu.json'), `${JSON.stringify(graph).replace(/[^\x00-\x7f]/g, (c) => `\\u${c.charCodeAt(0).toString(16).padStart(4, '0')}`)}\n`);
  for (const l of log) console.log(l);
  console.log(`${graph.n.length} points, ${graph.e.length} ways`);
}
