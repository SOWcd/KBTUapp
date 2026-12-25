import { expect, it, vi } from 'vitest';
import { conversation, endConversation, holdConversation, inSight, keepConversation, supportOffered, rememberConversation } from './assistant.svelte';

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
  endConversation(next);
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

it('a card\'s conversation an answer\'s button led out of is what the assistant\'s own button opens; from another card only its draft comes', () => {
  const ctx = { kind: 'event', id: 902, title: 'Made-up event' } as const;
  const chat = conversation(ctx);
  chat.turns.push({ role: 'user', text: 'Where are my tickets?' });
  chat.draft = 'and the';
  keepConversation(chat);
  expect(conversation()).toBe(chat);
  rememberConversation(chat); // open again
  keepConversation(chat);
  const other = conversation({ kind: 'club', id: 903, title: 'Made-up club' });
  expect([other.turns.length, other.draft]).toEqual([0, 'and the']);
  other.turns.push({ role: 'user', text: 'When do they meet?' });
  expect(conversation()).not.toBe(other); // never closed: no card, a new one
  endConversation(conversation());
});

it('a sheet that leaves does not let go of what the next one, already open, shows', () => {
  const chat = conversation(), stop = vi.fn(), first = holdConversation(chat), second = holdConversation(chat);
  chat.stop = stop;
  first();
  expect(inSight(chat)).toBe(true);
  endConversation(chat);
  expect([inSight(chat), stop.mock.calls.length]).toEqual([false, 0]); // closed by hand: silent, its words stand till it is gone
  second();
  expect(stop).toHaveBeenCalledExactlyOnceWith(true);
});

it.each(['kb:signedOut', 'kb:web-session-ended', 'kb:banned', 'kb:revoked'])('nothing of it outlives the account (%s)', async (end) => {
  const page = new EventTarget();
  vi.stubGlobal('window', page);
  vi.stubGlobal('addEventListener', page.addEventListener.bind(page));
  vi.resetModules();
  try {
    const mod = await import('./assistant.svelte');
    const under = mod.conversation({ kind: 'event', id: 904, title: 'Made-up event' }), stop = vi.fn();
    mod.holdConversation(under);
    under.turns.push({ role: 'user', text: 'Mine' });
    const top = mod.conversation({ kind: 'club', id: 905, title: 'Made-up club' });
    top.draft = 'mine too'; top.stop = stop;
    page.dispatchEvent(new Event(end));
    for (const c of [under, top]) expect([c.turns.length, c.draft, c.ctx]).toEqual([0, '', null]);
    expect(stop).toHaveBeenCalledExactlyOnceWith(true);
  } finally { vi.unstubAllGlobals(); }
});
