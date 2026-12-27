// How high the keyboard holds a field's bar (the writing window's card, a post's answer field): keyboard.h, but never
// falling while a finger is on the bar. On some phones a tool's tap takes the keyboard for a moment (Field takes it
// back inside the same tap): the bar must not dip and come back, and a window that lives with the keyboard must not
// close on it. Rising is never held. Call while a component is built; `on` goes on the bar ({@attach}).
import { keyboard } from '../../lib/state/keyboard.svelte';

export function ride(): { readonly h: number; on: (node: HTMLElement) => () => void } {
  let touching = $state(false), h = $state(keyboard.h);
  $effect(() => { if (!touching || keyboard.h > h) h = keyboard.h; });
  const on = (node: HTMLElement) => {
    let t = 0, pointer: number | undefined;
    const down = (e: PointerEvent) => { clearTimeout(t); pointer = e.pointerId; touching = true; };
    // a phone's click (and the focus Field takes back in it) comes a moment after the finger left
    const up = (e: PointerEvent) => {
      if (e.pointerId !== pointer) return;
      pointer = undefined;
      t = window.setTimeout(() => { touching = false; }, 350);
    };
    // The guess can already lift the bar out from under the pointer before release.
    node.addEventListener('pointerdown', down, true);
    window.addEventListener('pointerup', up, true);
    window.addEventListener('pointercancel', up, true);
    return () => {
      clearTimeout(t);
      node.removeEventListener('pointerdown', down, true);
      window.removeEventListener('pointerup', up, true);
      window.removeEventListener('pointercancel', up, true);
    };
  };
  return { get h() { return h; }, on };
}
