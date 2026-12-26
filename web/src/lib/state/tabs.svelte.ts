// The shell's tabs: which are built and drawn, their pages' chunks, the ones left as they fade. App calls
// tabShell once as it starts and reads the result in its markup.
import { untrack, type Component } from 'svelte';
import { atRest, lean } from '../lean';
import { warmMap } from '../map';
import { count, timed } from '../stats';
import { areaOn, session } from './session.svelte';
import { TABS, ui, type Tab } from './ui.svelte';
import { motion } from '../../ui/motion';

/** Runs fn in an idle moment (a timer where the engine has none). */
export const idle = (fn: () => void) => { if ('requestIdleCallback' in window) requestIdleCallback(fn, { timeout: 4000 }); else setTimeout(fn, 500); };

// tabs in chunks of their own, out of the start's bundle (the Afisha opens first): Profile, with the lanyards' art (Hero,
// LanyardBand, ClubScene), was a fifth of the start's code and 41 kB of its CSS; Clubs, the catalogue, ~13 kB gzip more.
// their chunks are warmed once the first tab is drawn
// ?clubs=b in the address activates version B for this session (remembered in sessionStorage)
const CLUBS_B_KEY = 'kbtu.clubs-b';
function clubsB(): boolean {
  try {
    const u = new URLSearchParams(location.search);
    if (u.has('clubs')) { const v = u.get('clubs'); if (v === 'b') sessionStorage.setItem(CLUBS_B_KEY, '1'); else sessionStorage.removeItem(CLUBS_B_KEY); }
    return sessionStorage.getItem(CLUBS_B_KEY) === '1';
  } catch { return false; }
}
const tabPages: Partial<Record<Tab, () => Promise<{ default: Component }>>> = {
  forum: () => import('../../screens/forum/Feed.svelte'), // the forum: posts to the public channel, its own tab (Nov 1)
  club: clubsB() ? () => import('../../versions/clubs-b/ClubsB.svelte') : () => import('../../screens/afisha/Clubs.svelte'),
  profile: () => import('../../screens/profile/Me.svelte'),
};

// tabs: the bar's tabs (the forum only where the server opened it)
export function tabShell(tabs: () => Tab[]) {
  const pages = $state<Partial<Record<Tab, Component>>>({});
  const pageLoads: Partial<Record<Tab, Promise<void>>> = {};
  const pageReady = (k: Tab) => !tabPages[k] || !!pages[k];
  function loadPage(k: Tab): Promise<void> {
    const load = tabPages[k];
    if (!load || pages[k]) return Promise.resolve();
    return (pageLoads[k] ??= load().then((m) => { pages[k] = m.default; }, (e) => { delete pageLoads[k]; throw e; }));
  }
  // a screen builds on its first showing and stays alive (scroll kept); a tab never shown builds nothing (the hidden tabs
  // were ~1400 of 1900 nodes and 40 % of the blocking time at start)
  const built = $state<Record<string, boolean>>({});
  // (the Clubs tab waits for who I am: the copy or the server, a frame; else a member's hidden catalogue built too)
  $effect(() => { if (ui.tab === 'club' && !session.ready) return; if (!built[ui.tab]) built[ui.tab] = true; });
  // a built tab's chunk (offline: tried again on the next switch of tab)
  $effect(() => { void ui.tab; for (const k of TABS) if (built[k] && !pageReady(k)) loadPage(k).catch(() => {}); });
  // ...and once the start has settled, the rest are built one per idle moment, so the first tap on a tab only shows it
  // (a cold mount was the one long task left on a switch: ~1 s at 4x CPU). Away they cost nothing more: the hidden tab
  // is skipped by the engine (App's .tab); their effects wait for ui.tab (loads, the badge's drop, the forum's seen line).
  // A tab built while away was never laid out or drawn: its first showing did all of it inside the tap (Profile: ~150 ms
  // at 4x CPU). So each one, once built, is drawn once in a later idle moment, unseen (.drawing), then skipped again with
  // its layout kept; the tap only shows it.
  let drawing = $state<string | null>(null);
  // a tab left stays drawn while it fades out (.tab.out), then is skipped again; the new one fades in once it is gone.
  // Every tab left fades from where it is, so a tap on another tab mid-switch cuts nothing: the one still leaving
  // goes on leaving, the one that hadn't shown yet stays unseen, the newest comes after them. Marked before the DOM
  // changes (pre), so a tab never goes hidden in between; unmarked once the fade's time is over (one timer for them
  // all: a tab that was at nothing fades nothing and would send no end). Nothing fades under reduced motion
  const out = $state<Partial<Record<Tab, boolean>>>({});
  let lastTab = ui.tab, gone: ReturnType<typeof setTimeout> | undefined;
  $effect.pre(() => {
    const k = ui.tab;
    if (k === lastTab) return;
    const left = lastTab;
    lastTab = k;
    untrack(() => {
      out[k] = false;
      if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;
      out[left] = true;
      clearTimeout(gone);
      // a few frames past the fade: never hidden mid-way. Counted from the end of this tap's own work (the first
      // timer): on a slow phone a tab drawn inside the tap took longer than the fade, and the one leaving was cut
      const ms = motion().fast + 50;
      gone = setTimeout(() => { gone = setTimeout(() => { for (const t of TABS) out[t] = false; }, ms); }, 0);
    });
  });
  // On a lean phone (lib/lean.ts) each step also waits for the finger to rest, and the map for its button's menu
  // (ui/places.ts): MapLibre, its workers and tiles are the heaviest thing here, and most launches never open it.
  const step = (fn: () => void) => { if (lean()) atRest(() => idle(fn)); else idle(fn); };
  function prebuild() {
    const k = tabs().find((x) => !built[x] && (x !== 'club' || session.ready));
    if (session.banned) return;
    // the tabs are built: now the map, with MapLibre, its workers and the first floor (owner, Nov 15: the first tap on
    // the map opens it at once, no blank frame)
    if (!k) { if (areaOn('map') && !lean()) idle(warmMap); return; }
    built[k] = true;
    const draw = () => step(() => {
      if (ui.tab === k) { step(prebuild); return; }
      drawing = k;
      requestAnimationFrame(() => setTimeout(() => { drawing = null; step(prebuild); }));
    });
    // a tab in its own chunk is drawn unseen once the chunk is in (else the first tap would lay it out)
    if (pageReady(k)) draw(); else loadPage(k).then(draw, draw);
  }
  // a tab switched to: its time to the screen (the first one is the app's open time, in App)
  let firstTab = true;
  $effect(() => {
    const k = ui.tab, at = performance.now();
    count(`tab.${k}`);
    if (firstTab) { firstTab = false; return; }
    untrack(() => loadPage(k)).then(() => timed(`tab.${k}`, at), () => {});
  });
  return {
    pages, built, pageReady, loadPage, prebuild,
    out,
    get drawing() { return drawing; },
  };
}
