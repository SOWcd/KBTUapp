import { mount, unmount } from 'svelte';
import { haptic, onIos } from '../lib/tg';
import { calm } from './fold';
import { motion } from './motion';
import SwipeArrow from './SwipeArrow.svelte';

/** how far the finger takes a comment before letting go answers it, and where the comment stops giving, px */
const FAR = 45, MOST = 80;

/** {@attach swipeReply(can)}: Telegram's swipe. The row (position: relative) follows the finger to the left, an arrow
 *  comes in beside it and fills; at the point where letting go answers there is one light tick, past it the row gives
 *  less and less; let go, it springs back. `can` is asked as the finger lands: what the swipe does, null where one may
 *  not answer.
 *  It never takes a movement that is somebody else's: only one that is clearly to the left from its first 6 px. Up and
 *  down is the page's scroll (touch-action leaves it to the browser), to the right is the phone's Back, two fingers are
 *  a pinch, and a finger that drags a text selection goes on selecting. For a finger and a mouse alone: a keyboard and
 *  a screen reader need a button beside it. */
export const swipeReply = (can: () => (() => void) | null) => (node: HTMLElement) => {
  let id = -1, x0 = 0, y0 = 0, on = false, far = false, ticked = false;
  let arrow: { fill: (k: number, full: boolean) => void } | null = null, home: Animation | null = null;

  const clear = () => {
    home?.cancel(); home = null;
    if (arrow) void unmount(arrow);
    arrow = null; node.style.transform = '';
  };
  // An iPhone may start the page's scroll late, when a swipe under way bends down: it is held off by the touch itself.
  // Listened to only while a finger may still be a swipe: a scroll never waits for it
  const hold = (e: TouchEvent) => { if (on && e.cancelable) e.preventDefault(); };
  const drop = () => { id = -1; node.removeEventListener('touchmove', hold); };
  /** the finger is gone (or taken by the system): the row springs home, at once when motion is not wanted */
  function back() {
    const from = node.style.transform;
    drop(); on = false;
    if (calm() || !from) { clear(); return; }
    const m = motion();
    node.style.transform = '';
    home = node.animate([{ transform: from }, { transform: 'translate3d(0,0,0)' }], { duration: m.slow, easing: m.easeSpring });
    home.onfinish = clear;
  }

  const down = (e: PointerEvent) => {
    if (on) back(); else drop(); // a second finger, or a swipe whose end never came
    swiped = -1e9; // a new press: its click counts
    if (!e.isPrimary || e.button || !can()) return;
    id = e.pointerId; x0 = e.clientX; y0 = e.clientY; far = ticked = false;
    if (onIos && e.pointerType === 'touch') node.addEventListener('touchmove', hold, { passive: false });
  };
  const move = (e: PointerEvent) => {
    if (e.pointerId !== id) return;
    if (e.pointerType === 'mouse' && !e.buttons) { if (on) back(); else drop(); return; } // let go where the row could not hear it
    if (!on) {
      const mx = e.clientX - x0, my = e.clientY - y0;
      if (Math.hypot(mx, my) < 6) return;
      const sel = getSelection(), mouse = e.pointerType === 'mouse';
      if (-mx < Math.abs(my) * 1.5 || (!mouse && sel && !sel.isCollapsed && node.contains(sel.anchorNode))) { drop(); return; }
      clear(); // the last one may still be on its way home
      on = true; x0 = e.clientX; // from here: no jump by the first 6 px
      if (mouse) { node.setPointerCapture(id); sel?.removeAllRanges(); } // a touch is held by what it began on
      arrow = mount(SwipeArrow, { target: node });
      return;
    }
    const d = Math.max(0, x0 - e.clientX), over = Math.max(0, d - FAR);
    far = d >= FAR;
    if (far && !ticked) { ticked = true; haptic.tap(); }
    node.style.transform = `translate3d(${-(d - over + over / (1 + over / (MOST - FAR)))}px,0,0)`;
    arrow?.fill(Math.min(1, d / FAR), far);
  };
  // the click a mouse sends after a drag, or an iPhone a moment after a short one, is not a tap on the row
  let swiped = -1e9;
  const eat = (e: Event) => { if (performance.now() - swiped < 350) { e.stopPropagation(); e.preventDefault(); } };
  const up = (e: PointerEvent) => {
    if (e.pointerId !== id) return;
    if (!on) { drop(); return; }
    const go = far && e.type === 'pointerup' ? can() : null;
    back();
    swiped = performance.now();
    go?.(); // inside the touch: an iPhone opens the keyboard only there
  };

  node.style.touchAction = 'pan-y pinch-zoom';
  const on4 = [['pointerdown', down], ['pointermove', move], ['pointerup', up], ['pointercancel', up]] as const;
  on4.forEach(([k, f]) => node.addEventListener(k, f));
  node.addEventListener('click', eat, true);
  return () => { on4.forEach(([k, f]) => node.removeEventListener(k, f)); node.removeEventListener('click', eat, true); drop(); clear(); };
};
