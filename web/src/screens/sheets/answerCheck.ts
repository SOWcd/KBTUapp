// A student's answers to a club's questions: what may go to the server (Answers.svelte, RoundApply, JoinApply)
import type { RoundQuestion } from '../../lib/api';
export type Answer = string | string[];
// Python's whitespace (str.split, re's \s), which casting.check_answers folds and matches by: JS's \s and trim() add U+FEFF and lack U+001C-U+001F, U+0085
const WS = '\\t-\\r\\x1c-\\x20\\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000';
const fold = (a: Answer | undefined) => String(a ?? '').split(new RegExp(`[${WS}]+`, 'u')).filter(Boolean).join(' ');
// casting.check_answers' own test of a link: Python's \w is letters, numbers and _ (no combining marks)
const LINK = new RegExp(`^(https?:\\/\\/)?[\\p{L}\\p{N}_-]+(\\.[\\p{L}\\p{N}_-]+)+[^${WS}]*$`, 'u');
export const badLink = (q: RoundQuestion & { id: number }, answers: Record<string, Answer>) => {
  const a = q.kind === 'link' ? fold(answers[q.id]) : '';
  return !!a && !LINK.test(a);
};
/** A required question without an answer yet, or a link the server would refuse. */
export const missing = (q: RoundQuestion & { id: number }, answers: Record<string, Answer>) =>
  badLink(q, answers) || q.required && !(Array.isArray(answers[q.id]) ? (answers[q.id] as string[]).length : fold(answers[q.id]));
