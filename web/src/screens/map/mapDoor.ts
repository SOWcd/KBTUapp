// How the campus map (CampusMap.svelte) comes and goes: it grows out of the control it was opened from and goes back
// towards it. Transform and opacity only, the compositor's own work: a circle cut with clip-path, a ring sized round
// it and the page scaled under it repainted the whole screen every frame and stuttered on a phone. Reduced motion or
// power saving: a plain fade. CampusMap makes the door as the map is made, appear() as it mounts, leave() as it
// closes, stop() as it unmounts.
import { mapFrom } from '../../lib/state/sheets';
import { hideChrome, removeOverlay, type Overlay } from '../../lib/state/ui.svelte';
import { calm } from '../../ui/fold';

export function mapDoor(o: { panel: () => HTMLElement; overlay: Overlay; gone: () => boolean }) {
  const { overlay, gone } = o;
  const at = mapFrom.at; mapFrom.at = null; // the control it opened from, taken once; none: it grows from the middle
  let appeared = false, shownAt = 0, undoChrome = () => {};
  const small = () => ({ opacity: 0, transform: calm() ? 'none' : 'scale(0.94)' }), full = { opacity: 1, transform: 'none' };
  // our capsule fades with the panel and steps aside once it has come (overlay.bare; it lets go with closing)
  const cap = () => document.querySelector<HTMLElement>('.cap');
  // once the map covers the screen nothing under it is drawn: the tab, and a sheet it was opened from (their pictures,
  // glass and an event's header video stayed composited under it the whole visit). Only what lies under the panel
  // (z-index, then order): the home-screen app's bar above it stays. They show again the moment the map starts closing
  let covered: HTMLElement[] = [];
  function cover() {
    if (gone()) return;
    const panel = o.panel(), z = Number(getComputedStyle(panel).zIndex) || 0;
    for (let el = panel.previousElementSibling; el; el = el.previousElementSibling)
      if (el instanceof HTMLElement && !el.style.visibility && (Number(getComputedStyle(el).zIndex) || 0) <= z) { el.style.visibility = 'hidden'; covered.push(el); }
  }
  function uncover() { for (const el of covered) el.style.removeProperty('visibility'); covered = []; }
  return {
    /** when it showed (performance.now()), 0: not yet */
    shownAt: () => shownAt,
    /** done: it has come in, its opening over */
    appear(done: () => void) {
      if (appeared || gone()) return;
      const panel = o.panel();
      appeared = true; shownAt = performance.now(); undoChrome = hideChrome();
      if (at) panel.style.transformOrigin = `${at.x}px ${at.y}px`;
      const fade = cap()?.animate({ opacity: [1, 0] }, { duration: 160, easing: 'ease-out', fill: 'forwards' });
      panel.animate([small(), full], { duration: 280, easing: 'cubic-bezier(.2, .9, .25, 1)' }).finished
        .then(() => { overlay.bare = true; fade?.cancel(); cover(); done(); }, () => {});
    },
    leave() {
      uncover();
      if (!appeared) { removeOverlay(overlay.id); return; } // closed before it showed
      undoChrome(); undoChrome = () => {};
      cap()?.animate({ opacity: [0, 1] }, { duration: 200, easing: 'ease-out' });
      o.panel().animate([full, small()], { duration: 200, easing: 'cubic-bezier(.4, 0, 1, 1)', fill: 'forwards' }).onfinish = () => removeOverlay(overlay.id);
    },
    /** unmounted: closed without leave(), what lay under shown, the chrome back */
    stop() { uncover(); undoChrome(); },
  };
}
