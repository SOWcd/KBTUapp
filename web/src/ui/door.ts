// The door: a screen opens out of the round control that was tapped and goes back into it (the assistant, the map,
// the Feed, the Gallery, the News). The screen itself is what moves, its content in it from the first frame: it
// starts at the control, the control's own size, and grows out of that point to the screen's edges; Back
// shrinks it home along the same line and it melts into the control. One box, transform and opacity: the
// compositor's work alone, painted once, nothing clipped. (Was: a disc in the screen's colour that flew and burst
// before the screen showed. On a phone it read as a blackout: a dark disc on a dark page, then an empty frame.)
// The callers skip it under reduced motion (their own plain fade or rise).
export type From = { x: number; y: number; r: number; el?: HTMLElement | null };

const OPEN = 320, SHUT = 260;
// the flying screen's corners and its edge (a dark screen over a dark page has none of its own); held values: no repaint
const ROUND = '32px', EDGE = '0 0 0 1px rgba(128, 128, 128, 0.3), 0 16px 48px rgba(0, 0, 0, 0.35)';
let live: Animation[] = [];

/** whatever is still playing ends here: Back mid-open, a second opening */
function clear() {
  for (const a of live) a.cancel();
  live = [];
}

/** the panel at the control: as wide as the control, scaled about the control's own point (so it never leaves the screen) */
function small(panel: HTMLElement, from: From) {
  clear();
  const b = panel.getBoundingClientRect(), s = Math.max(0.08, (2 * from.r) / (b.width || innerWidth)), k = 1 - s;
  return `translate3d(${k * (from.x - (b.left + b.width / 2))}px, ${k * (from.y - (b.top + b.height / 2))}px, 0) scale(${s})`;
}
/** the corners and the edge, an effect of their own: a keyframe effect with a painted property in it would leave the compositor whole */
const round = (panel: HTMLElement, duration: number) => { live.push(panel.animate({ borderRadius: [ROUND, ROUND], boxShadow: [EDGE, EDGE] }, { duration })); };

/** the screen `panel` (already in its place) opens out of `from`; the returned animation is the panel's own */
export function doorOpen(panel: HTMLElement, from: From): Animation {
  const at = small(panel, from);
  round(panel, OPEN);
  live.push(panel.animate({ opacity: [0, 1] }, { duration: OPEN * 0.18, easing: 'ease-out' }));
  // off at once, then a long settle: sharp, never a bounce (a full screen has nowhere to overshoot)
  const a = panel.animate({ transform: [at, 'translate3d(0, 0, 0) scale(1)'] }, { duration: OPEN, easing: 'cubic-bezier(.3, .7, .1, 1)' });
  live.push(a);
  return a;
}

/** ...and goes back into it: the returned animation holds the panel gone until its owner takes it away */
export function doorShut(panel: HTMLElement, from: From): Animation {
  const at = small(panel, from);
  round(panel, SHUT);
  // solid most of the way, gone as it reaches the control (these two hold their end, so they are not in `live`)
  panel.animate([{ opacity: 1 }, { opacity: 1, offset: 0.5 }, { opacity: 0 }], { duration: SHUT, easing: 'linear', fill: 'forwards' });
  const a = panel.animate({ transform: ['translate3d(0, 0, 0) scale(1)', at] }, { duration: SHUT, easing: 'cubic-bezier(.4, 0, .2, 1)', fill: 'forwards' });
  // the control takes it in
  a.addEventListener('finish', () => from.el?.animate([{ transform: 'scale(1)' }, { transform: 'scale(1.12)', offset: 0.3 }, { transform: 'scale(1)' }], { duration: 320, easing: 'ease-out' }));
  return a;
}
