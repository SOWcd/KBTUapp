// How the campus map (CampusMap.svelte) comes and goes: a circle grows out of the button it was opened from and
// shrinks back into it, its edge a thin lit rim of glass (the opening the app had before Dec 10, mapIris.ts). The rim
// is flat layers under the panel, each clipped a little wider than the map: every clip moves on one curve, so the
// line keeps its width at any size (a scaled ring thickened), and nothing is laid out, blurred or shaded per frame.
// Two of the layers are clipped a few px off centre: what shows past the line is a crescent that tapers to nothing,
// the glare on the rim, and it slides along the rim as the circle moves. The glow is widest at the button.
// Picked in the app's menu (origin.door): the door the menu's other places open by (lib/state/sheets irisOpen), out of
// the menu's button and back into it. No button to grow from, reduced motion or power saving: a plain fade.
import { irisOpen, irisShut, focusBack, cross, stay, type MapOrigin } from '../../lib/state/sheets';
import { haptic } from '../../lib/tg';
import { hideChrome, removeOverlay, type Overlay } from '../../lib/state/ui.svelte';
import { calm } from '../../ui/fold';

// an even sweep across the screen: a sharper start had the circle most of the way out in a third of its time
const OPEN = { duration: 540, easing: 'cubic-bezier(.4, .3, .2, 1)', fill: 'both' } as const;
// eases out into the button: an ease-in close is fastest at its last frame and hits like a hammer
const CLOSE = { duration: 440, easing: 'cubic-bezier(.45, 0, .2, 1)', fill: 'both' } as const;
// the rim, bottom layer first: how far past the map's edge it reaches, how far off centre it sits (the glare's
// crescents), and its paint (ui/tokens.css)
const RING = [
  [12, 0, 'var(--map-ring-far)'], [5, 0, 'var(--map-ring-near)'],
  [2, 7, 'var(--map-ring-bloom)'], [1.5, 2.5, 'var(--map-ring)'], [1.5, 0, 'var(--map-ring)'],
] as const;
const SWELL = 2.2; // the glow this much wider at the button: the ring leaves it lit and gathers into it
const TURN = .7;   // the glare slides this far (rad) either side of the screen's middle
const BREATH = 1.05; // the plan a touch larger while the circle is small: it settles as it opens
type Point = Pick<MapOrigin, 'x' | 'y' | 'r'>;

/** where the button is now (the bar it sits in may have moved since the opening); gone from the page: where it was */
function returnPoint(origin: MapOrigin): Point {
  if (!origin.el.isConnected) return origin;
  const box = origin.el.getBoundingClientRect();
  if (!box.width || !box.height) return origin;
  // The bottom corner sits in a sliding dock. Aim at its resting position.
  const dock = origin.el.matches('.mapb, .menub') ? origin.el.parentElement : null;
  const shift = dock ? getComputedStyle(dock).transform : 'none';
  const offset = shift === 'none' ? null : new DOMMatrixReadOnly(shift);
  return { x: box.left + box.width / 2 - (offset?.e ?? 0), y: box.top + box.height / 2 - (offset?.f ?? 0), r: Math.min(box.width, box.height) / 2 };
}

function sweep(panel: HTMLElement, origin: Point, closing: boolean) {
  const shell = panel.parentElement!, box = panel.getBoundingClientRect();
  const x = Math.max(0, Math.min(box.width, origin.x - box.left));
  const y = Math.max(0, Math.min(box.height, origin.y - box.top));
  const far = Math.hypot(Math.max(x, box.width - x), Math.max(y, box.height - y)) + 12; // the ring too leaves the screen
  const near = Math.min(origin.r, far);
  const timing = closing ? CLOSE : OPEN;
  // the circle's way out: how open, the glow's width, where the glare sits (it starts on one side of the screen's
  // middle and ends on the other); a closing is the same way back
  const mid = Math.atan2(box.height / 2 - y, box.width / 2 - x);
  const way = [[0, SWELL, mid - TURN], [.4, 1, mid - TURN / 4], [1, 1, mid + TURN]];
  if (closing) way.reverse();
  const clip = (el: HTMLElement, reach = 0, shift = 0) => el.animate(way.map(([open, swell, a]) => ({
    offset: closing ? 1 - open : open,
    clipPath: `circle(${near + (far - near) * open + reach * swell}px at ${x + shift * Math.cos(a)}px ${y + shift * Math.sin(a)}px)`,
  })), timing);

  const rims = RING.map(([, , paint]) => {
    const el = document.createElement('i');
    el.className = 'map-rim'; el.setAttribute('aria-hidden', 'true'); el.style.background = paint;
    return el;
  });
  shell.prepend(...rims);
  const stage = panel.querySelector<HTMLElement>('.stage');
  const runs = [
    clip(panel), ...rims.map((el, i) => clip(el, RING[i][0], RING[i][1])),
    ...(stage ? [stage.animate({ transform: closing ? ['none', `scale(${BREATH})`] : [`scale(${BREATH})`, 'none'], transformOrigin: [`${x}px ${y}px`, `${x}px ${y}px`] }, timing)] : []),
  ];
  shell.classList.add('map-iris-moving');
  // how open the circle is once it is past both top corners: the top bars are the map's from there (sheets cross)
  const top = Math.min(1, Math.max(0, (Math.max(Math.hypot(x, y), Math.hypot(box.width - x, y)) - near) / (far - near)));
  const open = () => { const q = runs[0].effect?.getComputedTiming().progress ?? 1; return closing ? 1 - q : q; };
  return { runs, rims, shell, point: { x, y, r: near }, top, open };
}

/** the button catches the ring: one ripple goes on out from its rim, a glow fades inside it, the button gives a little and comes back */
function land(parent: HTMLElement, point: Point, button: HTMLElement | null) {
  haptic.tap();
  for (const [name, to, duration] of [['map-ripple', 1.6, 620], ['map-glow', 1.15, 460]] as const) {
    const el = document.createElement('i');
    el.className = name; el.setAttribute('aria-hidden', 'true');
    el.style.cssText = `left:${point.x}px;top:${point.y}px;width:${point.r * 2}px;height:${point.r * 2}px`;
    parent.append(el);
    const run = el.animate({ transform: ['translate(-50%, -50%)', `translate(-50%, -50%) scale(${to})`], opacity: [1, 0] },
      { duration, easing: 'cubic-bezier(.2, .7, .3, 1)', fill: 'both' });
    void run.finished.then(() => el.remove(), () => el.remove());
  }
  button?.animate({ transform: ['scale(1)', 'scale(.95)', 'scale(1.02)', 'scale(1)'], offset: [0, .25, .6, 1] },
    { duration: 480, easing: 'cubic-bezier(.3, .7, .4, 1)' });
}

export function mapDoor(o: { panel: () => HTMLElement; overlay: Overlay; gone: () => boolean; origin?: MapOrigin }) {
  const { overlay, gone, origin } = o;
  let shownAt = 0, undoChrome = () => {};
  let usedIris = false;
  let iris: ReturnType<typeof sweep> | undefined;
  let fade: Animation | undefined, capFade: Animation | undefined;
  let covered: HTMLElement[] = [];
  const cap = () => document.querySelector<HTMLElement>('.cap');
  const faded = (quiet: boolean): Keyframe => (quiet ? { opacity: 0 } : { opacity: 0, transform: 'scale(.94)' });

  // On a settled map, stop drawing the pages below. Keep the web app's side pills above it.
  function cover(shell: HTMLElement) {
    const z = Number(getComputedStyle(shell).zIndex) || 0;
    for (let el = shell.previousElementSibling; el; el = el.previousElementSibling)
      if (el instanceof HTMLElement && !el.style.visibility && (Number(getComputedStyle(el).zIndex) || 0) <= z) {
        el.style.visibility = 'hidden'; covered.push(el);
      }
  }
  function uncover() { for (const el of covered) el.style.removeProperty('visibility'); covered = []; }
  function clearIris() {
    if (!iris) return;
    for (const run of iris.runs) run.cancel();
    for (const el of iris.rims) el.remove();
    iris.shell.classList.remove('map-iris-moving');
    iris = undefined;
  }

  return {
    /** when it showed (performance.now()), 0: not yet */
    shownAt: () => shownAt,
    /** done: it has come in, its opening over */
    appear(done: () => void) {
      if (shownAt || gone()) return;
      const panel = o.panel(), shell = panel.parentElement!;
      const quiet = calm();
      shownAt = performance.now();
      if (origin?.r && !origin.door && !quiet && CSS.supports('clip-path', 'circle(1px)')) {
        // the circle passes over our capsule too (CampusMap's .map-iris-moving), and over the tab bar where it stands:
        // the bar goes once the circle has covered it (it slid away ahead of the circle, the button the ring grows from with it)
        iris = sweep(panel, origin, false);
        usedIris = true;
        overlay.bare = true; // our capsule steps aside, and the pills take the map's look, as the circle crosses them
        const it = iris;
        cross(panel, overlay, () => it.open() >= it.top || it !== iris, undefined);
      }
      else {
        undoChrome = hideChrome(false, true);
        if (origin?.door) overlay.bare = true; // the bars take the map's look as the door crosses them (Overlay.front), not at its end
        fade = origin?.door ? irisOpen(panel, origin, overlay) : panel.animate([faded(quiet), { opacity: 1, transform: 'none' }], { duration: quiet ? 120 : 280, easing: 'ease-out' });
        capFade = cap()?.animate({ opacity: [1, 0] }, { duration: quiet ? 120 : 160, easing: 'ease-out', fill: 'forwards' });
      }
      void (iris?.runs[0] ?? fade!).finished.then(() => {
        if (gone()) return;
        if (usedIris) undoChrome = hideChrome(false, true);
        overlay.bare = true; // our capsule steps aside; it lets go with closing
        clearIris(); capFade?.cancel(); cover(shell); done();
      }, () => {});
    },
    leave() {
      uncover();
      if (!shownAt) { removeOverlay(overlay.id); return; } // closed before it showed
      const panel = o.panel(), parent = panel.parentElement!.parentElement!;
      const quiet = calm();
      undoChrome(); undoChrome = () => {};
      if (origin && usedIris && !quiet) {
        if (iris) {
          // Back during the opening reverses the exact frame already on screen.
          if (!iris.runs[0].currentTime) { removeOverlay(overlay.id); return; }
          for (const run of iris.runs) run.reverse();
        } else iris = sweep(panel, returnPoint(origin), true);
        const it = iris; // the bars the screen's under again as the circle leaves a top corner (still its own: never crossed)
        if (overlay.front === false) stay(panel); else cross(panel, overlay, () => it.open() < it.top || it !== iris, false);
        const { point } = iris;
        iris.runs[0].onfinish = () => { land(parent, point, origin.el.isConnected ? origin.el : null); removeOverlay(overlay.id); };
        return;
      }

      const opacity = origin?.door ? '' : getComputedStyle(panel).opacity;
      clearIris(); if (!origin?.door) fade?.cancel(); capFade?.cancel(); // (the door goes back from the frame on screen)
      cap()?.animate({ opacity: [0, 1] }, { duration: quiet ? 120 : 200, easing: 'ease-out' });
      fade = origin?.door ? irisShut(panel, origin, overlay) : panel.animate([{ opacity, transform: 'none' }, faded(quiet)], { duration: quiet ? 120 : 200, easing: 'ease-in', fill: 'forwards' });
      fade.onfinish = () => removeOverlay(overlay.id);
    },
    /** unmounted: closed without leave(), what lay under shown, the chrome back */
    stop() { clearIris(); fade?.cancel(); capFade?.cancel(); uncover(); undoChrome(); focusBack(null, origin); }, // (the focus back to its button)
  };
}
