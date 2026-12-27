// What stands at the campus map's bottom (the room's card, the keypad, the ways, a step's card: MapSheet, RouteUI's
// glass cards) comes and goes here, and only here: one of them moves at a time. A piece that comes over a smaller one
// rises over it, and the one under it is taken away once it is covered; a piece that leaves a smaller one behind
// sinks, and that one is already standing under it; only a glass card (the plan shows through it) sinks as the next
// one rises. A scrim that both have stays as it is; one that only one has fades on the mover's clock.
// `use:rises` on the piece, `out:sinks|global` beside it, `out:held|global` on its scrim: the `out:` only keeps the
// node on the page for the move, the move itself is decided once everything of this update is known. The map itself
// closing (`shut`) keeps nothing: its pieces go with it, in its own closing.
import { motion } from '../../ui/motion';
import { calm } from '../../ui/fold';

let coming: HTMLElement | undefined, going: HTMLElement | undefined, asked = false, closed = false;
/** the map is closing (true) or has opened (false) */
export const shut = (on: boolean) => { closed = on; };
const scrimOf = (el?: HTMLElement) => { const s = el?.previousElementSibling; return s instanceof HTMLElement && s.classList.contains('scrim') ? s : undefined; };
const AWAY = 'translate3d(0, calc(100% + 24px), 0)';

function settle() {
  const E = coming, L = going, m = motion(), quiet = calm();
  coming = going = undefined; asked = false;
  const covers = !!E && !!L && E.offsetTop <= L.offsetTop, lifts = !!E && (!L || covers || L.classList.contains('glass'));
  // reduced motion, power saving: the same order, by a short fade
  const rise = { duration: quiet ? m.fast : m.slow, easing: quiet ? 'ease-out' : m.easeSpring }, sink = { duration: quiet ? m.fast : m.base, easing: quiet ? 'ease-out' : m.easeIn, fill: 'forwards' as const };
  if (E && lifts) E.animate(quiet ? { opacity: [0, 1] } : { transform: [AWAY, 'none'] }, rise);
  if (L && !covers) { L.style.zIndex = '7'; L.animate(quiet ? { opacity: 0 } : { transform: AWAY }, sink); }
  const es = scrimOf(E), ls = scrimOf(L), clock = lifts ? rise : sink;
  if (es && ls) ls.style.display = 'none';
  else if (es) es.animate({ opacity: [0, 1] }, clock);
  else if (ls) ls.animate({ opacity: 0 }, { ...clock, fill: 'forwards' });
}
const ask = () => { if (!asked) { asked = true; queueMicrotask(settle); } };

/** a piece of the map's bottom has come (an action) */
export function rises(node: HTMLElement) { coming = node; ask(); }
/** ...and is leaving: it no longer covers the map (the camera frames what is found above the pieces that stay) */
export function sinks(node: HTMLElement) {
  if (closed) return { duration: 0 };
  node.removeAttribute('data-cover'); going = node; ask();
  return held(node);
}
/** kept on the page while its piece moves */
export const held = (_node: Element) => ({ duration: closed ? 0 : calm() ? motion().fast : motion().slow });
