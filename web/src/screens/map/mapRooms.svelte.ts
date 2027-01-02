// CampusMap's timetable state. The caller owns the minute timer for this map visit.
import { api } from '../../lib/api';
import { failKey, kindOf } from '../../lib/api/errors';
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
  let week = $state<Record<string, RoomWeek> | null>(null), freeOn = $state(false), clock = $state(nowTs());
  let wanted: 'open' | 'tap' | null = freeNow ? 'open' : null;
  let pending = false, stopped = false;
  async function load() {
    if (pending) return;
    pending = true;
    try {
      const r = await api.mapRooms();
      if (stopped) return;
      if (!r?.rooms) throw new Error('Missing room timetable');
      week = r.rooms;
      if (wanted === 'tap') toggle();
      else freeOn = wanted === 'open';
    } catch (e) {
      if (wanted && !stopped) say(t(failKey(kindOf(e)) ?? 'common.error'), 'pleading_face_3d');
    } finally { pending = false; wanted = null; }
  }
  void load(); // have the timetable ready before the first tap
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
    if (!week) { wanted = 'tap'; void load(); return; }
    freeOn = !freeOn;
    clock = nowTs();
    if (freeOn) { count('do.rooms'); say(t(shut(clock) ? 'map.shut' : 'map.freeHint'), 'sparkles_3d'); }
  }
  return {
    toggle, tick: () => (clock = nowTs()),
    stop: () => { stopped = true; },
    get enabled() { return freeOn; },
    get here() { return here; },
    get line() { return line; },
  };
}
