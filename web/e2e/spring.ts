// The spring builder's e2e helpers: its own words (src/lib/i18n/spring.ts) and a plan put on qa.py --spring's server
// through the API, as the screen itself would save it.
import { readFileSync } from 'node:fs';
import type { Phone } from './fixtures';

const words = readFileSync(new URL('../src/lib/i18n/spring.ts', import.meta.url), 'utf8');
const LANGS = ['ru', 'kk', 'en'];
/** a word of the builder's own dictionary, as the screen says it (plain words only) */
export const w = (key: string, lang = 'ru', vars: Record<string, string> = {}) => {
  const said = (JSON.parse(`[${new RegExp(`^  \\["${key}", (.+)\\],$`, 'm').exec(words)![1]}]`) as string[])[LANGS.indexOf(lang)];
  return said.replace(/\{(\w+)\}/g, (_, k) => vars[k] ?? `{${k}}`);
};
/** qa.py --spring's courses, by the titles the screen shows */
export const TITLE = { MATH102: 'Calculus II', PHYS102: 'Physics II', CSCI203: 'Algorithms and Data Structures', CSCI241: 'Databases', LANG112: 'Academic Writing', HIST101: 'Modern History of Kazakhstan', MATH204: 'Discrete Mathematics', KAZ102: 'Kazakh Language', STAT201: 'Probability and Statistics', ECON101: 'Microeconomics' } as const;
export const FIVE = ['MATH102', 'PHYS102', 'CSCI203', 'CSCI241', 'LANG112'];
type Pair = [code: string, stream: string];
export const MAIN: Pair[] = [['MATH102', '02'], ['PHYS102', '01'], ['CSCI203', '02'], ['CSCI241', '02'], ['LANG112', '03']];
export const SPARE: Pair[] = [['MATH102', '01'], ['PHYS102', '02'], ['CSCI203', '01'], ['CSCI241', '01'], ['LANG112', '02']];

type Option = { id: number; code: string; group: string };
export async function term(p: Phone): Promise<string> {
  return (await p.api<{ term: string }>('/api/spring/courses')).term;
}
/** the stream ids of these (course, stream) pairs */
export async function ids(p: Phone, pairs: Pair[]): Promise<number[]> {
  const t = await term(p), out: number[] = [];
  for (const [code, group] of pairs) {
    const { options } = await p.api<{ options: Option[] }>(`/api/spring/options?term=${t}&code=${code}`);
    out.push(options.find((o) => o.group === group)!.id);
  }
  return out;
}
/** the plan saved as this person, agreeing to the builder's consent on the way */
export async function seed(p: Phone, subjects: string[], main: Pair[] = [], spare: Pair[] = []) {
  const t = await term(p);
  const { revision } = await p.api<{ revision: number }>(`/api/spring/plan?term=${t}`);
  await p.api(`/api/spring/plan?term=${t}`, { subjects, main: await ids(p, main), spare: await ids(p, spare), revision, consent: 'spring1' }, 'PUT');
}
export const plan = async (p: Phone) => p.api<{ subjects: string[]; main: number[]; spare: number[]; revision: number; replace: string | null }>(`/api/spring/plan?term=${await term(p)}`);
