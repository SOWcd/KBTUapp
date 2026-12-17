import type { Component } from 'svelte';
import MapIcon from '@lucide/svelte/icons/map';
import Search from '@lucide/svelte/icons/search';
import Play from '@lucide/svelte/icons/play';
import Images from '@lucide/svelte/icons/images';
import Newspaper from '@lucide/svelte/icons/newspaper';
import { t } from '../lib/i18n/index.svelte';
import { areaOn } from '../lib/state/session.svelte';
import { data } from '../lib/state/data.svelte';
import { sheets, openMapFrom, irisFrom } from '../lib/state/sheets';
import { finder } from '../lib/state/ui.svelte';
import { menu, type MenuItem } from './menu';

export type Place = Pick<MenuItem, 'label' | 'onselect' | 'instant'> & { icon: Component<any> };

/** The app's places, each opening out of the button `b` (the iris): the web bar's menu, for where that bar isn't. */
export function places(b: HTMLElement, withSearch = true): Place[] {
  const at = { currentTarget: b } as unknown as MouseEvent;
  const iris = (open: () => void) => () => { irisFrom(at); open(); };
  return [
    ...(withSearch ? [{ label: t('web.search'), icon: Search, onselect: finder.open ?? sheets.search }] : []), // in place, never another tab
    ...(areaOn('map') ? [{ label: t('map.open'), icon: MapIcon, instant: true, onselect: () => openMapFrom(b) }] : []),
    ...(data.events.some((x) => x.status !== 'cancelled') ? [{ label: t('page.feed'), icon: Play, onselect: iris(sheets.feed) }] : []),
    { label: t('gallery.title'), icon: Images, onselect: iris(sheets.gallery) },
    { label: t('page.news'), icon: Newspaper, onselect: iris(sheets.news) },
  ];
}

/** KRI held (ui/Nav): the places in one menu. Its own chunk, out of the start (the start chunk's budget,
 *  lib/startChunk.test.ts); Nav fetches it on the press. */
export function openPlaces(b: HTMLElement, withSearch = true): void {
  menu(b, places(b, withSearch), 'end');
}
