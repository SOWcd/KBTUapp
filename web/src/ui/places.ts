import type { Component } from 'svelte';
import MapIcon from '@lucide/svelte/icons/map';
import Search from '@lucide/svelte/icons/search';
import Play from '@lucide/svelte/icons/play';
import Images from '@lucide/svelte/icons/images';
import Newspaper from '@lucide/svelte/icons/newspaper';
import Gamepad2 from '@lucide/svelte/icons/gamepad-2';
import Music from '@lucide/svelte/icons/music';
import ArrowDownToLine from '@lucide/svelte/icons/arrow-down-to-line';
import { t } from '../lib/i18n/index.svelte';
import { areaOn, chessPlayer, gameInvites, session } from '../lib/state/session.svelte';
import { data } from '../lib/state/data.svelte';
import { sheets, openMapFrom, irisFrom } from '../lib/state/sheets';
import { lean } from '../lib/lean';
import { warmMap } from '../lib/map';
import { lazy } from '../lib/state/openers';
import { finder, open } from '../lib/state/ui.svelte';
import { count } from '../lib/stats';
import { onAndroid, tg } from '../lib/tg';
import AssistPanel from './AssistPanel.svelte';
import { menu } from './menu';

export type Place = { label: string; icon: Component<any>; instant?: boolean; count?: number; onselect: () => void };

/** The app's places, each opening out of the button `b` and going back into it (the door, lib/state/sheets irisOpen):
 *  the web bar's menu, for where that bar isn't. */
export function places(b: HTMLElement, withSearch = true): Place[] {
  const at = { currentTarget: b } as unknown as MouseEvent;
  const iris = (open: () => void) => () => { irisFrom(at); open(); };
  // a lean phone hasn't warmed the map yet (lib/lean.ts): now, once the menu's opening is over (it dropped frames beside it);
  // a tap on the map before that loads it at once
  if (areaOn('map') && lean()) setTimeout(warmMap, 450);
  return [
    ...(withSearch ? [{ label: t('web.search'), icon: Search, onselect: finder.open ?? sheets.search }] : []), // in place, never another tab
    ...(areaOn('map') ? [{ label: t('map.open'), icon: MapIcon, onselect: () => openMapFrom(b, true) }] : []),
    ...(data.events.some((x) => x.status !== 'cancelled') ? [{ label: t('page.feed'), icon: Play, onselect: iris(sheets.feed) }] : []),
    { label: t('gallery.title'), icon: Images, onselect: iris(sheets.gallery) },
    { label: t('page.news'), icon: Newspaper, onselect: iris(sheets.news) },
    // every game, for anyone signed in (a friend's room link); chess only for whom it is open, its waiting challenges the count
    ...(session.me ? [{ label: t('games.title'), icon: Gamepad2, count: gameInvites(), onselect: iris(() => sheets.games(chessPlayer())) }] : []),
    { label: t('anthem.title'), icon: Music, onselect: iris(() => { count('do.anthem'); sheets.anthem(); }) }, // guests too
  ];
}

/** KRI held (ui/Nav): the places in one menu. Its own chunk, out of the start (the start chunk's budget,
 *  lib/startChunk.test.ts); Nav fetches it on the press. */
export function openPlaces(b: HTMLElement, withSearch = true): void {
  menu(b, places(b, withSearch), 'end');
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
