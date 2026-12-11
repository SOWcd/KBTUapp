// Openers for the sheets that are reachable from anywhere (any avatar opens the profile card, any
// event row opens the event). Each is written once, in openers.ts (it fills `sheets` as it loads; App imports it), or
// for the few that need App's state or its components, in App.svelte; components call these, so no import cycles.
// This module imports types only (and lib/variant, which touches no window until asked): ui.svelte.ts imports it, and
// so do the unit tests that run without a window.
import type { EventCard, Id, LinkCard } from '../api';
import type { AskCtx } from './assistant.svelte';
import type { openers } from './openers';
import type { Overlay } from './ui.svelte';
import { variant } from '../variant';

export type SheetKey = number | string;

/** A closing entry stays mounted for its exit. Return to the live entry without changing its props or scroll. */
export function returnToSheet(stack: Overlay[], component: Overlay['component'], key: SheetKey, close: (id: number) => void): number | undefined {
  const at = stack.findIndex((o) => !o.closing && o.component === component && o.key === key);
  if (at < 0) return;
  for (const o of stack.slice(at + 1).reverse()) if (!o.closing) close(o.id);
  return stack[at].id;
}

// wait: ms before "ok" can be tapped (a second confirm, so a double tap doesn't go through both)
export type Ask = { title: string; facts?: string[]; text?: string; ok: string; cancel: string; danger?: boolean; wait?: number; link?: { label: string; url: string }; even?: boolean };
export type InviteLanding = { code: string; card: LinkCard; alreadyRegistered: boolean };

/** where the map was opened from (the control's middle): it grows out of there and goes back towards it (mapDoor.ts) */
export const mapFrom: { at: { x: number; y: number } | null } = { at: null };
/** The iris: a screen opens out of the round button that was pressed (the map's opening, more often).
 *  The opener marks its place on the click; whichever Sheet, Pane or Feed mounts next takes it, once, if still fresh.
 *  fly (the assistant's button): the button itself leaves the bar for the screen's middle and the screen opens out of
 *  it there; Back folds the screen into it and it flies home (lib/variant.ts `kri`: orb, bloom, or the plain iris). */
type Iris = { x: number; y: number; r: number; el?: HTMLElement; fly?: boolean };
let irisAt: (Iris & { t: number }) | null = null;
export function irisFrom(e: MouseEvent, fly = false) {
  const r = (e.currentTarget as HTMLElement).getBoundingClientRect();
  irisAt = { x: r.left + r.width / 2, y: r.top + r.height / 2, r: Math.min(r.width, r.height) / 2, el: e.currentTarget as HTMLElement, fly, t: performance.now() };
}
const peekIris = (): Iris | null =>
  irisAt && performance.now() - irisAt.t < 1500 && !matchMedia('(prefers-reduced-motion: reduce)').matches ? irisAt : null;
export function takeIris(): Iris | null {
  const i = peekIris(); irisAt = null;
  return i;
}
const OUT = 'cubic-bezier(.32, .8, .3, 1)', BACK = 'cubic-bezier(.45, 0, .2, 1)';
const LAND = 0.4; // the flight's share of the orb's clock; the rest is the screen opening out of it
const GROWN = 1.2, BURST = 3.6; // the orb landed, and as it dissolves into the screen
/** where the circle starts (x, y: the button) and where it opens from (cx, cy: the screen's own mark `[data-iris-to]`,
 *  else a little above the middle), in `el`'s box; far: the radius that covers it all */
function path(el: HTMLElement, i: Iris) {
  const b = el.getBoundingClientRect(), x = i.x - b.left, y = i.y - b.top, way = i.fly ? variant('kri') : 'iris';
  const to = way === 'iris' ? null : el.querySelector('[data-iris-to]')?.getBoundingClientRect();
  const cx = way === 'iris' ? x : to ? to.left + to.width / 2 - b.left : b.width / 2, cy = way === 'iris' ? y : to ? to.top + to.height / 2 - b.top : b.height * 0.4;
  return { way, x, y, cx, cy, far: Math.hypot(Math.max(cx, b.width - cx), Math.max(cy, b.height - cy)), dx: cx - x, dy: cy - y };
}
/** the orb: the pressed button's double (its icon, the bar's body, solid: no backdrop in flight) over everything, from
 *  its place to the middle on an arc (x and y on their own curves), then swelling away as the screen opens; `back`
 *  plays it the other way. transform, translate, scale and opacity only. The real button hides while its double flies. */
let orb: HTMLElement | null = null;
function fly(i: Iris, dx: number, dy: number, ms: number, back: boolean) {
  orb?.remove();
  const d = (orb = document.createElement('div')), svg = i.el?.querySelector('svg');
  d.className = 'iris-orb';
  d.style.cssText = `left:${i.x - i.r}px;top:${i.y - i.r}px;width:${2 * i.r}px;height:${2 * i.r}px`;
  if (svg) d.append(svg.cloneNode(true));
  document.body.append(d);
  if (i.el) i.el.style.visibility = 'hidden';
  const t = { duration: ms, fill: 'both', direction: back ? 'reverse' : 'normal' } as const;
  d.animate([{ translate: '0 0', easing: 'cubic-bezier(.3, 0, .3, 1)' }, { translate: `${dx}px 0`, offset: LAND }, { translate: `${dx}px 0` }], t);
  d.animate([{ transform: 'translateY(0)', easing: 'cubic-bezier(.2, .7, .3, 1)' }, { transform: `translateY(${dy}px)`, offset: LAND }, { transform: `translateY(${dy}px)` }], t);
  d.animate([{ scale: 1, opacity: 1, easing: 'ease-in-out' }, { scale: GROWN, opacity: 1, offset: LAND, easing: 'ease-out' }, { scale: BURST, opacity: 0 }], t)
    .onfinish = () => { d.remove(); if (orb === d) orb = null; if (i.el) i.el.style.visibility = ''; };
}
/** the circle opening over `el`, already in its place; clip-path only, the screen under it is painted once */
export function irisOpen(el: HTMLElement, i: Iris): Animation {
  const { way, x, y, cx, cy, far, dx, dy } = path(el, i), at = `${cx}px ${cy}px`;
  if (way === 'orb') {
    fly(i, dx, dy, 680, false);
    // nothing of it while the orb flies, then out of the orb
    return el.animate([{ clipPath: `circle(0px at ${at})`, easing: 'step-end' }, { clipPath: `circle(${i.r * GROWN}px at ${at})`, offset: LAND, easing: OUT }, { clipPath: `circle(${far}px at ${at})` }], { duration: 680 });
  }
  return el.animate({ clipPath: [`circle(${i.r}px at ${x}px ${y}px)`, `circle(${far}px at ${at})`] }, { duration: 520, easing: OUT });
}
/** ...and closing back into the place it opened from (Sheet `shut`): the same circle the other way, eased out at its end
 *  as the map's (an ease-in close "hit like a hammer"), gone in its last third */
export function irisShut(el: HTMLElement, i: Iris): Animation {
  const { way, x, y, cx, cy, far, dx, dy } = path(el, i), at = `${cx}px ${cy}px`;
  if (way === 'orb') {
    fly(i, dx, dy, 600, true);
    return el.animate([{ clipPath: `circle(${far}px at ${at})`, opacity: 1, easing: BACK }, { clipPath: `circle(${i.r * GROWN}px at ${at})`, opacity: 1, offset: 1 - LAND, easing: 'step-start' }, { clipPath: `circle(0px at ${at})`, opacity: 0 }],
      { duration: 600, fill: 'forwards' });
  }
  return el.animate({ clipPath: [`circle(${far}px at ${at})`, `circle(${i.r}px at ${x}px ${y}px)`], opacity: [1, 1, 0] }, { duration: 440, easing: BACK, fill: 'forwards' });
}
/** open the map out of the control that was pressed, wherever that control lives */
export function openMapFrom(e: MouseEvent) {
  const r = (e.currentTarget as HTMLElement).getBoundingClientRect();
  mapFrom.at = { x: r.left + r.width / 2, y: r.top + r.height / 2 };
  sheets.map();
}

/** The door screen (Scanner.svelte): the ticket scanner, the entrance's QR and the guest lists, one switch apart.
 *  A member's full door: an ordinary public event only, never the volunteers ledger's club `vol`; elsewhere the
 *  scanner alone. runs: its organizers. */
export function registration(e: EventCard, runs: boolean, vol?: Id): void {
  sheets.scanner(e.id, false, !e.guestHost && (runs || (!e.meeting && e.visibility !== 'members' && e.visibility !== 'leaders' && e.org.id !== vol)));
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
