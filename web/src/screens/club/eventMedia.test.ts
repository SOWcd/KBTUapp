import { expect, it, vi } from 'vitest';
import type { Media } from '../../lib/api';

const { uploadPhoto } = vi.hoisted(() => ({ uploadPhoto: vi.fn() }));
vi.mock('../../lib/api', () => ({ api: { uploadPhoto } }));
vi.mock('../../lib/photoFile', () => ({ autoFocus: async () => null, shrink: async (f: File) => f, videoWithoutPlace: async (f: File) => f }));
vi.mock('../../lib/color', () => ({ coverColor: async () => null }));
vi.mock('../../lib/i18n/index.svelte', () => ({ t: (key: string) => key }));
vi.mock('../../lib/i18n/staff', () => ({ sw: (key: string) => key }));
vi.mock('../../lib/state/ui.svelte', () => ({ say: vi.fn() }));
vi.mock('../../lib/tg', () => ({ haptic: { ok: vi.fn(), error: vi.fn(), soft: vi.fn() } }));
import { createEventMedia, type EventMediaForm } from './eventMedia.svelte';

it('a slide or a format photo picked as the cover leaves its old role (the server takes a picture in one)', async () => {
  const pic = (id: number) => ({ id, thumb: '' }) as Media;
  const f = { cover: pic(1), slides: [pic(2), pic(3)], formats: { feed: pic(2), card: pic(4), list: { focus: [0, 0] } },
    videoId: null, wideVideoId: null, emoji: '', color: '' } as unknown as EventMediaForm;
  uploadPhoto.mockResolvedValueOnce(pic(2)); // the same picture is the same upload
  await createEventMedia(() => f, () => false).pickPhoto({ currentTarget: { files: [{ size: 1 }], value: '' } } as unknown as Event);
  expect(f.cover?.id).toBe(2);
  expect(f.slides.map((x) => x.id)).toEqual([3]);
  expect(Object.keys(f.formats)).toEqual(['card']);
});
