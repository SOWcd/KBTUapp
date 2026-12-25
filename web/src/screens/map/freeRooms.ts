// "Free now" on the campus map (CampusMap.svelte), by the timetable (lib/rooms): which rooms of a floor get a tint
// where their number is printed, and the line a room's card says about it.
import { roomNow, type RoomWeek } from '../../lib/rooms';
import { parts } from '../../lib/time';
import officeRooms from '../../assets/map/office-rooms.json'; // KRI reads it too (logic/assistant_campus.py OFFICES)
import { t } from '../../lib/i18n/index.svelte';

// Office-hour rooms and rooms 310-318 stay on the map but must not be advertised as free.
const noFreeHighlight = new Set<string>(officeRooms);

/** the building is shut: "free until the evening" at 23:00 or on a Sunday is untrue */
export const shut = (clock: number) => { const { h, wd } = parts(clock); return h >= 22 || h < 7 || wd === 0; };

/** the tints of a floor's rooms (room → where its number is printed): free or busy now; an office is never "free" */
export function freeTints(rooms: Record<string, number[][]> | undefined, week: Record<string, RoomWeek>, clock: number) {
  if (shut(clock)) return [];
  return Object.entries(rooms ?? {}).flatMap(([r, ps]) => {
    if (!week[r]) return [];
    const free = roomNow(week[r], clock).free;
    return free && noFreeHighlight.has(r) ? [] : ps.map(([u, v]) => ({ r, u, v, free }));
  });
}

/** what a room's card says: free until when, or busy until when, by the timetable; '' when it can't say */
export function roomLine(room: string | null, week: Record<string, RoomWeek> | null, clock: number): string {
  const w = room && week?.[room];
  if (!w || shut(clock)) return '';
  const n = roomNow(w, clock), time = `${String(n.until).padStart(2, '0')}:00`;
  if (n.free && noFreeHighlight.has(room as string)) return ''; // an office: its card doesn't say "free" either
  return (n.free ? (n.until == null ? t('map.freeEvening') : t('map.freeUntil', { time })) : t('map.busyUntil', { time })) + ' \u00b7 ' + t('map.byTimetable');
}
