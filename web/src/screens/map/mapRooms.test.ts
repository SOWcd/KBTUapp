import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { ApiErr } from '../../lib/api/errors';

const h = vi.hoisted(() => ({ read: vi.fn(), say: vi.fn() }));
vi.mock('../../lib/api/campusRead', () => ({ mapRooms: h.read }));
vi.mock('../../lib/i18n/index.svelte', () => ({ t: (key: string) => key }));
vi.mock('../../lib/state/ui.svelte', () => ({ say: h.say }));
vi.mock('../../lib/stats', () => ({ count: vi.fn() }));
vi.mock('../../lib/time', () => ({ nowTs: () => 1 }));
vi.mock('./freeRooms', () => ({ shut: () => false, roomLine: () => '', freeTints: () => [] }));
vi.mock('./planUnits', () => ({ ringsOf: () => [] }));
import { mapRooms } from './mapRooms.svelte';

const visits: ReturnType<typeof mapRooms>[] = [];
const open = (freeNow = true) => {
  const rooms = mapRooms({ rooms: [{}], room: () => null, cur: () => 0, ver: () => 'kbtu', versions: () => null }, freeNow);
  visits.push(rooms); return rooms;
};
beforeEach(() => { vi.useFakeTimers(); vi.clearAllMocks(); vi.stubGlobal('window', new EventTarget()); });
afterEach(() => { visits.splice(0).forEach((r) => r.stop()); vi.useRealTimers(); vi.unstubAllGlobals(); });

it('a free-rooms opening shows progress, then an error, and one tap retries without turning the request off', async () => {
  h.read.mockRejectedValueOnce(new Error('offline')).mockResolvedValue({ rooms: { '305': { '1': [9] } } });
  const rooms = open(); expect(h.say).toHaveBeenCalledWith('map.roomsLoading', 'thinking_face_3d');
  await vi.advanceTimersByTimeAsync(0);
  expect(h.say).toHaveBeenCalledWith('common.offline', 'pleading_face_3d'); expect(rooms.unavailable).toBe(false);
  rooms.toggle(); await vi.advanceTimersByTimeAsync(0);
  expect(h.read).toHaveBeenCalledTimes(2); expect(rooms.enabled).toBe(true);
  expect(h.say).toHaveBeenCalledWith('map.freeHint', 'sparkles_3d');
  rooms.toggle(); expect(rooms.enabled).toBe(false);
});

it('reconnect retries a failed load and stops listening when the map closes', async () => {
  h.read.mockRejectedValue(new Error('offline')); const rooms = open(false); await vi.advanceTimersByTimeAsync(0);
  expect(h.say).not.toHaveBeenCalled();
  window.dispatchEvent(new Event('online')); await vi.advanceTimersByTimeAsync(0); expect(h.read).toHaveBeenCalledTimes(2);
  rooms.stop(); window.dispatchEvent(new Event('online')); expect(h.read).toHaveBeenCalledTimes(2);
});

it('taps and reconnect share a pending request; a late result after closing is silent', async () => {
  let resolve!: (r: unknown) => void;
  h.read.mockReturnValue(new Promise((r) => { resolve = r; })); const rooms = open();
  rooms.toggle(); rooms.toggle(); window.dispatchEvent(new Event('online'));
  expect(h.read).toHaveBeenCalledOnce();
  rooms.stop(); h.say.mockClear(); resolve({ rooms: {} }); await vi.advanceTimersByTimeAsync(0);
  expect(h.say).not.toHaveBeenCalled();
});

it('404 is an unavailable timetable, not an offline success, and reconnect can discover its return', async () => {
  h.read.mockRejectedValueOnce(new ApiErr('not_found', undefined, {}, 404)).mockResolvedValue({ rooms: {} });
  const rooms = open(); await vi.advanceTimersByTimeAsync(0);
  expect(rooms.unavailable).toBe(true); expect(h.say).toHaveBeenCalledWith('map.noTimetable', 'pleading_face_3d');
  window.dispatchEvent(new Event('online')); await vi.advanceTimersByTimeAsync(0);
  expect(rooms.unavailable).toBe(false);
});
