// KBTU's anthem, its words as written (content: the same in every UI language). Trilingual by design: verse 1 in
// Kazakh, verse 2 in English, verse 3 in Russian, the Kazakh chorus after each. '' between two lines: a new stanza.
import type { Lang } from './index.svelte';

/** t: where the line starts in the recording, in seconds (null until timed); end: where it stops, marked only when a
 *  pause follows it; i: its place among the sung lines; w: its words; o: each word's start after the line's (s);
 *  e: where the voice leaves it, where marked */
export type AnthemLine = { text: string; t: number | null; end: number | null; i: number; w: string[]; o: number[]; e: (number | null)[] };
export type AnthemPart = { kind: 'verse' | 'chorus'; lang: Lang; n?: number; lines: AnthemLine[] };

const CHORUS = [
  'ҚБТУ – киелі орда, білім мекен,',
  'Болашаққа бастайды сенімменен.',
  'Инновация – қанат, ой – еркіндік,',
  'Самғаймыз біз әлемге өр рухпенен!',
];

const PARTS: (Omit<AnthemPart, 'lines'> & { lines: string[] })[] = [
  { kind: 'verse', lang: 'kk', n: 1, lines: [
    'Тың ойдың қайнары,',
    'ҚБТУ - жастықтың айбары!',
    'Бабалар дәстүрін жалғаймыз,',
    'Биікке көтеріп байрағын!',
    '',
    'ҚБТУ – Бақыттың ордасы!',
    'Жалынды жастардың ортасы.',
    'Мақтаным, мәртебем өзіңсің,',
    'Арман мен Сенімнің жол басы!',
  ] },
  { kind: 'chorus', lang: 'kk', lines: CHORUS },
  { kind: 'verse', lang: 'en', n: 2, lines: [
    'KBTU – where bright ideas start,',
    'The pride and spirit of the young at heart.',
    'We keep our ancestors’ legacy alive',
    'And raise our banner high with pride.',
    '',
    'A place of hope and light,',
    'Where driven youth reach shining heights.',
    'You are our honor, dream, and way,',
    'Leading us toward a brighter day.',
  ] },
  { kind: 'chorus', lang: 'kk', lines: CHORUS },
  { kind: 'verse', lang: 'ru', n: 3, lines: [
    'КБТУ – опора молодых,',
    'Источник замыслов больших.',
    'Заветы предков бережно храним',
    'И к новым достижениям спешим.',
    '',
    'КБТУ – ты гордость, статус и успех,',
    'Познаний счастья, радости для всех.',
    'Ты даришь силы нам идти',
    'И верный путь к мечте найти.',
  ] },
  { kind: 'chorus', lang: 'kk', lines: CHORUS },
];

// Each sung line's start in the recording (s), in the order sung: verse 1 (8 lines), the chorus (4), verse 2 (8), the
// chorus (4), verse 3 (8), the chorus (4), 36 in all; [start, end] for a line with its end marked (a pause after it).
// Dec 26: forced alignment of these words (Meta's MMS, romanised and with each language's own letters, on the voice alone
// and on the whole song: the middle of the four), each line's start checked against the voice's onset in the spectrum
// (within 0.15 s, the eighth, sung without a breath, 0.18 s). These times are the one source: no tool in the app edits them.
const TIMES: (number | [number, number])[] = [
  16.62, 20.48, 24.3, 28.13, 31.92, 35.96, 39.52, 43.41,
  48.78, 53.32, 56.77, [60.69, 64.7],
  79.26, 83.13, 86.91, 90.77, 95.05, 98.31, 102.16, 105.96,
  111.64, 116.18, 119.62, [123.54, 129.7],
  142.12, 146.45, 149.74, 154.12, 157.84, 161.66, 165.51, [171.27, 178.3],
  178.3, 182.83, 186.29, [190.21, 196.3],
];
// Each sung line's words after its first: when each starts, seconds after the line's start (the same alignment);
// [start, end] where the voice stops well before the next word, or holds the line's last one longer than HOLD (lyrics.ts).
const WORDS: (number | [number, number])[][] = [
  [0.63, [1.5, 3.08]], [1.2, 2.54], [0.82, 2.33], [1.17, 2.37], [1.16, 2.49], [0.95, 2.27], [1.22, 2.49], [0.39, 1.11, 2.31, [3.75, 5.31]],
  [0.48, [1.33, 2.07], 2.87, 3.34], [0.96, 1.91], [1.31, 2.38, 2.77], [0.74, 1.07, 2.21, [2.53, 3.86]],
  [1.46, 1.68, 2.02, 2.58], [0.19, 0.55, 0.67, 1.28, 1.43, 1.65, 2.13, 2.41], [0.24, 0.55, 0.82, 1.67, 2.33], [0.18, 0.49, 0.65, 1.59, 2.11, 2.35], [0.14, 0.77, 1.13, 1.61, 1.84], [0.22, 0.73, 1.23, 1.65, 2.43], [0.33, 0.59, 0.72, 1.61, 2.09, 2.36], [0.58, 0.93, 1.54, 1.66, [2.36, 5.64]],
  [0.48, [1.31, 2.16], 2.86, 3.34], [0.94, 1.9], [1.32, 2.38, 2.79], [0.74, 1.07, 2.28, [2.51, 6.11]],
  [1.52, 2.65], [1.14, 2.35], [0.72, 1.66, 2.74], [0.08, 0.19, 0.66, 2.46], [0.94, 1.22, 2.08, 2.75, 2.93], [0.9, 1.9, 2.84, 3], [0.21, 1.13, 1.86, [2.44, 4.29]], [0.15, 0.89, 1.5, 1.62, [3.25, 5.48]],
  [0.49, [1.38, 2.12], 2.87, 3.34], [0.97, 1.91], [1.31, 2.38, 2.78], [0.75, 1.07, 2.28, [2.52, 6.04]],
];

/** a line's words as sung: split at spaces, a dash going with the word before it ('ҚБТУ –') */
export const words = (text: string) => text.split(' ').reduce<string[]>((w, x) => (/[\p{L}\p{N}]/u.test(x) || !w.length ? w.push(x) : (w[w.length - 1] += ` ${x}`), w), []);

let k = 0;
const at = (x: number | [number, number] | undefined) => (x == null ? { t: null, end: null } : Array.isArray(x) ? { t: x[0], end: x[1] } : { t: x, end: null });
const line = (text: string) => ({ text, ...at(TIMES[k]), w: words(text), o: [0, ...(WORDS[k] ?? []).map((x) => (Array.isArray(x) ? x[0] : x))],
  e: [null, ...(WORDS[k] ?? []).map((x) => (Array.isArray(x) ? x[1] : null))], i: k++ });
export const ANTHEM: AnthemPart[] = PARTS.map((p) => ({ ...p, lines: p.lines.map((text) => (text ? line(text) : { text, t: null, end: null, i: -1, w: [], o: [], e: [] })) }));
/** the sung lines in order (a chorus once for each time it is sung): what the highlight follows */
export const SUNG = ANTHEM.flatMap((p) => p.lines.filter((l) => l.i >= 0));
