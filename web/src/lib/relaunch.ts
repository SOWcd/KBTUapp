// The iPhone's home-screen app paints its status bar in theme-color once, at load: a theme switch left the strip in the
// old colour over the new page until the next launch (owner, Nov 25). There, once the switch has played, the page
// reloads in place: the same tab, its scroll, Me's settings still open, and no boot intro (index.html sees the key and
// hides #boot; html[data-relaunch] skips the entrance motions, base.css). Never inside Telegram: it paints its own bar.
import { inTelegram } from './tg';

const KEY = 'kb-relaunch';
export interface Kept { tab: string; club: number | null; y: number; settings: boolean }

/** navigator.standalone is iOS's own: the home-screen app on an iPhone or iPad */
export const homeApp = !inTelegram && (navigator as Navigator & { standalone?: boolean }).standalone === true;

/** what the last page kept for this one, once (a key older than 10 s is a leftover, not this reload's) */
export const kept: Kept | null = (() => {
  try {
    const k = JSON.parse(sessionStorage.getItem(KEY) ?? 'null') as (Kept & { at: number }) | null;
    sessionStorage.removeItem(KEY);
    return k && Date.now() - k.at < 10_000 ? k : null;
  } catch { return null; }
})();

export function relaunch(k: Kept): void {
  try { sessionStorage.setItem(KEY, JSON.stringify({ ...k, at: Date.now() })); } catch { /* no storage: a plain reload */ }
  location.reload();
}

/** the scroll back where it was: the page grows as its data and chunks come in, so it tries each frame for up to a
 *  second, until a finger takes over */
export function rescroll(el: () => Element | null | undefined, y: number): void {
  if (!y) return;
  let n = 0, touched = false;
  addEventListener('touchstart', () => (touched = true), { once: true, passive: true });
  const go = () => {
    if (touched) return;
    const s = el();
    if (s) s.scrollTop = y;
    if ((!s || s.scrollTop < y - 1) && ++n < 60) requestAnimationFrame(go);
  };
  requestAnimationFrame(go);
}
