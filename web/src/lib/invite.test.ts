import { beforeEach, expect, it, vi } from 'vitest';

const h = vi.hoisted(() => ({
  api: { invite: vi.fn(), teamLink: vi.fn() }, ui: { busy: '' }, shareCard: vi.fn(), say: vi.fn(), tap: vi.fn(),
}));
vi.mock('./api', () => ({ api: h.api }));
vi.mock('./state/ui.svelte', () => ({ ui: h.ui, say: h.say }));
vi.mock('./i18n/index.svelte', () => ({ t: (key: string) => key }));
vi.mock('./tg', () => ({ haptic: { tap: h.tap }, shareCard: h.shareCard }));
import { shareInvite } from './invite';

const org = { id: 7, name: 'Example Club' };
beforeEach(() => {
  vi.resetAllMocks(); h.ui.busy = '';
  h.api.invite.mockResolvedValue({ token: 'one-time' });
  h.api.teamLink.mockResolvedValue({ token: 'team-link', expiresAt: 12345 });
  h.shareCard.mockResolvedValue(true);
});

it('locks immediately and ignores a duplicate tap while the invite is being created', async () => {
  let finish!: (value: { token: string }) => void;
  h.api.invite.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
  const first = shareInvite(org, { id: 3, name: 'Design' });
  expect(h.ui.busy).toBe('invite.making');
  expect(h.tap).toHaveBeenCalledTimes(1);
  await expect(shareInvite(org)).resolves.toBe(false);
  expect(h.api.invite).toHaveBeenCalledExactlyOnceWith(7, 3);
  expect(h.shareCard).not.toHaveBeenCalled();
  finish({ token: 'one-time' });
  await expect(first).resolves.toBe(true);
  expect(h.shareCard).toHaveBeenCalledWith({ kind: 'join', id: '7' }, expect.any(Function));
  expect(h.ui.busy).toBe('');
});

it('announces a reusable link before the picker and releases the capsule when the picker is ready', async () => {
  const made = vi.fn();
  h.shareCard.mockImplementation(async (card, ready) => {
    expect(made).toHaveBeenCalledWith(12345);
    expect(card).toEqual({ kind: 'join', id: '7', many: true });
    ready(); expect(h.ui.busy).toBe('');
    return false; // Cancelling the picker does not undo the created link.
  });
  await expect(shareInvite(org, undefined, true, made)).resolves.toBe(true);
  expect(h.api.teamLink).toHaveBeenCalledExactlyOnceWith(7);
  expect(h.api.invite).not.toHaveBeenCalled();
});

it.each(['create', 'share'])('releases the lock and reports a %s failure so sharing can be retried', async (stage) => {
  (stage === 'create' ? h.api.invite : h.shareCard).mockRejectedValueOnce(new Error('offline'));
  await expect(shareInvite(org)).resolves.toBe(false);
  expect(h.ui.busy).toBe('');
  expect(h.say).toHaveBeenCalledWith('common.error', 'warning_3d');
  if (stage === 'create') expect(h.shareCard).not.toHaveBeenCalled();
  await expect(shareInvite(org)).resolves.toBe(true);
});
