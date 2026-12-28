// Invented data for the look's harness (screens/spring/Look.svelte): a Source that answers from memory, in the shapes
// the server answers in. No course, room or person here is real. Never imported by the app's own screens.
import type { Course, Source } from './look.svelte';
import type { SpringMeeting, SpringOption, SpringPlan } from './types';

const TERM = '2027-spring';
const KIND = { L: 'lecture', P: 'practice', B: 'lab' } as const;
// code, title, then a group each: "label u|s  day begins ends kind room, ..." (u: the university's, s: a student's)
const RAW: [string, string, ...string[]][] = [
  ['MATH102', 'Calculus II', '01 u 1 09:00 10:50 L 305, 3 09:00 09:50 P 412', '02 u 2 11:00 12:50 L 305, 4 11:00 11:50 P 412', '03 s 1 14:00 15:50 L 201, 5 10:00 10:50 P 207'],
  ['PHYS102', 'Physics II', '01 u 1 11:00 12:50 L 144, 3 14:00 15:50 B 121', '02 u 2 09:00 10:50 L 144, 4 14:00 15:50 B 121'],
  ['CSCI203', 'Algorithms and Data Structures', '01 u 3 11:00 12:50 L 501, 5 11:00 12:50 B 268', '02 u 4 09:00 10:50 L 501, 5 14:00 15:50 B 268', '03 s 2 14:00 15:50 L 501, 6 10:00 11:50 B 268'],
  ['CSCI241', 'Databases', '01 u 2 14:00 15:50 L 437, 4 16:00 17:50 B 262', '02 u 1 16:00 17:50 L 437, 3 16:00 17:50 B 262'],
  ['LANG112', 'Academic Writing', '01 u 1 08:00 08:50 P 318, 4 08:00 08:50 P 318', '02 u 2 16:00 16:50 P 320, 5 09:00 09:50 P 320', '03 s 3 13:00 13:50 P 322, 5 13:00 13:50 P 322'],
  ['HIST101', 'Modern History of Kazakhstan', '01 u 5 16:00 17:50 L 150', '02 u 6 09:00 10:50 L 150'],
  ['MATH204', 'Discrete Mathematics', '01 u 4 11:00 12:50 L 310, 6 12:00 12:50 P 310', '02 u 5 08:00 08:50 L 310, 3 18:00 18:50 P 310'],
  ['KAZ102', 'Kazakh Language', '01 u 2 13:00 13:50 P 226, 4 13:00 13:50 P 226', '02 u 1 13:00 13:50 P 226, 3 13:00 13:50 P 226'],
  ['STAT201', 'Probability and Statistics', '01 u 1 11:00 12:50 L 229, 2 09:00 10:50 P 229'],
  ['ECON101', 'Microeconomics'],
];
let seq = 0;
const ALL: SpringOption[] = RAW.flatMap(([code, subject, ...groups]) => groups.map((g) => {
  const [head, ...rest] = g.split(', '), [group, by, ...first] = head.split(' ');
  const meetings = [first.join(' '), ...rest].map((m): SpringMeeting => { const [wd, begins, ends, k, room] = m.split(' '); return { weekday: Number(wd), begins, ends, kind: KIND[k as keyof typeof KIND], room }; });
  return { id: ++seq, term: TERM, code, subject, group, official: by === 'u', meetings };
}));
const catalogue: Course[] = RAW.map(([code, title]) => ({ code, title }));
const id = (code: string, group: string) => ALL.find((o) => o.code === code && o.group === group)!.id;

const FIVE = ['MATH102', 'PHYS102', 'CSCI203', 'CSCI241', 'LANG112'];
const MAIN = [id('MATH102', '02'), id('PHYS102', '01'), id('CSCI203', '02'), id('CSCI241', '02'), id('LANG112', '03')];
const SPARE = [id('MATH102', '01'), id('PHYS102', '02'), id('CSCI203', '01'), id('CSCI241', '01'), id('LANG112', '02')];
/** the harness's states: what the plan holds when the screen opens */
const PRESETS: Record<string, Partial<SpringPlan> & { from?: string | null }> = {
  new: { consent: false },
  empty: {},
  some: { subjects: FIVE },
  kept: { subjects: FIVE, main: MAIN, spare: SPARE },
  day: { subjects: FIVE, main: MAIN, spare: SPARE, replace: 'week-1', from: null },
  none: { subjects: ['PHYS102', 'STAT201', 'LANG112'] },
  nogroups: { subjects: ['MATH102', 'ECON101'] },
  gone: { subjects: FIVE, main: [...MAIN.slice(0, 4), 999], spare: SPARE, invalid: [999] },
  eight: { subjects: [...FIVE, 'HIST101', 'MATH204', 'KAZ102'] },
};
export const SHARED = { by: 'Ali', options: ALL.filter((o) => MAIN.includes(o.id)) };
const SAID: Record<string, string> = { MATH102: 'Go to every practice: the midterm is made of its problems.', CSCI203: 'The labs take a whole evening each, start them early.' };

export function fake(preset: string): Source {
  const { from = '2027-01-08', ...held }: (typeof PRESETS)[string] = PRESETS[preset] ?? {};
  const plan: SpringPlan = { term: TERM, subjects: [], main: [], spare: [], options: [], invalid: [], revision: 0, review: 'r', replace: null, consent: true, ...held };
  const mine: SpringOption[] = [];
  return {
    catalogue, from, says: (code) => SAID[code],
    plan: () => (preset === 'slow' ? new Promise(() => {}) : Promise.resolve(structuredClone(plan))),
    options: (code) => Promise.resolve([...ALL, ...mine].filter((o) => o.code === code)),
    save: (input) => Promise.resolve(input.revision + 1),
    add: (input) => { const o = { ...input, id: ++seq, official: false }; mine.push(o); return Promise.resolve(o); },
    wrong: () => Promise.resolve(),
    apply: () => Promise.resolve(),
  };
}
