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

/** The app's places, each opening out of its trigger. The standalone bar has a separate Search pill and keeps Feed
 *  visible when there are no events. */
export function places(b: HTMLElement, withSearch = true): MenuItem[] {
  const at = { currentTarget: b } as unknown as MouseEvent;
  const iris = (open: () => void) => () => { irisFrom(at); open(); };
  const hasFeed = data.events.some((x) => x.status !== 'cancelled');
  return [
    ...(withSearch ? [{ label: t('web.search'), icon: Search, instant: true, onselect: finder.open ?? sheets.search }] : []),
    ...(areaOn('map') ? [{ label: t('map.open'), icon: MapIcon, instant: true, onselect: () => openMapFrom(b) }] : []),
    ...(hasFeed || !withSearch ? [{ label: t('page.feed'), icon: Play, disabled: !hasFeed, instant: true, onselect: iris(sheets.feed) }] : []),
    { label: t('gallery.title'), icon: Images, instant: true, onselect: iris(sheets.gallery) },
    { label: t('page.news'), icon: Newspaper, instant: true, onselect: iris(sheets.news) },
  ];
}

/** KRI held (ui/Nav): the places in one menu. Its own chunk, out of the start (the start chunk's budget,
 *  lib/startChunk.test.ts); Nav fetches it on the press. */
export function openPlaces(b: HTMLElement): void {
  menu(b, places(b), 'end');
}
