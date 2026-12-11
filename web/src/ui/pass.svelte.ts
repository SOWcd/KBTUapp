// A card held up over a dark scrim (the ticket, My QR): how it comes and goes, and how it leans toward a finger.
import { onMount } from 'svelte';
import { removeOverlay, hideChrome, type Overlay } from '../lib/state/ui.svelte';
import { haptic } from '../lib/tg';
import { recenter } from './glass';
import { calm } from './fold';
import { motion } from './motion';

/** The card rises in over the scrim, and sinks out when its overlay closes. Called as the component sets up.
 *  `grow`: what was tapped (`from`) and its bigger self here (`to`): the card grows out of it on the app's spring, as
 *  a menu does out of its button, and goes back into it quicker than it came. Calm: a short fade, nothing moves. */
export function passMotion(overlay: () => Overlay, parts: () => { wrap: HTMLElement; scrim: HTMLElement }, grow?: () => { from: Element; to: Element } | null): void {
  let gone = false;
  // the move that lays `to` over `from`, as it stands now (the wrap's own transform taken out of the measure)
  const out = (wrap: HTMLElement): string | null => {
    const g = grow?.();
    if (!g) return null;
    const a = g.from.getBoundingClientRect(), b = g.to.getBoundingClientRect(), w = wrap.getBoundingClientRect();
    if (!a.width || !b.width) return null;
    wrap.style.transformOrigin = `${b.left + b.width / 2 - w.left}px ${b.top + b.height / 2 - w.top}px`;
    return `translate3d(${a.left + a.width / 2 - b.left - b.width / 2}px,${a.top + a.height / 2 - b.top - b.height / 2}px,0) scale(${a.width / b.width})`;
  };
  onMount(() => {
    const { wrap, scrim } = parts(), m = motion();
    recenter(); // the card opens face on, however the phone is held
    haptic.soft();
    const from = calm() ? null : out(wrap);
    if (calm()) wrap.animate([{ opacity: 0 }, { opacity: 1 }], { duration: m.fast, easing: 'ease-out' });
    else if (from) {
      wrap.animate([{ transform: from }, { transform: 'none' }], { duration: m.spring + 60, easing: m.easeBounce });
      wrap.animate([{ opacity: 0 }, { opacity: 1 }], { duration: m.fast, easing: 'ease-out' });
    } else wrap.animate([{ opacity: 0, transform: 'translate3d(0,70px,0) scale(0.92)' }, { opacity: 1, transform: 'none' }],
      { duration: 480, easing: 'cubic-bezier(.2,.9,.25,1.1)' });
    scrim.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 240, easing: 'ease-out' });
    return hideChrome();
  });
  $effect(() => {
    if (!overlay().closing || gone) return;
    gone = true;
    const { wrap, scrim } = parts(), { id } = overlay(), m = motion();
    const back = calm() ? null : out(wrap);
    // into what it came out of: it is nearly there before it fades; with nothing to go into, it sinks as it rose
    if (back) wrap.animate([{ opacity: 1, transform: 'none' }, { opacity: 1, transform: back, offset: 0.6 }, { opacity: 0, transform: back }], { duration: m.base + 20, easing: m.easeIn, fill: 'forwards' });
    else wrap.animate([{ opacity: 1, transform: 'none' }, { opacity: 0, transform: calm() ? 'none' : 'translate3d(0,60px,0) scale(0.94)' }],
      { duration: 240, easing: 'cubic-bezier(.4,0,1,1)', fill: 'forwards' });
    scrim.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 240, easing: 'ease-in', fill: 'forwards' }).onfinish = () => removeOverlay(id);
  });
}

// the card leans toward the finger (≤ 5°) and gives a little; it springs back on release
const lean = (ev: PointerEvent, px: string, py: string, ps: string) => {
  const { style } = ev.currentTarget as HTMLElement;
  style.setProperty('--px', px); style.setProperty('--py', py); style.setProperty('--ps', ps);
};
export function press(ev: PointerEvent): void {
  const r = (ev.currentTarget as HTMLElement).getBoundingClientRect();
  lean(ev, (((ev.clientX - r.left) / r.width) * 2 - 1).toFixed(2), (((ev.clientY - r.top) / r.height) * 2 - 1).toFixed(2), '0.985');
}
export const release = (ev: PointerEvent): void => lean(ev, '0', '0', '1');
