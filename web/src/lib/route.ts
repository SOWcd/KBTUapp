// Indoor routes: the graph the owner edits on the main map (corridor points, stairs and lifts that repeat
// on their floors under one id, exits with their hours) and the ways over it. Points are fractions of the plan's width
// and height, as uniq-rooms.json has them; all floors share one frame, so a staircase sits at the same (u, v) on each.
import { drawn, type UV } from './routeLine';
import { parts } from './time';

/** k: stairs, lift, exit (else a corridor point); g: the staircase's or lift's id on all its floors; r: rooms whose door
 *  opens here; b: backup, only when there is no other way (the night post; the staff wing's corridor); e: an evacuation door, opened only then (*  Abylai Khan's), never a way out otherwise; h: an exit's hours Mon-Fri, Sat, Sun; s: seconds up to this stair node from
 *  the one below, 0 for a level door: the yard is floor 0 by the west stairs and floor 1 by Halyk Coworking;
 *  q: its Sunday hours hold only on first-year exam days (Kazybek bi); on: the middle lines (Graph.a) a way through here is drawn along */
export type MapNode = { id: number; f: number; u: number; v: number; k?: 's' | 'l' | 'x'; g?: number; name?: string; r?: string[]; b?: boolean; e?: boolean; h?: string[]; s?: number; q?: boolean; on?: number[] };
/** a: the corridors' straight middle lines, [u, v] to [u, v] (tools/map/graph.mjs; Uni-Q's own graph has none) */
export type Graph = { n: MapNode[]; e: [number, number][]; a?: number[][]; ver: number };
export type Mode = 'fast' | 'lift' | 'alt';
export type Pt = { f: number; u: number; v: number; on?: number[]; node?: MapNode };
/** a way's end: room: what it is called; spot: a named place, a point in a hall */
type End = Pt & { room?: string; spot?: string };
/** pts: the points walked through; line: the way as it is drawn (routeLine.ts) */
export type Leg = { f: number; pts: Pt[]; line: UV[]; up?: MapNode; to?: number };
export type Route = { mode: Mode; secs: number; legs: Leg[]; via: number[] };

// ponytail: LIFT_WAIT is a guess for a busy campus lift; measure one at a break and tune
// ponytail: one guessed scale for the whole plan (about 250 m across, the wings ~170 m apart); calibrate against a measured corridor
const PLAN_M = 250;
const WALK = 1.2, STAIR = 20, LIFT_WAIT = 75, LIFT_FLOOR = 8, BACKUP = 600; // m/s, s per flight, s, s, s for a backup point

/** a point's distance in metres on one floor; ar: the plan's height to its width */
const metres = (a: { u: number; v: number }, b: { u: number; v: number }, ar: number) => Math.hypot(a.u - b.u, (a.v - b.v) * ar) * PLAN_M;

/** An exit's hours on the Almaty day of `ts` (Mon-Fri, Sat, Sun), "" when closed all day. Almaty's clock, not the
 *  phone's: a phone abroad, or one whose old tz database still puts Almaty at UTC+6, would open the doors an hour off */
export const hoursOn = (n: MapNode, ts: number): string => { const wd = parts(ts).wd; return n.h?.[wd === 0 ? 2 : wd === 6 ? 1 : 0] ?? ''; };
/** Is an exit open at `ts` (Almaty time)? Hours per Mon-Fri, Sat, Sun, "07:00-18:00"; "22:00-07:00" runs past midnight; "" closed */
export function openAt(n: MapNode, ts: number): boolean {
  const h = hoursOn(n, ts);
  if (!h) return false;
  const p = parts(ts), [a, b] = h.split('-').map((x) => +x.slice(0, 2) * 60 + +x.slice(3)), m = p.h * 60 + p.min;
  return a <= b ? m >= a && m < b : m >= a || m < b;
}
/** Exam days only (q) on a Sunday: the app can't tell which Sundays, so the door shows closed; a way out still takes it,
 *  since anyone inside on a Sunday came for an exam and that day the uni opens Kazybek bi, not the guard post */
export const examOnly = (n: MapNode, ts: number) => !!n.q && parts(ts).wd === 0;
export const showsOpen = (n: MapNode, ts: number) => openAt(n, ts) && !examOnly(n, ts);

/** The lifts' rush: classes end at :50 and start at :00, so from :45 to :05 the lifts are packed; a guessed
 *  extra wait then. Only Monday to Friday between the 8:00 and 19:00 classes: no rush at the weekend or at night (else a Saturday evening says "rush"). Almaty's clock, as the bells ring. */
export const RUSH_WAIT = 180;
export const liftRush = (ts: number): boolean => {
  const { wd: day, h, min: m } = parts(ts);
  return day >= 1 && day <= 5 && ((m >= 45 && h >= 7 && h <= 18) || (m < 5 && h >= 8 && h <= 19));
};

type Arc = { to: number; w: number; stair?: number; lift?: boolean; level?: boolean }; // level: a level door between two floors
// built once per graph: a route asked again (each keypad press, each open exit) reuses its arcs
const built = new WeakMap<Graph, { ar: number; adj: Map<number, Arc[]> }>();
function arcs(g: Graph, ar: number): Map<number, Arc[]> {
  const had = built.get(g);
  if (had?.ar === ar) return had.adj;
  const by = new Map(g.n.map((n) => [n.id, n])), adj = new Map<number, Arc[]>(g.n.map((n) => [n.id, []]));
  const add = (a: number, b: number, x: Omit<Arc, 'to'>) => { adj.get(a)!.push({ to: b, ...x }); adj.get(b)!.push({ to: a, ...x }); };
  for (const [a, b] of g.e) { const A = by.get(a), B = by.get(b); if (A && B && A.f === B.f) add(a, b, { w: metres(A, B, ar) / WALK }); }
  // a staircase links each of its floors to the next it reaches (one from 3 to 5 skips 4); a lift any two, with the wait.
  // Two points of one on a floor (its two flights, two cabins) are no way across: that is walked
  const groups = new Map<string, MapNode[]>();
  for (const n of g.n) if ((n.k === 's' || n.k === 'l') && n.g != null) groups.set(`${n.k}${n.g}`, [...(groups.get(`${n.k}${n.g}`) ?? []), n]);
  for (const ns of groups.values()) {
    ns.sort((a, b) => a.f - b.f);
    ns.forEach((a) => ns.filter((b) => b.f > a.f).forEach((b, _, up) => {
      if (a.k === 'l') add(a.id, b.id, { w: LIFT_WAIT + LIFT_FLOOR * (b.f - a.f), lift: true });
      else if (b.f === up[0].f) add(a.id, b.id, { w: b.s ?? STAIR * (b.f - a.f), stair: a.g, level: b.s === 0 });
    }));
  }
  built.set(g, { ar, adj });
  return adj;
}

/** Where a room, or any point, joins the graph: the point its door opens onto (r), else the nearest spot on a corridor of
 *  its floor (the room's number sits in the room; its door is on the corridor beside it). [node, seconds to walk there,
 *  the spot on the corridor: drawn, so the line leaves the room straight into the corridor, not through walls] */
export type At = [number, number, { u: number; v: number }?];
export function attach(g: Graph, p: Pt, ar: number, name?: string): At[] {
  const named = name ? g.n.filter((n) => n.f === p.f && (n.r?.includes(name) || n.name === name)) : []; // a hall has several doors
  if (named.length) return named.map((n): At => [n.id, 0]);
  const by = new Map(g.n.map((n) => [n.id, n]));
  let best: At[] = [], bd = Infinity;
  for (const [a, b] of g.e) {
    const A = by.get(a), B = by.get(b);
    if (!A || !B || A.f !== p.f || B.f !== p.f) continue;
    const dx = B.u - A.u, dy = (B.v - A.v) * ar, L = dx * dx + dy * dy;
    const t = L ? Math.max(0, Math.min(1, ((p.u - A.u) * dx + (p.v - A.v) * ar * dy) / L)) : 0;
    const q = { u: A.u + dx * t, v: A.v + (dy * t) / ar }, d = metres(p, q, ar);
    if (d < bd) { bd = d; best = [[a, (d + metres(q, A, ar)) / WALK, q], [b, (d + metres(q, B, ar)) / WALK, q]]; }
  }
  if (!best.length) for (const n of g.n) if (n.f === p.f && metres(p, n, ar) < bd) { bd = metres(p, n, ar); best = [[n.id, bd / WALK]]; }
  return best;
}

// ponytail: Dijkstra scanning only the open front (corridors keep it to tens of points); a heap if that ever grows past hundreds
function shortest(backup: (id: number) => boolean, adj: Map<number, Arc[]>, from: At[], to: Map<number, number>, ok: (a: Arc) => boolean, extra: (a: Arc) => number) {
  const dist = new Map<number, number>(), prev = new Map<number, number>(), open = new Set<number>();
  for (const [id, w] of from) if (w < (dist.get(id) ?? Infinity)) { dist.set(id, w); open.add(id); }
  let best = Infinity, end = -1;
  for (;;) {
    let cur = -1, cd = Infinity;
    for (const id of open) { const d = dist.get(id)!; if (d < cd) { cur = id; cd = d; } }
    if (cur < 0 || cd >= best) break;
    open.delete(cur);
    const last = to.get(cur);
    if (last != null && cd + last < best) { best = cd + last; end = cur; }
    for (const a of adj.get(cur) ?? []) {
      if (!ok(a)) continue;
      const w = cd + a.w + extra(a) + (backup(a.to) ? BACKUP : 0);
      if (w < (dist.get(a.to) ?? Infinity)) { dist.set(a.to, w); prev.set(a.to, cur); open.add(a.to); }
    }
  }
  if (end < 0) return null;
  const ids = [end];
  while (prev.has(ids[0])) ids.unshift(prev.get(ids[0])!);
  return { secs: best, ids };
}

/** The ways from a to b: the fastest by stairs, by lift (when the floor changes), and another staircase's when it differs
 *  and is at most 30% longer. b may be a set of points (the exits open now). */
export function routes(g: Graph, ar: number, a: { at: At[]; pt: End }, b: { at: At[]; pt?: End }): Route[] {
  const adj = arcs(g, ar), by = new Map(g.n.map((n) => [n.id, n])), to = new Map(b.at.map(([id, w]) => [id, w]));
  // the staff wing's corridor (b, on a floor) is a plain one to who starts or ends in the wing
  const inside = [...a.at, ...b.at].some(([id]) => by.get(id)!.b && !by.get(id)!.k), backup = (id: number) => !!by.get(id)!.b && !(inside && !by.get(id)!.k);
  const make = (mode: Mode, r: { secs: number; ids: number[] } | null): Route | null => {
    if (!r) return null;
    // an end with a door is drawn from the door; one without, from its spot on the corridor. A room is walled off from
    // that spot, so its line starts there, as a named hall's behind glass (Halyk Co-working) does; a point close by is walked to
    const ns = r.ids.map((id) => by.get(id)!), end = (p: End, at: At[], d: MapNode): Pt[] => {
      const q = at.find((x) => x[0] === d.id)?.[2];
      if (!q) return at.length && at[0][1] === 0 ? [] : [p];
      const on = at.map(([id]) => by.get(id)!.on ?? []).reduce((x, y) => x.filter((i) => y.includes(i)));
      const spot = { f: p.f, ...q, on };
      return p.room && !(p.spot && metres(p, q, ar) < 6) ? [spot] : [p, spot];
    };
    const pts: Pt[] = [...end(a.pt, a.at, ns[0]), ...ns.map((n) => ({ f: n.f, u: n.u, v: n.v, on: n.on, node: n })),
      ...(b.pt ? end(b.pt, b.at, ns[ns.length - 1]).reverse() : [])];
    const legs: Leg[] = [{ f: pts[0].f, pts: [], line: [] }];
    for (const p of pts) {
      const leg = legs[legs.length - 1];
      if (p.f !== leg.f) { const up = leg.pts[leg.pts.length - 1]?.node; Object.assign(leg, { up, to: p.f }); legs.push({ f: p.f, pts: [], line: [] }); }
      legs[legs.length - 1].pts.push(p);
    }
    // straight up several flights: one step, "to floor 4", not a stop on each floor
    for (let i = 0; i < legs.length - 1; i++) while (legs[i + 1].pts.length === 1 && legs[i + 1].to != null) { legs[i].to = legs[i + 1].to; legs.splice(i + 1, 1); }
    for (const l of legs) l.line = drawn(l.pts, g.a ?? [], ar);
    const via = r.ids.map((id) => by.get(id)!).filter((n) => n.k === 's' || n.k === 'l').map((n) => n.g!);
    return { mode, secs: r.secs - BACKUP * r.ids.slice(1).filter(backup).length, legs, via }; // the walk, not the backup's penalty (the start point never paid it)
  };
  const fr = shortest(backup, adj, a.at, to, (x) => !x.lift, () => 0), fast = make('fast', fr);
  const out = fast ? [fast] : [];
  // no stairs reach it (Al-Farabi Hall's wing on floor 4 has only its lift): the lift's way alone, never none
  if (!fast || fast.legs.length > 1) {
    // lifts are for everyone, not a step-free mode: ride the nearest lift and take a flight by it when it
    // stops short (3 -> 1, then down to 0), never a walk to the far wing for a lift that goes all the way. A flight costs
    // more here so the lift wins wherever it is near; with stairs right by the start, as few flights as can be (lifts
    // only where they reach, else a flight at the end: the basement's 94 has no lift).
    const rides = (r: { ids: number[] } | null) => !!r && r.ids.some((id) => by.get(id)?.k === 'l');
    const flightsOf = (r: { ids: number[] } | null) => r?.ids.filter((id, i) => i > 0 && adj.get(r.ids[i - 1])!.some((x) => x.to === id && x.stair != null)).length ?? 0;
    let pen = 0;
    const few = (p: number, level = true) => { pen = p; return shortest(backup, adj, a.at, to, (x) => level || !x.level, (x) => (x.stair != null ? pen : 0)); };
    let lr = few(STAIR * 4);
    if (!rides(lr)) lr = few(STAIR * 40);
    // the yard's level door beats the lifts to it: the lift's way without that door, if it still spares some flights
    if (!rides(lr)) { lr = few(STAIR * 4, false); if (flightsOf(lr) >= flightsOf(fr)) lr = null; }
    const lift = rides(lr) ? make('lift', lr) : null;
    if (lift) { lift.secs -= pen * flightsOf(lr); out.push(lift); } // the walk, not the flights' extra cost: one per flight taken
    if (!fast) return out;
    const used = new Set(fast.via), reuse = (x: Arc) => !x.lift && x.stair != null && used.has(x.stair);
    const ar2 = shortest(backup, adj, a.at, to, (x) => !x.lift, (x) => (reuse(x) ? BACKUP : 0)), alt = make('alt', ar2);
    if (alt && alt.secs <= fast.secs * 1.3 && alt.via.some((s) => !used.has(s))) {
      // the walk, not the reused flights' extra cost
      alt.secs -= BACKUP * ar2!.ids.filter((id, i) => i > 0 && adj.get(ar2!.ids[i - 1])!.some((x) => x.to === id && reuse(x))).length;
      out.push(alt);
    }
  }
  return out;
}
