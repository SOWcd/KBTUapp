// A card the app only partly knows yet (opened from a friend row before the server answers) shows no numbers rather
// than wrong zeros; the full card shows all three.
import { expect, it, vi } from 'vitest';

// awards.ts reads the clubs for a lanyard (lookOf); the real state pulls in the DOM
vi.mock('./state/data.svelte', () => ({ data: { orgs: [] } }));
import { activistBars, artOf, awardRatio, awardTier, coinOf, isCoin, isMedal, isMedallion, isRound, hero, leftLine, weakestBar, splitVariants, QR_LOOK, CLUB_LOOKS, SCHOOL_LOOKS, ARCHIVE_LOOKS, MANUAL, CATALOG, codesOf, sponsorMedal, closest, archiveLocked } from './awards';
import type { Achievement, PersonCard } from './api';
import { i18n, loadLang } from './i18n/index.svelte';

const card = (attended: number): PersonCard => ({ id: 7, name: 'Ali T.', avatar: null, founder: false, no: 6, course: 2, school: 'SITE', bio: '', attended, past: [],
  clubs: [], showcase: [], shelf: [], awards: { achievements: [], badges: [] }, friendship: 'friends', friendsSince: 1, going: [] });

it('hides the numbers of a card it only partly knows', () => {
  expect(hero(card(-1)).loaded).toBe(false);
  expect(hero(card(3))).toMatchObject({ loaded: true, earned: 0, total: 0, next: null });
});

it('shows the card number zero-padded, a dash while there is none', () => {
  expect(hero(card(0)).no).toBe('00006');
  expect(hero({ ...card(0), founder: true, no: 0 }).no).toBe('00000');
  expect(hero({ ...card(0), no: null }).no).toBe('—');
});

it('puts DMP, then the Student Government, before a higher role in a club on the lanyard', () => {
  const org = (id: number, extra: object) => ({ id, slug: `o${id}`, name: `Org ${id}`, short: `O${id}`, emoji: 'x', cover: 0, kind: 'club', official: false, ...extra });
  const c = card(1);
  c.clubs = [{ org: org(1, {}), role: 'head', title: 'Head of Events' }, { org: org(2, { gov: true }), role: 'member', title: 'Minister' }] as PersonCard['clubs'];
  expect(hero(c).title).toBe('Minister · Org 2');
  c.clubs = [...c.clubs, { org: org(3, { kind: 'office' }), role: 'member', title: null }] as PersonCard['clubs'];
  expect(hero(c).title).toMatch(/· Org 3$/);
});

it('every medal is one drawing, the one-time ones are pins or coins', () => {
  const lv = Array.from({ length: 9 }, (_, i) => ({ need: i + 1, share: 0 }));
  // a medal (ui/Medallion) has no files: its art is its emoji's name, its picture goes by the code
  expect(['regular', 'activist', 'bugs', 'coder', 'critic', 'dmp', 'first_in', 'honor', 'ideas', 'referral', 'season', 'soul', 'sponsor', 'streak', 'team'].every((code) => isMedallion({ code }) && isMedal({ code, levels: [] }))).toBe(true);
  expect(artOf({ code: 'critic', emoji: 'x', level: 7, levels: lv.slice(0, 7) as never })).toBe('x');
  // the app's one-time awards are drawn the same way, round, but stay pins by kind; an event's or an unknown one is a shield
  for (const code of ['anthem', 'supporter', 'club_founder', 'creator_laugh', 'creator_found'])
    expect([isMedallion({ code }), isMedal({ code, levels: lv.slice(0, 1) as never }), isRound({ code, emoji: 'x', levels: lv.slice(0, 1) as never })]).toEqual([true, false, true]);
  expect(isRound({ code: 'later', emoji: 'x', levels: lv.slice(0, 1) as never })).toBe(false);
  expect(isMedal({ code: 'bugs', levels: lv.slice(0, 1) as never })).toBe(true); // Admin's row of a manual one
  // the 2026 initiation's coins stay the owner's drawn pictures, among the pins
  const one = (code: string, emoji: string, level = 1) => ({ code, emoji, level, levels: lv.slice(0, 1) as never });
  expect([isCoin(one('init26', 'medal_init26p_2')), isCoin(one('first50', 'medal_first500')), isMedal({ code: 'init26', levels: lv.slice(0, 1) as never })]).toEqual([true, true, false]);
  // no whole raster coins but the owner's
  expect([coinOf({ code: 'first_in', emoji: 'high_voltage_3d', level: 2, levels: lv.slice(0, 3) as never }), coinOf(one('anthem', 'headphone_3d')), artOf(one('anthem', 'headphone_3d'))]).toEqual([null, null, 'headphone_3d']);
});

it("Patron's medal goes by its tier, and suggests nothing", () => {
  for (const level of [1, 2, 3, 4]) {
    const medal = sponsorMedal(level);
    expect([isMedallion(medal), medal.level]).toEqual([true, level]);
    expect(closest([medal])).toBeUndefined(); // no suggestion to spend toward the next award
  }
});

it('a badge held in two variants shows both', () => {
  const a = { code: 'init26', emoji: 'medal_init26p_2', variant: 'init26p', level: 1, variants: [
    { code: 'init26p', emoji: 'medal_init26p_2', have: true, rarity: 0.01 }, { code: 'init26', emoji: 'medal_init26_2', have: true, rarity: 0.05 },
    { code: 'init26f', emoji: 'medal_init26f_2', have: false, rarity: 0.3 }] } as never;
  expect(splitVariants([a]).map((x) => [x.variant, x.emoji])).toEqual([['init26p', 'medal_init26p_2'], ['init26', 'medal_init26_2']]);
});

it("every club's and school's lanyard QR ink reads on the white plate (>= 7:1)", () => {
  const lum = (hex: string) => {
    const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const low = [...Object.keys(CLUB_LOOKS), ...Object.keys(SCHOOL_LOOKS), ...Object.keys(ARCHIVE_LOOKS)].flatMap((k) => QR_LOOK[k as keyof typeof QR_LOOK]!.filter((c) => 1.05 / (lum(c) + 0.05) < 7).map((c) => `${k} ${c}`));
  expect(low).toEqual([]);
});

// Admin → Awards: one entry per award; a badge's grant codes are its variants, never the award's own code alone
it('lists a badge once, its variants inside', () => {
  expect(MANUAL.map((a) => a.code)).toEqual(['creator_laugh', 'creator_found', 'bugs', 'init26', 'club_founder', 'honor', 'supporter']);
  expect(CATALOG.map((a) => a.code)).toEqual(['creator_laugh', 'creator_found', 'bugs', 'init26']); // Fuel and Club founder: art being redone
  expect(codesOf(MANUAL[3])).toEqual(['init26p', 'init26', 'init26f']);
  expect(codesOf(MANUAL[2])).toEqual(['bugs']);
  expect(MANUAL.flatMap(codesOf)).toEqual(['creator_laugh', 'creator_found', 'bugs', 'init26p', 'init26', 'init26f', 'club_founder', 'honor', 'supporter']);
});

it('uses the weakest active Chief activist bar and the selected tier requirements', async () => {
  const a: Achievement = { code: 'activist', emoji: 'microphone_3d', secret: false, count: 0, level: 1, rarity: 0.3,
    parts: { posts: 2, events: 2 }, levels: [
      { need: 1, events: 2, reached: true, rarity: 0.3 },
      { need: 3, events: 6, reached: false, rarity: 0.2 },
      { need: 8, events: 15, reached: false, rarity: 0.1 },
      { need: 15, events: 30, reached: false, rarity: 0.01 },
    ] };
  expect(activistBars(a, a.levels[2])).toEqual([{ kind: 'posts', count: 2, need: 8 }, { kind: 'events', count: 2, need: 15 }]);
  expect(awardRatio(a)).toBe(1 / 3);
  expect(weakestBar(a)?.kind).toBe('events');
  const previous = i18n.lang;
  await loadLang('en');
  try {
    i18n.lang = 'en';
    expect(leftLine(a)).toBe('4 more events to level II');
    expect(leftLine({ ...a, parts: { posts: 2, events: 10 } })).toBe('1 more post to level II');
  } finally { i18n.lang = previous; }
  expect(awardTier(a, 4)).toBe('IV');
  expect(isMedallion(a)).toBe(true);
});

it('archived looks: locked for others, open for the creator and for a look granted me (Me.looks)', () => {
  expect(archiveLocked(null, 'dota_rune')).toBe(true);
  expect(archiveLocked({ founder: false }, 'dota_rune')).toBe(true);
  expect(archiveLocked({ founder: true }, 'dota_rune')).toBe(false);
  expect(archiveLocked({ founder: false, looks: ['dota_rune'] }, 'dota_rune')).toBe(false);
  expect(archiveLocked({ founder: false, looks: ['dota_rune'] }, 'dota_clash')).toBe(true);
});
