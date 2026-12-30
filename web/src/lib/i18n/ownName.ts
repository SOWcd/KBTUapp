// An event's question that asks for the person's own name, in the words organizers write it with. The whole label has
// to be one: a team's name, or a passport's spelling, stays the person's to type.
import type { Me } from '../api/types';

type Names = Pick<NonNullable<Me['student']>, 'firstName' | 'lastName' | 'middleName'>;
const FULL = new Set(['фио', 'полное имя', 'полное фио', 'фамилия имя', 'фамилия и имя', 'аты жөні', 'аты жөніңіз', 'тегі аты', 'тегі мен аты']); // the surname first
const NAME = new Set(['имя фамилия', 'имя и фамилия', 'аты тегі', 'аты мен тегі', 'name surname', 'name and surname', 'first and last name', 'first name and last name', 'full name']);
const FIRST = new Set(['имя', 'аты', 'атыңыз', 'есімі', 'есіміңіз', 'first name']);
const LAST = new Set(['фамилия', 'тегі', 'тегіңіз', 'last name', 'surname']);

/** The profile's answer to such a question, else ''. */
export function ownName(label: string, s: Names | null | undefined): string {
  if (!s) return '';
  const q = label.toLowerCase().replace(/\./g, '').replace(/[^\p{L}]+/gu, ' ').trim().replace(/^(ваше|ваша|ваши|твое|твоё|твоя|твои|сіздің|your) /, '');
  const say = (...p: (string | null)[]) => p.filter(Boolean).join(' ');
  return FULL.has(q) ? say(s.lastName, s.firstName, /фио|жөні/.test(q) ? s.middleName : null) : NAME.has(q) ? say(s.firstName, s.lastName) : FIRST.has(q) ? s.firstName : LAST.has(q) ? s.lastName : '';
}
