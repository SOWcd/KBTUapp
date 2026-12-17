// An event's place as a form (the editor's place page and the co-host's "change the place", screens/club/PlaceFields):
// which kind of place it is, what is wrong with it, what the server gets.
import { campusPlace } from './campusPlace';
import { t } from './i18n/index.svelte';
import { sw } from './i18n/staff';
import { eventPlace, GIS_LINK, isGisLink } from './map';
import { ONLINE_LINK } from './meet';

export const PLACE_OPTIONS = { room: 'ed.placeMain', bldg2: 'ed.placeBuilding2', dorm: 'ed.placeDorm', elsewhere: 'ed.placeElsewhere' } as const;
export type PlaceChoice = keyof typeof PLACE_OPTIONS;
export type PlaceForm = { place: string; placeUrl: string; online: boolean; onlineUrl: string; tba: boolean };

/** the kind the typed place is; a campus spot without a room ("Atrium") is the main building's */
export function placeKindOf(f: PlaceForm): PlaceChoice | undefined {
  const k = eventPlace(f.place, f.placeUrl)?.kind;
  return k === 'campus' ? 'room' : k ?? (f.place.trim() ? 'elsewhere' : undefined);
}
export const placeTextOf = (f: PlaceForm): string => f.place.trim() || (f.placeUrl.trim() ? '2GIS' : '');
export const badGisOf = (f: PlaceForm): boolean => !!f.placeUrl.trim() && (f.placeUrl.trim().length > 500 || !isGisLink(f.placeUrl.trim()));

/** What is wrong with the place, '' when nothing. `choice`: the kind tapped (null: read from the place).
 *  Online: no place; a link, if any, https with a plain host (the server checks it again). */
export function placeError(f: PlaceForm, choice: PlaceChoice | null): string {
  if (f.online) return !f.onlineUrl.trim() || ONLINE_LINK.test(f.onlineUrl.trim()) ? '' : sw('ed.onlineBad');
  if (f.tba) return '';
  const kind = placeKindOf(f), type = choice ?? kind ?? 'room';
  return badGisOf(f) ? sw('ed.placeLinkBad') : placeTextOf(f).length > 80 ? sw('ed.placeTooLong') : !kind ? t('ed.need')
    : type !== kind ? sw(type === 'room' ? 'ed.placeRoomBad' : 'ed.placeElsewhereBad') : '';
}

/** A pasted 2GIS share can include both the address and the URL: the link moves to its own field (a campus room has
 *  none). True: a link was taken out of the place. */
export function splitGis(f: PlaceForm): boolean {
  const m = f.place.match(GIS_LINK);
  if (m) f.place = f.place.replace(m[0], ' ').replace(/\s+/g, ' ').replace(/^[\s,.·-]+|[\s,.·-]+$/g, '').slice(0, 80);
  const campus = !!campusPlace(f.place);
  if (m || campus) f.placeUrl = campus ? '' : (m?.[0] ?? '');
  return !!m && !campus;
}

/** what the server gets: online and "not known yet" have no place */
export const placeBody = (f: PlaceForm) => ({
  place: f.tba || f.online ? '' : placeTextOf(f), placeUrl: f.online || f.tba ? null : f.placeUrl.trim() || null,
  online: f.online, onlineUrl: f.online ? f.onlineUrl.trim() || null : null,
});
