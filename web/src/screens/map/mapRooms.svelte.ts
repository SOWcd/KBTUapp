// CampusMap's timetable state. The caller owns the minute timer for this map visit.
import { mapRooms as readRooms } from '../../lib/api/campusRead';
import { ApiErr } from '../../lib/api/errors';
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
  let missing = $state(false), failed = false, stopped = false, pending: Promise<void> | null = null;
  const hint = () => say(t(shut(clock) ? 'map.shut' : 'map.freeHint'), 'sparkles_3d');
  function load() {
    return pending ??= readRooms().then((r) => {
      if (stopped) return;
      week = r.rooms; failed = false; missing = false;
      if (freeOn) hint();
    }, (e) => {
      if (stopped) return;
      failed = true; missing = e instanceof ApiErr && e.status === 404;
      if (freeOn) say(t(missing ? 'map.noTimetable' : 'common.offline'), 'pleading_face_3d');
    }).finally(() => { pending = null; });
  }
  const online = () => { if (failed && !stopped) void load(); };
  window.addEventListener('online', online);
  if (freeNow) say(t('map.roomsLoading'), 'thinking_face_3d');
  void load();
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
  function toggle() {
    clock = nowTs();
    if (!week) { freeOn = true; say(t('map.roomsLoading'), 'thinking_face_3d'); void load(); return; }
    freeOn = !freeOn;
    if (freeOn) { count('do.rooms'); hint(); }
  }
  return {
    toggle, tick: () => (clock = nowTs()),
    stop: () => { stopped = true; window.removeEventListener('online', online); },
    get unavailable() { return missing; },
    get enabled() { return freeOn; },
    get here() { return here; },
    get line() { return line; },
  };
}
