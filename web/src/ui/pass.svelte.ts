// A card held up over a dark scrim (the ticket, My QR): how it comes and goes, and how it leans toward a finger.
import { onMount } from 'svelte';
import { removeOverlay, hideChrome, type Overlay } from '../lib/state/ui.svelte';
import { haptic } from '../lib/tg';
import { recenter } from './glass';
import { calm } from './fold';
import { motion } from './motion';

/** Own the overlay until its last animation lands. My QR supplies the trip to its badge. */
export function passMotion(overlay: () => Overlay, parts: () => { wrap: HTMLElement; scrim: HTMLElement }, flight?: (closing: boolean) => Animation[]): void {
  let opening: Animation[] = [], closing: Animation[] = [];
  function play(leaving: boolean): Animation[] {
    const { wrap, scrim } = parts();
    const fade = leaving ? [1, 0] : [0, 1], m = motion();
    if (calm()) return [wrap, scrim].map(el => el.animate({ opacity: fade }, { duration: m.fast, fill: leaving ? 'forwards' : 'none' }));
    if (flight) return flight(leaving);
    // one clock and one curve for the card and the dark behind it. Leaving, both are at nothing a little before the
    // end: on the way out a fade that ends on its steepest part read as a cut
    const options: KeyframeAnimationOptions = leaving ? { duration: m.base, easing: m.easeIn, fill: 'forwards' } : { duration: m.spring, easing: m.easeBounce };
    const gone = { opacity: 0, offset: 0.8 };
    return [
      wrap.animate(leaving ? [{ opacity: 1, transform: 'none' }, gone, { opacity: 0, transform: 'translate3d(0,60px,0) scale(0.94)' }]
        : [{ opacity: 0, transform: 'translate3d(0,70px,0) scale(0.92)' }, { opacity: 1, transform: 'none' }], options),
      scrim.animate(leaving ? [{ opacity: 1 }, gone, { opacity: 0 }] : { opacity: fade }, options),
    ];
  }
  // the tab bar comes back with the card's leaving, in the same frame, not once the card has gone; the capsule keeps
  // its place over the scrim until then
  let chrome: (bar?: boolean) => void = () => {};
  onMount(() => {
    recenter();
    haptic.soft();
    chrome = hideChrome();
    opening = play(false);
    return () => { [...opening, ...closing].forEach(a => a.cancel()); chrome(); };
  });
  $effect(() => {
    if (!overlay().closing || closing.length) return;
    const { id } = overlay(), { wrap, scrim } = parts();
    chrome(true);
    // the leaving card's buttons take no tap; one on the tab bar, in sight again under the dark, is the bar's. Passed on
    // by hand: with pointer-events none on the scrim a swipe latches to the document on iPhone (WebKit bug 222654)
    wrap.inert = true;
    scrim.addEventListener('click', (e) => document.elementsFromPoint(e.clientX, e.clientY)
      .map((el) => el.closest<HTMLElement>('.dock button')).find(Boolean)?.click());
    if (flight && !calm() && opening.some(a => a.playState === 'running')) {
      if (!opening[0].currentTime) { removeOverlay(id); return; }
      // Back during lift: retrace the visible pose without measuring a moving plate.
      closing = opening;
      for (const a of closing) a.updatePlaybackRate(-1.8);
    } else {
      opening.forEach(a => a.cancel());
      closing = play(true);
    }
    void Promise.all(closing.map(a => a.finished)).then(() => removeOverlay(id), () => {});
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
