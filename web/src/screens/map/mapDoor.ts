// The map's circular reveal: the panel stays in place and only the clip and its lit edge move.
import type { MapOrigin } from '../../lib/state/sheets';
import { hideChrome, removeOverlay, type Overlay } from '../../lib/state/ui.svelte';
import { calm } from '../../ui/fold';

const OPEN = { duration: 500, easing: 'cubic-bezier(.32, .8, .3, 1)', fill: 'both' } as const;
const CLOSE = { duration: 420, easing: 'cubic-bezier(.45, 0, .2, 1)', fill: 'both' } as const;
type Point = Pick<MapOrigin, 'x' | 'y' | 'r'>;

function returnPoint(origin: MapOrigin): Point {
  if (!origin.el.isConnected) return origin;
  const box = origin.el.getBoundingClientRect();
  if (!box.width || !box.height) return origin;
  // The bottom corner sits in a sliding dock. Aim at its resting position.
  const dock = origin.el.classList.contains('mapb') ? origin.el.parentElement : null;
  const shift = dock ? getComputedStyle(dock).transform : 'none';
  const offset = shift === 'none' ? null : new DOMMatrixReadOnly(shift);
  return { x: box.left + box.width / 2 - (offset?.e ?? 0), y: box.top + box.height / 2 - (offset?.f ?? 0), r: Math.min(box.width, box.height) / 2 };
}

function light(parent: HTMLElement, name: string, { x, y }: Point, radius: number) {
  const el = document.createElement('i');
  el.className = name;
  el.setAttribute('aria-hidden', 'true');
  el.style.left = x + 'px';
  el.style.top = y + 'px';
  el.style.setProperty('--map-light-radius', radius + 'px');
  parent.append(el);
  return el;
}

function sweep(panel: HTMLElement, shell: HTMLElement, origin: Point, closing: boolean) {
  const box = panel.getBoundingClientRect();
  const x = Math.max(0, Math.min(box.width, origin.x - box.left));
  const y = Math.max(0, Math.min(box.height, origin.y - box.top));
  const far = Math.hypot(Math.max(x, box.width - x), Math.max(y, box.height - y)) + 16;
  const near = Math.min(origin.r, far);
  const circle = (r: number) => `circle(${r}px at ${x}px ${y}px)`;
  const radii = closing ? [far, near] : [near, far];
  const timing = closing ? CLOSE : OPEN;

  // The halo is painted at a fixed size. Its centre and scale follow the clip on the same curve.
  const base = far / 2;
  const halo = light(shell.parentElement!, 'map-halo', { x, y, r: near }, base);
  const edge = halo.animate({ transform: radii.map((r) => `scale(${r / base})`) }, timing);
  const clip = panel.animate({ clipPath: radii.map(circle) }, timing);
  shell.classList.add('map-iris-moving');
  return { clip, edge, halo, shell, point: { x, y, r: near } };
}

function glow(parent: HTMLElement, point: Point) {
  const el = light(parent, 'map-landing', point, point.r);
  const run = el.animate([
    { opacity: .85, transform: 'scale(1)' },
    { opacity: 0, transform: 'scale(1.25)' },
  ], { duration: 240, easing: 'ease-out', fill: 'both' });
  void run.finished.then(() => el.remove(), () => el.remove());
}

export function mapDoor(o: { panel: () => HTMLElement; overlay: Overlay; gone: () => boolean; origin?: MapOrigin }) {
  const { overlay, gone, origin } = o;
  let shownAt = 0, undoChrome = () => {};
  let usedIris = false;
  let iris: ReturnType<typeof sweep> | undefined;
  let fade: Animation | undefined, capFade: Animation | undefined;
  let covered: HTMLElement[] = [];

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
    iris.clip.cancel(); iris.edge.cancel(); iris.halo.remove();
    iris.shell.classList.remove('map-iris-moving');
    iris = undefined;
  }

  return {
    shownAt: () => shownAt,
    appear(done: () => void) {
      if (shownAt || gone()) return;
      const panel = o.panel(), shell = panel.parentElement!;
      const quiet = calm();
      shownAt = performance.now(); undoChrome = hideChrome();
      if (origin?.r && !quiet && CSS.supports('clip-path', 'circle(1px)')) {
        iris = sweep(panel, shell, origin, false);
        usedIris = true;
      }
      else {
        fade = panel.animate(quiet ? { opacity: [0, 1] } : { opacity: [0, 1], transform: ['scale(.94)', 'none'] },
          { duration: quiet ? 120 : 280, easing: 'ease-out' });
        capFade = document.querySelector<HTMLElement>('.cap')?.animate({ opacity: [1, 0] },
          { duration: quiet ? 120 : 160, easing: 'ease-out', fill: 'forwards' });
      }
      const opening = iris?.clip ?? fade!;
      void opening.finished.then(() => {
        if (gone()) return;
        overlay.bare = true;
        clearIris(); capFade?.cancel(); cover(shell); done();
      }, () => {});
    },
    leave() {
      uncover();
      if (!shownAt) { removeOverlay(overlay.id); return; }
      const panel = o.panel(), shell = panel.parentElement!, parent = shell.parentElement!;
      const quiet = calm();
      undoChrome(); undoChrome = () => {};
      if (origin && usedIris && !quiet) {
        if (iris) {
          // Back during the opening reverses the exact frame already on screen.
          if (!iris.clip.currentTime) { removeOverlay(overlay.id); return; }
          iris.clip.reverse(); iris.edge.reverse();
        } else iris = sweep(panel, shell, returnPoint(origin), true);
        const { clip, point } = iris;
        clip.onfinish = () => { if (!calm()) glow(parent, point); removeOverlay(overlay.id); };
        return;
      }

      const opacity = getComputedStyle(panel).opacity;
      if (iris) panel.style.clipPath = getComputedStyle(panel).clipPath;
      clearIris(); fade?.cancel(); capFade?.cancel();
      document.querySelector<HTMLElement>('.cap')?.animate({ opacity: [0, 1] }, { duration: quiet ? 120 : 200, easing: 'ease-out' });
      fade = panel.animate(quiet ? { opacity: [opacity, 0] } : { opacity: [opacity, 0], transform: ['none', 'scale(.94)'] },
        { duration: quiet ? 120 : 200, easing: 'ease-in', fill: 'forwards' });
      fade.onfinish = () => removeOverlay(overlay.id);
    },
    stop() { clearIris(); fade?.cancel(); capFade?.cancel(); uncover(); undoChrome(); },
  };
}
