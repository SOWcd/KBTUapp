import { beforeEach, expect, it, vi } from 'vitest';

const h = vi.hoisted(() => ({
  api: { teamLink: vi.fn() }, ui: { busy: '' }, shareCard: vi.fn(), say: vi.fn(), tap: vi.fn(),
}));
vi.mock('./api', () => ({ api: h.api }));
vi.mock('./state/ui.svelte', () => ({ ui: h.ui, say: h.say }));
vi.mock('./i18n/index.svelte', () => ({ t: (key: string) => key }));
vi.mock('./tg', () => ({ haptic: { tap: h.tap }, shareCard: h.shareCard }));
import { shareInvite } from './invite';

const org = { id: 7, name: 'Example Club' };
beforeEach(() => {
  vi.resetAllMocks(); h.ui.busy = '';
  h.api.teamLink.mockResolvedValue({ token: 'team-link', expiresAt: 12345 });
  h.shareCard.mockResolvedValue(true);
});

it('locks immediately and ignores a duplicate tap while the invite is being created', async () => {
  let finish!: (sent: boolean) => void;
  h.shareCard.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
  const first = shareInvite(org, { id: 3, name: 'Design' });
  expect(h.ui.busy).toBe('invite.making');
  expect(h.tap).toHaveBeenCalledTimes(1);
  await expect(shareInvite(org)).resolves.toBe(false);
  finish(true);
  await expect(first).resolves.toBe(true);
  // the department goes with the card: the server puts it on the link
  expect(h.shareCard).toHaveBeenCalledExactlyOnceWith({ kind: 'join', id: '7', dept: 3 }, expect.any(Function));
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
});

it.each(['create', 'share'])('releases the lock and reports a %s failure so sharing can be retried', async (stage) => {
  const many = stage === 'create';
  (many ? h.api.teamLink : h.shareCard).mockRejectedValueOnce(new Error('offline'));
  await expect(shareInvite(org, undefined, many)).resolves.toBe(false);
  expect(h.ui.busy).toBe('');
  expect(h.say).toHaveBeenCalledWith('common.error', 'warning_3d');
  if (stage === 'create') expect(h.shareCard).not.toHaveBeenCalled();
  await expect(shareInvite(org)).resolves.toBe(true);
});
