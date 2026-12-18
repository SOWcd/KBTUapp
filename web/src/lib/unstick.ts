// The frozen scroll, seen and let go (iPhone, the home-screen app and Telegram: a page at times takes no swipe, mostly
// after the app comes back from another one). WebKit can leave a swipe latched to the document or a scroller dead in its
// scrolling tree (bug 222654; ui/Sheet has one known way in); no API tells, so it is read from the swipe itself: a clear
// vertical one over a page with room that way, and nothing scrolled. The page's scroller is then rebuilt, so the next
// swipe works. Each find is counted (stats.ts `lock.*`), no person in it. A lazy chunk (App), passive listeners only.
import { editing } from './state/keyboard.svelte';
import { count } from './stats';
import { on } from './tg';

/** Whether a finger that went `dy` px (down: positive) should have scrolled a box at `top` of `full`, `view` tall. */
export const shouldScroll = (dy: number, top: number, view: number, full: number): boolean =>
  dy > 0 ? top > 2 : top + view < full - 2;

type Swipe = { x: number; y: number; at: number; target: Element; moved: boolean };

// the scroller the swipe was for, if it is frozen; null: anything else that may rightly hold a swipe
function frozen(s: Swipe, dy: number): HTMLElement | null {
  const sc = s.target.closest<HTMLElement>('.scroll');
  if (!sc?.isConnected || s.target.closest('input, textarea, [contenteditable], [role=slider]') || getSelection()?.toString()) return null;
  for (let n: Element | null = s.target; n; n = n.parentElement) {
    const c = getComputedStyle(n);
    if (/none|pan-x/.test(c.touchAction)) return null;
    if (n === sc) return /auto|scroll/.test(c.overflowY) && shouldScroll(dy, sc.scrollTop, sc.clientHeight, sc.scrollHeight) ? sc : null;
    if (c.position === 'fixed' || (/auto|scroll/.test(c.overflowY) && n.scrollHeight > n.clientHeight + 1)) return null; // its own layer or list
  }
  return null;
}

// iOS leaves the window panned when a keyboard goes away with the app: every swipe then pans the window, not the page
function unpan(): void {
  const vv = window.visualViewport;
  if (document.hidden || editing() || (vv && vv.scale > 1.01)) return;
  if (scrollY > 0 || (vv && vv.offsetTop > 0)) { scrollTo(0, 0); count('lock.page'); }
}

export function unstick(): void {
  let swipe: Swipe | null = null, backAt = -1e9;
  const passive = { capture: true, passive: true };
  addEventListener('touchstart', (e) => {
    const t = e.touches[0];
    swipe = e.touches.length === 1 && e.target instanceof Element ? { x: t.clientX, y: t.clientY, at: performance.now(), target: e.target, moved: false } : null;
  }, passive);
  addEventListener('scroll', () => { if (swipe) swipe.moved = true; }, passive);
  addEventListener('touchmove', (e) => { if (e.defaultPrevented) swipe = null; }, { passive: true }); // a drag of the app's own
  addEventListener('touchcancel', () => { swipe = null; }, passive);
  addEventListener('touchend', (e) => {
    const s = swipe, t = e.changedTouches[0];
    if (!s || s.moved) return;
    const dx = t.clientX - s.x, dy = t.clientY - s.y;
    if (Math.abs(dy) < 60 || Math.abs(dy) < 2 * Math.abs(dx) || performance.now() - s.at > 1000) return;
    setTimeout(() => { // a busy page's scroll event may come after the finger
      if (swipe !== s || s.moved) return;
      const sc = frozen(s, dy);
      if (!sc) return;
      count(performance.now() - backAt < 60_000 ? 'lock.back' : 'lock.swipe');
      unpan();
      const was = sc.style.overflowY;
      sc.style.overflowY = 'hidden'; // for a frame: WebKit makes the scroller anew, its place kept
      requestAnimationFrame(() => requestAnimationFrame(() => { sc.style.overflowY = was; }));
    }, 250);
  }, passive);
  const back = () => { if (document.hidden) return; backAt = performance.now(); setTimeout(unpan, 600); };
  document.addEventListener('visibilitychange', back);
  addEventListener('pageshow', back);
  on('activated', back);
}
