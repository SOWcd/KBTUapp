import type { Component } from 'svelte';
import MapIcon from '@lucide/svelte/icons/map';
import Play from '@lucide/svelte/icons/play';
import Newspaper from '@lucide/svelte/icons/newspaper';
import Gamepad2 from '@lucide/svelte/icons/gamepad-2';
import Music from '@lucide/svelte/icons/music';
import { t } from '../lib/i18n/index.svelte';
import { data } from '../lib/state/data.svelte';
import { areaOn, chessPlayer, gameInvites, session } from '../lib/state/session.svelte';
import { irisFrom, openMapFrom, sheets } from '../lib/state/sheets';
import { count } from '../lib/stats';

/** The app's places: the one list, most used first, five at most, behind the web bar's shelf (ui/StandaloneBar), KRI
 *  held, Telegram's four dots (ui/Nav) and the story row's "More" (StoryRow). `go`: out of the button `b`, back into it
 *  (the door, lib/state/sheets irisOpen; the map's own ring where `door` is false). Not here: search (the bar's pill, a
 *  tab's pull-down) and the Gallery (its card on the Afisha, for whom it has photos). */
export const placeList = (): { label: string; icon: Component<any>; count?: number; map?: true; go: (b: HTMLElement, door?: boolean) => void }[] => {
  const iris = (open: () => void) => (b: HTMLElement) => { irisFrom({ currentTarget: b } as unknown as MouseEvent); open(); };
  return [
    ...(areaOn('map') ? [{ label: t('map.open'), icon: MapIcon, map: true as const, go: openMapFrom }] : []),
    // every game, for anyone signed in (a friend's room link); chess only for whom it is open, its waiting challenges the count
    ...(session.me ? [{ label: t('games.title'), icon: Gamepad2, count: gameInvites(), go: iris(() => sheets.games(chessPlayer())) }] : []),
    { label: t('page.news'), icon: Newspaper, go: iris(() => sheets.news()) },
    ...(data.events.some((x) => x.status !== 'cancelled') ? [{ label: t('page.feed'), icon: Play, go: iris(() => sheets.feed()) }] : []),
    { label: t('anthem.title'), icon: Music, go: iris(() => { count('do.anthem'); sheets.anthem(); }) }, // guests too
  ];
};
