// The rise: a sheet grows out of what was tapped (an event's card, a club's row, a game's cover) and goes back into it
// on Back: one movement for all of them, run by ui/Sheet on its own clock and curve. The tap marks its thing
// (lib/state/sheets riseFrom). The sheet starts as that thing: in its place, at its width, cut to its shape; the cut
// opens while it moves home, and Back is the same path the other way from wherever it stands. The thing itself never
// moves or hides: the sheet covers it from the first frame to the last, so nothing is on the screen twice.
// What of the sheet lies on the thing: the part marked data-rise (an event's picture, a game's cover), else its top.
// Transform, clip and opacity of one layer; nothing is copied and nothing is laid out again.

/** the sheet as the tapped thing, for a panel that stands at rest (no transform of its own);
 *  null: the thing is gone or off the screen, the sheet moves the plain way */
export function tapped(panel: HTMLElement, from: Element): { transform: string; clipPath: string } | null {
  const s = from.getBoundingClientRect();
  if (!from.isConnected || !s.width || !s.height || s.bottom <= 0 || s.top >= innerHeight || s.right <= 0 || s.left >= innerWidth) return null;
  const p = panel.getBoundingClientRect();
  let m = panel.querySelector('[data-rise]')?.getBoundingClientRect();
  if (m && (!m.width || m.top < p.top - 1 || m.bottom > p.bottom + 1)) m = undefined; // scrolled away: the sheet's top stands in
  // the thing's shape inside that part, as large as fits, in its middle; the sheet's top: all its width
  let w = p.width, h = Math.min(p.height, (w * s.height) / s.width), x = 0, y = 0;
  if (m) { w = Math.min(m.width, (m.height * s.width) / s.height); h = (w * s.height) / s.width; x = m.left - p.left + (m.width - w) / 2; y = m.top - p.top + (m.height - h) / 2; }
  const k = s.width / w;
  const r = parseFloat(getComputedStyle(from).borderTopLeftRadius) || 0;
  // (the panel turns about its middle)
  const cx = p.width / 2, cy = p.height / 2;
  return {
    transform: `translate(${s.left - p.left - cx - k * (x - cx)}px, ${s.top - p.top - cy - k * (y - cy)}px) scale(${k})`,
    clipPath: `inset(${y}px ${p.width - x - w}px ${p.height - y - h}px ${x}px round ${r / k}px)`,
  };
}

/** the sheet at rest, in the same terms */
export const risen = (panel: HTMLElement) => ({ transform: 'translate(0px, 0px) scale(1)', clipPath: `inset(0px round ${getComputedStyle(panel).borderRadius || '0px'})` });
