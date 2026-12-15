// Openers for the sheets that are reachable from anywhere (any avatar opens the profile card, any
// event row opens the event). Each is written once, in openers.ts (it fills `sheets` as it loads; App imports it), or
// for the few that need App's state or its components, in App.svelte; components call these, so no import cycles.
// This module imports types only (and the door, which touches the window only when called): ui.svelte.ts imports it,
// and so do the unit tests that run without a window.
import type { EventCard, Id, LinkCard } from '../api';
import type { AskCtx } from './assistant.svelte';
import type { openers } from './openers';
import type { Overlay } from './ui.svelte';
import { doorOpen, doorShut, type From } from '../../ui/door';

export type SheetKey = number | string;

/** A closing entry stays mounted for its exit. Return to the live entry without changing its props or scroll. */
export function returnToSheet(stack: Overlay[], component: Overlay['component'], key: SheetKey, close: (id: number) => void): number | undefined {
  const at = stack.findIndex((o) => !o.closing && o.component === component && o.key === key);
  if (at < 0) return;
  for (const o of stack.slice(at + 1).reverse()) if (!o.closing) close(o.id);
  return stack[at].id;
}

// wait: ms before "ok" can be tapped (a second confirm, so a double tap doesn't go through both)
export type Ask = { title: string; facts?: string[]; text?: string; ok: string; cancel: string; danger?: boolean; wait?: number; link?: { label: string; url: string }; even?: boolean; drop?: { label: string; go: () => void } };
export type InviteLanding = { code: string; card: LinkCard; alreadyRegistered: boolean };

/** where the map was opened from (the control): it opens out of there and goes back into it (mapDoor.ts) */
export const mapFrom: { at: From | null } = { at: null };
/** The iris: a screen opens out of the round button that was pressed (ui/door.ts).
 *  The opener marks its place on the click; whichever Sheet, Pane or Feed mounts next takes it, once, if still fresh. */
export type Iris = From;
const place = (e: MouseEvent, glyph?: Element | null): From => {
  const el = e.currentTarget as HTMLElement, r = el.getBoundingClientRect();
  return { x: r.left + r.width / 2, y: r.top + r.height / 2, r: Math.min(r.width, r.height, 54) / 2, el, glyph };
};
let irisAt: (Iris & { t: number }) | null = null;
export function irisFrom(e: MouseEvent, glyph?: Element | null) { irisAt = { ...place(e, glyph), t: performance.now() }; }
export function takeIris(): Iris | null {
  const i = irisAt && performance.now() - irisAt.t < 1500 && !matchMedia('(prefers-reduced-motion: reduce)').matches ? irisAt : null;
  irisAt = null;
  return i;
}
export { doorOpen as irisOpen, doorShut as irisShut };
/** open the map out of the control that was pressed, wherever that control lives */
export function openMapFrom(e: MouseEvent, glyph?: Element | null) {
  mapFrom.at = place(e, glyph);
  sheets.map();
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
  login: (_after?: () => void, _lock?: boolean) => {}, // its LoginSheet, one at a time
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
   *  handed over as +7XXXXXXXXXX; value: filled in to edit; line: one line, Enter answers (a nick) */
  askText: (_q: Ask & { placeholder: string; max: number; tel?: boolean; value?: string; line?: boolean; count?: boolean }): Promise<string | null> => Promise.resolve(null),
  /** our own t.me link's startapp, opened as if tapped (App.deepLink): a scanner that read one of our QRs */
  deepLink: (_p: string) => {},
};
export const sheets = own as typeof own & typeof openers;
