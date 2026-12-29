// The boot screen of index.html (#boot: the emblem on the plain ground, painted before the bundle), handed over to the page.
import { checkLaunchLayout } from './stats';
import { ux } from './ux';
const el = () => document.getElementById('boot');
const still = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

/** Inside Telegram the page has no boot screen of its own (index.html): shown while the launch must wait for the server */
export function bootShow(): void {
  document.documentElement.dataset.boot = document.documentElement.dataset.theme;
  const b = el();
  if (b) b.style.pointerEvents = 'auto'; // no tap reaches the app under it before the server's word
}

/** over everything again, its emblem in the middle: a session check under way */
export const bootOver = (): void => el()?.classList.remove('u');

/** Under the page from now on, as its ground: the lights wake, the legend goes, the emblem's mark is hidden: the page
 *  draws its own in its place. Returns where that mark stood, for the page's to start from; null when there is nothing
 *  to carry on (no boot screen, already under, less motion asked for). */
export function bootUnder(): DOMRect | null {
  const b = el(), m = b?.querySelector('.mk');
  if (!b || !m || b.classList.contains('u')) return null;
  const from = m.getBoundingClientRect();
  b.classList.add('u');
  return still() || !from.width ? null : from;
}

/** The first screen is whole under the splash: its answers are in (`answers`; none to wait for over the last copy), the
 *  Afisha has drawn them and its lead card's cover is loaded, so the splash lets go of a finished screen and nothing
 *  comes in after it. Never later than HOLD ms after the app was ready: a fast start matters more than a whole one.
 *  At once where no splash covers the app (Telegram opening on its copy). */
const HOLD = 900;
export function firstScreen(answers?: Promise<unknown>): Promise<void> {
  if (!el()?.offsetWidth) return Promise.resolve();
  const end = performance.now() + HOLD, home = ux === '26' ? '.tab.on .t26' : '.tab.on .page';
  const frame = () => new Promise<void>((r) => requestAnimationFrame(() => r()));
  const whole = async () => {
    await answers;
    do await frame(); while (!document.querySelector(home) && performance.now() < end);
    await frame(); // the answers' own frame
    const cover = document.querySelector<HTMLImageElement>(`${home} .heroes img`);
    if (cover && !cover.complete) await new Promise((r) => { cover.onload = cover.onerror = r; });
  };
  return Promise.race([whole(), new Promise<void>((r) => setTimeout(r, HOLD))]);
}

/** gone: its emblem settles back and dissolves over the stationary app (a signed-in launch; index.html's .o, 0.3 s,
 *  whatever the intro was doing), or at once when the app already covers it. An app ready sooner than 0.4 s after the
 *  first paint waits until then (owner, Nov 22: the intro is seen), and until the phone's ground has faded into the app's
 *  where the two themes differ (index.html's .was, 0.3 s from the first frame). */
export function bootOut(): void {
  const b = el();
  if (!b) return;
  b.style.pointerEvents = '';
  checkLaunchLayout(); // already painted under the splash; observe before its handoff can move the root
  const gone = () => { b.remove(); delete document.documentElement.dataset.boot; }; // (its ground on <html> goes with it: the theme's own from here)
  if (b.classList.contains('u') || still() || !b.offsetWidth) return gone();
  const out = () => {
    const on = document.documentElement.dataset, fade = b.querySelector('.was')?.getAnimations?.()[0];
    if (on.from && on.go == null) requestAnimationFrame(out);
    else if (fade) void fade.finished.then(out, out);
    else { b.classList.add('o'); setTimeout(gone, 340); }
  };
  // the legend's animation began with the first paint: its clock is the time since (none once it has ended, 0.6 s)
  const t = Number(b.querySelector('.lg')?.getAnimations?.()[0]?.currentTime ?? NaN);
  if (t >= 0 && t < 400) setTimeout(out, 400 - t); else out();
}
