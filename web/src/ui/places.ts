import type { Component } from 'svelte';
import ArrowDownToLine from '@lucide/svelte/icons/arrow-down-to-line';
import { t } from '../lib/i18n/index.svelte';
import { areaOn } from '../lib/state/session.svelte';
import { lean } from '../lib/lean';
import { warmMap } from '../lib/map';
import { lazy } from '../lib/state/openers';
import { open } from '../lib/state/ui.svelte';
import { onAndroid, tg } from '../lib/tg';
import AssistPanel from './AssistPanel.svelte';
import { menu } from './menu';
import { placeList } from './placeList';

export type Place = { label: string; icon: Component<any>; instant?: boolean; count?: number; onselect: () => void };

/** The list as a menu's items, out of the button `b`. */
function places(b: HTMLElement): Place[] {
  // a lean phone hasn't warmed the map yet (lib/lean.ts): now, once the menu's opening is over (it dropped frames beside it);
  // a tap on the map before that loads it at once
  if (areaOn('map') && lean()) setTimeout(warmMap, 450);
  return placeList().map((p) => ({ ...p, onselect: () => p.go(b, true) }));
}

/** KRI held (ui/Nav), the story row's "More": the places in one menu. Its own chunk, out of the start (the start chunk's budget,
 *  lib/startChunk.test.ts); fetched on the press. */
export function openPlaces(b: HTMLElement): void {
  menu(b, places(b), 'end');
}

// Three looks of the app's menu for the owner to pick from (?assist=a the tile grid, b the pull-down, c the install
// card first; in Telegram the start link: startapp=assista). shortcut: a link switch; once he picks, the other two go.
const asked = new URLSearchParams(location.search).get('assist') ?? /^assist([abc])$/.exec(tg.startParam)?.[1];
let look = asked ?? 'c';
try { if (asked) localStorage.setItem('kb-assist-look', asked); else look = localStorage.getItem('kb-assist-look') ?? look; } catch { /* blocked: this launch only */ }

/** Telegram on a phone, where Telegram's own controls hold the top corners: the app's menu out of the four dots
 *  beside the tabs (ui/Nav), with the way to the full app on the home screen. */
export function openApp(b: HTMLElement): void {
  // Android: the Google Play app (PlaySheet); an iPhone: the home-screen app's steps
  const install = () => void (onAndroid ? lazy(() => import('../screens/sheets/PlaySheet.svelte'), {}) : lazy(() => import('../screens/sheets/InstallSheet.svelte'), { asked: true }));
  if (look === 'b') menu(b, [...places(b), { label: t('assist.app'), icon: ArrowDownToLine, line: true, onselect: install }]);
  else open(AssistPanel, { anchor: b, items: places(b), install, grid: look === 'a' });
}
