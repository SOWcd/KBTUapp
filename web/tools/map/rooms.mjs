// The one list of rooms the app knows: by floor, room -> where it stands, on the routes' sheet (planUnits.ts). The
// search, the keypad, "free now", the routes' ends and the assistant read it. Our plan (floor-N.svg) decides: a room
// stands where our plan numbers it; Uni-Q's plan (versions.json) fills in the rooms ours doesn't number, and the
// owner's route graph (map_graph.json) the ones neither prints (47).
// `node tools/map/rooms.mjs` writes src/assets/map/uniq-rooms.json; map.test.ts fails while it is stale.
import { toMain } from './graph.mjs';

const r4 = (n) => Math.round(n * 1e4) / 1e4;
const norm = (s) => s.toLowerCase().replace(/[\u0430\u0431\u0432\u0441]/g, (c) => 'abvc'['\u0430\u0431\u0432\u0441'.indexOf(c)]); // lib/map.ts normRoom

export function allRooms(labels, uniq, graph) {
  return [0, 1, 2, 3, 4, 5].map((f) => {
    const own = {}, door = {}, is = f ? /^\d{3}\p{L}?$/u : /^\d{1,3}\p{L}?$/u;
    for (const [u, v, text, key] of labels[f]) {
      const r = norm(/^r\d/.test(key) ? key.slice(1) : text);
      if (is.test(r)) (own[r] ??= []).push(toMain(120 + u * 1000, 130 + v * 1000).map(r4));
    }
    // a number printed twice: the one Uni-Q's plan has there too comes first (a route leads to the first)
    for (const [r, at] of Object.entries(own)) { const q = uniq[f][r]?.[0]; if (q) at.sort((a, b) => Math.hypot(a[0] - q[0], a[1] - q[1]) - Math.hypot(b[0] - q[0], b[1] - q[1])); }
    if (!f) for (const n of graph.n) if (n.f === f) for (const r of (n.r ?? []).map(norm)) if (is.test(r)) door[r] = [[n.u, n.v]];
    return Object.fromEntries(Object.entries({ ...door, ...uniq[f], ...own }).sort(([a], [b]) => (a < b ? -1 : 1)));
  });
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const { readFileSync, writeFileSync } = await import('node:fs');
  const read = (p) => JSON.parse(readFileSync(new URL(p, import.meta.url), 'utf8')), dir = '../../src/assets/map/';
  // plain ASCII, as labels.json
  const json = JSON.stringify(allRooms(read(`${dir}labels.json`), read(`${dir}versions.json`).rooms, read('../../../server/kbtu/map_graph.json')));
  writeFileSync(new URL(`${dir}uniq-rooms.json`, import.meta.url), json.replace(/[^\x20-\x7e]/g, (c) => `\\u${c.charCodeAt(0).toString(16).padStart(4, '0')}`) + '\n');
}
