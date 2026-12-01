// A card held up over a dark scrim (the ticket, My QR): how it comes and goes, and how it leans toward a finger.
import { onMount } from 'svelte';
import { removeOverlay, hideChrome, type Overlay } from '../lib/state/ui.svelte';
import { haptic } from '../lib/tg';
import { recenter } from './glass';

/** The card rises in over the scrim, and sinks out when its overlay closes. Called as the component sets up. */
export function passMotion(overlay: () => Overlay, parts: () => { wrap: HTMLElement; scrim: HTMLElement }): void {
  let gone = false;
  onMount(() => {
    const { wrap, scrim } = parts();
    recenter(); // the card opens face on, however the phone is held
    haptic.soft();
    wrap.animate([{ opacity: 0, transform: 'translate3d(0,70px,0) scale(0.92)' }, { opacity: 1, transform: 'none' }],
      { duration: 480, easing: 'cubic-bezier(.2,.9,.25,1.1)' });
    scrim.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 240, easing: 'ease-out' });
    return hideChrome();
  });
  $effect(() => {
    if (!overlay().closing || gone) return;
    gone = true;
    const { wrap, scrim } = parts(), { id } = overlay();
    wrap.animate([{ opacity: 1, transform: 'none' }, { opacity: 0, transform: 'translate3d(0,60px,0) scale(0.94)' }],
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
