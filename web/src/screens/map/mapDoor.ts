// How the campus map (CampusMap.svelte) comes and goes. Opened from a control (the places menu's button, the web
// bar's pill, the nav's round button), it opens out of that control's circle behind a thin lit ring that sweeps the
// screen, the page staying as it is outside it, and closes back into the control, which catches the ring and glows
// (the owner's pick, Dec 17: the opening of before Dec 10, back). Only clip-path circles, transform and opacity move:
// the ring is flat layers under the panel cut a few px wider than it (CampusMap's .map-ring), so nothing is laid out,
// masked by script or blurred per frame, and the page under is not scaled (those were what stuttered then). No
// control, reduced motion or power saving: a plain fade. CampusMap makes the door as the map is made, appear() as it
// mounts, leave() as it closes, stop() as it unmounts.
import { tick } from 'svelte';
import { mapFrom } from '../../lib/state/sheets';
import { haptic } from '../../lib/tg';
import { hideChrome, removeOverlay, type Overlay } from '../../lib/state/ui.svelte';
import { calm } from '../../ui/fold';

type Pt = { x: number; y: number };
// out fast and settling; back eased at both ends (an ease-in close is fastest at its last frame and hits like a hammer)
const IN = { duration: 560, easing: 'cubic-bezier(.32, .8, .3, 1)' }, OUT = { duration: 480, easing: 'cubic-bezier(.45, 0, .2, 1)' };
const RIM: [number, string][] = [[11, 'map-ring g2'], [6, 'map-ring g1'], [2.5, 'map-ring']]; // px past the panel's circle, widest (lowest) first
const circle = (r: number, c: Pt) => `circle(${r}px at ${c.x}px ${c.y}px)`;

/** the ring round the panel's circle, from one radius to another; it holds its last frame until dropped */
function rim(panel: HTMLElement, c: Pt, from: number, to: number, o: KeyframeAnimationOptions): () => void {
  const els = RIM.map(([w, cls]) => {
    const el = document.createElement('i');
    el.className = cls;
    panel.before(el);
    el.animate({ clipPath: [circle(from + w, c), circle(to + w, c)] }, { ...o, fill: 'both' });
    return el;
  });
  return () => { for (const el of els) el.remove(); };
}

/** the control catches the closing ring: two ripples go on out from its rim, a light swells inside it and fades, and
 *  it gives and springs back. Small things at the control's size, transform and opacity only */
function land(c: Pt & { r: number }, b: HTMLElement | null) {
  haptic.tap();
  for (const [delay, k] of [[0, 1.55], [130, 1.9]] as const) {
    const el = document.createElement('i');
    el.className = 'map-halo';
    el.style.cssText = `left:${c.x}px;top:${c.y}px;width:${c.r * 2}px;height:${c.r * 2}px`;
    document.body.append(el);
    void el.animate({ transform: ['scale(1)', `scale(${k})`], opacity: [delay ? 0.55 : 1, 0] }, { duration: 760, delay, easing: 'cubic-bezier(.2, .7, .3, 1)', fill: 'both' })
      .finished.catch(() => {}).finally(() => el.remove());
  }
  const glow = document.createElement('i');
  glow.className = 'map-glow';
  glow.style.cssText = `left:${c.x}px;top:${c.y}px;width:${c.r * 3.2}px;height:${c.r * 3.2}px`;
  document.body.append(glow);
  // lit from its first frame: the map's last circle turns into the light, never a cut to the bare control
  void glow.animate({ transform: ['scale(.7)', 'scale(1)', 'scale(1.2)'], opacity: [0.95, 1, 0], offset: [0, 0.18, 1] }, { duration: 820, easing: 'ease-out', fill: 'both' })
    .finished.catch(() => {}).finally(() => glow.remove());
  b?.animate([{ transform: 'scale(.9)' }, { transform: 'scale(1.06)', offset: 0.45 }, { transform: 'scale(.99)', offset: 0.75 }, { transform: 'scale(1)' }],
    { duration: 560, easing: 'cubic-bezier(.3, .7, .4, 1)' });
}

export function mapDoor(o: { panel: () => HTMLElement; stage: () => HTMLElement; overlay: Overlay; gone: () => boolean }) {
  const { overlay, gone } = o;
  const from = mapFrom.at, el = mapFrom.el; mapFrom.at = mapFrom.el = null; // the control it opened from, taken once
  const ringed = !!from && !calm();
  let appeared = false, shownAt = 0, undoChrome = () => {};
  let opening: Animation | null = null, drop = () => {};
  const small = () => ({ opacity: 0, transform: calm() ? 'none' : 'scale(0.94)' }), full = { opacity: 1, transform: 'none' };
  const cap = () => document.querySelector<HTMLElement>('.cap');
  // our capsule stands over a sheet (ui/Capsule): while the ring moves it stays under the panel, so the circle itself
  // wipes it away and uncovers it, no mask of its own; at rest it steps aside (overlay.bare; it lets go with closing)
  const capUnder = () => cap()?.style.setProperty('z-index', 'var(--z-capsule)');
  const capBack = () => cap()?.style.removeProperty('z-index');
  // the panel's box (the control's place is the screen's) and how far its farthest corner is
  const inPanel = (p: Pt) => { const b = o.panel().getBoundingClientRect(), c = { x: p.x - b.left, y: p.y - b.top }; return { c, far: Math.hypot(Math.max(c.x, b.width - c.x), Math.max(c.y, b.height - c.y)) }; };
  /** where the ring closes: the control where it comes to rest (the nav's button slides back in with its dock, so its
   *  place now is not its place then), at its own size; the control gone from the page: where it was */
  function home(): Pt & { r: number } {
    const b = el?.isConnected ? el : null, t = b?.getBoundingClientRect();
    if (!b || !t || t.width < 16 || t.height < 16) return from!;
    const dock = b.classList.contains('mapb') ? b.parentElement : null, m = dock && getComputedStyle(dock).transform;
    const d = m && m !== 'none' ? new DOMMatrix(m) : null;
    return { x: t.left + t.width / 2 - (d?.e ?? 0), y: t.top + t.height / 2 - (d?.f ?? 0), r: Math.min(t.width, t.height) / 2 };
  }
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
      if (!ringed) {
        const fade = cap()?.animate({ opacity: [1, 0] }, { duration: 160, easing: 'ease-out', fill: 'forwards' });
        panel.animate([small(), full], { duration: 280, easing: 'cubic-bezier(.2, .9, .25, 1)' }).finished
          .then(() => { overlay.bare = true; fade?.cancel(); cover(); done(); }, () => {});
        return;
      }
      const { c, far } = inPanel(from), at = `${c.x}px ${c.y}px`;
      capUnder();
      drop = rim(panel, c, from.r, far, IN);
      // the plan a touch larger at first, settling as the circle opens: it comes to meet you
      o.stage().animate({ transform: ['scale(1.06)', 'none'], transformOrigin: [at, at] }, IN);
      opening = panel.animate({ clipPath: [circle(from.r, c), circle(far, c)] }, IN);
      opening.finished.then(() => {
        drop(); drop = () => {};
        if (gone()) return;
        overlay.bare = true; void tick().then(capBack); // hidden first, then back over the sheets
        cover(); done();
      }, () => {});
    },
    leave() {
      uncover();
      if (!appeared) { removeOverlay(overlay.id); return; } // closed before it showed
      undoChrome(); undoChrome = () => {}; // the nav comes back now: the circle uncovers it
      const panel = o.panel();
      if (!ringed) {
        cap()?.animate({ opacity: [0, 1] }, { duration: 200, easing: 'ease-out' });
        panel.animate([full, small()], { duration: 200, easing: 'cubic-bezier(.4, 0, 1, 1)', fill: 'forwards' }).onfinish = () => removeOverlay(overlay.id);
        return;
      }
      opening?.cancel(); drop(); // Back inside the opening: it turns round from the full screen
      const to = home(), { c, far } = inPanel(to), at = `${c.x}px ${c.y}px`;
      capUnder();
      drop = rim(panel, c, far, to.r, OUT);
      o.stage().animate({ transform: ['none', 'scale(1.04)'], transformOrigin: [at, at] }, { ...OUT, fill: 'forwards' });
      panel.animate({ clipPath: [circle(far, c), circle(to.r, c)] }, { ...OUT, fill: 'forwards' }).onfinish = () => {
        drop(); drop = () => {}; capBack();
        removeOverlay(overlay.id);
        land(to, el?.isConnected ? el : null);
      };
    },
    /** unmounted: closed without leave(), what lay under shown, the chrome back */
    stop() { drop(); capBack(); uncover(); undoChrome(); },
  };
}
