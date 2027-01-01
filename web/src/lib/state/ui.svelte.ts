// Navigation and overlays. One stack for every sheet and full-screen view: Telegram's Back button
// closes the top one (the prototype had a hand-written chain of 15 ifs for this).
import { untrack, type Component } from 'svelte';
import { haptic, onShareBusy } from '../tg';
import { refreshStatusColor } from '../statusColor';
import { t } from '../i18n/index.svelte';
import { acted, count, timed, type Screen } from '../stats';
import { queue } from '../moments';
import { returning } from '../greet';
import { switching } from './theme.svelte';
import { returnToSheet, type SheetKey } from './sheets';
import type { MenuChoices, MenuItem } from '../../ui/menu';
import type { Archived } from '../api/types';
import { failKey, lastFail } from '../api/errors';

export const TABS = ['afisha', 'forum', 'club', 'profile'] as const;
export type Tab = typeof TABS[number];

export const ui = $state({
  tab: 'afisha' as Tab,
  club: null as number | null,        // the Clubs tab: the club picked in My club, the same on Team (null = the top one)
  tryOn: null as { id: number | Archived; name: string; school?: boolean } | null, // a club's lanyard I'm not in (or an archived one, not the creator), tried on in the settings: shown, never saved
  look: null as { skin: number | 'sower' | Archived | null; frame: string | null } | null, // my lanyard being edited in the settings (Me): shown, saved by the check
  busy: '',                // the capsule says this while a tap's work runs ("Making the link…"; no sign otherwise)
  gone: {} as Partial<Record<Tab, boolean>>, // a tab screen's large title has scrolled under the capsule (ui/title.ts)
  aim: null as Tab | null, // a finger rests on this tab in the bar (ui/Nav): its page is drawn ahead, unseen (AppTabs' .drawing)
  pills: false,            // the top corners are ours: the side pills flank the capsule (ui/StandaloneBar; set in main.ts)
  full: false,             // Telegram on a computer, its window in full screen (main.ts): the bar keeps clear of Telegram's buttons
  gate: false,             // the new policy's gate is up (App, ConsentGate): the app waits behind it
  up: false,               // the first screen is shown: the opening screen has let go of it (App); the Afisha's cards hold from here
  acted: false,            // this launch did something useful (lib/play.ts USEFUL): the Google Play banner may come
});
acted.fn = () => (ui.acted = true);
onShareBusy((on) => (ui.busy = on ? t('invite.making') : '')); // every share card: the tap is answered while the server makes it

export function goTab(tab: Tab): void {
  if (ui.tab === tab) return;
  ui.tab = tab;
  haptic.select();
}

// ---- overlays ----
/** `title`: what the capsule says while this overlay is on top; '' = the one below speaks. `theme`: the
 *  capsule's then, when the overlay has one of its own (the map's switch; the dark QR and ticket). `icon`: a small mark
 *  before the title for a full-screen mode (the QR, the map, the scanner, settings). `byUser`: the close came
 *  from a hand (Back, Escape, the scrim, a pull), not from the code after a save, so a sheet with typed text asks first. */
/** feed: the Feed in a row, under it the nav and capsule take its dark tinted glass (chrome.ts) */
/** quiet: it has a large title of its own still in view (a Pane): the capsule shows the live status or nothing, and not
 *  the overlay below.
 *  bare: the whole screen is the overlay's (the map): our capsule steps aside while it is the top; Telegram's buttons stay. */
export interface Overlay { id: number; component: Component<any>; props: Record<string, unknown>; closing: boolean; key?: SheetKey | null; byUser?: boolean; title?: string; theme?: 'light' | 'dark'; icon?: Component<any>; feed?: boolean; quiet?: boolean; bare?: boolean;
  /** This dialog draws the shared Back pill within its own focus boundary. */
  ownBack?: boolean;
  /** a tinted page (the event editor): its colour, which the sheets opened over it take (Sheet), and the capsule */
  tint?: string | null;
  /** the screen's one action in the web app's top-right pill (ui/StandaloneBar), as the capsule shows its name; null:
   *  it has none (the app menu shows); unset: the one below decides. On a phone inside Telegram that corner is Telegram's, so
   *  the screen keeps its own button there (`ui.pills`: the pill has it). Context actions use menuAction from ui/menu. */
  action?: TopAction | null;
  /** what the anonymous counters call it (lib/stats.ts); a generic error toast is counted against the top one that has it */
  stat?: Screen;
  /** a tall or full sheet at rest: the sheets under it are hidden behind it (ui/Sheet) */
  covers?: boolean;
  /** a sheet that stops under the top bars (not full): they keep the look of the screen under it, unless it has a theme
   *  of its own (a ticket's dark) */
  card?: boolean;
  /** A sheet temporarily taking the place of this earlier sheet, with its search and scroll kept alive. */
  replaces?: number;
  /** its surface covers the top bars, which take its look (the capsule, the pills): set by its door as it crosses them
   *  (lib/state/sheets cross), and kept so through the start of its closing until the door crosses back; unset (no door):
   *  while it is not closing */
  front?: boolean;
  /** Back on it, by a hand: true when it took a step inside itself (GPA Quest's own screens) and stays */
  back?: () => boolean }
/** run gets the pill's tap, so a menu opens at the pill (ui/menu). tiles: a menu of named icons (ui/menu's tiles look),
 *  which the pill opens as its own shelf, the app menu's (ui/StandaloneBar), instead of running run */
interface TopAction { icon?: Component<any>; label: string; disabled?: boolean; haspopup?: 'menu'; run: (e: MouseEvent) => void;
  choices?: MenuChoices & { items: MenuItem[] };
  tiles?: { label: string; icon?: Component<any>; checked?: boolean; disabled?: boolean; onselect: (anchor: Element) => void }[] }
export const overlays: Overlay[] = $state([]);
/** the top-right pill's action: the top overlay that speaks (a titled one, or one that set action) decides, so a
 *  menu or a quiet helper over a screen leaves that screen's action in place */
/** the top bars are this overlay's (Overlay.front) */
export const inFront = (o: Overlay): boolean => o.front ?? !o.closing;
export const topAction = (): TopAction | null => [...overlays].reverse().find((o) => inFront(o) && (o.title || o.quiet || o.action !== undefined))?.action ?? null;
let seq = 0;

/** Same component and entity id return to the live view. A key can distinguish modes or identify a contextual view.
 *  `at`: when it was asked for (a chunk loaded first: the tap's time, openers.ts lazy), for its time to the screen. */
export function open<P extends Record<string, unknown>>(component: Component<P>, props: Omit<P, 'overlay'>, stat?: Screen, key?: SheetKey | null, at = performance.now()): number {
  const target = (props as Record<string, unknown>).id;
  if (key === undefined && (typeof target === 'string' || typeof target === 'number')) key = target;
  if (key != null) {
    const existing = returnToSheet(overlays, component, key, close);
    if (existing != null) return existing;
  }
  const id = ++seq;
  if (stat) { count(stat); timed(stat, at); }
  overlays.push({ id, component: component as Component<any>, props, closing: false, stat, key });
  return id;
}

/** Back with no overlay up: something on the tab itself to undo first (my badge turned to its QR side, Hero); its owner
 *  sets and clears it. Telegram's Back stays the only Back (AGENTS.md: One Back). */
export const backTo = $state<{ fn: (() => void) | null }>({ fn: null });
/** KRI's "My tickets": Afisha drops its search and brings my ticket into view; List.svelte sets it while built. */
export const toTickets: { fn: (() => void) | null } = { fn: null };

/** Back by a hand (Telegram's, our pill, the phone's, Escape): the top overlay may step back inside itself first.
 *  `slid`: the phone's swipe has already shown the screen under, so it leaves. */
export function back(slid = false): void {
  const o = [...overlays].reverse().find((x) => !x.closing);
  if (slid || !o?.back?.()) close();
}

/** Ask the overlay to leave: it plays its exit animation, then calls removeOverlay(). No id: the top one, by a hand. */
export function close(id?: number, byUser = id == null): void {
  const o = id == null ? [...overlays].reverse().find((x) => !x.closing) : overlays.find((x) => x.id === id);
  if (o) { o.byUser = byUser; o.closing = true; refreshStatusColor(); sweep(o.id); }
}
// An exit ends by its animation's onfinish, and a webview hidden meanwhile (the tap also left the app) can lose it: the
// faded-out layer then stayed over the page and took every swipe. Two looks a second apart: a timer held while hidden
// comes due on the return, with the animation still to end
function sweep(id: number, last = false): void {
  setTimeout(() => {
    if (!overlays.some((o) => o.id === id && o.closing)) return;
    if (!last) return sweep(id, true);
    count('lock.overlay');
    removeOverlay(id);
  }, 1000);
}

/** Out of a club I just left: its whole stack goes (Studio under Team would fall back to my next club) and the Clubs
 *  tab's list shows, no club picked. */
export function toClubs(): void {
  for (const o of overlays) close(o.id, false);
  ui.club = null; ui.tab = 'club';
}

const tops: { clear: boolean }[] = []; // the views up now, the top one last (hideChrome)
/** While any sheet or full-screen overlay is up the nav hides (html[data-navoff]); the capsule stays above it, says the
 *  top overlay's title and takes no taps (it never disappears; html[data-sheet]). `under`: the overlay lies over the tab
 *  bar and leaves it where it is (the Forum's writing window: the keyboard covers the bar, and the bar is there when the
 *  keyboard goes: nothing to slide away and pop back). Returns the undo; `undo(true)` gives the tab bar alone back (an
 *  overlay that starts to leave: the bar returns in that frame, under it, not after it), the capsule at the whole undo.
 *  `clear`: a view with a ground of its own, nothing dimmed under the top bars: while it is the top one they stay clear
 *  glass (html[data-clear], base.css .top-glass). */
export function hideChrome(under = false, clear = false): (bar?: boolean) => void {
  refreshStatusColor();
  const d = document.documentElement.dataset;
  const bump = (k: 'sheet' | 'under' | 'navoff', by: number) => { const n = Number(d[k] || 0) + by; if (n > 0) d[k] = String(n); else delete d[k]; };
  let bar = !under, on = true; // this one holds the tab bar away; this one is up
  const me = { clear }, tone = () => { if (tops.at(-1)?.clear) d.clear = ''; else delete d.clear; };
  tops.push(me); tone();
  bump('sheet', 1); bump(under ? 'under' : 'navoff', 1);
  return (barOnly = false) => {
    if (bar) { bar = false; bump('navoff', -1); }
    if (barOnly === true || !on) return; // (=== true: an undo handed over as a callback gets an event or a value)
    on = false; tops.splice(tops.indexOf(me), 1); tone(); bump('sheet', -1); if (under) bump('under', -1);
  };
}

/** A leaving overlay's scrim, the tab bar in sight again under it: a tap there is the bar's. Passed on by hand: with
 *  pointer-events none on the scrim a swipe latches to the document on iPhone (WebKit bug 222654). The tabs get the finger
 *  itself as it comes down (ui/Nav captures it), so one let go after the scrim has gone still counts; a round button, the
 *  click. Only where the bar is the very next thing under the scrim: not through another overlay that lies on it. */
export function barThrough(scrim: HTMLElement): void {
  const at = (e: MouseEvent, what: string) => {
    const all = document.elementsFromPoint(e.clientX, e.clientY);
    return all[all.indexOf(scrim) + 1]?.closest<HTMLElement>(what);
  };
  scrim.addEventListener('pointerdown', (e) => at(e, '.dock .nav')?.dispatchEvent(new PointerEvent('pointerdown', e)));
  scrim.addEventListener('click', (e) => at(e, '.dock > button')?.click());
}

/** sheets whose chunk is still on its way (openers.ts lazy). A moment waits for them as for an open sheet: its own
 *  lazy() made the one still loading (a deep link's: the game room from a scanned QR) never open */
export const coming = { n: 0 };
/** A moment nobody tapped for (the computer sheet, a roster sheet, an award): it opens only once nothing is open and
 *  the policy's gate is down, 600 ms after the last one (lib/moments.ts). A tap or a deep link opens at once. */
/** One a launch, and none on this phone's first (lib/moments.ts: the budget; lib/greet.ts: `returning`, set by App as it starts). */
export const moment = queue(() => ui.gate || coming.n > 0 || overlays.some((o) => !o.closing), 600, 800, () => (returning() ? 1 : 0), () => seq);

/** The screen in front, as the counters name it: the top overlay that has a name, else the tab. */
export const here = (): Screen => untrack(() => [...overlays].reverse().find((o) => !o.closing && o.stat)?.stat ?? (`tab.${ui.tab}` as const));

export function removeOverlay(id: number): void {
  const i = overlays.findIndex((x) => x.id === id);
  if (i >= 0) overlays.splice(i, 1);
}

// ---- toasts: live phrases with a 3D emoji ----
// toggle: a small switch at the end that flips to this (power saving's toast: a name and its switch, no sentence)
// low: at the bottom even over a sheet (a list's own search and tabs stay in sight: the Mark screen's People)
export const toast = $state<{ text: string; emoji: string; id: number; undo?: (() => void) | null; toggle?: boolean | null; low?: boolean }>({ text: '', emoji: 'party_popper_3d', id: 0 });
let toastTimer: ReturnType<typeof setTimeout> | undefined;
export function say(text: string, emoji = 'sparkles_3d', undo?: () => void, toggle?: boolean, low?: boolean): void {
  // a toast born mid-switch came solid and cleared up after: it waits for the switch to end
  const vt = switching();
  if (vt) { vt.then(() => say(text, emoji, undo, toggle, low)); return; }
  untrack(() => {
    if (text !== t('common.error')) return;
    count(`err.${here()}`);
    // the bare "Something went wrong" says why when a call failed just now (offline, server down, session over...)
    const key = Date.now() - lastFail.at < 3000 ? failKey(lastFail.kind) : null;
    if (key) text = t(key);
  });
  toast.text = text; toast.emoji = emoji; toast.undo = undo ?? null; toast.toggle = toggle ?? null; toast.low = low; toast.id++;
  hideToast(Math.max(undo ? 5000 : 2600, text.length * 60)); // an Undo stays long enough to reach, a long note to be read
}
let held = false; // a new phrase under the finger waits for the finger too
const hideToast = (ms: number) => { clearTimeout(toastTimer); if (!held) toastTimer = setTimeout(() => (toast.text = ''), ms); };
/** a finger on the toast holds it; let go, it stays a moment more to be read (ui/Toast.svelte) */
export function holdToast(hold: boolean): void {
  held = hold;
  if (hold) clearTimeout(toastTimer);
  else if (toast.text) hideToast(toast.undo ? 3000 : 1600);
}
