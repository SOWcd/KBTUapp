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
import { menu } from './menu';

/** KRI held (ui/Nav): the app's places in one menu, each opening out of the button (the iris). Its own chunk, out of the
 *  start (the start chunk's budget, lib/startChunk.test.ts); Nav fetches it on the press. */
export function openPlaces(b: HTMLElement, withSearch = true): void {
  const at = { currentTarget: b } as unknown as MouseEvent;
  const iris = (open: () => void) => () => { irisFrom(at); open(); };
  menu(b, [
    ...(withSearch ? [{ label: t('web.search'), icon: Search, onselect: finder.open ?? sheets.search }] : []), // in place, never another tab
    ...(areaOn('map') ? [{ label: t('map.open'), icon: MapIcon, onselect: () => openMapFrom(at) }] : []),
    ...(data.events.some((x) => x.status !== 'cancelled') ? [{ label: t('page.feed'), icon: Play, onselect: iris(sheets.feed) }] : []),
    { label: t('gallery.title'), icon: Images, onselect: iris(sheets.gallery) },
    { label: t('page.news'), icon: Newspaper, onselect: iris(sheets.news) },
  ], 'end');
}
