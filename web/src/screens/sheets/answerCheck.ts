// A student's answers to a club's questions: what may go to the server (Answers.svelte, RoundApply, JoinApply)
import type { RoundQuestion } from '../../lib/api';
export type Answer = string | string[];
// casting.check_answers' own test of a link, on the answer as it sends it (spaces folded)
const LINK = /^(https?:\/\/)?[\p{L}\p{M}\p{N}_-]+(\.[\p{L}\p{M}\p{N}_-]+)+\S*$/u;
export const badLink = (q: RoundQuestion & { id: number }, answers: Record<string, Answer>) => {
  const a = q.kind === 'link' ? String(answers[q.id] ?? '').trim().split(/\s+/).join(' ') : '';
  return !!a && !LINK.test(a);
};
/** A required question without an answer yet, or a link the server would refuse. */
export const missing = (q: RoundQuestion & { id: number }, answers: Record<string, Answer>) =>
  badLink(q, answers) || q.required && !(Array.isArray(answers[q.id]) ? (answers[q.id] as string[]).length : String(answers[q.id] ?? '').trim());
