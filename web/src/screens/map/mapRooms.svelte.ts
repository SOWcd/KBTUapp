// CampusMap's timetable state. The caller owns the minute timer for this map visit.
import { api } from '../../lib/api';
import { nowTs } from '../../lib/time';
import { count } from '../../lib/stats';
import { t } from '../../lib/i18n/index.svelte';
import { say } from '../../lib/state/ui.svelte';
import type { RoomWeek } from '../../lib/rooms';
import type { Ver } from '../../lib/mapgl';
import { ringsOf } from './planUnits';
import { freeTints, roomLine, shut } from './freeRooms';

type RoomsHost = {
  rooms: Record<string, number[][]>[];
  room: () => string | null;
  cur: () => number;
  ver: () => Ver;
  versions: () => typeof import('./versions') | null;
};

export function mapRooms(host: RoomsHost, freeNow: boolean) {
  // Fetched as the map opens; nothing shows until it arrives, or if there is no timetable (404).
  let week = $state<Record<string, RoomWeek> | null>(null), freeOn = $state(freeNow), clock = $state(nowTs());
  api.mapRooms().then((r) => (week = r.rooms), () => {});
  // Uni-Q uses the numbers on its own plan; the 2023 plan has none.
  const here = $derived.by(() => {
    if (!week || !freeOn || host.ver() === 'old') return [];
    const cur = host.cur();
    if (host.ver() === 'main') {
      const vers = host.versions();
      return vers ? freeTints(vers.uniqRooms[cur] ?? {}, week, clock) : [];
    }
    return freeTints(Object.fromEntries(Object.keys(host.rooms[cur]).map((r) => [r, ringsOf(host.rooms, cur, r)])), week, clock);
  });
  const line = $derived(roomLine(host.room(), week, clock));
  function toggle() { freeOn = !freeOn; clock = nowTs(); if (freeOn) { count('do.rooms'); say(t(shut(clock) ? 'map.shut' : 'map.freeHint'), 'sparkles_3d'); } }
  return {
    toggle, tick: () => (clock = nowTs()),
    get available() { return !!week; },
    get enabled() { return freeOn; },
    get here() { return here; },
    get line() { return line; },
  };
}
