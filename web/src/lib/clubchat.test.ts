import { expect, it, vi } from 'vitest';
import { ApiErr } from './api/errors';

const h = vi.hoisted(() => ({ link: vi.fn(), openLink: vi.fn(), say: vi.fn() }));
vi.mock('./api', async () => ({ api: { clubChatLink: h.link }, ApiErr: (await import('./api/errors')).ApiErr }));
vi.mock('./i18n/index.svelte', () => ({ t: (k: string) => k }));
vi.mock('./state/ui.svelte', () => ({ say: h.say }));
vi.mock('./tg', () => ({ openLink: h.openLink, haptic: { error: () => {} } }));
import { joinClubChat } from './clubchat';

it('opens the link made for this tap; out of the club since: says so', async () => {
  h.link.mockResolvedValueOnce({ url: 'https://t.me/+one' });
  await joinClubChat(5);
  expect(h.link).toHaveBeenCalledWith(5);
  expect(h.openLink).toHaveBeenCalledExactlyOnceWith('https://t.me/+one');
  h.link.mockRejectedValueOnce(new ApiErr('forbidden', '', 403));
  await joinClubChat(5);
  h.link.mockRejectedValueOnce(new ApiErr('unavailable', 'telegram', 503));
  await joinClubChat(5);
  expect(h.openLink).toHaveBeenCalledTimes(1);
  expect(h.say.mock.calls.map((c) => c[0])).toEqual(['join.linkDead', 'common.error']);
});
