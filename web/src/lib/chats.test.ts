import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import type { Chat } from './api';

const h = vi.hoisted(() => ({
  session: { me: null as { student: object | null } | null }, chatOpened: vi.fn(),
  openLink: vi.fn(), tap: vi.fn(), login: vi.fn(), suggest: vi.fn(), close: vi.fn(),
}));
vi.mock('./api', () => ({ api: { chatOpened: h.chatOpened } }));
vi.mock('./state/session.svelte', () => ({ session: h.session }));
vi.mock('./state/sheets', () => ({ sheets: { login: h.login, suggestChat: h.suggest } }));
vi.mock('./i18n/index.svelte', () => ({ i18n: { lang: 'en' } }));
vi.mock('./tg', () => ({ openLink: h.openLink, haptic: { tap: h.tap }, tgTry: (f: (w: { close: () => void }) => void) => f({ close: h.close }) }));
import { addBotLink, openChat, pickInTelegram, suggestChat } from './chats';
import { botUrl } from './links';

beforeEach(() => { vi.resetAllMocks(); h.session.me = null; h.chatOpened.mockResolvedValue(undefined); });
afterEach(() => vi.useRealTimers());
const chat = (opened = false) => ({ id: 7, url: 'https://t.me/example_chat', opened }) as Chat;

it('opens immediately while the first-open acknowledgement is pending', async () => {
  h.session.me = { student: {} };
  let done!: () => void;
  h.chatOpened.mockReturnValueOnce(new Promise<void>((resolve) => { done = resolve; }));
  const opening = openChat(chat());
  expect(h.openLink).toHaveBeenCalledWith('https://t.me/example_chat');
  expect(h.tap).toHaveBeenCalledTimes(1);
  expect(h.chatOpened).toHaveBeenCalledWith(7);
  done(); await opening;
});

it('never records guests or already-opened chats and tolerates an offline acknowledgement', async () => {
  await openChat(chat());
  h.session.me = { student: null }; await openChat(chat());
  h.session.me = { student: {} }; await openChat(chat(true));
  expect(h.chatOpened).not.toHaveBeenCalled();
  h.chatOpened.mockRejectedValueOnce(new Error('offline'));
  await expect(openChat(chat())).resolves.toBeUndefined();
  expect(h.openLink).toHaveBeenCalledTimes(4);
});

it('requires sign-in before a guest can suggest a chat', () => {
  suggestChat(); expect(h.login).toHaveBeenCalledTimes(1); expect(h.suggest).not.toHaveBeenCalled();
  h.session.me = { student: {} }; suggestChat(); expect(h.suggest).toHaveBeenCalledTimes(1);
});

it('opens the bot picker before closing the mini app', () => {
  vi.useFakeTimers(); pickInTelegram();
  expect(h.openLink).toHaveBeenCalledWith(`${botUrl}?start=chat`);
  vi.advanceTimersByTime(299); expect(h.close).not.toHaveBeenCalled();
  vi.advanceTimersByTime(1); expect(h.close).toHaveBeenCalledTimes(1);
});

it('requests only invite permission for a channel and includes the organization for a group', () => {
  expect(addBotLink({ id: 7, kind: 'channel' })).toBe(`${botUrl}?startchannel&admin=invite_users`);
  expect(addBotLink({ id: 7, kind: 'group' })).toBe(`${botUrl}?startgroup=oc_7&admin=invite_users+delete_messages+restrict_members+pin_messages`);
});
