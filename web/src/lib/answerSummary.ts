import type { Attendee, Question } from './api';

export interface AnswerCount { label: string; count: number }
export interface QuestionSummary {
  label: string;
  answered: number;
  earlier: boolean;
  bars: AnswerCount[];
}

/** Use the unfiltered roster already allowed by the server. Saved question words are the identity: a rename
 * starts a separate group. Old answers have no saved kind/options, so never infer a choice from its position. */
export function answerSummary(list: readonly Pick<Attendee, 'status' | 'answers'>[], form: readonly Question[] = []) {
  const groups = new Map(form.map((q) => [q.label, { question: q, counts: new Map<string, number>(), answered: 0 }]));
  let going = 0;
  for (const person of list) {
    if (person.status !== 'going') continue;
    going++;
    for (const { q, a } of person.answers ?? []) {
      if (!a.trim()) continue;
      let group = groups.get(q);
      if (!group) {
        group = { question: { label: q, kind: 'text', required: false }, counts: new Map(), answered: 0 };
        groups.set(q, group);
      }
      group.answered++;
      group.counts.set(a, (group.counts.get(a) ?? 0) + 1);
    }
  }
  const current = new Set(form.map((q) => q.label));
  const questions: QuestionSummary[] = Array.from(groups, ([label, { question, counts, answered }]) => {
    const choice = question.kind === 'choice';
    const options = choice ? question.options ?? [] : [];
    const known = new Set(options);
    const values = Array.from(counts, ([label, count]) => ({ label, count }));
    // Short repeated text (e.g. dorm buildings) is useful as bars; unique or long prose stays a count.
    const repeated = values.length > 0 && values.length <= 6 && values.every((v) => v.count > 1 && v.label.length <= 40);
    return {
      label, answered, earlier: !current.has(label) || choice && values.some((v) => !known.has(v.label)),
      bars: choice ? [
        ...options.map((label) => ({ label, count: counts.get(label) ?? 0 })),
        ...values.filter((v) => !known.has(v.label)),
      ] : repeated ? values : [],
    };
  });
  return { going, questions };
}
