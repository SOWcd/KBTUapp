import { expect, it, vi } from 'vitest';
import { ApiErr } from '../../lib/api/errors';

const { request, say } = vi.hoisted(() => ({ request: vi.fn(), say: vi.fn() }));
vi.mock('../../lib/api', () => ({ api: { mapRooms: request } }));
vi.mock('../../lib/i18n/index.svelte', () => ({ t: (key: string) => key }));
vi.mock('../../lib/stats', () => ({ count: vi.fn() }));
vi.mock('../../lib/state/ui.svelte', () => ({ say }));
import { mapRooms } from './mapRooms.svelte';

it('keeps Free rooms off on failure and shares the next timetable request', async () => {
  request.mockRejectedValueOnce(new ApiErr('unavailable', 'network')).mockResolvedValueOnce({ rooms: {} });
  const rooms = mapRooms({ rooms: [{}], room: () => null, cur: () => 0, ver: () => 'kbtu', versions: () => null }, true);
  await vi.waitFor(() => expect(say).toHaveBeenCalledWith('common.offline', 'pleading_face_3d'));
  expect(rooms.enabled).toBe(false);
  rooms.toggle();
  rooms.toggle();
  expect(rooms.enabled).toBe(false);
  expect(request).toHaveBeenCalledTimes(2);
  await vi.waitFor(() => expect(rooms.enabled).toBe(true));
});
