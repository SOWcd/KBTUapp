import { expect, it, vi } from 'vitest';
import { conversation, endConversation, holdConversation, supportOffered, rememberConversation } from './assistant.svelte';

it('remembers the offer after six turns and reopening, but not in a different conversation', () => {
  const ctx = { kind: 'club', id: 900, title: 'Made-up club' } as const;
  const chat = conversation(ctx);
  chat.turns.push({ role: 'assistant', text: 'An offer', support: true });
  for (let i = 0; i < 8; i++) chat.turns.push({ role: 'user', text: 'Something else' });
  expect(supportOffered(chat)).toBe(true);
  expect(chat.turns.slice(-6).some((m) => m.support)).toBe(false);
  rememberConversation(chat);
  expect(supportOffered(conversation(ctx))).toBe(true);
  const next = conversation({ kind: 'event', id: 901, title: 'Made-up event' });
  expect(supportOffered(next)).toBe(false);
  next.turns.push({ role: 'assistant', text: '', care: true, help: 'Crisis support' });
  expect(supportOffered(next)).toBe(true);
});

it('ends when I close it: the next one is clean, the leaving sheet keeps its words, the answer on its way stops', () => {
  const chat = conversation(), stop = vi.fn(), left = holdConversation(chat);
  chat.turns.push({ role: 'user', text: 'Where is the library?' });
  chat.draft = 'and the';
  chat.stop = stop;
  endConversation(chat);
  expect([chat.turns.length, chat.draft, stop.mock.calls.length]).toEqual([1, 'and the', 0]); // nothing vanishes in sight
  const next = conversation(); // opened again before the first has left
  expect([next.turns.length, next.draft, next.ctx]).toEqual([0, '', null]);
  left();
  expect(stop).toHaveBeenCalledExactlyOnceWith(true);
  expect(conversation().turns).toHaveLength(0);
});

it('is still there after a button of its answer led away, its draft and its answer on the way too', () => {
  const chat = conversation(), stop = vi.fn(), left = holdConversation(chat);
  chat.turns.push({ role: 'user', text: 'Where is the library?' });
  chat.draft = 'and the';
  chat.stop = stop;
  left(); // its sheet closed by the button, not by me
  const back = conversation();
  expect(back.turns).toHaveLength(1);
  expect(back.draft).toBe('and the');
  expect(stop).not.toHaveBeenCalled();
  endConversation(back);
});
