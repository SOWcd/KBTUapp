import type { Component } from 'svelte';
import { open } from '../lib/state/ui.svelte';

// Its own chunk, out of the start: App warms it in the first idle moment, so a tap on ⋯ still opens it in that frame.
let Menu: Component<any> | undefined, coming = false;
const load = () => import('./Menu.svelte').then((m) => (Menu = m.default));
export const warmMenu = (): void => void load().catch(() => {});

export type MenuItem = {
  label: string;
  /** a lucide icon at the item's end */
  icon?: Component<any>;
  /** a pick: true on the current choice (it gets the check), false on the others; leave it out for an action */
  checked?: boolean;
  /** red, and last after a line, whatever the order given; confirm it with the app's Ask in onselect */
  destructive?: boolean;
  disabled?: boolean;
  /** a line above it: the next group of choices (a look, then which map) */
  line?: boolean;
  /** the menu goes at once, with no exit, before onselect runs: a pick that starts a view transition (theme, language)
   *  would be caught in its snapshot */
  instant?: boolean;
  onselect: () => void;
};

/** An iOS pull-down at `anchor` (a row's value, a ⋯ button), for 2-6 choices and for every ⋯. It is an overlay in the
 *  stack, so a tap outside, Escape and Telegram's Back close it, never the page under it. `align`: which edge of the
 *  menu lines up with the anchor's (by default the side of the screen the anchor is on). `look: 'tiles'`: a few short
 *  named icons, two in a row, as the app's own menu (ui/StandaloneBar's shelf); each item has an icon then, a checked one
 *  is lit. */
export function menu(anchor: Element, items: MenuItem[], align?: 'start' | 'end', look?: 'tiles'): void {
  if (Menu) { open(Menu, { anchor, items, align, look }); return; }
  // tapped before the warm-up landed: a moment later, unless its row has gone meanwhile; one menu for taps in that moment
  if (coming) return;
  coming = true;
  void load().then((M) => { if (anchor.isConnected) open(M, { anchor, items, align, look }); }).catch(() => {}).finally(() => { coming = false; });
}
