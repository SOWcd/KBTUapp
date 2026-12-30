// Theme: the person's choice (light / dark) or, by default, Telegram's own scheme.
// Switching sets one attribute on <html>; tokens.css does the rest. Rare, so the whole-document
// restyle is fine (the prototype's lag came from CSS vars changed every frame, not from this).
// The switch flows: a view transition grows the new theme as a circle from the tapped button, the way
// Telegram's own night-mode switch does, or fades it in when Telegram changes the scheme on its own.
import { flushSync } from 'svelte';
import { haptic, paint, on, tg, iosHomeScreen } from '../tg';

export type Theme = 'light' | 'dark';
const KEY = 'kb-theme';

export const theme = $state({ current: 'dark' as Theme, chosen: null as Theme | null });

export function initialTheme(telegram: Theme): Theme {
  let chosen: Theme | null = null;
  try { const v = localStorage.getItem(KEY); if (v === 'light' || v === 'dark') chosen = v; } catch { /* blocked */ }
  theme.chosen = chosen;
  // follow Telegram live while the person hasn't picked one
  on('themeChanged', () => { if (!theme.chosen) flow(tg.colorScheme()); });
  return chosen ?? telegram;
}

export function applyTheme(t: Theme, telegramToo = true): void {
  theme.current = t;
  const root = document.documentElement;
  root.dataset.theme = t;
  // The iPhone entrance keeps #boot as its ground. A system-theme change must repaint it with the shell,
  // not leave the launch theme behind the new theme's controls and html/body background.
  if (root.hasAttribute('data-ios-app') && root.hasAttribute('data-boot') && matchMedia('(max-width: 599.98px)').matches)
    root.dataset.boot = t;
  if (telegramToo) paintFor(t);
}

/** Platform chrome follows the app's theme. The Home Screen strip starts from the same CSS ground as the page. */
export function paintFor(t: Theme): void {
  const fallback = t === 'light' ? '#F2F2F7' : '#000000';
  const ground = iosHomeScreen && getComputedStyle(document.documentElement).getPropertyValue('--bg').trim();
  paint(ground || fallback);
}

const webkit = /AppleWebKit/.test(navigator.userAgent) && !/Chrome|Android/.test(navigator.userAgent); // iPhone, Mac Safari
// the soft edge is a share of the circle, so it widens as the circle grows: crisp at the tap, a wide dusk by the far
// corner. Same mask, same cost
const FEATHER = 0.16;
const DUSK = 'radial-gradient(closest-side, black 84%, transparent)'; // 84% = 1 - FEATHER
// ponytail: not yet timed on a phone (a mask repaints the full-screen snapshot each frame); if frames drop, `soft = false`
// brings the hard clip-path circle back
const soft = typeof CSS !== 'undefined' && CSS.supports('mask-image', DUSK);
let running: ViewTransition | null = null; // a second tap mid-way starts over; only the latest one tidies up
/** the running theme or language switch, if any, until its glass has cleared up again (vt-solid, base.css: 360 ms).
 *  The moment it ends the whole page restyles (every glass's colour glides back, iOS rebuilds the backdrops): a toast
 *  that started right then stuttered for its first ~150 ms on an iPhone, so it waits this out */
export const switching = () => running?.finished.catch(() => {}).then(() => new Promise<void>((ok) => setTimeout(ok, 380)));

// cubic-bezier(.3, 0, .2, 1), the circle's easing: the share of its duration it takes to reach progress p
const curve = (a: number, b: number, s: number) => 3 * a * s * (1 - s) ** 2 + 3 * b * s * s * (1 - s) + s ** 3;
function timeAt(p: number): number {
  let lo = 0, hi = 1;
  for (let i = 0; i < 24; i++) { const s = (lo + hi) / 2; if (curve(0, 1, s) < p) lo = s; else hi = s; }
  return curve(0.3, 0.2, (lo + hi) / 2);
}

/** `change` (a new look) under a view transition: a circle growing from `from` (the tapped button), or a fade without
 *  one; `done` (Telegram's own surfaces: its buttons over the top) as the circle passes the top of the screen, or once
 *  the fade is over. Instant where the webview has no view transitions (iOS before 18, old Android webviews), the
 *  person asked for less motion, power saving is on, or nobody sees it (iOS flips the scheme as it pictures an app left). The map's own theme switch uses it too.
 *  The new look's glass is solid while the transition runs (`vt-solid`, base.css): its live snapshot can't draw what's
 *  behind glass (iOS), so the old look's glass showed through and snapped over at the end; once it's
 *  over the glass clears up in a third of a second. `look: 'lang'`: a new language's words come into focus over the
 *  old ones (base.css .vt-lang). */
export function reveal(change: () => void, done: () => void, from?: Element, look?: 'lang'): void {
  if (!document.startViewTransition || document.hidden || matchMedia('(prefers-reduced-motion: reduce)').matches || document.documentElement.classList.contains('lowfx')) { change(); return done(); }
  const root = document.documentElement;
  const b = from?.getBoundingClientRect(), at = b && { x: b.left + b.width / 2, y: b.top + b.height / 2 };
  root.classList.toggle('vt-circle', !!at);
  root.classList.toggle('vt-lang', look === 'lang');
  // WebKit's OLD snapshot drops backdrop-filter too: the bars turned clear at the tap, the page sharp through them, long
  // before the circle came. Solid glass looks the same as blurred glass at a glance, so there
  // it goes solid before the old look is captured
  if (webkit) root.classList.add('vt-solid');
  const vt = (running = document.startViewTransition(() => { root.classList.add('vt-solid'); flushSync(change); }));
  let painted = false;
  const paint = () => { if (!painted && running === vt) { painted = true; done(); } };
  if (at) vt.ready.then(() => {
    // the circle's edge is soft, a FEATHER share of it fading like dusk (a mask growing from the tap); a hard clip-path
    // edge where the webview has no unprefixed mask (Chrome before 120 has view transitions but only -webkit-mask)
    const f = soft ? FEATHER : 0, r = Math.hypot(Math.max(at.x, innerWidth - at.x), Math.max(at.y, innerHeight - at.y)) / (1 - f);
    root.animate(soft ? {
      maskImage: [DUSK, DUSK], maskRepeat: ['no-repeat', 'no-repeat'],
      maskSize: ['0 0', `${2 * r}px ${2 * r}px`], maskPosition: [`${at.x}px ${at.y}px`, `${at.x - r}px ${at.y - r}px`],
    } : { clipPath: [`circle(0 at ${at.x}px ${at.y}px)`, `circle(${r}px at ${at.x}px ${at.y}px)`] },
    { duration: 480, easing: 'cubic-bezier(0.3, 0, 0.2, 1)', pseudoElement: '::view-transition-new(root)' });
    // the top centre, where Telegram's buttons are: the middle of the soft edge passes it
    setTimeout(paint, 480 * timeAt(Math.min(1, Math.hypot(at.x - innerWidth / 2, at.y) / (r * (1 - f / 2)))));
    setTimeout(() => running === vt && haptic.soft(), 480); // the landing: a soft tick as the circle covers the screen
  }).catch(() => {});
  const tidy = () => { paint(); if (running === vt) { running = null; root.classList.remove('vt-circle', 'vt-lang', 'vt-solid'); } };
  vt.finished.then(tidy, tidy);
}

/** Telegram's surfaces (its buttons over the top, the status bar's tint) turn as the circle reaches the top, so the
 *  top changes with the rest of it, not snapping over after the circle. */
function flow(t: Theme, from?: Element, also = () => {}): void {
  if (t !== theme.current) reveal(() => { also(); applyTheme(t, false); }, () => applyTheme(theme.current), from);
  else also();
}

/** The person's pick, or null: Telegram's again; `from` is where the new theme starts to grow (the theme row's icon).
 *  The pick lands inside the change, so the old snapshot still says the old one (the settings row's value) */
export function chooseTheme(t: Theme | null, from?: Element): void {
  try { if (t) localStorage.setItem(KEY, t); else localStorage.removeItem(KEY); } catch { /* blocked */ }
  flow(t ?? tg.colorScheme(), from, () => (theme.chosen = t));
}
