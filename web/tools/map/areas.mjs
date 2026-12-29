// Each room's floor on our map as an outline: the campus map lights a found room's whole floor, not a ring on its
// number (lib/mapgl.ts areasOf). Read off the floor files: a room is the `$room` shape (a rect, or a path of strips)
// its number stands in; a named place (data-t) every shape one of its names stands in.
// `node tools/map/areas.mjs` writes src/assets/map/areas.json; map.test.ts fails while it is stale.
//   { floor: { room or name: [outline, ...] } }, an outline [u, v, u, v, ...] in fractions of our frame
import { labelsOf } from './labels.mjs';

const FRAME = [120, 130, 1000], G = 2, RISE = 7; // the frame in the files' units; the grid: half a unit, the files' own step
const num = (s, k) => new RegExp(`\\s${k}="([^"]*)"`).exec(s)?.[1];

/** a path's or a rect's closed pieces as [[x, y], ...] (the room shapes use M, H, V, L and Z only) */
function pieces(tag) {
  if (tag.startsWith('<rect')) {
    const [x, y, w, h] = ['x', 'y', 'width', 'height'].map((k) => +num(tag, k));
    return [[[x, y], [x + w, y], [x + w, y + h], [x, y + h]]];
  }
  const out = []; let at = [0, 0];
  for (const [, c, args] of (num(tag, 'd') ?? '').matchAll(/([MLHVZ])([^MLHVZ]*)/g)) {
    const n = args.trim().split(/[\s,]+/).filter(Boolean).map(Number);
    if (c === 'M') out.push([]);
    if (c === 'Z') continue;
    for (let i = 0; i < n.length; i += c === 'H' || c === 'V' ? 1 : 2) {
      at = c === 'H' ? [n[i], at[1]] : c === 'V' ? [at[0], n[i]] : [n[i], n[i + 1]];
      out[out.length - 1].push(at);
    }
  }
  return out;
}
const inside = (p, x, y) => p.reduce((odd, [ax, ay], i) => {
  const [bx, by] = p[(i + 1) % p.length];
  return (ay > y) !== (by > y) && x < ax + ((y - ay) * (bx - ax)) / (by - ay) ? !odd : odd;
}, false);

/** the pieces' union as one outline: filled on the half-unit grid, its edge walked and read as walls */
function outline(ps) {
  const xs = ps.flat().map((p) => p[0]), ys = ps.flat().map((p) => p[1]);
  const x0 = Math.floor(Math.min(...xs) * G) - 1, y0 = Math.floor(Math.min(...ys) * G) - 1;
  const w = Math.ceil(Math.max(...xs) * G) - x0 + 2, h = Math.ceil(Math.max(...ys) * G) - y0 + 2, on = new Uint8Array(w * h);
  for (const p of ps) { // each piece over its own box only: a room is hundreds of strips
    const px = p.map((q) => q[0]), py = p.map((q) => q[1]);
    for (let j = Math.floor(Math.min(...py) * G) - y0; j < Math.ceil(Math.max(...py) * G) - y0; j++)
      for (let i = Math.floor(Math.min(...px) * G) - x0; i < Math.ceil(Math.max(...px) * G) - x0; i++)
        if (inside(p, (x0 + i + 0.5) / G, (y0 + j + 0.5) / G)) on[j * w + i] = 1;
  }
  // the floor left in sight: a wall's top face is drawn RISE units up the sheet and hides that much of the room's
  // far end, and half a wall's width hides its sides (the light would spill over the walls)
  const raw = on.slice(), was = (i, j) => i >= 0 && j >= 0 && i < w && j < h && raw[j * w + i];
  for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) on[j * w + i] = was(i, j) && was(i - G, j) && was(i + G, j) && was(i, j - G) && was(i, j + RISE * G) ? 1 : 0;
  const full = (i, j) => i >= 0 && j >= 0 && i < w && j < h && on[j * w + i];
  const next = new Map(); // each edge of the filled cells with the inside on its right, by its start
  const edge = (a, b, c, d) => { const k = `${a},${b}`; (next.get(k) ?? next.set(k, []).get(k)).push([c, d]); };
  for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) {
    if (!on[j * w + i]) continue;
    if (!full(i, j - 1)) edge(i, j, i + 1, j);
    if (!full(i + 1, j)) edge(i + 1, j, i + 1, j + 1);
    if (!full(i, j + 1)) edge(i + 1, j + 1, i, j + 1);
    if (!full(i - 1, j)) edge(i, j + 1, i, j);
  }
  let best = [], most = 0;
  for (const [k, outs] of next) while (outs.length) {
    const loop = []; let at = k.split(',').map(Number), to = outs.pop();
    for (;;) { loop.push(at); at = to; const o = next.get(`${at[0]},${at[1]}`); if (!o?.length) break; to = o.pop(); }
    const area = Math.abs(loop.reduce((s, [ax, ay], i) => { const [bx, by] = loop[(i + 1) % loop.length]; return s + ax * by - bx * ay; }, 0));
    if (area > most) { most = area; best = loop; }
  }
  if (best.length < 4) return [];
  return walls(best.map(([i, j]) => [(x0 + i) / G, (y0 + j) / G]));
}
/**
 * The walked edge as walls. The room strips end 2-3 units apart along a wall that is straight, so a stretch of the
 * edge that stays in a band W units wide is one straight wall through the band's middle; a stretch that leaves the
 * band is a slanted or round wall, cut where it is `eps` units off its chord. Corners are where two walls meet.
 * (map.test.ts holds the outcome: an edge is level, upright, or a slanted wall longer than CUT.)
 */
export function walls(loop, W = 3.5, eps = 1.5, CUT = 8) {
  const far = (a, b, p) => { const dx = b[0] - a[0], dy = b[1] - a[1], l = Math.hypot(dx, dy); return l ? Math.abs(dx * (a[1] - p[1]) - dy * (a[0] - p[0])) / l : Math.hypot(p[0] - a[0], p[1] - a[1]); };
  const span = (pts, k) => { let lo = Infinity, hi = -Infinity; for (const p of pts) { lo = Math.min(lo, p[k]); hi = Math.max(hi, p[k]); } return hi - lo; };
  const mid = (pts, k) => pts.map((p) => p[k]).sort((a, b) => a - b)[pts.length >> 1]; // the grid's points are evenly spaced: the median is by length
  const wall = (pts, k) => ({ k, c: mid(pts, k), pts });
  const cut = (pts) => {
    const dx = span(pts, 0), dy = span(pts, 1);
    if (Math.min(dx, dy) <= W) return [wall(pts, dx < dy ? 0 : 1)];
    let at = 0, most = 0;
    for (let i = 1; i < pts.length - 1; i++) { const d = far(pts[0], pts[pts.length - 1], pts[i]); if (d > most) { most = d; at = i; } }
    if (most > eps) return [...cut(pts.slice(0, at + 1)), ...cut(pts.slice(at))];
    // straight off its chord, yet no slanted wall: a corner the tracing cut (under CUT units), or a wall whose strips drift a unit more
    return Math.max(dx, dy) <= CUT ? [] : Math.min(dx, dy) <= W + 1 ? [wall(pts, dx < dy ? 0 : 1)] : [{ k: -1, pts }];
  };
  // opened at two far corners, so neither is smoothed away
  const a = loop.reduce((m, p, i) => (p[0] + p[1] < loop[m][0] + loop[m][1] ? i : m), 0);
  const turned = [...loop.slice(a), ...loop.slice(0, a)], b = turned.reduce((m, p, i) => (p[0] + p[1] > turned[m][0] + turned[m][1] ? i : m), 0);
  const segs = [...cut(turned.slice(0, b + 1)), ...cut([...turned.slice(b), turned[0]])];
  // one wall cut in two (a strip's end stood out at the cut) is one wall again; a real step in a wall stays
  for (let i = 0; segs.length > 1 && i < segs.length;) {
    const s = segs[i], j = (i + 1) % segs.length, t = segs[j];
    if (s.k >= 0 && s.k === t.k && Math.abs(s.c - t.c) < W / 2 && span([...s.pts, ...t.pts], s.k) <= 2 * W) { segs[i] = wall([...s.pts, ...t.pts], s.k); segs.splice(j, 1); if (j < i) i--; } else i++;
  }
  const out = [], on = (p, s) => (s.k === 0 ? [s.c, p[1]] : [p[0], s.c]);
  segs.forEach((s, i) => {
    const t = segs[(i + 1) % segs.length], p = t.pts[0];
    if (s.k < 0) out.push(t.k < 0 ? p : on(p, t));
    else if (t.k < 0 || t.k === s.k) { out.push(on(p, s)); if (t.k === s.k) out.push(on(p, t)); }
    else out.push(s.k === 0 ? [s.c, t.c] : [t.c, s.c]);
  });
  return out.filter((p, i) => { const q = out[(i + 1) % out.length]; return p[0] !== q[0] || p[1] !== q[1]; });
}

/** One floor's rooms: geo is its floor file (the basement's rooms are 1 to 99) */
export function areasOf(geo, floor) {
  const shapes = geo.split('\n').filter((l) => / fill="\$room"/.test(l) && /^<(rect|path)/.test(l)).map(pieces);
  const out = {}, r4 = (n) => Math.round(n * 1e4) / 1e4;
  for (const [u, v, text, key] of labelsOf(geo.split('\n').join(''), FRAME)) {
    const names = key ? [key.replace(/^r(?=\d)/, '')] : text.split(/,\s*/).filter((t) => (floor ? /^\d{2,3}[a-z\u0430-\u0433]?$/i : /^\d{1,3}[a-z\u0430-\u0433]?$/i).test(t)); // "158, 159": one hall, two numbers
    if (!names.length) continue;
    const x = FRAME[0] + u * FRAME[2], y = FRAME[1] + v * FRAME[2];
    const shape = shapes.find((ps) => ps.some((p) => inside(p, x, y)));
    if (!shape) continue;
    const line = outline(shape).flatMap(([px, py]) => [r4((px - FRAME[0]) / FRAME[2]), r4((py - FRAME[1]) / FRAME[2])]);
    for (const name of names) if (line.length >= 6 && !(out[name] ??= []).some((l) => l.join() === line.join())) out[name].push(line);
  }
  return out;
}

export const allAreas = (read) => Object.fromEntries([0, 1, 2, 3, 4, 5].map((f) => [f, areasOf(read(`floor-${f}.svg`), f)]));

if (import.meta.url === `file://${process.argv[1]}`) {
  const { readFileSync, writeFileSync } = await import('node:fs');
  const here = new URL('.', import.meta.url);
  // plain ASCII, as labels.json
  writeFileSync(new URL('../../src/assets/map/areas.json', here), JSON.stringify(allAreas((f) => readFileSync(new URL(f, here), 'utf8'))).replace(/[^\x20-\x7e]/g, (c) => `\\u${c.charCodeAt(0).toString(16).padStart(4, '0')}`));
}
