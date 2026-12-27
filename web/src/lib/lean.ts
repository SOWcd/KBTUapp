// A phone that is short of something the app's warm-ups spend: Telegram marks it LOW (it appends the performance class to
// Android's User-Agent), it has 2 GB of memory or less, the person saves data, or the network is 3G or worse. There what
// nobody asked for yet waits (App.svelte, lib/state/tabs.svelte.ts) or isn't fetched at all: the map before its button's
// menu, pictures of pages not opened (lib/state/data.svelte.ts warm). Everywhere else the warm-ups run as they did, so
// every tap opens in its own frame. An iPhone tells none of this and is never lean.
export const LOW = /;\s*LOW\)/.test(navigator.userAgent);

type Hints = { deviceMemory?: number; connection?: { saveData?: boolean; effectiveType?: string } };
/** Asked each time, never kept: the network changes while the app is open. */
export function lean(): boolean {
  const { deviceMemory = 8, connection: net } = navigator as Hints;
  return LOW || deviceMemory <= 2 || !!net?.saveData || /^(slow-2g|2g|3g)$/.test(net?.effectiveType ?? '');
}

const REST = 1500; // ms without a touch or a scroll
let moved = -REST, listening = false;
/** Runs fn once nothing has been touched or scrolled for REST: a warm-up never lands in the middle of a scroll. */
export function atRest(fn: () => void): void {
  if (!listening) {
    listening = true;
    moved = performance.now();
    for (const e of ['pointerdown', 'touchmove', 'scroll']) addEventListener(e, () => { moved = performance.now(); }, { capture: true, passive: true });
  }
  const wait = moved + REST - performance.now();
  if (wait > 0) setTimeout(() => atRest(fn), wait); else fn();
}

/** A warm-up `ms` from now; on a lean phone out of the first seconds, then at rest. */
export function ahead(fn: () => void, ms: number): void {
  if (lean()) setTimeout(() => atRest(fn), ms + 4000); else setTimeout(fn, ms);
}
