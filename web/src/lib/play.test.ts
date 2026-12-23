import { describe, expect, it } from 'vitest';
import { USEFUL, playBanner, playClosed, type Who } from './play';

const android: Who = { telegram: true, android: true, hasApp: false, acted: true };
const now = 1_800_000_000_000;
const store = (init: Record<string, string> = {}) => {
  const m = new Map(Object.entries(init));
  return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v), m };
};

describe('who sees the Google Play banner', () => {
  it('an Android phone in Telegram that did something this launch', () => {
    expect(playBanner(android, store())).toBe(true);
  });
  it('not at entry: nothing done yet, nothing shown', () => {
    expect(playBanner({ ...android, acted: false }, store())).toBe(false);
  });
  it('no iPhone, computer or plain browser; no installed app', () => {
    expect(playBanner({ ...android, android: false }, store())).toBe(false); // an iPhone keeps the home-screen offer
    expect(playBanner({ ...android, telegram: false }, store())).toBe(false); // the installed app itself, a browser
    expect(playBanner({ ...android, hasApp: true }, store())).toBe(false);
  });
  it('browsing is not doing: a filter, a share or a payment does not call it', () => {
    for (const k of ['do.filter', 'do.past', 'do.share', 'paid.sent', 'tab.afisha']) expect(USEFUL.has(k), k).toBe(false);
    expect(USEFUL.has('do.signup')).toBe(true);
  });
});

describe('closed once = never again', () => {
  it('a close marks the phone; no later launch shows it, however long after', () => {
    const s = store();
    playClosed(s, now);
    expect(s.m.get('play.shown')).toBe(String(now));
    expect(playBanner(android, s)).toBe(false);
    expect(playBanner(android, store({ 'play.shown': String(now - 365 * 86400_000) }))).toBe(false);
  });
  it('a phone that saw the old entry sheet (its mark, even a broken one) never gets the banner', () => {
    expect(playBanner(android, store({ 'play.shown': '1765000000000' }))).toBe(false);
    expect(playBanner(android, store({ 'play.shown': 'x' }))).toBe(false);
  });
  it('blocked storage: never shown, and a close does not throw', () => {
    const blocked = { getItem: () => { throw new Error('blocked'); }, setItem: () => { throw new Error('blocked'); } };
    expect(playBanner(android, blocked)).toBe(false);
    expect(() => playClosed(blocked)).not.toThrow();
  });
});
