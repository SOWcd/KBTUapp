// The on-screen keyboard as one number: how many pixels of the app's box it covers at the bottom (keyboard.h).
// The app's box (#app) keeps the height it had without a keyboard (--app-h): the webview shrinking under it (Telegram
// iOS resizes it 0.4 s after the keyboard came up, WebAppController; Android with it, in steps) relays out nothing, so
// nothing jumps. What sits at the bottom rides up by keyboard.h instead: a sheet (ui/Sheet) moves its panel or its
// footer with one tween timed like the keyboard; the scroller holding the field (a page, a pane) gets that much more
// room at its end. Nothing is set on the root while typing: a root attribute or variable restyled the whole app
// (~100 ms on a full tab, in the middle of the keyboard's rise).
// The covered part is read from window.visualViewport, which shrinks first on iOS (the keyboard over the webview) and
// together with the window on Android; one formula holds through both phases: the box's height minus the visible
// bottom. A hardware keyboard covers nothing: 0.
// iOS reports late: Telegram's frame change lands ~0.4 s after the keyboard started, when it is fully up, and the
// content then jumped into place under a keyboard that had slid over it. So on iOS a tap into a field starts the ride
// at once, towards the height the keyboard had last time (remembered per screen width); the real report then corrects
// it with a short glide. No report at all (a field in a sheet can stay under the keyboard on an iPhone):
// the guess holds while the field has the focus, a field too high beats a field nobody can see.
// ponytail: an iPhone with a hardware keyboard gets a sheet lifted for nothing; tell them apart if someone meets it.
// Android's webview resizes in step with its keyboard: no guess there.
import { on, onIos, tgTry } from '../tg';

export const keyboard = $state({ h: 0 });

// what opens a keyboard (iOS's date and time fields open a popover, a readonly one nothing)
const EDIT = 'textarea:not([readonly], :disabled, [inputmode=none]), [contenteditable=""], [contenteditable="true"], input:not([type=checkbox], [type=radio], [type=range], [type=button], [type=submit], [type=reset], [type=image], [type=file], [type=color], [type=date], [type=time], [type=datetime-local], [type=month], [type=week], [readonly], :disabled, [inputmode=none])';
export const editing = () => !!(document.activeElement as Element | null)?.matches?.(EDIT);
/** the keyboard's own motion: iOS announces 0.25 s (UIKeyboardAnimationDurationUserInfoKey) on its private spring-like
 *  curve 7, here an ease-out a touch ahead of it (the field never under its edge); Android's inset animation */
export const KB_MS = onIos ? 250 : 220;
/** the same motion for CSS: what stands on the keyboard (the Forum's writing card, an answer's field) moves on it, so
 *  card and keyboard are one piece the whole way, up and down */
export const KB_EASE = 'cubic-bezier(.17, .59, .4, .97)';
export const kbEase = (x: number) => (x >= 1 ? 1 : x <= 0 ? 0 : 1 - Math.pow(1 - x, 3.2));

let full = 0, wide = 0, settle = 0, still = 0, focusAt = 0;
// the guess: its height while no real report came yet; firm: the real reports stopped changing; tapAt: a keyboard comes
// only for a field focused by a tap (iOS)
let guess = 0, firm = 0, tapAt = -1e9;
// the home bar's strip before a keyboard came (strip(), below); when a field last lost the focus
let home: number | undefined, blurAt = -1e9;
const KEY = 'kb-h';
let learnt: Record<string, number> = {};
try { learnt = JSON.parse(localStorage.getItem(KEY) || '{}') || {}; } catch { /* blocked */ }
// first run: iPhone's keyboard with its suggestions bar, 336 pt on the 375-393 pt phones, 346 on the wide ones; a
// landscape phone or an iPad waits for one real report
const guessFor = () => learnt[innerWidth] ?? (innerWidth < 400 ? 336 : innerWidth < 500 ? 346 : 0);
function learn(h: number) {
  if (!onIos || h < 60 || learnt[innerWidth] === h) return;
  learnt[innerWidth] = h;
  try { localStorage.setItem(KEY, JSON.stringify(learnt)); } catch { /* blocked */ }
}
function predict() {
  const g = onIos && performance.now() - tapAt < 1000 && editing() ? guessFor() : 0;
  if (g) guess = g;
}
/** how long a rise may take to land with the keyboard: what is left of its motion since the field took the focus (a
 *  late report, Telegram iOS's resize 0.4 s on, finds it up already: a short glide, not a slow one) */
export const riseMs = () => Math.max(120, KB_MS - (performance.now() - focusAt));
const root = typeof document !== 'undefined' ? document.documentElement : null;

/** how far a bottom-anchored box (a sheet) may rise: up to its max-height, read as the height it takes stretched for one
 *  layout. Its computed max-height keeps the percentage ("calc(100% - 58px)"): parsed, that was NaN, a short sheet never
 *  rose and its footer went up alone, clipped out of the panel (Ask's team name under the keyboard) */
export function roomAbove(el: HTMLElement) {
  const h = el.offsetHeight, s = el.style, was = s.height, eased = s.transition;
  s.transition = 'none'; // Reduce Motion's 1 ms on every property (base.css) eased the height: read at once, it was still the old one
  s.height = '100000px';
  const max = el.offsetHeight;
  s.height = was;
  void el.offsetHeight; // back before the transition is
  s.transition = eased;
  return Math.max(0, max - h);
}

// a mouse (an iPad's trackpad) takes the focus off the field as its button goes down: what stands on the keyboard waits
// for the release, or it slides from under the pointer and the click is lost. A finger's tap is told whole, once it is up
let pressed = false;
const release = () => { if (pressed) { pressed = false; setTimeout(apply); } }; // (after the click)

function apply() {
  if (pressed && keyboard.h && !editing()) return;
  const vv = window.visualViewport;
  // iOS pans the visual viewport to show a field the keyboard covers (the whole app slid up, then down): we place the
  // field ourselves, so the pan goes back
  if (vv && editing() && (vv.offsetTop > 0 || scrollY > 0)) scrollTo(0, 0);
  const bottom = vv ? vv.offsetTop + vv.height : innerHeight;
  // below 60 px it's no keyboard (a bar, a rounding); while no field has the focus it's none either (it is going down)
  let h = Math.max(0, Math.round(full - bottom));
  if (h < 60 || !editing()) h = 0;
  if (!editing()) guess = 0;
  // the real one rising in parts never pulls the guess back down; once its reports stand, it alone
  else if (guess && h) { clearTimeout(firm); firm = window.setTimeout(() => { guess = 0; apply(); learn(keyboard.h); }, Math.max(150, focusAt + KB_MS + 150 - performance.now())); }
  h = Math.max(h, guess);
  if (h !== keyboard.h) {
    keyboard.h = h;
    // for what the bar's own field searches (ui/StandaloneBar): no scroller of its own to pad. Only then: set for every
    // field it restyled the app as the keyboard went, and on an iPhone the tap on a sheet's Save was lost
    if (h && root?.hasAttribute('data-search')) root.style.setProperty('--keyboard-h', `${h}px`);
    else if (!h) root?.style.removeProperty('--keyboard-h');
    pad(h);
    clearTimeout(still);
    if (h) still = window.setTimeout(() => { reveal(); if (!guess) learn(keyboard.h); }, KB_MS + 60); // once it stands
  }
}

function measure() {
  // a turn of the phone (or a desktop window's new width) starts over; the box grows at once, and shrinks only when
  // things are calm and nothing is being typed (a keyboard going down passes through every smaller height)
  if (innerWidth !== wide) { wide = innerWidth; full = innerHeight; }
  else if (innerHeight > full) full = innerHeight;
  clearTimeout(settle);
  settle = window.setTimeout(() => { if (!editing() && innerHeight !== full) { full = innerHeight; root!.style.setProperty('--app-h', `${full}px`); apply(); } }, 700);
  root!.style.setProperty('--app-h', `${full}px`);
  apply();
}

if (root && typeof window !== 'undefined') {
  measure();
  addEventListener('resize', measure);
  window.visualViewport?.addEventListener('resize', measure);
  window.visualViewport?.addEventListener('scroll', apply);
  // focus moving from field to field is one focusout then one focusin in the same task: look after both
  addEventListener('pointerdown', (e) => { tapAt = performance.now(); pressed = e.pointerType === 'mouse'; }, true);
  addEventListener('pointerup', release, true);
  addEventListener('pointercancel', release, true);
  addEventListener('focusin', () => {
    if (!keyboard.h) { focusAt = performance.now(); predict(); }
    queueMicrotask(apply);
    if (keyboard.h) setTimeout(reveal, 60); // up already: the next field
  });
  addEventListener('focusout', () => { blurAt = performance.now(); queueMicrotask(apply); });
  if (onIos) on('safeAreaChanged', strip);
}

// The home bar's strip under the keyboard. Telegram iOS says there is none while its webview stands on the keyboard and
// gives it back ~0.4 s after the keyboard left: what stands on the strip (the tab bar, the Forum's plus, a field at the
// screen's end) was uncovered 11 px low, then jumped up. So a strip that shrinks while a field has the focus, or just
// had it, is held as it was (tokens.css reads --safe-hold first) until Telegram's word is true again. Written in
// Telegram's own event, where it rewrites its variable anyway: the app is restyled once, as before.
function strip() {
  let now: number | undefined;
  tgTry((w) => { now = w.safeAreaInset?.bottom; });
  if (now == null) return;
  if (home != null && now < home && (editing() || performance.now() - blurAt < 600)) root!.style.setProperty('--safe-hold', `${home}px`);
  else { home = now; root!.style.removeProperty('--safe-hold'); }
}

// the room: a spacer at the end of the field's scroller (Sheet keeps its own: data-kb-own); one at a time
let spacer: HTMLElement | null = null;
const scrollerOf = (el: Element | null) => {
  let sc = el?.parentElement ?? null;
  while (sc && sc !== document.body && !/auto|scroll/.test(getComputedStyle(sc).overflowY)) sc = sc.parentElement;
  return sc === document.body ? null : sc;
};
function pad(h: number) {
  const sc = h ? scrollerOf(document.activeElement) : null;
  if (!sc || sc.hasAttribute('data-kb-own')) { spacer?.remove(); spacer = null; return; }
  if (spacer?.parentElement !== sc) { spacer?.remove(); spacer = document.createElement('div'); spacer.setAttribute('aria-hidden', 'true'); spacer.style.flex = 'none'; }
  spacer.style.height = `${h}px`;
  if (sc.lastElementChild !== spacer) sc.append(spacer);
}

/** the focused field, if the keyboard hides it (or a sheet's raised footer does), scrolled into the visible part of
 *  its scroller, smoothly; the browser's own reveal was what moved the whole page */
export function reveal() {
  const el = document.activeElement as HTMLElement | null;
  if (!el || !editing()) return;
  // a field in a sheet's body: above its raised footer too
  const foot = el.closest('.sheet')?.querySelector(':scope > .foot');
  const limit = foot && !foot.contains(el) ? foot.getBoundingClientRect().top : Infinity;
  const sc = scrollerOf(el);
  if (!sc) return;
  // the keyboard as we hold it (the guess included: the webview may not know of it yet)
  const bottom = Math.min(limit, full - keyboard.h) - 16;
  const r = el.getBoundingClientRect(), top = sc.getBoundingClientRect().top + 8;
  const by = r.bottom > bottom ? Math.min(r.bottom - bottom, r.top - top) : r.top < top ? r.top - top : 0;
  if (by) sc.scrollBy({ top: by, behavior: 'smooth' });
}
