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
export type Ask = { title: string; facts?: string[]; text?: string; ok: string; cancel: string; danger?: boolean; wait?: number; link?: { label: string; url: string }; even?: boolean; drop?: { label: string; go: () => void } };
export type InviteLanding = { code: string; card: LinkCard; alreadyRegistered: boolean };

/** The iris: a screen opens out of the round button that was pressed (the map's opening, more often).
 *  The opener marks its place on the click; whichever Sheet, Pane or Feed mounts next takes it, once, if still fresh.
 *  fly (the assistant's button, an "Ask AI" row): the assistant's own opening and Back instead (ui/drop.ts, `kri`),
 *  out of a row's icon. */
export type Iris = { x: number; y: number; r: number; el?: HTMLElement; fly?: boolean };
let irisAt: (Iris & { t: number }) | null = null;
export function irisFrom(e: MouseEvent, fly = false) {
  const b = e.currentTarget as HTMLElement, el = (fly && b.querySelector<HTMLElement>('.li')) || b, r = el.getBoundingClientRect(); // .li: ui/Row's icon
  irisAt = { x: r.left + r.width / 2, y: r.top + r.height / 2, r: Math.min(r.width, r.height) / 2, el, fly, t: performance.now() };
}
const peekIris = (): Iris | null =>
  irisAt && performance.now() - irisAt.t < 1500 && !matchMedia('(prefers-reduced-motion: reduce)').matches ? irisAt : null;
export function takeIris(): Iris | null {
  const i = peekIris(); irisAt = null;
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
const OUT = 'cubic-bezier(.32, .8, .3, 1)', BACK = 'cubic-bezier(.45, 0, .2, 1)';
/** the assistant's opening and its Back (ui/drop.ts sets them as the assistant's chunk loads: out of the start chunk);
 *  calm: the quiet fade out under reduced motion and power saving; gone: the screen left the page, whatever was moving */
export const kri: { open?: (el: HTMLElement, i: Iris) => Animation; shut?: (el: HTMLElement, i: Iris) => Animation; calm?: (el: HTMLElement, done: () => void) => void; gone?: (el: HTMLElement) => void } = {};
/** the circle opening over `el`, already in its place; clip-path only, the screen under it is painted once */
export function irisOpen(el: HTMLElement, i: Iris): Animation {
  if (i.fly && kri.open) return kri.open(el, i);
  const b = el.getBoundingClientRect(), x = i.x - b.left, y = i.y - b.top;
  return el.animate({ clipPath: [`circle(${i.r}px at ${x}px ${y}px)`, `circle(${Math.hypot(Math.max(x, b.width - x), Math.max(y, b.height - y))}px at ${x}px ${y}px)`] }, { duration: 520, easing: OUT });
}
/** ...and closing back into the place it opened from (Sheet `shut`): the same circle the other way, eased out at its end
 *  as the map's (an ease-in close "hit like a hammer"), gone in its last third */
export function irisShut(el: HTMLElement, i: Iris): Animation {
  if (i.fly && kri.shut) return kri.shut(el, i);
  const b = el.getBoundingClientRect(), x = i.x - b.left, y = i.y - b.top;
  return el.animate({ clipPath: [`circle(${Math.hypot(Math.max(x, b.width - x), Math.max(y, b.height - y))}px at ${x}px ${y}px)`, `circle(${i.r}px at ${x}px ${y}px)`], opacity: [1, 1, 0] }, { duration: 440, easing: BACK, fill: 'forwards' });
}
export type MapOrigin = Pick<Iris, 'x' | 'y' | 'r'> & { el: HTMLElement };
/** Keep the origin with this opening, including while the map chunk is loading. */
export function openMapFrom(trigger: MouseEvent | HTMLElement) {
  const el = trigger instanceof HTMLElement ? trigger : trigger.currentTarget as HTMLElement;
  const box = el.getBoundingClientRect();
  sheets.map(undefined, undefined, undefined, { el, x: box.left + box.width / 2, y: box.top + box.height / 2, r: Math.min(box.width, box.height) / 2 });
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
