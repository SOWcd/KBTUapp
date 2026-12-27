// Every translation asks for the same holes as the Russian source ({name}, {n}…): a hole only one language has would
// show up as raw braces for the people reading it.
import { expect, it } from 'vitest';
import ru from './ru';
import kk from './kk';
import en from './en';
import sru from './staff.ru';
import skk from './staff.kk';
import sen from './staff.en';
import aru from './ako.ru';
import akk from './ako.kk';
import aen from './ako.en';
import cru from './club.ru';
import ckk from './club.kk';
import cen from './club.en';
import fru from './forumb.ru';
import fkk from './forumb.kk';
import fen from './forumb.en';

// the start bundle's three, the staff screens' three (staff.ts), the admissions' three (ako.ts) and the club screens'
// three (club.ts) under the same rules
const SETS = [['', ru, kk, en], ['staff.', sru, skk, sen], ['ako.', aru, akk, aen], ['club.', cru, ckk, cen], ['forumb.', fru, fkk, fen]] as const;

const holes = (v: unknown): string => [...new Set(JSON.stringify(v).match(/\{[a-zA-Z]+\}/g) ?? [])].sort().join(',');

it('keeps the same holes in ru, kk and en', () => {
  const bad: string[] = [];
  for (const [file, ru, kk, en] of SETS) for (const [k, v] of Object.entries(ru)) for (const [name, d] of [['kk', kk], ['en', en]] as const) {
    if (holes(v) !== holes((d as Record<string, unknown>)[k])) bad.push(`${file}${name} ${k}`);
  }
  expect(bad).toEqual([]);
});

// The app says "sen" in Kazakh, as "ty" in Russian; admissions (ako) alone write to applicants formally. The three left are
// formal in Russian too.
it('speaks to a student informally in Kazakh', () => {
  const L = 'а-яәғқңөұүһі', formal = new RegExp(`[${L}]{2}ң[ыі]з|(^|[^-${L}])сіз(ді|дің|ге|бен)?(?![${L}])`, 'i'), both = ['as.note', 'pymk.namesAskTitle', 'pymk.namesAskText'];
  const bad = [kk, skk, ckk, fkk].flatMap((d) => Object.entries(d)).filter(([k, v]) => formal.test(JSON.stringify(v).replace(/маңыз|теңіз/gi, '')) && !both.includes(k)).map(([k]) => k);
  expect(bad).toEqual([]);
});

// a client's build puts its own name in place of ours (brand.ts), so a string that names the app names it in every language
it('names KBTU App in Kazakh and English where Russian does', () => {
  const named = (v: unknown) => /KBTU[ \u00a0]App/.test(JSON.stringify(v));
  const bad = SETS.flatMap(([, ru, kk, en]) => Object.entries(ru).filter(([, v]) => named(v))
    .filter(([k]) => ![kk, en].every((d) => named((d as Record<string, unknown>)[k]))).map(([k]) => k));
  expect(bad).toEqual([]);
});

// kk.ts and en.ts list their keys in ru.ts's order, so one key sits at the same spot in all three and a new one goes
// in at the same anchor (tools/i18n.mjs add). The first key out of place is named.
it('keeps the keys of ru, kk and en in one order', () => {
  const bad: string[] = [];
  for (const [file, ru, kk, en] of SETS) {
    const want = Object.keys(ru);
    for (const [name, d] of [['kk', kk], ['en', en]] as const) {
      const got = Object.keys(d);
      const i = (got.length > want.length ? got : want).findIndex((_, j) => got[j] !== want[j]);
      if (i >= 0) bad.push(`${file}${name}.ts has ${got[i] ?? 'nothing'} where ${file}ru.ts has ${want[i] ?? 'nothing'} (after ${want[i - 1]})`);
    }
  }
  expect(bad).toEqual([]);
});

// A word too long for its line on a 320-px phone (a 34-px title shrunk to 24, a 17-px row) breaks at its soft hyphen
// (U+00AD) with a visible hyphen, never anywhere: WebKit has no Kazakh hyphenation. Every Russian and Kazakh word of
// 15 letters or more carries at least one, at a syllable or morpheme joint.
it('puts a soft hyphen in every long ru and kk word', () => {
  const words = (d: Record<string, unknown>) => Object.values(d)
    .flatMap((v) => (typeof v === 'string' ? [v] : Object.values(v as Record<string, string>)))
    .flatMap((s) => s.match(/[\p{L}­]{15,}/gu) ?? [])
    .filter((w) => w.replace(/­/g, '').length >= 15 && !w.includes('­'));
  expect([...words(ru), ...words(kk), ...words(sru), ...words(skk), ...words(aru), ...words(akk), ...words(cru), ...words(ckk)]).toEqual([]);
});

// Admissions' own consent (server ako.CONSENT 'ako-2') says what the policy's section 17 says: health data (075/u and the
// fluorography) and the Academic Programs reviewers besides AKO's heads, in every language
it('names health data and the reviewers in the admissions consent', () => {
  for (const d of [aru, akk, aen]) {
    const t = d['ako.consentText'];
    expect(t).toMatch(/075/);
    expect(t).toMatch(/флюорограф|fluorograph/i);
    expect(t).toMatch(/академических программ|академиялық бағдарламалар|Academic Programs/);
  }
});

// The app says «ты» to a student (admissions, ako.*, says «вы» to an applicant). A formal «вы» word or «-ите» command
// in the ru, staff and club dictionaries is a slip unless its key is listed here: «вы» meaning two people or a club's
// team, or a consent and privacy text that waits for the owner's wording.
const FORMAL_OK = [
  'as.note', 'aw.showHint', 'co.accepted', 'co.acceptPlain', 'co.hint', 'co.leaveText', 'co.saidYes', 'apl.solved',
  'fo.blockedSay', 'fr.already', 'fr.emptyText', 'fr.guestText', 'fr.removeText', 'person.blockText',
  'person.friendsSince', 'pp.rules4', 'pymk.askTitle', 'pymk.namesAskText', 'pymk.namesAskTitle', 'pymk.title',
  'ref.alreadyRegistered', 'santa.chatNote', 'santa.chatReportText', 'santa.two', 'sj.sentSay', 'tm.openHint',
];
it('addresses students as «ты» in ru', () => {
  const formal = /(?<!\p{L})(вы|вас|вам|вами|ваш\p{L}*|\p{L}+(?:ите|йте|ьте))(?!\p{L})/giu;
  const bad = [ru, sru, cru].flatMap((d) => Object.entries(d)).filter(([k, v]) => !FORMAL_OK.includes(k)
    && [...JSON.stringify(v).matchAll(formal)].some((m) => m[0].toLowerCase() !== 'сайте')).map(([k]) => k);
  expect(bad).toEqual([]);
});
