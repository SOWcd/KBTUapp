// Openers for the sheets that are reachable from anywhere (any avatar opens the profile card, any
// event row opens the event). Each is written once, in openers.ts (it fills `sheets` as it loads; App imports it), or
// for the few that need App's state or its components, in App.svelte; components call these, so no import cycles.
// This module imports types only: ui.svelte.ts imports it, and so do the unit tests that run without a window.
import type { EventCard, Id, LinkCard } from '../api';
import type { AskCtx } from './assistant.svelte';
import type { openers } from './openers';
import type { Overlay } from './ui.svelte';

export type SheetKey = number | string;

/** A closing entry stays mounted for its exit. Return to the live entry without changing its props or scroll. */
export function returnToSheet(stack: Overlay[], component: Overlay['component'], key: SheetKey, close: (id: number) => void): number | undefined {
  const at = stack.findIndex((o) => !o.closing && o.component === component && o.key === key);
  if (at < 0) return;
  riseAt = null; // nothing opens: the mark is not for the next sheet
  for (const o of stack.slice(at + 1).reverse()) if (!o.closing) close(o.id);
  return stack[at].id;
}

// wait: ms before "ok" can be tapped (a second confirm, so a double tap doesn't go through both)
export type Ask = { title: string; facts?: string[]; text?: string; ok: string; cancel: string; danger?: boolean; wait?: number; link?: { label: string; url: string }; even?: boolean;
  choices?: { label: string; items: { value: string; label: string }[]; done: (value: string) => void };
  alternative?: { label: string; run: () => void } };
export type InviteLanding = { code: string; card: LinkCard; alreadyRegistered: boolean };

/** The door: a screen opens out of the round button that was pressed and goes back into it (the app's menu and its
 *  places, a row of round buttons). The opener marks its place on the click; whichever Sheet, Pane, Feed or map mounts
 *  next takes it, once, if still fresh.
 *  fly (the assistant's button, an "Ask AI" row): the assistant's own opening and Back instead (ui/drop.ts, `kri`),
 *  out of a row's icon. */
export type Iris = { x: number; y: number; r: number; el?: HTMLElement; fly?: boolean };
let irisAt: (Iris & { t: number }) | null = null;
export function irisFrom(e: MouseEvent, fly = false) {
  const b = e.currentTarget as HTMLElement, el = (fly && b.querySelector<HTMLElement>('.li')) || b, r = el.getBoundingClientRect(); // .li: ui/Row's icon
  irisAt = { x: r.left + r.width / 2, y: r.top + r.height / 2, r: Math.min(r.width, r.height) / 2, el, fly, t: performance.now() };
}
export function takeIris(): Iris | null {
  const i = irisAt && performance.now() - irisAt.t < 1500 ? irisAt : null;
  irisAt = null;
  return i;
}
/** The rise: a sheet grows out of what was tapped (an event's card, a club's row, a game's cover) and goes back into
 *  it (ui/rise.ts). The tap marks its thing and where the finger was; the Sheet that mounts next takes it, once, within
 *  1.5 s: a mark no sheet took (its chunk never came) lets go of the page it was on. */
type Rise = { el: Element; x: number; y: number };
let riseAt: Rise | null = null;
export function riseFrom(el: Element | null | undefined) {
  const { clientX: x = NaN, clientY: y = NaN } = (globalThis.event ?? {}) as Partial<MouseEvent>, mark = el ? { el, x, y } : null;
  riseAt = mark;
  if (mark) setTimeout(() => { if (riseAt === mark) riseAt = null; }, 1500);
}
export function takeRise(): Rise | null {
  const r = riseAt; riseAt = null;
  return r;
}
/** the mark back for the sheet about to open, after its chunk has come (openers.ts lazy kept it with its own opening);
 *  at: the tap's time, too long ago and the sheet opens the plain way */
export function giveRise(r: Rise | null, at: number) { riseAt = performance.now() - at < 1500 ? r : null; }
/** the assistant's opening and its Back (ui/drop.ts sets them as the assistant's chunk loads: out of the start chunk);
 *  calm: the quiet fade out under reduced motion and power saving; gone: the screen left the page, whatever was moving */
export const kri: { open?: (el: HTMLElement, i: Iris) => Animation; shut?: (el: HTMLElement, i: Iris) => Animation; calm?: (el: HTMLElement, done: () => void) => void; gone?: (el: HTMLElement) => void } = {};
// The door's way: the screen swells out of the button as the menu it was picked from does, whole, about the button's
// own point, solid by the time it is half open, and a ripple of light crosses it from there; Back folds it into the
// button, eased into it, and the button catches it. One transform and one opacity on the screen's own layer: nothing
// is clipped, laid out or painted while it moves. Back in the middle of the opening: the frame on screen, backwards.
// Reduced motion and power saving: a 120 ms fade.
const OPEN = 420, OUT = 'cubic-bezier(.2, .85, .25, 1)', SHUT = 340, BACK = 'cubic-bezier(.5, 0, .2, 1)', WAKE = 240;
const doors = new WeakMap<HTMLElement, Animation>();
const quiet = () => document.documentElement.classList.contains('lowfx') || matchMedia('(prefers-reduced-motion: reduce)').matches; // ui/fold calm(), which this module cannot import
const mark = (name: string) => { const e = document.createElement('i'); e.className = name; e.setAttribute('aria-hidden', 'true'); return e; };
/** the screen at the button: as wide as it, about its middle; every read before the first write */
function small(el: HTMLElement, i: Iris): string {
  const b = el.getBoundingClientRect(), s = Math.max(0.08, Math.min(0.3, (2 * i.r) / b.width));
  return `translate(${(i.x - b.left - b.width / 2) * (1 - s)}px, ${(i.y - b.top - b.height / 2) * (1 - s)}px) scale(${s})`;
}
/** where the button comes to rest: its bar is let go in the frame Back is pressed and glides back on its own spring
 *  while the screen folds, so the place is the button's now less the way its bar still has to go; gone: where it was */
function home(i: Iris): Iris {
  const box = i.el?.isConnected ? i.el.getBoundingClientRect() : null;
  if (!box?.width || !box.height) return i;
  const bar = i.el!.parentElement, shift = bar ? getComputedStyle(bar).transform : 'none', off = shift === 'none' ? null : new DOMMatrixReadOnly(shift);
  return { ...i, x: box.left + box.width / 2 - (off?.e ?? 0), y: box.top + box.height / 2 - (off?.f ?? 0), r: Math.min(box.width, box.height) / 2 };
}
/** the button catches the screen: it gives and springs back, a ripple leaves its rim */
function land(i: Iris) {
  const ring = mark('door-ring'), gone = () => ring.remove();
  ring.style.cssText = `left:${i.x - i.r}px;top:${i.y - i.r}px;width:${2 * i.r}px;height:${2 * i.r}px`;
  document.body.append(ring);
  ring.animate({ transform: ['scale(1)', 'scale(1.9)'], opacity: [0.5, 0] }, { duration: 460, easing: OUT, fill: 'both' }).finished.then(gone, gone);
  if (i.el?.isConnected) i.el.animate([{ transform: 'scale(1)' }, { transform: 'scale(.9)', offset: 0.22 }, { transform: 'scale(1.05)', offset: 0.58 }, { transform: 'scale(1)' }], { duration: 460, easing: 'ease-out', composite: 'add' }); // over its own resting transform, never in its place
}
/** the focus when such a screen leaves: back to what opened it or, that gone with the menu it was picked in, to the
 *  door's button (never to a text field: that would bring the keyboard up) */
export function focusBack(from: HTMLElement | null | undefined, i?: { el?: HTMLElement } | null) {
  const to = from?.isConnected && !from.closest('[inert]') ? from : i?.el;
  if (to?.isConnected && !to.matches('input, textarea, [contenteditable]')) to.focus({ preventScroll: true });
}
// The top bars (the capsule, the pills, the Home Screen strip) go with a screen as it passes over them: the screen's
// own once it covers them, the screen's under once it has shrunk off them (Overlay.front; the strip reads data-behind,
// lib/statusColor.ts). `done` says it has crossed, looked at each frame (the door: solid and most of the way out at 30%
// of its opening, half folded at half its closing; the map's circle: past both top corners).
const crossings = new WeakMap<HTMLElement, number>();
export function cross(el: HTMLElement, o: Front | undefined, done: () => boolean, to: boolean | undefined) {
  if (!o) return;
  cancelAnimationFrame(crossings.get(el) ?? 0);
  const set = (f: boolean | undefined) => { o.front = f; el.toggleAttribute('data-behind', f === false); };
  set(to === false);
  const tick = () => { if (done()) set(to); else crossings.set(el, requestAnimationFrame(tick)); };
  crossings.set(el, requestAnimationFrame(tick));
}
export const stay = (el: HTMLElement) => cancelAnimationFrame(crossings.get(el) ?? 0);
const after = (ms: number) => { const t = performance.now() + ms; return () => performance.now() >= t; };
type Front = { front?: boolean };
/** the opening over `el`, already in its place (the menu it was picked in has stepped under it: ui/Menu, ui/AssistPanel) */
export function irisOpen(el: HTMLElement, i: Iris, o?: Front): Animation {
  if (i.fly && kri.open) return kri.open(el, i);
  if (quiet()) { cross(el, o, after(60), undefined); return el.animate({ opacity: [0, 1] }, { duration: 120, easing: 'ease-out' }); }
  cross(el, o, after(OPEN * 0.3), undefined);
  const from = small(el, i);
  el.classList.add('door-on');
  const a = el.animate([{ transform: from, opacity: 0 }, { opacity: 1, offset: 0.3 }, { transform: 'none', opacity: 1 }], { duration: OPEN, easing: OUT });
  doors.set(el, a);
  const wake = mark('door-wake'), far = Math.hypot(Math.max(i.x, innerWidth - i.x), Math.max(i.y, innerHeight - i.y)), gone = () => wake.remove();
  wake.style.cssText = `left:${i.x}px;top:${i.y}px`;
  document.body.append(wake);
  wake.animate({ transform: [`scale(${i.r / WAKE})`, `scale(${far / WAKE})`], opacity: [0, 1, 0], offset: [0, 0.3, 1] }, { duration: OPEN + 120, easing: OUT, fill: 'both' }).finished.then(gone, gone);
  a.addEventListener('cancel', gone); // Back took it over, or the screen left the page
  const rest = () => { if (doors.get(el) !== a) return; doors.delete(el); el.classList.remove('door-on'); }; // not its own any more: Back took it over
  a.finished.then(rest, rest);
  return a;
}
/** ...and Back, into the place it opened from; the caller takes the screen away when it ends */
export function irisShut(el: HTMLElement, i: Iris, o?: Front): Animation {
  if (i.fly && kri.shut) return kri.shut(el, i);
  // Back before it crossed the bars: they stay the screen's under; else its own until it is half folded
  const off = (ms: number) => { if (o?.front === false) stay(el); else cross(el, o, after(ms / 2), false); };
  if (quiet()) { off(120); return el.animate({ opacity: [getComputedStyle(el).opacity, '0'] }, { duration: 120, easing: 'ease-out', fill: 'forwards' }); } // from the frame on screen: Back while it fades in
  const to = home(i), was = doors.get(el);
  let a: Animation;
  if (was && was.playState !== 'finished' && was.playState !== 'idle') { // Back while it opens: home from where it stands (the way it came), in the time it took to get there
    const now = getComputedStyle(el), at = { transform: now.transform, opacity: now.opacity }, t = Number(was.currentTime) / OPEN;
    const end = { transform: (was.effect as KeyframeEffect).getKeyframes()[0].transform as string, opacity: 0 };
    doors.delete(el); was.cancel();
    off(Math.max(140, SHUT * t));
    a = el.animate([at, end], { duration: Math.max(140, SHUT * t), easing: BACK, fill: 'forwards' });
  } else {
    const end = small(el, to); // read before the write
    off(SHUT);
    el.classList.add('door-on');
    a = el.animate([{ transform: 'none', opacity: 1 }, { opacity: 1, offset: 0.6 }, { transform: end, opacity: 0 }], { duration: SHUT, easing: BACK, fill: 'forwards' });
  }
  a.addEventListener('finish', () => land(to));
  return a;
}
/** door: picked in the app's menu, it opens as the menu's other places do; else in its own ring (screens/map/mapDoor.ts) */
export type MapOrigin = Pick<Iris, 'x' | 'y' | 'r'> & { el: HTMLElement; door?: boolean };
/** Keep the origin with this opening, including while the map chunk is loading. */
export function openMapFrom(trigger: MouseEvent | HTMLElement, door = false) {
  const el = trigger instanceof HTMLElement ? trigger : trigger.currentTarget as HTMLElement;
  const box = el.getBoundingClientRect();
  sheets.map(undefined, undefined, undefined, { el, x: box.left + box.width / 2, y: box.top + box.height / 2, r: Math.min(box.width, box.height) / 2, door });
}

/** An event's Check-in (CheckIn.svelte) with its door: the ticket scanner, the QR and the guest lists, a switch apart.
 *  A member's full door: an ordinary public event only, never the volunteers ledger's club `vol`; elsewhere the
 *  scanner alone. runs: its organizers; roll: may run its roll calls too (the club's events right); scan: its door is
 *  theirs to work (not Admin's, not a partner's event). */
export function registration(e: EventCard, runs: boolean, vol?: Id, roll = false, scan = true): void {
  sheets.checkIn(e.id, { roll, scan, qr: !e.guestHost && (runs || (!e.meeting && e.visibility !== 'members' && e.visibility !== 'leaders' && e.org.id !== vol)) });
}

// App's own (App.svelte sets them): no-ops until it does
const own = {
  login: (_after?: () => void, _lock?: boolean): void | Promise<void> => {}, // its LoginSheet, one at a time
  assistant: (_ctx?: AskCtx) => {},      // the students' assistant (with the forum's switch); ctx: asked from that card
  /** the server says the policy changed (a refused write): the fresh /api/me raises the gate (ConsentGate) */
  consent: () => {},
  /** a new achievement level just earned in a sheet that stays open (the anthem's): its unlock moment now, over it */
  celebrate: () => {},
  registry: (_focus?: 'memos') => {}, // DMP's whole registry in a sheet (for the admin); App notes it opened in this launch (lib/desk.ts)
  /** In-app confirmation (never a system dialog); resolves true on "ok". */
  ask: (_q: Ask): Promise<boolean> => Promise.resolve(false),
  /** a choice between two equal answers, neither one leading (even); null = closed without answering */
  choose: (_q: Ask): Promise<boolean | null> => Promise.resolve(null),
  /** the same with a few words to write (a meeting's "Can't make it": why); null = cancelled. tel: a phone number instead,
   *  handed over as +7XXXXXXXXXX; value: filled in to edit; line: one line, Enter answers (a nick); exact: the keyboard never capitalizes or corrects it */
  askText: (_q: Ask & { placeholder: string; max: number; tel?: boolean; value?: string; line?: boolean; exact?: boolean; count?: boolean }): Promise<string | null> => Promise.resolve(null),
  /** our own t.me link's startapp, opened as if tapped (App.deepLink): a scanner that read one of our QRs */
  deepLink: (_p: string) => {},
};
export const sheets = own as typeof own & typeof openers;
