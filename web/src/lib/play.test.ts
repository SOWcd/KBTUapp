import { describe, expect, it } from 'vitest';
import { AGAIN_AFTER, playDue, playInvite, type Who } from './play';

const android: Who = { telegram: true, android: true, deepLink: false, hasApp: false };
const day = 86400_000, now = 1_800_000_000_000;
const store = (init: Record<string, string> = {}) => {
  const m = new Map(Object.entries(init));
  return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v), m };
};

describe('who sees the Google Play invite', () => {
  it('an Android phone in Telegram that never saw it', () => {
    expect(playDue(android, null, now)).toBe(true);
  });
  it('no iPhone, computer or plain browser; no installed app; no deep link', () => {
    expect(playDue({ ...android, android: false }, null, now)).toBe(false); // an iPhone keeps the home-screen offer
    expect(playDue({ ...android, telegram: false }, null, now)).toBe(false); // the installed app itself, a browser
    expect(playDue({ ...android, hasApp: true }, null, now)).toBe(false);
    expect(playDue({ ...android, deepLink: true }, null, now)).toBe(false);
  });
});

describe('the dismiss window', () => {
  it('not again for three weeks after a showing, then once more', () => {
    expect(AGAIN_AFTER).toBe(21 * day);
    expect(playDue(android, now - day, now)).toBe(false);
    expect(playDue(android, now - AGAIN_AFTER + 1, now)).toBe(false);
    expect(playDue(android, now - AGAIN_AFTER, now)).toBe(true);
  });
  it('marks the phone as it shows, so the next launch skips it', () => {
    const s = store();
    expect(playInvite(android, s, now)).toBe(true);
    expect(s.m.get('play.shown')).toBe(String(now));
    expect(playInvite(android, s, now + day)).toBe(false);
    expect(playInvite(android, s, now + AGAIN_AFTER)).toBe(true);
  });
  it('an iPhone leaves no mark; a broken mark counts as never; blocked storage never shows', () => {
    const s = store();
    expect(playInvite({ ...android, android: false }, s, now)).toBe(false);
    expect(s.m.size).toBe(0);
    expect(playInvite(android, store({ 'play.shown': 'x' }), now)).toBe(true);
    const blocked = { getItem: () => { throw new Error('blocked'); }, setItem: () => { throw new Error('blocked'); } };
    expect(playInvite(android, blocked, now)).toBe(false);
  });
});
