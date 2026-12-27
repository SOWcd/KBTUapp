// The feed's side of a post's opening. The feed parts at the post like a book at a page: what stands above the row
// goes up with the post and thins out under the capsule, what stands under it goes down off the screen as one piece
// with the tab bar and the plus, and the post's own screen (Thread) is what was between them. Closing is the same
// film backwards. Only transform and opacity, on the rows in sight (a handful), on one clock with Thread's own parts.
// shortcut: on a wide window (the tabs are a side rail there) the screen fades instead; split it when someone asks.

export type Split = {
  /** how far the lower piece travels: from the row's lower edge to the screen's end */
  down: number;
  /** [element, its travel in px, does it fade] */
  parts: [HTMLElement, number, boolean][];
};

/** `up`: how far the post itself travels to its place on its screen (negative: upwards). */
export function split(row: HTMLElement, up: number): Split {
  const item = row.closest<HTMLElement>('[data-post]') ?? row, h = innerHeight, reach = Math.abs(up);
  const down = Math.max(0, Math.round(h - Math.min(row.getBoundingClientRect().bottom, h)));
  const parts: Split['parts'] = [];
  let above = true;
  for (const el of item.parentElement?.children ?? []) {
    if (el === item) { above = false; continue; }
    if (!(el instanceof HTMLElement)) continue;
    const r = el.getBoundingClientRect();
    if (above ? r.bottom > -reach && r.top < h + reach : r.top < h) parts.push([el, above ? up : down, above]);
  }
  // the bar and the plus leave the screen whole, however near its end the row is; measured where they stand at rest
  // (on the way back they are still down where the sheet's rule sent them)
  const chrome = [...document.querySelectorAll<HTMLElement>('.dock, .plus')]
    .map((el) => ({ el, r: el.getBoundingClientRect(), dy: new DOMMatrix(getComputedStyle(el).transform).m42 })).filter((c) => c.r.height > 0);
  const out = Math.max(down, ...chrome.map((c) => Math.round(h - (c.r.top - c.dy) + 8)));
  for (const c of chrome) parts.push([c.el, out, false]);
  return { down, parts };
}

/** One part's move: away (opening) or `back` to its place. The way back is the same path with the same curve, not
 *  the curve run backwards: it too starts at once and settles (run backwards it crept, then slammed into place). */
export const slide = (el: Element, by: number, fade: boolean, back: boolean, timing: KeyframeAnimationOptions): Animation => {
  const frames = [{ transform: 'translate3d(0,0,0)', opacity: 1 }, { transform: `translate3d(0,${by}px,0)`, opacity: fade ? 0 : 1 }];
  return el.animate(back ? frames.reverse() : frames, timing);
};
