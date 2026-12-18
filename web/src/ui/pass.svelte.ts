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
    const fade = leaving ? [1, 0] : [0, 1];
    const options: KeyframeAnimationOptions = { duration: 240, easing: leaving ? 'ease-in' : 'ease-out', fill: leaving ? 'forwards' : 'none' };
    if (calm()) {
      options.duration = motion().fast;
      return [wrap, scrim].map(el => el.animate({ opacity: fade }, options));
    }
    if (flight) return flight(leaving);
    return [
      wrap.animate({ opacity: fade, transform: leaving ? ['none', 'translate3d(0,60px,0) scale(0.94)'] : ['translate3d(0,70px,0) scale(0.92)', 'none'] },
        { ...options, duration: leaving ? 240 : 480, easing: leaving ? 'cubic-bezier(.4,0,1,1)' : 'cubic-bezier(.2,.9,.25,1.1)' }),
      scrim.animate({ opacity: fade }, options),
    ];
  }
  onMount(() => {
    recenter();
    haptic.soft();
    const restore = hideChrome();
    opening = play(false);
    return () => { [...opening, ...closing].forEach(a => a.cancel()); restore(); };
  });
  $effect(() => {
    if (!overlay().closing || closing.length) return;
    const { id } = overlay();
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
