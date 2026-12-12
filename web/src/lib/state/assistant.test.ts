import { expect, it } from 'vitest';
import { conversation, supportOffered, rememberConversation } from './assistant.svelte';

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
