// The subjects' cards (server logic/subjects.py): a name's folded form, the same as the server's tool makes the cards
// by (tools/subjects.py key), so my timetable's class finds its card: a name with a Latin B for a Cyrillic one, or a space less, is one.
import type { ClassItem, Subject } from './api';

// Cyrillic look-alikes (after lower case; the Kazakh i too) as the Latin letters the timetables mix them with
const FROM = '\u0430\u0435\u043e\u0440\u0441\u0445\u0456\u0443\u043a\u043c\u0442\u043d\u0432', TO = 'aeopcxiykmthb';
export const fold = (s: string): string => s.normalize('NFKC').toLowerCase().replace(/\u0451/g, '\u0435')
  .replace(/[\u0430\u0435\u043e\u0440\u0441\u0445\u0456\u0443\u043a\u043c\u0442\u043d\u0432]/g, (c) => TO[FROM.indexOf(c)]).replace(/[^\p{L}\p{N}]+/gu, '');

/** The cards by every folded name they have (three languages, other spellings), built once per list. */
export const byName = (list: Subject[]): Map<string, Subject> => new Map(list.flatMap((s) => [...Object.values(s.names), ...s.alt].map((n) => [fold(n), s] as const)));
/** Everything a search looks in: the names in all three languages, the other spellings, the codes. */
/** The card's name in the app's language (Russian where a language has none). */
export const nameOf = (s: Subject, lang: 'ru' | 'kk' | 'en'): string => s.names[lang] || s.names.ru;
export const searchable = (s: Subject): string[] => [...Object.values(s.names), ...s.alt, ...s.codes];

/** A class's card: its name in any language the timetable has it in. */
export function subjectOf(c: ClassItem, index: Map<string, Subject>): Subject | undefined {
  for (const n of [c.subject, ...Object.values(c.names ?? {})]) {
    const s = n && index.get(fold(n));
    if (s) return s;
  }
  return undefined;
}

/** A review's words without its first line, the subject's name the server put on it for the channel (📚 <name>). */
export const reviewText = (body: string): string => body.replace(/^\u{1F4DA}[^\n]*\n+/u, '');

// A review's answers are lines of its own words, "<question>: <answer>", on top in the questions' order, the free words
// under them: the draft, a refusal's give-back and the Forum keep them as they keep any words.
const lineOf = (lines: string[], label: string): string | undefined => lines.find((l) => l.startsWith(`${label}: `));
/** The answer a review's words give to one question ('' when none). */
export const answerOf = (text: string, label: string): string => lineOf(text.split('\n'), label)?.slice(label.length + 2) ?? '';
/** The words with one question's answer put in its place (a blank answer takes its line out). */
export function withAnswer(text: string, labels: string[], label: string, value: string): string {
  const lines = text.split('\n');
  const top = labels.map((l) => (l === label ? (value.trim() ? `${l}: ${value}` : '') : lineOf(lines, l) ?? '')).filter(Boolean);
  const rest = freeWords(text, labels);
  return top.length ? `${top.join('\n')}\n${rest}` : rest;
}
/** The words without their answers: what the field shows under the questions. */
export const freeWords = (text: string, labels: string[]): string =>
  text.split('\n').filter((x) => !labels.some((l) => x.startsWith(`${l}: `))).join('\n').replace(/^\n+/, '');
/** The words with the free ones under the answers changed. */
export const withWords = (text: string, labels: string[], words: string): string =>
  [...text.split('\n').filter((x) => labels.some((l) => x.startsWith(`${l}: `))), words].join('\n');
/** A review as its card shows it: the answers on top, then the free words. Told by their shape, not by the labels: a
 *  review is written in its writer's language, whatever mine is. */
export function reviewParts(body: string): { answers: [string, string][]; words: string } {
  const lines = reviewText(body).split('\n'), answers: [string, string][] = [];
  for (let m; answers.length < 5 && (m = /^([^:]{2,24}): (.+)$/.exec(lines[0] ?? '')); lines.shift()) answers.push([m[1], m[2]]);
  return { answers, words: lines.join('\n').trim() };
}
