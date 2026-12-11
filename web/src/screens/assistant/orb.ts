// The assistant's button in flight (lib/state/sheets.ts irisOpen / irisShut call it through `orb.fly`). Its own file in
// the assistant's chunk: the start chunk carries only the hook.
import { orb, GROWN, LAND, type Iris } from '../../lib/state/sheets';

const BURST = 3.6; // as it dissolves into the screen
/** the orb: the pressed button's double (its icon, the bar's body, solid: no backdrop in flight) over everything, from
 *  its place to the middle on an arc (x and y on their own curves), then swelling away as the screen opens; `back`
 *  plays it the other way. transform, translate and opacity only. The real button hides while its double flies. */
let el: HTMLElement | null = null, hid: HTMLElement | null = null;
function fly(i: Iris, dx: number, dy: number, ms: number, back: boolean) {
  el?.remove();
  if (hid) hid.style.visibility = ''; // a flight cut short (Back mid-open) gives its button back here, not in its onfinish
  hid = i.el ?? null;
  // two boxes: the outer one travels, the inner one (the disc) grows; one box would scale its own way too
  const w = (el = document.createElement('div')), d = document.createElement('div'), svg = i.el?.querySelector('svg');
  w.className = 'iris-orb';
  w.style.cssText = `left:${i.x - i.r}px;top:${i.y - i.r}px;width:${2 * i.r}px;height:${2 * i.r}px`;
  if (svg) d.append(svg.cloneNode(true));
  w.append(d);
  document.body.append(w);
  if (hid) hid.style.visibility = 'hidden';
  const t = { duration: ms, fill: 'both', direction: back ? 'reverse' : 'normal' } as const;
  w.animate([{ translate: '0 0', easing: 'cubic-bezier(.3, 0, .3, 1)' }, { translate: `${dx}px 0`, offset: LAND }, { translate: `${dx}px 0` }], t);
  w.animate([{ transform: 'translateY(0)', easing: 'cubic-bezier(.2, .7, .3, 1)' }, { transform: `translateY(${dy}px)`, offset: LAND }, { transform: `translateY(${dy}px)` }], t);
  d.animate([{ transform: 'scale(1)', opacity: 1, easing: 'ease-in-out' }, { transform: `scale(${GROWN})`, opacity: 1, offset: LAND, easing: 'ease-out' }, { transform: `scale(${BURST})`, opacity: 0 }], t)
    // a replaced flight still finishes (off the page): only the current one may show the button again
    .onfinish = () => { if (el !== w) return; w.remove(); el = null; if (hid) hid.style.visibility = ''; hid = null; };
}
orb.fly = fly;
