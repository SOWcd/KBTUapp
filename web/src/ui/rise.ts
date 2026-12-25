// The rise: a sheet grows out of what was tapped (an event's card, a club's row, a game's cover) and goes back into it
// on Back: one movement for all of them, run by ui/Sheet on its own clock and curve. The tap marks its thing
// (lib/state/sheets riseFrom). The sheet starts as that thing: in its place, at its width, cut to its shape; the cut
// opens while it moves home, and Back is the same path the other way from wherever it stands. The thing itself never
// moves or hides: the sheet covers it from the first frame to the last, so nothing is on the screen twice.
// What of the sheet lies on the thing: the part marked data-rise (an event's picture, a game's cover), else its top.
// Transforms and one opacity alone, so the phone's compositor runs it whatever the page is busy with (a clip-path
// was drawn by the page, frame by frame: late frames on a slow phone): the panel's own box is the cut, stretched from
// the thing's shape to its own, and each of its children is stretched back, so what is in it only moves and grows whole.
// Nothing is copied and nothing is laid out again.

/** the sheet as the tapped thing, in the panel's own coordinates: the cut (l, t, w, h) and where its content stands
 *  (a point u of it at x + k * u) */
export type Start = { l: number; t: number; w: number; h: number; x: number; y: number; k: number; pw: number; ph: number };

/** for a panel that stands at rest (no transform of its own);
 *  null: the thing is gone or off the screen, the sheet moves the plain way */
export function tapped(panel: HTMLElement, from: Element): Start | null {
  const s = from.getBoundingClientRect();
  if (!from.isConnected || !s.width || !s.height || s.bottom <= 0 || s.top >= innerHeight || s.right <= 0 || s.left >= innerWidth) return null;
  const p = panel.getBoundingClientRect();
  if (!p.width || !p.height) return null;
  let m = panel.querySelector('[data-rise]')?.getBoundingClientRect();
  if (m && (!m.width || m.top < p.top - 1 || m.bottom > p.bottom + 1)) m = undefined; // scrolled away: the sheet's top stands in
  // the thing's shape inside that part, as large as fits, in its middle; the sheet's top: all its width
  let w = p.width, x = 0, y = 0;
  if (m) { w = Math.min(m.width, (m.height * s.width) / s.height); x = m.left - p.left + (m.width - w) / 2; y = m.top - p.top + (m.height - (w * s.height) / s.width) / 2; }
  const k = s.width / w, l = s.left - p.left, t = s.top - p.top;
  return { l, t, w: s.width, h: s.height, x: l - k * x, y: t - k * y, k, pw: p.width, ph: p.height };
}

/** a CSS cubic-bezier() as progress over time, both 0..1 */
export function curve(css: string): (u: number) => number {
  const n = css.match(/-?\d*\.?\d+/g)?.map(Number), [x1, y1, x2, y2] = n?.length === 4 ? n : [0.32, 0.72, 0, 1];
  const at = (a: number, b: number, t: number) => 3 * (1 - t) * (1 - t) * t * a + 3 * (1 - t) * t * t * b + t * t * t;
  return (u) => {
    let lo = 0, hi = 1;
    for (let i = 0; i < 20; i++) { const mid = (lo + hi) / 2; if (at(x1, x2, mid) < u) lo = mid; else hi = mid; }
    return at(y1, y2, (lo + hi) / 2);
  };
}

const STEPS = 24; // one a frame of the sheet's 380 ms: the children's way back is no curve a browser has

/** The way as keyframes even in time: the first list is the panel's, then one for each of its children, in order.
 *  `at`: for a moment u (0..1) how open it is (0 the thing, 1 at rest), how solid, and how far off its place (px down) */
export function way(panel: HTMLElement, g: Start, at: (u: number) => { open: number; solid: number; dy?: number }): Keyframe[][] {
  const kids = ([...panel.children] as HTMLElement[]).map((c) => ({ x: c.offsetLeft, y: c.offsetTop, w: c.offsetWidth, h: c.offsetHeight }));
  const out: Keyframe[][] = [[], ...kids.map(() => [])];
  for (let i = 0; i <= STEPS; i++) {
    const { open, solid, dy = 0 } = at(i / STEPS), mix = (a: number, b: number) => a + (b - a) * open;
    const sx = mix(g.w, g.pw) / g.pw, sy = mix(g.h, g.ph) / g.ph, l = mix(g.l, 0), t = mix(g.t, 0), k = mix(g.k, 1), x = mix(g.x, 0), y = mix(g.y, 0);
    // (each turns about its own middle)
    out[0].push({ transform: `translate(${l - (g.pw / 2) * (1 - sx)}px, ${t + dy - (g.ph / 2) * (1 - sy)}px) scale(${sx}, ${sy})`, opacity: solid });
    const ax = k / sx, ay = k / sy;
    kids.forEach((c, j) => out[j + 1].push({ transform: `translate(${(x + k * c.x - l) / sx - c.x - (c.w / 2) * (1 - ax)}px, ${(y + k * c.y - t) / sy - c.y - (c.h / 2) * (1 - ay)}px) scale(${ax}, ${ay})` }));
  }
  return out;
}
