import { afterEach, beforeAll, expect, it, vi } from 'vitest';
import { AGAIN, conversation, endConversation, heard, holdConversation, inSight, keepConversation, supportOffered, rememberConversation } from './assistant.svelte';

beforeAll(() => { vi.useFakeTimers({ toFake: ['Date'] }); });
afterEach(() => { vi.setSystemTime(Date.now() + AGAIN + 1); }); // each test's last conversation, closed, is past coming back to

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

it('closed by my hand it goes on if I open it again soon, answer on its way and all; later the next one is clean', () => {
  const chat = conversation(), stop = vi.fn(), left = holdConversation(chat);
  chat.turns.push({ role: 'user', text: 'Where is the library?' });
  chat.draft = 'and the';
  chat.stop = stop;
  endConversation(chat);
  left();
  vi.setSystemTime(Date.now() + AGAIN - 1);
  const back = conversation(); // "and when is it open?" still has the question before it
  expect(back).toBe(chat);
  expect([back.turns.length, back.draft, stop.mock.calls.length]).toEqual([1, 'and the', 0]);
  rememberConversation(back);
  endConversation(back);
  vi.setSystemTime(Date.now() + AGAIN + 1);
  const next = conversation();
  expect([next.turns.length, next.draft, next.ctx]).toEqual([0, '', null]); // its unsent words don't come along either
  expect(stop).toHaveBeenCalledExactlyOnceWith(true);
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

it('words still being read land where the unsent ones went, whole: in the same conversation or another card\'s', () => {
  const chat = conversation();
  chat.hearing++; // no turn, no draft yet
  keepConversation(chat);
  const next = conversation({ kind: 'club', id: 906, title: 'Made-up club' });
  expect(next.hearing).toBe(1); // Back asks there too
  next.draft = 'and';
  heard(chat, 'x'.repeat(400));
  expect([next.draft, next.hearing, chat.draft]).toEqual([`and ${'x'.repeat(400)}`, 0, '']);
  heard(chat, 'late'); // nothing is awaited: the account ended meanwhile
  expect(next.draft).not.toContain('late');
  endConversation(next);
});

it.each([true, false])('two assistants closed at once leave the words of both in the one I can come back to (the lower first: %s)', (lowerFirst) => {
  const under = conversation(), offUnder = holdConversation(under);
  under.turns.push({ role: 'user', text: 'What is on?' });
  under.draft = 'and tomorrow'; under.hearing++;
  const top = conversation({ kind: 'event', id: 907, title: 'Made-up event' }), offTop = holdConversation(top);
  top.turns.push({ role: 'user', text: 'Where is it?' });
  top.draft = 'and when'; top.hearing++;
  for (const c of lowerFirst ? [under, top] : [top, under]) keepConversation(c);
  keepConversation(under); // said twice: moved once
  offUnder(); offTop();
  const back = conversation();
  expect(back).toBe(top);
  expect([back.draft, back.hearing]).toEqual(['and tomorrow\nand when', 2]);
  heard(under, 'one'); heard(top, 'two');
  expect([back.draft, back.hearing]).toEqual(['and tomorrow\nand when one two', 0]);
  endConversation(back);
});

it('a sheet that leaves does not let go of what the next one, already open, shows', () => {
  const chat = conversation(), stop = vi.fn(), first = holdConversation(chat), second = holdConversation(chat);
  chat.stop = stop;
  first();
  expect(inSight(chat)).toBe(true);
  endConversation(chat);
  second();
  expect([inSight(chat), stop.mock.calls.length]).toEqual([false, 0]); // closed by hand: silent, it may be opened again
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
    top.draft = 'mine too'; top.stop = stop; top.hearing++;
    page.dispatchEvent(new Event(end));
    for (const c of [under, top]) expect([c.turns.length, c.draft, c.ctx]).toEqual([0, '', null]);
    expect(stop).toHaveBeenCalledExactlyOnceWith(true);
    mod.heard(top, 'said before');
    expect(top.draft).toBe('');
  } finally { vi.unstubAllGlobals(); }
});
